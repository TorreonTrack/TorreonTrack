import os
import hashlib
import hmac
import logging
from decimal import Decimal, ROUND_HALF_UP
from contextlib import contextmanager
from dotenv import load_dotenv
import psycopg2
from psycopg2.extras import RealDictCursor

load_dotenv()
MIN_PASSWORD = 8
class RuleError(ValueError):
    pass

def get_conn():
    return psycopg2.connect(host=os.getenv('DB_HOST','localhost'), port=os.getenv('DB_PORT','5432'), dbname=os.getenv('DB_NAME','torreontrack'), user=os.getenv('DB_USER','postgres'), password=os.getenv('DB_PASSWORD',''), options='-c timezone=Asia/Manila')

@contextmanager
def transaction():
    conn = get_conn()
    try:
        with conn:
            with conn.cursor() as cur:
                yield cur
    finally:
        conn.close()

def hash_password(password):
    if len(password)<MIN_PASSWORD: raise RuleError(f'Password must have at least {MIN_PASSWORD} characters.')
    salt=os.urandom(16)
    return salt.hex()+'$'+hashlib.pbkdf2_hmac('sha256',password.encode(),salt,200_000).hex()

def verify_password(password, stored):
    try:
        salt,digest=stored.split('$',1)
        return hmac.compare_digest(hashlib.pbkdf2_hmac('sha256',password.encode(),bytes.fromhex(salt),200_000).hex(),digest)
    except (ValueError, TypeError): return False

def query(sql, params=None, fetch=True):
    conn=get_conn()
    try:
        with conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(sql,params or ())
                return cur.fetchall() if fetch and cur.description else cur.rowcount
    finally: conn.close()

def execute(sql,params=None): return query(sql,params,False)
def scalar(sql,params=None):
    rows=query(sql,params)
    return next(iter(rows[0].values())) if rows else None

def friendly_error(e):
    if isinstance(e,RuleError): return str(e)
    if isinstance(e,psycopg2.errors.UniqueViolation):
        name=e.diag.constraint_name or ''
        if 'username' in name: return 'That username already exists.'
        if 'category' in name: return 'That category already exists (case is ignored).'
    logging.getLogger(__name__).error('Database operation failed',exc_info=(type(e),e,e.__traceback__))
    return 'Unable to complete the operation. Please try again or contact the administrator.'

def authenticate(username,password):
    key=username.lower()
    with transaction() as cur:
        cur.execute('INSERT INTO login_attempt(username) VALUES (%s) ON CONFLICT DO NOTHING',(key,))
        cur.execute("SELECT failures, blocked_until>now(), last_attempt<now()-interval '5 minutes' FROM login_attempt WHERE username=%s FOR UPDATE",(key,))
        failures,blocked,expired=cur.fetchone()
        if blocked: return None
        cur.execute('SELECT user_id,full_name,username,password_hash,role,must_change_password FROM app_user WHERE username=%s AND is_active',(username,))
        row=cur.fetchone()
        if row and verify_password(password,row[3]):
            cur.execute('DELETE FROM login_attempt WHERE username=%s',(key,))
            return dict(zip(('user_id','full_name','username','role','must_change_password'),(row[0],row[1],row[2],row[4],row[5])))
        failures=(0 if expired else failures)+1
        cur.execute("UPDATE login_attempt SET failures=%s,last_attempt=now(),blocked_until=CASE WHEN %s>=5 THEN now()+interval '5 minutes' ELSE NULL END WHERE username=%s",(failures,failures,key))
    return None

def actor(cur,user_id,roles=None):
    cur.execute('SELECT role,must_change_password FROM app_user WHERE user_id=%s AND is_active FOR SHARE',(user_id,))
    row=cur.fetchone()
    if not row or row[1] or (roles and row[0] not in roles): raise RuleError('You do not have permission for this action.')
    return row[0]

def change_password(user_id,old,new):
    with transaction() as cur:
        cur.execute('SELECT password_hash FROM app_user WHERE user_id=%s AND is_active FOR UPDATE',(user_id,))
        row=cur.fetchone()
        if not row or not verify_password(old,row[0]): raise RuleError('Current password is incorrect.')
        if old==new: raise RuleError('Choose a different password.')
        cur.execute('UPDATE app_user SET password_hash=%s,must_change_password=false WHERE user_id=%s',(hash_password(new),user_id))

def customer_balance(customer_id,cursor=None):
    sql="""SELECT COALESCE((SELECT SUM(si.quantity*si.unit_price) FROM sale s JOIN sale_item si USING(sale_id) WHERE s.customer_id=%s AND s.payment_type='Credit' AND s.voided_at IS NULL),0)-COALESCE((SELECT SUM(amount) FROM payment WHERE customer_id=%s),0)"""
    if cursor:
        cursor.execute(sql,(customer_id,customer_id)); return cursor.fetchone()[0]
    return scalar(sql,(customer_id,customer_id))

def record_payment(user_id,customer_id,amount):
    amount=Decimal(str(amount))
    with transaction() as cur:
        actor(cur,user_id)
        cur.execute('SELECT customer_id FROM customer WHERE customer_id=%s FOR UPDATE',(customer_id,))
        if not cur.fetchone(): raise RuleError('Customer not found.')
        if not amount.is_finite() or amount<=0 or amount!=amount.quantize(Decimal('.01')) or amount>customer_balance(customer_id,cur): raise RuleError('Payment must be positive and cannot exceed the outstanding balance.')
        cur.execute('INSERT INTO payment(customer_id,user_id,amount) VALUES (%s,%s,%s)',(customer_id,user_id,amount))

def quantity(value,kind,allow_zero=False):
    q=Decimal(str(value))
    if not q.is_finite() or q<0 or (not allow_zero and q==0) or q!=q.quantize(Decimal('.001')): raise RuleError('Enter a valid quantity with at most three decimals.')
    if kind=='Count' and q!=q.to_integral_value(): raise RuleError('Count items require whole-number quantities.')
    return q

def create_sale(user_id,payment_type,customer_id,cart):
    if not cart or payment_type not in ('Cash','Credit'): raise RuleError('Choose items and a valid payment type.')
    with transaction() as cur:
        actor(cur,user_id)
        if payment_type=='Credit':
            cur.execute('SELECT tab_limit FROM customer WHERE customer_id=%s AND is_active FOR UPDATE',(customer_id,))
            customer=cur.fetchone()
            if not customer: raise RuleError('Select an active customer.')
        lines=[]; seen=set()
        for item in sorted(cart,key=lambda x:x['product_id']):
            pid=item['product_id']
            if pid in seen: raise RuleError('Duplicate product in sale.')
            seen.add(pid)
            cur.execute('SELECT stock,price,average_cost,quantity_type FROM product WHERE product_id=%s AND is_active FOR UPDATE',(pid,))
            row=cur.fetchone()
            if not row: raise RuleError('Product is no longer available.')
            stock,price,cost,kind=row; qty=quantity(item['quantity'],kind)
            if price!=Decimal(str(item['price'])): raise RuleError('A price changed. Remove and re-add the item before completing the sale.')
            if stock<qty: raise RuleError('Insufficient stock for '+item['name']+'.')
            lines.append((pid,qty,price,cost))
        total=sum(q*p for _,q,p,_ in lines)
        if payment_type=='Credit' and customer_balance(customer_id,cur)+total>customer[0]: raise RuleError("This sale exceeds the customer's approved tab limit.")
        cur.execute('INSERT INTO sale(user_id,customer_id,payment_type,sale_datetime) VALUES (%s,%s,%s,clock_timestamp()) RETURNING sale_id',(user_id,customer_id if payment_type=='Credit' else None,payment_type))
        sid=cur.fetchone()[0]
        for pid,q,p,c in lines:
            cur.execute('INSERT INTO sale_item VALUES (%s,%s,%s,%s,%s)',(sid,pid,q,p,c))
            cur.execute('UPDATE product SET stock=stock-%s WHERE product_id=%s',(q,pid))
        return sid

def record_delivery(user_id,supplier_id,items):
    if not items: raise RuleError('Add delivery items.')
    with transaction() as cur:
        actor(cur,user_id,('Owner','Manager'))
        for pid in sorted({item['product_id'] for item in items}):
            cur.execute('SELECT product_id FROM product WHERE product_id=%s FOR UPDATE',(pid,))
        cur.execute('INSERT INTO delivery(supplier_id,user_id,delivery_date) VALUES (%s,%s,clock_timestamp()) RETURNING delivery_id',(supplier_id,user_id)); did=cur.fetchone()[0]
        for item in sorted(items,key=lambda x:x['product_id']):
            pid=item['product_id']; cur.execute('SELECT stock,average_cost,quantity_type FROM product WHERE product_id=%s AND is_active FOR UPDATE',(pid,)); row=cur.fetchone()
            if not row: raise RuleError('Product is not active.')
            stock,cost,kind=row; q=quantity(item['quantity'],kind); c=Decimal(str(item['unit_cost']))
            if not c.is_finite() or c<=0 or c!=c.quantize(Decimal('.01')): raise RuleError('Enter a positive unit cost with two decimals.')
            avg=(stock*cost+q*c)/(stock+q)
            cur.execute('INSERT INTO delivery_item VALUES (%s,%s,%s,%s)',(did,pid,q,c))
            cur.execute('UPDATE product SET stock=%s,average_cost=%s WHERE product_id=%s',(stock+q,avg,pid))
        return did

def void_sale(user_id, sale_id):
    """Void a completed sale atomically; retain its original lines and audit data."""
    with transaction() as cur:
        actor(cur, user_id, ('Owner', 'Manager'))
        cur.execute('SELECT customer_id, payment_type, voided_at FROM sale WHERE sale_id=%s FOR UPDATE', (sale_id,))
        row = cur.fetchone()
        if not row or row[2] is not None:
            raise RuleError('Sale is already voided or missing.')
        cid, method, _ = row
        if method == 'Credit':
            cur.execute('SELECT customer_id FROM customer WHERE customer_id=%s FOR UPDATE', (cid,))
            if not cur.fetchone():
                raise RuleError('Customer not found.')
            cur.execute('SELECT COALESCE(SUM(quantity*unit_price),0) FROM sale_item WHERE sale_id=%s', (sale_id,))
            sale_total = cur.fetchone()[0]
            # Consume the sale total BEFORE customer_balance executes another query.
            if customer_balance(cid, cur) < sale_total:
                raise RuleError('Cannot void this sale because recorded payments would exceed remaining purchases. Reconcile payments first.')
        # Lock products in the same order as checkout/restocking. Read costs only
        # after locking, since delivery corrections may have changed sale costs.
        cur.execute('SELECT product_id FROM sale_item WHERE sale_id=%s ORDER BY product_id', (sale_id,))
        product_ids = [r[0] for r in cur.fetchall()]
        if not product_ids:
            raise RuleError('Cannot void a sale with no items.')
        for pid in product_ids:
            cur.execute('SELECT product_id FROM product WHERE product_id=%s FOR UPDATE', (pid,))
            if not cur.fetchone():
                raise RuleError('Sale product not found.')
        cur.execute('SELECT product_id,quantity,unit_cost_at_sale FROM sale_item WHERE sale_id=%s ORDER BY product_id', (sale_id,))
        for pid, q, c in cur.fetchall():
            cur.execute('UPDATE product SET average_cost=(stock*average_cost+%s*%s)/(stock+%s),stock=stock+%s WHERE product_id=%s', (q,c,q,q,pid))
        cur.execute('UPDATE sale SET voided_at=clock_timestamp(),voided_by=%s WHERE sale_id=%s', (user_id,sale_id))

def correct_delivery(user_id,delivery_id,product_id,new_qty,new_cost,reason):
    """Replay inventory events using latest correction; original delivery stays intact."""
    with transaction() as cur:
        actor(cur,user_id,('Owner','Manager'))
        cur.execute('SELECT quantity_type FROM product WHERE product_id=%s FOR UPDATE',(product_id,)); row=cur.fetchone()
        if not row: raise RuleError('Product not found.')
        q=quantity(new_qty,row[0],True); c=Decimal(str(new_cost))
        if not reason.strip() or not c.is_finite() or c<=0 or c!=c.quantize(Decimal('.01')): raise RuleError('Enter a reason and valid unit cost.')
        cur.execute('INSERT INTO delivery_correction(delivery_id,product_id,quantity,unit_cost,reason,corrected_by) VALUES (%s,%s,%s,%s,%s,%s)',(delivery_id,product_id,q,c,reason.strip(),user_id))
        cur.execute('''SELECT d.delivery_date AS at,0 AS kind,d.delivery_id AS id,COALESCE(x.quantity,di.quantity),COALESCE(x.unit_cost,di.unit_cost) FROM delivery_item di JOIN delivery d USING(delivery_id) LEFT JOIN LATERAL (SELECT quantity,unit_cost FROM delivery_correction dc WHERE dc.delivery_id=di.delivery_id AND dc.product_id=di.product_id ORDER BY correction_id DESC LIMIT 1) x ON true WHERE di.product_id=%s
        UNION ALL SELECT s.sale_datetime,1,s.sale_id,si.quantity,si.unit_cost_at_sale FROM sale_item si JOIN sale s USING(sale_id) WHERE si.product_id=%s
        UNION ALL SELECT s.voided_at,2,s.sale_id,si.quantity,si.unit_cost_at_sale FROM sale_item si JOIN sale s USING(sale_id) WHERE si.product_id=%s AND s.voided_at IS NOT NULL ORDER BY 1,2,3''',(product_id,product_id,product_id))
        events=cur.fetchall(); stock=Decimal(0); avg=Decimal(0); costs={}
        for _,kind,eid,qty,cost in events:
            if kind==1:
                if qty>stock: raise RuleError('Correction would make historical stock negative; no changes saved.')
                costs[eid]=avg; stock-=qty
                cur.execute('UPDATE sale_item SET unit_cost_at_sale=%s WHERE sale_id=%s AND product_id=%s',(avg,eid,product_id))
            elif qty:
                if kind==2: cost=costs[eid]
                avg=((stock*avg+qty*cost)/(stock+qty)).quantize(Decimal('.01'),rounding=ROUND_HALF_UP); stock+=qty
        cur.execute('UPDATE product SET stock=%s,average_cost=%s WHERE product_id=%s',(stock,avg,product_id))

def update_product(user_id, pid, price, reorder, kind):
    if kind not in ('Count','Measure'): raise RuleError('Choose a valid quantity type.')
    reorder=quantity(reorder,kind,True)
    with transaction() as cur:
        actor(cur,user_id,('Owner','Manager'))
        cur.execute('SELECT stock FROM product WHERE product_id=%s FOR UPDATE',(pid,))
        row=cur.fetchone()
        if not row: raise RuleError('Product not found.')
        if kind=='Count':
            quantity(row[0],kind,True)
            cur.execute('''SELECT EXISTS (SELECT 1 FROM sale_item WHERE product_id=%s AND quantity<>trunc(quantity) UNION ALL SELECT 1 FROM delivery_item WHERE product_id=%s AND quantity<>trunc(quantity) UNION ALL SELECT 1 FROM delivery_correction WHERE product_id=%s AND quantity<>trunc(quantity))''',(pid,pid,pid))
            if cur.fetchone()[0]: raise RuleError('A product with fractional transaction history must remain measured.')
        cur.execute('UPDATE product SET price=%s,reorder_level=%s,quantity_type=%s WHERE product_id=%s',(price,reorder,kind,pid))
