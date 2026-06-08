from rich import print
from negogv_log import log_exception
from pydantic import ValidationError
from typing import List, Tuple, Union
from googleapiclient.discovery import Resource
from concurrent.futures import ThreadPoolExecutor
from google_auth_oauthlib.flow import InstalledAppFlow

from src.base import lg, SCOPES
from src.methods.crypt import encrypt
from src.models import Message, Labels, UserContext
from src.db.queries import save_token, redis_save, save_msg_ids, save_message, save_token_file

# Shared executor to limit the number of concurrent threads
SAVE_MSG_EXECUTOR = ThreadPoolExecutor(max_workers=5)


async def create_token(user_context: UserContext) -> str:
    """
    Runs google authorization and saves new token to Postgres and Redis

    Returns: str - filepath where the new token was saved
    """
    flow = InstalledAppFlow.from_client_secrets_file("credentials.json", SCOPES)
    dumped_token = flow.run_local_server(port=9000).to_json()
    encrypted_token = encrypt(dumped_token)

    redis_key = f"token:{user_context.username}:{user_context.email}"
    filepath = save_token_file(user_context, encrypted_token)

    if not await save_token(user_context, encrypted_token):
        lg.warning(f"Couldn't save a new token for {user_context.username} to Postgres")
    if not await redis_save(redis_key, encrypted_token):
        lg.warning(f"Couldn't save a new token for {user_context.username} to Redis")

    return filepath


async def update_msgs_list(
    service: Resource, user_context: UserContext, labels: List[Labels], num_days: int = 30
) -> Tuple[bool, List[str]]:
    page_token = None

    # go thru inbox until end(number of days)
    msg_ids = []  # count all retrieved msgs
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
                msg_ids.append(msg.get("id"))

            page_token = results.get("nextPageToken")

            if not page_token:
                break

        lg.info(f"Updated INBOX messages for user '{user_context.username}'")
        return True, msg_ids
    except Exception as e:
        lg.error(f"An error occurred while updating INBOX messages for user '{user_context.username}'")
        log_exception(e)
        return (False, msg_ids)


async def get_msg(service: Resource, message_id: str, uctx: UserContext) -> Union[Message, None]:
    """
    Args:
        message_id (str): message id from service.users.messages.list
        save_to_file (str | bool, optional): Location to save message as json file. Defaults to False and doesn't saves the json.
    """

    message = service.users().messages().get(userId="me", id=message_id, format="full").execute()  # type: ignore

    msg_inst = None
    try:
        msg_inst = Message(**message)

        await save_message(msg_inst, usr_ctx=uctx)
        #! threading.Thread(target=lambda: asyncio.run(save_message(msg_inst, usr_ctx=uctx))).start()
        #! SAVE_MSG_EXECUTOR.submit(lambda: asyncio.run(save_message(msg_inst, usr_ctx=uctx)))
    except ValidationError as val_err:
        lg.error("Failed to validate Message payload")
        lg.debug(f"{message['id']}")
        print("\n")
        log_exception(val_err)
    except Exception as exc:
        lg.error("Some shit occurred while getting instance from api")
        log_exception(exc)

    return msg_inst


async def retrieve_msg_list(service: Resource, msg_ids: List[str], uctx: UserContext):
    try:
        for id in msg_ids:
            await get_msg(service, id, uctx)
    except Exception as exc:
        lg.error("Error on retrieving big list om msgs")
        log_exception(exc)
        return None


async def sync_unsynced_details(service: Resource, user_context: UserContext):
    import psycopg
    from src.base import DB_URL

    query = """
        SELECT messageid 
        FROM email_ids eid
        WHERE NOT EXISTS (
            SELECT 1
            FROM emails em
            WHERE eid.messageId = em.id
        );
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

    lg.info(f"Background task: syncing details for {len(missing_ids)} emails...")
    for msg_id in missing_ids:
        await get_msg(service, msg_id, user_context)
        return True
