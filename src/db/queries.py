import json
import hashlib
from datetime import datetime, timedelta, timezone
from typing import List, Tuple, Union

import psycopg
import psycopg.rows
import redis.asyncio as redis
from negogv_log import log_exception

from src.db.models import EncryptedToken
from src.methods.handle_msgs import GmailMessage
from src.models import Labels, Message, EmailId, InboxContext
from src.base import DB_URL, lg, REDIS_HOST, REDIS_PORT, REDIS_DB


# &============================================ User =============================================


async def get_user_id_by_email(email: str) -> int | None:
    async with await psycopg.AsyncConnection.connect(DB_URL) as conn:
        async with conn.cursor() as cur:
            await cur.execute(
                """
                SELECT owner_id FROM inboxes WHERE email = %s
                UNION
                SELECT id FROM users WHERE email = %s;
                """,
                (email, email),
            )
            if row := await cur.fetchone():
                return row[0]


async def get_login_account(email: str) -> tuple[int, int | None] | None:
    async with await psycopg.AsyncConnection.connect(DB_URL) as conn:
        async with conn.cursor() as cur:
            await cur.execute(
                """
                SELECT owner_id, id AS inbox_id FROM inboxes WHERE email = %s
                UNION ALL
                SELECT id, NULL FROM users WHERE email = %s
                ORDER BY inbox_id NULLS LAST
                LIMIT 1;
                """,
                (email, email),
            )
            return await cur.fetchone()


async def get_inbox_id_by_email(email: str, owner_id: int) -> int | None:
    async with await psycopg.AsyncConnection.connect(DB_URL) as conn:
        async with conn.cursor() as cur:
            await cur.execute(
                """
                SELECT id FROM inboxes WHERE email = %s AND owner_id = %s;
                """,
                (email, owner_id),
            )
            if row := await cur.fetchone():
                return row[0]


async def get_inboxes_by_user(user_id: int) -> list[tuple[int, str]]:
    async with await psycopg.AsyncConnection.connect(DB_URL) as conn:
        async with conn.cursor() as cur:
            await cur.execute(
                "SELECT id, email FROM inboxes WHERE owner_id = %s ORDER BY id;",
                (user_id,),
            )
            return await cur.fetchall()


async def delete_inbox(inbox_id: int, owner_id: int) -> bool:
    async with await psycopg.AsyncConnection.connect(DB_URL) as conn:
        async with conn.cursor() as cur:
            await cur.execute(
                "DELETE FROM inboxes WHERE id = %s AND owner_id = %s RETURNING email;",
                (inbox_id, owner_id),
            )
            inbox = await cur.fetchone()
            if inbox is None:
                return False

        # Keep the inbox locked until its cached credentials have been removed.
        async with redis.Redis(host=REDIS_HOST, port=REDIS_PORT, db=REDIS_DB) as client:
            await client.delete(f"token:{inbox[0]}")
    return True


async def get_inbox_profile(user_id: int) -> list[tuple[str, datetime | None, int, str | None, datetime | None, list[str] | None]]:
    async with await psycopg.AsyncConnection.connect(DB_URL) as conn:
        async with conn.cursor() as cur:
            await cur.execute(
                """
                SELECT i.email, synced.last_update, COALESCE(latest.email_count, 0),
                       latest.sender_email, latest.internal_date, t.scopes
                FROM inboxes i
                LEFT JOIN tokens t ON t.inbox_id = i.id
                CROSS JOIN LATERAL (
                    SELECT MAX(eid.created) AS last_update
                    FROM email_ids eid
                    WHERE eid.inbox_id = i.id
                ) synced
                LEFT JOIN LATERAL (
                    SELECT e.sender_email, e.internal_date, COUNT(*) OVER () AS email_count
                    FROM emails e
                    WHERE e.inbox_id = i.id
                    ORDER BY e.internal_date DESC NULLS LAST, e.id DESC
                    LIMIT 1
                ) latest ON TRUE
                WHERE i.owner_id = %s
                ORDER BY i.id;
                """,
                (user_id,),
            )
            return await cur.fetchall()


async def get_user_inbox(user_id: int, email: str | None = None) -> tuple[int, str] | None:
    query = """
        SELECT i.id, i.email FROM inboxes i
        JOIN users u ON u.id = i.owner_id
        WHERE i.owner_id = %s
    """
    params = [user_id]
    if email is not None:
        query += " AND i.email = %s"
        params.append(email)
    query += " ORDER BY (i.email = u.email) DESC, i.id LIMIT 1"

    async with await psycopg.AsyncConnection.connect(DB_URL) as conn:
        async with conn.cursor() as cur:
            await cur.execute(query, params)
            return await cur.fetchone()


async def insert_user(email: str, conn: psycopg.AsyncConnection | None = None) -> int:
    """
    Inserts a new user to the DB

    Returns:
        int: The id of new created row in the DB
    """
    if conn is None:
        async with await psycopg.AsyncConnection.connect(DB_URL) as conn:
            return await insert_user(email, conn)
    async with conn.cursor() as cur:
        await cur.execute(
            """
            INSERT INTO users (email) VALUES (%s) RETURNING id;
            """,
            (email,),
        )
        row = await cur.fetchone()
        return row[0]  # type: ignore


async def insert_inbox(email: str, owner_id: int, conn: psycopg.AsyncConnection | None = None) -> int:
    """
    Inserts a new Gmail inbox to the DB
    """
    if conn is None:
        async with await psycopg.AsyncConnection.connect(DB_URL) as conn:
            return await insert_inbox(email, owner_id, conn)
    async with conn.cursor() as cur:
        await cur.execute(
            """
            INSERT INTO inboxes (email, owner_id) VALUES (%s, %s) RETURNING id;
            """,
            (email, owner_id),
        )
        row = await cur.fetchone()
        return row[0]  # type: ignore


async def insert_user_n_inbox(email: str) -> Tuple[int, int]:
    """
    Inserts a new user and his inbox to the DB

    Args:
        email (str): User's email address

    Returns:
        Tuple[int, int]: user_id and inbox_id (ids of the new created rows in the DB)
    """
    async with await psycopg.AsyncConnection.connect(DB_URL) as conn:
        user_id = await insert_user(email, conn)
        inbox_id = await insert_inbox(email, user_id, conn)
        return user_id, inbox_id


# &============================================ Token =============================================


async def save_token(token: EncryptedToken) -> int:
    """Saves an encrypted token for an inbox and returns its database ID."""
    async with await psycopg.AsyncConnection.connect(DB_URL) as conn:
        async with conn.cursor() as cur:
            await cur.execute(
                """
                INSERT INTO tokens (inbox_id, token, refresh_token, scopes, expiry)
                VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT (inbox_id) DO UPDATE SET
                    token = EXCLUDED.token,
                    refresh_token = EXCLUDED.refresh_token,
                    scopes = EXCLUDED.scopes,
                    expiry = EXCLUDED.expiry
                RETURNING id;
                """,
                (token.inbox_id, token.token, token.refresh_token, token.scopes, token.expiry),
            )
            row = await cur.fetchone()
            token_id = row[0]  # type: ignore
            await conn.commit()

            await cur.execute(
                """
                SELECT email FROM inboxes WHERE id = %s FOR KEY SHARE;
                """,
                (token.inbox_id,),
            )
            inbox_row = await cur.fetchone()
            if inbox_row:
                cached_token = token.model_copy(update={"id": token_id})
                await redis_save(f"token:{inbox_row[0]}", cached_token.model_dump_json())

    return token_id


async def retrieve_token(inbox_email: str) -> EncryptedToken | None:
    """Retrieves the encrypted token associated with an inbox email."""
    cached_token = await redis_retrieve(f"token:{inbox_email}")
    if cached_token:
        try:
            return EncryptedToken.model_validate_json(cached_token)
        except ValueError:
            lg.warning("Cached token could not be parsed; retrieving it from PostgreSQL")

    async with await psycopg.AsyncConnection.connect(DB_URL) as conn:
        async with conn.cursor() as cur:
            await cur.execute(
                """
                SELECT tokens.id, tokens.inbox_id, tokens.token, tokens.refresh_token, tokens.scopes, tokens.expiry
                FROM tokens
                JOIN inboxes ON inboxes.id = tokens.inbox_id
                WHERE inboxes.email = %s
                FOR KEY SHARE OF inboxes;
                """,
                (inbox_email,),
            )
            if row := await cur.fetchone():
                token = EncryptedToken(
                    id=row[0],
                    inbox_id=row[1],
                    token=row[2],
                    refresh_token=row[3],
                    scopes=row[4],
                    expiry=row[5],
                )

                await redis_save(f"token:{inbox_email}", token.model_dump_json())
                return token


# &============================================ Sessions =============================================


async def insert_session(secret_hash: str, user_id: int, expires_at: datetime | None = None, conn: psycopg.AsyncConnection | None = None):
    if not expires_at:
        expires_at = datetime.now(timezone.utc) + timedelta(hours=24.0)
    if conn is None:
        async with await psycopg.AsyncConnection.connect(DB_URL) as conn:
            await insert_session(secret_hash, user_id, expires_at, conn)
        expires_in = int((expires_at - datetime.now(timezone.utc)).total_seconds())
        if expires_in > 0:
            await redis_save(
                f"session:{secret_hash}",
                json.dumps({"user_id": user_id, "expires_at": expires_at.isoformat()}),
                expires_in,
            )
        return
    async with conn.cursor() as cur:
        await cur.execute(
            """
            INSERT INTO sessions (secret_hash, user_id, expires_at) VALUES (%s, %s, %s);
            """,
            (secret_hash, user_id, expires_at),
        )


async def get_active_session_user_id(session_secret: str) -> int | None:
    """Returns the user ID for an active session secret, if one exists."""
    secret_hash = hashlib.sha256(session_secret.encode()).hexdigest()
    now = datetime.now(timezone.utc)

    cached_session = await redis_retrieve(f"session:{secret_hash}")
    if cached_session:
        try:
            session = json.loads(cached_session)
            expires_at = datetime.fromisoformat(session["expires_at"])
            user_id = session["user_id"]
            if expires_at > now and isinstance(user_id, int):
                return user_id
        except json.JSONDecodeError, KeyError, TypeError, ValueError:
            lg.warning("Cached session could not be parsed; retrieving it from PostgreSQL")

    async with await psycopg.AsyncConnection.connect(DB_URL) as conn:
        async with conn.cursor() as cur:
            await cur.execute(
                """
                SELECT user_id, expires_at
                FROM sessions
                WHERE secret_hash = %s AND expires_at > NOW();
                """,
                (secret_hash,),
            )
            row = await cur.fetchone()

    if not row:
        return None

    user_id, expires_at = row
    expires_in = int((expires_at - now).total_seconds())
    if expires_in > 0:
        await redis_save(
            f"session:{secret_hash}",
            json.dumps({"user_id": user_id, "expires_at": expires_at.isoformat()}),
            expires_in,
        )

    return user_id


async def delete_session(secret_hash: str) -> None:
    async with await psycopg.AsyncConnection.connect(DB_URL) as conn:
        async with conn.cursor() as cur:
            await cur.execute("DELETE FROM sessions WHERE secret_hash = %s;", (secret_hash,))

    async with redis.Redis(host=REDIS_HOST, port=REDIS_PORT, db=REDIS_DB) as client:
        await client.delete(f"session:{secret_hash}")


async def redis_save(key: str, value: str, expire: int | None = None) -> bool:
    """Saves a key-value pair to Redis."""
    try:
        async with redis.Redis(host=REDIS_HOST, port=REDIS_PORT, db=REDIS_DB) as client:
            await client.set(key, value, ex=expire)
        return True
    except Exception as e:
        lg.error(f"Error saving key {key} to Redis")
        log_exception(e)
        return False


async def redis_retrieve(key: str) -> bytes | str | None:
    """Retrieves a key from Redis."""
    try:
        async with redis.Redis(host=REDIS_HOST, port=REDIS_PORT, db=REDIS_DB) as client:
            return await client.get(key)
    except Exception as e:
        lg.error(f"Error retrieving key {key} from Redis")
        log_exception(e)
        return None


# &============================================ Messages =============================================


async def get_stored_message_ids(inbox: InboxContext, message_ids: list[str]) -> set[str]:
    async with await psycopg.AsyncConnection.connect(DB_URL) as conn:
        async with conn.cursor() as cur:
            await cur.execute(
                """
                SELECT e.id FROM emails e
                JOIN inboxes i ON i.id = e.inbox_id
                WHERE i.id = %s AND i.owner_id = %s AND e.id = ANY(%s);
                """,
                (inbox.inbox_id, inbox.user_id, message_ids),
            )
            return {row[0] for row in await cur.fetchall()}


async def get_unsynced_msg_ids(inbox_id: int) -> list[str]:
    async with await psycopg.AsyncConnection.connect(DB_URL) as conn:
        async with conn.cursor() as cur:
            await cur.execute(
                """
                SELECT eid.messageid FROM email_ids eid
                WHERE eid.inbox_id = %s AND NOT EXISTS (
                    SELECT 1 FROM emails e
                    WHERE e.inbox_id = eid.inbox_id AND e.id = eid.messageid
                );
                """,
                (inbox_id,),
            )
            return [row[0] for row in await cur.fetchall()]


async def save_msg_ids(message_id: str, inbox: InboxContext, labels: list[Labels] = []) -> bool:
    """Saves a message ID and its metadata to the email_ids table."""
    created = datetime.now(timezone.utc)
    try:
        async with await psycopg.AsyncConnection.connect(DB_URL) as conn:
            async with conn.cursor() as cur:
                await cur.execute(
                    """
                    INSERT INTO email_ids (created, inbox_id, email, labels, messageId)
                    SELECT %s, i.id, i.email, %s, %s
                    FROM inboxes i
                    WHERE i.id = %s AND i.owner_id = %s
                    ON CONFLICT (inbox_id, messageId) DO UPDATE SET
                        created = EXCLUDED.created,
                        email = EXCLUDED.email,
                        labels = EXCLUDED.labels;
                    """,
                    (created, labels, message_id, inbox.inbox_id, inbox.user_id),
                )
                return cur.rowcount > 0
    except Exception as e:
        lg.error(f"Error saving to email_ids {message_id}")
        log_exception(e)
        return False


async def get_msg_ids(
    user_id: int,
    email: str | None = None,
    labels: List[str] | None = None,
) -> List[EmailId] | None:
    """Retrieves message IDs only from inboxes belonging to the authenticated user."""
    query = """
        SELECT eid.created, eid.inbox_id, eid.email, eid.labels,
               eid.messageid AS "messageId"
        FROM email_ids eid
        JOIN inboxes i ON i.id = eid.inbox_id
        WHERE i.owner_id = %s
    """
    params = [user_id]

    if email:
        query += " AND i.email = %s"
        params.append(email)
    if labels:
        query += " AND eid.labels @> %s"
        params.append(labels)

    try:
        instances = []
        async with await psycopg.AsyncConnection.connect(DB_URL) as conn:
            async with conn.cursor(row_factory=psycopg.rows.dict_row) as cur:
                await cur.execute(query, params)
                rows = await cur.fetchall()
                for row in rows:
                    instances.append(EmailId(**row))
        return instances
    except Exception as e:
        lg.error("Error fetching email_ids")
        log_exception(e)
        return


async def save_message(message: Message, inbox: InboxContext, *, insert_only: bool = False) -> Message | None:
    """Saves a Message model instance and its parsed headers/metadata to the emails table."""
    try:
        gmail_msg = GmailMessage(message)
        name, email = gmail_msg.get_sender()
        subject = gmail_msg.get_subject()
        received_email = inbox.email

        internal_date = message.internal_date or None

        additional = message.additional or {}

        async with await psycopg.AsyncConnection.connect(DB_URL) as conn:
            async with conn.cursor() as cur:
                await cur.execute(
                    """
                    INSERT INTO emails (
                        inbox_id, id, label_ids, payload, internal_date,
                        received_email, sender_email, sender_name, subject,
                        additional
                    )
                    SELECT i.id, %s, %s, %s, %s, i.email, %s, %s, %s, %s
                    FROM inboxes i
                    WHERE i.id = %s AND i.owner_id = %s
                    ON CONFLICT (inbox_id, id) DO UPDATE SET
                        label_ids = EXCLUDED.label_ids,
                        payload = EXCLUDED.payload,
                        internal_date = EXCLUDED.internal_date,
                        received_email = EXCLUDED.received_email,
                        sender_email = EXCLUDED.sender_email,
                        sender_name = EXCLUDED.sender_name,
                        subject = EXCLUDED.subject,
                        additional = EXCLUDED.additional
                    WHERE NOT %s;
                    """,
                    (
                        message.id,
                        message.label_ids,
                        json.dumps(message.payload.model_dump()),
                        internal_date,
                        email,
                        name,
                        subject,
                        json.dumps(additional),
                        inbox.inbox_id,
                        inbox.user_id,
                        insert_only,
                    ),
                )
                if cur.rowcount == 0:
                    return None

        message.received_email = received_email
        message.sender_email = email
        message.sender_name = name
        message.subject = subject
        message.internal_date = internal_date
        #! Pylance error
        # message.sent_at = internal_date
        return message
    except ValueError as val_err:
        lg.error("Error, probably wrong argument given to GmailMessage")
        log_exception(val_err)
    except Exception as e:
        lg.error(f"Error saving message {message.id}: {e}")
        log_exception(e)
        return None


async def get_msg(user_id: int, message_id: str) -> Union[Message, None]:
    """Retrieves a Message model instance from the emails table by its ID."""
    try:
        async with await psycopg.AsyncConnection.connect(DB_URL) as conn:
            async with conn.cursor() as cur:
                await cur.execute(
                    """
                    SELECT e.id, e.label_ids, e.payload, e.internal_date,
                           e.received_email, e.sender_email, e.sender_name, e.subject,
                           e.additional
                    FROM emails e
                    JOIN inboxes i ON i.id = e.inbox_id
                    WHERE i.owner_id = %s AND e.id = %s
                    ORDER BY e.inbox_id
                    LIMIT 1
                    """,
                    (user_id, message_id),
                )
                row = await cur.fetchone()
                if row:
                    msg = Message(
                        id=row[0],
                        label_ids=row[1],
                        payload=row[2],  # psycopg 3 automatically deserializes JSONB to dict
                        internal_date=row[3],
                        received_email=row[4],
                        sender_email=row[5],
                        sender_name=row[6],
                        subject=row[7],
                        additional=row[8],
                    )
                    return msg
    except Exception as e:
        lg.error(f"Error retrieving message {message_id}: {e}")
        log_exception(e)
    return None


async def get_unsubscribe_msgs(user_id: int, email: str | None = None, oldest: datetime | None = None) -> List[Message]:
    # TODO
    """Retrieves all messages that have a header with name 'List-Unsubscribe'."""
    params = [user_id]
    query = """
    SELECT e.id, e.label_ids, e.payload, e.internal_date,
           e.received_email, e.sender_email, e.sender_name, e.subject,
           e.additional
    FROM emails e
    JOIN inboxes i ON i.id = e.inbox_id
    WHERE i.owner_id = %s AND EXISTS (
        SELECT 1 FROM jsonb_array_elements(e.payload->'headers') h
        WHERE LOWER(h->>'name') = 'list-unsubscribe'
    )
    """

    if email:
        query += " AND i.email = %s"
        params.append(email)

    if oldest:
        query += " AND e.internal_date >= %s"
        params.append(str(oldest))

    try:
        instances = []
        async with await psycopg.AsyncConnection.connect(DB_URL) as conn:
            async with conn.cursor(row_factory=psycopg.rows.dict_row) as cur:
                await cur.execute(query, params)
                rows = await cur.fetchall()
                for row in rows:
                    instances.append(
                        Message(
                            id=row["id"],
                            label_ids=row["label_ids"],
                            payload=row["payload"],
                            internal_date=row["internal_date"],
                            received_email=row["received_email"],
                            sender_email=row["sender_email"],
                            sender_name=row["sender_name"],
                            subject=row["subject"],
                            additional=row["additional"],
                        )
                    )
        return instances
    except Exception as e:
        lg.error("Error fetching unsubscribe messages")
        log_exception(e)
        return []


async def get_user_emails(
    user_id: int,
    email: str | None = None,
    sender_email: str | None = None,
    sender_name: str | None = None,
    label: str | None = None,
    from_date: datetime | None = None,
    to_date: datetime | None = None,
    limit: int = 50,
) -> List[dict]:
    """Retrieves emails matching various filter conditions for a specific account."""
    query = """
        SELECT e.id, e.label_ids, e.internal_date, e.received_email,
               e.sender_email, e.subject, e.additional
        FROM emails e
        JOIN inboxes i ON i.id = e.inbox_id
        WHERE i.owner_id = %s
    """
    params = [user_id]

    if email:
        query += " AND i.email = %s"
        params.append(email)

    if sender_email:
        query += " AND sender_email = %s"
        params.append(sender_email)

    if sender_name:
        query += " AND sender_name = %s"
        params.append(sender_name)

    if label:
        query += " AND %s = ANY(label_ids)"
        params.append(label)

    if from_date:
        query += " AND internal_date >= %s"
        params.append(from_date)

    if to_date:
        query += " AND internal_date <= %s"
        params.append(to_date)

    query += " ORDER BY internal_date DESC LIMIT %s"
    params.append(limit)

    instances = []
    try:
        async with await psycopg.AsyncConnection.connect(DB_URL) as conn:
            async with conn.cursor(row_factory=psycopg.rows.dict_row) as cur:
                await cur.execute(query, params)
                rows = await cur.fetchall()
                for row in rows:
                    instances.append(row)
        return instances
    except Exception as e:
        lg.error(f"Error fetching emails for user {user_id}")
        log_exception(e)
        return []


async def get_emails_for_analytics(user_id: int, inbox_emails: list[str] | None = None) -> list[dict]:
    query = """
        SELECT e.id, e.label_ids, e.payload, e.internal_date,
               e.received_email, e.sender_email, e.sender_name, e.subject,
               e.additional
        FROM emails e
        JOIN inboxes i ON i.id = e.inbox_id
        WHERE i.owner_id = %s
    """
    params = [user_id]
    if inbox_emails is not None:
        query += " AND i.email = ANY(%s)"
        params.append(inbox_emails)

    async with await psycopg.AsyncConnection.connect(DB_URL) as conn:
        async with conn.cursor(row_factory=psycopg.rows.dict_row) as cur:
            await cur.execute(query, params)
            return await cur.fetchall()
