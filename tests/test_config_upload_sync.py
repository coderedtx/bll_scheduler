"""Uploading a season configuration applies it, confirms it, and repopulates Season Inputs."""
import datetime
import io
from pathlib import Path

import openpyxl
import pytest
from streamlit.testing.v1 import AppTest

from bll_scheduler import audit
from bll_scheduler.config import (
    CoachAssignment,
    export_config_to_csv_bytes,
    export_to_workbook,
    load_from_workbook,
)
from bll_scheduler.config_upload_report import enabled_soft_flex_count, upload_warnings

ROOT = Path(__file__).resolve().parents[1]
SPRING = ROOT / "inputs" / "Bellaire_Little_League_Spring_2027_Configuration.xlsx"
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


@pytest.fixture
def at(tmp_path, monkeypatch):
    monkeypatch.setenv("BLL_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("BLL_AUTH_DISABLED", "1")
    app = AppTest.from_function(_season_app, default_timeout=120).run()
    _ok(app)
    return app


def _season_app():
    import app
    app._init_state()
    app._render_season_inputs_tab()


def _ok(at):
    assert not at.exception, [e.value for e in at.exception]


def _upload(at, path=SPRING, content=None, name=None):
    content = path.read_bytes() if content is None else content
    name = name or path.name
    mime = "text/csv" if name.endswith(".csv") else XLSX
    next(u for u in at.file_uploader if u.key == "season_inputs_xlsx_uploader").set_value((name, content, mime))
    at.run()
    _ok(at)
    return at


def _apply(at):
    next(b for b in at.button if b.label == "Apply Season Inputs").click().run()
    _ok(at)
    assert not at.error, [e.value for e in at.error]


def _frame(at, key):
    return next(d.value for d in at.dataframe if d.key == _k(at, key))


def _k(at, key):
    generation = at.session_state["_season_config_generation"] if "_season_config_generation" in at.session_state else 0
    return f"{key}__cfg{generation}" if generation else key


def _touch(at, code):
    return next(w for w in at.number_input if (w.key or "").startswith(f"si_required_max_touches_{code}_"))


def _cards(at):
    return [m.value for m in at.markdown if 'class="bll-upload-confirm"' in str(m.value)]


def test_reset_clears_prefixed_explicit_and_discovered_keys(monkeypatch):
    import app

    state = {
        "si_practice_start": 1,
        "si_future_field": 2,
        "si_required_max_touches_TX_3": 3,
        "season_inputs_divs_editor": {"edited_rows": {0: {}}},
        "season_inputs_teams_editor": {},
        "season_inputs_holidays_editor": {},
        "season_inputs_fields_editor": {},
        "season_inputs_scrimmages_editor": {},
        "season_inputs_special_events_editor": {},
        "season_inputs_date_window_rules_editor": {},
        "season_inputs_soft_flex_editor": {},
        "rice_day_enabled": True,
        "autofit_anchor_date_start": 1,
        "autofit_result": {},
        "new_coach_name_input": "Coach",
        "new_coach_teams_input": ["A", "B"],
        "capacity_report_inputs": {},
    }
    keep = {
        "season_inputs_xlsx_uploader": "file",
        "season_config": "config",
        "auth_user": {"email": "a@example.com"},
        "shared_save_name": "saved",
        "season_template_choice": "blank_csv",
    }
    fake = {**state, **keep}
    monkeypatch.setattr(app.st, "session_state", fake)
    removed = app._reset_season_input_widgets()
    assert set(removed) == set(state)
    assert fake == keep

    exact, prefixes = app._season_input_discovered_keys()
    assert "new_coach_teams_input" in exact
    assert "season_inputs_holidays_editor" in exact
    assert "si_required_max_touches_" in prefixes

    def future_tab():
        import streamlit as st
        st.text_input("Future", key="future_custom_input")
        for i in range(2):
            st.text_input("Future dynamic", key=f"future_dynamic_{i}")

    monkeypatch.setattr(app, "_render_season_inputs_tab", future_tab)
    fake.update({"future_custom_input": "old", "future_dynamic_0": "old"})
    app._reset_season_input_widgets()
    assert "future_custom_input" not in fake
    assert "future_dynamic_0" not in fake


def test_upload_repopulates_fields_confirms_and_audits(at):
    expected = load_from_workbook(SPRING)
    assert at.date_input(key=_k(at, "si_practice_start")).value != expected.practice_start

    # Leave unsaved manual edits and pending coach input before uploading.
    at.date_input(key=_k(at, "si_practice_start")).set_value(datetime.date(2026, 8, 1))
    at.text_input(key=_k(at, "si_season_label")).set_value("Unsaved edit")
    _touch(at, "TX").set_value(5)
    at.checkbox(key=_k(at, "rice_day_enabled")).set_value(not expected.rice_day.enabled)
    at.text_input(key=_k(at, "new_coach_name_input")).set_value("Pending Coach")
    at.run()

    _upload(at)
    assert at.session_state["season_config"].to_dict() == expected.to_dict()
    assert at.session_state["config_source"] == f"Uploaded: {SPRING.name}"

    for key in ("practice_start", "practice_only_end", "games_start", "last_game", "last_practice"):
        assert at.date_input(key=_k(at, f"si_{key}")).value == getattr(expected, key)
    assert at.date_input(key=_k(at, "autofit_anchor_date_start")).value == expected.practice_start
    assert at.text_input(key=_k(at, "si_season_label")).value == expected.season_label
    assert at.checkbox(key=_k(at, "si_optional_enable_ordered_flex_rules")).value == expected.flex.enabled
    assert at.checkbox(key=_k(at, "rice_day_enabled")).value == expected.rice_day.enabled
    assert at.text_input(key=_k(at, "new_coach_name_input")).value == ""

    divs = _frame(at, "season_inputs_divs_editor").set_index("Code")
    assert int(divs.loc["AL", "Target Games"]) == 16
    tee = [d.code for d in expected.divisions if "Tee Ball" in d.name or "T-Ball" in d.name]
    assert len(tee) == 2
    assert all(int(divs.loc[code, "Target Games"]) == 10 for code in tee)
    assert _touch(at, "TX").value == 3
    rookie = next(d.code for d in expected.divisions if "Rookie" in d.name)
    assert _touch(at, rookie).value == 2

    holidays = _frame(at, "season_inputs_holidays_editor")
    spring = holidays[
        (holidays["Start Date"].astype(str).str[:10] == "2027-03-05")
        & (holidays["End Date"].astype(str).str[:10] == "2027-03-14")
    ]
    assert len(spring) == 1
    assert str(spring.iloc[0]["Start Date"])[:10] == "2027-03-05"
    assert str(spring.iloc[0]["End Date"])[:10] == "2027-03-14"
    assert len(_frame(at, "season_inputs_teams_editor")) == sum(len(d.teams) for d in expected.divisions)

    cards = _cards(at)
    assert len(cards) == 1
    info = at.session_state["_season_upload_confirmation"]
    for value in (
        SPRING.name, expected.season_label,
        f"{len(expected.divisions)} divisions",
        f"{sum(len(d.teams) for d in expected.divisions)} teams",
        f"{enabled_soft_flex_count(expected)} Soft &amp; Flex rules on",
        info["uploaded_at"], "Season Type", "Playoffs Start",
    ):
        assert value in cards[0]
    assert "CPT" in info["uploaded_at"]
    assert len(at.toast) == 1

    from bll_scheduler import storage
    entries = audit.load_audit_entries(storage.slugify_season_id(expected.season_label))
    uploaded = [e for e in entries if e["action"] == "workbook_uploaded"]
    applied = [e for e in entries if e["action"] == "config_updated"]
    assert len(uploaded) == 1
    assert uploaded[0]["diff"]["filename"] == SPRING.name
    assert len(applied) == 1
    assert applied[0]["diff"]["changed"] is True

    # The confirmation remains after later reruns; the toast is shown only once.
    at.run()
    _ok(at)
    assert len(_cards(at)) == 1
    assert len(at.toast) == 0


@pytest.mark.parametrize("fmt", ["template", "xlsx", "csv"])
def test_apply_without_edits_does_not_overwrite_upload(at, fmt):
    expected = load_from_workbook(SPRING)
    if fmt == "template":
        _upload(at)
    elif fmt == "xlsx":
        _upload(at, content=export_to_workbook(expected), name="exported.xlsx")
    else:
        _upload(at, content=export_config_to_csv_bytes(expected), name="exported.csv")
    before = at.session_state["season_config"].to_dict()
    _apply(at)
    assert at.session_state["season_config"].to_dict() == before
    _apply(at)
    assert at.session_state["season_config"].to_dict() == before
    assert at.session_state["config_source"].startswith("Uploaded:")


def test_manual_edit_after_upload_preserves_other_uploaded_settings(at):
    expected = load_from_workbook(SPRING)
    _upload(at)
    at.text_input(key=_k(at, "si_season_label")).set_value("Spring 2027 revised")
    _touch(at, "TX").set_value(4)
    at.run()
    _apply(at)
    updated = at.session_state["season_config"]
    assert updated.season_label == "Spring 2027 revised"
    assert updated.division_map()["TX"].max_touches_per_week == 4
    assert updated.spring_break_start == expected.spring_break_start
    assert updated.spring_break_end == expected.spring_break_end
    assert updated.blackouts == expected.blackouts
    for d in expected.divisions:
        new = updated.division_map()[d.code]
        assert new.practice_times == d.practice_times
        assert new.games_start == d.games_start
        assert new.last_game == d.last_game
        assert new.target_games == d.target_games
    assert at.session_state["config_source"] == "Edited in UI"
    assert len(_cards(at)) == 1

    # Uploading a different configuration replaces the manual edits and coach field.
    other = load_from_workbook(SPRING)
    other.season_label = "Another season"
    other.coach_assignments = [CoachAssignment(coach_name="Coach A", teams=list(other.divisions[0].teams[:2]))]
    _upload(at, content=export_to_workbook(other), name="other.xlsx")
    assert at.text_input(key=_k(at, "si_season_label")).value == "Another season"
    assert _touch(at, "TX").value == 3
    assert any("Coach A" in str(m.value) for m in at.markdown)


def test_failed_upload_keeps_current_config_and_fields(at):
    _upload(at)
    before = at.session_state["season_config"].to_dict()
    at.text_input(key=_k(at, "si_season_label")).set_value("Pending manual edit").run()
    _upload(at, content=b"not a workbook", name="broken.xlsx")
    assert any("Workbook load failed" in e.value for e in at.error)
    assert at.session_state["season_config"].to_dict() == before
    assert at.text_input(key=_k(at, "si_season_label")).value == "Pending manual edit"


def test_unmapped_fields_are_reported():
    cfg = load_from_workbook(SPRING)
    assert upload_warnings(export_to_workbook(cfg), "exported.xlsx") == []
    wb = openpyxl.load_workbook(io.BytesIO(export_to_workbook(cfg)))
    wb["Season Overview"].append(["Season Type", "Spring"])
    wb["Season Overview"].append(["Playoffs Start", "2027-05-03"])
    wb["Season Overview"].append(["Custom option", "abc"])
    wb.create_sheet("Extra sheet").append(["Something"])
    buf = io.BytesIO()
    wb.save(buf)
    text = " ".join(upload_warnings(buf.getvalue(), "extra.xlsx"))
    for value in ("Season Type", "Playoffs Start", "Custom option", "Extra sheet"):
        assert value in text



def _full_app():
    import app
    app.main()


def test_shared_fall_session_creates_fresh_widgets_for_each_upload(tmp_path, monkeypatch):
    """A long-lived full-app session restored from shared Fall data must switch every field."""
    from bll_scheduler import storage
    from bll_scheduler.config import load_bll_fall_2026_template

    monkeypatch.setenv("BLL_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("BLL_AUTH_DISABLED", "1")
    fall = load_bll_fall_2026_template(repo_root=ROOT)
    spring = load_from_workbook(SPRING)
    storage.save_season_state("fall-2026", fall, None, saved_by="Test Admin")
    storage.set_active_season_id("fall-2026")

    at = AppTest.from_function(_full_app, default_timeout=120).run()
    _ok(at)
    assert at.session_state["season_config"].season_label == fall.season_label
    dates = ("practice_start", "practice_only_end", "games_start", "last_game", "last_practice")

    # Interact with existing fields before uploading, as in a long-lived browser session.
    at.date_input(key="si_practice_start").set_value(datetime.date(2026, 8, 1))
    _touch(at, "AL").set_value(5)
    at.checkbox(key="si_optional_soft_rule_last_event_must_be_a_game").set_value(False)
    at.run()
    _ok(at)

    def widget_keys():
        result = {}
        for kind in ("date_input", "text_input", "number_input", "checkbox", "dataframe", "multiselect"):
            for w in getattr(at, kind):
                key = getattr(w, "key", None)
                if isinstance(key, str):
                    base = key.split("__cfg")[0]
                    if base.startswith(("si_", "rice_day_", "autofit_", "season_inputs_", "new_coach_")):
                        result[base] = (key, getattr(w, "id", None))
        return result

    previous = widget_keys()
    previous_soft = _frame(at, "season_inputs_soft_flex_editor").copy()
    assert "si_practice_start" in previous

    uploads = [
        (SPRING.read_bytes(), "season.xlsx", spring),
        (export_to_workbook(fall), "fall.xlsx", fall),
        (export_to_workbook(spring), "exported.xlsx", spring),
        (export_to_workbook(fall), "exported.xlsx", fall),
    ]

    for generation, (content, name, expected) in enumerate(uploads, start=1):
        _upload(at, content=content, name=name)
        assert at.session_state["_season_config_generation"] == generation
        assert at.session_state["season_config"].to_dict() == expected.to_dict()
        assert at.session_state["loaded_shared_season"] == "fall-2026"

        current = widget_keys()
        for base, (key, widget_id) in current.items():
            assert key == f"{base}__cfg{generation}"
            if base in previous:
                assert widget_id != previous[base][1]
        assert {"si_league_name", "si_season_label", "si_practice_start",
                "season_inputs_divs_editor", "season_inputs_holidays_editor",
                "season_inputs_soft_flex_editor"} <= set(current)

        for field in dates:
            assert at.date_input(key=_k(at, f"si_{field}")).value == getattr(expected, field)
        assert at.text_input(key=_k(at, "si_season_label")).value == expected.season_label

        divs = _frame(at, "season_inputs_divs_editor").set_index("Code")
        assert list(divs.index) == [d.code for d in expected.divisions]
        for d in expected.divisions:
            assert int(divs.loc[d.code, "Target Games"]) == d.target_games
            assert int(divs.loc[d.code, "Target In-Season Practices"]) == d.target_inseason_practices
            assert _touch(at, d.code).value == d.max_touches_per_week

        holidays = _frame(at, "season_inputs_holidays_editor")
        expected_holidays = expected.effective_holidays()
        assert [str(v) for v in holidays["Holiday / Event"].tolist()] == [h.name for h in expected_holidays]
        assert [str(v)[:10] for v in holidays["Start Date"].tolist()] == [str(h.start_date) for h in expected_holidays]

        assert at.checkbox(key=_k(at, "si_optional_enable_ordered_flex_rules")).value == expected.flex.enabled
        assert at.checkbox(key=_k(at, "si_optional_soft_rule_last_event_must_be_a_game")).value == expected.flex.soft_last_event_is_game
        from bll_scheduler.soft_flex import rule_to_row
        soft = _frame(at, "season_inputs_soft_flex_editor")
        expected_rules = [
            list(rule_to_row(r))[0]
            for r in (expected.soft_flex_rules or [])
            if r.rule != "max_activities_per_week"
        ]
        shown_rules = [v for v in soft.iloc[:, 0].tolist() if v != "BEND ORDER (1 = first to bend)"]
        assert [str(v) for v in shown_rules] == [str(v) for v in expected_rules]
        if generation == 1:
            assert not soft.equals(previous_soft)

        previous = current

        # Ordinary reruns preserve the generation and any subsequent manual edit.
        edited = datetime.date(expected.practice_start.year, expected.practice_start.month, 1)
        at.date_input(key=_k(at, "si_practice_start")).set_value(edited).run()
        _ok(at)
        assert at.session_state["_season_config_generation"] == generation
        assert at.date_input(key=_k(at, "si_practice_start")).value == edited

    # Return to Spring and ensure applying the displayed fields keeps the upload.
    _upload(at)
    _apply(at)
    assert at.session_state["season_config"].to_dict() == spring.to_dict()
    assert storage.get_active_season_id() == "fall-2026"
