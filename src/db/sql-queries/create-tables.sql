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
        threadId TEXT NOT NULL,
        label_ids TEXT[] NOT NULL DEFAULT '{}',
        snippet TEXT NOT NULL,
        payload JSONB NOT NULL,
        sizeEstimate INTEGER NOT NULL,
        historyId TEXT NOT NULL,
        internalDate TEXT NOT NULL
    );

CREATE TABLE IF NOT EXISTS
    tokens (
        id SERIAL PRIMARY KEY,
        username TEXT NOT NULL,
        email TEXT NOT NULL,
        token TEXT NOT NULL
    );

CREATE TABLE IF NOT EXISTS
    users (username TEXT PRIMARY KEY, api_key TEXT NOT NULL);