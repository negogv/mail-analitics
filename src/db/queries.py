import json
import psycopg
from datetime import datetime, timezone
from src.base import DB_URL, lg, log_exception, Message, CURRENT_USER


def save_msg_ids(message_id: str, labels: list[str] = None):
    """Saves a message ID and its metadata to the email_ids table."""
    created = datetime.now(timezone.utc)

    if labels is None:
        labels = []
    try:
        with psycopg.connect(DB_URL) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO email_ids (created, account, labels, messageId)
                    VALUES (%s, %s, %s, %s)
                    ON CONFLICT (messageId) DO UPDATE SET
                        created = EXCLUDED.created,
                        account = EXCLUDED.account,
                        labels = EXCLUDED.labels;
                    """,
                    (created, CURRENT_USER, labels, message_id),
                )
    except Exception as e:
        lg.error(f"Error saving to inbox {message_id}")
        log_exception(e)


def save_message(message: Message):
    """Saves a Message model instance to the emails table."""
    try:
        with psycopg.connect(DB_URL) as conn:
            with conn.cursor() as cur:
                cur.execute(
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
    except Exception as e:
        lg.error(f"Error saving message {message.id}: {e}")
        log_exception(e)


def get_message(message_id: str) -> Message | None:
    """Retrieves a Message model instance from the emails table by its ID."""
    try:
        with psycopg.connect(DB_URL) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT id, threadId, label_ids, snippet, payload, 
                           sizeEstimate, historyId, internalDate 
                    FROM emails 
                    WHERE id = %s
                    """,
                    (message_id,),
                )
                row = cur.fetchone()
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
