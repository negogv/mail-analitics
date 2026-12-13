import asyncio
from typing import List

import numpy as np
import pandas as pd
from environs import env
from rich.console import Console
from rich.markup import escape
from rich.table import Table
from rich.text import Text

from src.db.queries import get_emails_for_analytics, get_user_id_by_email

# Configure Pandas to show ALL rows and columns without truncation
pd.set_option("display.max_rows", None)
pd.set_option("display.max_columns", None)
pd.set_option("display.width", 1000)
pd.set_option("display.max_colwidth", None)


def get_message_header(payload: dict, name: str) -> str | None:
    name = name.casefold()
    for header in reversed(payload.get("headers") or []):
        if header["name"].casefold() == name:
            return header["value"]
    return None


class Analytics:
    """
    Provides analytical methods for processing email data using Pandas.
    """

    def __init__(self, user_id: int, inbox_emails: List[str] | None = None):
        """Queries Postgres and returns a Pandas DataFrame containing emails data."""

        rows = asyncio.run(get_emails_for_analytics(user_id, inbox_emails))
        df = pd.DataFrame(
            rows,
            columns=[
                "id",
                "label_ids",
                "payload",
                "internal_date",
                "received_email",
                "sender_email",
                "sender_name",
                "subject",
                "additional",
            ],
        )
        df["internal_date"] = pd.to_datetime(df["internal_date"])
        self.df = df

    def get_top_senders(self, limit: int = 10) -> pd.Series:
        """Returns the most frequent email senders."""
        return self.df["sender_email"].value_counts().head(limit)

    def get_emails_per_day(self) -> pd.Series:
        """Returns a count of emails received per day."""
        return self.df.groupby(self.df["internal_date"].dt.date).size()

    def get_label_distribution(self) -> pd.Series:
        """Returns the distribution of Gmail labels across emails."""
        return self.df.explode("label_ids")["label_ids"].value_counts()

    def identify_newsletters(self):
        """Returns a DataFrame with Unsubscribe links and corresponding sender names"""
        data_list = []
        for message in self.df.itertuples(index=False):
            if link := get_message_header(message.payload, "List-Unsubscribe"):
                data_list.append({"link": link, "name": message.sender_name})

        retrieved_df = pd.DataFrame(data_list, columns=["link", "name"])

        anal_links = retrieved_df.groupby(["name"]).agg(links=("link", lambda x: list(x.unique()))).reset_index()

        # =================== filter by volume ===================

        newsletters = self.df[["id", "label_ids", "sender_name", "sender_email"]].copy()
        # filter the frame
        newsletters = newsletters[newsletters["sender_name"].isin(retrieved_df["name"])]

        newsletters["is_read"] = newsletters["label_ids"].apply(lambda labels: "UNREAD" not in (labels or []))

        sender_stats = (
            newsletters.groupby(["sender_name", "sender_email"])
            .agg(total_received=("id", "count"), total_read=("is_read", "sum"))
            .reset_index()
        )

        sender_stats["read_percentage"] = np.round((sender_stats["total_read"] / sender_stats["total_received"]) * 100, 2)

        unsubscribe_recommendations = sender_stats[sender_stats["total_received"] >= 4].sort_values(
            by=["read_percentage", "total_received"], ascending=[True, False]
        )
        return unsubscribe_recommendations, anal_links

    def common_senders(self):
        dafr = self.df[["sender_email", "sender_name", "received_email"]].copy()

        common_senders = dafr.groupby(["sender_email", "sender_name"]).agg(
            total_receivers=("received_email", "nunique"), receivers_list=("received_email", lambda x: list(x.unique()))
        )
        common_senders = (
            common_senders[common_senders["total_receivers"] >= 2].sort_values(by="total_receivers", ascending=False).reset_index()
        )

        return common_senders


def print_series_as_table(series: pd.Series, title: str, name_col: str, val_col: str, color: str = "cyan"):
    table = Table(title=title, show_header=True, header_style=f"bold {color}", expand=True)
    table.add_column(name_col, style="bold")
    table.add_column(val_col, justify="right")

    for idx, val in series.items():
        table.add_row(str(idx), str(val))

    Console().print(table)
    print()


def print_df_as_table(df: pd.DataFrame, title: str, color: str = "magenta", caption: str | None = None, *, numbered: bool = False):
    if df.empty:
        Console().print(f'\nThere is no available data for the table "[underline]{escape(title)}[/]"\n', style="yellow", highlight=False)
        return
    table = Table(title=title, caption=caption, show_header=True, header_style=f"bold {color}", show_lines=True, expand=True)
    has_sender = "sender_name" in df.columns and "sender_email" in df.columns
    columns = [col for col in df.columns if not (has_sender and col in ("sender_name", "sender_email"))]
    labels = {
        "total_received": "Received",
        "total_read": "Marked as read",
        "read_percentage": "Read rate",
        "total_receivers": "Inboxes",
        "receivers_list": "Received by",
    }
    if numbered:
        table.add_column("#", justify="right", style="cyan")
    if has_sender:
        table.add_column("Sender", overflow="fold")
    for col in columns:
        justify = "right" if col in ("total_received", "total_read", "read_percentage", "total_receivers") else "left"
        table.add_column(labels.get(col, col.replace("_", " ").title()), justify=justify, overflow="fold")

    for number, (_, row) in enumerate(df.iterrows(), start=1):
        values = [str(number)] if numbered else []
        if has_sender:
            sender = Text(str(row["sender_name"]))
            sender.append("\n" + str(row["sender_email"]), style="dim")
            values.append(sender)
        for col in columns:
            if col == "read_percentage":
                values.append(Text(f"{row[col]:.2f}%"))
            elif col == "receivers_list":
                values.append(Text("\n".join(str(email) for email in row[col])))
            else:
                values.append(Text(str(row[col])))
        table.add_row(*values)

    Console().print(table)
    print()


def print_subscriptions_to_review(analytics: Analytics) -> None:
    unsubscribe_df, _ = analytics.identify_newsletters()
    print_df_as_table(
        unsubscribe_df,
        "Subscriptions to review",
        "magenta",
        caption="Senders with at least 4 messages, sorted by read rate. Counts include all messages from detected sender names.",
    )


def print_shared_senders(analytics: Analytics) -> None:
    print_df_as_table(analytics.common_senders(), "Senders shared across inboxes", "magenta")


if __name__ == "__main__":
    EMAIL_1 = env.str("EMAIL_1")
    EMAIL_2 = env.str("EMAIL_2")
    EMAIL_3 = env.str("EMAIL_3")

    user_id = asyncio.run(get_user_id_by_email(EMAIL_1))
    if user_id is None:
        raise SystemExit("No registered user owns EMAIL_1; log in through POST /auth/login first")

    anal = Analytics(user_id, [EMAIL_1, EMAIL_2, EMAIL_3])

    console = Console()
    console.print()
    console.rule("[bold green]Gmail Mail Analytics[/bold green]", style="blue")
    console.print()

    # top_senders = anal.get_top_senders(limit=100)
    # print_series_as_table(top_senders, "Top Email Senders", "Sender Email", "Count", "cyan")

    print_subscriptions_to_review(anal)
    print_shared_senders(anal)
