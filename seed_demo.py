-- DEMONSTRATION ONLY. Use instead of schema.sql on a fresh local demo database.
CREATE TABLE IF NOT EXISTS app_user (
    user_id SERIAL PRIMARY KEY,
    full_name VARCHAR(80) NOT NULL,
    username VARCHAR(30) UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    role VARCHAR(10) NOT NULL CHECK (role IN ('Owner','Manager','Cashier')),
    is_active BOOLEAN NOT NULL DEFAULT TRUE
);

CREATE TABLE I  F NOT EXISTS category (
    category_id SERIAL PRIMARY KEY,
    category_name VARCHAR(40) UNIQUE NOT NULL
);

CREATE TABLE IF NOT EXISTS supplier (
    supplier_id SERIAL PRIMARY KEY,
    supplier_name VARCHAR(80) NOT NULL,
    contact_no VARCHAR(30)
);

CREATE TABLE IF NOT EXISTS product (
    product_id SERIAL PRIMARY KEY,
    product_name VARCHAR(80) NOT NULL,
    category_id INTEGER NOT NULL REFERENCES category(category_id),
    price NUMERIC(12,2) NOT NULL CHECK (price > 0),
    stock NUMERIC(12,3) NOT NULL DEFAULT 0 CHECK (stock >= 0),
    reorder_level NUMERIC(12,3) NOT NULL DEFAULT 0 CHECK (reorder_level >= 0),
    average_cost NUMERIC(12,2) NOT NULL DEFAULT 0 CHECK (average_cost >= 0),
    is_active BOOLEAN NOT NULL DEFAULT TRUE
);

CREATE TABLE IF NOT EXISTS customer (
    customer_id SERIAL PRIMARY KEY,
    display_name VARCHAR(80) NOT NULL,
    contact_no VARCHAR(30),
    tab_limit NUMERIC(12,2) NOT NULL DEFAULT 0 CHECK (tab_limit >= 0),
    is_active BOOLEAN NOT NULL DEFAULT TRUE
);

CREATE TABLE IF NOT EXISTS delivery (
    delivery_id SERIAL PRIMARY KEY,
    supplier_id INTEGER NOT NULL REFERENCES supplier(supplier_id),
    delivery_date TIMESTAMP NOT NULL DEFAULT NOW(),
    user_id INTEGER NOT NULL REFERENCES app_user(user_id)
);

CREATE TABLE IF NOT EXISTS delivery_item (
    delivery_id INTEGER NOT NULL REFERENCES delivery(delivery_id),
    product_id INTEGER NOT NULL REFERENCES product(product_id),
    quantity NUMERIC(12,3) NOT NULL CHECK (quantity > 0),
    unit_cost NUMERIC(12,2) NOT NULL CHECK (unit_cost > 0),
    PRIMARY KEY (delivery_id, product_id)
);

CREATE TABLE IF NOT EXISTS sale (
    sale_id SERIAL PRIMARY KEY,
    sale_datetime TIMESTAMP NOT NULL DEFAULT NOW(),
    user_id INTEGER NOT NULL REFERENCES app_user(user_id),
    customer_id INTEGER REFERENCES customer(customer_id),
    payment_type VARCHAR(6) NOT NULL CHECK (payment_type IN ('Cash','Credit'))
);

CREATE TABLE IF NOT EXISTS sale_item (
    sale_id INTEGER NOT NULL REFERENCES sale(sale_id),
    product_id INTEGER NOT NULL REFERENCES product(product_id),
    quantity NUMERIC(12,3) NOT NULL CHECK (quantity > 0),
    unit_price NUMERIC(12,2) NOT NULL CHECK (unit_price > 0),
    unit_cost_at_sale NUMERIC(12,2) NOT NULL CHECK (unit_cost_at_sale >= 0),
    PRIMARY KEY (sale_id, product_id)
);

CREATE TABLE IF NOT EXISTS payment (
    payment_id SERIAL PRIMARY KEY,
    customer_id INTEGER NOT NULL REFERENCES customer(customer_id),
    user_id INTEGER NOT NULL REFERENCES app_user(user_id),
    payment_date TIMESTAMP NOT NULL DEFAULT NOW(),
    amount NUMERIC(12,2) NOT NULL CHECK (amount > 0)
);

CREATE INDEX IF NOT EXISTS idx_sale_datetime ON sale(sale_datetime);
CREATE INDEX IF NOT EXISTS idx_sale_customer ON sale(customer_id);
CREATE INDEX IF NOT EXISTS idx_payment_customer ON payment(customer_id);
BEGIN;
ALTER TABLE app_user ADD COLUMN IF NOT EXISTS must_change_password boolean NOT NULL DEFAULT true;
ALTER TABLE product ADD COLUMN IF NOT EXISTS quantity_type text NOT NULL DEFAULT 'Count' CHECK (quantity_type IN ('Count','Measure'));
-- Preserve existing fractional inventory and transactions as measured items.
UPDATE product p SET quantity_type='Measure' WHERE stock<>trunc(stock) OR reorder_level<>trunc(reorder_level) OR EXISTS (SELECT 1 FROM sale_item s WHERE s.product_id=p.product_id AND s.quantity<>trunc(s.quantity)) OR EXISTS (SELECT 1 FROM delivery_item d WHERE d.product_id=p.product_id AND d.quantity<>trunc(d.quantity));
CREATE UNIQUE INDEX IF NOT EXISTS category_name_ci ON category(lower(btrim(category_name)));
ALTER TABLE sale ADD COLUMN IF NOT EXISTS voided_at timestamp;
ALTER TABLE sale ADD COLUMN IF NOT EXISTS voided_by integer REFERENCES app_user(user_id);
CREATE TABLE IF NOT EXISTS delivery_correction (
 correction_id serial PRIMARY KEY, delivery_id integer NOT NULL, product_id integer NOT NULL,
 quantity numeric(12,3) NOT NULL CHECK(quantity>=0), unit_cost numeric(12,2) NOT NULL CHECK(unit_cost>0),
 reason text NOT NULL, corrected_by integer NOT NULL REFERENCES app_user(user_id), corrected_at timestamp NOT NULL DEFAULT now(),
 FOREIGN KEY(delivery_id,product_id) REFERENCES delivery_item(delivery_id,product_id));
CREATE TABLE IF NOT EXISTS login_attempt (username text PRIMARY KEY, failures integer NOT NULL DEFAULT 0, blocked_until timestamptz, last_attempt timestamptz NOT NULL DEFAULT now());
COMMIT;

-- DEMONSTRATION ONLY: public shared credentials. Never use on production data.
-- Run only on a dedicated local demo database. Existing accounts are never changed.
BEGIN;
LOCK TABLE app_user IN SHARE ROW EXCLUSIVE MODE;
INSERT INTO app_user (full_name, username, password_hash, role, must_change_password)
SELECT v.full_name, v.username, v.password_hash, v.role, v.must_change_password
FROM (VALUES
    ('Demo Owner', 'owner', '05767dfa0a810bfacf9b319c1b8e5459$cae9a9d7f56b03882bf9c6801006186373578d6cd0a9519399f5ab4e0d0032fe', 'Owner', FALSE),
    ('Demo Manager', 'manager', '12421c2e623e3e12c7d94000b6bac999$182bf627ebe191fb620842dee467faffcccac50e14cd84c725f36ebcdce91905', 'Manager', FALSE),
    ('Demo Cashier', 'cashier', 'a0aeed8538c0f0ff61c5e30bc8a3bd4f$036fbfe4b081670f96abf78d0f8045d47fb592e244673a6c7ba6df0493846b2d', 'Cashier', FALSE)
) AS v(full_name, username, password_hash, role, must_change_password)
WHERE NOT EXISTS (SELECT 1 FROM app_user)
ON CONFLICT (username) DO NOTHING;
COMMIT;
