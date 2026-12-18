# Copyright (c) 2026 Muhammad Ahmar. See LICENSE.
"""
database.py
SQLite data layer for University Gate (NPRS). Plain sqlite3 (stdlib): nothing extra to install or break.

Schema version 3 (this file upgrades an older database automatically, after making a copy of it):
  users          Admin / Guard accounts + e-mail, invite status, Google link   (SRS FR-31, FR-32, FR-34)
  invitations    hashed, expiring, single-use tokens for account activation and password reset
  sessions       signed-in browsers (hashed tokens)
  faculty        owner records: name, employee ID, department, designation, contact, photo (FR-20..22)
  vehicles       plate, type, make/model, colour, province, linked owner (FR-22..24)
  vehicle_state  who is inside right now
  events         one row per recognition event: entry/exit, result, images, corrections (FR-16..19, FR-25)
  alerts         unknown / unreadable review queue (FR-13, FR-14)
  audit_log      who changed what, old/new values (FR-35, NFR-09)
A fresh database is EMPTY except one default Admin account (demo data is a button, never automatic).
"""
import json
import os
import shutil
import sqlite3
import time
from contextlib import contextmanager

import timeutil

SCHEMA_VERSION = 3
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.environ.get("UGV_DATA_DIR") or os.path.join(BASE_DIR, "data")
DB_PATH = os.path.join(DATA_DIR, "gate.db")

VEHICLE_TYPES = ("Car", "Bike", "Van")
ROLES = ("Admin", "Guard")

DEFAULT_SETTINGS = {
    "camera_url": "",              # rtsp://... or http(s)://... (mjpeg/hls); empty until an admin sets it
    "fallback_video": "",          # test video used when there is no camera (kept for now, removed in the next version)
    "dedupe_seconds": "45",        # ignore the same plate again within this window
    "retain_events_days": "0",     # 0 = keep records until an administrator decides (SRS OI-05)
    "retain_images_days": "0",     # 0 = keep images until an administrator decides
    "idle_minutes": "10",          # auto sign-out of an unattended screen
    "sound_alerts": "1",
    "report_time": "19:00",
    "detect_every_n_frames": "1",
    "line_position": "0.55",       # virtual gate line, as a fraction of frame height
    "entry_direction": "down",     # which crossing direction counts as ENTRY ("down" or "up")
    "theme": "light",
    "timezone": timeutil.DEFAULT_TZ,
    "guards_can_correct": "1",     # SRS OI-08: may guards fix plate text / vehicle type directly?
    "smtp_host": "", "smtp_port": "587", "smtp_user": "", "smtp_pass": "", "smtp_from": "",
    "report_recipients": "",       # comma-separated email addresses
}
SECRET_SETTINGS = ("smtp_pass",)


def now_ms() -> int:
    return int(time.time() * 1000)


@contextmanager
def get_conn():
    os.makedirs(DATA_DIR, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA synchronous = NORMAL")
    try:
        yield conn
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# schema
# ---------------------------------------------------------------------------
USERS_SQL = """CREATE TABLE users(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT UNIQUE NOT NULL COLLATE NOCASE,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK(role IN ('Admin','Guard')),
    enabled INTEGER NOT NULL DEFAULT 1,
    must_change_password INTEGER NOT NULL DEFAULT 0,
    created_at INTEGER NOT NULL,
    last_login INTEGER)"""

FACULTY_SQL = """CREATE TABLE IF NOT EXISTS faculty(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    full_name TEXT NOT NULL,
    employee_id TEXT NOT NULL UNIQUE COLLATE NOCASE,
    department TEXT NOT NULL,
    designation TEXT NOT NULL DEFAULT '',
    contact TEXT NOT NULL DEFAULT '',
    photo TEXT NOT NULL DEFAULT '',
    active INTEGER NOT NULL DEFAULT 1,
    is_demo INTEGER NOT NULL DEFAULT 0,
    created_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL)"""

VEHICLES_SQL = """CREATE TABLE vehicles(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    plate TEXT UNIQUE NOT NULL,
    type TEXT NOT NULL CHECK(type IN ('Car','Bike','Van')),
    owner TEXT NOT NULL,
    phone TEXT,
    faculty_id INTEGER REFERENCES faculty(id) ON DELETE CASCADE,
    make_model TEXT NOT NULL DEFAULT '',
    color TEXT NOT NULL DEFAULT '',
    province TEXT NOT NULL DEFAULT '',
    active INTEGER NOT NULL DEFAULT 1,
    is_demo INTEGER NOT NULL DEFAULT 0,
    created_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL)"""

EVENT_COLUMNS_V2 = [
    ("direction", "TEXT"), ("status", "TEXT"),
    ("faculty_id", "INTEGER REFERENCES faculty(id) ON DELETE SET NULL"),
    ("vehicle_id", "INTEGER REFERENCES vehicles(id) ON DELETE SET NULL"),
    ("image_path", "TEXT NOT NULL DEFAULT ''"), ("plate_image_path", "TEXT NOT NULL DEFAULT ''"),
    ("source", "TEXT NOT NULL DEFAULT 'camera'"), ("corrected", "INTEGER NOT NULL DEFAULT 0"),
    ("original_plate", "TEXT"), ("original_type", "TEXT"),
    ("decision", "TEXT"), ("decision_by", "TEXT"), ("decision_at", "INTEGER"), ("decision_note", "TEXT"),
    ("is_demo", "INTEGER NOT NULL DEFAULT 0"), ("process_ms", "INTEGER"),
]

BASE_SQL = """
CREATE TABLE IF NOT EXISTS sessions(
    token_hash TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at INTEGER NOT NULL, expires_at INTEGER NOT NULL, last_seen INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS vehicle_state(
    plate TEXT PRIMARY KEY, inside INTEGER NOT NULL DEFAULT 0, since INTEGER);
CREATE TABLE IF NOT EXISTS alerts(
    id INTEGER PRIMARY KEY AUTOINCREMENT, event_id INTEGER, ts INTEGER NOT NULL,
    type TEXT NOT NULL, severity TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'ACTIVE',
    plate TEXT, vehicle_type TEXT, evidence_path TEXT, note TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS alert_log(
    id INTEGER PRIMARY KEY AUTOINCREMENT, alert_id INTEGER NOT NULL, ts INTEGER NOT NULL,
    username TEXT NOT NULL, action TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS audit_log(
    id INTEGER PRIMARY KEY AUTOINCREMENT, ts INTEGER NOT NULL, username TEXT, action TEXT NOT NULL,
    record_type TEXT, record_id TEXT, old_value TEXT, new_value TEXT);
CREATE TABLE IF NOT EXISTS reports(
    id INTEGER PRIMARY KEY AUTOINCREMENT, date TEXT NOT NULL, created_at INTEGER NOT NULL,
    row_count INTEGER NOT NULL, recipients INTEGER NOT NULL, sent INTEGER NOT NULL,
    fail_reason TEXT DEFAULT '', csv_data TEXT NOT NULL);
"""

INDEX_SQL = """
CREATE INDEX IF NOT EXISTS idx_events_ts ON events(ts);
CREATE INDEX IF NOT EXISTS idx_events_plate ON events(plate);
CREATE INDEX IF NOT EXISTS idx_events_status ON events(status);
CREATE INDEX IF NOT EXISTS idx_alerts_ts ON alerts(ts);
CREATE INDEX IF NOT EXISTS idx_alerts_status ON alerts(status);
CREATE INDEX IF NOT EXISTS idx_vehicles_faculty ON vehicles(faculty_id);
CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(user_id);
"""


def _events_sql():
    cols = ",\n    ".join(f"{n} {t}" for n, t in EVENT_COLUMNS_V2)
    return f"""CREATE TABLE events(
    id INTEGER PRIMARY KEY AUTOINCREMENT, ts INTEGER NOT NULL, plate TEXT NOT NULL,
    vehicle_type TEXT, kind TEXT NOT NULL, owner TEXT, confidence REAL, stay_ms INTEGER, alert_id INTEGER,
    {cols})"""


def _table_exists(c, name):
    return c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone() is not None


def _columns(c, table):
    return [r[1] for r in c.execute(f"PRAGMA table_info({table})").fetchall()]


def _kind_for(direction, status):
    """Legacy 'kind' column: ENTRY/EXIT for matched vehicles, otherwise UNKNOWN / UNCLEAR."""
    return direction if status == "MATCHED" and direction else status


def _migrate_v1_to_v2(c):
    """Runs inside one transaction on a connection with foreign keys OFF."""
    # users: 'Operator' becomes 'Guard' (the CHECK constraint forces a table rebuild)
    c.execute("ALTER TABLE users RENAME TO users_old")
    c.execute(USERS_SQL)
    c.execute("INSERT INTO users(id,username,password_hash,role,enabled,must_change_password,created_at,last_login) "
              "SELECT id,username,password_hash,CASE WHEN role='Operator' THEN 'Guard' ELSE role END,"
              "enabled,must_change_password,created_at,last_login FROM users_old")
    c.execute("DROP TABLE users_old")
    # vehicles: every old vehicle gets a faculty/owner record
    c.execute(FACULTY_SQL)
    c.execute("ALTER TABLE vehicles RENAME TO vehicles_old")
    c.execute(VEHICLES_SQL)
    owners, n = {}, 0
    for r in c.execute("SELECT * FROM vehicles_old ORDER BY id").fetchall():
        key = (r["owner"] or "").strip().lower()
        fid = owners.get(key)
        if fid is None:
            n += 1
            t = now_ms()
            cur = c.execute("INSERT INTO faculty(full_name,employee_id,department,contact,created_at,updated_at) "
                            "VALUES(?,?,?,?,?,?)", (r["owner"] or "Unknown", f"LEGACY-{n:03d}", "Not set", r["phone"] or "", t, t))
            fid = owners[key] = cur.lastrowid
        vtype = r["type"] if r["type"] in VEHICLE_TYPES else "Car"
        c.execute("INSERT INTO vehicles(id,plate,type,owner,phone,faculty_id,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)",
                  (r["id"], r["plate"], vtype, r["owner"], r["phone"], fid, r["created_at"], r["updated_at"]))
    c.execute("DROP TABLE vehicles_old")
    # events / audit: new columns
    have = _columns(c, "events")
    for name, typ in EVENT_COLUMNS_V2:
        if name not in have:
            c.execute(f"ALTER TABLE events ADD COLUMN {name} {typ}")
    c.execute("UPDATE events SET direction=CASE WHEN kind IN ('ENTRY','EXIT') THEN kind ELSE NULL END, "
              "status=CASE WHEN kind IN ('ENTRY','EXIT') THEN 'MATCHED' ELSE kind END WHERE status IS NULL")
    c.execute("UPDATE events SET vehicle_id=(SELECT id FROM vehicles v WHERE v.plate=events.plate), "
              "faculty_id=(SELECT faculty_id FROM vehicles v WHERE v.plate=events.plate)")
    have = _columns(c, "audit_log")
    for name in ("record_type", "record_id", "old_value", "new_value"):
        if name not in have:
            c.execute(f"ALTER TABLE audit_log ADD COLUMN {name} TEXT")
    # old default retention (7 / 30 days) silently deleted history; SRS says the university decides
    st = {r["key"]: r["value"] for r in c.execute("SELECT key,value FROM settings").fetchall()}
    for old, new in (("retain_normal_days", "retain_events_days"), ("retain_alert_days", None)):
        c.execute("DELETE FROM settings WHERE key=?", (old,))
    c.execute("INSERT OR REPLACE INTO settings(key,value) VALUES('retain_events_days','0')")
    if st.get("theme") == "dark":
        c.execute("UPDATE settings SET value='light' WHERE key='theme'")


INVITATIONS_SQL = """CREATE TABLE IF NOT EXISTS invitations(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    purpose TEXT NOT NULL CHECK(purpose IN ('invite','reset')),
    token_hash TEXT NOT NULL UNIQUE,
    email TEXT NOT NULL,
    role TEXT NOT NULL,
    created_by TEXT,
    created_at INTEGER NOT NULL,
    expires_at INTEGER NOT NULL,
    used_at INTEGER,
    revoked_at INTEGER)"""


def _ensure_v3(c):
    """Idempotent upgrade to schema v3 (works on a fresh v2 database and on one that is already v3):
    users get e-mail / full name / invite status / Google subject, plus the invitations table."""
    have = _columns(c, "users")
    for name, ddl in (("email", "TEXT"), ("full_name", "TEXT NOT NULL DEFAULT ''"),
                      ("status", "TEXT NOT NULL DEFAULT 'active'"), ("google_sub", "TEXT"),
                      ("invited_by", "TEXT"), ("activated_at", "INTEGER")):
        if name not in have:
            c.execute(f"ALTER TABLE users ADD COLUMN {name} {ddl}")
    c.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_users_email ON users(email COLLATE NOCASE) WHERE email IS NOT NULL")
    c.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_users_google ON users(google_sub) WHERE google_sub IS NOT NULL")
    c.execute(INVITATIONS_SQL)
    c.execute("CREATE INDEX IF NOT EXISTS idx_invitations_user ON invitations(user_id)")
    c.execute("PRAGMA user_version=3")


def init_db(seed_admin_password: str = None):
    """Create/upgrade the database. Returns the plaintext default admin password if a fresh admin
    account was just created, else None. Raises if the database cannot be opened or upgraded
    (the app must not run on a half-upgraded database)."""
    os.makedirs(DATA_DIR, exist_ok=True)
    created_password = None
    existing = os.path.exists(DB_PATH)
    with get_conn() as c:
        c.execute("PRAGMA journal_mode=WAL")          # readers no longer wait for the AI thread's writes
    conn = sqlite3.connect(DB_PATH, timeout=15, isolation_level=None)
    conn.row_factory = sqlite3.Row
    try:
        has_users = _table_exists(conn, "users")
        ver = conn.execute("PRAGMA user_version").fetchone()[0]
        if has_users and ver < 2:
            backup = DB_PATH + f".backup-before-v{SCHEMA_VERSION}"
            if existing and not os.path.exists(backup):
                conn.execute("PRAGMA wal_checkpoint(FULL)")
                shutil.copy2(DB_PATH, backup)
            conn.execute("PRAGMA foreign_keys=OFF")
            conn.execute("BEGIN")
            try:
                _migrate_v1_to_v2(conn)
                for stmt in [s for s in BASE_SQL.split(";") if s.strip()]:
                    conn.execute(stmt)
                for stmt in [s for s in INDEX_SQL.split(";") if s.strip()]:
                    conn.execute(stmt)
                conn.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
                conn.execute("COMMIT")
            except BaseException:
                conn.execute("ROLLBACK")
                raise
        elif not has_users:
            conn.execute("BEGIN")
            try:
                conn.execute(USERS_SQL)
                conn.execute(FACULTY_SQL)
                conn.execute(VEHICLES_SQL)
                conn.execute(_events_sql())
                for stmt in [s for s in BASE_SQL.split(";") if s.strip()]:
                    conn.execute(stmt)
                for stmt in [s for s in INDEX_SQL.split(";") if s.strip()]:
                    conn.execute(stmt)
                conn.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
                conn.execute("COMMIT")
            except BaseException:
                conn.execute("ROLLBACK")
                raise
    finally:
        conn.close()

    with get_conn() as c:
        _ensure_v3(c)
        for stmt in [s for s in INDEX_SQL.split(";") if s.strip()]:
            c.execute(stmt)
        for k, v in DEFAULT_SETTINGS.items():
            c.execute("INSERT OR IGNORE INTO settings(key,value) VALUES(?,?)", (k, v))
        row = c.execute("SELECT COUNT(*) n FROM users").fetchone()
        if row["n"] == 0:
            import auth  # local import: auth imports this module
            pwd = seed_admin_password or "admin123"
            c.execute("INSERT INTO users(username,password_hash,role,enabled,must_change_password,created_at) "
                      "VALUES(?,?,?,1,1,?)", ("admin", auth.hash_password(pwd), "Admin", now_ms()))
            created_password = pwd
        c.execute("DELETE FROM sessions WHERE expires_at<?", (now_ms(),))
    return created_password


# ---------------------------------------------------------------------------
# settings
# ---------------------------------------------------------------------------
def get_settings() -> dict:
    with get_conn() as c:
        rows = c.execute("SELECT key,value FROM settings").fetchall()
        out = dict(DEFAULT_SETTINGS)
        out.update({r["key"]: r["value"] for r in rows})
        return out


def get_setting(key: str, default=None):
    with get_conn() as c:
        r = c.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return r["value"] if r else DEFAULT_SETTINGS.get(key, default)


def set_settings(values: dict):
    with get_conn() as c:
        for k, v in values.items():
            c.execute("INSERT INTO settings(key,value) VALUES(?,?) "
                      "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (k, str(v)))


# ---------------------------------------------------------------------------
# users and sessions
# ---------------------------------------------------------------------------
def list_users():
    with get_conn() as c:
        rows = [dict(r) for r in c.execute(
            "SELECT id,username,role,enabled,must_change_password,created_at,last_login,email,full_name,status,"
            "google_sub IS NOT NULL AS google_linked,invited_by,activated_at FROM users ORDER BY id")]
        pending = {r["user_id"]: r["exp"] for r in c.execute(
            "SELECT user_id, MAX(expires_at) exp FROM invitations WHERE purpose='invite' AND used_at IS NULL "
            "AND revoked_at IS NULL GROUP BY user_id")}
        now = now_ms()
        for r in rows:
            exp = pending.get(r["id"])
            r["invite_expires_at"] = exp if r["status"] == "invited" else None
            r["invite_expired"] = bool(r["status"] == "invited" and (exp is None or exp < now))
            r["google_linked"] = bool(r["google_linked"])
        return rows


def get_user_by_username(u: str):
    with get_conn() as c:
        r = c.execute("SELECT * FROM users WHERE username=? COLLATE NOCASE", (u,)).fetchone()
        return dict(r) if r else None


def get_user_by_email(email: str):
    if not email:
        return None
    with get_conn() as c:
        r = c.execute("SELECT * FROM users WHERE email=? COLLATE NOCASE", (email.strip(),)).fetchone()
        return dict(r) if r else None


def get_user_by_google_sub(sub: str):
    with get_conn() as c:
        r = c.execute("SELECT * FROM users WHERE google_sub=?", (sub,)).fetchone()
        return dict(r) if r else None


def unique_username(base: str) -> str:
    """Username for an invited person, derived from the e-mail local part ('ali.khan@x.pk' -> 'ali.khan')."""
    import re as _re
    b = _re.sub(r"[^A-Za-z0-9._-]", "", base or "")[:24] or "user"
    if len(b) < 3:
        b = (b + "user")[:6]
    cand, n = b, 1
    with get_conn() as c:
        while c.execute("SELECT 1 FROM users WHERE username=? COLLATE NOCASE", (cand,)).fetchone():
            n += 1
            cand = f"{b[:24]}{n}"
    return cand


def create_invited_user(username, email, full_name, role, invited_by):
    """A person who has been invited but has not chosen a password yet. password_hash is an unusable
    marker, so nobody can sign in with it; status 'invited' is switched to 'active' by activate_user()."""
    with get_conn() as c:
        cur = c.execute("INSERT INTO users(username,password_hash,role,enabled,must_change_password,created_at,"
                        "email,full_name,status,invited_by) VALUES(?,?,?,1,0,?,?,?,'invited',?)",
                        (username, "!invited", role, now_ms(), email, full_name, invited_by))
        return cur.lastrowid


def get_user_by_id(uid: int):
    with get_conn() as c:
        r = c.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
        return dict(r) if r else None


def create_user(username, password_hash, role, must_change=False):
    with get_conn() as c:
        cur = c.execute("INSERT INTO users(username,password_hash,role,enabled,must_change_password,created_at) "
                        "VALUES(?,?,?,1,?,?)", (username, password_hash, role, 1 if must_change else 0, now_ms()))
        return cur.lastrowid


def set_user_enabled(uid: int, enabled: bool):
    with get_conn() as c:
        c.execute("UPDATE users SET enabled=? WHERE id=?", (1 if enabled else 0, uid))


def set_user_role(uid: int, role: str):
    with get_conn() as c:
        c.execute("UPDATE users SET role=? WHERE id=?", (role, uid))


def set_user_password(uid: int, password_hash: str, must_change=False):
    with get_conn() as c:
        c.execute("UPDATE users SET password_hash=?, must_change_password=? WHERE id=?",
                  (password_hash, 1 if must_change else 0, uid))


def set_user_email(uid: int, email):
    with get_conn() as c:
        c.execute("UPDATE users SET email=?, google_sub=NULL WHERE id=?", (email, uid))     # new address -> Google link must be redone


def set_user_google_sub(uid: int, sub):
    with get_conn() as c:
        c.execute("UPDATE users SET google_sub=? WHERE id=?", (sub, uid))


def activate_user(uid: int, password_hash: str):
    with get_conn() as c:
        c.execute("UPDATE users SET password_hash=?, status='active', must_change_password=0, activated_at=? WHERE id=?",
                  (password_hash, now_ms(), uid))


# ---- invitation / reset tokens (only the SHA-256 of a token is stored) ----
def invitation_create(user_id, purpose, token_hash, email, role, expires_ms, created_by):
    """Stores a new token and revokes every older unused token of the same kind for that user."""
    t = now_ms()
    with get_conn() as c:
        c.execute("UPDATE invitations SET revoked_at=? WHERE user_id=? AND purpose=? AND used_at IS NULL AND revoked_at IS NULL",
                  (t, user_id, purpose))
        cur = c.execute("INSERT INTO invitations(user_id,purpose,token_hash,email,role,created_by,created_at,expires_at) "
                        "VALUES(?,?,?,?,?,?,?,?)", (user_id, purpose, token_hash, email, role, created_by, t, expires_ms))
        return cur.lastrowid


def invitation_get(token_hash: str):
    with get_conn() as c:
        r = c.execute("SELECT i.*, u.username, u.full_name, u.status, u.enabled FROM invitations i "
                      "JOIN users u ON u.id=i.user_id WHERE i.token_hash=?", (token_hash,)).fetchone()
        return dict(r) if r else None


def invitation_consume(inv_id: int) -> bool:
    """Atomically marks a token as used. True only for the single caller that wins: a token can never be used twice."""
    t = now_ms()
    with get_conn() as c:
        cur = c.execute("UPDATE invitations SET used_at=? WHERE id=? AND used_at IS NULL AND revoked_at IS NULL AND expires_at>?",
                        (t, inv_id, t))
        return cur.rowcount == 1


def invitation_revoke_for_user(uid: int, purpose=None) -> int:
    with get_conn() as c:
        q, a = "UPDATE invitations SET revoked_at=? WHERE user_id=? AND used_at IS NULL AND revoked_at IS NULL", [now_ms(), uid]
        if purpose:
            q += " AND purpose=?"; a.append(purpose)
        return c.execute(q, a).rowcount


def invitation_purge_old():
    with get_conn() as c:
        c.execute("DELETE FROM invitations WHERE expires_at<? OR used_at IS NOT NULL OR revoked_at IS NOT NULL",
                  (now_ms() - 30 * 86400 * 1000,))


def delete_user(uid: int):
    with get_conn() as c:
        c.execute("DELETE FROM users WHERE id=?", (uid,))


def touch_login(uid: int):
    with get_conn() as c:
        c.execute("UPDATE users SET last_login=? WHERE id=?", (now_ms(), uid))


def count_enabled_admins(exclude_uid=None) -> int:
    with get_conn() as c:
        q = "SELECT COUNT(*) n FROM users WHERE role='Admin' AND enabled=1 AND status='active'"
        args = []
        if exclude_uid is not None:
            q += " AND id<>?"
            args.append(exclude_uid)
        return c.execute(q, args).fetchone()["n"]


def session_create(token_hash: str, user_id: int, ttl_seconds: int):
    t = now_ms()
    with get_conn() as c:
        c.execute("INSERT INTO sessions(token_hash,user_id,created_at,expires_at,last_seen) VALUES(?,?,?,?,?)",
                  (token_hash, user_id, t, t + ttl_seconds * 1000, t))


def session_get(token_hash: str, ttl_seconds: int, touch_every: int):
    t = now_ms()
    with get_conn() as c:
        r = c.execute("SELECT s.token_hash,s.user_id,s.expires_at,s.last_seen,u.username,u.role,u.enabled,"
                      "u.must_change_password FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token_hash=?",
                      (token_hash,)).fetchone()
        if not r:
            return None
        if r["expires_at"] < t or not r["enabled"]:
            c.execute("DELETE FROM sessions WHERE token_hash=?", (token_hash,))
            return None
        row_ttl = r["expires_at"] - r["last_seen"]
        ttl_ms = row_ttl if 3600 * 1000 <= row_ttl <= 30 * 24 * 3600 * 1000 else ttl_seconds * 1000
        if t - r["last_seen"] > touch_every * 1000:
            c.execute("UPDATE sessions SET last_seen=?, expires_at=? WHERE token_hash=?",
                      (t, t + ttl_ms, token_hash))
        return dict(r)


def session_delete(token_hash: str):
    with get_conn() as c:
        c.execute("DELETE FROM sessions WHERE token_hash=?", (token_hash,))


def session_delete_for_user(user_id: int, keep_hash: str = None):
    with get_conn() as c:
        if keep_hash:
            c.execute("DELETE FROM sessions WHERE user_id=? AND token_hash<>?", (user_id, keep_hash))
        else:
            c.execute("DELETE FROM sessions WHERE user_id=?", (user_id,))


def session_delete_all():
    with get_conn() as c:
        c.execute("DELETE FROM sessions")


def session_purge_expired():
    with get_conn() as c:
        c.execute("DELETE FROM sessions WHERE expires_at<?", (now_ms(),))


# ---------------------------------------------------------------------------
# faculty (owners) and vehicles
# ---------------------------------------------------------------------------
class RecordError(ValueError):
    """A friendly, user-facing problem with a record (duplicate plate, missing field ...)."""


def _like(text: str) -> str:
    import plates
    return "%" + plates.like_escape(text.strip().upper()) + "%"


def employee_id_exists(emp: str, exclude_id=None) -> bool:
    with get_conn() as c:
        q, a = "SELECT 1 FROM faculty WHERE employee_id=? COLLATE NOCASE", [emp]
        if exclude_id:
            q += " AND id<>?"
            a.append(exclude_id)
        return c.execute(q, a).fetchone() is not None


def plate_exists(plate: str, exclude_vehicle_id=None) -> bool:
    with get_conn() as c:
        q, a = "SELECT 1 FROM vehicles WHERE plate=?", [plate]
        if exclude_vehicle_id:
            q += " AND id<>?"
            a.append(exclude_vehicle_id)
        return c.execute(q, a).fetchone() is not None


def _vehicles_of(c, faculty_ids):
    if not faculty_ids:
        return {}
    marks = ",".join("?" * len(faculty_ids))
    rows = c.execute(f"SELECT v.*, vs.inside, vs.since FROM vehicles v LEFT JOIN vehicle_state vs ON vs.plate=v.plate "
                     f"WHERE v.faculty_id IN ({marks}) ORDER BY v.plate", list(faculty_ids)).fetchall()
    out = {}
    for r in rows:
        d = dict(r)
        d["inside"] = bool(d.pop("inside") or 0)
        d["since"] = d["since"] if d["inside"] else None
        out.setdefault(d["faculty_id"], []).append(d)
    return out


def list_faculty(q: str = "", active=None, limit=500, offset=0):
    """Faculty with their vehicles attached. q matches name, employee ID, department or a plate."""
    import plates
    with get_conn() as c:
        sql = "SELECT f.* FROM faculty f WHERE 1=1"
        args = []
        if q and q.strip():
            key = plates.search_key(q)
            sql += (" AND (UPPER(f.full_name) LIKE ? ESCAPE '\\' OR UPPER(f.employee_id) LIKE ? ESCAPE '\\' "
                    "OR UPPER(f.department) LIKE ? ESCAPE '\\'")
            args += [_like(q)] * 3
            if key:
                sql += (" OR f.id IN (SELECT faculty_id FROM vehicles WHERE REPLACE(plate,'-','') LIKE ? ESCAPE '\\')")
                args.append("%" + plates.like_escape(key) + "%")
            sql += ")"
        if active is not None:
            sql += " AND f.active=?"
            args.append(1 if active else 0)
        sql += " ORDER BY f.full_name COLLATE NOCASE LIMIT ? OFFSET ?"
        args += [limit, offset]
        rows = [dict(r) for r in c.execute(sql, args).fetchall()]
        vmap = _vehicles_of(c, [r["id"] for r in rows])
        for r in rows:
            r["vehicles"] = vmap.get(r["id"], [])
        return rows


def get_faculty(fid: int):
    with get_conn() as c:
        r = c.execute("SELECT * FROM faculty WHERE id=?", (fid,)).fetchone()
        if not r:
            return None
        d = dict(r)
        d["vehicles"] = _vehicles_of(c, [fid]).get(fid, [])
        return d


def create_faculty(data: dict, vehicles: list, is_demo=False) -> int:
    """data: full_name, employee_id, department, designation, contact. vehicles: list of dicts
    (plate already canonical, type, make_model, color, province). One transaction: all or nothing."""
    t = now_ms()
    with get_conn() as c:
        if c.execute("SELECT 1 FROM faculty WHERE employee_id=? COLLATE NOCASE", (data["employee_id"],)).fetchone():
            raise RecordError(f"Employee ID {data['employee_id']} is already registered")
        cur = c.execute("INSERT INTO faculty(full_name,employee_id,department,designation,contact,photo,active,is_demo,"
                        "created_at,updated_at) VALUES(?,?,?,?,?,?,1,?,?,?)",
                        (data["full_name"], data["employee_id"], data["department"], data.get("designation", ""),
                         data.get("contact", ""), "", 1 if is_demo else 0, t, t))
        fid = cur.lastrowid
        for v in vehicles:
            _insert_vehicle(c, fid, data["full_name"], data.get("contact", ""), v, is_demo, t)
        return fid


def _insert_vehicle(c, fid, owner, phone, v, is_demo, t):
    if c.execute("SELECT 1 FROM vehicles WHERE plate=?", (v["plate"],)).fetchone():
        raise RecordError(f"Plate {v['plate']} is already registered")
    cur = c.execute("INSERT INTO vehicles(plate,type,owner,phone,faculty_id,make_model,color,province,active,is_demo,"
                    "created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,1,?,?,?)",
                    (v["plate"], v["type"], owner, phone, fid, v.get("make_model", ""), v.get("color", ""),
                     v.get("province", ""), 1 if is_demo else 0, t, t))
    return cur.lastrowid


def update_faculty(fid: int, data: dict):
    """Updates the owner fields and keeps the owner name/contact copied onto their vehicles in step."""
    t = now_ms()
    with get_conn() as c:
        if c.execute("SELECT 1 FROM faculty WHERE employee_id=? COLLATE NOCASE AND id<>?",
                     (data["employee_id"], fid)).fetchone():
            raise RecordError(f"Employee ID {data['employee_id']} is already registered to someone else")
        c.execute("UPDATE faculty SET full_name=?,employee_id=?,department=?,designation=?,contact=?,updated_at=? WHERE id=?",
                  (data["full_name"], data["employee_id"], data["department"], data.get("designation", ""),
                   data.get("contact", ""), t, fid))
        c.execute("UPDATE vehicles SET owner=?, phone=?, updated_at=? WHERE faculty_id=?",
                  (data["full_name"], data.get("contact", ""), t, fid))


def set_faculty_photo(fid: int, filename: str):
    with get_conn() as c:
        old = c.execute("SELECT photo FROM faculty WHERE id=?", (fid,)).fetchone()
        c.execute("UPDATE faculty SET photo=?, updated_at=? WHERE id=?", (filename, now_ms(), fid))
        return old["photo"] if old else ""


def set_faculty_active(fid: int, active: bool):
    with get_conn() as c:
        c.execute("UPDATE faculty SET active=?, updated_at=? WHERE id=?", (1 if active else 0, now_ms(), fid))


def delete_faculty(fid: int):
    """Deletes the owner and (cascade) their vehicles. Past events keep their saved plate/owner text.
    Returns (photo filename, [plates])."""
    with get_conn() as c:
        row = c.execute("SELECT photo FROM faculty WHERE id=?", (fid,)).fetchone()
        plates_ = [r["plate"] for r in c.execute("SELECT plate FROM vehicles WHERE faculty_id=?", (fid,)).fetchall()]
        c.execute("DELETE FROM faculty WHERE id=?", (fid,))
        for p in plates_:
            c.execute("DELETE FROM vehicle_state WHERE plate=?", (p,))
        return (row["photo"] if row else ""), plates_


def get_vehicle(vid: int):
    with get_conn() as c:
        r = c.execute("SELECT * FROM vehicles WHERE id=?", (vid,)).fetchone()
        return dict(r) if r else None


def find_vehicle(plate: str, active_only: bool = True):
    """The registered vehicle for a plate. By default only ACTIVE vehicles of ACTIVE owners match
    (a deactivated record is not an approved vehicle, SRS FR-33)."""
    with get_conn() as c:
        r = c.execute("SELECT v.*, f.full_name, f.employee_id, f.department, f.designation, f.active f_active "
                      "FROM vehicles v LEFT JOIN faculty f ON f.id=v.faculty_id WHERE v.plate=?", (plate,)).fetchone()
        if not r:
            return None
        d = dict(r)
        if active_only and not (d["active"] and (d["f_active"] if d["f_active"] is not None else 1)):
            return None
        return d


def list_vehicles(q: str = "", limit=1000):
    import plates
    with get_conn() as c:
        sql = ("SELECT v.*, f.full_name, f.employee_id, f.department, f.active f_active, vs.inside, vs.since "
               "FROM vehicles v LEFT JOIN faculty f ON f.id=v.faculty_id LEFT JOIN vehicle_state vs ON vs.plate=v.plate WHERE 1=1")
        args = []
        if q and q.strip():
            key = plates.search_key(q)
            sql += (" AND (REPLACE(v.plate,'-','') LIKE ? ESCAPE '\\' OR UPPER(v.owner) LIKE ? ESCAPE '\\' "
                    "OR UPPER(f.employee_id) LIKE ? ESCAPE '\\' OR UPPER(f.department) LIKE ? ESCAPE '\\')")
            args += ["%" + plates.like_escape(key) + "%" if key else "%", _like(q), _like(q), _like(q)]
        sql += " ORDER BY v.plate LIMIT ?"
        args.append(limit)
        out = []
        for r in c.execute(sql, args).fetchall():
            d = dict(r)
            d["inside"] = bool(d.get("inside") or 0)
            d["since"] = d["since"] if d["inside"] else None
            out.append(d)
        return out


def add_vehicle_to_faculty(fid: int, v: dict) -> int:
    with get_conn() as c:
        f = c.execute("SELECT full_name,contact,is_demo FROM faculty WHERE id=?", (fid,)).fetchone()
        if not f:
            raise RecordError("Owner record not found")
        return _insert_vehicle(c, fid, f["full_name"], f["contact"], v, f["is_demo"], now_ms())


def update_vehicle(vid: int, v: dict):
    with get_conn() as c:
        old = c.execute("SELECT plate FROM vehicles WHERE id=?", (vid,)).fetchone()
        if not old:
            raise RecordError("Vehicle not found")
        if c.execute("SELECT 1 FROM vehicles WHERE plate=? AND id<>?", (v["plate"], vid)).fetchone():
            raise RecordError(f"Plate {v['plate']} is already registered to another vehicle")
        c.execute("UPDATE vehicles SET plate=?,type=?,make_model=?,color=?,province=?,updated_at=? WHERE id=?",
                  (v["plate"], v["type"], v.get("make_model", ""), v.get("color", ""), v.get("province", ""), now_ms(), vid))
        if old["plate"] != v["plate"]:
            c.execute("DELETE FROM vehicle_state WHERE plate=?", (v["plate"],))
            c.execute("UPDATE vehicle_state SET plate=? WHERE plate=?", (v["plate"], old["plate"]))


def set_vehicle_active(vid: int, active: bool):
    with get_conn() as c:
        c.execute("UPDATE vehicles SET active=?, updated_at=? WHERE id=?", (1 if active else 0, now_ms(), vid))


def delete_vehicle(vid: int):
    with get_conn() as c:
        row = c.execute("SELECT plate FROM vehicles WHERE id=?", (vid,)).fetchone()
        c.execute("DELETE FROM vehicles WHERE id=?", (vid,))
        if row:
            c.execute("DELETE FROM vehicle_state WHERE plate=?", (row["plate"],))
        return row["plate"] if row else None


# ---------------------------------------------------------------------------
# who is inside
# ---------------------------------------------------------------------------
def get_state(plate: str):
    with get_conn() as c:
        r = c.execute("SELECT * FROM vehicle_state WHERE plate=?", (plate,)).fetchone()
        return dict(r) if r else None


def all_inside():
    with get_conn() as c:
        rows = c.execute("SELECT vs.plate,vs.since,v.type,v.owner,v.make_model,v.color,f.department,f.employee_id,f.full_name "
                         "FROM vehicle_state vs JOIN vehicles v ON v.plate=vs.plate LEFT JOIN faculty f ON f.id=v.faculty_id "
                         "WHERE vs.inside=1 ORDER BY vs.since DESC").fetchall()
        return [dict(r) for r in rows]


def _stay_start(conn, plate, upto_ts=None):
    """Time of the FIRST matched ENTRY of the current stay = the earliest ENTRY after the last matched EXIT
    (at or before upto_ts). None if there is no such ENTRY. Keeps 'since' and every stay time consistent
    with record_event, which never moves 'since' on a repeated ENTRY."""
    limit = upto_ts if upto_ts is not None else 2 ** 62
    last_exit = conn.execute("SELECT MAX(ts) m FROM events WHERE plate=? AND status='MATCHED' AND direction='EXIT' AND ts<?",
                             (plate, limit)).fetchone()["m"]
    r = conn.execute("SELECT MIN(ts) m FROM events WHERE plate=? AND status='MATCHED' AND direction='ENTRY' AND ts<=? AND ts>?",
                     (plate, limit, last_exit if last_exit is not None else -1)).fetchone()
    return r["m"]


def crossing_anomaly(plate: str, direction: str):
    """None when this ENTRY/EXIT fits who is inside right now, otherwise a short sentence for the guard.
    The event is still recorded either way (the camera really saw it); the caller raises an alert."""
    st = get_state(plate)
    inside = bool(st and st["inside"])
    if direction == "ENTRY" and inside:
        return "ENTRY seen for a vehicle that is already inside (no EXIT was recorded since its last entry). Please check."
    if direction == "EXIT" and not inside:
        return "EXIT seen for a vehicle that is not inside (no ENTRY was recorded before). Please check."
    return None


def recompute_state(plate: str, c=None):
    """Re-derive 'inside/outside' for one plate from its latest recognised ENTRY/EXIT event.
    Used after a correction so the inside list can never disagree with the history."""
    def run(conn):
        row = conn.execute("SELECT direction, ts FROM events WHERE plate=? AND status='MATCHED' AND direction IS NOT NULL "
                           "ORDER BY ts DESC, id DESC LIMIT 1", (plate,)).fetchone()
        if not row:
            conn.execute("DELETE FROM vehicle_state WHERE plate=?", (plate,))
            return
        inside = 1 if row["direction"] == "ENTRY" else 0
        since = (_stay_start(conn, plate) or row["ts"]) if inside else 0
        conn.execute("INSERT INTO vehicle_state(plate,inside,since) VALUES(?,?,?) "
                     "ON CONFLICT(plate) DO UPDATE SET inside=excluded.inside, since=excluded.since",
                     (plate, inside, since))
    if c is not None:
        run(c)
    else:
        with get_conn() as conn:
            run(conn)


# ---------------------------------------------------------------------------
# events
# ---------------------------------------------------------------------------
EVENT_SELECT = ("SELECT e.*, a.status AS alert_status, a.type AS alert_type, f.department AS department, "
                "f.employee_id AS employee_id, f.designation AS designation, v.make_model AS make_model, v.color AS color "
                "FROM events e LEFT JOIN alerts a ON a.id=e.alert_id LEFT JOIN faculty f ON f.id=e.faculty_id "
                "LEFT JOIN vehicles v ON v.id=e.vehicle_id")


def record_event(ts, plate, vehicle_type, direction, status, owner=None, confidence=None, faculty_id=None,
                 vehicle_id=None, source="camera", image_path="", plate_image_path="", process_ms=None,
                 is_demo=False):
    """Save one recognition event and, for a matched vehicle, update inside/outside in the SAME
    transaction (so the history and the inside list can never disagree). -> (event_id, stay_ms)."""
    stay = None
    with get_conn() as c:
        if status == "MATCHED" and direction in ("ENTRY", "EXIT"):
            st = c.execute("SELECT inside, since FROM vehicle_state WHERE plate=?", (plate,)).fetchone()
            if direction == "EXIT" and st and st["inside"] and st["since"]:
                stay = max(0, ts - st["since"])
            # A repeated ENTRY (vehicle already inside) keeps the ORIGINAL 'since' of this stay, so the stay
            # time of the later EXIT is not under-reported. The event itself is still recorded (see crossing_anomaly).
            repeated_entry = direction == "ENTRY" and st and st["inside"] and st["since"]
            if not repeated_entry:
                c.execute("INSERT INTO vehicle_state(plate,inside,since) VALUES(?,?,?) "
                          "ON CONFLICT(plate) DO UPDATE SET inside=excluded.inside, since=excluded.since",
                          (plate, 1 if direction == "ENTRY" else 0, ts if direction == "ENTRY" else 0))
        cur = c.execute(
            "INSERT INTO events(ts,plate,vehicle_type,kind,owner,confidence,stay_ms,direction,status,faculty_id,vehicle_id,"
            "image_path,plate_image_path,source,process_ms,is_demo) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (ts, plate, vehicle_type, _kind_for(direction, status), owner, confidence, stay, direction, status,
             faculty_id, vehicle_id, image_path, plate_image_path, source, process_ms, 1 if is_demo else 0))
        return cur.lastrowid, stay


def get_event(eid: int):
    with get_conn() as c:
        r = c.execute(EVENT_SELECT + " WHERE e.id=?", (eid,)).fetchone()
        return dict(r) if r else None


def _event_filters(start, end, plate, owner, vtype, direction, status, source, q=None):
    import plates
    sql, args = " WHERE 1=1", []
    if start is not None:
        sql += " AND e.ts>=?"; args.append(start)
    if end is not None:
        sql += " AND e.ts<=?"; args.append(end)
    if plate:
        key = plates.search_key(plate)
        if key:
            sql += " AND REPLACE(e.plate,'-','') LIKE ? ESCAPE '\\'"; args.append("%" + plates.like_escape(key) + "%")
    if owner:
        sql += " AND UPPER(e.owner) LIKE ? ESCAPE '\\'"; args.append(_like(owner))
    if vtype:
        sql += " AND e.vehicle_type=?"; args.append(vtype)
    if direction:
        sql += " AND e.direction=?"; args.append(direction)
    if status:
        sql += " AND e.status=?"; args.append(status)
    if source:
        sql += " AND e.source=?"; args.append(source)
    return sql, args


def query_events(start=None, end=None, plate="", owner="", vtype="", direction="", status="", source="",
                 limit=200, offset=0):
    """-> (rows newest first, total matching). Pages with limit/offset."""
    where, args = _event_filters(start, end, plate, owner, vtype, direction, status, source)
    with get_conn() as c:
        total = c.execute("SELECT COUNT(*) n FROM events e" + where, args).fetchone()["n"]
        rows = c.execute(EVENT_SELECT + where + " ORDER BY e.ts DESC, e.id DESC LIMIT ? OFFSET ?",
                         args + [limit, offset]).fetchall()
        return [dict(r) for r in rows], total


def events_for_plate(plate, limit=10):
    with get_conn() as c:
        return [dict(r) for r in c.execute(
            EVENT_SELECT + " WHERE e.plate=? ORDER BY e.ts DESC, e.id DESC LIMIT ?", (plate, limit)).fetchall()]


def latest_event(since_id=0):
    with get_conn() as c:
        r = c.execute(EVENT_SELECT + " WHERE e.id>? ORDER BY e.id DESC LIMIT 1", (since_id,)).fetchone()
        return dict(r) if r else None


def link_event_alert(event_id, alert_id):
    with get_conn() as c:
        c.execute("UPDATE events SET alert_id=? WHERE id=?", (alert_id, event_id))


def set_event_images(event_id, image_path, plate_image_path):
    with get_conn() as c:
        c.execute("UPDATE events SET image_path=?, plate_image_path=? WHERE id=?", (image_path, plate_image_path, event_id))


def day_summary(start, end, include_test=True):
    """Totals for a time range (used by the dashboard and the daily/monthly reports)."""
    extra = "" if include_test else " AND source<>'test_video'"
    with get_conn() as c:
        r = c.execute("SELECT COUNT(*) total, "
                      "SUM(direction='ENTRY') entries, SUM(direction='EXIT') exits, "
                      "SUM(status='MATCHED') matched, SUM(status='UNKNOWN') unknown, SUM(status='UNCLEAR') unclear, "
                      "COUNT(DISTINCT CASE WHEN status='MATCHED' THEN plate END) unique_vehicles, "
                      "SUM(corrected=1) corrected FROM events WHERE ts>=? AND ts<=?" + extra, (start, end)).fetchone()
        out = {k: int(r[k] or 0) for k in r.keys()}
        by_type = c.execute("SELECT COALESCE(vehicle_type,'?') t, COUNT(*) n FROM events WHERE ts>=? AND ts<=?" + extra +
                            " GROUP BY t", (start, end)).fetchall()
        out["by_type"] = {r["t"]: r["n"] for r in by_type}
        return out


def correct_event(eid, new_plate, new_type, status, owner, faculty_id, vehicle_id):
    """Apply a manual correction to one event (the caller already validated everything)."""
    with get_conn() as c:
        ev = c.execute("SELECT * FROM events WHERE id=?", (eid,)).fetchone()
        if not ev:
            return None
        original_plate = ev["original_plate"] if ev["corrected"] else ev["plate"]
        original_type = ev["original_type"] if ev["corrected"] else ev["vehicle_type"]
        c.execute("UPDATE events SET plate=?, vehicle_type=?, status=?, owner=?, faculty_id=?, vehicle_id=?, kind=?, "
                  "corrected=1, original_plate=?, original_type=?, confidence=? WHERE id=?",
                  (new_plate, new_type, status, owner, faculty_id, vehicle_id, _kind_for(ev["direction"], status),
                   original_plate, original_type, 1.0 if status != ev["status"] or new_plate != ev["plate"] else ev["confidence"], eid))
        # recompute the stay of an EXIT, then the inside/outside state of both plates
        if ev["direction"] == "EXIT" and status == "MATCHED":
            start = _stay_start(c, new_plate, ev["ts"])
            c.execute("UPDATE events SET stay_ms=? WHERE id=?", (max(0, ev["ts"] - start) if start is not None else None, eid))
        elif status != "MATCHED":
            c.execute("UPDATE events SET stay_ms=NULL WHERE id=?", (eid,))
        for p in {ev["plate"], new_plate}:
            if p and p != "-":
                recompute_state(p, c)
        return dict(ev)


def set_decision(eid, decision, note, username):
    with get_conn() as c:
        c.execute("UPDATE events SET decision=?, decision_note=?, decision_by=?, decision_at=? WHERE id=?",
                  (decision, note, username, now_ms(), eid))


# ---------------------------------------------------------------------------
# alerts
# ---------------------------------------------------------------------------
ALERT_SELECT = ("SELECT a.*, e.image_path AS event_image, e.plate_image_path AS event_plate_image, e.direction AS direction, "
                "e.source AS source, e.decision AS decision FROM alerts a LEFT JOIN events e ON e.id=a.event_id")


def add_alert(ts, atype, severity, plate, vehicle_type, evidence_path, event_id=None, note=""):
    with get_conn() as c:
        cur = c.execute("INSERT INTO alerts(event_id,ts,type,severity,status,plate,vehicle_type,evidence_path,note) "
                        "VALUES(?,?,?,?,'ACTIVE',?,?,?,?)", (event_id, ts, atype, severity, plate, vehicle_type, evidence_path, note))
        aid = cur.lastrowid
        c.execute("INSERT INTO alert_log(alert_id,ts,username,action) VALUES(?,?,?,?)", (aid, ts, "system", "Raised"))
        if event_id:
            c.execute("UPDATE events SET alert_id=? WHERE id=?", (aid, event_id))
        return aid


def get_alert(aid):
    with get_conn() as c:
        r = c.execute(ALERT_SELECT + " WHERE a.id=?", (aid,)).fetchone()
        return dict(r) if r else None


def list_alerts(status="", open_only=False, limit=500, offset=0):
    sql, args = ALERT_SELECT + " WHERE 1=1", []
    if status:
        sql += " AND a.status=?"; args.append(status)
    if open_only:
        sql += " AND a.status<>'CLEARED'"
    sql += " ORDER BY a.ts DESC, a.id DESC LIMIT ? OFFSET ?"
    args += [limit, offset]
    with get_conn() as c:
        return [dict(r) for r in c.execute(sql, args).fetchall()]


def count_open_alerts() -> int:
    with get_conn() as c:
        return c.execute("SELECT COUNT(*) n FROM alerts WHERE status<>'CLEARED'").fetchone()["n"]


def alerts_for_plate(plate):
    with get_conn() as c:
        return [dict(r) for r in c.execute(ALERT_SELECT + " WHERE a.plate=? ORDER BY a.ts DESC LIMIT 50", (plate,)).fetchall()]


def update_alert(aid, status=None, note=None, atype=None, severity=None, plate=None, username="system", action=""):
    with get_conn() as c:
        row = c.execute("SELECT * FROM alerts WHERE id=?", (aid,)).fetchone()
        if not row:
            return False
        cur = dict(row)
        c.execute("UPDATE alerts SET status=?,note=?,type=?,severity=?,plate=? WHERE id=?",
                  (status or cur["status"], cur["note"] if note is None else note, atype or cur["type"],
                   severity or cur["severity"], plate or cur["plate"], aid))
        if action:
            c.execute("INSERT INTO alert_log(alert_id,ts,username,action) VALUES(?,?,?,?)", (aid, now_ms(), username, action))
        return True


def alert_log(aid):
    with get_conn() as c:
        return [dict(r) for r in c.execute("SELECT * FROM alert_log WHERE alert_id=? ORDER BY ts, id", (aid,)).fetchall()]


# ---------------------------------------------------------------------------
# audit trail (FR-35, NFR-09)
# ---------------------------------------------------------------------------
def add_audit(username, action, record_type=None, record_id=None, old=None, new=None):
    def enc(v):
        if v is None:
            return None
        return v if isinstance(v, str) else json.dumps(v, ensure_ascii=False, default=str)
    with get_conn() as c:
        c.execute("INSERT INTO audit_log(ts,username,action,record_type,record_id,old_value,new_value) VALUES(?,?,?,?,?,?,?)",
                  (now_ms(), username, action, record_type, None if record_id is None else str(record_id), enc(old), enc(new)))


def list_audit(limit=200, offset=0, q="", record_type=""):
    sql, args = "SELECT * FROM audit_log WHERE 1=1", []
    if q:
        sql += " AND (UPPER(action) LIKE ? ESCAPE '\\' OR UPPER(COALESCE(username,'')) LIKE ? ESCAPE '\\')"
        args += [_like(q)] * 2
    if record_type:
        sql += " AND record_type=?"; args.append(record_type)
    sql += " ORDER BY ts DESC, id DESC LIMIT ? OFFSET ?"
    args += [limit, offset]
    with get_conn() as c:
        return [dict(r) for r in c.execute(sql, args).fetchall()]


# ---------------------------------------------------------------------------
# scheduled daily report copies
# ---------------------------------------------------------------------------
def add_report(date, row_count, recipients, sent, fail_reason, csv_data):
    with get_conn() as c:
        c.execute("DELETE FROM reports WHERE date=?", (date,))          # regenerating a day replaces its copy
        c.execute("INSERT INTO reports(date,created_at,row_count,recipients,sent,fail_reason,csv_data) VALUES(?,?,?,?,?,?,?)",
                  (date, now_ms(), row_count, recipients, 1 if sent else 0, fail_reason, csv_data))


def list_reports(limit=60):
    with get_conn() as c:
        return [dict(r) for r in c.execute("SELECT id,date,created_at,row_count,recipients,sent,fail_reason FROM reports "
                                           "ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()]


def get_report_csv(rid):
    with get_conn() as c:
        r = c.execute("SELECT date,csv_data FROM reports WHERE id=?", (rid,)).fetchone()
        return (r["date"], r["csv_data"]) if r else (None, None)


def report_exists_for_date(date):
    with get_conn() as c:
        return c.execute("SELECT COUNT(*) n FROM reports WHERE date=?", (date,)).fetchone()["n"] > 0


# ---------------------------------------------------------------------------
# retention (FR-36, NFR-12) - the university decides the period; 0 = keep
# ---------------------------------------------------------------------------
def purge_by_retention(events_days: int, images_days: int):
    """-> (deleted_event_rows, [image paths to remove from disk]). Both periods are optional (0 = keep)."""
    paths, deleted = [], 0
    t = now_ms()
    with get_conn() as c:
        if images_days and images_days > 0:
            cutoff = t - images_days * 86400000
            for r in c.execute("SELECT id,image_path,plate_image_path FROM events WHERE ts<? AND (image_path<>'' OR plate_image_path<>'')",
                               (cutoff,)).fetchall():
                paths += [p for p in (r["image_path"], r["plate_image_path"]) if p]
            c.execute("UPDATE events SET image_path='', plate_image_path='' WHERE ts<?", (cutoff,))
            for r in c.execute("SELECT id,evidence_path FROM alerts WHERE ts<? AND evidence_path<>''", (cutoff,)).fetchall():
                paths.append("evidence/" + r["evidence_path"])
            c.execute("UPDATE alerts SET evidence_path='' WHERE ts<?", (cutoff,))
        if events_days and events_days > 0:
            cutoff = t - events_days * 86400000
            for r in c.execute("SELECT image_path,plate_image_path FROM events WHERE ts<?", (cutoff,)).fetchall():
                paths += [p for p in (r["image_path"], r["plate_image_path"]) if p]
            for r in c.execute("SELECT evidence_path FROM alerts WHERE ts<? AND evidence_path<>''", (cutoff,)).fetchall():
                paths.append("evidence/" + r["evidence_path"])
            purged_plates = [r["plate"] for r in c.execute("SELECT DISTINCT plate FROM events WHERE ts<? AND plate<>'-'", (cutoff,)).fetchall()]
            deleted = c.execute("DELETE FROM events WHERE ts<?", (cutoff,)).rowcount
            c.execute("DELETE FROM alert_log WHERE alert_id IN (SELECT id FROM alerts WHERE ts<?)", (cutoff,))
            c.execute("DELETE FROM alerts WHERE ts<?", (cutoff,))
            for p in purged_plates:                      # no 'phantom inside' vehicle whose ENTRY was just purged
                recompute_state(p, c)
    return deleted, paths


# ---------------------------------------------------------------------------
# demo data (FR-37, FR-39): a button, never automatic; everything is marked is_demo
# ---------------------------------------------------------------------------
DEMO_FACULTY = [
    ("Ayesha Demo", "DEMO-001", "Computer Science", "Associate Professor",
     [("SAU-5341", "Car", "Suzuki Cultus", "White", "Punjab")]),
    ("Bilal Sample", "DEMO-002", "Electrical Engineering", "Lecturer", [("LEA-4521", "Car", "Toyota Corolla", "Silver", "Punjab")]),
    ("Chaudhry Test", "DEMO-003", "Mathematics", "Professor", [("ICT-1234", "Car", "Honda Civic", "Black", "Islamabad (ICT)"),
                                                              ("ICT-21-345", "Bike", "Honda CD 70", "Red", "Islamabad (ICT)")]),
    ("Dania Example", "DEMO-004", "Physics", "Assistant Professor", [("ABC-123", "Car", "Suzuki Alto", "Blue", "Sindh")]),
    ("Esa Placeholder", "DEMO-005", "Chemistry", "Lecturer", [("KHI-8890", "Bike", "Yamaha YBR", "Black", "Sindh")]),
    ("Fatima Mock", "DEMO-006", "Business Administration", "Dean", [("LEB-19-7788", "Car", "Toyota Prado", "White", "Punjab")]),
    ("Gulzar Trial", "DEMO-007", "Administration", "Transport Officer", [("PBA-402", "Van", "Toyota HiAce", "White", "Punjab"),
                                                                           ("PBA-403", "Van", "Hino Bus", "Yellow", "Punjab")]),
    ("Hira Fictional", "DEMO-008", "Library", "Librarian", [("RWP-5512", "Car", "Suzuki Wagon R", "Grey", "Punjab")]),
    ("Imran Dummy", "DEMO-009", "Civil Engineering", "Professor", [("PSH-310", "Car", "Toyota Hilux", "Green", "Khyber Pakhtunkhwa")]),
    ("Javeria Sampleton", "DEMO-010", "English", "Lecturer", [("BCD-651", "Bike", "Honda CG 125", "Black", "Balochistan")]),
    ("Kamran Specimen", "DEMO-011", "Security Office", "Security Supervisor", [("ISB-7744", "Car", "Suzuki Mehran", "White", "Islamabad (ICT)")]),
    ("Laiba Imaginary", "DEMO-012", "Psychology", "Lecturer", [("MN-2210", "Car", "Kia Picanto", "Red", "Punjab")]),
]


def load_demo():
    """Insert the fictional demo records (skips any that already exist). -> (faculty added, vehicles added)"""
    nf = nv = 0
    for name, emp, dept, desig, vehs in DEMO_FACULTY:
        if employee_id_exists(emp):
            continue
        vlist = [{"plate": p, "type": t, "make_model": m, "color": c, "province": pr}
                 for p, t, m, c, pr in vehs if not plate_exists(p)]
        if not vlist:                       # every plate is already registered to someone real: never leave an owner without a vehicle
            continue
        create_faculty({"full_name": name, "employee_id": emp, "department": dept, "designation": desig,
                        "contact": ""}, vlist, is_demo=True)
        nf += 1
        nv += len(vlist)
    return nf, nv


def remove_demo():
    """Delete every demo record plus every test-video event. -> (faculty, vehicles, events, [image paths])"""
    paths = []
    with get_conn() as c:
        plates_ = [r["plate"] for r in c.execute("SELECT plate FROM vehicles WHERE is_demo=1").fetchall()]
        for r in c.execute("SELECT image_path,plate_image_path,alert_id FROM events WHERE is_demo=1 OR source='test_video'").fetchall():
            paths += [p for p in (r["image_path"], r["plate_image_path"]) if p]
        aids = [r["alert_id"] for r in c.execute(
            "SELECT alert_id FROM events WHERE (is_demo=1 OR source='test_video') AND alert_id IS NOT NULL").fetchall()]
        ne = c.execute("DELETE FROM events WHERE is_demo=1 OR source='test_video'").rowcount
        for aid in aids:
            c.execute("DELETE FROM alert_log WHERE alert_id=?", (aid,))
            c.execute("DELETE FROM alerts WHERE id=?", (aid,))
        nv = c.execute("DELETE FROM vehicles WHERE is_demo=1").rowcount
        photos = [r["photo"] for r in c.execute("SELECT photo FROM faculty WHERE is_demo=1 AND photo<>''").fetchall()]
        nf = c.execute("DELETE FROM faculty WHERE is_demo=1").rowcount
        for p in plates_:
            c.execute("DELETE FROM vehicle_state WHERE plate=?", (p,))
        c.execute("DELETE FROM vehicle_state WHERE plate NOT IN (SELECT plate FROM vehicles)")
    return nf, nv, ne, paths, photos


def demo_counts():
    with get_conn() as c:
        return {"faculty": c.execute("SELECT COUNT(*) n FROM faculty WHERE is_demo=1").fetchone()["n"],
                "vehicles": c.execute("SELECT COUNT(*) n FROM vehicles WHERE is_demo=1").fetchone()["n"],
                "events": c.execute("SELECT COUNT(*) n FROM events WHERE is_demo=1 OR source='test_video'").fetchone()["n"]}


# ---------------------------------------------------------------------------
# backup / restore
# ---------------------------------------------------------------------------
ALL_TABLES = ["users", "faculty", "vehicles", "vehicle_state", "events", "alerts", "alert_log",
              "settings", "audit_log", "reports"]


def export_all() -> dict:
    with get_conn() as c:
        out = {}
        for t in ALL_TABLES:
            rows = [dict(r) for r in c.execute(f"SELECT * FROM {t}").fetchall()]
            if t == "settings":
                rows = [r for r in rows if r["key"] not in SECRET_SETTINGS]     # never write the mail password to a file
            out[t] = rows
        return out


def _upgrade_v1_backup(data: dict) -> dict:
    """Backups made by the previous version: Operator->Guard, one owner record per old vehicle,
    events get direction/status."""
    data = dict(data)
    data["users"] = [dict(u, role="Guard" if u.get("role") == "Operator" else u.get("role")) for u in data.get("users", [])]
    faculty, owners, vehicles = [], {}, []
    for i, v in enumerate(data.get("vehicles", []), 1):
        key = (v.get("owner") or "").strip().lower()
        if key not in owners:
            owners[key] = len(faculty) + 1
            faculty.append({"id": owners[key], "full_name": v.get("owner") or "Unknown", "employee_id": f"LEGACY-{owners[key]:03d}",
                            "department": "Not set", "designation": "", "contact": v.get("phone") or "", "photo": "",
                            "active": 1, "is_demo": 0, "created_at": v.get("created_at", now_ms()), "updated_at": v.get("updated_at", now_ms())})
        nv = dict(v)
        nv["faculty_id"] = owners[key]
        nv["type"] = v.get("type") if v.get("type") in VEHICLE_TYPES else "Car"
        vehicles.append(nv)
    data["faculty"], data["vehicles"] = faculty, vehicles
    evs = []
    for e in data.get("events", []):
        e = dict(e)
        kind = e.get("kind")
        e.setdefault("direction", kind if kind in ("ENTRY", "EXIT") else None)
        e.setdefault("status", "MATCHED" if kind in ("ENTRY", "EXIT") else kind)
        evs.append(e)
    data["events"] = evs
    s = [r for r in data.get("settings", []) if r.get("key") not in ("retain_normal_days", "retain_alert_days")]
    s.append({"key": "retain_events_days", "value": "0"})
    data["settings"] = s
    return data


def import_all(data: dict, backup_version: int = 2):
    """Wipes the data tables and reloads them from export_all() output in ONE transaction (all or
    nothing). Column names are checked against the real table so a crafted file cannot inject SQL.
    Refuses a backup that would leave nobody able to sign in as Admin."""
    if backup_version < 2:
        data = _upgrade_v1_backup(data)
    if not isinstance(data, dict):
        raise ValueError("backup data must be an object")
    with get_conn() as c:
        valid = {t: set(_columns(c, t)) for t in ALL_TABLES}
        for t in ALL_TABLES:
            rows = data.get(t, [])
            if not isinstance(rows, list):
                raise ValueError(f"table {t} must be a list")
            for row in rows:
                if not isinstance(row, dict) or not set(row.keys()) <= valid[t]:
                    raise ValueError(f"table {t} has unknown columns")
        admins = [u for u in data.get("users", []) if u.get("role") == "Admin" and u.get("enabled", 1)]
        if not admins:
            raise ValueError("the backup has no enabled Admin account, restoring it would lock everyone out")
        c.execute("DELETE FROM sessions")
        for t in reversed(ALL_TABLES):
            c.execute(f"DELETE FROM {t}")
        for t in ALL_TABLES:
            for row in data.get(t, []):
                if not row:
                    continue
                cols = ",".join(row.keys())
                marks = ",".join("?" * len(row))
                c.execute(f"INSERT INTO {t}({cols}) VALUES({marks})", list(row.values()))
        for k, v in DEFAULT_SETTINGS.items():
            c.execute("INSERT OR IGNORE INTO settings(key,value) VALUES(?,?)", (k, v))


# ---------------------------------------------------------------------------
# search (FR-26, FR-27)
# ---------------------------------------------------------------------------
def search_faculty(q: str, by: str = "all", limit: int = 100):
    """Owners (with vehicles) matching a plate (full/partial), name, employee ID or department."""
    import plates
    q = (q or "").strip()
    if not q:
        return []
    like = _like(q)
    key = plates.search_key(q)
    conds, args = [], []
    if by in ("all", "plate") and key:
        conds.append("f.id IN (SELECT faculty_id FROM vehicles WHERE REPLACE(plate,'-','') LIKE ? ESCAPE '\\')")
        args.append("%" + plates.like_escape(key) + "%")
    if by in ("all", "name"):
        conds.append("UPPER(f.full_name) LIKE ? ESCAPE '\\'"); args.append(like)
    if by in ("all", "employee"):
        conds.append("UPPER(f.employee_id) LIKE ? ESCAPE '\\'"); args.append(like)
    if by in ("all", "department"):
        conds.append("UPPER(f.department) LIKE ? ESCAPE '\\'"); args.append(like)
    if not conds:
        return []
    with get_conn() as c:
        rows = [dict(r) for r in c.execute("SELECT f.* FROM faculty f WHERE " + " OR ".join(conds) +
                                           " ORDER BY f.full_name COLLATE NOCASE LIMIT ?", args + [limit]).fetchall()]
        vmap = _vehicles_of(c, [r["id"] for r in rows])
        for r in rows:
            r["vehicles"] = vmap.get(r["id"], [])
            r["matched_plates"] = [v["plate"] for v in r["vehicles"] if key and key in v["plate"].replace("-", "")] \
                if by in ("all", "plate") else []
        return rows
