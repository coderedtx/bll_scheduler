"""Signed login cookies and low-memory solver worker selection."""
from __future__ import annotations

import os
import time
from pathlib import Path

import pytest

from bll_scheduler import auth
from bll_scheduler.solver import _default_num_workers

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("BLL_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("BLL_SESSION_SECRET", raising=False)
    auth.create_user("coach@example.com", "Coach", "password123", "scheduler")
    return tmp_path


def test_session_token_round_trip(data_dir):
    user = auth.authenticate("coach@example.com", "password123")
    token = auth.create_session_token(user)
    restored = auth.verify_session_token(token)
    assert restored is not None
    assert restored["email"] == "coach@example.com"
    secret = data_dir / ".session_secret"
    assert secret.exists()
    assert secret.stat().st_mode & 0o777 == 0o600
    assert len(secret.read_bytes()) >= 32


def test_session_secret_persists_when_random_bytes_are_whitespace(data_dir, monkeypatch):
    monkeypatch.setattr(auth.secrets, "token_bytes", lambda n: b" " * n)
    monkeypatch.setattr(auth.secrets, "token_hex", lambda n: (b" " * n).hex())
    user = auth.get_user("coach@example.com")
    token = auth.create_session_token(user)
    first = (data_dir / ".session_secret").read_bytes()
    assert auth.verify_session_token(token) is not None
    assert (data_dir / ".session_secret").read_bytes() == first


def test_session_token_expires(data_dir, monkeypatch):
    user = auth.get_user("coach@example.com")
    token = auth.create_session_token(user, max_age_seconds=10)
    future = time.time() + 30
    monkeypatch.setattr(auth.time, "time", lambda: future)
    assert auth.verify_session_token(token) is None


def test_tampered_session_token_is_rejected(data_dir):
    user = auth.get_user("coach@example.com")
    token = auth.create_session_token(user)
    body, sig = token.split(".")
    flipped = ("A" if body[0] != "A" else "B") + body[1:]
    assert auth.verify_session_token(flipped + "." + sig) is None
    assert auth.verify_session_token(body + "." + sig[:-1] + ("A" if sig[-1] != "A" else "B")) is None
    assert auth.verify_session_token("not-a-token") is None


def test_password_reset_invalidates_session(data_dir):
    user = auth.get_user("coach@example.com")
    token = auth.create_session_token(user)
    assert auth.verify_session_token(token) is not None
    auth.reset_password("coach@example.com", "newpassword123")
    assert auth.verify_session_token(token) is None


def test_inactive_user_session_is_rejected(data_dir):
    auth.create_user("admin@example.com", "Admin", "password123", "admin")
    user = auth.get_user("coach@example.com")
    token = auth.create_session_token(user)
    auth.set_user_active("coach@example.com", False)
    assert auth.verify_session_token(token) is None


def test_default_num_workers_env_override(monkeypatch):
    monkeypatch.setenv("BLL_SOLVER_WORKERS", "2")
    assert _default_num_workers() == 2
    monkeypatch.setenv("BLL_SOLVER_WORKERS", "1")
    assert _default_num_workers() == 1


def test_default_num_workers_low_memory_cgroup(monkeypatch, tmp_path):
    monkeypatch.delenv("BLL_SOLVER_WORKERS", raising=False)
    monkeypatch.delenv("RENDER", raising=False)
    limit_file = tmp_path / "memory.max"
    limit_file.write_text(str(512 * 1024 * 1024))

    import bll_scheduler.solver as solver

    monkeypatch.setattr(solver, "_cgroup_memory_limit_bytes", lambda: 512 * 1024 * 1024)
    assert solver._default_num_workers() == 1
    monkeypatch.setattr(solver, "_cgroup_memory_limit_bytes", lambda: 2 * 1024 * 1024 * 1024)
    assert solver._default_num_workers() == max(1, min(2, os.cpu_count() or 4))
    monkeypatch.setattr(solver, "_cgroup_memory_limit_bytes", lambda: 4 * 1024 * 1024 * 1024)
    assert solver._default_num_workers() == max(1, min(8, os.cpu_count() or 4))

    monkeypatch.setattr(solver, "_cgroup_memory_limit_bytes", lambda: None)
    monkeypatch.setenv("RENDER", "true")
    assert solver._default_num_workers() == 1


def test_streamlit_app_smoke(tmp_path, monkeypatch):
    from streamlit.testing.v1 import AppTest

    monkeypatch.setenv("BLL_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("BLL_AUTH_DISABLED", "1")
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30)
    at.run()
    assert not at.exception, list(at.exception)
