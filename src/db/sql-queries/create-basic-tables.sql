CREATE TABLE
    email_ids (
        created TIMESTAMP NOT NULL,
        account TEXT NOT NULL, -- what person
        email TEXT NOT NULL, -- which email of this person
        labels TEXT[] NOT NULL,
        messageId TEXT PRIMARY KEY
    );

CREATE TABLE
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