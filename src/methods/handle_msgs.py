import re
import os
import json
import base64

from rich import print
from icecream import ic
from typing import Tuple, Union
# from negogv_log import log_exception
# from googleapiclient.discovery import Resource
# from googleapiclient.errors import HttpError

import base as b


def deserialize_msg(msg_path: str) -> b.Message:
    with open(msg_path, "r") as f:
        data = json.load(f)
    return b.Message(**data)


class GmailMessage:
    def __init__(self, message: Union[str, b.Message]):
        if isinstance(message, str):
            if not os.path.exists(message):
                print("[red]Path for the message doesn't exists![/red]")
            self.msg = deserialize_msg(message)
        elif isinstance(message, b.Message):
            self.msg = message
        else:
            b.lg.error("Can't assign self.msg")
            print("[red]Error while working with message instance")

    def get_sender(self) -> Tuple[str, str]:
        """Returns a tuple (name, email)"""
        sender_header = next((item for item in self.msg.payload.headers if item.name == "From"), None)
        if not sender_header:
            b.lg.error("No sender in msg")
            return ("Unknown", "unknown")
        sender = sender_header.value

        pattern = r"^(?P<name>.*?)\s*<(?P<email>[^>]+)>$"

        match = re.search(pattern, sender)

        if match:
            name = match.group("name").strip()
            email = match.group("email")
            return (name, email)
        return ("Unknown", "Unknown")

    def get_subject(self) -> str:
        """Returns a tuple (name, email)"""
        subject_header = next((item for item in self.msg.payload.headers if item.name == "Subject"), None)
        if not subject_header:
            b.lg.error(f"No subject in msg. msg id: {self.msg.id}")
            return "Unknown"
        return subject_header.value

    def get_date(self) -> str:
        """Returns a tuple (name, email)"""
        subject_header = next((item for item in self.msg.payload.headers if item.name == "Date"), None)
        if not subject_header:
            b.lg.error(f"No date in msg. msg id: {self.msg.id}")
            return "Unknown"
        return subject_header.value

    def get_msg_text(self):
        """Extracts and decodes the body text from a Gmail message object."""
        if not self.msg:
            b.lg.error("No msg got")
            return None
        payload = self.msg.payload

        if payload.mimeType.startswith("multipart"):
            parts = payload.parts
            if parts:
                return self.parse_parts(parts)

        print("[orange] There is no text in the message...[/]")

    @staticmethod
    def parse_text(parts: b.MessagePart) -> Union[Tuple[str, str], None]:
        """Recursively loops through message parts to find text/plain or text/html. Returns (content, mime_type)."""
        html_text = ""

        for part in parts:
            mime_type = part.mimeType
            body = part.body
            data = body.data

            if data and not part.filename:
                padded_data = data + "=" * ((4 - len(data) % 4) % 4)
                decoded_data = base64.urlsafe_b64decode(padded_data).decode("utf-8")

                # TODO: remove logs
                if mime_type == "text/plain":
                    b.lg.debug("plain")
                    # TODO this shit doesn't work sometimes: msgs can have a "text/plain" part but data in it will be empty
                    return decoded_data, mime_type
                elif mime_type == "text/html":
                    b.lg.debug("html")
                    html_text = decoded_data

            # recursive parsing
            ic(part)
            if hasattr(part, "parts") and part.parts:
                nested_content, nested_mime = GmailMessage.parse_text(part.parts)
                if nested_content:
                    return nested_content, nested_mime

        return (html_text, "text/html") if html_text else None
