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

CREATE TABLE IF NOT EXISTS
    email_ids (
        created TIMESTAMP NOT NULL,
        inbox_id INT NOT NULL REFERENCES inboxes (id) ON DELETE CASCADE,
        email TEXT NOT NULL,
        labels TEXT[] NOT NULL,
        messageId TEXT NOT NULL,
        PRIMARY KEY (inbox_id, messageId)
    );

CREATE TABLE IF NOT EXISTS
    emails (
        inbox_id INT NOT NULL,
        id TEXT NOT NULL,
        label_ids TEXT[] NOT NULL DEFAULT '{}',
        payload JSONB NOT NULL,
        internal_date TIMESTAMP,
        -- additional
        received_email TEXT NOT NULL,
        sender_email TEXT NOT NULL,
        sender_name TEXT NOT NULL,
        subject TEXT,
        additional JSONB, -- some additional data, that I'll add later
        PRIMARY KEY (inbox_id, id),
        FOREIGN KEY (inbox_id, id) REFERENCES email_ids (inbox_id, messageId) ON DELETE CASCADE
    );
