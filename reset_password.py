# Copyright (c) 2026 Muhammad Ahmar. See LICENSE.
"""
reset_password.py - forgot the password? Set a new one WITHOUT losing any data.

    .venv/bin/python reset_password.py                  # resets user "admin"
    .venv/bin/python reset_password.py admin MyNewPass1  # choose user and new password

If you give no password, it is set to  admin123  and you must change it at the next login.
Stop the server first (Ctrl+C), run this, then start the app again.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "backend"))
import auth
import database

username = sys.argv[1] if len(sys.argv) > 1 else "admin"
new_pw = sys.argv[2] if len(sys.argv) > 2 else "admin123"

user = database.get_user_by_username(username)
if not user:
    print(f"User '{username}' not found. Existing users:")
    for u in database.list_users():
        print("  -", u["username"], f"({u['role']})")
    sys.exit(1)

database.set_user_password(user["id"], auth.hash_password(new_pw), must_change=True)
print(f"Done. User '{username}' now has password: {new_pw}")
print("You will be asked to set a new password at the next login. Write it down or use a password manager (e.g. Bitwarden).")
