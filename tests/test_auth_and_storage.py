"""
Tests for production authentication (bll_scheduler.auth) and shared persistent
season storage (bll_scheduler.storage), plus Streamlit login-gate smoke checks.

Runnable with pytest or directly via:
  python tests/test_auth_and_storage.py
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import time
from pathlib import Path

import pandas as pd

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from bll_scheduler import SeasonConfig, generate_schedule, load_generic_spring_sample
from bll_scheduler import auth, storage
from bll_scheduler.auth import AuthError
from bll_scheduler.storage import StorageError

_ENV_KEYS = ("BLL_DATA_DIR", "BLL_ADMIN_EMAIL", "BLL_ADMIN_PASSWORD", "BLL_AUTH_DISABLED")


class _TempDataDir:
    """Point BLL_DATA_DIR at a fresh temp directory and clear auth env vars."""

    def __enter__(self) -> Path:
        self._saved = {k: os.environ.get(k) for k in _ENV_KEYS}
        self._tmp = tempfile.TemporaryDirectory(prefix="bll_auth_test_")
        for k in _ENV_KEYS:
            os.environ.pop(k, None)
        os.environ["BLL_DATA_DIR"] = self._tmp.name
        return Path(self._tmp.name)

    def __exit__(self, *exc) -> None:
        for k, v in self._saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        self._tmp.cleanup()


def test_password_hashing_and_verification():
    h1 = auth.hash_password("correct horse battery")
    h2 = auth.hash_password("correct horse battery")
    assert h1["password_hash"].startswith("pbkdf2_sha256$")
    iterations = int(h1["password_hash"].split("$")[1])
    assert iterations >= 200_000, iterations
    assert len(bytes.fromhex(h1["salt"])) == 16
    assert h1["salt"] != h2["salt"], "each hash must use a fresh random salt"
    assert h1["password_hash"] != h2["password_hash"]
    assert "correct horse battery" not in json.dumps(h1)
    assert auth.verify_password("correct horse battery", h1["salt"], h1["password_hash"])
    assert not auth.verify_password("wrong password", h1["salt"], h1["password_hash"])
    assert not auth.verify_password("correct horse battery", h1["salt"], "garbage")
    try:
        auth.hash_password("x", iterations=1000)
        raise AssertionError("iterations below 200,000 must be rejected")
    except ValueError:
        pass


def test_bootstrap_admin_from_env_and_authenticate():
    with _TempDataDir() as d:
        assert auth.ensure_bootstrap_admin() is None, "no env vars -> no bootstrap"
        assert not (d / "users.json").exists()
        assert not auth.users_exist()

        os.environ["BLL_ADMIN_EMAIL"] = "  Cody.Admin@Example.COM "
        os.environ["BLL_ADMIN_PASSWORD"] = "AdminPass123"
        created = auth.ensure_bootstrap_admin()
        assert created and created["email"] == "cody.admin@example.com"
        assert created["role"] == "admin" and created["active"] is True
        assert (d / "users.json").exists()

        # Second call must not overwrite or duplicate
        os.environ["BLL_ADMIN_PASSWORD"] = "DifferentPass456"
        assert auth.ensure_bootstrap_admin() is None
        assert len(auth.list_users()) == 1

        raw = json.loads((d / "users.json").read_text())
        rec = raw["users"][0]
        for key in ("email", "name", "role", "password_hash", "salt", "active", "created_at", "last_login_at"):
            assert key in rec, key
        assert "AdminPass123" not in json.dumps(raw)

        user = auth.authenticate("CODY.ADMIN@example.com", "AdminPass123")
        assert user and user["role"] == "admin"
        assert user["last_login_at"]
        assert "password_hash" not in user and "salt" not in user
        assert auth.authenticate("cody.admin@example.com", "DifferentPass456") is None
        assert auth.authenticate("nobody@example.com", "AdminPass123") is None


def test_wrong_password_and_inactive_user_rejected():
    with _TempDataDir():
        auth.create_user("sched1@example.com", "Scheduler One", "SchedPass123", "scheduler")
        assert auth.authenticate("sched1@example.com", "SchedPass123")["role"] == "scheduler"
        assert auth.authenticate("sched1@example.com", "schedpass123") is None
        assert auth.authenticate("sched1@example.com", "") is None

        auth.set_user_active("sched1@example.com", False)
        assert auth.authenticate("sched1@example.com", "SchedPass123") is None, "inactive users must be rejected"
        auth.set_user_active("SCHED1@example.com", True)
        assert auth.authenticate("sched1@example.com", "SchedPass123") is not None


def test_user_crud_and_password_reset():
    with _TempDataDir():
        auth.create_user("admin@example.com", "Admin", "AdminPass123", "admin")
        u = auth.create_user("User.Two@Example.com", "User Two", "UserPass123")
        assert u["email"] == "user.two@example.com" and u["role"] == "scheduler"

        for bad in (
            lambda: auth.create_user("user.two@example.com", "Dup", "UserPass123"),
            lambda: auth.create_user("not-an-email", "Bad", "UserPass123"),
            lambda: auth.create_user("short@example.com", "Short", "abc"),
            lambda: auth.create_user("role@example.com", "Role", "UserPass123", "superuser"),
        ):
            try:
                bad()
                raise AssertionError("expected AuthError")
            except AuthError:
                pass

        emails = [x["email"] for x in auth.list_users()]
        assert emails == ["admin@example.com", "user.two@example.com"]
        assert all("password_hash" not in x for x in auth.list_users())

        auth.reset_password("user.two@example.com", "NewUserPass789")
        assert auth.authenticate("user.two@example.com", "UserPass123") is None
        assert auth.authenticate("user.two@example.com", "NewUserPass789") is not None

        auth.set_user_role("user.two@example.com", "admin")
        assert auth.get_user("user.two@example.com")["role"] == "admin"
        auth.set_user_role("user.two@example.com", "scheduler")

        auth.delete_user("user.two@example.com")
        assert auth.get_user("user.two@example.com") is None
        assert [x["email"] for x in auth.list_users()] == ["admin@example.com"]


def test_last_active_admin_protection():
    with _TempDataDir():
        auth.create_user("admin@example.com", "Admin", "AdminPass123", "admin")
        auth.create_user("sched@example.com", "Sched", "SchedPass123", "scheduler")

        for op in (
            lambda: auth.delete_user("admin@example.com"),
            lambda: auth.set_user_active("admin@example.com", False),
            lambda: auth.set_user_role("admin@example.com", "scheduler"),
        ):
            try:
                op()
                raise AssertionError("last active admin must be protected")
            except AuthError:
                pass
        assert auth.get_user("admin@example.com")["active"] is True

        # Non-admin removal is fine
        auth.delete_user("sched@example.com")

        # With a second active admin, the first can be removed
        auth.create_user("admin2@example.com", "Admin Two", "AdminPass456", "admin")
        auth.set_user_active("admin@example.com", False)
        # admin2 is now the only active admin; inactive admin@ can be deleted
        auth.delete_user("admin@example.com")
        try:
            auth.delete_user("admin2@example.com")
            raise AssertionError("last active admin must be protected")
        except AuthError:
            pass
        assert [x["email"] for x in auth.list_users()] == ["admin2@example.com"]


def test_first_run_initial_admin_only_once():
    with _TempDataDir():
        a = auth.create_initial_admin("first@example.com", "First Admin", "FirstPass123")
        assert a["role"] == "admin"
        try:
            auth.create_initial_admin("second@example.com", "Second", "SecondPass123")
            raise AssertionError("initial admin setup must only work once")
        except AuthError:
            pass


def test_shared_season_save_load_round_trip_with_backups():
    with _TempDataDir() as d:
        cfg: SeasonConfig = load_generic_spring_sample()
        res = generate_schedule(cfg, stage_time_limit_sec=30.0, polish_time_limit_sec=2.0)
        df = res.schedule_df
        assert not df.empty

        sid = storage.slugify_season_id(cfg.season_label)
        assert storage.get_active_season_id() is None
        meta = storage.save_season_state(sid, cfg, df, saved_by="admin@example.com", note="initial publish")
        assert meta["version"] == 1 and meta["saved_by"] == "admin@example.com"
        for fname in ("config.json", "schedule.csv", "metadata.json"):
            assert (d / "seasons" / sid / fname).exists(), fname

        storage.set_active_season_id(sid)
        assert storage.get_active_season_id() == sid

        loaded = storage.load_season_state(sid)
        assert isinstance(loaded["config"], SeasonConfig)
        assert loaded["config"].to_dict() == cfg.to_dict()
        ldf = loaded["schedule_df"]
        assert list(ldf.columns) == list(df.columns)
        assert len(ldf) == len(df)
        pd.testing.assert_frame_equal(
            ldf.reset_index(drop=True).astype({"Date": str}),
            df.reset_index(drop=True).astype({"Date": str}),
            check_dtype=False,
        )
        assert ldf.attrs.get("flex_rules_activated") == df.attrs.get("flex_rules_activated")
        assert loaded["metadata"]["note"] == "initial publish"

        # Rainout update overwrites and keeps a versioned backup of the prior snapshot
        changed = df.iloc[:-1].copy()
        changed.attrs.update(df.attrs)
        meta2 = storage.save_season_state(sid, cfg, changed, saved_by="sched@example.com", note="rainout update")
        assert meta2["version"] == 2 and meta2["previous_backup"] == "v001"
        assert storage.list_season_backups(sid) == ["v001"]
        assert len(storage.load_season_state(sid)["schedule_df"]) == len(df) - 1
        backup = storage.load_season_state(sid, "v001")
        assert len(backup["schedule_df"]) == len(df) and backup["metadata"]["note"] == "initial publish"

        listed = storage.list_saved_seasons()
        assert [s["season_id"] for s in listed] == [sid]
        assert listed[0]["backups"] == 1

        # Config-only save (no schedule yet) round-trips to an empty schedule
        storage.save_season_state("inputs-only", cfg, None, saved_by="admin@example.com")
        assert storage.load_season_state("inputs-only")["schedule_df"].empty

        for bad in ("../escape", "a/b", ""):
            try:
                storage.load_season_state(bad)
                raise AssertionError(f"unsafe season id {bad!r} must be rejected")
            except StorageError:
                pass

        storage.set_active_season_id(None)
        assert storage.get_active_season_id() is None


def test_streamlit_login_gate_and_authenticated_view():
    """Auth enabled -> login screen (no tabs); after sign-in -> dashboard + Admin tab for admins."""
    from streamlit.testing.v1 import AppTest

    with _TempDataDir():
        # First run with no users: setup form
        at = AppTest.from_file(str(REPO_ROOT / "app.py"), default_timeout=30)
        at.run()
        assert not at.exception, at.exception
        assert len(at.tabs) == 0, "no tabs should render before sign-in"
        assert any("Create Initial Admin Account" in (b.label or "") for b in at.button), [b.label for b in at.button]

        auth.create_user("admin@example.com", "Admin", "AdminPass123", "admin")
        auth.create_user("sched@example.com", "Sched", "SchedPass123", "scheduler")

        at = AppTest.from_file(str(REPO_ROOT / "app.py"), default_timeout=30)
        at.run()
        assert not at.exception, at.exception
        assert len(at.tabs) == 0
        assert any("Sign In" in (b.label or "") for b in at.button)

        # Wrong password stays on the login screen
        at.text_input[0].input("admin@example.com")
        at.text_input[1].input("nope-nope")
        at.button[0].click().run()
        assert not at.exception, at.exception
        assert len(at.tabs) == 0 and len(at.error) >= 1

        # Correct admin login -> tabs including Admin
        at.text_input[0].input("admin@example.com")
        at.text_input[1].input("AdminPass123")
        at.button[0].click().run()
        assert not at.exception, at.exception
        labels = [t.label for t in at.tabs]
        assert "Dashboard" in labels and "Season Inputs" in labels and "Admin" in labels, labels

        # Scheduler login -> no Admin tab
        at2 = AppTest.from_file(str(REPO_ROOT / "app.py"), default_timeout=30)
        at2.run()
        at2.text_input[0].input("sched@example.com")
        at2.text_input[1].input("SchedPass123")
        at2.button[0].click().run()
        assert not at2.exception, at2.exception
        labels2 = [t.label for t in at2.tabs]
        assert "Dashboard" in labels2 and "Admin" not in labels2, labels2


if __name__ == "__main__":
    tests = [
        test_password_hashing_and_verification,
        test_bootstrap_admin_from_env_and_authenticate,
        test_wrong_password_and_inactive_user_rejected,
        test_user_crud_and_password_reset,
        test_last_active_admin_protection,
        test_first_run_initial_admin_only_once,
        test_shared_season_save_load_round_trip_with_backups,
        test_streamlit_login_gate_and_authenticated_view,
    ]
    for fn in tests:
        t0 = time.perf_counter()
        fn()
        print(f"PASS {fn.__name__} ({time.perf_counter() - t0:.2f}s)")
    print(f"ALL {len(tests)} AUTH & STORAGE TESTS PASSED")
