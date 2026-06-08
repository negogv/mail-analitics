import os
import json
import psycopg
import psycopg.rows
import redis.asyncio as redis
from typing import List, Union
from datetime import datetime, timezone

from src.methods.crypt import decrypt
from src.models import Labels, Message, EmailId
from src.base import DB_URL, UserContext, lg, log_exception, REDIS_HOST, REDIS_PORT, REDIS_DB, PROJ_ROOT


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


async def get_token(user_context: UserContext) -> bool:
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

        decrypted_token = decrypt(encrypted_token)

        filepath = os.path.join(PROJ_ROOT, "current_tokens", user_context.username, "token.json")
        os.makedirs(os.path.dirname(filepath), exist_ok=True)
        with open(filepath, "w") as f:
            f.write(decrypted_token)

        redis_path_key = f"path:{user_context.username}:{user_context.email}"
        await redis_save(redis_path_key, filepath)

        return True
    except Exception as e:
        lg.error(f"Error retrieving and saving token for user {user_context.username}")
        log_exception(e)
        return False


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


async def redis_retrieve(user_context: UserContext) -> bytes | str | None:
    """Retrieves a key-value pair to Redis."""
    async with redis.Redis(host=REDIS_HOST, port=REDIS_PORT, db=REDIS_DB) as client:
        return await client.get(f"token:{user_context.username}:{user_context.email}")


async def redis_retrieve_token(user_context: UserContext) -> bytes | str | None:
    """Retrieves a key-value pair to Redis."""
    async with redis.Redis(host=REDIS_HOST, port=REDIS_PORT, db=REDIS_DB) as client:
        return await client.get(f"token:{user_context.username}:{user_context.email}")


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


async def save_message(message: Message):
    """Saves a Message model instance and its parsed headers/metadata to the emails table."""
    try:
        from src.methods.handle_msgs import GmailMessage
        from datetime import datetime, timezone

        gmail_msg = GmailMessage(message)
        name, email = gmail_msg.get_sender()
        subject = gmail_msg.get_subject()

        # Check for unsubscribe header
        has_unsubscribe = any(
            h.name.lower() == "list-unsubscribe"
            for h in (message.payload.headers or [])
        )

        # Parse body character count
        body_text = gmail_msg.get_msg_text()
        body_char_count = len(body_text) if body_text else 0

        # Convert internalDate (epoch ms) to timestamp
        sent_at = datetime.fromtimestamp(int(message.internalDate) / 1000, tz=timezone.utc)

        async with await psycopg.AsyncConnection.connect(DB_URL) as conn:
            async with conn.cursor() as cur:
                await cur.execute(
                    """
                    INSERT INTO emails (
                        id, threadId, label_ids, snippet, payload, 
                        sizeEstimate, historyId, internalDate,
                        sender_email, sender_name, subject, 
                        has_unsubscribe, body_char_count, sent_at
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (id) DO UPDATE SET
                        threadId = EXCLUDED.threadId,
                        label_ids = EXCLUDED.label_ids,
                        snippet = EXCLUDED.snippet,
                        payload = EXCLUDED.payload,
                        sizeEstimate = EXCLUDED.sizeEstimate,
                        historyId = EXCLUDED.historyId,
                        internalDate = EXCLUDED.internalDate,
                        sender_email = EXCLUDED.sender_email,
                        sender_name = EXCLUDED.sender_name,
                        subject = EXCLUDED.subject,
                        has_unsubscribe = EXCLUDED.has_unsubscribe,
                        body_char_count = EXCLUDED.body_char_count,
                        sent_at = EXCLUDED.sent_at;
                    """,
                    (
                        message.id,
                        message.threadId,
                        message.labelIds,
                        message.snippet,
                        json.dumps(message.payload.model_dump()),
                        message.sizeEstimate,
                        message.historyId,
                        message.internalDate,
                        email,
                        name,
                        subject,
                        has_unsubscribe,
                        body_char_count,
                        sent_at
                    ),
                )
        return True
    except Exception as e:
        lg.error(f"Error saving message {message.id}: {e}")
        log_exception(e)
        return False


async def get_msg(message_id: str) -> Union[Message, None]:
    """Retrieves a Message model instance from the emails table by its ID."""
    try:
        async with await psycopg.AsyncConnection.connect(DB_URL) as conn:
            async with conn.cursor() as cur:
                await cur.execute(
                    """
                    SELECT id, threadId, label_ids, snippet, payload, 
                           sizeEstimate, historyId, internalDate 
                    FROM emails 
                    WHERE id = %s
                    """,
                    (message_id,),
                )
                row = await cur.fetchone()
                if row:
                    return Message(
                        id=row[0],
                        threadId=row[1],
                        labelIds=row[2],
                        snippet=row[3],
                        payload=row[4],  # psycopg 3 automatically deserializes JSONB to dict
                        sizeEstimate=row[5],
                        historyId=row[6],
                        internalDate=row[7],
                    )
    except Exception as e:
        lg.error(f"Error retrieving message {message_id}: {e}")
        log_exception(e)
    return None


async def get_unsubscribe_msgs(account: str, email: str | None = None, oldest: datetime | None = None) -> List[Message]:
    """Retrieves all messages that have a header with name 'List-Unsubscribe'."""
    # TODO: Get all the ids from this user from email_ids table and then use them in query here

    params = [account]
    query = """
    SELECT id, threadId, label_ids, snippet, payload,
           sizeEstimate, historyId, internalDate
    FROM emails
    WHERE account = %s AND EXISTS (
        SELECT 1 FROM jsonb_array_elements(payload->'headers') h
        WHERE h->>'name' = 'List-Unsubscribe'
    )
    """

    if email:
        query += " AND email = %s"
        params.append(email)

    if oldest:
        query += " AND internalDate >= %s"
        params.append(str(oldest.timestamp() * 1000))

    try:
        instances = []
        async with await psycopg.AsyncConnection.connect(DB_URL) as conn:
            async with conn.cursor(row_factory=psycopg.rows.dict_row) as cur:
                await cur.execute(query, params)
                rows = await cur.fetchall()
                for row in rows:
                    instances.append(Message(**row))
        return instances
    except Exception as e:
        lg.error("Error fetching unsubscribe messages")
        log_exception(e)
        return []
