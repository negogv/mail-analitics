import os
import re
import json
import base64
from typing import List, Tuple, Union

from src.base import lg
from src.models import Message, MessagePart


def deserialize_msg(msg_path: str) -> Message:
    """Deserializes a JSON message file into a Message model instance."""
    with open(msg_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    return Message(**data)


class GmailMessage:
    def __init__(self, message: Union[str, Message]):
        if isinstance(message, str):
            if not os.path.exists(message):
                lg.error(f"Path for the message does not exist: {message}")
                self.msg = None
            else:
                self.msg = deserialize_msg(message)
        elif isinstance(message, Message):
            self.msg = message
        else:
            lg.error("Invalid message type provided to GmailMessage")
            self.msg = None

    def get_sender(self) -> Tuple[str, str]:
        """Returns a tuple (name, email) of the sender."""
        if not self.msg or not self.msg.payload or not self.msg.payload.headers:
            return ("Unknown", "unknown")

        sender_header = next((item for item in self.msg.payload.headers if item.name == "From"), None)
        if not sender_header:
            lg.error("No sender header ('From') found in the message")
            return ("Unknown", "unknown")

        sender = sender_header.value
        pattern = r"^(?P<name>.*?)\s*<(?P<email>[^>]+)>$"
        match = re.search(pattern, sender)

        if match:
            name = match.group("name").strip()
            email = match.group("email").strip()
            return (name, email)

        # Fallback if the sender format doesn't match name <email> (e.g. just email address)
        if "@" in sender:
            return (sender.strip(), sender.strip())
        return ("Unknown", sender.strip())

    def get_subject(self) -> str:
        """Returns the subject of the message."""
        if not self.msg or not self.msg.payload or not self.msg.payload.headers:
            return "Unknown"

        subject_header = next((item for item in self.msg.payload.headers if item.name == "Subject"), None)
        if not subject_header:
            lg.debug(f"No subject header found in message ID: {self.msg.id}")
            return "Unknown"
        return subject_header.value

    def get_date(self) -> str:
        """Returns the raw date string from headers."""
        if not self.msg or not self.msg.payload or not self.msg.payload.headers:
            return "Unknown"

        date_header = next((item for item in self.msg.payload.headers if item.name == "Date"), None)
        if not date_header:
            lg.debug(f"No date header found in message ID: {self.msg.id}")
            return "Unknown"
        return date_header.value

    def get_msg_text(self) -> str:
        """Extracts and decodes the body text from a Gmail message object."""
        if not self.msg or not self.msg.payload:
            return ""

        payload = self.msg.payload
        if payload.mimeType.startswith("multipart"):
            parts = payload.parts
            if parts:
                res = self.parse_text(parts)
                return res[0] if res else ""
        else:
            # Singlepart message
            res = self.parse_text([payload])
            return res[0] if res else ""

        return ""

    @staticmethod
    def parse_text(parts: List[MessagePart]) -> Union[Tuple[str, str], None]:
        """Recursively loops through message parts to find text/plain or text/html.

        Returns a tuple of (content, mime_type) if found, otherwise None.
        """
        html_text = ""

        for part in parts:
            mime_type = part.mimeType
            body = part.body
            data = body.data

            if data and not part.filename:
                # Add padding characters if base64 length is not a multiple of 4
                padded_data = data + "=" * ((4 - len(data) % 4) % 4)
                try:
                    decoded_data = base64.urlsafe_b64decode(padded_data).decode("utf-8")
                except Exception as e:
                    lg.error(f"Error decoding base64 data: {e}")
                    continue

                if mime_type == "text/plain":
                    return decoded_data, mime_type
                elif mime_type == "text/html":
                    html_text = decoded_data

            if hasattr(part, "parts") and part.parts:
                nested_res = GmailMessage.parse_text(part.parts)
                if nested_res:
                    return nested_res

        return (html_text, "text/html") if html_text else None
