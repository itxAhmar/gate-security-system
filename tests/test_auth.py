# Copyright (c) 2026 Muhammad Ahmar. See LICENSE.
"""Login, sessions, roles and the rules around them (SRS FR-31, FR-32, NFR-03, NFR-04, AT-11)."""
import re

import pytest
from conftest import ADMIN_PW, make_client

import auth
import database
import main

PUBLIC = {"/api/health", "/api/auth/login", "/api/auth/session",
          # invitation / reset / Google flows are public by nature; each one is protected by its own token or state check
          # and has its own tests in test_invitations.py and test_google.py
          "/api/auth/providers", "/api/auth/invite/verify", "/api/auth/invite/activate", "/api/auth/forgot",
          "/api/auth/reset/verify", "/api/auth/reset", "/api/auth/google/start", "/api/auth/google/callback"}


def test_health_is_open(client):
    r = client.get("/api/health")
    assert r.status_code == 200 and r.json()["ok"] is True


def test_every_api_route_needs_sign_in():
    """Nothing under /api (except health + login) may work without a session (NFR-03, 4.1 iv)."""
    c = make_client()
    checked = 0
    for route in main.app.routes:
        path = getattr(route, "path", "")
        if not path.startswith("/api/") and path not in ("/video_feed",):
            continue
        if path in PUBLIC:
            continue
        url = re.sub(r"\{[^}]+\}", "1", path)
        for method in route.methods - {"HEAD", "OPTIONS"}:
            r = c.request(method, url, json={} if method in ("POST", "PUT", "PATCH") else None)
            assert r.status_code == 401, f"{method} {path} answered {r.status_code} without sign-in"
            checked += 1
    assert checked > 40


def test_session_probe_never_errors_for_visitors(client):
    c = make_client()
    r = c.get("/api/auth/session")
    assert r.status_code == 200 and r.json() == {"signed_in": False}
    c.cookies.set("ugv_token", "garbage")
    assert c.get("/api/auth/session").json() == {"signed_in": False}


def test_state_changing_calls_need_the_csrf_header(client):
    from fastapi.testclient import TestClient
    c = TestClient(main.app)                       # no X-UGV header
    r = c.post("/api/auth/login", json={"username": "admin", "password": "x"})
    assert r.status_code == 403 and "X-UGV" in r.text


def test_wrong_and_unknown_login_look_the_same():
    c = make_client()
    a = c.post("/api/auth/login", json={"username": "admin", "password": "nope-nope"})
    b = c.post("/api/auth/login", json={"username": "ghost", "password": "nope-nope"})
    assert a.status_code == b.status_code == 401 and a.json() == b.json()


def test_lockout_after_repeated_failures():
    auth.reset_lock()
    c = make_client()
    for _ in range(auth.MAX_FAILED_LOGINS):
        assert c.post("/api/auth/login", json={"username": "locktest", "password": "bad"}).status_code == 401
    r = c.post("/api/auth/login", json={"username": "locktest", "password": "bad"})
    assert r.status_code == 429 and "minute" in r.json()["detail"]
    auth.reset_lock()


def test_first_login_forces_new_password_on_the_server(client):
    auth.reset_lock()
    r = client.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
    if r.status_code == 401:
        pytest.skip("admin password already changed by an earlier test")
    assert r.json()["must_change_password"] is True
    blocked = client.get("/api/dashboard")
    assert blocked.status_code == 403 and blocked.headers.get("x-error-code") == "password_change_required"
    assert client.get("/api/auth/me").status_code == 200          # the change-password screen can still ask who it is


def test_password_rules(admin):
    for bad, why in [("short1", "8 characters"), ("onlyletters", "digit"), ("12345678", "letter"), ("Admin#Pass1", "different")]:
        r = admin.post("/api/auth/change-password", json={"current_password": ADMIN_PW, "new_password": bad})
        assert r.status_code == 400, bad
        assert why in r.json()["detail"], (bad, r.json())
    r = admin.post("/api/auth/change-password", json={"current_password": "wrong", "new_password": "Whatever12"})
    assert r.status_code == 400 and "incorrect" in r.json()["detail"]
    assert auth.password_problem("admin123") is not None            # the first-run password is refused as a new one


def test_session_survives_restart_and_logout_ends_it(admin):
    token = admin.cookies.get("ugv_token")
    assert token
    c = make_client()
    c.cookies.set("ugv_token", token)                                # a "new browser tab/after a restart" with the same cookie
    assert c.get("/api/auth/me").json()["username"] == "admin"
    c2 = make_client()
    r = c2.post("/api/auth/login", json={"username": "admin", "password": ADMIN_PW})
    assert r.status_code == 200
    assert c2.post("/api/auth/logout").status_code == 200
    assert c2.get("/api/auth/me").status_code == 401


def test_remember_me_gives_a_30_day_session(admin):
    c = make_client()
    r = c.post("/api/auth/login", json={"username": "admin", "password": ADMIN_PW, "remember_me": True})
    assert r.status_code == 200
    assert "Max-Age=2592000" in r.headers.get("set-cookie", "")      # 30 days, not 12 hours
    with database.get_conn() as db:
        rows = [r for r in db.execute("SELECT expires_at, last_seen FROM sessions")]
    assert rows and max(r["expires_at"] - r["last_seen"] for r in rows) >= 2592000000 - 60000
    c2 = make_client()                                                # without it, the session is back to 12 hours
    r = c2.post("/api/auth/login", json={"username": "admin", "password": ADMIN_PW})
    assert r.status_code == 200
    assert "Max-Age=43200" in r.headers.get("set-cookie", "")


def test_session_tokens_are_not_stored_in_clear(admin):
    token = admin.cookies.get("ugv_token")
    with database.get_conn() as c:
        rows = [r["token_hash"] for r in c.execute("SELECT token_hash FROM sessions")]
    assert token not in rows and all(len(h) == 64 for h in rows)


def test_guard_permissions_match_the_srs_table(admin, guard):
    """SRS 3.4: a guard cannot manage records, users, settings, retention or the audit log (AT-11)."""
    forbidden = [("GET", "/api/users"), ("POST", "/api/users"), ("GET", "/api/settings"), ("PUT", "/api/settings"),
                 ("GET", "/api/audit"), ("GET", "/api/backup"), ("POST", "/api/restore"), ("POST", "/api/faculty"),
                 ("DELETE", "/api/faculty/1"), ("PUT", "/api/faculty/1"), ("POST", "/api/vehicles/1/active"),
                 ("GET", "/api/reports"), ("POST", "/api/demo/load"), ("POST", "/api/demo/remove"),
                 ("DELETE", "/api/settings/fallback-video")]
    for method, url in forbidden:
        r = guard.request(method, url, json={})
        assert r.status_code == 403, f"{method} {url} -> {r.status_code}"
    allowed = ["/api/dashboard", "/api/faculty", "/api/events", "/api/alerts", "/api/reports/activity?period=day",
               "/api/search?q=a", "/api/vehicles", "/api/camera/status"]
    for url in allowed:
        assert guard.get(url).status_code == 200, url
    assert admin.get("/api/users").status_code == 200


def test_disabling_a_user_ends_their_session_at_once(admin):
    r = admin.post("/api/users", json={"username": "temp.guard", "password": "Temp#Pass1", "role": "Guard"})
    uid = r.json()["id"]
    c = make_client()
    assert c.post("/api/auth/login", json={"username": "temp.guard", "password": "Temp#Pass1"}).status_code == 200
    assert c.get("/api/auth/me").status_code == 200
    assert admin.patch(f"/api/users/{uid}", json={"enabled": False}).status_code == 200
    assert c.get("/api/auth/me").status_code == 401                 # no waiting for the session to expire
    r = make_client().post("/api/auth/login", json={"username": "temp.guard", "password": "Temp#Pass1"})
    assert r.status_code == 403 and "disabled" in r.json()["detail"]
    admin.delete(f"/api/users/{uid}")


def test_last_admin_and_self_protection(admin):
    me = admin.get("/api/auth/me").json()
    users = admin.get("/api/users").json()
    my_id = next(u["id"] for u in users if u["username"] == me["username"])
    assert admin.patch(f"/api/users/{my_id}", json={"enabled": False}).status_code == 400
    assert admin.patch(f"/api/users/{my_id}", json={"role": "Guard"}).status_code == 400      # would remove the last admin
    assert admin.delete(f"/api/users/{my_id}").status_code == 400


def test_user_management_rules(admin):
    assert admin.post("/api/users", json={"username": "a b", "password": "Good#Pass1", "role": "Guard"}).status_code == 400
    assert admin.post("/api/users", json={"username": "weakone", "password": "abc", "role": "Guard"}).status_code == 400
    assert admin.post("/api/users", json={"username": "ok.user", "password": "Good#Pass1", "role": "Boss"}).status_code == 422
    r = admin.post("/api/users", json={"username": "ok.user", "password": "Good#Pass1", "role": "Guard"})
    assert r.status_code == 200
    assert admin.post("/api/users", json={"username": "OK.USER", "password": "Good#Pass1", "role": "Guard"}).status_code == 400
    uid = r.json()["id"]
    assert admin.patch(f"/api/users/{uid}", json={"new_password": "Another#Pass2"}).status_code == 200
    assert next(u for u in admin.get("/api/users").json() if u["id"] == uid)["must_change_password"] == 1
    assert admin.delete(f"/api/users/{uid}").status_code == 200


def test_database_failure_is_reported_not_hidden(admin, monkeypatch):
    import sqlite3

    def boom():
        raise sqlite3.OperationalError("database is locked")
    monkeypatch.setattr(database, "list_users", boom)
    r = admin.get("/api/users")
    assert r.status_code == 503 and "Nothing was saved" in r.json()["detail"]
