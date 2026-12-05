# TorreonTrack – Sales, Inventory and Credit Management System

A Streamlit and PostgreSQL application for Torreon Store sales, stock, customer tabs and merchandise reports. Device charging, e-load, GCash, payroll, online orders and barcode scanning are outside scope.

## Group and paper

Members are listed as named in the November 2026 research paper. The following work assignments are proposed for group confirmation; they are not claims of completed individual contributions. Quian Q. Patrimonio is identified as the interviewer in the paper's appendix (page 18).

| Member | Assigned role | Assigned responsibilities |
|---|---|---|
| Patrimonio, Quian Q. | Project Lead, Lead Researcher, Database and Backend Developer | Research paper writing and revisions, client interview, requirements analysis, project coordination, business rules, system architecture, ER diagrams, database design, PostgreSQL schema, backend transactions, authentication, security and system integration. |
| Centural, Venisse Ariane | Research and Documentation Assistant | Proofreading, document formatting, README maintenance and supporting research documentation. |
| Abenio, Breah Ellouis R. | Assistant Backend Developer | Sales and payment validation, stock corrections and transaction error handling. |
| Laraga, Clark Jhon | Frontend Developer | Streamlit layout, navigation, forms, role-specific views and display formatting. |
| Gala, Trisha Marie | Quality Assurance and Testing | Acceptance testing, regression checks, demo data and demonstration preparation. |

Current project paper: [TorreonTrack research paper](https://docs.google.com/document/d/1zb5MbtQXzgnmJRvyOGjjS0NTiXObUJy62A-KOvrBwwI/edit?usp=sharing). 

## Access rules — proposed Table 2 wording

| Function | Owner | Manager | Cashier |
|---|---|---|---|
| Home product availability and customer balances | Yes | Yes | Yes |
| Home sales and collection totals, Reports | Yes | Yes | No |
| Sales, stock lookup, customer registration and payments | Yes | Yes | Yes |
| Approve tab limits, manage products and suppliers, restock, void sales, correct deliveries | Yes | Yes | No |
| Create Cashier accounts | Yes | Yes | No |
| Create Manager accounts, deactivate non-Owner accounts | Yes | No | No |
| Change own password | Yes | Yes | Yes |

Cashier-created customers start with zero approved limit. Update the actual paper's Table 2 to match this proposal; the supplied PDF (page 8) still permits Managers to create Manager accounts and describes manual database deactivation. Update these statements to match the revised application.

## Setup

Install Python 3.10+ and PostgreSQL. Create an empty database named `torreontrack`, copy `.env.example` to `.env`, and fill in your local database credentials. Never commit `.env`.

```bash
python -m venv venv
```

Activate with `venv\Scripts\activate` (Windows) or `source venv/bin/activate` (macOS/Linux), then:

```bash
pip install -r requirements.txt
psql -U postgres -d torreontrack -v ON_ERROR_STOP=1 -f schema.sql
python setup_admin.py
streamlit run app.py
```

Alternatively run `schema.sql` in pgAdmin Query Tool on the selected database. The app opens at http://localhost:8501. The Owner chooses a permanent password of at least eight characters.

## Quick defense setup — shared demo logins

On each laptop, create an empty local PostgreSQL database (for example `torreontrack_demo`), set `DB_NAME` and the local PostgreSQL password in `.env`, and execute **schema_demo.sql** in pgAdmin instead of schema.sql. This creates the schema and all three demo accounts automatically, without running setup_admin.py. If the demo schema already exists but has no accounts, execute demo_accounts.sql instead. Neither script overwrites existing accounts or resets passwords. Use the existing account if the database already has users.

| Role | Username | Demo password |
|---|---|---|
| Owner | owner | Owner@123 |
| Manager | manager | Manager@123 |
| Cashier | cashier | Cashier@123 |

After installing dependencies, optionally run `python seed_demo.py` to populate empty business tables, then `python -m streamlit run app.py`. Demo accounts use the same salted PBKDF2 password format as normal accounts. These publicly known passwords are for a local, isolated demonstration only; do not use them with real store data or expose the demo application to the network. For real deployment use schema.sql and setup_admin.py with a unique private password. Each device has its own database unless explicitly connected to a shared database; demo records do not synchronize automatically.

## Upgrade an existing database

Back up the database first, stop all app instances, then run `psql -U postgres -d torreontrack -v ON_ERROR_STOP=1 -f migration.sql` (or execute the file in pgAdmin). Do not drop tables. If case-insensitive duplicate categories already exist, the migration rolls back: review them, reassign product references to the chosen canonical category and remove duplicates before retrying. Existing accounts are required to change their passwords once. Existing products with fractional stock, reorder levels or historical transactions are classified as Measure; review this classification in Products & Stock. Existing timestamps are timezone-naive; verify whether old records were stored in UTC or Manila before changing them. New sessions use Asia/Manila; no automatic historical timestamp conversion is performed.

## Demo data

Use a separate empty demo database, configure `.env`, run schema and Owner setup, then run `python seed_demo.py`. It adds sample categories, supplier, counted/measured products, deliveries, active/inactive customers, cash and credit sales across two days, low stock and a payment. The script refuses nonempty business tables; if interrupted, recreate the demo database rather than rerunning on partial data.

## Business rules and decisions

- Stock enters through deliveries (BR7). Weighted-average costs are rounded to two decimals at each receipt. A delivery correction records the original and each revision, recalculates stock and historical sale costs, and rejects corrections that would cause negative historical stock. Quantity zero reverses a delivery line.
- Credit sales and payments lock the customer row and use the live balance (BR14/BR15). Lower limits are allowed with a warning and zero available tab. A stale cart price is rejected rather than silently changing the amount due.
- Voided sales remain recorded with actor/time, are excluded from balances and reports, and restore stock at the original sale cost. A credit sale cannot be voided if doing so would leave payments exceeding purchases; payment reconciliation/refunds are not implemented. Cash voids do not process physical refunds automatically.
- Inactive products cannot be sold or restocked; they can be reactivated. Inactive customers can still pay outstanding balances (BR17).
- Reports separate tab collections from merchandise sales (BR18). Gross profit excludes sales without recorded costs and is not net profit.
- Five failed login attempts trigger a five-minute account-name lockout, persisted in PostgreSQL. Temporary passwords must be replaced before access. Owner accounts cannot be deactivated through the UI to avoid losing administrative access.

## Files

| File | Purpose |
|---|---|
| `app.py` | Streamlit pages, role navigation, forms and display formatting. |
| `db.py` | Database connection, authentication, transactions and business rules. |
| `schema.sql` | Fresh database schema, including the new tables and columns. |
| `migration.sql` | Upgrade an existing database without deleting transaction history. |
| `setup_admin.py` | Create the initial Owner account. |
| `schema_demo.sql` | Create a fresh demonstration schema and three predefined accounts. |
| `demo_accounts.sql` | Add demo accounts to an initialized, account-empty demo database. |
| `seed_demo.py` | Generate sample demo business records. |
| `requirements.txt` | Python dependencies. |
| `.env.example` | Example local database configuration. |
| `.gitignore` | Excludes credentials, environments and generated files. |
| `TESTING.md` | Acceptance checks and verification limits. |
