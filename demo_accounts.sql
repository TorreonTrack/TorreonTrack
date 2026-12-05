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
