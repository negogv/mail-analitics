BEGIN;

ALTER TABLE email_ids
ADD COLUMN IF NOT EXISTS inbox_id INT REFERENCES inboxes (id) ON DELETE CASCADE;

UPDATE email_ids AS e
SET inbox_id = i.id
FROM inboxes AS i
WHERE e.email = i.email
  AND e.inbox_id IS NULL;

ALTER TABLE emails
ADD COLUMN IF NOT EXISTS inbox_id INT;

UPDATE emails AS e
SET inbox_id = i.id
FROM inboxes AS i
WHERE e.received_email = i.email
  AND e.inbox_id IS NULL;

-- Unmatched legacy inboxes must be linked before the migration can complete.
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM email_ids WHERE inbox_id IS NULL)
       OR EXISTS (SELECT 1 FROM emails WHERE inbox_id IS NULL) THEN
        RAISE EXCEPTION 'Cannot migrate messages: link all legacy inbox email addresses in inboxes first';
    END IF;

    IF EXISTS (
        SELECT 1 FROM emails e
        WHERE NOT EXISTS (
            SELECT 1 FROM email_ids eid
            WHERE eid.inbox_id = e.inbox_id AND eid.messageId = e.id
        )
    ) THEN
        RAISE EXCEPTION 'Cannot migrate messages: reconcile legacy message IDs with their inboxes first';
    END IF;
END;
$$;

ALTER TABLE email_ids ALTER COLUMN inbox_id SET NOT NULL;
ALTER TABLE emails ALTER COLUMN inbox_id SET NOT NULL;

ALTER TABLE emails DROP CONSTRAINT IF EXISTS emails_id_fkey;
ALTER TABLE emails DROP CONSTRAINT IF EXISTS emails_inbox_id_id_fkey;
ALTER TABLE emails DROP CONSTRAINT IF EXISTS emails_pkey;
ALTER TABLE email_ids DROP CONSTRAINT IF EXISTS email_ids_pkey;

ALTER TABLE email_ids ADD PRIMARY KEY (inbox_id, messageId);
ALTER TABLE emails ADD PRIMARY KEY (inbox_id, id);
ALTER TABLE emails
ADD FOREIGN KEY (inbox_id, id) REFERENCES email_ids (inbox_id, messageId) ON DELETE CASCADE;

ALTER TABLE email_ids DROP COLUMN IF EXISTS account;

COMMIT;
