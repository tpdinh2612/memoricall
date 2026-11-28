-- Stable request_id permits retry after an uncertain response; legacy callers use turn_no.
ALTER TABLE live_orders ADD COLUMN IF NOT EXISTS idempotency_key text;
CREATE UNIQUE INDEX IF NOT EXISTS live_orders_idempotency_key_uq
    ON live_orders(idempotency_key) WHERE idempotency_key IS NOT NULL;
