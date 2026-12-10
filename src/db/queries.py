import os
import json
import shutil
import hashlib
import psycopg
import psycopg.rows
import redis.asyncio as redis
from typing import List, Tuple, Union
from datetime import datetime, timedelta, timezone
from warnings import deprecated

from src.methods.crypt import decrypt
from src.db.models import EncryptedToken
from src.methods.handle_msgs import GmailMessage
from src.models import Labels, Message, EmailId, UserContext
from src.base import DB_URL, lg, log_exception, REDIS_HOST, REDIS_PORT, REDIS_DB, PROJ_ROOT, TOKEN


# &============================================ User =============================================


async def get_user_id_by_email(email: str) -> int | None:
    async with await psycopg.AsyncConnection.connect(DB_URL) as conn:
        async with conn.cursor() as cur:
            await cur.execute(
                """
                SELECT id FROM users WHERE email = %s;
                """,
                (email,),
            )
            if row := await cur.fetchone():
                return row[0]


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

            await cur.execute(
                """
                SELECT email FROM inboxes WHERE id = %s;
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

    token: EncryptedToken | None = None
    async with await psycopg.AsyncConnection.connect(DB_URL) as conn:
        async with conn.cursor() as cur:
            await cur.execute(
                """
                SELECT tokens.id, tokens.inbox_id, tokens.token, tokens.refresh_token, tokens.scopes, tokens.expiry
                FROM tokens
                JOIN inboxes ON inboxes.id = tokens.inbox_id
                WHERE inboxes.email = %s;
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

    if token:
        await redis_save(f"token:{inbox_email}", token.model_dump_json())
        return token


# &============================================ Sessions =============================================


async def insert_session(secret_hash: str, user_id: int, expires_at: datetime | None = None, conn: psycopg.AsyncConnection | None = None):
    if not expires_at:
        expires_at = datetime.now(timezone.utc) + timedelta(hours=24.0)
    if conn is None:
        async with await psycopg.AsyncConnection.connect(DB_URL) as conn:
            return await insert_session(secret_hash, user_id, expires_at, conn)
    async with conn.cursor() as cur:
        await cur.execute(
            """
            INSERT INTO sessions (secret_hash, user_id, expires_at) VALUES (%s, %s, %s);
            """,
            (secret_hash, user_id, expires_at),
        )

    expires_in = int((expires_at - datetime.now(timezone.utc)).total_seconds())
    if expires_in > 0:
        await redis_save(
            f"session:{secret_hash}",
            json.dumps({"user_id": user_id, "expires_at": expires_at.isoformat()}),
            expires_in,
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


# &============================================ old token logic =============================================


@deprecated("Legacy UserContext token logic: use save_token with EncryptedToken instead")
async def save_token_old(user_context: UserContext, encrypted_token: str) -> bool:
    try:
        async with await psycopg.AsyncConnection.connect(DB_URL) as conn:
            async with conn.cursor() as cur:
                await cur.execute(
                    """
                    INSERT INTO tokens (username, email, token_json) VALUES (%s, %s, %s);
                    """,
                    (user_context.username, user_context.email, encrypted_token),
                )
        return True
    except Exception as e:
        lg.error(f"Error saving token for user {user_context.username}")
        log_exception(e)
        return False


@deprecated("Legacy UserContext token logic: writes the decrypted token to a file; use retrieve_token with an inbox email instead")
async def retrieve_token_old(user_context: UserContext) -> bool:
    """
    Retrieves token from Postgres, saves it to Redis, and writes the decrypted token to token.json.

    Returns: bool - True if token was retrieved from DB, False if not
    """
    try:
        encrypted_token = None
        async with await psycopg.AsyncConnection.connect(DB_URL) as conn:
            async with conn.cursor() as cur:
                await cur.execute(
                    "SELECT token_json FROM tokens WHERE username = %s AND email = %s LIMIT 1;",
                    (user_context.username, user_context.email),
                )
                row = await cur.fetchone()
                if row:
                    encrypted_token = row[0]

        if not encrypted_token:
            return False

        # Save to Redis
        redis_key = f"token:{user_context.username}:{user_context.email}"
        await redis_save(redis_key, encrypted_token)

        filepath = save_token_file(user_context, encrypted_token)

        redis_path_key = f"path:{user_context.username}:{user_context.email}"
        await redis_save(redis_path_key, filepath)

        set_current_token(filepath)

        return True
    except Exception as e:
        lg.error(f"Error retrieving and saving token for user {user_context.username}")
        log_exception(e)
        return False


@deprecated("Legacy file-based token logic: writes the decrypted token to a file on disk")
def save_token_file(uctx: UserContext, encrypted_token: str):
    decrypted_token = decrypt(encrypted_token)

    filepath = os.path.join(PROJ_ROOT, "current_tokens", uctx.username, "token.json")
    os.makedirs(os.path.dirname(filepath), exist_ok=True)
    with open(filepath, "w") as f:
        f.write(decrypted_token)
    return filepath


@deprecated("Legacy UserContext token logic: checks the old token schema by username and email")
async def check_token_exists(user_context: UserContext) -> bool:
    """Checks if a token exists for the given user_context in both Postgres and Redis."""
    try:
        # Check in Postgres
        postgres_exists = False
        async with await psycopg.AsyncConnection.connect(DB_URL) as conn:
            async with conn.cursor() as cur:
                await cur.execute(
                    "SELECT EXISTS(SELECT 1 FROM tokens WHERE username = %s AND email = %s);",
                    (user_context.username, user_context.email),
                )
                row = await cur.fetchone()
                if row:
                    postgres_exists = row[0]

        if not postgres_exists:
            return False

        # Check in Redis
        redis_key = f"token:{user_context.username}:{user_context.email}"
        async with redis.Redis(host=REDIS_HOST, port=REDIS_PORT, db=REDIS_DB) as client:
            redis_exists = await client.exists(redis_key)

        return bool(redis_exists)
    except Exception as e:
        lg.error(f"Error checking token existence for user {user_context.username}")
        log_exception(e)
        return False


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


@deprecated("Legacy UserContext token logic")
async def redis_retrieve_path(user_context: UserContext) -> bytes | str | None:
    async with redis.Redis(host=REDIS_HOST, port=REDIS_PORT, db=REDIS_DB) as client:
        return await client.get(f"path:{user_context.username}:{user_context.email}")


@deprecated("Legacy UserContext token logic")
async def redis_retrieve_token(user_context: UserContext) -> bytes | str | None:
    async with redis.Redis(host=REDIS_HOST, port=REDIS_PORT, db=REDIS_DB) as client:
        return await client.get(f"token:{user_context.username}:{user_context.email}")


@deprecated("Legacy file-based token logic: overwrites the shared TOKEN file with the given token path")
def set_current_token(token_path: str):
    shutil.move(token_path, TOKEN)


# &============================================ Messages =============================================


async def save_msg_ids(message_id: str, user_context: UserContext, labels: list[Labels] = []) -> bool:
    """Saves a message ID and its metadata to the email_ids table."""
    created = datetime.now(timezone.utc)
    try:
        async with await psycopg.AsyncConnection.connect(DB_URL) as conn:
            async with conn.cursor() as cur:
                await cur.execute(
                    """
                    INSERT INTO email_ids (created, account, email, labels, messageId)
                    VALUES (%s, %s, %s, %s, %s)
                    ON CONFLICT (messageId) DO UPDATE SET
                        created = EXCLUDED.created,
                        account = EXCLUDED.account,
                        email = EXCLUDED.email,
                        labels = EXCLUDED.labels;
                    """,
                    (created, user_context.username, user_context.email, labels, message_id),
                )
        return True
    except Exception as e:
        lg.error(f"Error saving to email_ids {message_id}")
        log_exception(e)
        return False


async def get_msg_ids(
    account: str | None = None,
    email: str | None = None,
    labels: List[str] | None = None,
) -> List[dict] | None:
    """Retrieves all rows from email_ids with optional filters for account, email, and labels."""
    query = "SELECT * FROM email_ids"
    params = []
    where = []

    if account:
        where.append("account = %s")
        params.append(account)
    if email:
        where.append("email = %s")
        params.append(email)
    if labels:
        where.append("labels @> %s")
        params.append(labels)

    if where:
        query += " WHERE " + " AND ".join(where)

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


async def save_message(message: Message, usr_ctx: UserContext) -> Message | None:
    """Saves a Message model instance and its parsed headers/metadata to the emails table."""
    try:
        gmail_msg = GmailMessage(message)
        name, email = gmail_msg.get_sender()
        subject = gmail_msg.get_subject()
        received_email = usr_ctx.email

        internal_date = message.internal_date or None

        additional = message.additional or {}

        async with await psycopg.AsyncConnection.connect(DB_URL) as conn:
            async with conn.cursor() as cur:
                await cur.execute(
                    """
                    INSERT INTO emails (
                        id, label_ids, payload, internal_date,
                        received_email, sender_email, sender_name, subject,
                        additional
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (id) DO UPDATE SET
                        label_ids = EXCLUDED.label_ids,
                        payload = EXCLUDED.payload,
                        internal_date = EXCLUDED.internal_date,
                        received_email = EXCLUDED.received_email,
                        sender_email = EXCLUDED.sender_email,
                        sender_name = EXCLUDED.sender_name,
                        subject = EXCLUDED.subject,
                        additional = EXCLUDED.additional;
                    """,
                    (
                        message.id,
                        message.label_ids,
                        json.dumps(message.payload.model_dump()),
                        internal_date,
                        received_email,
                        email,
                        name,
                        subject,
                        json.dumps(additional),
                    ),
                )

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


async def get_msg(message_id: str) -> Union[Message, None]:
    """Retrieves a Message model instance from the emails table by its ID."""
    try:
        async with await psycopg.AsyncConnection.connect(DB_URL) as conn:
            async with conn.cursor() as cur:
                await cur.execute(
                    """
                    SELECT id, label_ids, payload, internal_date, 
                           received_email, sender_email, sender_name, subject, 
                           additional
                    FROM emails 
                    WHERE id = %s
                    """,
                    (message_id,),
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


async def get_unsubscribe_msgs(account: str, email: str | None = None, oldest: datetime | None = None) -> List[Message]:
    # TODO
    """Retrieves all messages that have a header with name 'List-Unsubscribe'."""
    params = [account]
    query = """
    SELECT e.id, e.label_ids, e.payload, e.internal_date,
           e.received_email, e.sender_email, e.sender_name, e.subject,
           e.additional
    FROM emails e
    JOIN email_ids id ON e.id = id.messageId
    WHERE id.account = %s AND EXISTS (
        SELECT 1 FROM jsonb_array_elements(e.payload->'headers') h
        WHERE LOWER(h->>'name') = 'list-unsubscribe'
    )
    """

    if email:
        query += " AND id.email = %s"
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
    username: str,
    email: str | None = None,
    sender_email: str | None = None,
    sender_name: str | None = None,
    label: str | None = None,
    from_date: datetime | None = None,
    to_date: datetime | None = None,
    limit: int = 50,
) -> List[dict]:
    """Retrieves emails matching various filter conditions for a specific account."""
    query = "SELECT id, label_ids, internal_date, received_email, sender_email, subject, additional FROM emails WHERE id IS NOT NULL"
    params = []

    if email:
        query += " AND received_email = %s"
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
        lg.error(f"Error fetching emails for account {username}")
        log_exception(e)
        return []
