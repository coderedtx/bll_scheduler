"""
Per-user email + password authentication and allowlist user store for the
Bellaire Little League scheduler.

Pure Python standard library only (hashlib PBKDF2-SHA256, secrets, hmac), so the
production deployment has no fragile third-party auth dependency.

Users live in ``users.json`` inside ``BLL_DATA_DIR`` (default ``./data`` locally;
set ``BLL_DATA_DIR=/data`` in production). Passwords are never stored in plain
text: each user record holds a random 16-byte salt and a PBKDF2-SHA256 hash.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import tempfile
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional

try:  # POSIX advisory file locking (Linux containers, macOS)
    import fcntl  # type: ignore
except ImportError:  # pragma: no cover - Windows fallback
    fcntl = None  # type: ignore

PBKDF2_ALGORITHM = "sha256"
PBKDF2_ITERATIONS = 240_000  # >= 200,000 required
SALT_BYTES = 16
MIN_PASSWORD_LENGTH = 8
VALID_ROLES = ("admin", "scheduler", "read_only")
ROLE_LABELS = {"admin": "admin", "scheduler": "scheduler", "read_only": "Read Only"}
READ_ONLY_MESSAGE = "Read-only accounts cannot generate or modify schedules"
USERS_FILENAME = "users.json"

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class AuthError(ValueError):
    """Raised for invalid user-management operations (bad input, duplicates, last-admin guard)."""


# ---------------------------------------------------------------------------
# Paths & environment
# ---------------------------------------------------------------------------

def get_data_dir() -> Path:
    """Return the persistent data directory (``BLL_DATA_DIR`` or ``./data``)."""
    raw = os.environ.get("BLL_DATA_DIR", "").strip()
    return Path(raw).expanduser() if raw else Path("data")


def users_file_path() -> Path:
    return get_data_dir() / USERS_FILENAME


def auth_disabled() -> bool:
    """True when ``BLL_AUTH_DISABLED=1`` (local laptop development only)."""
    return os.environ.get("BLL_AUTH_DISABLED", "").strip().lower() in {"1", "true", "yes", "on"}


def _now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def normalize_email(email: Any) -> str:
    return str(email or "").strip().lower()


def _validate_email(email: str) -> str:
    e = normalize_email(email)
    if not _EMAIL_RE.match(e):
        raise AuthError(f"Invalid email address: {email!r}")
    return e


def _validate_password(password: Any) -> str:
    p = "" if password is None else str(password)
    if len(p) < MIN_PASSWORD_LENGTH:
        raise AuthError(f"Password must be at least {MIN_PASSWORD_LENGTH} characters.")
    return p


def role_label(role: Any) -> str:
    """Human-readable role label; existing admin and scheduler labels stay unchanged."""
    r = str(role or "scheduler")
    return ROLE_LABELS.get(r, r)


def is_read_only(user: Any) -> bool:
    """True for a Read Only user."""
    if not user:
        return False
    role = user if isinstance(user, str) else user.get("role")
    return str(role or "").strip().lower() == "read_only"


def can_edit(user: Any) -> bool:
    """True only for active admins and schedulers."""
    if not user or isinstance(user, str):
        return False
    return bool(user.get("active", True)) and user.get("role") in ("admin", "scheduler")


def current_session_user() -> Dict[str, Any]:
    """Return the signed-in Streamlit user, or {} for CLI, workers, and unit tests."""
    import sys

    if "streamlit" not in sys.modules:
        return {}
    from streamlit.runtime.scriptrunner import get_script_run_ctx

    ctx = get_script_run_ctx(suppress_warning=True)
    if ctx is None:
        return {}
    import streamlit as st

    user = st.session_state.get("auth_user") or {}
    if user and not user.get("auth_disabled"):
        fresh = get_user(user.get("email", ""))
        if fresh is not None:
            return fresh
    return user


def require_edit_permission(admin_only: bool = False) -> None:
    """Server-side guard: reject shared-data changes from Read Only sessions."""
    user = current_session_user()
    if not user:
        return
    if is_read_only(user) or not can_edit(user):
        raise PermissionError("Read-only accounts cannot change or delete shared league data.")
    if admin_only and user.get("role") != "admin":
        raise PermissionError("Admin access required.")


def _validate_role(role: Any) -> str:
    r = str(role or "scheduler").strip().lower()
    if r in ("read only", "read-only"):
        r = "read_only"
    if r not in VALID_ROLES:
        raise AuthError(f"Role must be one of {VALID_ROLES}, got {role!r}.")
    return r


# ---------------------------------------------------------------------------
# Password hashing
# ---------------------------------------------------------------------------

def hash_password(password: str, salt: Optional[bytes] = None, iterations: int = PBKDF2_ITERATIONS) -> Dict[str, str]:
    """Return ``{"salt": hex, "password_hash": "pbkdf2_sha256$iters$hex"}``."""
    if iterations < 200_000:
        raise ValueError("PBKDF2 iterations must be >= 200,000")
    salt_bytes = salt if salt is not None else secrets.token_bytes(SALT_BYTES)
    dk = hashlib.pbkdf2_hmac(PBKDF2_ALGORITHM, str(password).encode("utf-8"), salt_bytes, iterations)
    return {
        "salt": salt_bytes.hex(),
        "password_hash": f"pbkdf2_{PBKDF2_ALGORITHM}${iterations}${dk.hex()}",
    }


def verify_password(password: str, salt_hex: str, stored_hash: str) -> bool:
    """Constant-time verification of a password against a stored salt + hash."""
    try:
        algo, iters_s, digest_hex = str(stored_hash).split("$", 2)
        if not algo.startswith("pbkdf2_"):
            return False
        iterations = int(iters_s)
        salt_bytes = bytes.fromhex(str(salt_hex))
        expected = bytes.fromhex(digest_hex)
    except (ValueError, TypeError):
        return False
    dk = hashlib.pbkdf2_hmac(algo[len("pbkdf2_"):], str(password or "").encode("utf-8"), salt_bytes, iterations)
    return hmac.compare_digest(dk, expected)


# A throwaway hash used to equalize timing when the email is unknown.
_DUMMY = hash_password(secrets.token_hex(8))


# ---------------------------------------------------------------------------
# Store I/O (atomic writes + file lock)
# ---------------------------------------------------------------------------

@contextmanager
def _store_lock() -> Iterator[None]:
    d = get_data_dir()
    d.mkdir(parents=True, exist_ok=True)
    lock_path = d / ".users.lock"
    with open(lock_path, "a+") as fh:
        if fcntl is not None:
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            if fcntl is not None:
                fcntl.flock(fh.fileno(), fcntl.LOCK_UN)


def _atomic_write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, sort_keys=False)
            f.flush()
            os.fsync(f.fileno())
        try:
            os.chmod(tmp, 0o600)
        except OSError:
            pass
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _read_store() -> Dict[str, Any]:
    p = users_file_path()
    if not p.exists():
        return {"version": 1, "users": []}
    with open(p, "r", encoding="utf-8") as f:
        data = json.load(f)
    if isinstance(data, list):
        data = {"version": 1, "users": data}
    data.setdefault("users", [])
    return data


def _write_store(store: Dict[str, Any]) -> None:
    _atomic_write_json(users_file_path(), store)


def _find(store: Dict[str, Any], email: str) -> Optional[Dict[str, Any]]:
    e = normalize_email(email)
    for u in store["users"]:
        if normalize_email(u.get("email")) == e:
            return u
    return None


def _public(u: Dict[str, Any]) -> Dict[str, Any]:
    """User record without secret fields (safe for UI display / session state)."""
    return {
        "email": normalize_email(u.get("email")),
        "name": u.get("name", ""),
        "role": u.get("role", "scheduler"),
        "active": bool(u.get("active", True)),
        "created_at": u.get("created_at"),
        "last_login_at": u.get("last_login_at"),
    }


def _active_admins(store: Dict[str, Any]) -> List[Dict[str, Any]]:
    return [u for u in store["users"] if u.get("role") == "admin" and bool(u.get("active", True))]


def _new_record(email: str, name: str, password: str, role: str) -> Dict[str, Any]:
    h = hash_password(password)
    return {
        "email": email,
        "name": (str(name or "").strip() or email.split("@")[0]),
        "role": role,
        "password_hash": h["password_hash"],
        "salt": h["salt"],
        "active": True,
        "created_at": _now_iso(),
        "last_login_at": None,
    }


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def users_exist() -> bool:
    """True if at least one user account exists."""
    return bool(_read_store()["users"])


def ensure_bootstrap_admin() -> Optional[Dict[str, Any]]:
    """Create the first admin from ``BLL_ADMIN_EMAIL`` + ``BLL_ADMIN_PASSWORD``.

    Only runs when ``users.json`` does not exist yet. Returns the created public
    admin record, or None if nothing was created.
    """
    if users_file_path().exists():
        return None
    email = os.environ.get("BLL_ADMIN_EMAIL", "").strip()
    password = os.environ.get("BLL_ADMIN_PASSWORD", "")
    if not email or not password:
        return None
    with _store_lock():
        if users_file_path().exists():
            return None
        e = _validate_email(email)
        p = _validate_password(password)
        rec = _new_record(e, os.environ.get("BLL_ADMIN_NAME", "").strip() or "BLL Administrator", p, "admin")
        _write_store({"version": 1, "users": [rec]})
        return _public(rec)


def create_initial_admin(email: str, name: str, password: str) -> Dict[str, Any]:
    """First-run setup: create the initial admin only if no users exist yet."""
    with _store_lock():
        store = _read_store()
        if store["users"]:
            raise AuthError("An account already exists; sign in instead.")
        e = _validate_email(email)
        p = _validate_password(password)
        rec = _new_record(e, name, p, "admin")
        store["users"].append(rec)
        _write_store(store)
        return _public(rec)


def authenticate(email: str, password: str) -> Optional[Dict[str, Any]]:
    """Return the public user record if credentials are valid and the user is active, else None."""
    e = normalize_email(email)
    with _store_lock():
        store = _read_store()
        u = _find(store, e)
        if u is None:
            verify_password(password or "", _DUMMY["salt"], _DUMMY["password_hash"])
            return None
        ok = verify_password(password or "", u.get("salt", ""), u.get("password_hash", ""))
        if not ok or not bool(u.get("active", True)):
            return None
        u["last_login_at"] = _now_iso()
        _write_store(store)
        return _public(u)


def list_users() -> List[Dict[str, Any]]:
    """All users (public fields only), sorted by email."""
    return sorted((_public(u) for u in _read_store()["users"]), key=lambda x: x["email"])


def get_user(email: str) -> Optional[Dict[str, Any]]:
    u = _find(_read_store(), email)
    return _public(u) if u else None


def create_user(email: str, name: str, password: str, role: str = "scheduler") -> Dict[str, Any]:
    require_edit_permission(admin_only=True)
    e = _validate_email(email)
    p = _validate_password(password)
    r = _validate_role(role)
    with _store_lock():
        store = _read_store()
        if _find(store, e) is not None:
            raise AuthError(f"A user with email {e} already exists.")
        rec = _new_record(e, name, p, r)
        store["users"].append(rec)
        _write_store(store)
        return _public(rec)


def set_user_active(email: str, active: bool) -> Dict[str, Any]:
    require_edit_permission(admin_only=True)
    with _store_lock():
        store = _read_store()
        u = _find(store, email)
        if u is None:
            raise AuthError(f"No user with email {normalize_email(email)}.")
        if not active and u.get("role") == "admin" and bool(u.get("active", True)):
            if len(_active_admins(store)) <= 1:
                raise AuthError("Cannot deactivate the last active admin.")
        u["active"] = bool(active)
        _write_store(store)
        return _public(u)


def reset_password(email: str, new_password: str) -> Dict[str, Any]:
    require_edit_permission(admin_only=True)
    p = _validate_password(new_password)
    with _store_lock():
        store = _read_store()
        u = _find(store, email)
        if u is None:
            raise AuthError(f"No user with email {normalize_email(email)}.")
        h = hash_password(p)
        u["password_hash"] = h["password_hash"]
        u["salt"] = h["salt"]
        _write_store(store)
        return _public(u)


def set_user_role(email: str, role: str) -> Dict[str, Any]:
    require_edit_permission(admin_only=True)
    r = _validate_role(role)
    with _store_lock():
        store = _read_store()
        u = _find(store, email)
        if u is None:
            raise AuthError(f"No user with email {normalize_email(email)}.")
        if r != "admin" and u.get("role") == "admin" and bool(u.get("active", True)):
            if len(_active_admins(store)) <= 1:
                raise AuthError("Cannot demote the last active admin.")
        u["role"] = r
        _write_store(store)
        return _public(u)


def delete_user(email: str) -> None:
    require_edit_permission(admin_only=True)
    with _store_lock():
        store = _read_store()
        u = _find(store, email)
        if u is None:
            raise AuthError(f"No user with email {normalize_email(email)}.")
        if u.get("role") == "admin" and bool(u.get("active", True)) and len(_active_admins(store)) <= 1:
            raise AuthError("Cannot delete the last active admin.")
        store["users"] = [x for x in store["users"] if x is not u]
        _write_store(store)

SESSION_COOKIE_NAME = "bll_session"
SESSION_MAX_AGE_SECONDS = 14 * 86400
SESSION_SECRET_FILENAME = ".session_secret"


def _session_secret() -> bytes:
    """Return the HMAC secret, creating a persistent one in the data directory if needed."""
    env = os.environ.get("BLL_SESSION_SECRET", "").strip()
    if env:
        return env.encode("utf-8")
    path = get_data_dir() / SESSION_SECRET_FILENAME
    try:
        existing = path.read_bytes().strip()
        if len(existing) >= 32:
            return existing
    except OSError:
        pass
    path.parent.mkdir(parents=True, exist_ok=True)
    # Hex encoding avoids losing leading or trailing bytes when the file is read and stripped.
    secret = secrets.token_hex(32).encode("ascii")
    fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        os.write(fd, secret)
    finally:
        os.close(fd)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return secret


def _password_fingerprint(password_hash: str) -> str:
    return hashlib.sha256(str(password_hash or "").encode("utf-8")).hexdigest()[:16]


def _b64e(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _b64d(text: str) -> bytes:
    pad = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + pad)


def _stored_user(email: str) -> Optional[Dict[str, Any]]:
    return _find(_read_store(), email)


def create_session_token(user_record: Dict[str, Any], max_age_seconds: int = SESSION_MAX_AGE_SECONDS) -> str:
    """Create a signed login token for an authenticated user."""
    email = normalize_email(user_record.get("email"))
    stored = _stored_user(email)
    if stored is None:
        raise AuthError("Cannot create a session for an unknown user.")
    payload = {
        "email": email,
        "exp": int(time.time()) + int(max_age_seconds),
        "pw": _password_fingerprint(stored.get("password_hash", "")),
    }
    body = _b64e(json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8"))
    sig = _b64e(hmac.new(_session_secret(), body.encode("ascii"), hashlib.sha256).digest())
    return body + "." + sig


def verify_session_token(token: str) -> Optional[Dict[str, Any]]:
    """Return the public user record if the token is valid, unexpired, and still matches the password."""
    if not token or not isinstance(token, str) or token.count(".") != 1:
        return None
    body, sig = token.split(".", 1)
    try:
        expected = _b64e(hmac.new(_session_secret(), body.encode("ascii"), hashlib.sha256).digest())
    except Exception:
        return None
    if not sig.isascii() or not hmac.compare_digest(sig, expected):
        return None
    try:
        payload = json.loads(_b64d(body).decode("utf-8"))
    except Exception:
        return None
    if not isinstance(payload, dict):
        return None
    try:
        exp = int(payload.get("exp"))
    except (TypeError, ValueError):
        return None
    if exp < int(time.time()):
        return None
    email = normalize_email(payload.get("email"))
    stored = _stored_user(email)
    if stored is None or not bool(stored.get("active", True)):
        return None
    if not str(payload.get("pw") or "").isascii() or not hmac.compare_digest(str(payload.get("pw") or ""), _password_fingerprint(stored.get("password_hash", ""))):
        return None
    return _public(stored)
