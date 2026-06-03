from typing import List

from icecream import ic
from rich.table import Table
from rich.console import Console
from googleapiclient.discovery import Resource

from src.db.queries import save_message
from src.methods.handle_msgs import GmailMessage
from src.methods.request_api import get_inbox_list, get_msg


def show_inbox(service: Resource, num_days: int = 7, inbox: List[str] | None = None):
    if not inbox:
        inbox = get_inbox_list(service, num_days)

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
