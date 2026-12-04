# Copyright (c) 2026 Muhammad Ahmar. See LICENSE.
"""
camera.py
Handles the camera connection so the rest of the app never has to care whether a frame came
from a live RTSP camera, an HTTP MJPEG/HLS link, or the local test video.

Status values (shown on the guard screen, SRS 4.3 iv - a failed camera must be visible and an old
image must never be presented as a new event):
  idle          no source configured -> a placeholder picture is served
  connecting    opening the camera
  live          real camera frames
  reconnecting  the camera stopped answering, quick retries in progress
  fallback      no camera (or camera down) and a TEST VIDEO is playing instead   <- events are tagged "test_video"
  error         camera unreachable and no test video available

The test-video option is kept for this version and will be removed in the next one.
Runs its own background thread; the FastAPI app just calls get_frame().
"""
import os
import threading
import time

import cv2
import numpy as np

import config

# RTSP over TCP is far more reliable than UDP on campus networks and over tunnels.
os.environ.setdefault("OPENCV_FFMPEG_CAPTURE_OPTIONS", "rtsp_transport;tcp")

FAST_RETRIES = 5              # quick retries before declaring the camera down
FAST_RETRY_DELAY = 1.0
RECONNECT_INTERVAL = 20.0     # how often to quietly retry the camera while the test video plays
READ_FAIL_THRESHOLD = 20      # consecutive failed frame reads before we call it a disconnect
OPEN_TIMEOUT_MS = 8000


def _placeholder(text: str, sub: str = "") -> np.ndarray:
    """Soft light picture (matches the white UI) with a centred message."""
    h, w = 360, 640
    ys = np.linspace(0, 1, h, dtype=np.float32)[:, None]
    base = np.array([246, 240, 232], np.float32)            # BGR: pale blue-white
    tint = np.array([236, 222, 206], np.float32)
    frame = (base * (1 - ys) + tint * ys)[:, None, :].repeat(w, axis=1).astype(np.uint8)
    for t, scale, y, color in ((text, 0.8, h // 2 - 6, (92, 74, 54)), (sub, 0.5, h // 2 + 28, (140, 124, 108))):
        if not t:
            continue
        (tw, _), _ = cv2.getTextSize(t, cv2.FONT_HERSHEY_SIMPLEX, scale, 2)
        cv2.putText(frame, t, (max(10, (w - tw) // 2), y), cv2.FONT_HERSHEY_SIMPLEX, scale, color, 2, cv2.LINE_AA)
    return frame


class CameraManager:
    def __init__(self):
        self._lock = threading.Lock()
        self._frame = _placeholder("No camera configured")
        self._frame_id = 0            # +1 for every real frame stored; lets the AI thread skip frames
        self.status = "idle"
        self.detail = ""
        self._primary_url = ""
        self._fallback_path = ""
        self._stop = False
        self._reconfigured = False
        self._thread = None
        self.on_status_change = None  # callback(status, detail) set by main.py to push over WebSocket

    # ---- configuration / lifecycle ----
    def configure(self, primary_url: str, fallback_path: str = ""):
        self._primary_url = (primary_url or "").strip()
        self._fallback_path = (fallback_path or "").strip()
        self._reconfigured = True  # drop whatever we're doing and re-read the new settings now

    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._stop = False
        self._thread = threading.Thread(target=self._run, daemon=True, name="camera")
        self._thread.start()

    def stop(self):
        self._stop = True
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=3)

    # ---- frames ----
    def get_frame(self) -> np.ndarray:
        with self._lock:
            return self._frame.copy()

    @property
    def frame_id(self) -> int:
        return self._frame_id

    @property
    def source(self) -> str:
        """'camera' for a real stream, 'test_video' while the test video plays (tagged on every event)."""
        return "test_video" if self.status == "fallback" else "camera"

    def _set_placeholder(self, text, sub=""):
        with self._lock:                       # a placeholder is NOT a new frame: frame_id stays, so the AI never reads it
            self._frame = _placeholder(text, sub)

    def _set_frame(self, frame):
        if frame is None or frame.size == 0:
            return
        h, w = frame.shape[:2]
        if w > config.MAX_FRAME_WIDTH:
            s = config.MAX_FRAME_WIDTH / float(w)
            frame = cv2.resize(frame, (config.MAX_FRAME_WIDTH, max(1, int(h * s))), interpolation=cv2.INTER_AREA)
        with self._lock:
            self._frame = frame
            self._frame_id += 1

    def _set_status(self, status, detail=""):
        if status != self.status or detail != self.detail:
            self.status = status
            self.detail = detail
            if self.on_status_change:
                try:
                    self.on_status_change(status, detail)
                except Exception:
                    pass

    @staticmethod
    def _open(src):
        """Open a URL or file. Network sources get open/read time-outs so a dead camera cannot hang us."""
        cap = None
        is_net = str(src).lower().startswith(("rtsp://", "rtsps://", "http://", "https://"))
        try:
            if is_net:
                try:
                    cap = cv2.VideoCapture(src, cv2.CAP_FFMPEG, [cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, OPEN_TIMEOUT_MS,
                                                                  cv2.CAP_PROP_READ_TIMEOUT_MSEC, OPEN_TIMEOUT_MS])
                except Exception:
                    cap = cv2.VideoCapture(src, cv2.CAP_FFMPEG)
            else:
                cap = cv2.VideoCapture(src)
        except Exception:
            cap = None
        return cap if cap is not None and cap.isOpened() else None

    # ---- main loop ----
    def _run(self):
        while not self._stop:
            self._reconfigured = False  # we're about to (re)read the current settings, so clear the flag
            if not self._primary_url:
                if self._fallback_path:
                    self._run_fallback(no_primary=True)
                    continue
                self._set_status("idle", "")
                self._set_placeholder("No camera configured", "Open Settings to connect the gate camera")
                time.sleep(1)
                continue

            self._set_status("connecting", self._primary_url)
            self._set_placeholder("Connecting to the camera ...")
            cap = self._open(self._primary_url)
            if cap is None:
                self._handle_primary_down()
                continue

            self._set_status("live", self._primary_url)
            fails = 0
            while not self._stop and not self._reconfigured:
                ok, frame = cap.read()
                if ok and frame is not None:
                    fails = 0
                    self._set_frame(frame)
                    continue
                fails += 1
                if fails <= FAST_RETRIES:
                    time.sleep(FAST_RETRY_DELAY)
                    continue
                if fails >= READ_FAIL_THRESHOLD:
                    cap.release()
                    self._handle_primary_down()
                    break
                time.sleep(0.2)
            else:
                cap.release()

    def _handle_primary_down(self):
        self._set_status("reconnecting", "Camera not responding, retrying")
        if self._fallback_path:
            self._run_fallback()
        else:
            self._set_status("error", "Camera unreachable and no test video is set")
            self._set_placeholder("Camera error", "The camera is unreachable. Guard check needed.")
            for _ in range(int(RECONNECT_INTERVAL)):          # wait, but react to a settings change within a second
                if self._stop or self._reconfigured:
                    return
                time.sleep(1)

    def _run_fallback(self, no_primary=False):
        cap = self._open(self._fallback_path)
        if cap is None:
            self._set_status("error", "Test video could not be opened")
            self._set_placeholder("Test video could not be opened", "Upload it again in Settings")
            for _ in range(int(RECONNECT_INTERVAL)):
                if self._stop or self._reconfigured:
                    return
                time.sleep(1)
            return

        fps = cap.get(cv2.CAP_PROP_FPS)
        fps = fps if fps and 5 <= fps <= 60 else 25.0         # play at the video's own speed, not as fast as possible
        frame_time = 1.0 / fps
        self._set_status("fallback", "No live camera set - playing the test video" if no_primary
                         else "Camera offline - playing the test video")
        last_check = time.time()
        bad_reads = 0
        while not self._stop and not self._reconfigured:
            t0 = time.time()
            ok, frame = cap.read()
            if not ok or frame is None:                       # end of the clip: start again
                bad_reads += 1
                if bad_reads >= 3:                            # unreadable file: do not spin the CPU
                    self._set_status("error", "Test video cannot be read")
                    self._set_placeholder("Test video cannot be read", "The file may be damaged")
                    break
                cap.release()
                cap = self._open(self._fallback_path)
                if cap is None:
                    break
                continue
            bad_reads = 0
            self._set_frame(frame)

            # Only worth probing for the camera coming back if one is actually configured.
            if not no_primary and time.time() - last_check >= RECONNECT_INTERVAL:
                last_check = time.time()
                probe = self._open(self._primary_url)
                if probe is not None:
                    probe.release()
                    cap.release()
                    return  # main loop will reopen the primary as 'live'
            time.sleep(max(0.005, frame_time - (time.time() - t0)))
        if cap is not None:
            cap.release()
        if self.status == "error":
            for _ in range(int(RECONNECT_INTERVAL)):
                if self._stop or self._reconfigured:
                    return
                time.sleep(1)
