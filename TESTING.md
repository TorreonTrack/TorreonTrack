# Acceptance checks

Run on a disposable PostgreSQL database. These are manual verification steps, not claims of completed integration tests.

| Issue | Check |
|---|---|
| #5 | Sign in as Cashier: Home shows stock and balances but no sales/collection totals; Owner and Manager retain totals. |
| #6 | Run seed_demo.py after Owner setup; check low stock, inactive customer, positive balances, two dates, cash/credit and payment reports. |
| #9 | Two sessions pay the full same balance simultaneously: only one succeeds; balance is zero. |
| #10 | Add item at 25; edit price to 30 in another session; checkout must reject; remove/re-add and complete at 30. |
| #11 | Count product cannot accept 0.5 in sales/deliveries or direct transaction calls; measured product accepts 0.5. |
| #12 | Check SHOW TIMEZONE in an app connection; insert a 06:30 Manila sale and verify correct report day. |
| #13 | Owner creates Manager, Manager can only create Cashier; first login requires password change; seven characters rejected; Owner deactivates Cashier; login and next rerun blocked. |
| #14 | Duplicate username/category and insufficient stock display clear messages; force a DB error and check generic UI message and server log. |
| #15 | Five wrong passwords, then correct password from another session: rejected until five minutes pass. |
| #16 | setup_admin.py prompts for Owner. |
| #17 | Void unpaid 2 x 20 credit sale: stock +2, balance -40, sale retained with actor/time, excluded from reports. Repeat void rejected. Test paid-sale rejection and cashier access. |
| #18 | Receive 10 at 1500 then 10 at 15, sell one, correct first receipt to 15: stock 19 and average cost 15; report cost 15; original and correction visible. Reverse an unused receipt by setting quantity zero; reject reversal if historical stock would be negative. |
| #19 | Deactivate requires confirmation; inactive item is visible in management and can be reactivated; stock/history preserved. |
| #20 | Check 40.00 amounts and 8 / 1.5 quantities in tables; report calculations remain numeric. |
| #21 | Create Drinks then drinks: second rejected. Lower a 40 balance's limit to 10: warning and zero available. |

Verification in the editing environment: Python syntax compilation; PostgreSQL and Streamlit were not installed, so live database, concurrency, visual and migration checks remain necessary. Historical replay assumes inventory started at zero and all stock movements are recorded in deliveries and sales; review legacy manually adjusted stock before correcting deliveries.
