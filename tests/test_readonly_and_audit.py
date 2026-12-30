
"""Full Audit Log transparency and enforcement of the Read Only user role."""
from pathlib import Path

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from bll_scheduler import auth, audit, storage, load_generic_spring_sample

ROOT = Path(__file__).resolve().parents[1]
PASSWORD = "TestPassword123!"


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("BLL_DATA_DIR", str(tmp_path))
    for key in ("BLL_AUTH_DISABLED", "BLL_ADMIN_EMAIL", "BLL_ADMIN_PASSWORD",
                "GEMINI_API_KEY", "XAI_API_KEY", "OPENAI_API_KEY"):
        monkeypatch.delenv(key, raising=False)
    users = {}
    for role, name in (("admin", "Alice Admin"), ("scheduler", "Sam Scheduler"), ("read_only", "Riley Viewer")):
        users[role] = auth.create_user(f"{role}@example.com", name, PASSWORD, role)
    return tmp_path, users


def _record():
    for role, name, action, summary in (
        ("admin", "Alice Admin", "config_updated", "Admin changed season dates"),
        ("scheduler", "Sam Scheduler", "schedule_generated", "Scheduler generated a schedule"),
    ):
        audit.record_audit_event(
            "spring-2027", action=action, summary=summary,
            user_email=f"{role}@example.com", user_name=name,
            diff={"top_level": {"last_game": {"before": "2027-05-01", "after": "2027-05-08"}}},
        )


def _audit_app():
    import streamlit as st
    from bll_scheduler.ui_tabs import render_audit_tab

    render_audit_tab("spring-2027", st.session_state["auth_user"])


def _main_rows(at):
    return next(d.value for d in at.dataframe if list(d.value.columns) == ["Timestamp (CPT)", "User", "Action", "Summary"])


@pytest.mark.parametrize("role", ["admin", "scheduler", "read_only"])
def test_audit_shows_all_users_and_empty_filters_mean_all(env, role):
    _, users = env
    _record()
    audit.record_audit_event("another-season", action="config_updated", summary="Other season only")
    assert len(audit.load_audit_entries("spring-2027")) == 2

    at = AppTest.from_function(_audit_app, default_timeout=60)
    at.session_state["auth_user"] = users[role]
    at.run()
    assert not at.exception, list(at.exception)

    user_filter = at.multiselect(key="audit_filter_users")
    action_filter = at.multiselect(key="audit_filter_actions")
    assert user_filter.value == [] and action_filter.value == []
    assert user_filter.proto.placeholder == "All users"
    assert action_filter.proto.placeholder == "All actions"
    assert set(_main_rows(at)["User"]) == {"Alice Admin", "Sam Scheduler"}
    assert all("CPT" in ts for ts in _main_rows(at)["Timestamp (CPT)"])
    assert at.dataframe[0].proto.row_height == 24

    user_filter.set_value(["Alice Admin"]).run()
    assert list(_main_rows(at)["User"]) == ["Alice Admin"]

    at.multiselect(key="audit_filter_actions").set_value(["schedule_generated"]).run()
    assert len(_main_rows(at)) == 0

    at.multiselect(key="audit_filter_users").set_value([]).run()
    assert list(_main_rows(at)["User"]) == ["Sam Scheduler"]

    at.multiselect(key="audit_filter_actions").set_value([]).run()
    assert set(_main_rows(at)["User"]) == {"Alice Admin", "Sam Scheduler"}
    assert len(at.dataframe[1].value) == 2

    rollover = [b for b in at.button if b.key == "audit_rollover_btn"]
    assert bool(rollover) == (role == "admin")

    # A new user's action appears automatically without changing the filters.
    audit.record_audit_event("spring-2027", action="season_saved", summary="Saved", user_name="New Scheduler")
    at.run()
    assert not at.exception, list(at.exception)
    assert set(_main_rows(at)["User"]) == {"Alice Admin", "Sam Scheduler", "New Scheduler"}


def test_read_only_user_lifecycle(env):
    email = "board@example.com"
    created = auth.create_user(email, "Board Member", PASSWORD, "read_only")
    assert created["role"] == "read_only" and created["active"]
    assert auth.role_label(created["role"]) == "Read Only"
    assert "read_only" in auth.VALID_ROLES

    logged_in = auth.authenticate(email, PASSWORD)
    assert logged_in["role"] == "read_only"
    token = auth.create_session_token(logged_in)
    assert auth.verify_session_token(token)["role"] == "read_only"

    cfg = load_generic_spring_sample()
    storage.save_season_state("spring-2027", cfg, None, saved_by="Alice Admin")
    storage.set_active_season_id("spring-2027")

    auth.set_user_active(email, False)
    assert auth.authenticate(email, PASSWORD) is None
    assert auth.verify_session_token(token) is None

    auth.set_user_active(email, True)
    assert auth.authenticate(email, PASSWORD)["role"] == "read_only"
    auth.reset_password(email, "NewPassword456!")
    assert auth.authenticate(email, PASSWORD) is None
    assert auth.authenticate(email, "NewPassword456!")["role"] == "read_only"

    assert auth.set_user_role(email, "scheduler")["role"] == "scheduler"
    assert auth.set_user_role(email, "read_only")["role"] == "read_only"

    auth.delete_user(email)
    assert auth.get_user(email) is None
    assert auth.authenticate(email, "NewPassword456!") is None
    assert storage.get_active_season_id() == "spring-2027"
    with pytest.raises(auth.AuthError):
        auth.create_user("bad@example.com", "Bad", PASSWORD, "unknown")


def test_permission_helpers(env):
    _, users = env
    assert auth.is_read_only(users["read_only"])
    assert not auth.can_edit(users["read_only"])
    for role in ("admin", "scheduler"):
        assert not auth.is_read_only(users[role])
        assert auth.can_edit(users[role])
        assert not auth.can_edit({**users[role], "active": False})
    assert not auth.can_edit(None)
    assert not auth.can_edit({})


def _app(user):
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=120)
    at.session_state["auth_user"] = user
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    return at


def _save_schedule():
    cfg = load_generic_spring_sample()
    day = str(cfg.games_start)
    div = cfg.divisions[0]
    df = pd.DataFrame([{
        "Date": day,
        "Day": pd.Timestamp(day).day_name()[:3],
        "Time": "5:00 PM",
        "Field": div.game_fields[0],
        "League": div.code,
        "Type": "Game",
        "Home": div.teams[0],
        "Away": div.teams[1],
    }])
    storage.save_season_state("spring-2027", cfg, df, saved_by="Alice Admin")
    storage.set_active_season_id("spring-2027")
    _record()


@pytest.mark.parametrize("role", ["admin", "scheduler", "read_only"])
def test_ui_permissions_by_role(env, role):
    _, users = env
    _save_schedule()
    at = _app(users[role])
    tabs = [t.label for t in at.tabs]
    assert ("Admin" in tabs) == (role == "admin")
    for label in ("Dashboard", "Season Inputs", "Schedule Builder", "Daily Field Sheets", "About the Scheduler", "Audit Log"):
        assert label in tabs

    readonly = role == "read_only"
    for key in ("dash_generate_btn", "dash_capacity_btn", "inputs_capacity_btn",
                "season_template_archive_current_btn", "suggest_holidays_btn", "save_coach_btn",
                "autofit_calc_btn", "shared_active_btn", "shared_save_btn", "save_contacts_btn"):
        assert at.button(key=key).disabled == readonly, key

    labels = {b.label: b for b in at.button}
    assert labels["Apply Season Inputs"].disabled == readonly
    assert labels["Preview Minimal-Disruption Re-Solve"].disabled == readonly

    uploader = next(u for u in at.get("file_uploader") if u.key == "season_inputs_xlsx_uploader")
    assert uploader.proto.disabled == readonly

    for key in ("si_games_start", "shared_save_name"):
        elements = list(at.date_input) + list(at.text_input)
        assert next(e for e in elements if e.key == key).disabled == readonly, key

    notes = [i.value for i in at.info if i.value == "Read-only access: viewing active configuration"]
    assert bool(notes) == readonly
    assert any(b.label == "Sign Out" and not b.disabled for b in at.button)
    assert not at.button(key="shared_load_btn").disabled
    assert not at.text_input(key="whatif_prompt_input").disabled
    assert set(_main_rows(at)["User"]) == {"Alice Admin", "Sam Scheduler"}
    assert any(b.key == "audit_rollover_btn" for b in at.button) == (role == "admin")

    if readonly:
        assert at.button(key="dash_generate_btn").proto.help == "Read-only accounts cannot generate or modify schedules"
        assert any("Role: **Read Only**" in m.value for m in at.sidebar.markdown)
        before = (env[0] / "seasons" / "spring-2027" / "audit_log.json").read_bytes()
        at.button(key="shared_load_btn").click().run()
        assert not at.exception, [e.value for e in at.exception]
        at.button(key="cal_next_btn").click().run()
        assert not at.exception, [e.value for e in at.exception]
        assert (env[0] / "seasons" / "spring-2027" / "audit_log.json").read_bytes() == before
        downloads = at.get("download_button")
        assert len(downloads) >= 5
        assert all(not d.proto.disabled for d in downloads)
    if role == "admin":
        role_selector = next(s for s in at.selectbox if s.label == "Role")
        assert role_selector.options == ["scheduler", "Read Only", "admin"]
        table = next(d.value for d in at.dataframe if "Email" in d.value.columns and "Role" in d.value.columns and "Active" in d.value.columns)
        assert "Read Only" in list(table["Role"])
        for key in ("admin_reset_target", "admin_active_target", "admin_delete_target"):
            assert "read_only@example.com" in at.selectbox(key=key).options


def test_read_only_server_side_write_guards(env):
    path, users = env
    _save_schedule()

    def guarded_app():
        import streamlit as st
        from bll_scheduler import auth, audit, guidelines, notifications, storage

        cfg = storage.load_season_state("spring-2027")["config"]
        attempts = {
            "save": lambda: storage.save_season_state("spring-2027", cfg, None, saved_by="viewer"),
            "activate": lambda: storage.set_active_season_id("spring-2027"),
            "archive": lambda: storage.archive_season_template(cfg),
            "branding": lambda: storage.reset_league_branding(),
            "contacts": lambda: notifications.save_contacts("spring-2027", []),
            "audit": lambda: audit.record_audit_event("spring-2027", "config_updated", "blocked"),
            "rollover": lambda: audit.archive_and_reset_audit_log("spring-2027", "viewer"),
            "guidelines": lambda: guidelines.save_new_guideline_version("v-test", "content", "test", "viewer"),
            "user": lambda: auth.create_user("new@example.com", "New", "Password123!", "admin"),
            "promote": lambda: auth.set_user_role("read_only@example.com", "admin"),
        }
        results = {}
        for name, attempt in attempts.items():
            try:
                attempt()
                results[name] = "allowed"
            except PermissionError:
                results[name] = "blocked"
        st.session_state["results"] = results

    at = AppTest.from_function(guarded_app, default_timeout=60)
    at.session_state["auth_user"] = users["read_only"]
    before = storage.load_season_state("spring-2027")["metadata"]
    at.run()
    assert not at.exception, list(at.exception)
    assert set(at.session_state["results"].values()) == {"blocked"}
    assert storage.load_season_state("spring-2027")["metadata"] == before
    assert auth.get_user("read_only@example.com")["role"] == "read_only"
    assert len(audit.load_audit_log("spring-2027")) == 2


def test_read_only_cannot_open_admin_directly(env):
    _, users = env

    def direct_admin():
        import ast
        from pathlib import Path

        # Extract only the admin entry point to avoid executing the whole Streamlit page.
        import streamlit as st

        source = Path(st.session_state["root"]) / "app.py"
        tree = ast.parse(source.read_text(encoding="utf-8"))
        fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "_render_admin_tab")
        ns = {
            "st": st,
            "_current_user": lambda: st.session_state["auth_user"],
            "_render_admin_tab_content": lambda me: st.write("ADMIN CONTENT"),
        }
        exec(compile(ast.Module(body=[fn], type_ignores=[]), str(source), "exec"), ns)
        ns["_render_admin_tab"]()

    at = AppTest.from_function(direct_admin, default_timeout=60)
    at.session_state["auth_user"] = users["read_only"]
    at.session_state["root"] = str(ROOT)
    at.run()
    assert not at.exception, list(at.exception)
    assert [e.value for e in at.error] == ["Admin access required."]
    assert not any("ADMIN CONTENT" in str(m.value) for m in at.markdown)
