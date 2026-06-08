import os
import json
import shutil
import psycopg
import psycopg.rows
import redis.asyncio as redis
from typing import List, Union
from datetime import datetime, timezone

from src.methods.crypt import decrypt
from src.methods.handle_msgs import GmailMessage
from src.models import Labels, Message, EmailId, UserContext
from src.base import DB_URL, lg, log_exception, REDIS_HOST, REDIS_PORT, REDIS_DB, PROJ_ROOT, TOKEN


# &============================================ Tokens =============================================


async def save_token(user_context: UserContext, encrypted_token: str) -> bool:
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


async def retrieve_token(user_context: UserContext) -> bool:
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


def save_token_file(uctx: UserContext, encrypted_token: str):
    decrypted_token = decrypt(encrypted_token)

    filepath = os.path.join(PROJ_ROOT, "current_tokens", uctx.username, "token.json")
    os.makedirs(os.path.dirname(filepath), exist_ok=True)
    with open(filepath, "w") as f:
        f.write(decrypted_token)
    return filepath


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


async def redis_retrieve_path(user_context: UserContext) -> bytes | str | None:
    async with redis.Redis(host=REDIS_HOST, port=REDIS_PORT, db=REDIS_DB) as client:
        return await client.get(f"path:{user_context.username}:{user_context.email}")


async def redis_retrieve_token(user_context: UserContext) -> bytes | str | None:
    async with redis.Redis(host=REDIS_HOST, port=REDIS_PORT, db=REDIS_DB) as client:
        return await client.get(f"token:{user_context.username}:{user_context.email}")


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
        message.sent_at = internal_date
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
