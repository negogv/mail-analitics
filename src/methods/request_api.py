import asyncio
from typing import List, Tuple, Union

from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import Resource, build
from negogv_log import log_exception
from pydantic import ValidationError
from rich import print

from src.base import CREDENTIALS, SCOPES, build_gmail_service, lg
from src.db.queries import get_stored_message_ids, get_unsynced_msg_ids, save_message, save_msg_ids
from src.models import InboxContext, Labels, Message


async def google_auth(*, select_account: bool = False) -> Tuple[Credentials, str]:
    # TODO: why it's local server, change on deploy
    """
    Runs google authorization and saves new token to Postgres and Redis

    Returns: Tuple[Credentials, str] - tuple with the credentials and an email for the credentials
    """

    def authorize() -> Tuple[Credentials, str]:
        flow = InstalledAppFlow.from_client_secrets_file(CREDENTIALS, SCOPES)
        prompt = "select_account consent" if select_account else "consent"
        usr_creds = flow.run_local_server(port=9000, access_type="offline", prompt=prompt)
        service = build("gmail", "v1", credentials=usr_creds)
        usr_email = service.users().getProfile(userId="me").execute()["emailAddress"]
        if not usr_email:
            raise RuntimeError("Google profile returned no email address")
        return usr_creds, usr_email

    return await asyncio.to_thread(authorize)


async def update_msgs_list(service: Resource, inbox: InboxContext, labels: List[Labels], num_days: int = 30) -> Tuple[bool, List[str]]:
    page_token = None

    # go thru inbox until end(number of days)
    msg_ids = []  # count all retrieved msgs
    try:
        while True:
            list_request = (
                service.users()  # type: ignore
                .messages()
                .list(userId="me", labelIds=labels, q=f"newer_than:{num_days}d", pageToken=page_token)
            )
            results = await asyncio.to_thread(list_request.execute)

            messages = results.get("messages", [])
            for msg in messages:
                if not await save_msg_ids(msg["id"], inbox, labels):
                    return False, msg_ids
                msg_ids.append(msg.get("id"))

            page_token = results.get("nextPageToken")

            if not page_token:
                break

        lg.info(f"Updated messages for inbox {inbox.inbox_id}")
        return True, msg_ids
    except Exception as e:
        lg.error(f"An error occurred while updating messages for inbox {inbox.inbox_id}")
        log_exception(e)
        return (False, msg_ids)


async def get_msg(service: Resource, message_id: str, inbox: InboxContext, *, insert_only: bool = False) -> Union[Message, None]:
    """
    Args:
        message_id (str): message id from service.users.messages.list
        inbox (InboxContext): The authenticated owner and inbox being synchronized.
    """

    get_request = service.users().messages().get(userId="me", id=message_id, format="full")  # type: ignore
    message = await asyncio.to_thread(get_request.execute)

    msg_inst = None
    try:
        msg_inst = Message(**message)

        msg_inst = await save_message(msg_inst, inbox, insert_only=insert_only)
    except ValidationError as val_err:
        lg.error("Failed to validate Message payload")
        lg.debug(f"{message['id']}")
        print("\n")
        log_exception(val_err)
    except Exception as exc:
        lg.error("Some shit occurred while getting instance from api")
        log_exception(exc)

    return msg_inst


async def add_inbox_emails(service: Resource, inbox: InboxContext, limit: int) -> tuple[bool, int]:
    labels: list[Labels] = ["INBOX"]
    added_ids = set()
    page_token = None
    while True:
        request = service.users().messages().list(userId="me", labelIds=labels, maxResults=500, pageToken=page_token)
        page = await asyncio.to_thread(request.execute)
        message_ids = [message["id"] for message in page.get("messages", [])]
        stored_ids = await get_stored_message_ids(inbox, message_ids) if message_ids else set()

        for message_id in message_ids:
            if message_id in stored_ids or message_id in added_ids:
                continue
            if not await save_msg_ids(message_id, inbox, labels):
                return False, len(added_ids)
            if await get_msg(service, message_id, inbox, insert_only=True) is None:
                # Another sync may have stored this message after the page was checked.
                if message_id in await get_stored_message_ids(inbox, [message_id]):
                    continue
                return False, len(added_ids)
            added_ids.add(message_id)
            if len(added_ids) == limit:
                return True, len(added_ids)

        page_token = page.get("nextPageToken")
        if not page_token:
            return True, len(added_ids)


async def retrieve_msg_list(service: Resource, msg_ids: List[str], inbox: InboxContext):
    try:
        for id in msg_ids:
            await get_msg(service, id, inbox)
    except Exception as exc:
        lg.error("Error on retrieving big list om msgs")
        log_exception(exc)
        return None


async def sync_unsynced_details(inbox: InboxContext):
    try:
        missing_ids = await get_unsynced_msg_ids(inbox.inbox_id)
        if not missing_ids:
            return True
        service = await build_gmail_service(inbox.inbox_id, inbox.email)
        lg.info(f"Background task: syncing details for {len(missing_ids)} emails in inbox {inbox.inbox_id}")
        for msg_id in missing_ids:
            await get_msg(service, msg_id, inbox)
        return True
    except Exception as e:
        lg.error(f"Failed to sync missing messages for inbox {inbox.inbox_id}")
        log_exception(e)
        return
