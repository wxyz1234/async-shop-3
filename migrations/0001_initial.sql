CREATE SCHEMA IF NOT EXISTS commerce;
CREATE SCHEMA IF NOT EXISTS orders;
CREATE SCHEMA IF NOT EXISTS inventory_mock;
CREATE SCHEMA IF NOT EXISTS payment_mock;
CREATE SCHEMA IF NOT EXISTS logistics_mock;
CREATE SCHEMA IF NOT EXISTS ops;

CREATE TABLE IF NOT EXISTS commerce.merchants (
    merchant_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS commerce.stores (
    store_id TEXT PRIMARY KEY,
    merchant_id TEXT NOT NULL REFERENCES commerce.merchants (merchant_id),
    name TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS commerce.products (
    product_id TEXT PRIMARY KEY,
    merchant_id TEXT NOT NULL REFERENCES commerce.merchants (merchant_id),
    store_id TEXT NOT NULL REFERENCES commerce.stores (store_id),
    name TEXT NOT NULL,
    price_amount_cent BIGINT NOT NULL,
    price_currency TEXT NOT NULL DEFAULT 'CNY',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS orders.orders (
    order_id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    merchant_id TEXT NOT NULL,
    state TEXT NOT NULL,
    total_amount_cent BIGINT NOT NULL,
    total_currency TEXT NOT NULL DEFAULT 'CNY',
    workflow_id TEXT,
    run_id TEXT,
    logistics_shipment_id TEXT,
    logistics_status TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

ALTER TABLE orders.orders
    ADD COLUMN IF NOT EXISTS logistics_shipment_id TEXT;

ALTER TABLE orders.orders
    ADD COLUMN IF NOT EXISTS logistics_status TEXT;

CREATE TABLE IF NOT EXISTS orders.order_items (
    order_id TEXT NOT NULL REFERENCES orders.orders (order_id),
    product_id TEXT NOT NULL,
    quantity INTEGER NOT NULL,
    unit_amount_cent BIGINT NOT NULL,
    unit_currency TEXT NOT NULL DEFAULT 'CNY',
    PRIMARY KEY (order_id, product_id)
);

CREATE TABLE IF NOT EXISTS orders.order_events (
    event_id BIGSERIAL PRIMARY KEY,
    order_id TEXT NOT NULL,
    state TEXT NOT NULL,
    workflow_id TEXT NOT NULL,
    run_id TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (order_id, state, workflow_id, run_id)
);

CREATE TABLE IF NOT EXISTS inventory_mock.stocks (
    product_id TEXT PRIMARY KEY,
    available_quantity INTEGER NOT NULL,
    locked_quantity INTEGER NOT NULL DEFAULT 0,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS inventory_mock.inventory_locks (
    lock_id TEXT NOT NULL,
    order_id TEXT NOT NULL,
    product_id TEXT NOT NULL,
    quantity INTEGER NOT NULL,
    state TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (lock_id, product_id)
);

DO $$
BEGIN
    IF EXISTS (
        SELECT 1
        FROM pg_constraint c
        JOIN pg_class t ON t.oid = c.conrelid
        JOIN pg_namespace n ON n.oid = t.relnamespace
        WHERE n.nspname = 'inventory_mock'
          AND t.relname = 'inventory_locks'
          AND c.conname = 'inventory_locks_pkey'
          AND pg_get_constraintdef(c.oid) = 'PRIMARY KEY (lock_id)'
    ) THEN
        ALTER TABLE inventory_mock.inventory_locks DROP CONSTRAINT inventory_locks_pkey;
        ALTER TABLE inventory_mock.inventory_locks ADD PRIMARY KEY (lock_id, product_id);
    END IF;
END $$;

CREATE TABLE IF NOT EXISTS inventory_mock.inventory_movements (
    movement_id BIGSERIAL PRIMARY KEY,
    order_id TEXT NOT NULL,
    product_id TEXT NOT NULL,
    quantity INTEGER NOT NULL,
    movement_type TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS payment_mock.payment_bills (
    bill_id TEXT PRIMARY KEY,
    order_id TEXT NOT NULL,
    amount_cent BIGINT NOT NULL,
    currency TEXT NOT NULL DEFAULT 'CNY',
    state TEXT NOT NULL,
    scenario TEXT NOT NULL DEFAULT 'normal',
    query_count INTEGER NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

ALTER TABLE payment_mock.payment_bills
    ADD COLUMN IF NOT EXISTS scenario TEXT NOT NULL DEFAULT 'normal';
ALTER TABLE payment_mock.payment_bills
    ADD COLUMN IF NOT EXISTS query_count INTEGER NOT NULL DEFAULT 0;

CREATE TABLE IF NOT EXISTS payment_mock.payment_refunds (
    refund_id TEXT PRIMARY KEY,
    bill_id TEXT NOT NULL REFERENCES payment_mock.payment_bills (bill_id),
    state TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS payment_mock.payment_callbacks (
    callback_id TEXT PRIMARY KEY,
    bill_id TEXT NOT NULL,
    state TEXT NOT NULL,
    delivered BOOLEAN NOT NULL DEFAULT false,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS logistics_mock.shipments (
    shipment_id TEXT PRIMARY KEY,
    order_id TEXT NOT NULL,
    direction TEXT NOT NULL,
    state TEXT NOT NULL,
    scenario TEXT NOT NULL DEFAULT 'normal',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

ALTER TABLE logistics_mock.shipments
    ADD COLUMN IF NOT EXISTS scenario TEXT NOT NULL DEFAULT 'normal';

CREATE TABLE IF NOT EXISTS logistics_mock.shipment_events (
    event_id BIGSERIAL PRIMARY KEY,
    shipment_id TEXT NOT NULL REFERENCES logistics_mock.shipments (shipment_id),
    event_type TEXT NOT NULL,
    payload JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS ops.mock_profiles (
    profile_name TEXT PRIMARY KEY,
    average_delay_ms INTEGER NOT NULL DEFAULT 100,
    random_delay_ms INTEGER NOT NULL DEFAULT 250,
    failure_rate DOUBLE PRECISION NOT NULL DEFAULT 0,
    timeout_rate DOUBLE PRECISION NOT NULL DEFAULT 0,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS ops.resource_pool_configs (
    pool_name TEXT PRIMARY KEY,
    max_concurrency INTEGER NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
