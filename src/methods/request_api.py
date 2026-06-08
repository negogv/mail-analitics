from rich import print
from negogv_log import log_exception
from pydantic import ValidationError
from typing import List, Tuple, Union
from googleapiclient.discovery import Resource
from google_auth_oauthlib.flow import InstalledAppFlow

from src.methods.crypt import encrypt
from src.models import Message, Labels
from src.db.queries import save_msg_ids
from src.base import UserContext, lg, SCOPES
from src.db.queries import save_token, redis_save


async def get_gtoken(user_context: UserContext) -> Tuple[bool, bool]:
    """
    Runs google authorization and saves new token to Postgres and Redis

    Returns: Tuple[bool, bool] - where first bool is wether token was saved to Postgres and second bool is wether token was saved to Redis
    """
    flow = InstalledAppFlow.from_client_secrets_file("credentials.json", SCOPES)
    dumped_token = flow.run_local_server(port=9000).to_json()
    encrypted_token = encrypt(dumped_token)

    redis_key = f"token:{user_context.username}:{user_context.email}"
    return await save_token(user_context, encrypted_token), await redis_save(redis_key, encrypted_token)


async def update_msgs_list(service: Resource, user_context: UserContext, labels: List[Labels], num_days: int = 30) -> Tuple[bool, int]:
    page_token = None

    # go thru inbox until end(number of days)
    i = 0  # count all retrieved msgs
    try:
        while True:
            results = (
                service.users()  # type: ignore
                .messages()
                .list(userId="me", labelIds=labels, q=f"newer_than:{num_days}d", pageToken=page_token)
                .execute()
            )

            messages = results.get("messages", [])
            for msg in messages:
                await save_msg_ids(msg["id"], user_context, labels)
                i += 1

            page_token = results.get("nextPageToken")

            if not page_token:
                break

        lg.info(f"Updated INBOX messages for user '{user_context.username}'")
        return True, i
    except Exception as e:
        lg.error(f"An error occurred while updating INBOX messages for user '{user_context.username}'")
        log_exception(e)
        return (False, i)


def get_msg(service: Resource, message_id: str, save_to_file: str | bool = False) -> Union[Message, None]:
    """
    Args:
        message_id (str): message id from service.users.messages.list
        save_to_file (str | bool, optional): Location to save message as json file. Defaults to False and doesn't saves the json.
    """

    message = service.users().messages().get(userId="me", id=message_id, format="full").execute()  # type: ignore

    if save_to_file:
        with open(save_to_file, "w") as f:
            f.write(str(message))

    msg_inst = None
    try:
        msg_inst = Message(**message)
    except ValidationError as val_err:
        lg.error("Failed to validate Message payload")
        lg.debug(f"{message['id']}")
        print("\n")
        log_exception(val_err)
    except Exception as exc:
        lg.error("Some shit occurred while getting instance from api")
        log_exception(exc)

    return msg_inst


async def sync_unsynced_details(service: Resource, user_context: UserContext):
    """
    Finds all email IDs that exist in email_ids but lack detailed data in emails,
    then fetches and saves them.
    """
    from src.db.queries import save_message
    from src.base import DB_URL
    import psycopg

    # 1. Fetch message IDs lacking detailed entries
    query = """
        SELECT messageId FROM email_ids 
        LEFT JOIN emails ON email_ids.messageId = emails.id 
        WHERE email_ids.account = %s AND email_ids.email = %s AND emails.id IS NULL;
    """

    missing_ids = []
    try:
        async with await psycopg.AsyncConnection.connect(DB_URL) as conn:
            async with conn.cursor() as cur:
                await cur.execute(query, (user_context.username, user_context.email))
                rows = await cur.fetchall()
                missing_ids = [row[0] for row in rows]
    except Exception as e:
        lg.error(f"Failed to query missing message IDs: {e}")
        return

    # 2. Fetch full payload from Gmail API and save it
    lg.info(f"Background task: syncing details for {len(missing_ids)} emails...")
    for msg_id in missing_ids:
        try:
            msg_obj = get_msg(service, msg_id)
            if msg_obj:
                await save_message(msg_obj)
        except Exception as e:
            lg.error(f"Failed to sync details for message {msg_id}: {e}")
