from rich import print
from icecream import ic
from typing import Union
from negogv_log import log_exception
from pydantic import ValidationError
from googleapiclient.discovery import Resource

import base as b
from db.queries import save_msg_ids


async def retrieve_inbox_list(service: Resource, num_days: int = 30) -> bool:
    page_token = None

    # go thru inbox until end(number of days)
    try:
        while True:
            results = (
                service.users()
                .messages()
                .list(userId="me", labelIds=["INBOX"], q=f"newer_than:{num_days}d", pageToken=page_token)
                .execute()
            )

            messages = results.get("messages", [])
            for msg in messages:
                save_msg_ids(msg["id"], ["INBOX"])

            page_token = results.get("nextPageToken")

            if not page_token:
                break

        b.lg.info(f"Updated INBOX messages for user '{b.CURRENT_USER}'")
        return True
    except Exception as e:
        b.lg.error(f"An error occurred while updating INBOX messages for user '{b.CURRENT_USER}'")
        log_exception(e)
        return False


def update_sent_msgs(service: Resource, num_days: int) -> bool:
    page_token = None

    try:
        while True:
            results = (
                service.users().messages().list(userId="me", labelIds=["SENT"], q=f"newer_than:{num_days}d", pageToken=page_token).execute()
            )

            messages = results.get("messages", [])
            for msg in messages:
                save_msg_ids(msg["id"], ["SENT"])

            page_token = results.get("nextPageToken")

            if not page_token:
                break

        b.lg.info(f"Updated sent messages for user '{b.CURRENT_USER}'")
        return True
    except Exception as e:
        b.lg.error(f"An error occurred while updating sent messages for user '{b.CURRENT_USER}'")
        log_exception(e)
        return False


def get_msg(service: Resource, message_id: str, save_to_file: str | bool = False) -> Union[b.Message, None]:
    """
    Args:
        message_id (str): message id from service.users.messages.list
        save_to_file (str | bool, optional): Location to save message as json file. Defaults to False and doesn't saves the json.
    """

    message = service.users().messages().get(userId="me", id=message_id, format="full").execute()

    if save_to_file:
        with open(save_to_file, "w") as f:
            f.write(str(message))

    msg_inst = None
    try:
        msg_inst = b.Message(**message)
    except ValidationError as val_err:
        b.lg.error("Failed to validate Message payload")
        b.lg.debug(f"{message['id']}")
        print("\n")
        log_exception(val_err)
    except Exception as exc:
        b.lg.error("Some shit occurred while getting instance from api")
        log_exception(exc)

    return msg_inst
