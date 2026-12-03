"""Run once after database setup: python setup_admin.py."""
from getpass import getpass
from db import execute, hash_password, friendly_error, MIN_PASSWORD

def main():
    username = input('New Owner username: ').strip()
    full_name = input('Full name: ').strip()
    password = getpass(f'Password (at least {MIN_PASSWORD} characters): ')
    confirm = getpass('Confirm password: ')
    if not username or not full_name or not password:
        raise SystemExit('All fields are required.')
    if password != confirm:
        raise SystemExit('Passwords do not match.')
    try:
        execute("INSERT INTO app_user(full_name,username,password_hash,role,must_change_password) VALUES (%s,%s,%s,'Owner',false)",(full_name,username,hash_password(password)))
    except Exception as e:
        raise SystemExit(friendly_error(e)) from None
    print('Owner account created successfully.')

if __name__ == '__main__': main()
