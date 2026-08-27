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
    Client[Client / Consumer] -->|API Requests with Auth Headers| API[FastAPI Server]
    API -->|OAuth Handshake| GCP[Google Gmail API]
    GCP -->|OAuth Tokens| API
    
    %% Storage & Encryption
    API -->|Fernet Encrypted Tokens| DB[(PostgreSQL)]
    API -->|Cache Session Tokens| Cache[(Redis)]
    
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
├── current_tokens/       # Decrypted user credentials (git-ignored)
├── src/
│   ├── api/              # FastAPI Router endpoints
│   │   ├── auth.py       # Helper functions for Fernet encryption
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
│   ├── base.py           # Env loading, logger, and GCP Service initialization
│   ├── main.py           # FastAPI entrypoint
│   └── models.py         # Pydantic schemas (MIME payloads, User contexts)
├── pyproject.toml        # Ruff linting rules & package dependencies
├── uv.lock               # Lockfile for reproducible builds
├── quickstart.py         # Offline token/label diagnostic script
└── .env                  # Environment configuration file (secrets)
```

---

## 🗄️ Database Schema

The service relies on 4 main tables in PostgreSQL, utilizing indexing for fast lookups.

### Tables

1. **`users`**
   - Stores users and their API keys.
   - Schema: `(username TEXT PRIMARY KEY, api_key TEXT NOT NULL)`
2. **`tokens`**
   - Holds encrypted Google OAuth authentication JSON blobs.
   - Schema: `(id SERIAL PRIMARY KEY, username TEXT, email TEXT, token_json TEXT)`
3. **`email_ids`**
   - Tracks unique Gmail message IDs metadata mapping to user accounts. Prevents duplicates.
   - Schema: `(created TIMESTAMP, account TEXT, email TEXT, labels TEXT[], messageId TEXT PRIMARY KEY)`
4. **`emails`**
   - Contains raw parsed message structure, payload header documents (`jsonb`), dates, and sender structures.
   - Schema: `(id REFERENCES email_ids, label_ids TEXT[], payload JSONB, internal_date TIMESTAMP, received_email TEXT, sender_email TEXT, sender_name TEXT, subject TEXT, additional JSONB)`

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
  3. Create an **OAuth Client ID** (Application type: *Desktop* or *Web*).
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

### 4. Configuration

Create a `.env` file in the root folder:

```ini
API_KEY="your-main-app-api-key"
TOKEN="/absolute/path/to/mail-analitics/token.json"
CREDENTIALS="/absolute/path/to/mail-analitics/credentials.json"
LOGS="/absolute/path/to/mail-analitics/.logs"
SAVETO_PATH="/absolute/path/to/mail-analitics/.saved"
CURRENT_USER="your-username"
DB_URL="postgresql://<db_user>:<db_pass>@127.0.0.1:5432/<db_name>"
PROJ_ROOT="/absolute/path/to/mail-analitics"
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

All API routes require authentication headers specifying the username and email to execute contexts:

- `Manal-Username` (e.g. `negogv`)
- `Manal-Email` (e.g. `example@gmail.com`)

| Method | Endpoint | Description | Query Parameters |
| :--- | :--- | :--- | :--- |
| **GET** | `/` | Connectivity verification check. | None |
| **PATCH** | `/auth/gtoken` | Starts local server OAuth flow to register/update user tokens. Saves to DB. | None |
| **GET** | `/auth/check` | Evaluates if the authorization tokens are present in Redis/Postgres. | None |
| **PATCH** | `/update/inbox` | Syncs inbox emails for a specified history scope. | `days` (Default: `30`) |
| **PATCH** | `/update/sent` | Syncs sent emails history and runs background detailed sync. | `days` (Default: `30`) |
| **GET** | `/emails` | Fetches filtered list of ingested email payloads. | `email`, `sender_email`, `sender_name`, `label`, `from_date`, `to_date`, `limit` (Default: `20`, Max: `150`) |

---

## 🔒 License

This project is open-source. See [LICENSE](LICENSE) details.
