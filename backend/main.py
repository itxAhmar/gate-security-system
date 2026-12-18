# Copyright (c) 2026 Muhammad Ahmar. See LICENSE.
"""
main.py
University Gate - Number Plate Recognition System (NPRS): FastAPI backend.
Run with:  python main.py     (see ../README.md for the full setup)

Layout of this file
  1. setup, security middleware, error handling
  2. request models and small helpers
  3. camera + AI background threads (display, ai_worker, maintenance)
  4. HTTP routes: auth, owners/vehicles, search, events, alerts, dashboard, reports, settings, users, audit, backup, demo
"""
import asyncio
import csv
import io
import json
import logging
import os
import re
import secrets
import smtplib
import sqlite3
import threading
import time
from contextlib import asynccontextmanager
from email.mime.application import MIMEApplication
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from typing import Literal, Optional

import cv2
import numpy as np
from fastapi import Depends, FastAPI, HTTPException, Request, Response, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field

import auth
import camera as camera_mod
import config
import database
import detector as detector_mod
import device
import model_manager
import google_oauth
import heavy_accuracy
import mailer
import ocr_engine
import plate_locator
import plates
import timeutil
import tracker as tracker_mod

log = logging.getLogger("ugv")
if not log.handlers:
    _h = logging.StreamHandler()
    _h.setFormatter(logging.Formatter("[UGV] %(asctime)s %(levelname)s %(message)s", "%H:%M:%S"))
    log.addHandler(_h)
    log.setLevel(logging.INFO)
    log.propagate = False

BASE_DIR = database.BASE_DIR
DATA_DIR = database.DATA_DIR
EVENT_IMG_DIR = os.path.join(DATA_DIR, "event_images")
EVIDENCE_DIR = os.path.join(DATA_DIR, "evidence")          # pictures saved by older versions
PHOTO_DIR = os.path.join(DATA_DIR, "photos")
FALLBACK_DIR = os.path.join(DATA_DIR, "fallback_videos")
FRONTEND_DIR = os.path.join(BASE_DIR, "frontend")
COOKIE_NAME = "ugv_token"
OAUTH_COOKIE = "ugv_oauth"
MAX_UPLOAD_MB = int(os.environ.get("UGV_MAX_UPLOAD_MB", "300"))
VIDEO_EXTS = {".mp4", ".avi", ".mov", ".mkv", ".webm", ".m4v"}
APP_VERSION = "3.7.2"

COLOR_OK = (129, 181, 67)       # BGR: registered vehicle - green
COLOR_UNKNOWN = (77, 72, 229)   # red
COLOR_UNCLEAR = (47, 169, 226)  # amber
COLOR_NEUTRAL = (200, 176, 159)

camera_obj = camera_mod.CameraManager()
detector_obj = detector_mod.Detector()
_system = {"db_error": ""}      # shown on the guard screen: never claim a save worked when it did not (SRS 4.3 iv)


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _main_loop
    _main_loop = asyncio.get_running_loop()
    for d in (DATA_DIR, EVENT_IMG_DIR, PHOTO_DIR, FALLBACK_DIR):
        os.makedirs(d, exist_ok=True)
    created_pw = database.init_db()          # raises if the database cannot be opened/upgraded: better than running broken
    if created_pw:
        print("=" * 64)
        print(f"  First run: created the Admin account  ->  admin / {created_pw}")
        print("  You will be asked to choose a new password at the first sign-in.")
        print("=" * 64)
    log.info("University Gate NPRS v%s | time zone %s | data folder %s", APP_VERSION, timeutil.get_tz(database.get_setting("timezone")), DATA_DIR)
    if os.environ.get("UGV_BOOTSTRAP_DEMO") == "1":
        log.info("Quick demo mode: %s", bootstrap_demo())
    reconfigure_camera()
    skip_ai = os.environ.get("UGV_SKIP_AI") == "1"        # API-only mode (used by the automatic tests)
    if not skip_ai:
        detector_obj.load_in_background()
        threading.Thread(target=ai_worker, daemon=True, name="ai").start()
    threading.Thread(target=display_worker, daemon=True, name="display").start()
    if os.environ.get("UGV_SKIP_MAINTENANCE") != "1":
        threading.Thread(target=maintenance_worker, daemon=True, name="maintenance").start()
    yield
    camera_obj.stop()


app = FastAPI(title="University Gate - NPRS", version=APP_VERSION, lifespan=lifespan)

# No CORS middleware on purpose: the page and the API are served by the same server, so browsers never
# need cross-origin access (the old wide-open CORS + cookies was a security hole).

CSP = ("default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; script-src 'self'; "
       "connect-src 'self' ws: wss:; media-src 'self' blob:; font-src 'self'; object-src 'none'; base-uri 'self'; "
       "frame-ancestors 'self'; form-action 'self'")


class SecurityMiddleware:
    """Pure ASGI middleware (BaseHTTPMiddleware can keep a video stream running after the browser left).
    1) adds security headers to every response;
    2) CSRF guard: every state-changing /api call must carry the custom header X-UGV, which a foreign
       website cannot add without our permission (cookies are also SameSite=Lax)."""
    UNSAFE = {"POST", "PUT", "PATCH", "DELETE"}

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        if scope["method"] in self.UNSAFE and scope["path"].startswith("/api/"):
            if not any(k == b"x-ugv" for k, _ in scope["headers"]):
                resp = JSONResponse({"detail": "Missing X-UGV header (request refused)"}, status_code=403)
                await resp(scope, receive, send)
                return

        async def send_wrapper(message):
            if message["type"] == "http.response.start":
                headers = list(message.get("headers", []))
                headers += [(b"x-content-type-options", b"nosniff"), (b"x-frame-options", b"SAMEORIGIN"),
                            (b"referrer-policy", b"same-origin"), (b"content-security-policy", CSP.encode()),
                            (b"permissions-policy", b"camera=(), microphone=(), geolocation=()")]
                if scope["path"].startswith("/api/") or scope["path"] == "/video_feed":
                    headers.append((b"cache-control", b"no-store"))
                message["headers"] = headers
            await send(message)
        await self.app(scope, receive, send_wrapper)


app.add_middleware(SecurityMiddleware)


@app.exception_handler(sqlite3.Error)
async def db_error_handler(request: Request, exc: sqlite3.Error):
    log.error("Database error on %s: %s", request.url.path, exc)
    return JSONResponse({"detail": "The database is not available right now. Nothing was saved - please try again."},
                        status_code=503)


@app.exception_handler(database.RecordError)
async def record_error_handler(request: Request, exc: database.RecordError):
    return JSONResponse({"detail": str(exc)}, status_code=400)


# ---------------------------------------------------------------------------
# sessions / permissions
# ---------------------------------------------------------------------------
def _token(request: Request):
    return request.cookies.get(COOKIE_NAME)


def get_current_user_pending_ok(request: Request):
    """Signed-in user; allowed even while a forced password change is pending (auth routes only)."""
    s = auth.get_session(_token(request) or "")
    if not s:
        raise HTTPException(401, "Not signed in")
    return s


def get_current_user(request: Request):
    s = get_current_user_pending_ok(request)
    if s["must_change"]:
        raise HTTPException(403, "Please set a new password first", headers={"X-Error-Code": "password_change_required"})
    return s


def require_admin(user=Depends(get_current_user)):
    if user["role"] != "Admin":
        raise HTTPException(403, "Administrator access required")
    return user


def _can_correct(user) -> bool:
    return user["role"] == "Admin" or database.get_setting("guards_can_correct", "1") == "1"


# ---------------------------------------------------------------------------
# request models
# ---------------------------------------------------------------------------
class M(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)


class LoginIn(M):
    username: str = Field(min_length=1, max_length=120)     # a user name or the invited e-mail address
    remember_me: bool = False                                # 30-day session instead of 12 hours
    password: str = Field(min_length=1, max_length=256)


class ChangePasswordIn(M):
    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=1, max_length=256)


class VehicleIn(M):
    plate: str = Field(min_length=1, max_length=24)
    type: Literal["Car", "Bike", "Van"]
    make_model: str = Field(default="", max_length=60)
    color: str = Field(default="", max_length=30)
    province: str = Field(default="", max_length=40)


class FacultyIn(M):
    full_name: str = Field(min_length=1, max_length=80)
    employee_id: str = Field(min_length=1, max_length=32)
    department: str = Field(min_length=1, max_length=80)
    designation: str = Field(default="", max_length=60)
    contact: str = Field(default="", max_length=30)
    vehicles: list[VehicleIn] = Field(default_factory=list, max_length=12)


class FacultyUpdateIn(M):
    full_name: str = Field(min_length=1, max_length=80)
    employee_id: str = Field(min_length=1, max_length=32)
    department: str = Field(min_length=1, max_length=80)
    designation: str = Field(default="", max_length=60)
    contact: str = Field(default="", max_length=30)


class ActiveIn(M):
    active: bool


class CorrectionIn(M):
    plate: Optional[str] = Field(default=None, max_length=24)
    vehicle_type: Optional[Literal["Car", "Bike", "Van"]] = None
    note: str = Field(default="", max_length=200)


class DecisionIn(M):
    decision: Literal["ALLOWED", "REFUSED", "REFERRED"]
    note: str = Field(default="", max_length=300)


class AlertUpdateIn(M):
    status: Optional[Literal["ACTIVE", "INVESTIGATING", "ACKNOWLEDGED", "CLEARED"]] = None
    note: Optional[str] = Field(default=None, max_length=500)
    mark_suspicious: bool = False


class ManualPlateIn(M):
    plate: str = Field(min_length=1, max_length=24)


class SettingsIn(M):
    camera_url: Optional[str] = Field(default=None, max_length=500)
    dedupe_seconds: Optional[int] = None
    retain_events_days: Optional[int] = None
    retain_images_days: Optional[int] = None
    idle_minutes: Optional[int] = None
    sound_alerts: Optional[bool] = None
    report_time: Optional[str] = None
    entry_direction: Optional[Literal["up", "down"]] = None
    line_position: Optional[float] = None
    timezone: Optional[str] = Field(default=None, max_length=64)
    guards_can_correct: Optional[bool] = None
    theme: Optional[Literal["light", "dark"]] = None
    smtp_host: Optional[str] = Field(default=None, max_length=200)
    smtp_port: Optional[int] = None
    smtp_user: Optional[str] = Field(default=None, max_length=200)
    smtp_pass: Optional[str] = Field(default=None, max_length=200)
    smtp_from: Optional[str] = Field(default=None, max_length=200)
    report_recipients: Optional[str] = Field(default=None, max_length=1000)


class VideoPathIn(M):
    path: str = Field(min_length=1, max_length=500)


class UserIn(M):
    username: str = Field(min_length=1, max_length=40)
    password: str = Field(min_length=1, max_length=256)
    role: Literal["Admin", "Guard"]


class UserPatchIn(M):
    email: Optional[str] = Field(default=None, max_length=120)
    enabled: Optional[bool] = None
    new_password: Optional[str] = Field(default=None, max_length=256)
    role: Optional[Literal["Admin", "Guard"]] = None


EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+'-]{1,64}@[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)*\.[A-Za-z]{2,24}$")


def _clean_email(v: str) -> str:
    v = (v or "").strip().lower()
    if len(v) > 120 or not EMAIL_RE.match(v):
        raise HTTPException(400, "Please enter a valid e-mail address")
    return v


class InviteIn(M):
    name: str = Field(min_length=2, max_length=80)
    email: str = Field(min_length=5, max_length=120)
    role: Literal["Admin", "Guard"]


class TokenIn(M):
    token: str = Field(min_length=10, max_length=200)


class ActivateIn(M):
    token: str = Field(min_length=10, max_length=200)
    password: str = Field(min_length=1, max_length=256)
    confirm_email: str = Field(min_length=3, max_length=120)


class ForgotIn(M):
    email: str = Field(min_length=3, max_length=120)


class ResetIn(M):
    token: str = Field(min_length=10, max_length=200)
    password: str = Field(min_length=1, max_length=256)


class UserPatchIn(M):
    email: Optional[str] = Field(default=None, max_length=120)
    enabled: Optional[bool] = None
    new_password: Optional[str] = Field(default=None, max_length=256)
    role: Optional[Literal["Admin", "Guard"]] = None


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------
def _tz() -> str:
    return database.get_setting("timezone", timeutil.DEFAULT_TZ)


def _fmt_dur(ms):
    if not ms:
        return ""
    m = max(0, int(ms / 60000))
    return f"{m // 60:02d}h {m % 60:02d}m"


def _safe_path(rel: str) -> Optional[str]:
    """Absolute path of a file inside the data folder, or None if the stored path points anywhere else."""
    if not rel:
        return None
    p = os.path.abspath(os.path.join(DATA_DIR, rel))
    base = os.path.abspath(DATA_DIR)
    return p if os.path.commonpath([p, base]) == base else None


def _delete_files(rel_paths):
    n = 0
    for rel in rel_paths:
        p = _safe_path(rel)
        if p and os.path.isfile(p):
            try:
                os.remove(p)
                n += 1
            except OSError:
                pass
    return n


def _strip_private(item: dict, user) -> dict:
    """Guards see what they need for the gate; the contact number is for administrators only (data privacy 6.3)."""
    if user["role"] != "Admin":
        item = dict(item)
        item.pop("contact", None)
        item.pop("phone", None)
        if "vehicles" in item:
            item["vehicles"] = [{k: v for k, v in x.items() if k != "phone"} for x in item["vehicles"]]
    return item


def _clean_cell(v):
    """CSV/spreadsheet safety: a cell that starts with = + - @ would be run as a formula by Excel."""
    s = "" if v is None else str(v)
    return "'" + s if s[:1] in ("=", "+", "-", "@", "\t", "\r") else s


STATUS_LABEL = {"MATCHED": "Matched", "UNKNOWN": "Unknown", "UNCLEAR": "Unreadable"}
DIR_LABEL = {"ENTRY": "Entry", "EXIT": "Exit", None: "Unknown direction"}


def activity_report(period: str, value: str, include_test: bool = True) -> dict:
    """Daily or monthly activity report (FR-28..30)."""
    tzname = _tz()
    if period == "day":
        if not timeutil.parse_date(value):
            raise HTTPException(400, "Choose a valid day (YYYY-MM-DD)")
        start, end = timeutil.day_range_ms(value, tzname)
    else:
        if not timeutil.parse_month(value):
            raise HTTPException(400, "Choose a valid month (YYYY-MM)")
        start, end = timeutil.month_range_ms(value, tzname)
    rows, _ = database.query_events(start=start, end=end, source=("" if include_test else "camera"), limit=50000)
    rows.sort(key=lambda e: (e["ts"], e["id"]))
    out = []
    for e in rows:
        out.append({"id": e["id"], "ts": e["ts"], "date": timeutil.fmt_date(e["ts"], tzname), "time": timeutil.fmt_time(e["ts"], tzname),
                    "plate": e["plate"] if e["plate"] != "-" else "", "owner": e["owner"] or "", "employee_id": e["employee_id"] or "",
                    "department": e["department"] or "", "vehicle_type": e["vehicle_type"] or "", "direction": e["direction"],
                    "status": e["status"], "stay": _fmt_dur(e["stay_ms"]), "alert_status": (e["alert_status"] or "").lower(),
                    "corrected": bool(e["corrected"]), "decision": e["decision"] or "", "source": e["source"]})
    totals = database.day_summary(start, end, include_test)
    return {"period": period, "value": value, "timezone": str(tzname), "start": start, "end": end,
            "totals": totals, "rows": out, "generated_at": database.now_ms(), "includes_test_events": include_test}


def report_csv(rep: dict) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(["Date", "Time", "Plate", "Owner", "Employee ID", "Department", "Vehicle type", "Event", "Recognition result",
                "Stay inside", "Alert status", "Corrected by staff", "Guard decision", "Source"])
    for r in rep["rows"]:
        w.writerow([_clean_cell(x) for x in (r["date"], r["time"], r["plate"] or "(unreadable)", r["owner"] or "Not registered",
                                             r["employee_id"], r["department"], r["vehicle_type"], DIR_LABEL.get(r["direction"], ""),
                                             STATUS_LABEL.get(r["status"], r["status"]), r["stay"], r["alert_status"],
                                             "yes" if r["corrected"] else "", r["decision"].title(),
                                             "test video" if r["source"] == "test_video" else "camera")])
    t = rep["totals"]
    w.writerow([])
    w.writerow(["Totals", f"events {t['total']}", f"entries {t['entries']}", f"exits {t['exits']}", f"matched {t['matched']}",
                f"unknown {t['unknown']}", f"unreadable {t['unclear']}", f"unique vehicles {t['unique_vehicles']}"])
    return "\ufeff" + buf.getvalue()                      # BOM so Excel shows non-English names correctly


def _ensure_sample_video() -> str:
    """Bundled sample clip if present; otherwise generate the same synthetic
    SAU-5341 clip into the data folder (fresh clones have no binary sample,
    so the demo/bootstrap must not depend on a file that is not in Git)."""
    sample = os.path.join(BASE_DIR, "samples", "gate_test.mp4")
    if os.path.isfile(sample):
        return sample
    os.makedirs(FALLBACK_DIR, exist_ok=True)
    for name, fourcc in (("gate_test.mp4", "mp4v"), ("gate_test.avi", "MJPG")):
        path = os.path.join(FALLBACK_DIR, name)
        if os.path.isfile(path) and os.path.getsize(path) > 0:
            return path
        writer = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*fourcc), 20, (640, 360))
        if not writer.isOpened():
            writer.release(); continue
        for i in range(200):                     # 10 seconds at 20 fps
            frame = np.full((360, 640, 3), 90, np.uint8)
            cv2.rectangle(frame, (0, 250), (640, 360), (60, 60, 60), -1)      # road
            cv2.line(frame, (0, 180), (640, 180), (0, 200, 255), 3)           # gate line
            y = 40 + i                                # car drives down across the line
            cv2.rectangle(frame, (245, y), (395, y + 110), (160, 60, 60), -1)
            cv2.rectangle(frame, (270, y + 18), (370, y + 52), (200, 200, 200), -1)
            cv2.rectangle(frame, (282, y + 72), (358, y + 96), (255, 255, 255), -1)
            cv2.putText(frame, "SAU-5341", (286, y + 90), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 0, 0), 2)
            writer.write(frame)
        writer.release()
        if os.path.isfile(path) and os.path.getsize(path) > 0:
            return path
    return ""


def bootstrap_demo() -> str:
    """Quick demo mode (UGV_BOOTSTRAP_DEMO=1, used by the Kaggle/Colab notebook): on an EMPTY system load the fictional
    demo records and point the test video at the bundled sample clip. Never touches a system that already has data."""
    try:
        if database.list_faculty(limit=1) or database.get_setting("fallback_video") or database.get_setting("camera_url"):
            return "skipped (the system already has data or a camera)"
        nf, nv = database.load_demo()
        sample = _ensure_sample_video()
        if sample:
            database.set_settings({"fallback_video": sample})
        return f"loaded {nf} demo owners / {nv} vehicles; test video {'set' if sample else 'not found'}"
    except Exception as e:
        return f"failed ({e})"


def reconfigure_camera():
    s = database.get_settings()
    camera_obj.configure(s.get("camera_url", ""), s.get("fallback_video", ""))
    camera_obj.start()


# ---------------------------------------------------------------------------
# WebSocket (live updates for the guard screen)
# ---------------------------------------------------------------------------
class WSManager:
    def __init__(self):
        self.conns: set = set()

    async def connect(self, ws: WebSocket):
        await ws.accept()
        self.conns.add(ws)

    def disconnect(self, ws: WebSocket):
        self.conns.discard(ws)

    async def broadcast(self, data: dict):
        dead = []
        for ws in list(self.conns):
            try:
                await ws.send_json(data)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.conns.discard(ws)


ws_manager = WSManager()
_main_loop = None


def broadcast_ws(data: dict):
    if _main_loop is not None:
        try:
            asyncio.run_coroutine_threadsafe(ws_manager.broadcast(data), _main_loop)
        except Exception:
            pass


@app.websocket("/ws/events")
async def ws_events(ws: WebSocket):
    s = auth.get_session(ws.cookies.get(COOKIE_NAME) or "")
    if not s or s["must_change"]:
        await ws.close(code=4401)
        return
    await ws_manager.connect(ws)
    try:
        while True:
            await ws.receive_text()
    except WebSocketDisconnect:
        pass
    except Exception:
        pass
    finally:
        ws_manager.disconnect(ws)


camera_obj.on_status_change = lambda status, detail: broadcast_ws(
    {"type": "camera_status", "status": status, "detail": detail, "source": camera_obj.source})


# ---------------------------------------------------------------------------
# detection engine (background threads)
# ---------------------------------------------------------------------------
_settings_lock = threading.Lock()
_settings_cache = {"t": 0.0, "data": {}}


def _cached_settings():
    with _settings_lock:
        if time.time() - _settings_cache["t"] > 2:
            _settings_cache["data"] = database.get_settings()
            _settings_cache["t"] = time.time()
        return _settings_cache["data"]


def _invalidate_settings():
    with _settings_lock:
        _settings_cache["t"] = 0.0


# --- picture for the browser: encoded ONCE per frame, only while somebody is watching ---
_viewers = 0
_viewers_lock = threading.Lock()
_jpeg_lock = threading.Lock()
_jpeg = {"id": 0, "data": b""}
_tracks_lock = threading.Lock()
_tracks_line_y = None
_tracks_snapshot = []
STREAM_MAX_WIDTH = 960


def _set_latest_tracks(line_y, snapshot):
    global _tracks_line_y, _tracks_snapshot
    with _tracks_lock:
        _tracks_line_y, _tracks_snapshot = line_y, snapshot


def _get_latest_tracks():
    with _tracks_lock:
        return _tracks_line_y, list(_tracks_snapshot)


def _render_jpeg():
    """Newest camera frame + gate line + the boxes the AI last published -> JPEG bytes."""
    frame = camera_obj.get_frame()
    h, w = frame.shape[:2]
    line_y, snapshot = _get_latest_tracks()
    if camera_obj.status not in ("live", "fallback"):
        snapshot = []                                   # a placeholder picture is shown as it is: no gate line, no boxes
    else:
        if line_y is None:
            line_y = int(h * float(_cached_settings().get("line_position", 0.55) or 0.55))
        cv2.line(frame, (0, line_y), (w, line_y), (255, 255, 255), 1, cv2.LINE_AA)
    for item in snapshot:
        x1, y1, x2, y2 = item["box"]
        color = {"known": COLOR_OK, "unknown": COLOR_UNKNOWN, "unclear": COLOR_UNCLEAR}.get(item["kind"], COLOR_NEUTRAL)
        cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)
        cv2.putText(frame, item["label"], (x1, max(14, y1 - 6)), cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 1, cv2.LINE_AA)
    if w > STREAM_MAX_WIDTH:
        frame = cv2.resize(frame, (STREAM_MAX_WIDTH, int(h * STREAM_MAX_WIDTH / w)), interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 70])
    return buf.tobytes() if ok else b""


def display_worker():
    """Constant-pace picture for the browser. Does nothing while nobody is watching, and never waits for
    the AI thread (a slow OCR moment cannot make the video stutter)."""
    while True:
        try:
            with _viewers_lock:
                watching = _viewers > 0
            if not watching:
                time.sleep(0.25)
                continue
            data = _render_jpeg()
            with _jpeg_lock:
                _jpeg["id"] += 1
                _jpeg["data"] = data
        except Exception as e:
            log.warning("display_worker: %s", e)
        time.sleep(0.08)           # ~12 frames/s is plenty for a gate and light on the CPU and the network


def save_event_images(event_id, ts, frame, box, plate_crop):
    """Save the vehicle picture and the plate picture of an event (FR-16, FR-25). -> (vehicle_rel, plate_rel)
    paths relative to the data folder, or ('','') if saving failed (the event itself is still recorded)."""
    try:
        day = timeutil.fmt_date(ts, _tz()).replace("-", "")
        folder = os.path.join(EVENT_IMG_DIR, day)
        os.makedirs(folder, exist_ok=True)
        h, w = frame.shape[:2]
        x1, y1, x2, y2 = [int(v) for v in box]
        mx, my = int((x2 - x1) * 0.12), int((y2 - y1) * 0.12)
        crop = frame[max(0, y1 - my):min(h, y2 + my), max(0, x1 - mx):min(w, x2 + mx)]
        if crop.size == 0:
            crop = frame
        if crop.shape[1] > 720:
            crop = cv2.resize(crop, (720, int(crop.shape[0] * 720 / crop.shape[1])), interpolation=cv2.INTER_AREA)
        v_rel, p_rel = "", ""
        ok, buf = cv2.imencode(".jpg", crop, [cv2.IMWRITE_JPEG_QUALITY, 82])
        if ok:
            v_rel = f"event_images/{day}/{event_id}_v.jpg"
            with open(os.path.join(DATA_DIR, v_rel), "wb") as f:
                f.write(buf.tobytes())
        if plate_crop is not None and getattr(plate_crop, "size", 0):
            pc = plate_crop
            if pc.shape[1] > 480:
                pc = cv2.resize(pc, (480, max(1, int(pc.shape[0] * 480 / pc.shape[1]))), interpolation=cv2.INTER_AREA)
            ok, buf = cv2.imencode(".jpg", pc, [cv2.IMWRITE_JPEG_QUALITY, 90])
            if ok:
                p_rel = f"event_images/{day}/{event_id}_p.jpg"
                with open(os.path.join(DATA_DIR, p_rel), "wb") as f:
                    f.write(buf.tobytes())
        return v_rel, p_rel
    except Exception as e:
        log.warning("Could not save the pictures of event %s: %s", event_id, e)
        return "", ""


def raise_alert(event_id, ts, atype, severity, plate, vtype, note=""):
    aid = database.add_alert(ts, atype, severity, plate, vtype, "", event_id=event_id, note=note)
    broadcast_ws({"type": "alert", "id": aid, "severity": severity, "vtype": atype})
    return aid


def handle_crossing(plate_text, vtype, conf, frame, box, plate_crop, direction, source, process_ms, last_seen, dedupe_s):
    """One vehicle crossed the gate line: decide the result, save the event with its pictures, alert if needed.
    The system NEVER approves entry by itself (SRS FR-15, FR-40): it records and alerts; the guard decides."""
    ts = database.now_ms()
    if plate_text:
        key = (plate_text, direction)               # an EXIT right after an ENTRY is a real second event
        if ts - last_seen.get(key, 0) < dedupe_s * 1000:
            return
        if len(last_seen) > 500:
            for k in list(last_seen)[:250]:
                last_seen.pop(k, None)

    veh = database.find_vehicle(plate_text) if plate_text else None
    note = ""
    if plate_text and not veh and database.find_vehicle(plate_text, active_only=False):
        note = "This plate belongs to a deactivated record, so it is not an approved vehicle."
    status = "MATCHED" if veh else ("UNKNOWN" if plate_text else "UNCLEAR")
    # Heavy/Ultra plate or OCR selected in Settings (Fouz Khan PR #2 wiring):
    # fuzzy suggestion + low-confidence warning for the guard. Suggestion only:
    # plate_text, status and owner are NEVER changed by this block. With
    # Light/Medium selected nothing below runs and behaviour is unchanged.
    heavy_on = False
    suggestion = None
    low_conf = False
    try:
        heavy_on = detector_obj.heavy_accuracy_enabled()
    except Exception:
        heavy_on = False
    if heavy_on and plate_text:
        corrected = heavy_accuracy.correct_plate_text(plate_text)
        if corrected and corrected != plate_text and not veh:
            corrected_veh = database.find_vehicle(corrected)
            if corrected_veh:
                suggestion = {"plate": corrected, "similarity": 1.0}
        if status == "UNKNOWN" and not suggestion:
            try:
                registered = [v["plate"] for v in database.list_vehicles(limit=1000)
                              if v.get("active") and (v.get("f_active") if v.get("f_active") is not None else 1)]
                suggestion = heavy_accuracy.fuzzy_suggestion(plate_text, registered)
            except Exception as e:
                log.warning("Heavy fuzzy suggestion failed (%s: %s)", type(e).__name__, str(e)[:100])
                suggestion = None
        low_conf = heavy_accuracy.is_low_confidence(conf)
        extra = []
        if suggestion:
            extra.append(f"Heavy accuracy suggestion: closest registered plate is {suggestion['plate']} "
                         f"(similarity {suggestion['similarity']:.0%}). Guard must verify the picture; "
                         "this is not an automatic match.")
        if low_conf:
            extra.append(f"Low-confidence plate read ({float(conf or 0):.0%}). Guard must verify the picture "
                         "before deciding.")
        if extra:
            note = (note + " " if note else "") + " ".join(extra)
    owner = (veh.get("full_name") or veh["owner"]) if veh else None
    anomaly = database.crossing_anomaly(plate_text, direction) if status == "MATCHED" else None   # checked BEFORE the state changes
    ev_id, stay = database.record_event(
        ts, plate_text or "-", vtype, direction, status, owner=owner, confidence=conf,
        faculty_id=veh["faculty_id"] if veh else None, vehicle_id=veh["id"] if veh else None, source=source,
        process_ms=int(process_ms), is_demo=(source == "test_video" or bool(veh and veh.get("is_demo"))))
    if plate_text:
        last_seen[(plate_text, direction)] = ts      # only after the event is really saved
    v_rel, p_rel = save_event_images(ev_id, ts, frame, box, plate_crop)
    if v_rel or p_rel:
        database.set_event_images(ev_id, v_rel, p_rel)
    if status == "UNKNOWN":
        raise_alert(ev_id, ts, "Unknown Vehicle", "r", plate_text, vtype, note)
    elif status == "UNCLEAR":
        raise_alert(ev_id, ts, "Plate Unclear", "a", "-", vtype, "The plate could not be read clearly. Please check the picture.")
    elif anomaly:
        raise_alert(ev_id, ts, "Entry/Exit Mismatch", "a", plate_text, vtype, anomaly)
    elif heavy_on and low_conf and status == "MATCHED":
        raise_alert(ev_id, ts, "Low-Confidence Plate Read", "a", plate_text, vtype, note)
    _system["db_error"] = ""
    event_msg = {"type": "event", "id": ev_id, "status": status, "direction": direction}
    if heavy_on:
        event_msg.update({"heavy_accuracy": True, "low_confidence": bool(low_conf),
                          "suggested_plate": suggestion["plate"] if suggestion else None})
    broadcast_ws(event_msg)
    ocr_engine.log.info("Event #%s saved: %s %s | %s | plate %s | confidence %.2f | %d ms | %s",
                        ev_id, direction, vtype, status, plate_text or "-", conf, process_ms, source)


# OCR budget per vehicle is managed by plate_locator.PlateCollector (default 3 runs, best crops only).
NEAR_LINE_FRAC = 0.22   # collect plate crops only once a vehicle is within this fraction of frame height from the line


def _aggregate_votes(votes):
    """Combine the reads of one vehicle: confidence-weighted vote, then character vote (ocr_engine.combine_reads)."""
    return ocr_engine.combine_reads(votes)


def ai_worker():
    """Runs continuously, as fast as the models allow. Only every PROCESS_EVERY_N_FRAMES-th camera frame is
    looked at. It never touches a placeholder picture: it only runs while the camera status is live or
    test-video, and only when a NEW frame arrived (never an old image as a new event, SRS 4.3 iv)."""
    trk = tracker_mod.CentroidTracker()
    plate_cache: dict = {}
    collectors: dict = {}
    last_seen: dict = {}
    last_frame_id = -10 ** 9
    session = None

    while True:
        try:
            settings = _cached_settings()
            every_n = max(config.PROCESS_EVERY_N_FRAMES, int(float(settings.get("detect_every_n_frames", 1) or 1)))

            if not (detector_obj.ready and camera_obj.status in ("live", "fallback")):
                time.sleep(0.2)
                continue
            fid = camera_obj.frame_id
            if fid - last_frame_id < every_n:
                time.sleep(0.01)
                continue
            last_frame_id = fid

            frame = camera_obj.get_frame()
            source = camera_obj.source
            if camera_obj.session != session:            # new source / video restarted: old positions mean nothing
                session = camera_obj.session
                trk = tracker_mod.CentroidTracker()
                plate_cache.clear()
                collectors.clear()
            h, w = frame.shape[:2]
            line_y = int(h * float(settings.get("line_position", 0.55) or 0.55))
            dedupe_s = float(settings.get("dedupe_seconds", 45) or 45)
            entry_dir = settings.get("entry_direction", "down") or "down"
            near_px = h * NEAR_LINE_FRAC

            dets = detector_obj.detect_vehicles(frame)
            tracks = trk.update(dets)
            live_ids = {t.id for t in tracks}
            for stale in list(collectors):
                if stale not in live_ids:
                    collectors.pop(stale, None)

            snapshot = []
            for t in tracks:
                if t.missed:                              # not seen in this frame: no stale box, no OCR
                    continue
                cached = plate_cache.get(t.id)
                label = (cached[0] or "unclear") if cached else f"{t.cls} {t.conf:.2f}"
                kind = cached[1] if cached else "neutral"
                snapshot.append({"box": t.box, "label": label, "kind": kind})

                if t.id not in plate_cache:
                    col = collectors.get(t.id)
                    if col is None:
                        col = collectors[t.id] = plate_locator.PlateCollector()
                        col.ocr_ms = 0.0
                    if detector_obj.ocr_ready and not col.done and abs(t.cy - line_y) < near_px:
                        crop, quality = detector_obj.extract_plate(frame, t.box)      # cheap: find + score the plate crop
                        col.offer(crop, quality)
                        best_crop = col.next_to_ocr()                                 # expensive: only a clearly better crop
                        if best_crop is not None:
                            t0 = time.perf_counter()
                            col.add_read(*detector_obj.read_plate_crop(best_crop))
                            col.ocr_ms += (time.perf_counter() - t0) * 1000

                    direction = trk.check_crossing(t, line_y, entry_dir)             # 'ENTRY' or 'EXIT' (real travel direction)
                    if direction:
                        t0 = time.perf_counter()
                        if detector_obj.ocr_ready and not col.crops:   # jumped over the line zone: use this frame
                            col.offer(*detector_obj.extract_plate(frame, t.box))
                        while True:
                            pending = col.flush_next()
                            if pending is None:
                                break
                            col.add_read(*detector_obj.read_plate_crop(pending))
                        col.ocr_ms += (time.perf_counter() - t0) * 1000
                        plate_text, conf = _aggregate_votes(col.reads)
                        ocr_engine.log.info("Final plate for vehicle #%s: %s | confidence %.2f | %d OCR run(s) | OCR time %.0f ms",
                                            t.id, plate_text or "UNCLEAR", conf, col.ocr_runs, col.ocr_ms)
                        veh = database.find_vehicle(plate_text) if plate_text else None
                        plate_cache[t.id] = (plate_text, "known" if veh else ("unknown" if plate_text else "unclear"))
                        best_plate_crop = col.crops[0][2] if col.crops else None
                        collectors.pop(t.id, None)
                        try:
                            handle_crossing(plate_text, t.cls, conf, frame, t.box, best_plate_crop, direction, source,
                                            col.ocr_ms, last_seen, dedupe_s)
                        except sqlite3.Error as e:
                            _system["db_error"] = f"The database could not save the last vehicle event: {e}"
                            log.error("Event NOT saved (database error): %s", e)
                            broadcast_ws({"type": "system_error", "message": _system["db_error"]})
            _set_latest_tracks(line_y, snapshot)

            if len(plate_cache) > 300:
                for k in list(plate_cache)[:150]:
                    plate_cache.pop(k, None)
        except Exception as e:
            log.exception("ai_worker: %s", e)
            time.sleep(0.5)
        time.sleep(0.005)


# ---------------------------------------------------------------------------
# e-mail report + maintenance
# ---------------------------------------------------------------------------
def send_report_email(settings, date_str, csv_data, recipients):
    try:
        msg = MIMEMultipart()
        msg["Subject"] = f"University Gate - Daily Vehicle Report {date_str}"
        msg["From"] = settings.get("smtp_from") or settings.get("smtp_user")
        msg["To"] = ", ".join(recipients)
        msg.attach(MIMEText(f"Attached: the vehicle gate report for {date_str}.", "plain"))
        part = MIMEApplication(csv_data.encode("utf-8"), Name=f"gate-report-{date_str}.csv")
        part["Content-Disposition"] = f'attachment; filename="gate-report-{date_str}.csv"'
        msg.attach(part)
        port = int(settings.get("smtp_port", 587) or 587)
        if port == 465:
            server = smtplib.SMTP_SSL(settings["smtp_host"], port, timeout=15)
        else:
            server = smtplib.SMTP(settings["smtp_host"], port, timeout=15)
        with server as s:
            if port != 465:
                s.starttls()
            s.login(settings["smtp_user"], settings["smtp_pass"])
            s.sendmail(msg["From"], recipients, msg.as_string())
        return True, ""
    except Exception as e:
        return False, str(e)[:200]


def generate_report(date_str, settings):
    rep = activity_report("day", date_str)
    csv_data = report_csv(rep)
    recipients = [r.strip() for r in (settings.get("report_recipients", "") or "").split(",") if r.strip()]
    sent, fail_reason = False, ""
    if not recipients:
        fail_reason = "No recipient email configured in Settings"
    elif not settings.get("smtp_host"):
        fail_reason = "SMTP not configured in Settings"
    else:
        sent, fail_reason = send_report_email(settings, date_str, csv_data, recipients)
    database.add_report(date_str, len(rep["rows"]), len(recipients), sent, fail_reason, csv_data)
    database.add_audit("system", f"Daily report for {date_str}: " + ("emailed" if sent else f"kept for download ({fail_reason})"),
                       "report", date_str)
    broadcast_ws({"type": "report"})


def maintenance_worker():
    while True:
        try:
            s = database.get_settings()
            ev_days, img_days = int(s.get("retain_events_days") or 0), int(s.get("retain_images_days") or 0)
            if ev_days > 0 or img_days > 0:
                deleted, paths = database.purge_by_retention(ev_days, img_days)
                nfiles = _delete_files(paths)
                if deleted or nfiles:
                    database.add_audit("system", f"Retention clean-up: {deleted} records and {nfiles} pictures removed",
                                       "retention", None, None, {"records_days": ev_days, "images_days": img_days})
            database.session_purge_expired()
            database.invitation_purge_old()
            tz = s.get("timezone")
            today = timeutil.today_str(tz)
            if timeutil.now_hhmm(tz) >= (s.get("report_time") or "19:00") and not database.report_exists_for_date(today):
                generate_report(today, s)
        except Exception as e:
            log.warning("maintenance_worker: %s", e)
        time.sleep(60)


# ===========================================================================
# ROUTES
# ===========================================================================
def _set_cookie(request: Request, response: Response, token: str, max_age: int = auth.SESSION_TTL_SECONDS):
    secure = request.url.scheme == "https" or request.headers.get("x-forwarded-proto", "").lower() == "https"
    response.set_cookie(COOKIE_NAME, token, httponly=True, samesite="lax", secure=secure, path="/",
                        max_age=max_age)


def _me_payload(user_row_or_session, must_change=None):
    s = database.get_settings()
    role = user_row_or_session["role"]
    return {"username": user_row_or_session["username"], "role": role,
            "must_change_password": bool(user_row_or_session.get("must_change") if must_change is None else must_change),
            "timezone": s.get("timezone"), "idle_minutes": int(float(s.get("idle_minutes") or 10)),
            "sound_alerts": s.get("sound_alerts") == "1",
            "can_correct": role == "Admin" or s.get("guards_can_correct") == "1", "version": APP_VERSION}


@app.get("/api/health")
def api_health():
    """Open (no sign-in) so a launcher or notebook can wait until the server is ready. Reveals nothing private."""
    try:
        database.get_setting("timezone")
        db = True
    except sqlite3.Error:
        db = False
    return {"ok": db, "db": db, "version": APP_VERSION}


# ---------------- auth ----------------
@app.post("/api/auth/login")
def login(body: LoginIn, request: Request, response: Response):
    wait = auth.lock_remaining(body.username)
    if wait:
        raise HTTPException(429, f"Too many wrong attempts. Try again in {wait // 60 + 1} minute(s).")
    user = database.get_user_by_username(body.username)
    if not user and "@" in body.username:
        user = database.get_user_by_email(body.username)         # signing in with the invited e-mail address
    if not user:
        auth.burn_time()
        auth.register_failure(body.username)
        raise HTTPException(401, "Wrong username or password")
    if not auth.verify_password(body.password, user["password_hash"]):
        auth.register_failure(body.username)
        database.add_audit(user["username"], "Failed sign-in (wrong password)")
        raise HTTPException(401, "Wrong username or password")
    if not user["enabled"]:
        raise HTTPException(403, "This account is disabled. Please contact an administrator.")
    if user.get("status") == "invited":                           # cannot happen with a real password; belt and braces
        raise HTTPException(401, "Wrong username or password")
    auth.register_success(body.username)
    database.touch_login(user["id"])
    database.add_audit(user["username"], "Signed in")
    ttl = auth.SESSION_REMEMBER_TTL_SECONDS if body.remember_me else auth.SESSION_TTL_SECONDS
    token = auth.create_session(user, ttl)
    _set_cookie(request, response, token, ttl)
    return _me_payload(user, must_change=bool(user["must_change_password"]))


@app.post("/api/auth/logout")
def logout(request: Request, response: Response, user=Depends(get_current_user_pending_ok)):
    auth.destroy_session(_token(request))
    database.add_audit(user["username"], "Signed out")
    response.delete_cookie(COOKIE_NAME, path="/")
    return {"ok": True}


@app.get("/api/auth/me")
def me(user=Depends(get_current_user_pending_ok)):
    return _me_payload(user)


@app.get("/api/auth/session")
def session_probe(request: Request):
    """Used by the page at start-up: always answers 200 (so a signed-out visitor does not get a red error in the
    browser console) and says whether the browser is signed in."""
    s = auth.get_session(_token(request) or "")
    if not s:
        return {"signed_in": False}
    return {"signed_in": True, **_me_payload(s)}


@app.post("/api/auth/change-password")
def change_password(body: ChangePasswordIn, request: Request, user=Depends(get_current_user_pending_ok)):
    urow = database.get_user_by_id(user["user_id"])
    if not auth.verify_password(body.current_password, urow["password_hash"]):
        raise HTTPException(400, "Current password is incorrect")
    if body.new_password == body.current_password:
        raise HTTPException(400, "The new password must be different from the current one")
    problem = auth.password_problem(body.new_password, user["username"])
    if problem:
        raise HTTPException(400, problem)
    database.set_user_password(user["user_id"], auth.hash_password(body.new_password), must_change=False)
    auth.destroy_user_sessions(user["user_id"], keep_token=_token(request))     # other browsers must sign in again
    database.add_audit(user["username"], "Changed their password", "user", user["user_id"])
    return {"ok": True}


# ---------------- invitation, activation, forgot password, Google ----------------
def _client_ip(request: Request) -> str:
    return request.client.host if request.client else "?"


def _base_url(request: Request) -> str:
    return config.PUBLIC_URL or str(request.base_url).rstrip("/")


def _issue_token(uid: int, purpose: str, email: str, role: str, by: str) -> str:
    token = auth.new_token()
    ttl = config.INVITE_HOURS * 3600 if purpose == "invite" else config.RESET_MINUTES * 60
    database.invitation_create(uid, purpose, auth.hash_token(token), email, role, database.now_ms() + ttl * 1000, by)
    return token


def _send_invitation(request: Request, uid: int, name: str, email: str, role: str, by: str) -> dict:
    token = _issue_token(uid, "invite", email, role, by)
    link = f"{_base_url(request)}/#/activate/{token}"
    subject, text, html_body = mailer.invite_message(name, role, link, config.INVITE_HOURS, by)
    ok, reason = mailer.send(email, subject, text, html_body)
    out = {"email_sent": ok, "email_error": reason}
    if not ok:
        out["activation_link"] = link          # the administrator can hand it over by other means
        log.warning("Invitation e-mail to %s not sent (%s)", email, reason)
    return out


@app.get("/api/auth/providers")
def auth_providers():
    """What the sign-in page may offer. Reveals no secrets."""
    return {"google": google_oauth.configured(), "email": mailer.is_configured()}


@app.post("/api/users/invite")
def api_invite_user(body: InviteIn, request: Request, user=Depends(require_admin)):
    email = _clean_email(body.email)
    if database.get_user_by_email(email):
        raise HTTPException(400, "A user with this e-mail address already exists")
    uname = database.unique_username(email.split("@")[0])
    uid = database.create_invited_user(uname, email, body.name, body.role, user["username"])
    database.add_audit(user["username"], f"Invited {email} as {body.role}", "user", uid, None, {"role": body.role, "email": email})
    res = _send_invitation(request, uid, body.name, email, body.role, user["username"])
    return {"ok": True, "id": uid, "username": uname, **res}


@app.post("/api/users/{uid}/resend-invite")
def api_resend_invite(uid: int, request: Request, user=Depends(require_admin)):
    target = database.get_user_by_id(uid)
    if not target:
        raise HTTPException(404, "User not found")
    if target.get("status") != "invited":
        raise HTTPException(400, "This person has already activated the account")
    res = _send_invitation(request, uid, target.get("full_name") or target["username"], target["email"], target["role"], user["username"])
    database.add_audit(user["username"], f"Re-sent invitation to {target['email']}", "user", uid)
    return {"ok": True, **res}


@app.post("/api/auth/invite/verify")
def api_invite_verify(body: TokenIn, request: Request):
    if auth.rate_limited("inv:" + _client_ip(request), 30, 600):
        raise HTTPException(429, "Too many attempts. Please wait a few minutes.")
    inv = _valid_token(body.token, "invite")
    return {"valid": True, "email": inv["email"], "name": inv["full_name"] or inv["username"], "role": inv["role"],
            "expires_at": inv["expires_at"]}


def _valid_token(token: str, purpose: str) -> dict:
    """One generic message for every failure (unknown, expired, used, revoked) so nothing is revealed."""
    bad = HTTPException(400, "This link is not valid any more. Ask your administrator for a new invitation." if purpose == "invite"
                        else "This reset link is not valid any more. Request a new one from the sign-in page.")
    inv = database.invitation_get(auth.hash_token(token))
    if (not inv or inv["purpose"] != purpose or inv["used_at"] or inv["revoked_at"] or inv["expires_at"] < database.now_ms()
            or not inv["enabled"]):
        raise bad
    if purpose == "invite" and inv["status"] != "invited":
        raise bad
    if purpose == "reset" and inv["status"] != "active":
        raise bad
    return inv


@app.post("/api/auth/invite/activate")
def api_invite_activate(body: ActivateIn, request: Request, response: Response):
    if auth.rate_limited("act:" + _client_ip(request), 20, 600):
        raise HTTPException(429, "Too many attempts. Please wait a few minutes.")
    inv = _valid_token(body.token, "invite")
    if body.confirm_email.strip().lower() != inv["email"].lower():
        raise HTTPException(400, "The e-mail address does not match the one that was invited")
    problem = auth.password_problem(body.password, inv["username"])
    if problem:
        raise HTTPException(400, problem)
    if body.password.lower() == inv["email"].lower():
        raise HTTPException(400, "Password must not be your e-mail address")
    if not database.invitation_consume(inv["id"]):                  # lost a race / reused link
        raise HTTPException(400, "This link is not valid any more. Ask your administrator for a new invitation.")
    database.activate_user(inv["user_id"], auth.hash_password(body.password))
    database.add_audit(inv["username"], "Activated the account from an invitation", "user", inv["user_id"])
    urow = database.get_user_by_id(inv["user_id"])
    database.touch_login(urow["id"])
    _set_cookie(request, response, auth.create_session(urow))
    return _me_payload(urow, must_change=False)


@app.post("/api/auth/forgot")
def api_forgot(body: ForgotIn, request: Request):
    """Always answers the same, whether or not the address belongs to somebody (no account enumeration)."""
    generic = {"ok": True, "message": "If this e-mail belongs to an active account, a reset link has been sent."}
    em = (body.email or "").strip().lower()
    if auth.rate_limited("fgi:" + _client_ip(request), 10, 900) or auth.rate_limited("fge:" + em, 3, 3600):
        return generic
    u = database.get_user_by_email(em) if EMAIL_RE.match(em) else None
    if u and u["enabled"] and u.get("status") == "active":
        token = _issue_token(u["id"], "reset", u["email"], u["role"], "self-service")
        link = f"{_base_url(request)}/#/reset/{token}"
        subject, text, html_body = mailer.reset_message(u.get("full_name") or u["username"], link, config.RESET_MINUTES)
        ok, reason = mailer.send(u["email"], subject, text, html_body)
        database.add_audit(u["username"], "Password reset link requested" + ("" if ok else f" (e-mail not sent: {reason})"), "user", u["id"])
    return generic


@app.post("/api/auth/reset/verify")
def api_reset_verify(body: TokenIn, request: Request):
    if auth.rate_limited("rv:" + _client_ip(request), 30, 600):
        raise HTTPException(429, "Too many attempts. Please wait a few minutes.")
    inv = _valid_token(body.token, "reset")
    return {"valid": True, "email": inv["email"]}


@app.post("/api/auth/reset")
def api_reset(body: ResetIn, request: Request, response: Response):
    if auth.rate_limited("rs:" + _client_ip(request), 20, 600):
        raise HTTPException(429, "Too many attempts. Please wait a few minutes.")
    inv = _valid_token(body.token, "reset")
    problem = auth.password_problem(body.password, inv["username"])
    if problem:
        raise HTTPException(400, problem)
    if not database.invitation_consume(inv["id"]):
        raise HTTPException(400, "This reset link is not valid any more. Request a new one from the sign-in page.")
    database.set_user_password(inv["user_id"], auth.hash_password(body.password), must_change=False)
    auth.destroy_user_sessions(inv["user_id"])
    auth.reset_lock(inv["username"])
    database.add_audit(inv["username"], "Chose a new password from a reset link", "user", inv["user_id"])
    urow = database.get_user_by_id(inv["user_id"])
    database.touch_login(urow["id"])
    _set_cookie(request, response, auth.create_session(urow))
    return _me_payload(urow, must_change=False)


OAUTH_COOKIE = "ugv_oauth"


def _google_fail(code: str, email: str = "", why: str = ""):
    database.add_audit("google", f"Google sign-in refused ({why or code})", "auth", None, None, {"email": email} if email else None)
    r = RedirectResponse(f"/#/login/{code}", status_code=302)
    r.delete_cookie(OAUTH_COOKIE, path="/")
    return r


@app.get("/api/auth/google/start")
def google_start(request: Request):
    try:
        url, state = google_oauth.start(_base_url(request))
    except google_oauth.GoogleAuthError:
        return RedirectResponse("/#/login/google_off", status_code=302)
    r = RedirectResponse(url, status_code=302)
    secure = request.url.scheme == "https" or request.headers.get("x-forwarded-proto", "").lower() == "https"
    r.set_cookie(OAUTH_COOKIE, state, max_age=google_oauth.STATE_TTL, httponly=True, samesite="lax", secure=secure, path="/")
    return r


@app.get("/api/auth/google/callback")
def google_callback(request: Request, code: str = "", state: str = "", error: str = ""):
    if error:
        return _google_fail("google_cancelled", why=f"Google returned: {error[:40]}")
    cookie = request.cookies.get(OAUTH_COOKIE, "")
    info = google_oauth.take_state(state)
    if not info or not cookie or not secrets.compare_digest(cookie, state) or not code:
        return _google_fail("google_state", why="state check failed")
    try:
        ident = google_oauth.identity_from_code(code, info, _base_url(request))
    except google_oauth.GoogleAuthError as e:
        return _google_fail("google_unverified" if e.code == "unverified" else "google_failed", why=f"{e.code}: {e}")
    email = ident["email"]
    user = database.get_user_by_email(email)
    if not user:
        return _google_fail("google_not_invited", email, "e-mail was never invited")
    if not user["enabled"]:
        return _google_fail("google_disabled", email, "account disabled")
    if user.get("status") != "active":
        return _google_fail("google_activate_first", email, "invitation not yet activated")
    if user.get("google_sub") and user["google_sub"] != ident["sub"]:
        return _google_fail("google_mismatch", email, "Google account id differs from the linked one")
    if not user.get("google_sub"):
        if database.get_user_by_google_sub(ident["sub"]):                         # one Google identity <-> one account
            return _google_fail("google_mismatch", email, "Google account already linked to another user")
        database.set_user_google_sub(user["id"], ident["sub"])
        database.add_audit(user["username"], "Linked their Google account", "user", user["id"])
    database.touch_login(user["id"])
    database.add_audit(user["username"], "Signed in with Google", "user", user["id"])
    redirect = RedirectResponse("/#/", status_code=302)
    _set_cookie(request, redirect, auth.create_session(user))                      # role comes from OUR database only
    redirect.delete_cookie(OAUTH_COOKIE, path="/")
    return redirect


# ---------------- owners (faculty) ----------------
def _vehicle_fields(v: VehicleIn) -> dict:
    plate = plates.normalize(v.plate)
    if not plate:
        raise HTTPException(400, f"'{v.plate}' is not a valid plate. {plates.PLATE_HINT}")
    if v.province and v.province not in plates.PROVINCES:
        raise HTTPException(400, "Choose a province from the list (or leave it empty)")
    return {"plate": plate, "type": v.type, "make_model": v.make_model, "color": v.color, "province": v.province}


def _faculty_fields(b) -> dict:
    return {"full_name": b.full_name, "employee_id": b.employee_id.upper(), "department": b.department,
            "designation": b.designation, "contact": b.contact}


@app.get("/api/faculty")
def api_list_faculty(q: str = "", active: Optional[bool] = None, limit: int = 300, offset: int = 0, user=Depends(get_current_user)):
    rows = database.list_faculty(q, active, min(max(limit, 1), 1000), max(offset, 0))
    return [_strip_private(r, user) for r in rows]


@app.get("/api/faculty/{fid}")
def api_get_faculty(fid: int, user=Depends(get_current_user)):
    f = database.get_faculty(fid)
    if not f:
        raise HTTPException(404, "Owner record not found")
    return _strip_private(f, user)


@app.post("/api/faculty")
def api_add_faculty(body: FacultyIn, user=Depends(require_admin)):
    if not body.vehicles:
        raise HTTPException(400, "Add at least one vehicle plate for this owner")
    vlist = [_vehicle_fields(v) for v in body.vehicles]
    if len({v["plate"] for v in vlist}) != len(vlist):
        raise HTTPException(400, "The same plate is listed twice")
    fid = database.create_faculty(_faculty_fields(body), vlist)
    database.add_audit(user["username"], f"Added owner {body.full_name} with {len(vlist)} vehicle(s)", "faculty", fid,
                       None, {"employee_id": body.employee_id.upper(), "plates": [v["plate"] for v in vlist]})
    return {"ok": True, "id": fid}


@app.put("/api/faculty/{fid}")
def api_update_faculty(fid: int, body: FacultyUpdateIn, user=Depends(require_admin)):
    old = database.get_faculty(fid)
    if not old:
        raise HTTPException(404, "Owner record not found")
    new = _faculty_fields(body)
    database.update_faculty(fid, new)
    changed_old = {k: old[k] for k in new if old.get(k) != new[k]}
    database.add_audit(user["username"], f"Edited owner {new['full_name']}", "faculty", fid, changed_old,
                       {k: new[k] for k in changed_old})
    return {"ok": True}


@app.post("/api/faculty/{fid}/active")
def api_faculty_active(fid: int, body: ActiveIn, user=Depends(require_admin)):
    f = database.get_faculty(fid)
    if not f:
        raise HTTPException(404, "Owner record not found")
    database.set_faculty_active(fid, body.active)
    database.add_audit(user["username"], f"{'Activated' if body.active else 'Deactivated'} owner {f['full_name']}", "faculty", fid,
                       {"active": bool(f["active"])}, {"active": body.active})
    return {"ok": True}


@app.delete("/api/faculty/{fid}")
def api_delete_faculty(fid: int, user=Depends(require_admin)):
    f = database.get_faculty(fid)
    if not f:
        raise HTTPException(404, "Owner record not found")
    photo, gone = database.delete_faculty(fid)
    if photo:
        _delete_files(["photos/" + photo])
    database.add_audit(user["username"], f"Deleted owner {f['full_name']} and {len(gone)} vehicle(s)", "faculty", fid,
                       {"employee_id": f["employee_id"], "plates": gone}, None)
    return {"ok": True}


@app.post("/api/faculty/{fid}/vehicles")
def api_add_faculty_vehicle(fid: int, body: VehicleIn, user=Depends(require_admin)):
    v = _vehicle_fields(body)
    vid = database.add_vehicle_to_faculty(fid, v)
    database.add_audit(user["username"], f"Added vehicle {v['plate']}", "vehicle", vid, None, v)
    return {"ok": True, "id": vid}


@app.put("/api/vehicles/{vid}")
def api_update_vehicle(vid: int, body: VehicleIn, user=Depends(require_admin)):
    old = database.get_vehicle(vid)
    if not old:
        raise HTTPException(404, "Vehicle not found")
    v = _vehicle_fields(body)
    database.update_vehicle(vid, v)
    changed = {k: old[k] for k in v if old.get(k) != v[k]}
    database.add_audit(user["username"], f"Edited vehicle {v['plate']}", "vehicle", vid, changed, {k: v[k] for k in changed})
    return {"ok": True}


@app.post("/api/vehicles/{vid}/active")
def api_vehicle_active(vid: int, body: ActiveIn, user=Depends(require_admin)):
    v = database.get_vehicle(vid)
    if not v:
        raise HTTPException(404, "Vehicle not found")
    database.set_vehicle_active(vid, body.active)
    database.add_audit(user["username"], f"{'Activated' if body.active else 'Deactivated'} vehicle {v['plate']}", "vehicle", vid,
                       {"active": bool(v["active"])}, {"active": body.active})
    return {"ok": True}


@app.delete("/api/vehicles/{vid}")
def api_delete_vehicle(vid: int, user=Depends(require_admin)):
    v = database.get_vehicle(vid)
    if not v:
        raise HTTPException(404, "Vehicle not found")
    database.delete_vehicle(vid)
    database.add_audit(user["username"], f"Deleted vehicle {v['plate']}", "vehicle", vid, {"plate": v["plate"]}, None)
    return {"ok": True}


@app.get("/api/vehicles")
def api_list_vehicles(q: str = "", user=Depends(get_current_user)):
    return [_strip_private(v, user) for v in database.list_vehicles(q)]


@app.get("/api/vehicles/plate/{plate}")
def api_vehicle_detail(plate: str, user=Depends(get_current_user)):
    p = plates.normalize(plate) or plate.upper()
    veh = database.find_vehicle(p, active_only=False)
    fac = database.get_faculty(veh["faculty_id"]) if veh and veh.get("faculty_id") else None
    return {"plate": p, "vehicle": _strip_private(veh, user) if veh else None,
            "faculty": _strip_private(fac, user) if fac else None, "state": database.get_state(p),
            "events": database.events_for_plate(p, 15), "alerts": database.alerts_for_plate(p)}


# ---------------- owner photo (optional, FR-21) ----------------
@app.post("/api/faculty/{fid}/photo")
async def api_upload_photo(fid: int, file: UploadFile, user=Depends(require_admin)):
    f = database.get_faculty(fid)
    if not f:
        raise HTTPException(404, "Owner record not found")
    data = await file.read(2 * 1024 * 1024 + 1)
    if len(data) > 2 * 1024 * 1024:
        raise HTTPException(400, "The photo is larger than 2 MB")
    img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        raise HTTPException(400, "That file is not a picture (use JPG, PNG or WebP)")
    h, w = img.shape[:2]
    s = 400.0 / max(h, w)
    if s < 1:
        img = cv2.resize(img, (int(w * s), int(h * s)), interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 85])         # re-encoded: strips hidden data from the upload
    name = f"{fid}_{secrets.token_hex(4)}.jpg"
    os.makedirs(PHOTO_DIR, exist_ok=True)
    with open(os.path.join(PHOTO_DIR, name), "wb") as fh:
        fh.write(buf.tobytes())
    old = database.set_faculty_photo(fid, name)
    if old:
        _delete_files(["photos/" + old])
    database.add_audit(user["username"], f"Set photo of {f['full_name']}", "faculty", fid)
    return {"ok": True}


@app.delete("/api/faculty/{fid}/photo")
def api_delete_photo(fid: int, user=Depends(require_admin)):
    f = database.get_faculty(fid)
    if not f:
        raise HTTPException(404, "Owner record not found")
    old = database.set_faculty_photo(fid, "")
    if old:
        _delete_files(["photos/" + old])
    database.add_audit(user["username"], f"Removed photo of {f['full_name']}", "faculty", fid)
    return {"ok": True}


@app.get("/api/faculty/{fid}/photo")
def api_get_photo(fid: int, user=Depends(get_current_user)):
    f = database.get_faculty(fid)
    path = _safe_path("photos/" + f["photo"]) if f and f["photo"] else None
    if not path or not os.path.isfile(path):
        raise HTTPException(404, "No photo")
    return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=3600"})


# ---------------- search (FR-26, FR-27) ----------------
@app.get("/api/search")
def api_search(q: str = "", by: Literal["all", "plate", "name", "employee", "department"] = "all", user=Depends(get_current_user)):
    if len(q.strip()) < 1:
        return []
    return [_strip_private(r, user) for r in database.search_faculty(q, by)]


# ---------------- events ----------------
def _event_out(e: dict) -> dict:
    e = dict(e)
    e["has_image"] = bool(e.get("image_path"))
    e["has_plate_image"] = bool(e.get("plate_image_path"))
    e.pop("image_path", None)
    e.pop("plate_image_path", None)
    return e


@app.get("/api/events")
def api_events(start: Optional[int] = None, end: Optional[int] = None, plate: str = "", owner: str = "", type: str = "",
               direction: str = "", status: str = "", source: str = "", limit: int = 100, offset: int = 0,
               user=Depends(get_current_user)):
    if type and type not in database.VEHICLE_TYPES:
        raise HTTPException(400, "Unknown vehicle type")
    if direction and direction not in ("ENTRY", "EXIT"):
        raise HTTPException(400, "Unknown direction")
    if status and status not in ("MATCHED", "UNKNOWN", "UNCLEAR"):
        raise HTTPException(400, "Unknown result")
    if source and source not in ("camera", "test_video"):
        raise HTTPException(400, "Unknown source")
    rows, total = database.query_events(start, end, plate, owner, type, direction, status, source,
                                        min(max(limit, 1), 500), max(offset, 0))
    return {"items": [_event_out(r) for r in rows], "total": total}


@app.get("/api/events/{eid}")
def api_event_detail(eid: int, user=Depends(get_current_user)):
    e = database.get_event(eid)
    if not e:
        raise HTTPException(404, "Event not found")
    out = _event_out(e)
    out["history"] = [_event_out(x) for x in database.events_for_plate(e["plate"], 8)] if e["plate"] != "-" else []
    out["alert"] = database.get_alert(e["alert_id"]) if e.get("alert_id") else None
    out["alert_log"] = database.alert_log(e["alert_id"]) if e.get("alert_id") else []
    return out


@app.get("/api/events/{eid}/image")
def api_event_image(eid: int, kind: Literal["vehicle", "plate"] = "vehicle", user=Depends(get_current_user)):
    e = database.get_event(eid)
    rel = e.get("image_path" if kind == "vehicle" else "plate_image_path") if e else ""
    path = _safe_path(rel)
    if not path or not os.path.isfile(path):
        raise HTTPException(404, "No picture saved for this event")
    return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})


def _apply_correction(user, e: dict, new_plate_raw, new_type, note: str):
    """Shared by the event 'correct' route and the older alert 'manual-plate' route."""
    if not _can_correct(user):
        raise HTTPException(403, "Only an administrator may correct records (change this in Settings)")
    new_plate, plate_given = e["plate"], False
    if new_plate_raw is not None and new_plate_raw.strip():
        norm = plates.normalize(new_plate_raw)
        if not norm:
            raise HTTPException(400, f"'{new_plate_raw}' is not a valid plate. {plates.PLATE_HINT}")
        new_plate, plate_given = norm, True
    vtype = new_type or e["vehicle_type"]
    if new_plate == e["plate"] and vtype == e["vehicle_type"]:
        raise HTTPException(400, "Nothing to change")
    veh = database.find_vehicle(new_plate) if new_plate != "-" else None
    status = "MATCHED" if veh else ("UNKNOWN" if new_plate != "-" else "UNCLEAR")
    owner = (veh.get("full_name") or veh["owner"]) if veh else None
    old = {"plate": e["plate"], "vehicle_type": e["vehicle_type"], "status": e["status"], "owner": e["owner"]}
    database.correct_event(e["id"], new_plate, vtype, status, owner, veh["faculty_id"] if veh else None, veh["id"] if veh else None)
    new = {"plate": new_plate, "vehicle_type": vtype, "status": status, "owner": owner}
    if note:
        new["note"] = note
    # keep the review queue in step with the corrected result (UC-04 'misread plate: correct and search again')
    alert = database.get_alert(e["alert_id"]) if e.get("alert_id") else None
    if status == "MATCHED":
        if alert and alert["status"] != "CLEARED":
            msg = f"Corrected to {new_plate} by {user['username']}; registered to {owner}"
            database.update_alert(alert["id"], status="CLEARED", note=msg, plate=new_plate, username=user["username"], action=msg)
    elif status == "UNKNOWN":
        if alert:
            database.update_alert(alert["id"], status="ACTIVE" if alert["status"] == "CLEARED" else None, atype="Unknown Vehicle",
                                  severity="r", plate=new_plate, username=user["username"],
                                  action=f"Corrected to {new_plate} by {user['username']}; not registered")
        else:
            raise_alert(e["id"], e["ts"], "Unknown Vehicle", "r", new_plate, vtype, f"Corrected by {user['username']}")
    database.add_audit(user["username"], f"Corrected event #{e['id']}", "event", e["id"], old, new)
    broadcast_ws({"type": "event", "id": e["id"]})
    broadcast_ws({"type": "alert_update", "id": alert["id"] if alert else 0})
    return status, owner


@app.post("/api/events/{eid}/correct")
def api_correct_event(eid: int, body: CorrectionIn, user=Depends(get_current_user)):
    e = database.get_event(eid)
    if not e:
        raise HTTPException(404, "Event not found")
    status, owner = _apply_correction(user, e, body.plate, body.vehicle_type, body.note)
    return {"ok": True, "status": status, "owner": owner, "event": _event_out(database.get_event(eid))}


@app.post("/api/events/{eid}/decision")
def api_event_decision(eid: int, body: DecisionIn, user=Depends(get_current_user)):
    """The guard's own decision about this vehicle (FR-40). It is only a record: NPRS never opens or closes the gate."""
    e = database.get_event(eid)
    if not e:
        raise HTTPException(404, "Event not found")
    database.set_decision(eid, body.decision, body.note, user["username"])
    database.add_audit(user["username"], f"Entry decision {body.decision} for event #{eid}", "event", eid,
                       {"decision": e.get("decision")}, {"decision": body.decision, "note": body.note})
    broadcast_ws({"type": "event", "id": eid})
    return {"ok": True}


@app.get("/api/events/export/csv")
def api_export_events(start: Optional[int] = None, end: Optional[int] = None, plate: str = "", owner: str = "", type: str = "",
                      direction: str = "", status: str = "", source: str = "", user=Depends(require_admin)):
    rows, _ = database.query_events(start, end, plate, owner, type, direction, status, source, 100000, 0)
    tz = _tz()
    rows.sort(key=lambda e: (e["ts"], e["id"]))
    rep = {"rows": [{"date": timeutil.fmt_date(e["ts"], tz), "time": timeutil.fmt_time(e["ts"], tz),
                     "plate": e["plate"] if e["plate"] != "-" else "", "owner": e["owner"] or "", "employee_id": e["employee_id"] or "",
                     "department": e["department"] or "", "vehicle_type": e["vehicle_type"] or "", "direction": e["direction"],
                     "status": e["status"], "stay": _fmt_dur(e["stay_ms"]), "alert_status": (e["alert_status"] or "").lower(),
                     "corrected": bool(e["corrected"]), "decision": e["decision"] or "", "source": e["source"]} for e in rows],
           "totals": database.day_summary(start or 0, end or 4102444800000)}
    database.add_audit(user["username"], "Exported event history (CSV)", "export")
    return Response(content=report_csv(rep), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="gate-history.csv"'})


# ---------------- alerts (unknown / unreadable review queue) ----------------
@app.get("/api/alerts")
def api_alerts(status: str = "", open: bool = False, limit: int = 300, offset: int = 0, user=Depends(get_current_user)):
    if status and status not in ("ACTIVE", "INVESTIGATING", "ACKNOWLEDGED", "CLEARED"):
        raise HTTPException(400, "Unknown status")
    return database.list_alerts(status, open, min(max(limit, 1), 1000), max(offset, 0))


@app.patch("/api/alerts/{aid}")
def api_update_alert(aid: int, body: AlertUpdateIn, user=Depends(get_current_user)):
    a = database.get_alert(aid)
    if not a:
        raise HTTPException(404, "Alert not found")
    action_map = {"ACKNOWLEDGED": "Acknowledged and silenced", "INVESTIGATING": "Investigating", "CLEARED": "Cleared", "ACTIVE": "Reopened"}
    atype, severity = (("Suspicious Event", "r") if body.mark_suspicious else (None, None))
    action = "Marked suspicious" if body.mark_suspicious else action_map.get(body.status, "Note updated")
    database.update_alert(aid, status=body.status, note=body.note, atype=atype, severity=severity,
                          username=user["username"], action=action)
    database.add_audit(user["username"], f"Alert {aid}: {action}", "alert", aid, {"status": a["status"], "note": a["note"]},
                       {"status": body.status or a["status"], "note": body.note if body.note is not None else a["note"]})
    broadcast_ws({"type": "alert_update", "id": aid})
    return {"ok": True}


@app.post("/api/alerts/{aid}/manual-plate")
def api_manual_plate(aid: int, body: ManualPlateIn, user=Depends(get_current_user)):
    a = database.get_alert(aid)
    if not a:
        raise HTTPException(404, "Alert not found")
    if not a.get("event_id"):
        raise HTTPException(400, "This older alert has no event to correct")
    e = database.get_event(a["event_id"])
    if not e:
        raise HTTPException(404, "Event not found")
    status, owner = _apply_correction(user, e, body.plate, None, "")
    return {"ok": True, "matched_owner": owner if status == "MATCHED" else None}


@app.get("/api/alerts/{aid}/log")
def api_alert_log(aid: int, user=Depends(get_current_user)):
    return database.alert_log(aid)


@app.get("/api/evidence/{aid}")
def api_evidence(aid: int, user=Depends(get_current_user)):
    """Picture of an alert. New alerts use the event picture; alerts from older versions have their own file."""
    a = database.get_alert(aid)
    path = None
    if a and a.get("event_image"):
        path = _safe_path(a["event_image"])
    if (not path or not os.path.isfile(path)) and a and a.get("evidence_path"):
        path = _safe_path("evidence/" + a["evidence_path"])
    if not path or not os.path.isfile(path):
        raise HTTPException(404, "No picture for this alert")
    return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})


# ---------------- dashboard / camera ----------------
@app.get("/api/dashboard")
def api_dashboard(user=Depends(get_current_user)):
    tz = _tz()
    start, end = timeutil.day_range_ms(timeutil.today_str(tz), tz)
    summ = database.day_summary(start, end)
    inside = database.all_inside()
    recent, _ = database.query_events(limit=30)
    by_type = {t: sum(1 for v in inside if v["type"] == t) for t in database.VEHICLE_TYPES}
    return {
        "inside": inside, "inside_count": len(inside), "inside_by_type": by_type,
        "entries_today": summ["entries"], "exits_today": summ["exits"], "unknown_today": summ["unknown"],
        "unclear_today": summ["unclear"], "events_today": summ["total"],
        "open_alerts": database.list_alerts(open_only=True, limit=50), "open_alerts_count": database.count_open_alerts(),
        "recent_events": [_event_out(e) for e in recent], "latest_event": _event_out(recent[0]) if recent else None,
        "camera_status": camera_obj.status, "camera_detail": camera_obj.detail, "camera_source": camera_obj.source,
        "detector_ready": detector_obj.ready, "detector_error": detector_obj.loading_error,
        "system_error": _system["db_error"], "timezone": str(tz), "server_time": database.now_ms(),
    }


@app.get("/api/camera/status")
def api_camera_status(user=Depends(get_current_user)):
    return {"status": camera_obj.status, "detail": camera_obj.detail, "source": camera_obj.source,
            "detector_ready": detector_obj.ready, "detector_error": detector_obj.loading_error, "viewers": _viewers}


@app.get("/video_feed")
async def video_feed(request: Request, user=Depends(get_current_user)):
    async def gen():
        global _viewers
        with _viewers_lock:
            _viewers += 1
        log.info("video viewer connected (now %d)", _viewers)
        last = -1
        try:
            while True:
                if await request.is_disconnected():
                    break
                with _jpeg_lock:
                    cur, data = _jpeg["id"], _jpeg["data"]
                if cur != last and data:
                    last = cur
                    yield (b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: " + str(len(data)).encode() +
                           b"\r\n\r\n" + data + b"\r\n")
                await asyncio.sleep(0.05)
        finally:
            with _viewers_lock:
                _viewers -= 1
            log.info("video viewer left (now %d)", _viewers)
    return StreamingResponse(gen(), media_type="multipart/x-mixed-replace; boundary=frame")


@app.get("/api/snapshot")
def api_snapshot(user=Depends(get_current_user)):
    """One still picture of the gate view (used when a network does not allow the live stream)."""
    return Response(content=_render_jpeg(), media_type="image/jpeg")


# ---------------- reports (FR-28..30) ----------------
@app.get("/api/reports/activity")
def api_activity_report(period: Literal["day", "month"] = "day", value: str = "", include_test: bool = True,
                        user=Depends(get_current_user)):
    value = value or (timeutil.today_str(_tz()) if period == "day" else timeutil.today_str(_tz())[:7])
    return activity_report(period, value, include_test)


@app.get("/api/reports/activity.csv")
def api_activity_report_csv(period: Literal["day", "month"] = "day", value: str = "", include_test: bool = True,
                            user=Depends(get_current_user)):
    value = value or (timeutil.today_str(_tz()) if period == "day" else timeutil.today_str(_tz())[:7])
    rep = activity_report(period, value, include_test)
    database.add_audit(user["username"], f"Downloaded {period} report {value} (CSV)", "export")
    return Response(content=report_csv(rep), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="gate-{period}-report-{value}.csv"'})


@app.get("/api/reports")
def api_reports(user=Depends(require_admin)):
    return database.list_reports()


@app.get("/api/reports/{rid}/download")
def api_download_report(rid: int, user=Depends(require_admin)):
    date_str, csv_data = database.get_report_csv(rid)
    if csv_data is None:
        raise HTTPException(404, "Report not found")
    return Response(content=csv_data, media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="gate-report-{date_str}.csv"'})


class GenerateReportIn(M):
    date: Optional[str] = None


@app.post("/api/reports/generate")
def api_generate_report_now(body: GenerateReportIn, user=Depends(require_admin)):
    d = body.date or timeutil.today_str(_tz())
    if not timeutil.parse_date(d):
        raise HTTPException(400, "Choose a valid day (YYYY-MM-DD)")
    generate_report(d, database.get_settings())
    database.add_audit(user["username"], f"Generated report for {d} on demand", "report", d)
    return {"ok": True}


# ---------------- settings ----------------
_EMAIL_RE = re.compile(r"^[^@\s,;]+@[^@\s,;]+\.[^@\s,;]+$")


def _int_in(name, v, lo, hi):
    if v is None or not (lo <= int(v) <= hi):
        raise HTTPException(400, f"{name} must be between {lo} and {hi}")
    return str(int(v))


def _validated_settings(body: SettingsIn) -> dict:
    raw = body.model_dump(exclude_unset=True)
    out = {}
    for k, v in raw.items():
        if k == "camera_url":
            if v and not re.match(r"^(rtsp|rtsps|http|https)://\S+$", v):
                raise HTTPException(400, "The camera link must start with rtsp://, rtsps://, http:// or https://")
            out[k] = v or ""
        elif k == "dedupe_seconds":
            out[k] = _int_in("Duplicate window (seconds)", v, 5, 600)
        elif k == "retain_events_days":
            out[k] = _int_in("Keep records (days)", v, 0, 3650)
        elif k == "retain_images_days":
            out[k] = _int_in("Keep pictures (days)", v, 0, 3650)
        elif k == "idle_minutes":
            out[k] = _int_in("Auto sign-out (minutes)", v, 1, 240)
        elif k in ("sound_alerts", "guards_can_correct"):
            out[k] = "1" if v else "0"
        elif k == "report_time":
            if not re.match(r"^([01]\d|2[0-3]):[0-5]\d$", v or ""):
                raise HTTPException(400, "Report time must look like 19:00")
            out[k] = v
        elif k == "line_position":
            if v is None or not (0.1 <= float(v) <= 0.95):
                raise HTTPException(400, "Gate line position must be between 0.10 and 0.95")
            out[k] = str(round(float(v), 3))
        elif k == "timezone":
            if not timeutil.is_valid_tz(v or ""):
                raise HTTPException(400, "Unknown time zone (example: Asia/Karachi)")
            out[k] = v
        elif k == "smtp_port":
            out[k] = _int_in("SMTP port", v, 1, 65535)
        elif k == "smtp_pass":
            if v:                                   # an empty box means "keep the saved password"
                out[k] = v
        elif k == "report_recipients":
            parts = [p.strip() for p in (v or "").split(",") if p.strip()]
            for p in parts:
                if not _EMAIL_RE.match(p):
                    raise HTTPException(400, f"'{p}' is not a valid email address")
            out[k] = ",".join(parts)
        else:
            out[k] = "" if v is None else str(v)
    return out


class AiSelectionIn(BaseModel):
    vehicle: str
    plate: str
    ocr: str


def _ai_selection(body: AiSelectionIn) -> dict:
    sel = {"vehicle": body.vehicle, "plate": body.plate, "ocr": body.ocr}
    if any(t not in detector_mod.ai_models.REGISTRY[c] for c, t in sel.items()):
        raise HTTPException(400, "Unknown model selection")
    return sel


@app.get("/api/ai/models")
def api_ai_models(user=Depends(require_admin)):
    reg = detector_mod.ai_models.REGISTRY
    return {"options": {c: {t: v[0] for t, v in x.items()} for c, x in reg.items()},
            "saved": detector_obj.selection(), "active": detector_obj.active,
            "errors": detector_obj.errors, "device": detector_obj.device(),
            "available_providers": detector_mod.ai_models.providers()}


@app.get("/api/ai/status")
def api_ai_status(user=Depends(require_admin)):
    """Active ONNX execution provider per model, read back from the live sessions
    (device.py), plus what was requested and what this install offers. A GPU is
    only reported when a session really runs on a GPU provider."""
    out = device.summary()
    out["version"] = APP_VERSION
    out["active"] = detector_obj.device()
    out["errors"] = detector_obj.errors
    return out


@app.get("/api/models/status")
def api_models_status(user=Depends(require_admin)):
    return model_manager.status(deep=False)


@app.post("/api/ai/{action}")
def api_ai_action(action: str, body: AiSelectionIn, user=Depends(require_admin)):
    sel = _ai_selection(body)
    if action == "test":            # load into temporary objects; the running pipeline is untouched
        out = {}
        for cat, tier in sel.items():
            try:
                detector_obj.build(cat, tier)
                out[cat] = ""
            except Exception as e:
                out[cat] = f"{type(e).__name__}: {e}"[:300]
        return {"result": out}
    if action not in ("save", "apply"):
        raise HTTPException(404, "Unknown action")
    database.set_settings({"ai_" + c: t for c, t in sel.items()})
    return {"result": detector_obj.apply(sel) if action == "apply" else {}}


@app.get("/api/settings")
def api_get_settings(user=Depends(require_admin)):
    s = database.get_settings()
    s["smtp_pass_set"] = bool(s.get("smtp_pass"))
    for k in database.SECRET_SETTINGS:
        s.pop(k, None)
    fb = s.get("fallback_video") or ""
    s["fallback_video_set"] = bool(fb)
    s["fallback_video_name"] = os.path.basename(fb) if fb else ""
    s["max_upload_mb"] = MAX_UPLOAD_MB
    return s


@app.put("/api/settings")
def api_put_settings(body: SettingsIn, user=Depends(require_admin)):
    values = _validated_settings(body)
    if values:
        old = database.get_settings()
        database.set_settings(values)
        _invalidate_settings()
        shown = lambda d: {k: ("(changed)" if k in database.SECRET_SETTINGS else v) for k, v in d.items()}
        database.add_audit(user["username"], "Updated settings", "settings", None,
                           shown({k: old.get(k) for k in values}), shown(values))
    if "camera_url" in values:
        reconfigure_camera()
    return {"ok": True}


def _probe_video(path: str) -> bool:
    cap = cv2.VideoCapture(path)
    try:
        ok, frame = cap.read() if cap.isOpened() else (False, None)
        return bool(ok and frame is not None)
    finally:
        cap.release()


def _use_test_video(path: str, user, label: str):
    old = database.get_setting("fallback_video", "")
    database.set_settings({"fallback_video": path})
    _invalidate_settings()
    database.add_audit(user["username"], f"Test video set: {label}", "settings", None, None, {"test_video": os.path.basename(path)})
    reconfigure_camera()          # camera drops the old file first (Windows locks open files)
    if old and old != path and os.path.abspath(os.path.dirname(old)) == os.path.abspath(FALLBACK_DIR):
        for _ in range(30):       # give the camera thread a moment to release it
            try:
                os.remove(old)
                break
            except FileNotFoundError:
                break
            except OSError:
                time.sleep(0.1)


@app.post("/api/settings/fallback-video")
async def upload_fallback(file: UploadFile, user=Depends(require_admin)):
    """Upload the test video (kept for this version, removed in the next one). Streamed to disk in pieces with a size limit."""
    ext = os.path.splitext(file.filename or "")[1].lower()
    if ext not in VIDEO_EXTS:
        raise HTTPException(400, "Use a video file: " + ", ".join(sorted(VIDEO_EXTS)))
    os.makedirs(FALLBACK_DIR, exist_ok=True)
    tmp = os.path.join(FALLBACK_DIR, "upload.part")
    size, limit = 0, MAX_UPLOAD_MB * 1024 * 1024
    try:
        with open(tmp, "wb") as f:
            while True:
                chunk = await file.read(1024 * 1024)
                if not chunk:
                    break
                size += len(chunk)
                if size > limit:
                    raise HTTPException(400, f"The video is larger than {MAX_UPLOAD_MB} MB. Use a shorter clip.")
                f.write(chunk)
        if not await asyncio.to_thread(_probe_video, tmp):
            raise HTTPException(400, "That file could not be read as a video")
        final = os.path.join(FALLBACK_DIR, f"test_{int(time.time())}{ext}")
        os.replace(tmp, final)
    finally:
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass
    _use_test_video(final, user, file.filename or "upload")
    return {"ok": True}


@app.post("/api/settings/fallback-video-path")
async def set_fallback_path(body: VideoPathIn, user=Depends(require_admin)):
    """Use a video file that is already on the server (handy on Kaggle/Colab where uploads are limited)."""
    path = os.path.abspath(os.path.expanduser(body.path))
    if os.path.splitext(path)[1].lower() not in VIDEO_EXTS:
        raise HTTPException(400, "Use a video file: " + ", ".join(sorted(VIDEO_EXTS)))
    if not os.path.isfile(path):
        raise HTTPException(400, "That file does not exist on the server")
    if not await asyncio.to_thread(_probe_video, path):
        raise HTTPException(400, "That file could not be read as a video")
    _use_test_video(path, user, path)
    return {"ok": True}


@app.delete("/api/settings/fallback-video")
def delete_fallback(user=Depends(require_admin)):
    _use_test_video("", user, "removed")
    return {"ok": True}


# ---------------- users (FR-34) ----------------
USERNAME_RE = re.compile(r"^[A-Za-z0-9._-]{3,30}$")


@app.get("/api/users")
def api_list_users(user=Depends(require_admin)):
    return database.list_users()


@app.post("/api/users")
def api_add_user(body: UserIn, user=Depends(require_admin)):
    if not USERNAME_RE.match(body.username):
        raise HTTPException(400, "Username: 3-30 letters, digits, dot, dash or underscore")
    problem = auth.password_problem(body.password, body.username)
    if problem:
        raise HTTPException(400, problem)
    if database.get_user_by_username(body.username):
        raise HTTPException(400, "That username is taken")
    uid = database.create_user(body.username, auth.hash_password(body.password), body.role, must_change=True)
    database.add_audit(user["username"], f"Created user {body.username} ({body.role})", "user", uid, None, {"role": body.role})
    return {"ok": True, "id": uid}


@app.patch("/api/users/{uid}")
def api_patch_user(uid: int, body: UserPatchIn, user=Depends(require_admin)):
    target = database.get_user_by_id(uid)
    if not target:
        raise HTTPException(404, "User not found")
    is_self = uid == user["user_id"]
    if body.email is not None:
        new_email = _clean_email(body.email)
        if new_email != (target.get("email") or "").lower():
            if target.get("status") == "invited":
                raise HTTPException(400, "This invitation has not been used yet: cancel it and invite the new address instead")
            other = database.get_user_by_email(new_email)
            if other and other["id"] != uid:
                raise HTTPException(400, "Another user already has this e-mail address")
            database.set_user_email(uid, new_email)
            database.add_audit(user["username"], f"Changed the e-mail of {target['username']}", "user", uid,
                               {"email": target.get("email")}, {"email": new_email})
    if body.enabled is not None and body.enabled != bool(target["enabled"]):
        if is_self and not body.enabled:
            raise HTTPException(400, "You cannot disable your own account")
        if not body.enabled and target["role"] == "Admin" and database.count_enabled_admins(exclude_uid=uid) == 0:
            raise HTTPException(400, "There must always be at least one enabled Admin")
        database.set_user_enabled(uid, body.enabled)
        auth.destroy_user_sessions(uid)
        database.add_audit(user["username"], f"{'Enabled' if body.enabled else 'Disabled'} {target['username']}", "user", uid,
                           {"enabled": bool(target["enabled"])}, {"enabled": body.enabled})
    if body.role is not None and body.role != target["role"]:
        if target["role"] == "Admin" and database.count_enabled_admins(exclude_uid=uid) == 0:
            raise HTTPException(400, "There must always be at least one enabled Admin")
        database.set_user_role(uid, body.role)
        auth.destroy_user_sessions(uid)
        database.add_audit(user["username"], f"Changed role of {target['username']} to {body.role}", "user", uid,
                           {"role": target["role"]}, {"role": body.role})
    if body.new_password is not None:
        if target.get("status") == "invited":
            raise HTTPException(400, "This person has not activated the account yet: re-send the invitation instead")
        problem = auth.password_problem(body.new_password, target["username"])
        if problem:
            raise HTTPException(400, problem)
        database.set_user_password(uid, auth.hash_password(body.new_password), must_change=True)
        auth.destroy_user_sessions(uid)
        auth.reset_lock(target["username"])
        database.add_audit(user["username"], f"Reset password for {target['username']}", "user", uid)
    return {"ok": True}


@app.delete("/api/users/{uid}")
def api_delete_user(uid: int, user=Depends(require_admin)):
    target = database.get_user_by_id(uid)
    if not target:
        raise HTTPException(404, "User not found")
    if uid == user["user_id"]:
        raise HTTPException(400, "You cannot delete your own account")
    if target["role"] == "Admin" and database.count_enabled_admins(exclude_uid=uid) == 0:
        raise HTTPException(400, "There must always be at least one enabled Admin")
    database.delete_user(uid)
    database.add_audit(user["username"], f"Deleted user {target['username']}", "user", uid, {"role": target["role"]}, None)
    return {"ok": True}


# ---------------- audit / backup / demo ----------------
@app.get("/api/audit")
def api_audit(limit: int = 200, offset: int = 0, q: str = "", record_type: str = "", user=Depends(require_admin)):
    return database.list_audit(min(max(limit, 1), 1000), max(offset, 0), q, record_type)


@app.get("/api/backup")
def api_backup(user=Depends(require_admin)):
    payload = json.dumps({"app": "ugvs", "v": 2, "at": database.now_ms(), "data": database.export_all()})
    database.add_audit(user["username"], "Created backup", "backup")
    fname = f"gate-backup-{timeutil.today_str(_tz())}.json"
    return Response(content=payload, media_type="application/json", headers={"Content-Disposition": f'attachment; filename="{fname}"'})


@app.post("/api/restore")
async def api_restore(file: UploadFile, user=Depends(require_admin)):
    raw = await file.read(100 * 1024 * 1024 + 1)
    if len(raw) > 100 * 1024 * 1024:
        raise HTTPException(400, "The backup file is larger than 100 MB")
    try:
        payload = json.loads(raw)
        if not isinstance(payload, dict) or payload.get("app") != "ugvs" or "data" not in payload:
            raise ValueError("this is not a University Gate backup file")
        database.import_all(payload["data"], int(payload.get("v", 1)))
    except sqlite3.Error as e:
        raise HTTPException(400, f"The backup could not be restored, nothing was changed ({e})")
    except Exception as e:
        raise HTTPException(400, f"That file is not a valid gate backup ({e})")
    database.add_audit(user["username"], "Restored from backup", "backup")
    auth.clear_all_sessions()
    _invalidate_settings()
    reconfigure_camera()
    return {"ok": True}


@app.get("/api/demo")
def api_demo_status(user=Depends(require_admin)):
    return database.demo_counts()


@app.post("/api/demo/load")
def api_demo_load(user=Depends(require_admin)):
    nf, nv = database.load_demo()
    database.add_audit(user["username"], f"Loaded demo data ({nf} owners, {nv} vehicles)", "demo")
    return {"ok": True, "faculty": nf, "vehicles": nv}


@app.post("/api/demo/remove")
def api_demo_remove(user=Depends(require_admin)):
    """Dummy records must be removed before live use (FR-39, AT-14): demo owners/vehicles and all test-video events."""
    nf, nv, ne, paths, photos = database.remove_demo()
    _delete_files(paths + ["photos/" + p for p in photos])
    database.add_audit(user["username"], f"Removed demo data ({nf} owners, {nv} vehicles, {ne} test events)", "demo")
    broadcast_ws({"type": "event", "id": 0})
    return {"ok": True, "faculty": nf, "vehicles": nv, "events": ne}


# Frontend last, so it never shadows the /api, /ws or /video_feed routes above.
os.makedirs(FRONTEND_DIR, exist_ok=True)
app.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host=os.environ.get("UGV_HOST", "0.0.0.0"), port=int(os.environ.get("UGV_PORT", "8000")),
                reload=False, proxy_headers=True, forwarded_allow_ips=os.environ.get("UGV_FORWARDED_IPS", "127.0.0.1"))
