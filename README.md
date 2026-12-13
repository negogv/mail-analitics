# Gmail-Manal · Gmail Mail Analytics

[![Python](https://img.shields.io/badge/Python-3.14%2B-blue?logo=python&logoColor=white)](https://python.org)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.136%2B-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-15%2B-4169E1?logo=postgresql&logoColor=white)](https://www.postgresql.org)
[![Redis](https://img.shields.io/badge/Redis-8.0%2B-DC382D?logo=redis&logoColor=white)](https://redis.io)
[![pandas](https://img.shields.io/badge/pandas-3.1%2B-150458?logo=pandas&logoColor=white)](https://pandas.pydata.org)
[![uv](https://img.shields.io/badge/Package%20Manager-uv-blueviolet)](https://github.com/astral-sh/uv)

Which subscriptions do you usually leave unread? Which senders reach both your personal and work inboxes? Gmail-Manal is a local terminal app that answers those questions across linked Gmail accounts. Select a sender to inspect the numbers, find the message in Gmail, or follow its unsubscribe link.

## A look at the terminal report

**Subscriptions to review** ranks senders by the percentage of stored messages marked as read. Here’s an example with fictional data.

|   # | Sender                             | Received | Marked as read | Read rate |
| --: | ---------------------------------- | -------: | -------------: | --------: |
|   1 | Weekly Deals · deals@example.com   |       12 |              1 |     8.33% |
|   2 | City Guide · guide@example.com     |        8 |              2 |    25.00% |
|   3 | Python Digest · digest@example.com |       10 |              9 |    90.00% |

Select **1** to see how many linked inboxes received Weekly Deals, open a Gmail search, or follow an unsubscribe link when the sender provides one. The app detects subscription senders using the `List-Unsubscribe` header. It then counts all stored messages matching those sender names, groups them by name and address, and lists groups with at least four messages. A message counts as read when its stored Gmail labels omit `UNREAD`.

- **Senders shared across inboxes** shows which senders reach at least two linked addresses and lists the inboxes that received their messages.
- **My Profile** shows the stored message count, last update, and latest sender for each inbox. From here you can import a chosen number of additional messages, link another account, or unlink an inbox and delete its locally stored mail.

## How it works

| Component                                | Role                                                                                                                                                                                         |
| ---------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| [Terminal client](main.py)               | Rich renders the menus and sender tables. The client calls the local API for sign-in, inbox management, and imports. It reads profile statistics and report data from PostgreSQL.            |
| [Gmail sync](src/methods/request_api.py) | Google OAuth grants read-only Gmail access. The count-based import pages through Gmail message IDs and skips messages already stored for the selected inbox.                                 |
| [Storage](src/db/queries.py)             | PostgreSQL ties each message to its inbox and each inbox to its owner. The inbox ID and Gmail message ID form a composite key. Redis caches encrypted OAuth credentials and session lookups. |
| [Authentication](src/api/auth.py)        | OAuth tokens are encrypted with Fernet before storage. The terminal saves the application session token in the system keyring, and the server stores its SHA-256 hash.                       |
| [Reports](src/analytics.py)              | pandas groups stored messages by sender and inbox to calculate read rates and identify overlap between accounts.                                                                             |

## Run locally

The terminal and API run on the same machine. You’ll need Python 3.14+, uv, PostgreSQL with an empty database, Redis, OpenSSL, and a working system keyring. Run the commands below from the repository root.

### 1. Configure Gmail and the application

Enable the Gmail API in a Google Cloud project, configure the OAuth consent screen, and create a **Desktop app** OAuth client. If the project is in testing, add the Gmail account you’ll use as a test user. Download the client JSON as `credentials.json`. Sign-in opens your browser and uses local port `9000` for the callback.

Install the locked dependencies and generate a Fernet key.

```bash
uv sync --locked
uv run python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Create a local `.env` with these settings. Use the client ID and secret from the downloaded JSON and paste the generated Fernet key into `ENCRYPTION_KEY`. The two keyring settings name the entry where the terminal saves your session.

```dotenv
CREDENTIALS=./credentials.json
CLIENT_ID=<google-client-id>
CLIENT_SECRET=<google-client-secret>
ENCRYPTION_KEY=<generated-fernet-key>
LOGS=./.logs
DB_URL=postgresql://<user>:<password>@127.0.0.1:5432/<database>
REDIS_HOST=127.0.0.1
REDIS_PORT=6379
REDIS_DB_NUM=1
ROOT_URL=https://127.0.0.1:8000
KEYRING_SERVICE=gmail-manal
SESSION_SECRET_KEY=local-session
```

### 2. Initialize storage and local HTTPS

Run the following against the same database as `DB_URL`, substituting your connection URL in the first line.

```bash
export DB_URL='postgresql://<user>:<password>@127.0.0.1:5432/<database>'
psql "$DB_URL" -v ON_ERROR_STOP=1 -f src/db/sql-queries/create-tables.sql
psql "$DB_URL" -v ON_ERROR_STOP=1 -f src/db/sql-queries/indexes.sql
```

For an existing installation with the legacy email schema, link its stored email addresses to inboxes before running the [inbox migration](src/db/sql-queries/backfill_inboxes.sql).

Generate the local certificate at the path the terminal client trusts.

```bash
mkdir -p .certificates
openssl req -x509 -newkey rsa:2048 -nodes \
  -keyout .certificates/manal-local.key -out .certificates/manal-local.crt \
  -days 30 -subj "/CN=localhost" \
  -addext "subjectAltName=DNS:localhost,IP:127.0.0.1"
```

### 3. Start the API and terminal

Start the API in one terminal.

```bash
uv run uvicorn src.run_server:app --ssl-keyfile .certificates/manal-local.key --ssl-certfile .certificates/manal-local.crt
```

In a second terminal, start the client.

```bash
uv run python main.py
```

Sign in with Google, open **My Profile → Add more emails to database**, choose an inbox, and enter a message count. Return to **Subscriptions to review table** to inspect the results. To explore shared senders, link a second inbox from **My Profile** and import messages for it too.

The API also supports time-based inbox and sent-mail sync, plus message queries filtered by inbox, sender, label, and date. Explore the routes in the [local API docs](https://127.0.0.1:8000/docs).
