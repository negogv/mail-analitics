import json
import psycopg
import psycopg.rows
from icecream import ic
from typing import List, Union
from datetime import datetime, timezone

from src.models import Labels, Message, EmailId
from src.base import DB_URL, UserContext, lg, log_exception


async def save_token(user_context: UserContext, encrypted_token: str) -> bool:
    try:
        async with await psycopg.AsyncConnection.connect(DB_URL) as conn:
            async with conn.cursor() as cur:
                await cur.execute(
                    """
                    INSERT INTO tokens (username, email, token) VALUES (%s, %s, %s);
                    """,
                    (user_context.username, user_context.email, encrypted_token),
                )
        return True
    except Exception as e:
        lg.error(f"Error saving token for user {user_context.username}")
        log_exception(e)
        return False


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
                    # (created, CURRENT_USER, user_context.email, labels, message_id),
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
    """Saves a Message model instance to the emails table."""
    try:
        async with await psycopg.AsyncConnection.connect(DB_URL) as conn:
            async with conn.cursor() as cur:
                await cur.execute(
                    """
                    INSERT INTO emails (
                        id, threadId, label_ids, snippet, payload, 
                        sizeEstimate, historyId, internalDate
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (id) DO UPDATE SET
                        threadId = EXCLUDED.threadId,
                        label_ids = EXCLUDED.label_ids,
                        snippet = EXCLUDED.snippet,
                        payload = EXCLUDED.payload,
                        sizeEstimate = EXCLUDED.sizeEstimate,
                        historyId = EXCLUDED.historyId,
                        internalDate = EXCLUDED.internalDate;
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
