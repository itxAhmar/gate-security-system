# Copyright (c) 2026 Muhammad Ahmar. See LICENSE.
"""Shared test setup: every test run gets its own empty data folder, and the AI models are not loaded
(API tests simulate a vehicle crossing by calling main.handle_crossing directly)."""
import os
import shutil
import sys
import tempfile

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "backend"))

_TMP = tempfile.mkdtemp(prefix="ugv_test_")
os.environ["UGV_DATA_DIR"] = _TMP
os.environ["UGV_SKIP_AI"] = "1"
os.environ["UGV_SKIP_MAINTENANCE"] = "1"
os.environ["UGV_TIMEZONE"] = "Asia/Karachi"

import auth  # noqa: E402
import database  # noqa: E402
import main  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

ADMIN_PW = "Admin#Pass1"
GUARD_PW = "Guard#Pass1"


def pytest_sessionfinish(session, exitstatus):
    shutil.rmtree(_TMP, ignore_errors=True)


@pytest.fixture(scope="session")
def client():
    with TestClient(main.app) as c:
        c.headers.update({"X-UGV": "1"})
        yield c


@pytest.fixture(scope="session")
def admin(client):
    """A signed-in Admin (first-run password already changed)."""
    r = client.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
    assert r.status_code == 200 and r.json()["must_change_password"] is True
    r = client.post("/api/auth/change-password", json={"current_password": "admin123", "new_password": ADMIN_PW})
    assert r.status_code == 200, r.text
    return client


def make_client():
    c = TestClient(main.app)
    c.headers.update({"X-UGV": "1"})
    return c


@pytest.fixture(scope="session")
def guard(admin):
    r = admin.post("/api/users", json={"username": "guard1", "password": GUARD_PW, "role": "Guard"})
    assert r.status_code == 200, r.text
    c = make_client()
    r = c.post("/api/auth/login", json={"username": "guard1", "password": GUARD_PW})
    assert r.status_code == 200 and r.json()["must_change_password"] is True
    r = c.post("/api/auth/change-password", json={"current_password": GUARD_PW, "new_password": "Guard#Pass2"})
    assert r.status_code == 200, r.text
    return c


def new_frame():
    import numpy as np
    f = np.full((360, 640, 3), 120, np.uint8)
    f[100:300, 200:450] = (60, 60, 160)
    return f


_PYTEST_CONFIG = None


def pytest_configure(config):
    global _PYTEST_CONFIG
    _PYTEST_CONFIG = config


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_logreport(report):
    """On GitHub Actions, surface the failing test name as an annotation so a
    red Windows/Linux job is diagnosable from the run page itself."""
    yield
    if report.failed and os.environ.get("GITHUB_ACTIONS") == "true":
        detail = str(report.longrepr).replace("\r", " ").replace("\n", " ")[-900:]
        capman = _PYTEST_CONFIG.pluginmanager.get_plugin("capturemanager") if _PYTEST_CONFIG else None
        line = f"\n::error title=Test failed::{report.nodeid} {detail}"
        if capman:
            with capman.global_and_fixture_disabled():
                print(line, flush=True)
        else:
            print(line, flush=True)
