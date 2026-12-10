from typing import List
from warnings import deprecated

import numpy as np
import pandas as pd
import psycopg
from environs import env
from rich.console import Console
from rich.table import Table

from src.base import DB_URL
from src.models import UserContext

# Configure Pandas to show ALL rows and columns without truncation
pd.set_option("display.max_rows", None)
pd.set_option("display.max_columns", None)
pd.set_option("display.width", 1000)
pd.set_option("display.max_colwidth", None)


class Analytics:
    """
    Provides analytical methods for processing email data using Pandas.
    """

    @deprecated("Legacy UserContext logic: queries emails by uctx.email instead of a session-resolved user_id and its inboxes")
    def __init__(self, uctx: UserContext, sender_email: List[str] | None = None):
        """Queries Postgres and returns a Pandas DataFrame containing emails data."""

        if not sender_email:
            sender_email = [uctx.email]

        query = """
            SELECT
                id,
                label_ids,
                payload,
                internal_date,
                received_email,
                sender_email,
                sender_name,
                subject,
                additional
            FROM emails
            WHERE received_email = ANY(%s);
        """
        params = []
        params.append([sender_email])

        import warnings

        with psycopg.connect(DB_URL) as conn:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", category=UserWarning)
                df = pd.read_sql_query(query, conn, params=params)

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
        payload = self.df["payload"]

        data_list = []

        for i in range(len(payload)):
            headers_df = pd.DataFrame(payload.iloc[i]["headers"])

            result_df = headers_df[headers_df["name"] == "List-Unsubscribe"]
            if len(result_df) != 0:
                data_list.append({"link": result_df["value"].iloc[-1], "name": self.df.iloc[i]["sender_name"]})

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
    table = Table(title=title, show_header=True, header_style=f"bold {color}")
    table.add_column(name_col, style="bold")
    table.add_column(val_col, justify="right")

    for idx, val in series.items():
        table.add_row(str(idx), str(val))

    Console().print(table)
    print()


def print_df_as_table(df: pd.DataFrame, title: str, color: str = "magenta"):
    if df.empty:
        Console().print(f"[bold yellow]No data available for: {title}[/bold yellow]\n")
        return
    table = Table(title=title, show_header=True, header_style=f"bold {color}")
    for col in df.columns:
        table.add_column(col)

    for _, row in df.iterrows():
        table.add_row(*[str(val) for val in row])

    Console().print(table)
    print()


if __name__ == "__main__":
    EMAIL_1 = env.str("EMAIL_1")
    EMAIL_2 = env.str("EMAIL_2")
    EMAIL_3 = env.str("EMAIL_3")

    ctx = {"username": "negogv", "email": EMAIL_1}
    usr_ctx = UserContext(**ctx)

    anal = Analytics(usr_ctx, [EMAIL_1, EMAIL_2, EMAIL_3])

    console = Console()
    console.print("\n" + "=" * 80, style="bold blue")
    console.print(" GMAIL MAIL ANALYTICS DASHBOARD ".center(80, "="), style="bold green")
    console.print("=" * 80 + "\n", style="bold blue")

    # top_senders = anal.get_top_senders(limit=100)
    # print_series_as_table(top_senders, "Top Email Senders", "Sender Email", "Count", "cyan")

    (unsubscribe_df, retrieved_df) = anal.identify_newsletters()
    if unsubscribe_df is not None:
        print_df_as_table(retrieved_df, "Unsubscribe Links", "magenta")
        print_df_as_table(unsubscribe_df, "Newsletter Unsubscribe Recommendations (Read % < 100%)", "magenta")

    common_senders = anal.common_senders()
    if common_senders is not None:
        print_df_as_table(common_senders, "Common Senders", "magenta")
