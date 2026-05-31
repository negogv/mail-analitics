import base64
from rich import print
from icecream import ic
from negogv_log import log_exception
from googleapiclient.errors import HttpError

from base import get_service


# def get_messages_list():
def get_inbox_list():
    service = get_service()

    results = service.users().messages().list(userId="me", labelIds=["INBOX"], maxResults=50).execute()
    ic(results)
    messages = results.get("messages", [])
    ic(messages)

    with open("/home/negogv/Dev/mail-analitics/src/tmp/cposhtaa/inboxResults.json", "w") as f:
        f.write(str(results))
    with open("/home/negogv/Dev/mail-analitics/src/tmp/cposhtaa/inboxList.json", "w") as f:
        f.write(str(messages))

    if not messages:
        print("[red]No messages found :([/red]")
        return


def get_unread_list():
    service = get_service()

    results = service.users().messages().list(userId="me", labelIds=["UNREAD"], maxResults=50).execute()
    messages = results.get("messages", [])

    if not messages:
        print("[red]No messages found :([/red]")
        return


def get_msg(message_id: str, save_to_file: str | bool = False):
    """
    Args:
        message_id (str): message id from service.users.messages.list
        save_to_file (str | bool, optional): Location to save message as json file. Defaults to False and doesn't saves the json.
    """
    service = get_service()

    message = service.users().messages().get(userId="me", id=message_id, format="full").execute()

    if save_to_file:
        with open(save_to_file, "w") as f:
            f.write(str(message))

    return message


def get_msg_text(message_data):
    """Extracts and decodes the body text from a Gmail message object."""
    if not message_data:
        return None
    payload = message_data.get("payload", {})

    body = payload.get("body", {})
    if "data" in body:
        return base64.urlsafe_b64decode(body["data"]).decode("utf-8")

    parts = payload.get("parts", [])
    if parts:
        return parse_parts(parts)

    print("[orange] There is no text body in the message...[/]")


def parse_parts(parts):
    """Recursively loops through message parts to find text/plain or text/html."""
    html_text = ""

    for part in parts:
        mime_type = part.get("mimeType")
        body = part.get("body", {})
        data = body.get("data")

        # If the part has data, decode it
        if data:
            decoded_data = base64.urlsafe_b64decode(data).decode("utf-8")

            # Prefer plain text immediately if found
            if mime_type == "text/plain":
                return decoded_data
            elif mime_type == "text/html":
                html_text = decoded_data

        # If this part contains nested sub-parts, parse them recursively
        if "parts" in part:
            nested_result = parse_parts(part["parts"])
            if nested_result:
                return nested_result

    # Fallback to HTML if no plain text was found
    return html_text if html_text else None


def extract_text_id(msg_id: str, save_to_file: str | bool = False):
    """Extracts text with only a message id"""
    try:
        msg = get_msg(msg_id)
        text = get_msg_text(msg)
        if save_to_file:
            with open(save_to_file, "w") as f:
                f.write(text)

        return text
    except HttpError as http_err:
        print("[red] \nPizdets connectionu[/]\n")
        log_exception(http_err)
        return None
    except FileNotFoundError as file_err:
        print("[#1B2DB6] \nBro, check the path, os can't find it\n[/]")
        log_exception(file_err)
        return None
    except Exception as exc:
        print("[#FF8000 i] \nSome crazy shit happened and it's not working![/FF8000 i]\n")
        log_exception(exc)
        return None


def extract_text(msg, save_msg_to: str | None = False, save_ext_to: str | None = None):
    """Extracts text from message instance"""
    try:
        body = get_msg_text(msg)
        parts = msg["payload"]["parts"]

        ext = None
        if leng := len(parts) > 1:
            ext = []
            for i in leng:
                ext.append(i["mimeType"])
        else:
            pass
            # ? I actually don't know

        if save_msg_to:
            with open(save_msg_to, "w") as body_file:
                body_file.write(body)
        if save_ext_to:
            with open(save_ext_to, "w") as ext_file:
                ext_file.write(str(ext))

        return body
    except HttpError as http_err:
        print("[red] \nPizdets connectionu[/]\n")
        log_exception(http_err)
        return None
    except FileNotFoundError as file_err:
        print("[#1B2DB6] \nBro, check the path, os can't find it\n[/]")
        log_exception(file_err)
        return None
    except Exception as exc:
        print("[#FF8000 i] \nSome crazy shit happened and it's not working![/FF8000 i]\n")
        log_exception(exc)
        return None
