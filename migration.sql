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

