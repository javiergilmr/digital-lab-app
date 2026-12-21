# app/services/supabase_auth.py
# Talks directly to the Supabase authentication API (GoTrue) using only the standard library.

import base64
import hashlib
import json
import os
import secrets
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from dotenv import load_dotenv

from services.i18n import tr

# The .env file lives at the repository root (sales-data-cleaner/.env)
load_dotenv(Path(__file__).resolve().parents[2] / ".env")

SUPABASE_URL = os.getenv("SUPABASE_URL", "").rstrip("/")
SUPABASE_KEY = os.getenv("SUPABASE_PUBLISHABLE_KEY", "")

if not SUPABASE_URL or not SUPABASE_KEY:
    raise RuntimeError("SUPABASE_URL or SUPABASE_PUBLISHABLE_KEY is missing from the .env file")

USER_CACHE_SECONDS = 60
SETTINGS_CACHE_SECONDS = 300

# English texts; they are translated when shown (see services/i18n.py)
ERROR_MESSAGES = {
    "invalid_credentials": "Incorrect email or password.",
    "email_not_confirmed": "Confirm your email before signing in. Check your inbox.",
    "user_already_exists": "An account with that email already exists. Sign in.",
    "email_exists": "An account with that email already exists. Sign in.",
    "weak_password": "The password is too weak. Use at least 6 characters.",
    "same_password": "The new password must be different from the previous one.",
    "email_address_invalid": "That email is not valid.",
    "validation_failed": "Check that the email and password are valid.",
    "signup_disabled": "Account sign-up is disabled.",
    "over_email_send_rate_limit": "Too many emails were sent. Wait a few minutes and try again.",
    "over_request_rate_limit": "Too many attempts. Wait a few minutes and try again.",
    "flow_state_not_found": "The link was already used or has expired. Request a new one.",
    "flow_state_expired": "The link was already used or has expired. Request a new one.",
    "bad_code_verifier": "We could not complete the sign-in in this browser.",
    "network": "Could not connect to Supabase. Check your connection and try again.",
}


class AuthError(Exception):
    def __init__(self, code="", detail="", status=0):
        self.code = code
        self.detail = detail
        self.status = status
        super().__init__(f"{status} {code} {detail}")

    @property
    def message(self):
        return tr(ERROR_MESSAGES.get(self.code, "The operation could not be completed. Try again."))


def _call(method, path, body=None, token=None, query=None, api="auth", content_type=None, binary=False):
    """api="auth" is Supabase Auth, "rest" the data API and "storage" the files.
    body can be a dict (sent as JSON) or bytes with its content_type; binary=True returns bytes."""
    url = f"{SUPABASE_URL}/{api}/v1{path}"
    if query:
        url += "?" + urlencode(query)

    headers = {"apikey": SUPABASE_KEY, "Content-Type": content_type or "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"

    if isinstance(body, bytes):
        data = body
    else:
        data = json.dumps(body).encode() if body is not None else None

    try:
        with urlopen(Request(url, data=data, headers=headers, method=method), timeout=20) as res:
            raw = res.read()
            if binary:
                return raw
            return json.loads(raw) if raw else {}
    except HTTPError as e:
        try:
            info = json.loads(e.read() or b"{}")
        except ValueError:
            info = {}
        if not isinstance(info, dict):
            info = {}
        code = info.get("error_code") or info.get("error") or info.get("code") or ""
        detail = info.get("msg") or info.get("error_description") or info.get("message") or ""
        raise AuthError(code, detail, e.code) from None
    except URLError:
        raise AuthError("network") from None


def rest_call(method, path, body=None, token=None, query=None):
    """Calls the data API as the token's user: RLS policies apply on their behalf."""
    return _call(method, path, body, token, query, api="rest")


def storage_upload(bucket, path, data, content_type, token):
    """Uploads a file to Supabase Storage as the token's user (the bucket policies apply)."""
    _call("POST", f"/object/{bucket}/{path}", data, token, api="storage", content_type=content_type)


def storage_download(bucket, path, token) -> bytes:
    return _call("GET", f"/object/authenticated/{bucket}/{path}", token=token, api="storage", binary=True)


def storage_list(bucket, prefix, token):
    """Files inside a bucket folder (only those the policies allow to see)."""
    return _call("POST", f"/object/list/{bucket}", {"prefix": prefix, "limit": 1000, "offset": 0}, token, api="storage")


def storage_remove(bucket, paths, token):
    _call("DELETE", f"/object/{bucket}", {"prefixes": paths}, token, api="storage")


# =========================
# PKCE: Google and email links come back with ?code=, which is exchanged using this verifier
# =========================

def new_pkce_pair():
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return verifier, challenge


def _pkce(challenge):
    return {"code_challenge": challenge, "code_challenge_method": "s256"}


# =========================
# OPERATIONS
# =========================

def sign_in(email, password):
    return _call("POST", "/token", {"email": email, "password": password}, query={"grant_type": "password"})


def sign_up(email, password, redirect_to, challenge):
    return _call("POST", "/signup", {"email": email, "password": password, **_pkce(challenge)},
                 query={"redirect_to": redirect_to})


def send_password_reset(email, redirect_to, challenge):
    _call("POST", "/recover", {"email": email, **_pkce(challenge)}, query={"redirect_to": redirect_to})


def exchange_code(code, verifier):
    return _call("POST", "/token", {"auth_code": code, "code_verifier": verifier}, query={"grant_type": "pkce"})


def refresh_session(refresh_token):
    return _call("POST", "/token", {"refresh_token": refresh_token}, query={"grant_type": "refresh_token"})


def update_password(access_token, password):
    _call("PUT", "/user", {"password": password}, token=access_token)
    forget_token(access_token)


def sign_out(access_token):
    forget_token(access_token)
    try:
        _call("POST", "/logout", token=access_token, query={"scope": "local"})
    except AuthError:
        pass  # The session was no longer valid: the cookies are cleared anyway


def google_authorize_url(redirect_to, challenge):
    query = {"provider": "google", "redirect_to": redirect_to, **_pkce(challenge)}
    return f"{SUPABASE_URL}/auth/v1/authorize?{urlencode(query)}"


# =========================
# SESSION VALIDATION (short cache so Supabase is not called on every request)
# =========================

_user_cache = {}


def _token_key(token):
    return hashlib.sha256(token.encode()).hexdigest()


def forget_token(access_token):
    _user_cache.pop(_token_key(access_token), None)


def get_user(access_token):
    """Returns the user who owns the token, or None if the token is not valid."""
    key = _token_key(access_token)
    cached = _user_cache.get(key)
    if cached and cached[1] > time.time():
        return cached[0]

    try:
        user = _call("GET", "/user", token=access_token)
    except AuthError:
        _user_cache.pop(key, None)
        return None

    # Expired entries are discarded so the cache does not grow without limit
    now = time.time()
    for k in [k for k, (_, until) in _user_cache.items() if until <= now]:
        del _user_cache[k]

    _user_cache[key] = (user, now + USER_CACHE_SECONDS)
    return user


_settings_cache = {"value": None, "until": 0}


def google_enabled():
    if _settings_cache["until"] < time.time():
        try:
            settings = _call("GET", "/settings")
            _settings_cache["value"] = bool(settings.get("external", {}).get("google"))
        except AuthError:
            _settings_cache["value"] = False
        _settings_cache["until"] = time.time() + SETTINGS_CACHE_SECONDS
    return _settings_cache["value"]
