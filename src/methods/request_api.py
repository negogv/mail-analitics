from rich import print
from icecream import ic
from typing import Union
from negogv_log import log_exception
from pydantic import ValidationError
from googleapiclient.discovery import Resource

from src.db.queries import save_msg_ids
from src.base import UserContext, lg, Message


async def retrieve_inbox_list(service: Resource, user_context: UserContext, num_days: int = 30) -> bool:
    page_token = None

    # go thru inbox until end(number of days)
    try:
        while True:
            results = (
                service.users()  # type: ignore
                .messages()
                .list(userId="me", labelIds=["INBOX"], q=f"newer_than:{num_days}d", pageToken=page_token)
                .execute()
            )

            messages = results.get("messages", [])
            for msg in messages:
                await save_msg_ids(msg["id"], user_context, ["INBOX"])

            page_token = results.get("nextPageToken")

            if not page_token:
                break

        lg.info(f"Updated INBOX messages for user '{user_context.username}'")
        return True
    except Exception as e:
        lg.error(f"An error occurred while updating INBOX messages for user '{user_context.username}'")
        log_exception(e)
        return False


async def update_sent_msgs(service: Resource, user_context: UserContext, num_days: int = 30) -> bool:
    page_token = None

    try:
        while True:
            results = (
                service.users().messages().list(userId="me", labelIds=["SENT"], q=f"newer_than:{num_days}d", pageToken=page_token).execute()  # type: ignore
            )

            messages = results.get("messages", [])
            for msg in messages:
                await save_msg_ids(message_id=msg["id"], user_context=user_context, labels=["SENT"])

            page_token = results.get("nextPageToken")

            if not page_token:
                break

        lg.info(f"Updated sent messages for user '{user_context.username}'")
        return True
    except Exception as e:
        lg.error(f"An error occurred while updating sent messages for user '{user_context.username}'")
        log_exception(e)
        return False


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
