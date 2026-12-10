CREATE TABLE IF NOT EXISTS
    email_ids (
        created TIMESTAMP NOT NULL,
        account TEXT NOT NULL, -- what person
        email TEXT NOT NULL, -- which email of this person
        labels TEXT[] NOT NULL,
        messageId TEXT PRIMARY KEY
    );

CREATE TABLE IF NOT EXISTS
    emails (
        id TEXT PRIMARY KEY REFERENCES email_ids (messageId) ON DELETE CASCADE,
        label_ids TEXT[] NOT NULL DEFAULT '{}',
        payload JSONB NOT NULL,
        internal_date TIMESTAMP,
        -- additional
        received_email TEXT NOT NULL,
        sender_email TEXT NOT NULL,
        sender_name TEXT NOT NULL,
        subject TEXT,
        additional JSONB -- some additional data, that I'll add later
    );

CREATE TABLE IF NOT EXISTS
    users (
        id SERIAL PRIMARY KEY,
        email TEXT NOT NULL UNIQUE
        -- api_key TEXT NOT NULL
    );

CREATE TABLE IF NOT EXISTS
    sessions (
        id SERIAL PRIMARY KEY,
        secret_hash TEXT NOT NULL UNIQUE,
        user_id INT NOT NULL REFERENCES users (id) ON DELETE CASCADE,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        expires_at TIMESTAMPTZ NOT NULL
    );

CREATE TABLE IF NOT EXISTS
    inboxes (
        id SERIAL PRIMARY KEY,
        email TEXT NOT NULL UNIQUE,
        owner_id INT NOT NULL REFERENCES users (id) ON DELETE CASCADE
    );

CREATE TABLE IF NOT EXISTS
    tokens (
        id SERIAL PRIMARY KEY,
        inbox_id INT NOT NULL REFERENCES inboxes (id) ON DELETE CASCADE,
        token TEXT NOT NULL,
        refresh_token TEXT NOT NULL,
        scopes TEXT[] NOT NULL DEFAULT ARRAY['https://www.googleapis.com/auth/gmail.readonly']::TEXT[],
        expiry TIMESTAMPTZ,
        UNIQUE (inbox_id)
    );
