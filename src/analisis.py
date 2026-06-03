from typing import List

from icecream import ic
from rich.table import Table
from rich.console import Console
from datetime import datetime, timezone
from googleapiclient.discovery import Resource

from .db.queries import save_to_inbox, save_message
from base import CURRENT_USER, SAVETO_PATH
from methods.handle_msgs import GmailMessage
from methods.request_api import get_inbox_list, get_msg


def show_inbox(service: Resource, num_days: int = 7, inbox: List[str] | None = None):
    from tmp.tmp import inbox

    if not inbox:
        inbox = get_inbox_list(service, num_days)

        now = datetime.now(timezone.utc)
        for id in inbox:
            save_to_inbox(now, id)

    with open("/home/negogv/Dev/mail-analitics/InboxIds.txt", "w", encoding="UTF-8") as file:
        file.write("\n".join(inbox))

    messages = []  # List[GmailMessage]
    for msg_id in inbox:
        msg_obj = get_msg(service, msg_id)
        if msg_obj:
            save_message(msg_obj)
            msg = GmailMessage(msg_obj)
            messages.append(msg)

    table = Table(title=f"Inbox Messages (Last {num_days} days)")

    table.add_column("Subject", style="magenta", no_wrap=False)
    table.add_column("Sender Name", style="cyan")
    table.add_column("Sender Email", style="green")

    for msg in messages:
        subject = msg.get_subject()
        name, email = msg.get_sender()
        table.add_row(subject, name, email)

    console = Console()
    console.print(table)
