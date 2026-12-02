-- Bind a business date to an evaluation call while preserving existing call rows.
ALTER TABLE live_calls ADD COLUMN IF NOT EXISTS call_date date;

UPDATE live_calls
SET call_date = (started_at AT TIME ZONE 'Asia/Ho_Chi_Minh')::date
WHERE call_date IS NULL;

ALTER TABLE live_calls
    ALTER COLUMN call_date SET DEFAULT ((now() AT TIME ZONE 'Asia/Ho_Chi_Minh')::date);
ALTER TABLE live_calls ALTER COLUMN call_date SET NOT NULL;
