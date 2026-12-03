
"""Populate an otherwise empty demo database using the application's transaction functions."""
from db import query, scalar, record_delivery, create_sale, record_payment, execute, transaction

def main():
    owner = scalar("SELECT user_id FROM app_user WHERE role='Owner' AND is_active AND NOT must_change_password ORDER BY user_id LIMIT 1")
    if not owner:
        raise SystemExit('Create an Owner and complete any required password change first.')
    if any(scalar(f'SELECT EXISTS(SELECT 1 FROM {table})') for table in ('category','supplier','product','customer','sale','delivery','payment')):
        raise SystemExit('Use an empty demo database; existing business data will not be overwritten.')
    with transaction() as cur:
        cur.execute("INSERT INTO category(category_name) VALUES ('Drinks'),('Pantry') RETURNING category_id")
        drinks, pantry = [r[0] for r in cur.fetchall()]
        cur.execute("INSERT INTO supplier(supplier_name) VALUES ('Demo Wholesale') RETURNING supplier_id")
        supplier=cur.fetchone()[0]
        cur.execute("INSERT INTO product(product_name,category_id,price,reorder_level,quantity_type) VALUES ('Coke',%s,20,5,'Count'),('Rice (kg)',%s,60,3,'Measure'),('Canned sardines',%s,30,5,'Count') RETURNING product_id",(drinks,pantry,pantry))
        coke,rice,sardines=[r[0] for r in cur.fetchall()]
        cur.execute("INSERT INTO customer(display_name,tab_limit,is_active) VALUES ('Demo Ana',500,true),('Demo Ben',200,true),('Demo Former Customer',0,false) RETURNING customer_id")
        ana,ben,_=[r[0] for r in cur.fetchall()]
    did=record_delivery(owner,supplier,[{'product_id':coke,'quantity':8,'unit_cost':15},{'product_id':rice,'quantity':20,'unit_cost':45},{'product_id':sardines,'quantity':4,'unit_cost':22}])
    execute("UPDATE delivery SET delivery_date=CURRENT_DATE-interval '2 days'+interval '8 hours' WHERE delivery_id=%s",(did,))
    sid=create_sale(owner,'Credit',ana,[{'product_id':coke,'name':'Coke','quantity':2,'price':20}])
    execute("UPDATE sale SET sale_datetime=CURRENT_DATE-interval '1 day'+interval '9 hours' WHERE sale_id=%s",(sid,))
    record_payment(owner,ana,10)
    create_sale(owner,'Cash',None,[{'product_id':rice,'name':'Rice (kg)','quantity':'1.5','price':60},{'product_id':sardines,'name':'Canned sardines','quantity':1,'price':30}])
    create_sale(owner,'Credit',ben,[{'product_id':coke,'name':'Coke','quantity':1,'price':20}])
    print('Demo data created. Ana owes PHP 30, Ben owes PHP 20.')

if __name__=='__main__': main()
