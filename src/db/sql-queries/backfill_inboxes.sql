BEGIN;

ALTER TABLE email_ids
ADD COLUMN IF NOT EXISTS inbox_id INT REFERENCES inboxes (id) ON DELETE CASCADE;

UPDATE email_ids AS e
SET inbox_id = i.id
FROM inboxes AS i
WHERE e.email = i.email
  AND e.inbox_id IS NULL;

COMMIT;
