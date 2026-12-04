import streamlit as st
import pandas as pd
from decimal import Decimal
from datetime import date, datetime, time, timedelta
from db import (
    query, execute, scalar, authenticate, create_sale, record_delivery,
    customer_balance, get_conn, record_payment, void_sale, correct_delivery, change_password, friendly_error, quantity, RuleError, MIN_PASSWORD, hash_password, update_product
)

st.set_page_config(page_title="TorreonTrack", page_icon="🛒", layout="wide")

st.markdown("""
<style>
    .block-container {padding-top: 5rem; padding-bottom: 2rem;}
    .main-title {font-size: 2rem; font-weight: 750; color: inherit;}
    .subtle {color: inherit;}
    div[data-testid="stMetric"] {border: 1px solid currentColor; padding: 14px; border-radius: 12px;}
</style>
""", unsafe_allow_html=True)

def money(value):
    return f"PHP {Decimal(str(value or 0)):,.2f}"

def show_table(df, **kwargs):
    display = df.copy()
    for col in display.columns:
        if col in {"Balance", "Approved limit", "Sell price", "Average cost", "Unit cost", "Amount", "Sales", "Revenue", "Total", "Corrected cost"}:
            display[col] = display[col].map(lambda v: f"{v:,.2f}" if pd.notna(v) else "")
        elif col in {"Stock", "Reorder", "Available stock", "Reorder level", "Qty", "Quantity", "Qty sold", "Corrected quantity"}:
            display[col] = display[col].map(lambda v: format(Decimal(str(v)).normalize(), 'f') if pd.notna(v) else "")
    st.dataframe(display, **kwargs)

def safe_execute(sql, params=None):
    try:
        return execute(sql, params)
    except Exception as e:
        st.error(friendly_error(e))
        st.stop()

def is_manager():
    return st.session_state.user["role"] in ("Owner", "Manager")

def load_df(sql, params=None):
    rows = query(sql, params)
    return pd.DataFrame(rows) if rows else pd.DataFrame()

def login_screen():
    left, center, right = st.columns([1, 1.2, 1])
    with center:
        st.markdown("<div class='main-title'>TorreonTrack</div>", unsafe_allow_html=True)
        st.subheader("Torreon Store")
        st.caption("Household sales, stock and customer tabs")
        with st.form("login_form"):
            username = st.text_input("Username")
            password = st.text_input("Password", type="password")
            submitted = st.form_submit_button("Log in", use_container_width=True)
        if submitted:
            try:
                user = authenticate(username.strip(), password)
            except Exception as e:
                st.error(friendly_error(e))
                st.stop()
            if user:
                st.session_state.user = user
                st.rerun()
            else:
                st.error("Incorrect username or password, or login temporarily blocked. After five failures, wait five minutes.")
        st.caption("Your account determines what you can access.")

def main():
    if "user" not in st.session_state:
        login_screen()
        st.stop()

    user = st.session_state.user
    try:
        accounts = query("SELECT user_id,full_name,username,role,must_change_password FROM app_user WHERE user_id=%s AND is_active", (user['user_id'],))
    except Exception as e:
        st.error(friendly_error(e)); st.stop()
    if not accounts:
        st.session_state.clear(); st.rerun()
    user = st.session_state.user = dict(accounts[0])
    with st.sidebar:
        st.markdown("## TorreonTrack")
        st.caption("Torreon Store")
        st.write(f"**{user['full_name']}**")
        st.caption(f"Role: {user['role']}")
        section = st.radio("Section", ["Store operations", "Management", "My account"] if is_manager() else ["Store operations", "My account"])
        pages = ["Home", "New Sale", "Stock Lookup", "Customers & Tabs"] if section == "Store operations" else (["Products & Stock", "Restocking", "Reports", "User Accounts", "Sales History"] if section == "Management" else ["Change Password"])
        page = st.radio("Navigation", pages)
        if user['must_change_password']:
            page = "Change Password"
        if st.button("Log out", use_container_width=True):
            st.session_state.clear()
            st.rerun()

    st.markdown(f"<div class='main-title'>{page}</div>", unsafe_allow_html=True)
    st.caption("Torreon Store | Sales, inventory and credit management")

    # HOME
    if page == "Home":
        today = scalar("SELECT CURRENT_DATE")
        if is_manager():
            sales = query("""
                SELECT
                  COALESCE(SUM(si.quantity*si.unit_price),0) AS total,
                  COALESCE(SUM(CASE WHEN s.payment_type='Cash' THEN si.quantity*si.unit_price ELSE 0 END),0) AS cash,
                  COALESCE(SUM(CASE WHEN s.payment_type='Credit' THEN si.quantity*si.unit_price ELSE 0 END),0) AS credit
                FROM sale s JOIN sale_item si ON si.sale_id=s.sale_id
                WHERE s.voided_at IS NULL AND s.sale_datetime::date=%s
            """, (today,))[0]
            collections = scalar("SELECT COALESCE(SUM(amount),0) FROM payment WHERE payment_date::date=%s", (today,))
            a,b,c = st.columns(3)
            a.metric("Merchandise sales today", money(sales["total"]))
            b.metric("Cash sales", money(sales["cash"]))
            c.metric("Tab sales", money(sales["credit"]))
            st.info(f"Tab payments received today: **{money(collections)}**  |  Cash collected (cash sales + tab payments): **{money(Decimal(sales['cash']) + Decimal(collections or 0))}**")
        st.subheader("Products to restock")
        low = load_df("""
            SELECT product_name AS "Product", stock AS "Stock", reorder_level AS "Reorder"
            FROM product WHERE is_active=TRUE AND stock<=reorder_level ORDER BY product_name
        """)
        show_table(low, use_container_width=True, hide_index=True)
        st.subheader("Outstanding customer tabs")
        tabs = load_df("""
            SELECT c.display_name AS "Customer",
              COALESCE(x.balance,0) AS "Balance", c.tab_limit AS "Approved limit"
            FROM customer c
            LEFT JOIN (
              SELECT z.customer_id, SUM(z.amount) AS balance FROM (
                SELECT s.customer_id, SUM(si.quantity*si.unit_price) AS amount
                FROM sale s JOIN sale_item si ON si.sale_id=s.sale_id
                WHERE s.voided_at IS NULL AND s.payment_type='Credit' GROUP BY s.customer_id
                UNION ALL
                SELECT customer_id, -SUM(amount) FROM payment GROUP BY customer_id
              ) z GROUP BY z.customer_id
            ) x ON x.customer_id=c.customer_id
            WHERE COALESCE(x.balance,0)>0
            ORDER BY "Balance" DESC
        """)
        show_table(tabs, use_container_width=True, hide_index=True)

    # NEW SALE
    elif page == "New Sale":
        products = query("SELECT product_id, product_name, price, stock, quantity_type FROM product WHERE is_active=TRUE ORDER BY product_name")
        if not products:
            st.warning("No active products yet. Ask a manager to add products.")
            st.stop()
        product_map = {f"{p['product_name']} (#{p['product_id']}, stock: {format(p['stock'].normalize(), 'f')}, {p['quantity_type']})": p for p in products}
        selected = st.selectbox("Find merchandise", list(product_map))
        counted = product_map[selected]['quantity_type'] == 'Count'
        with st.form("add_cart"):
            qty = st.number_input("Quantity", min_value=1, value=1, step=1, key="count_sale_qty") if counted else st.number_input("Quantity", min_value=0.001, value=1.0, step=0.001, format="%.3f", key="measure_sale_qty")
            add = st.form_submit_button("Add item")
        if add:
            p = product_map[selected]
            cart = st.session_state.setdefault("cart", [])
            existing = next((x for x in cart if x["product_id"] == p["product_id"]), None)
            if existing:
                existing["quantity"] = Decimal(str(existing["quantity"])) + Decimal(str(qty))
                existing["price"] = p["price"]
            else:
                cart.append({"product_id": p["product_id"], "name": p["product_name"],
                             "quantity": Decimal(str(qty)), "price": p["price"]})
            st.success("Item added.")
        cart = st.session_state.setdefault("cart", [])
        st.subheader("Current sale")
        if cart:
            for i, item in enumerate(cart):
                col1,col2,col3,col4 = st.columns([4,1,2,1])
                col1.write(item["name"])
                col2.write(format(Decimal(str(item["quantity"])).normalize(), "f"))
                col3.write(money(item["quantity"] * item["price"]))
                if col4.button("Remove", key=f"remove_{i}"):
                    cart.pop(i)
                    st.rerun()
            total = sum(Decimal(str(x["quantity"])) * Decimal(str(x["price"])) for x in cart)
            st.markdown(f"### Total: {money(total)}")
            method = st.radio("Payment method", ["Cash", "Credit"], horizontal=True)
            customer_id = None
            if method == "Credit":
                customers = query("SELECT customer_id, display_name, tab_limit FROM customer WHERE is_active=TRUE ORDER BY display_name")
                if customers:
                    cm = {f"{x['display_name']} (#{x['customer_id']}, limit {money(x['tab_limit'])})": x for x in customers}
                    chosen = st.selectbox("Customer (tab only)", list(cm))
                    customer_id = cm[chosen]["customer_id"]
                    bal = customer_balance(customer_id)
                    st.caption(f"Current balance: {money(bal)} | Available: {money(max(Decimal(0), Decimal(cm[chosen]['tab_limit'])-bal))}")
                else:
                    st.warning("Register a customer before making a tab sale.")
            cash_received = None
            if method == "Cash":
                cash_received = st.number_input("Cash received", min_value=0.0, value=float(total), step=1.0)
                st.write(f"Change: **{money(max(Decimal('0'), Decimal(str(cash_received))-total))}**")
            col1,col2 = st.columns(2)
            with col1:
                if st.button("Complete sale", type="primary", use_container_width=True):
                    if method == "Cash" and Decimal(str(cash_received)) < total:
                        st.error("Cash received is less than the total.")
                    elif method == "Credit" and not customer_id:
                        st.error("Select a registered customer.")
                    else:
                        try:
                            sale_id = create_sale(user["user_id"], method, customer_id, cart)
                            st.session_state.cart = []
                            st.success(f"Sale #{sale_id} saved successfully.")
                            st.rerun()
                        except Exception as e:
                            st.error(friendly_error(e))
            with col2:
                if st.button("Clear sale", use_container_width=True):
                    st.session_state.cart = []
                    st.rerun()
        else:
            st.info("No items in the sale yet. Find a product and add its quantity.")

    # STOCK LOOKUP
    elif page == "Stock Lookup":
        df = load_df("""
            SELECT p.product_name AS "Product", c.category_name AS "Category",
                   p.price AS "Sell price", p.stock AS "Available stock",
                   p.reorder_level AS "Reorder level", p.quantity_type AS "Sold by"
            FROM product p JOIN category c ON c.category_id=p.category_id
            WHERE p.is_active=TRUE ORDER BY p.product_name
        """)
        show_table(df, use_container_width=True, hide_index=True)

    # PRODUCTS & STOCK
    elif page == "Products & Stock":
        product_section = st.radio("Product tasks", ["Product list", "Add merchandise", "Categories"], horizontal=True)
        if product_section == "Add merchandise":
            st.subheader("Add merchandise")
            st.caption("Record the first delivery in Restocking to add stock and set the average cost.")
            categories = query("SELECT category_id, category_name FROM category ORDER BY category_name")
            with st.form("add_product"):
                name = st.text_input("Product name")
                if categories:
                    cat_map = {x["category_name"]: x["category_id"] for x in categories}
                    cat_name = st.selectbox("Category", list(cat_map))
                else:
                    cat_map, cat_name = {}, None
                    st.warning("Add a category first.")
                price = st.number_input("Selling price (PHP)", min_value=0.01, value=1.0)
                kind = st.selectbox("Sold by", ["Count", "Measure"])
                reorder = st.number_input("Reorder level", min_value=0.0, value=0.0, format="%.3f")
                submitted = st.form_submit_button("Save product")
            if submitted:
                if not name.strip() or not categories:
                    st.error("Enter a product name and make sure a category exists.")
                else:
                    try:
                        quantity(reorder, kind, True)
                    except RuleError as e:
                        st.error(str(e)); st.stop()
                    safe_execute("INSERT INTO product(product_name,category_id,price,reorder_level,quantity_type) VALUES (%s,%s,%s,%s,%s)", (name.strip(),cat_map[cat_name],price,reorder,kind))
                    st.success("Product added.")
                    st.rerun()

        if product_section == "Product list":
            st.subheader("Product list")
            df = load_df("""
                SELECT p.product_id AS "ID", p.product_name AS "Product",
                       c.category_name AS "Category", p.price AS "Sell price",
                       p.stock AS "Stock", p.reorder_level AS "Reorder", p.average_cost AS "Average cost", p.quantity_type AS "Sold by", p.is_active AS "Active"
                FROM product p JOIN category c ON c.category_id=p.category_id
                ORDER BY p.product_name
            """)
            show_table(df, use_container_width=True, hide_index=True)
            if not df.empty:
                ids = dict(zip(df["Product"] + " (#" + df["ID"].astype(str) + ")", df["ID"]))
                search = st.text_input("Search products by name or ID")
                matches = [x for x in ids if search.casefold() in x.casefold()]
                if not matches:
                    st.info("No matching products."); st.stop()
                chosen = st.selectbox("Select product to edit or change status", matches)
                selected_id = int(ids[chosen])
                with st.form(f"edit_product_{selected_id}"):
                    new_price = st.number_input("New selling price", min_value=0.01, format="%.2f", value=float(df.loc[df["ID"]==selected_id, "Sell price"].iloc[0]))
                    new_reorder = st.number_input("New reorder level", min_value=0.0, format="%.3f", value=float(df.loc[df["ID"]==selected_id, "Reorder"].iloc[0]))
                    new_kind = st.selectbox("Sold by", ["Count", "Measure"], index=0 if df.loc[df["ID"]==selected_id,"Sold by"].iloc[0]=="Count" else 1)
                    save_edit = st.form_submit_button("Update product")
                if save_edit:
                    try:
                        quantity(new_reorder, new_kind, True)
                    except RuleError as e:
                        st.error(str(e)); st.stop()
                    update_product(user["user_id"], selected_id, new_price, new_reorder, new_kind)
                    st.success("Product updated.")
                    st.rerun()
                active = bool(df.loc[df["ID"]==selected_id,"Active"].iloc[0])
                with st.expander("Deactivate selected product" if active else "Reactivate selected product"):
                    st.write("Transaction history and inventory are retained.")
                    if st.checkbox("I confirm this status change", key=f"confirm_product_{selected_id}_{active}") and st.button("Confirm product deactivation" if active else "Confirm product reactivation", key=f"product_status_{selected_id}"):
                        safe_execute("UPDATE product SET is_active=%s WHERE product_id=%s", (not active, selected_id))
                        st.rerun()
        if product_section == "Categories":
            categories = query('SELECT category_name AS "Category" FROM category ORDER BY category_name')
            st.divider()
            st.subheader("Manage categories")
            show_table(pd.DataFrame(categories), hide_index=True)
            with st.form("add_category"):
                category_name = st.text_input("New category name")
                cat_submit = st.form_submit_button("Add category")
            if cat_submit and not category_name.strip():
                st.error("Enter a category name.")
            if cat_submit and category_name.strip():
                safe_execute("INSERT INTO category(category_name) VALUES (%s)", (category_name.strip(),))
                st.success("Category saved.")
                st.rerun()

    # RESTOCKING
    elif page == "Restocking":
        suppliers = query("SELECT supplier_id,supplier_name FROM supplier ORDER BY supplier_name")
        with st.expander("Add supplier"):
            with st.form("add_supplier"):
                supplier_name = st.text_input("Supplier name")
                contact = st.text_input("Contact number (optional)")
                ok = st.form_submit_button("Save supplier")
            if ok and supplier_name.strip():
                safe_execute("INSERT INTO supplier(supplier_name,contact_no) VALUES (%s,%s)", (supplier_name.strip(),contact.strip() or None))
                st.success("Supplier added.")
                st.rerun()
        products = query("SELECT product_id,product_name,quantity_type FROM product WHERE is_active=TRUE ORDER BY product_name")
        if suppliers and products:
            sm = {x["supplier_name"]: x["supplier_id"] for x in suppliers}
            pm = {f"{x['product_name']} (#{x['product_id']}, {x['quantity_type']})": x for x in products}
            product_name = st.selectbox("Product", list(pm))
            counted = pm[product_name]["quantity_type"] == "Count"
            with st.form("delivery_form"):
                supplier = st.selectbox("Supplier", list(sm))
                qty = st.number_input("Received quantity", min_value=1, value=1, step=1, key="count_delivery") if counted else st.number_input("Received quantity", min_value=0.001, value=1.0, step=0.001, format="%.3f", key="measure_delivery")
                unit_cost = st.number_input("Unit cost (PHP)", min_value=0.01, value=1.0)
                save = st.form_submit_button("Confirm delivery")
            if save:
                try:
                    record_delivery(user["user_id"], sm[supplier],
                        [{"product_id":pm[product_name]["product_id"],"quantity":qty,"unit_cost":unit_cost}])
                    st.success("Delivery recorded and stock updated.")
                    st.rerun()
                except Exception as e:
                    st.error(friendly_error(e))
        else:
            st.info("Add at least one supplier and one active product.")
        st.subheader("Recent deliveries")
        df = load_df("""
            SELECT d.delivery_id AS "Delivery #", d.delivery_date AS "Date",
                   s.supplier_name AS "Supplier", p.product_name AS "Product",
                   di.quantity AS "Qty", di.unit_cost AS "Unit cost"
            FROM delivery d JOIN supplier s ON s.supplier_id=d.supplier_id
            JOIN delivery_item di ON di.delivery_id=d.delivery_id
            JOIN product p ON p.product_id=di.product_id
            ORDER BY d.delivery_date DESC LIMIT 50
        """)
        show_table(df, use_container_width=True, hide_index=True)

        st.subheader("Correct or reverse delivery")
        lines = query("""SELECT di.delivery_id,di.product_id,p.product_name,p.quantity_type,COALESCE(x.quantity,di.quantity) AS quantity,COALESCE(x.unit_cost,di.unit_cost) AS unit_cost FROM delivery_item di JOIN product p USING(product_id) LEFT JOIN LATERAL (SELECT quantity,unit_cost FROM delivery_correction dc WHERE dc.delivery_id=di.delivery_id AND dc.product_id=di.product_id ORDER BY correction_id DESC LIMIT 1) x ON true ORDER BY di.delivery_id DESC""")
        if lines:
            choices = {f"Delivery #{x['delivery_id']} / {x['product_name']} (#{x['product_id']})":x for x in lines}
            line = choices[st.selectbox("Delivery line", list(choices))]
            with st.form(f"correct_{line['delivery_id']}_{line['product_id']}"):
                st.caption("Set quantity to zero to reverse the delivery line. Historical stock must remain nonnegative.")
                q = st.number_input("Corrected quantity", min_value=0, value=int(line['quantity']), step=1) if line['quantity_type']=='Count' else st.number_input("Corrected quantity", min_value=0.0, value=float(line['quantity']), step=0.001, format="%.3f")
                cost = st.number_input("Corrected unit cost", min_value=0.01, value=float(line['unit_cost']), format="%.2f")
                reason = st.text_input("Correction reason")
                confirm = st.checkbox("Confirm correction and cost recalculation")
                submitted = st.form_submit_button("Save correction")
            if submitted:
                try:
                    if not confirm: raise RuleError("Confirm the correction first.")
                    correct_delivery(user['user_id'],line['delivery_id'],line['product_id'],q,cost,reason); st.rerun()
                except Exception as e: st.error(friendly_error(e))
        show_table(load_df('SELECT dc.delivery_id AS "Delivery #", p.product_name AS "Product", dc.quantity AS "Corrected quantity", dc.unit_cost AS "Corrected cost", dc.reason AS "Reason", dc.corrected_at AS "Date", u.username AS "Corrected by" FROM delivery_correction dc JOIN product p USING(product_id) JOIN app_user u ON u.user_id=dc.corrected_by ORDER BY correction_id DESC'), hide_index=True)

    # CUSTOMERS & TABS
    elif page == "Customers & Tabs":
        customer_section = st.radio("Customer tasks", ["Customer details", "Register customer"], horizontal=True)
        if customer_section == "Register customer":
            st.subheader("Register customer")
            with st.form("new_customer"):
                display_name = st.text_input("Customer name or nickname")
                contact_no = st.text_input("Contact number (optional)")
                tab_limit = 0
                if is_manager():
                    tab_limit = st.number_input("Approved tab limit (PHP)", min_value=0.0, value=0.0)
                else:
                    st.caption("The customer starts with a PHP 0.00 tab limit until a manager approves a limit.")
                add_customer = st.form_submit_button("Register customer")
            if add_customer:
                if display_name.strip():
                    safe_execute("INSERT INTO customer(display_name,contact_no,tab_limit) VALUES (%s,%s,%s)",
                            (display_name.strip(), contact_no.strip() or None, tab_limit if is_manager() else 0))
                    st.success("Customer registered.")
                    st.rerun()
                else:
                    st.error("Customer name is required.")

            st.stop()
        customers = query("SELECT customer_id,display_name,tab_limit,is_active FROM customer ORDER BY display_name,customer_id")
        if customers:
            cmap = {
                f"{c['display_name']} (#{c['customer_id']})" + ("" if c["is_active"] else " — Inactive"): c
                for c in customers
            }
            search = st.text_input("Search customer name or ID")
            matches = [x for x in cmap if search.casefold() in x.casefold()]
            if not matches:
                st.info("No matching customers."); st.stop()
            selected = st.selectbox("Find customer / nickname", matches)
            customer = cmap[selected]
            balance = customer_balance(customer["customer_id"])
            available = max(Decimal(0), Decimal(customer["tab_limit"]) - balance)
            if balance > customer["tab_limit"]:
                st.warning("Current balance exceeds approved limit. Further tab sales are blocked.")
            a,b,c = st.columns(3)
            a.metric("Current balance", money(balance))
            b.metric("Approved limit", money(customer["tab_limit"]))
            c.metric("Available tab", money(available))
            if is_manager() and customer["is_active"]:
                with st.form(f"edit_limit_{customer['customer_id']}"):
                    limit = st.number_input("Edit approved limit (PHP)", min_value=0.0, value=float(customer["tab_limit"]))
                    update_limit = st.form_submit_button("Update approved limit")
                if update_limit:
                    if Decimal(str(limit)) < balance:
                        st.warning("Approved limit is below the current balance. Available tab will be zero.")
                    safe_execute("UPDATE customer SET tab_limit=%s WHERE customer_id=%s AND is_active=TRUE", (limit,customer["customer_id"]))
                    st.success("Approved limit updated.")
                    st.rerun()
                with st.expander("Deactivate customer"):
                    st.write("Deactivation blocks future tab sales. Purchase history and outstanding payments remain available.")
                    if st.button("Confirm customer deactivation", key=f"deactivate_{customer['customer_id']}"):
                        safe_execute("UPDATE customer SET is_active=FALSE WHERE customer_id=%s AND is_active=TRUE",
                                (customer["customer_id"],))
                        st.rerun()
            st.subheader("Purchases and payments")
            history = load_df("""
                SELECT s.sale_datetime AS "Date", CASE WHEN s.voided_at IS NULL THEN 'Tab purchase' ELSE 'Voided tab purchase' END AS "Transaction",
                       SUM(si.quantity*si.unit_price) AS "Amount", u.full_name AS "Recorded by"
                FROM sale s JOIN sale_item si ON si.sale_id=s.sale_id
                JOIN app_user u ON u.user_id=s.user_id
                WHERE s.customer_id=%s AND s.payment_type='Credit'
                GROUP BY s.sale_id,s.sale_datetime,u.full_name
                UNION ALL
                SELECT p.payment_date, 'Payment', -p.amount, u.full_name
                FROM payment p JOIN app_user u ON u.user_id=p.user_id
                WHERE p.customer_id=%s
                ORDER BY "Date" DESC
            """, (customer["customer_id"],customer["customer_id"]))
            show_table(history, use_container_width=True, hide_index=True)
            st.subheader("Payment received")
            with st.form(f"record_payment_{customer['customer_id']}"):
                amount = st.number_input("Payment amount (PHP)", min_value=0.01, value=1.0)
                save_payment = st.form_submit_button("Record payment")
            if save_payment:
                try:
                    record_payment(user["user_id"],customer["customer_id"],amount)
                    st.success("Payment recorded.")
                    st.rerun()
                except Exception as e:
                    st.error(friendly_error(e))
        else:
            st.info("No customers registered yet.")

    # REPORTS
    elif page == "Reports":
        col1,col2 = st.columns(2)
        start = col1.date_input("From", value=scalar("SELECT CURRENT_DATE")-timedelta(days=6))
        end = col2.date_input("To", value=scalar("SELECT CURRENT_DATE"))
        if start > end:
            st.error("The start date must not be after the end date.")
            st.stop()
        totals = query("""
            SELECT
              COALESCE(SUM(si.quantity*si.unit_price),0) AS sales,
              COALESCE(SUM(si.quantity*si.unit_cost_at_sale),0) AS costs,
              COALESCE(SUM(CASE WHEN s.payment_type='Cash' THEN si.quantity*si.unit_price ELSE 0 END),0) AS cash,
              COALESCE(SUM(CASE WHEN s.payment_type='Credit' THEN si.quantity*si.unit_price ELSE 0 END),0) AS credit
            FROM sale s JOIN sale_item si ON si.sale_id=s.sale_id
            WHERE s.voided_at IS NULL AND s.sale_datetime::date BETWEEN %s AND %s
        """, (start,end))[0]
        collections = load_df("""
            SELECT p.payment_date AS "Date", c.display_name AS "Customer",
                   p.amount AS "Amount"
            FROM payment p JOIN customer c ON c.customer_id=p.customer_id
            WHERE p.payment_date::date BETWEEN %s AND %s
            ORDER BY p.payment_date DESC, p.payment_id DESC
        """, (start,end))
        uncosted_sales = load_df("""
            SELECT s.sale_id AS "Sale #", s.sale_datetime AS "Date", p.product_name AS "Product",
                   si.quantity AS "Quantity", si.quantity*si.unit_price AS "Sales"
            FROM sale s JOIN sale_item si ON si.sale_id=s.sale_id
            JOIN product p ON p.product_id=si.product_id
            WHERE s.voided_at IS NULL AND s.sale_datetime::date BETWEEN %s AND %s AND si.unit_cost_at_sale=0
            ORDER BY s.sale_datetime DESC, s.sale_id DESC, p.product_name
        """, (start,end))
        uncosted_revenue = uncosted_sales["Sales"].sum() if not uncosted_sales.empty else Decimal(0)
        profit = Decimal(totals["sales"]) - uncosted_revenue - Decimal(totals["costs"])
        a,b,c = st.columns(3)
        a.metric("Sales", money(totals["sales"]))
        b.metric("Assigned costs", money(totals["costs"]))
        c.metric("Estimated gross profit", money(profit))
        if not uncosted_sales.empty:
            st.warning(f"Gross profit excludes {money(uncosted_revenue)} in sales with a missing unit cost.")
            with st.expander("Sales with missing unit cost"):
                show_table(uncosted_sales, use_container_width=True, hide_index=True)
        st.caption(f"Cash sales: {money(totals['cash'])} | Tab sales: {money(totals['credit'])}")
        st.subheader("Tab collections")
        st.metric("Tab payments received", money(collections["Amount"].sum() if not collections.empty else 0))
        if not collections.empty:
            show_table(collections, use_container_width=True, hide_index=True)
        st.subheader("Daily merchandise sales")
        daily = load_df("""
            SELECT s.sale_datetime::date AS "Date",
                   SUM(si.quantity*si.unit_price) AS "Sales"
            FROM sale s JOIN sale_item si ON si.sale_id=s.sale_id
            WHERE s.voided_at IS NULL AND s.sale_datetime::date BETWEEN %s AND %s
            GROUP BY s.sale_datetime::date ORDER BY "Date"
        """, (start,end))
        if not daily.empty:
            st.bar_chart(daily.set_index("Date"))
        else:
            st.info("No sales in this date range.")
        st.subheader("Best-selling merchandise by quantity")
        best = load_df("""
            SELECT p.product_name AS "Product", SUM(si.quantity) AS "Qty sold",
                   SUM(si.quantity*si.unit_price) AS "Revenue"
            FROM sale s JOIN sale_item si ON si.sale_id=s.sale_id
            JOIN product p ON p.product_id=si.product_id
            WHERE s.voided_at IS NULL AND s.sale_datetime::date BETWEEN %s AND %s
            GROUP BY p.product_id,p.product_name
            ORDER BY "Qty sold" DESC LIMIT 10
        """, (start,end))
        show_table(best, use_container_width=True, hide_index=True)
        st.caption("Gross profit is sales revenue minus recorded merchandise costs. It is not net profit; operating expenses are excluded.")

    # USER ACCOUNTS
    elif page == "User Accounts":
        st.subheader("Create household user account")
        with st.form("create_user"):
            full_name = st.text_input("Full name")
            username = st.text_input("Username")
            password = st.text_input("Temporary password", type="password")
            role = st.selectbox("Role", ["Manager", "Cashier"] if user["role"] == "Owner" else ["Cashier"])
            save_user = st.form_submit_button("Create account")
        if save_user:
            if not full_name.strip() or not username.strip() or not password:
                st.error("Complete all required fields.")
            else:
                try:
                    safe_execute("""INSERT INTO app_user(full_name,username,password_hash,role,must_change_password)
                               VALUES (%s,%s,%s,%s,true)""",
                            (full_name.strip(),username.strip(),hash_password(password),role))
                    st.success("User account created.")
                except Exception as e:
                    st.error(friendly_error(e))
        st.subheader("Existing accounts")
        users = load_df("SELECT full_name AS \"Name\", username AS \"Username\", role AS \"Role\", is_active AS \"Active\" FROM app_user ORDER BY full_name")
        show_table(users, use_container_width=True, hide_index=True)

        if user["role"] == "Owner":
            candidates = query("SELECT user_id,username FROM app_user WHERE is_active AND user_id<>%s AND role<>'Owner' ORDER BY username", (user['user_id'],))
            if candidates:
                account_map = {x['username']:x['user_id'] for x in candidates}
                chosen = st.selectbox("Account to deactivate", list(account_map))
                if st.checkbox("Confirm account deactivation") and st.button("Deactivate account"):
                    safe_execute("UPDATE app_user SET is_active=false WHERE user_id=%s AND role<>'Owner'", (account_map[chosen],))
                    st.rerun()

    elif page == "Change Password":
        if user['must_change_password']:
            st.warning("You must change your temporary password before using the system.")
        with st.form("password_change"):
            old = st.text_input("Current password", type="password")
            new = st.text_input(f"New password (at least {MIN_PASSWORD} characters)", type="password")
            confirm = st.text_input("Confirm new password", type="password")
            submit = st.form_submit_button("Change password")
        if submit:
            try:
                if new != confirm: raise RuleError("Passwords do not match.")
                change_password(user['user_id'],old,new)
                st.success("Password changed. Please sign in again.")
                st.session_state.clear(); st.rerun()
            except Exception as e: st.error(friendly_error(e))

    elif page == "Sales History":
        if not is_manager():
            st.error("Only Owners and Managers can void sales.")
            st.stop()
        if st.session_state.pop("sale_voided_notice", None):
            st.success("Sale voided successfully. Stock and applicable customer balance have been updated.")
        sales = load_df("""SELECT s.sale_id AS "Sale #", s.sale_datetime AS "Date", s.payment_type AS "Method", c.display_name AS "Customer", SUM(si.quantity*si.unit_price) AS "Total", CASE WHEN s.voided_at IS NULL THEN 'Completed' ELSE 'Voided' END AS "Status", s.voided_at AS "Voided at", u.username AS "Voided by" FROM sale s JOIN sale_item si USING(sale_id) LEFT JOIN customer c USING(customer_id) LEFT JOIN app_user u ON u.user_id=s.voided_by GROUP BY s.sale_id,c.display_name,u.username ORDER BY s.sale_id DESC""")
        show_table(sales, hide_index=True, use_container_width=True)
        if sales.empty:
            st.info("No sales recorded yet.")
        else:
            eligible = sales.loc[sales["Status"] == "Completed"]
            labels = {int(r["Sale #"]): f"#{r['Sale #']} | {r['Method']} | {r['Customer'] or 'Walk-in'} | {money(r['Total'])}" for _, r in eligible.iterrows()}
            if labels:
                sid = st.selectbox("Sale to void", list(labels), format_func=labels.get)
                items = load_df('SELECT p.product_name AS "Product", si.quantity AS "Quantity", si.unit_price AS "Sell price" FROM sale_item si JOIN product p USING(product_id) WHERE si.sale_id=%s', (sid,))
                show_table(items, hide_index=True, use_container_width=True)
                st.warning("Voiding returns stock and removes the sale from sales totals and customer debt. The original transaction remains in history. Cash refunds are handled outside the system.")
                confirmed = st.checkbox(f"Confirm void of sale #{sid}", key=f"confirm_sale_void_{sid}")
                if st.button("Void sale", key=f"void_sale_{sid}", disabled=not confirmed):
                    try:
                        void_sale(user['user_id'], sid)
                        st.session_state.sale_voided_notice = True
                        st.rerun()
                    except Exception as e:
                        st.error(friendly_error(e))
            else:
                st.info("All recorded sales are already voided.")

    st.divider()
    st.caption("TorreonTrack | Local store application")

try:
    main()
except Exception as e:
    st.error(friendly_error(e))
