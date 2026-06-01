import json
from typing import List, Union

from rich import print
from icecream import ic
from negogv_log import log_exception
from pydantic import ValidationError
from googleapiclient.discovery import Resource

import base as b


def get_inbox_list(service: Resource, num_days: int) -> List:
    all_msg_ids = []
    page_token = None

    print("[blue] Fetching inbox messages from the last 7 days[/]")

    # go thru inbox until end(number of days)
    while True:
        results = (
            service.users().messages().list(userId="me", labelIds=["INBOX"], q=f"newer_than:{num_days}d", pageToken=page_token).execute()
        )

        messages = results.get("messages", [])
        ids = []
        for msg in messages:
            ids.append(msg["id"])
        all_msg_ids.extend(ids)

        page_token = results.get("nextPageToken")

        if not page_token:
            break

    b.lg.info(f"Total messages found: {len(all_msg_ids)}")
    ic(all_msg_ids)
    return all_msg_ids


def get_unread_list(service: Resource):
    results = service.users().messages().list(userId="me", labelIds=["UNREAD"], maxResults=50).execute()
    messages = results.get("messages", [])

    if not messages:
        print("[red]No messages found :([/red]")
        return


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
