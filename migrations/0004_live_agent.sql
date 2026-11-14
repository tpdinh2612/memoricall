CREATE TABLE IF NOT EXISTS live_customers (
  customer_id text PRIMARY KEY,
  phone text UNIQUE NOT NULL,
  name text,
  notes text,
  source text NOT NULL,
  price_as_of date,
  stock_as_of date,
  updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS live_products (
  sku text PRIMARY KEY,
  name text NOT NULL,
  description text NOT NULL DEFAULT '',
  price_vnd bigint CHECK (price_vnd >= 0),
  stock_qty integer CHECK (stock_qty >= 0),
  active boolean NOT NULL DEFAULT true,
  source text NOT NULL,
  updated_at timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE live_products ADD COLUMN IF NOT EXISTS price_as_of date;
ALTER TABLE live_products ADD COLUMN IF NOT EXISTS stock_as_of date;
CREATE TABLE IF NOT EXISTS live_policy_chunks (
  chunk_id text PRIMARY KEY,
  source_path text NOT NULL,
  title text NOT NULL,
  body text NOT NULL,
  content_hash text NOT NULL,
  indexed_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS live_calls (
  call_id uuid PRIMARY KEY,
  customer_id text REFERENCES live_customers(customer_id),
  phone text NOT NULL,
  channel text NOT NULL,
  started_at timestamptz NOT NULL DEFAULT now(),
  ended_at timestamptz
);
CREATE TABLE IF NOT EXISTS live_turns (
  call_id uuid NOT NULL REFERENCES live_calls(call_id),
  turn_no integer NOT NULL CHECK (turn_no > 0),
  input_mode text NOT NULL,
  customer_text text NOT NULL,
  agent_text text NOT NULL,
  tool_trace jsonb NOT NULL,
  model_provider text NOT NULL,
  model_id text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (call_id, turn_no)
);
CREATE TABLE IF NOT EXISTS live_customer_facts (
  phone text NOT NULL,
  fact_key text NOT NULL,
  fact_value text NOT NULL,
  source_call_id uuid NOT NULL REFERENCES live_calls(call_id),
  source_turn_no integer NOT NULL,
  updated_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (phone, fact_key)
);
CREATE TABLE IF NOT EXISTS live_orders (
  order_id uuid PRIMARY KEY,
  customer_id text REFERENCES live_customers(customer_id),
  call_id uuid NOT NULL REFERENCES live_calls(call_id),
  sku text NOT NULL REFERENCES live_products(sku),
  quantity integer NOT NULL CHECK (quantity > 0),
  unit_price_vnd bigint NOT NULL CHECK (unit_price_vnd >= 0),
  status text NOT NULL DEFAULT 'created',
  delivery_address text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS live_handoffs (
  handoff_id uuid PRIMARY KEY,
  call_id uuid NOT NULL REFERENCES live_calls(call_id),
  reason text NOT NULL,
  status text NOT NULL DEFAULT 'pending',
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS live_feedback (
  call_id uuid NOT NULL,
  turn_no integer NOT NULL,
  rating smallint NOT NULL CHECK (rating IN (-1, 1)),
  note text NOT NULL DEFAULT '',
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (call_id, turn_no),
  FOREIGN KEY (call_id, turn_no) REFERENCES live_turns(call_id, turn_no)
);
CREATE INDEX IF NOT EXISTS live_turns_phone_idx ON live_calls(phone, started_at DESC);
