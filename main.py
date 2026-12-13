import asyncio
import os
import re
from http import HTTPStatus
from pathlib import Path
from urllib.parse import quote, urlencode

import keyring
import pandas as pd
from environs import env
from keyring.errors import KeyringError
from negogv_log import setup_logger
from requests.exceptions import RequestException
from rich.cells import cell_len
from rich.console import Console
from rich.markup import escape
from rich.prompt import Confirm, IntPrompt, Prompt
from rich.style import Style
from rich.text import Text

from src.analytics import Analytics, get_message_header, print_df_as_table
from src.db.queries import get_inbox_profile
from src.methods.helpers import delete_req, get_req, patch_req, post_req, print_choice

env.read_env()
LOGS = env.str("LOGS")
KEYRING_SERVICE = env.str("KEYRING_SERVICE")
SESSION_SECRET_KEY = env.str("SESSION_SECRET_KEY")

console = Console()
lg = setup_logger(LOGS)

# TODO: Create a choice between logging in as read-only or full-access


def clear_terminal() -> None:
    if console.is_terminal:
        console.file.write("\x1b[3J")
    console.clear()


def print_main_menu_header() -> None:
    logo_dir = Path(__file__).resolve().parent / "src" / "ascii_logo"
    for size in ("big", "middle", "small"):
        logo = (logo_dir / f"logo_{size}.txt").read_text(encoding="utf-8").rstrip("\n")
        if logo.strip() and max(cell_len(line) for line in logo.splitlines()) <= console.width:
            console.print(logo, markup=False, highlight=False, emoji=False, justify="center")
            break
    console.rule("Main menu")


def first_start() -> str | None:
    clear_terminal()
    while True:
        response = post_req("/auth/login")

        if response.status_code >= 300:
            lg.warning("Failed to log in the user")

            console.print("An error occured on login", style="red")
            print_choice(["Retry", "Exit app"])
            chc = Prompt.ask(">>>", choices=["1", "2"])
            match chc:
                case "1":
                    continue
                case "2":
                    return None
        break

    session_secret = response.cookies.get("session_secret")
    if not session_secret:
        lg.warning("Login response did not contain a session_secret cookie")
        console.print("An error occured on login", style="red")
        return None

    keyring.set_password(KEYRING_SERVICE, SESSION_SECRET_KEY, session_secret)
    return session_secret


def sender_review_screen(analytics: Analytics, stats: pd.DataFrame) -> None:
    sender = stats.iloc[0]
    messages = analytics.df.loc[
        (analytics.df["sender_email"] == sender["sender_email"]) & (analytics.df["sender_name"] == sender["sender_name"])
    ].sort_values("internal_date", ascending=False)
    if "total_receivers" not in stats:
        stats = stats.assign(total_receivers=messages["received_email"].nunique())

    clear_terminal()
    print_df_as_table(stats, "Sender review")

    for payload in messages["payload"]:
        header = get_message_header(payload, "List-Unsubscribe") or ""
        candidates = re.findall(r"<([^<>]+)>", header) or [header.strip()]
        url = next(
            (value for value in candidates if re.fullmatch(r"(?:https?://|mailto:)[^\s<>\x00-\x1f\x7f-\x9f]+", value, re.I)),
            None,
        )
        if url:
            console.print("[green italic]Unsubscribe link:[/]", Text(url, style=Style(link=url)), "\n")
            break

    inbox_email = messages.iloc[0]["received_email"]
    search = f"from:{sender['sender_email']}"
    for message in messages.itertuples(index=False):
        if message_id := (get_message_header(message.payload, "Message-ID") or "").strip("<> \t\r\n"):
            inbox_email = message.received_email
            search = f"rfc822msgid:{message_id}"
            break
    account = urlencode({"authuser": inbox_email})
    gmail_url = f"https://mail.google.com/mail/?{account}#search/{quote(search, safe='')}"
    console.print("[green italic]Search in Gmail link:[/]", Text(gmail_url, style=Style(link=gmail_url)))
    console.print("\nPress Enter to return to the sender list", style="italic underline")
    console.input()


def review_senders(analytics: Analytics, senders: pd.DataFrame, title: str, caption: str | None = None) -> None:
    while True:
        clear_terminal()
        print_df_as_table(senders, title, caption=caption, numbered=True)
        if senders.empty:
            console.print("\nPress Enter to return to the sender list", style="italic underline")
            console.input()
            return
        row = IntPrompt.ask(
            "Sender number (0 to go back)",
            choices=[str(number) for number in range(len(senders) + 1)],
            show_choices=False,
            console=console,
        )
        if row == 0:
            return
        sender_review_screen(analytics, senders.iloc[[row - 1]])


def subs_to_review_screen(profile: dict) -> None:
    analytics = Analytics(profile["user_id"])
    senders, _ = analytics.identify_newsletters()
    review_senders(
        analytics,
        senders,
        "Subscriptions to review",
        caption="Senders with at least 4 messages, sorted by read rate. Counts include all messages from detected sender names.",
    )


def shared_senders_screen(profile: dict) -> None:
    analytics = Analytics(profile["user_id"])
    review_senders(analytics, analytics.common_senders(), "Senders shared across inboxes")


def add_emails_screen(inboxes: list[str], session_secret: str) -> bool:
    if not inboxes:
        console.print("No connected inboxes.", style="yellow")
        console.print("Press Enter to come back to My Profile", style="italic underline")
        console.input()
        return False

    while True:
        clear_terminal()
        console.rule("Add more emails to database")
        console.print("Choose an inbox")
        options = [escape(email) for email in inboxes] + ["Come back to My Profile"]
        print_choice(options)
        choice = IntPrompt.ask(">>>", choices=[str(number) for number in range(1, len(options) + 1)], show_choices=False, console=console)
        if choice == len(options):
            return False

        email = inboxes[choice - 1]
        clear_terminal()
        console.rule("Updating database")
        console.print(f"\n[blue italic]Selected inbox:[/] {escape(email)}\n")
        while True:
            count = IntPrompt.ask("How many emails would you like to add? (0 to come back)", console=console)
            if count >= 0:
                break
            console.print("Enter a positive number or 0 to come back.", style="yellow")
        if count:
            break

    clear_terminal()
    console.rule("Updating database")
    console.print("\nUpdating the database, please wait...\n", style="italic", highlight=False)
    try:
        response = patch_req("/update/inbox/add", params={"email": email, "limit": str(count)}, cookies={"session_secret": session_secret})
        added = response.json()["numOfMsgs"]
    except RequestException, KeyError:
        clear_terminal()
        console.rule("Updating database")
        console.print("\n[red]Unable to update the emails..[/]\n\n[italic underline]Press enter to come back to My Profile[/]")
        console.input()
        return False

    clear_terminal()
    console.rule("Updating database")
    if added:
        if added < count:
            console.print(f"\nAdded {added} of {count} requested emails.", style="italic")
        console.print(
            "\n[green]Emails are successfully added to the database.[/]\n\n[italic underline]Press Enter to come back to main menu[/]"
        )
    else:
        console.print("[red]No new emails were available to add.[/]\n[italic underline]Press Enter to come back to main menu[/]")
    console.input()
    return True


def add_inbox_screen(session_secret: str) -> None:
    clear_terminal()
    console.rule("Add an inbox to this account")
    console.print("Choose the Gmail account you want to connect in your browser.")
    try:
        patch_req("/auth/gtoken", cookies={"session_secret": session_secret})
    except RequestException as error:
        if error.response is not None and error.response.status_code == HTTPStatus.CONFLICT:
            console.print("\nThat inbox is already linked to another account.", style="red")
        else:
            clear_terminal()
            console.rule("Add an inbox to this account")
            console.print("\nUnable to connect the inbox.\n", style="red")
    else:
        clear_terminal()
        console.rule("Add an inbox to this account")
        console.print("\nInbox connected to this account.\n", style="green")
    console.print("Press Enter to return to My Profile.", style="italic underline")
    console.input()


def unlink_inbox_screen(session_secret: str) -> None:
    clear_terminal()
    console.rule("Unlink an inbox")
    cookies = {"session_secret": session_secret}
    try:
        inboxes = get_req("/auth/check", cookies=cookies).json()["inboxes"]
    except RequestException, KeyError:
        console.print("Unable to load your connected inboxes.", style="red")
        console.input("Press Enter to return to My Profile.")
        return

    if not inboxes:
        console.print("No connected inboxes.", style="yellow")
        console.input("Press Enter to return to My Profile.")
        return

    console.print("Choose an inbox to unlink")
    options = [escape(inbox["email"]) for inbox in inboxes] + ["Come back to My Profile"]
    print_choice(options)
    choice = IntPrompt.ask(">>>", choices=[str(number) for number in range(1, len(options) + 1)], show_choices=False, console=console)
    if choice == len(options):
        return

    inbox = inboxes[choice - 1]
    console.print(
        f"[yellow bold]This permanently deletes all emails stored by the app for[/yellow] {escape(inbox['email'])}.[/bold]", markup=False
    )
    if not Confirm.ask("Unlink this inbox?", default=False, console=console):
        return

    clear_terminal()
    try:
        delete_req(f"/auth/inboxes/{inbox['inbox_id']}", cookies=cookies)
    except RequestException as error:
        if error.response is not None and error.response.status_code == HTTPStatus.NOT_FOUND:
            console.print("\nThat inbox is no longer linked to this account.\n", style="yellow")
        else:
            console.print("\nUnable to unlink the inbox.\n", style="red")
    else:
        console.print("\nInbox unlinked and stored emails deleted.\n", style="green")
    console.print("Press Enter to return to My Profile.", style="italic underline")
    console.input()


def log_out(session_secret: str) -> bool:
    try:
        if keyring.get_password(KEYRING_SERVICE, SESSION_SECRET_KEY) == session_secret:
            keyring.delete_password(KEYRING_SERVICE, SESSION_SECRET_KEY)
    except KeyringError:
        lg.warning("Unable to remove the saved session from the keyring")
        console.print("[red]Unable to log out.[/]\n[italic underline]Press Enter to return to My Profile.[/]")
        console.input()
        return False

    clear_terminal()
    try:
        post_req("/auth/logout", cookies={"session_secret": session_secret})
    except RequestException:
        lg.warning("Unable to revoke the session on the server")
        console.print("Logged out on this PC. The server session could not be revoked.", style="yellow")
    else:
        console.print("Logged out.", style="green")
    console.print("Press Enter to continue.", style="italic underline")
    console.input()
    return True


def my_profile_screen(profile: dict, session_secret: str) -> bool:
    """Returns whether the user logged out."""
    while True:
        inboxes = asyncio.run(get_inbox_profile(profile["user_id"]))
        clear_terminal()
        console.rule("My Profile")
        console.print(f"[blue italic]User ID:[/] {profile['user_id']}\n")
        console.print("[blue italic]Connected inboxes:[/]")
        for email, last_update, email_count, latest_sender, latest_date, _ in inboxes:
            updated = f"{last_update:%Y-%m-%d %H:%M}" if last_update else "—"
            sender = latest_sender if latest_date and latest_sender else "—"
            console.print(  # fmt: skip
                f"    - [slate_blue3 bold]{escape(email)}[/]\n"  # fmt: skip
                f"        [cyan italic]Last update:[/] {updated}\n"  # fmt: skip
                f"        [cyan italic]Emails in database:[/] {email_count}\n"  # fmt: skip
                f"        [cyan italic]Last email from:[/] {escape(sender)}",  # fmt: skip
                highlight=False,  # fmt: skip
            )  # fmt: skip
        if not inboxes:
            console.print("    No connected inboxes.", style="yellow")
        console.print()
        # print_choice(
        #     ["Come back to main menu", "Add more emails to database", "Log out", "Add an inbox to this account", "Unlink an inbox"]
        # )
        print_choice(
            ["Add more emails to database", "Add an inbox to this account", "Unlink an inbox", "Log out", "Come back to main menu"]
        )
        match Prompt.ask(">>>", choices=["1", "2", "3", "4", "5"], console=console):
            case "1":
                if add_emails_screen([inbox[0] for inbox in inboxes], session_secret):
                    return False
            case "2":
                add_inbox_screen(session_secret)
            case "3":
                unlink_inbox_screen(session_secret)
            case "4":
                if log_out(session_secret):
                    return True
            case "5":
                return False


def main() -> None:
    try:
        session_secret = keyring.get_password(KEYRING_SERVICE, SESSION_SECRET_KEY)
        while True:
            if not session_secret:
                clear_terminal()
                print_main_menu_header()
                console.print("Press Enter to sign in with Google")
                console.input()
                session_secret = first_start()
                if session_secret is None:
                    clear_terminal()
                    console.print("See you soon!", style="blue")
                    return

            clear_terminal()
            print_main_menu_header()
            console.print()
            print_choice(["Subscriptions to review table", "Senders shared across inboxes", "My Profile"])
            console.print("\nCtrl+C to exit", style="grey62 italic")
            chc = Prompt.ask(">>>", choices=["1", "2", "3"])

            try:
                profile = get_req("/auth/check", cookies={"session_secret": session_secret}).json()
            except RequestException as error:
                if error.response is not None and error.response.status_code == HTTPStatus.UNAUTHORIZED:
                    session_secret = None
                    continue
                console.print("Unable to load your account.", style="red")
                console.print("\nPress Enter to return to the sender list", style="italic underline")
                console.input()
                continue

            clear_terminal()
            match chc:
                case "1":
                    subs_to_review_screen(profile)
                case "2":
                    shared_senders_screen(profile)
                case "3":
                    if my_profile_screen(profile, session_secret):
                        session_secret = None

    except KeyboardInterrupt:
        clear_terminal()
        console.print("See you soon!\n", style="blue italic", justify="center")


if __name__ == "__main__":
    os.environ["REQUESTS_CA_BUNDLE"] = str(Path(__file__).resolve().parent / ".certificates" / "manal-local.crt")
    clear_terminal()
    main()
