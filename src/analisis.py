from rich import print
from icecream import ic
from rich.table import Table
from rich.console import Console
from googleapiclient.discovery import Resource

from base import CURRENT_USER, SAVETO_PATH
from methods.handle_msgs import GmailMessage
from methods.request_api import get_inbox_list, get_msg


def show_inbox(service: Resource, num_days: int):
    inbox = get_inbox_list(service, num_days)
    # save inbox with timestamp

    with open("/home/negogv/Dev/mail-analitics/InboxIds.txt", "w", encoding="UTF-8") as file:
        file.write("\n".join(inbox))

    messages = []  # List[GmailMessage]
    for msg_id in inbox:
        # filepath = f"{SAVETO_PATH}/{CURRENT_USER}/inbox/{msg_id}.json"
        # msg = GmailMessage(get_msg(service, msg_id, save_to_file=filepath))
        msg = GmailMessage(get_msg(service, msg_id))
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
