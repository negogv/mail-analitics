# Gmail-Manal API (Gmail Mail Analytics)

[![Python](https://img.shields.io/badge/Python-3.14%2B-blue?logo=python&logoColor=white)](https://python.org)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.136%2B-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-15%2B-4169E1?logo=postgresql&logoColor=white)](https://www.postgresql.org)
[![Redis](https://img.shields.io/badge/Redis-8.0%2B-DC382D?logo=redis&logoColor=white)](https://redis.io)
[![uv](https://img.shields.io/badge/Package%20Manager-uv-blueviolet)](https://github.com/astral-sh/uv)

**Gmail-Manal** (abbreviated from *Gmail Mail Analytics*) is a robust self-hosted API and analysis pipeline designed to sync your Gmail mailboxes and generate high-value, actionable insights. By downloading metadata and payload details, this system securely caches token contexts and indexes mail contents, paving the way for multi-mailbox common sender analysis, volume tracking, and intelligent newsletter unsubscribe recommendations.

---

## 🗺️ Architecture Overview

The system operates via a backend API (FastAPI) interacting with Google's Gmail API, local encrypted storages (PostgreSQL/Redis), and a Pandas-based analytics pipeline.

```mermaid
graph TD
    Client[Client / Consumer] -->|API Requests with Session Cookie| API[FastAPI Server]
    API -->|OAuth Handshake| GCP[Google Gmail API]
    GCP -->|OAuth Tokens| API
    
    %% Storage & Encryption
    API -->|Fernet Encrypted Tokens| DB[(PostgreSQL)]
    API -->|Cache Session Hashes and Encrypted OAuth Tokens| Cache[(Redis)]
    
    %% Email Syncing
    API -->|Fetch IDs & Messages| GCP
    API -->|Ingest Message Headers / Payloads| DB
    
    %% Analytics
    DB -->|Read Emails Data| Pandas[Pandas & NumPy Analytics]
    Pandas -->|Format Reports / Tables| CLI[Rich Console UI]
    Pandas -->|Expose Data| API
```

---

## ✨ Key Features

- **Secure Google OAuth2 Engine**: Seamless authentication flow. Google OAuth refresh tokens are encrypted using **Fernet (Symmetric Encryption)** before database insertion and cached temporarily in Redis for minimal footprint.
- **Auto-Sync Engine**: Dynamic fetching of recent emails (Inbox & Sent) using `newer_than:{num_days}d` queries to optimize bandwidth. Includes a background sync script (`sync_unsynced_details`) to pull missing email payload contents.
- **Smart Newsletter Identification**: Analyzes headers for the standard `List-Unsubscribe` metadata, cross-references reading patterns, and automatically determines newsletter stats.
- **Unsubscribe Recommendations**: Calculates read percentages per newsletter and highlights low-engagement subscriptions (e.g., read rate < 100%, total received ≥ 4) with direct unsubscribe links.
- **Multi-Account Intersection**: Identifies "Common Senders" targeting two or more of your configured mailboxes, mapping overlap across aliases.
- **Flexible Emails Query API**: Comprehensive filters to search ingested mail logs by labels, receiver email, sender address, date ranges (ISO-8601/YYYY-MM-DD), and limit offsets.

---

## 🛠️ Tech Stack

- **Core Framework**: [FastAPI](https://fastapi.tiangolo.com/) & [Uvicorn](https://www.uvicorn.org/) for high-performance async web interfaces.
- **Data Engineering**: [Pandas](https://pandas.pydata.org/) and [NumPy](https://numpy.org/) for fast analytical aggregations.
- **Database**: [PostgreSQL](https://www.postgresql.org/) (driver: `psycopg` 3.x with async connection pooling).
- **Caching**: [Redis](https://redis.io/) via `redis-py` async clients.
- **Security**: [Cryptography](https://cryptography.io/en/latest/) (Fernet symmetric key encryption) and [Python-Jose](https://github.com/mpdavis/python-jose).
- **Terminal Visualization**: [Rich](https://github.com/Textualize/rich) for elegant CLI tables and status logs.
- **Package Manager**: [uv](https://github.com/astral-sh/uv) (Extremely fast Python package installer and resolver).

---

## 📂 Project Structure

```text
├── src/
│   ├── api/              # FastAPI Router endpoints
│   │   ├── auth.py       # User registration, OAuth credentials, and sessions
│   │   ├── emails.py     # Email filtering and query endpoint
│   │   └── routers.py    # Google auth & inbox/sent sync triggers
│   ├── db/               # PostgreSQL & Redis access queries
│   │   ├── sql-queries/  # SQL table initialization and GIN indexes
│   │   └── queries.py    # Database execution handlers
│   ├── methods/          # Core Gmail and crypt methods
│   │   ├── crypt.py      # Fernet encryption/decryption utilities
│   │   ├── handle_msgs.py# Gmail message MIME parser (base64 decoders)
│   │   ├── request_api.py# Direct Google Client actions (fetch list/messages)
│   │   └── send.py       # (Optional) Test mail sending client
│   ├── analytics.py      # Pandas & Rich terminal analytics client
│   ├── base.py           # Settings, session/inbox dependencies, and in-memory Gmail clients
│   ├── main.py           # FastAPI entrypoint
│   └── models.py         # Pydantic schemas (MIME payloads, authenticated inbox contexts)
├── pyproject.toml        # Ruff linting rules & package dependencies
├── uv.lock               # Lockfile for reproducible builds
├── quickstart.py         # Offline token/label diagnostic script
└── .env                  # Environment configuration file (secrets)
```

---

## 🗄️ Database Schema

The service relies on six main tables in PostgreSQL. Inbox ownership connects stored messages and OAuth credentials to application users.

### Tables

1. **`users`**
   - Stores the user's ID and primary email address.
2. **`sessions`**
   - Stores SHA-256 session-secret hashes, user IDs, creation times, and expiration times. Raw session secrets are sent only in the browser cookie.
3. **`inboxes`**
   - Maps each unique Gmail address to its owning user through `owner_id`.
4. **`tokens`**
   - Stores encrypted OAuth access and refresh tokens, scopes, and expiration times for each inbox. Redis caches the encrypted model under `token:{inbox_email}`.
5. **`email_ids`**
   - Tracks Gmail message IDs and labels per `inbox_id`, with an ownership relationship to `inboxes`.
6. **`emails`**
   - Contains parsed messages, JSONB payloads, dates, and sender metadata, linked to the corresponding inbox and message ID. Queries restrict results to inboxes owned by the authenticated user.

### Performance Indexing

A GIN index is applied on the payload JSONB tree inside the `emails` table to perform rapid nested property matches (e.g., checking `List-Unsubscribe` headers):

```sql
CREATE INDEX idx_messages_payload ON emails USING GIN (payload);
```

---

## 🚀 Getting Started

### 1. Prerequisites

- **Python**: `>=3.14`
- **PostgreSQL**: Local or cloud instance running.
- **Redis**: Running local instance.
- **Google Cloud Console**:
  1. Create a GCP Project.
  2. Enable the **Gmail API** under APIs & Services.
  3. Create an **OAuth Client ID** with application type *Desktop* for the current local callback flow.
  4. Download the credentials json file, rename it to `credentials.json`, and place it in the root folder of this project.

### 2. Installation

We recommend using [uv](https://github.com/astral-sh/uv) for lightning-fast setup.

```bash
# Clone the repository
git clone https://github.com/your-username/mail-analitics.git
cd mail-analitics

# Create virtual env and install dependencies using uv
uv venv
source .venv/bin/activate
uv pip install -e .
```

### 3. Database Initialization

Run the SQL migration script located in the database folder:

```bash
psql -U <postgres_user> -d <database_name> -f src/db/sql-queries/create-tables.sql
psql -U <postgres_user> -d <database_name> -f src/db/sql-queries/indexes.sql
```

For an existing database using the legacy `email_ids.account` schema, run `src/db/sql-queries/backfill_inboxes.sql` before starting the updated API. Existing message email addresses must already have corresponding rows in `inboxes`; the migration preserves ownership through those rows.

### 4. Configuration

Create a `.env` file in the root folder:

```ini
CREDENTIALS="/absolute/path/to/mail-analitics/credentials.json"
CLIENT_ID="your-google-oauth-client-id"
CLIENT_SECRET="your-google-oauth-client-secret"
LOGS="/absolute/path/to/mail-analitics/.logs"
DB_URL="postgresql://<db_user>:<db_pass>@127.0.0.1:5432/<db_name>"
REDIS_HOST="127.0.0.1"
REDIS_PORT=6379
REDIS_DB_NUM="1"

# Fernet key (Generate one using: python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())")
ENCRYPTION_KEY="your-fernet-encryption-key"

# Sample emails for local analytics run
EMAIL_1="example1@gmail.com"
EMAIL_2="example2@gmail.com"
EMAIL_3="example3@gmail.com"
```

---

## 🖥️ Usage

### Running the API Server

Start the development server using Uvicorn:

```bash
uvicorn src.main:app --reload
```

You can access the interactive documentation at `http://127.0.0.1:8000/docs`.

Call `POST /auth/login` to complete Google OAuth and receive an `HttpOnly`, `Secure`, `SameSite=Lax` `session_secret` cookie. Use HTTPS for authenticated API requests so the browser sends this cookie. The current OAuth helper runs a local callback server on port `9000`, so authorization is intended for a local installation. Credentials refresh in memory and persist encrypted in PostgreSQL and Redis; API flows do not create decrypted token files.

### Running Local Analytics

To process the ingested database contents and output the terminal dashboard directly, run:

```bash
python src/analytics.py
```

This prints beautifully formatted Rich terminal tables detailing:

- Identified **Unsubscribe Links** for active newsletters.
- **Newsletter Unsubscribe Recommendations** showing subscription frequency vs. read-percentages.
- **Common Senders** spanning across multiple linked mail accounts.

---

## 📡 API Endpoints Reference

Protected routes use the `session_secret` cookie established by `POST /auth/login`. Missing, invalid, or expired sessions return `401` and clear the cookie. Inbox synchronization accepts an optional `email` query parameter selecting one of the user's linked inboxes; omitting it selects the primary inbox. Email queries can span all owned inboxes. `PATCH /auth/gtoken` can reauthorize an owned inbox or link an additional Gmail address; an address owned by another user returns `409`.

| Method | Endpoint | Description | Query Parameters |
| :--- | :--- | :--- | :--- |
| **GET** | `/` | Connectivity verification check. | None |
| **POST** | `/auth/login` | Signs in with Google and creates an application session. | None |
| **PATCH** | `/auth/gtoken` | Reauthorizes an owned inbox or links another Gmail inbox. | None |
| **GET** | `/auth/check` | Validates the session and returns the user ID and owned inboxes. | None |
| **POST** | `/auth/logout` | Revokes the session in PostgreSQL and Redis and clears the cookie. | None |
| **PATCH** | `/update/inbox` | Syncs inbox emails for a specified history scope. | `email`, `days` (Default: `30`) |
| **PATCH** | `/update/sent` | Syncs sent emails history and runs background detailed sync. | `email`, `days` (Default: `30`) |
| **GET** | `/emails` | Fetches filtered list of ingested email payloads. | `email`, `sender_email`, `sender_name`, `label`, `from_date`, `to_date`, `limit` (Default: `20`, Max: `150`) |

---

## 🔒 License

This project is open-source. See [LICENSE](LICENSE) details.
