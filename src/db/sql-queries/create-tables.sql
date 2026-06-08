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
    tokens (
        id SERIAL PRIMARY KEY,
        username TEXT NOT NULL,
        email TEXT NOT NULL,
        token_json TEXT NOT NULL
    );

CREATE TABLE IF NOT EXISTS
    users (username TEXT PRIMARY KEY, api_key TEXT NOT NULL);