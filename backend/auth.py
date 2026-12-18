# Copyright (c) 2026 Muhammad Ahmar. See LICENSE.
"""
auth.py
Password hashing (PBKDF2, stdlib only), login sessions kept in the database (so a server
restart does not sign everybody out), a simple login lock-out, and the password rules.

Session tokens are random and only their SHA-256 hash is stored, so a copy of the database
does not leak working logins.
"""
import hashlib
import hmac
import re
import secrets
import threading
import time
from typing import Optional

import database

PBKDF2_ITERATIONS = 200_000
SESSION_TTL_SECONDS = 12 * 3600          # sliding: renewed while the user is active
SESSION_REMEMBER_TTL_SECONDS = 30 * 24 * 3600   # "Remember me": 30 days, sliding
SESSION_TOUCH_EVERY = 60                 # write "last seen" to the DB at most once a minute per session

MAX_FAILED_LOGINS = 5
LOCK_SECONDS = 5 * 60

WEAK_PASSWORDS = {"admin123", "admin1234", "password", "password1", "12345678", "123456789",
                  "qwerty123", "qwertyui", "11111111", "iloveyou1", "letmein1", "welcome1"}

_DUMMY_HASH = None
_fail_lock = threading.Lock()
_failures: dict = {}                     # username(lower) -> [count, first_ts, locked_until]


# ---------- passwords ----------
def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), PBKDF2_ITERATIONS)
    return f"pbkdf2${PBKDF2_ITERATIONS}${salt}${dk.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _, iterations, salt, hexhash = stored.split("$")
        dk = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), int(iterations))
        return hmac.compare_digest(dk.hex(), hexhash)
    except Exception:
        return False


def burn_time():
    """Spend the same time as a real password check (so 'no such user' is not faster than 'wrong password')."""
    global _DUMMY_HASH
    if _DUMMY_HASH is None:
        _DUMMY_HASH = hash_password("not-a-real-password")
    verify_password("x", _DUMMY_HASH)


def password_problem(password: str, username: str = "") -> Optional[str]:
    """None if the password is acceptable, else a short message for the user."""
    if not isinstance(password, str) or len(password) < 8:
        return "Password needs at least 8 characters"
    if len(password) > 128:
        return "Password is too long (128 characters at most)"
    if not re.search(r"[A-Za-z]", password) or not re.search(r"\d", password):
        return "Password needs at least one letter and one digit"
    if username and password.lower() == username.lower():
        return "Password must not be the same as the username"
    if password.lower() in WEAK_PASSWORDS:
        return "That password is too easy to guess, choose another one"
    return None


# ---------- login lock-out ----------
def lock_remaining(username: str) -> int:
    """Seconds the account is still locked (0 = not locked)."""
    with _fail_lock:
        rec = _failures.get((username or "").lower())
        if rec and rec[2] > time.time():
            return int(rec[2] - time.time()) + 1
    return 0


def register_failure(username: str):
    key = (username or "").lower()
    now = time.time()
    with _fail_lock:
        rec = _failures.get(key)
        if not rec or now - rec[1] > LOCK_SECONDS:
            rec = [0, now, 0]
        rec[0] += 1
        if rec[0] >= MAX_FAILED_LOGINS:
            rec[2] = now + LOCK_SECONDS
            rec[0] = 0
            rec[1] = now
        _failures[key] = rec
        if len(_failures) > 5000:                       # never let this dict grow without limit
            for k in list(_failures)[:2500]:
                _failures.pop(k, None)


def register_success(username: str):
    with _fail_lock:
        _failures.pop((username or "").lower(), None)


def reset_lock(username: str = None):
    with _fail_lock:
        if username is None:
            _failures.clear()
        else:
            _failures.pop(username.lower(), None)


# ---------- sessions ----------
def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_session(user: dict, ttl_seconds: int = SESSION_TTL_SECONDS) -> str:
    token = secrets.token_urlsafe(32)
    database.session_create(_hash_token(token), user["id"], ttl_seconds)
    return token


def get_session(token: str):
    """-> {'user_id','username','role','must_change'} or None. Always re-checks the account in the
    database, so disabling a user or changing a role takes effect immediately."""
    if not token:
        return None
    row = database.session_get(_hash_token(token), SESSION_TTL_SECONDS, SESSION_TOUCH_EVERY)
    if not row:
        return None
    return {"user_id": row["user_id"], "username": row["username"], "role": row["role"],
            "must_change": bool(row["must_change_password"])}


def destroy_session(token: str):
    if token:
        database.session_delete(_hash_token(token))


def destroy_user_sessions(user_id: int, keep_token: str = None):
    database.session_delete_for_user(user_id, _hash_token(keep_token) if keep_token else None)


def clear_all_sessions():
    """Used after a backup restore: the restored data may not contain the accounts that were signed in."""
    database.session_delete_all()


# ---------- invitation / reset tokens ----------
def new_token() -> str:
    """URL-safe random token (256 bits). Only hash_token(token) is ever stored."""
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    return hashlib.sha256((token or "").encode()).hexdigest()


# ---------- small in-memory rate limiter (activation, forgot-password) ----------
_rl_lock = threading.Lock()
_rl: dict = {}


def rate_limited(key: str, limit: int, window_s: int) -> bool:
    """True when `key` already made `limit` calls in the last `window_s` seconds (this call is then NOT counted)."""
    now = time.time()
    with _rl_lock:
        hits = [t for t in _rl.get(key, []) if now - t < window_s]
        if len(hits) >= limit:
            _rl[key] = hits
            return True
        hits.append(now)
        _rl[key] = hits
        if len(_rl) > 5000:
            for k in list(_rl)[:2500]:
                _rl.pop(k, None)
    return False
