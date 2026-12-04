# Copyright (c) 2026 Muhammad Ahmar. See LICENSE.
"""
google_oauth.py - "Continue with Google" for University Gate (OpenID Connect, authorization-code flow).

How it stays safe
  * The browser is sent to Google with a random `state` (also kept in a short-lived HttpOnly cookie), a random
    `nonce` and a PKCE challenge. State is single-use and expires after 10 minutes.
  * The code is exchanged on the SERVER over HTTPS with the client secret (never visible to the browser). An ID token that
    arrives directly from Google's token endpoint over TLS needs no signature check (Google's documented rule), but the
    claims ARE checked here: issuer, audience (our client id), expiry, nonce, e-mail present and verified.
  * Google only proves WHO the person is. Whether they may enter, and with which role, is decided by main.py from the
    accounts an administrator invited. This module never creates a user and never touches roles.
"""
import base64
import hashlib
import json
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

import config

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
ISSUERS = ("https://accounts.google.com", "accounts.google.com")
STATE_TTL = 600

_lock = threading.Lock()
_states: dict = {}          # state -> {"nonce", "verifier", "exp"}


class GoogleAuthError(Exception):
    """code is one of: not_configured, state, exchange, token, unverified."""
    def __init__(self, code: str, message: str = ""):
        super().__init__(message or code)
        self.code = code


def configured() -> bool:
    return bool(config.GOOGLE_CLIENT_ID and config.GOOGLE_CLIENT_SECRET)


def redirect_uri(base_url: str = "") -> str:
    if config.GOOGLE_REDIRECT_URI:
        return config.GOOGLE_REDIRECT_URI
    base = config.PUBLIC_URL or (base_url or "").rstrip("/")
    return f"{base}/api/auth/google/callback"


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def start(base_url: str = ""):
    """-> (google_url, state). Raises GoogleAuthError('not_configured')."""
    if not configured():
        raise GoogleAuthError("not_configured", "Google sign-in is not configured on this server")
    state, nonce, verifier = secrets.token_urlsafe(24), secrets.token_urlsafe(24), secrets.token_urlsafe(48)
    challenge = _b64(hashlib.sha256(verifier.encode()).digest())
    now = time.time()
    with _lock:
        for k in [k for k, v in _states.items() if v["exp"] < now]:
            _states.pop(k, None)
        if len(_states) > 2000:
            _states.clear()
        _states[state] = {"nonce": nonce, "verifier": verifier, "exp": now + STATE_TTL}
    q = {"client_id": config.GOOGLE_CLIENT_ID, "redirect_uri": redirect_uri(base_url), "response_type": "code",
         "scope": "openid email profile", "state": state, "nonce": nonce, "code_challenge": challenge,
         "code_challenge_method": "S256", "prompt": "select_account", "access_type": "online"}
    return AUTH_URL + "?" + urllib.parse.urlencode(q), state


def take_state(state: str):
    """Single use: returns {"nonce","verifier"} or None."""
    if not state:
        return None
    with _lock:
        v = _states.pop(state, None)
    if not v or v["exp"] < time.time():
        return None
    return v


def exchange_code(code: str, verifier: str, base_url: str = "") -> dict:
    """Server-to-server call to Google. Returns the token response (dict)."""
    data = urllib.parse.urlencode({
        "code": code, "client_id": config.GOOGLE_CLIENT_ID, "client_secret": config.GOOGLE_CLIENT_SECRET,
        "redirect_uri": redirect_uri(base_url), "grant_type": "authorization_code", "code_verifier": verifier}).encode()
    req = urllib.request.Request(TOKEN_URL, data=data, headers={"Content-Type": "application/x-www-form-urlencoded"})
    try:
        with urllib.request.urlopen(req, timeout=12) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        raise GoogleAuthError("exchange", f"Google refused the code (HTTP {e.code})")
    except Exception as e:
        raise GoogleAuthError("exchange", f"Could not reach Google: {type(e).__name__}")


def decode_id_token(id_token: str) -> dict:
    try:
        payload = id_token.split(".")[1]
        payload += "=" * (-len(payload) % 4)
        claims = json.loads(base64.urlsafe_b64decode(payload.encode()))
        if not isinstance(claims, dict):
            raise ValueError
        return claims
    except Exception:
        raise GoogleAuthError("token", "Malformed ID token")


def validate_claims(claims: dict, nonce: str) -> dict:
    """-> {"email","sub","name"} or raises GoogleAuthError."""
    if claims.get("iss") not in ISSUERS:
        raise GoogleAuthError("token", "Wrong issuer")
    aud = claims.get("aud")
    if config.GOOGLE_CLIENT_ID not in (aud if isinstance(aud, list) else [aud]):
        raise GoogleAuthError("token", "Token was issued for another application")
    try:
        if float(claims.get("exp", 0)) < time.time() - 30:
            raise GoogleAuthError("token", "Token expired")
    except (TypeError, ValueError):
        raise GoogleAuthError("token", "Token has no expiry")
    if not nonce or not secrets.compare_digest(str(claims.get("nonce", "")), nonce):
        raise GoogleAuthError("token", "Nonce mismatch")
    email = str(claims.get("email") or "").strip().lower()
    sub = str(claims.get("sub") or "")
    if not email or not sub:
        raise GoogleAuthError("token", "Token has no e-mail address")
    if claims.get("email_verified") not in (True, "true", "True"):
        raise GoogleAuthError("unverified", "Google has not verified this e-mail address")
    return {"email": email, "sub": sub, "name": str(claims.get("name") or "")}


def identity_from_code(code: str, state_info: dict, base_url: str = "") -> dict:
    tok = exchange_code(code, state_info["verifier"], base_url)
    if not tok.get("id_token"):
        raise GoogleAuthError("token", "Google did not return an ID token")
    return validate_claims(decode_id_token(tok["id_token"]), state_info["nonce"])
