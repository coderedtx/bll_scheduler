"""
Tests for BLL Scheduler v2 app features:
  - Season-scoped Audit Log & config diffing + rollover/archival
  - Filtered RFC 5545 .ics calendar export (Google, Outlook, iCal)
  - Free Email notifications, contact CSV, targeted recipients, RainedOut blurb, .eml dry-run
  - Versioned & historized Guidelines + storage guidelines_version stamping
  - Deterministic What-If & Guidelines Assistant (covered rule, uncovered topic, field closure sim)
  - Streamlit AppTest smoke test verifying all 8 tabs render with 0 errors

Runnable with pytest or directly via:
  python tests/test_app_features.py
"""

from __future__ import annotations

import copy
import os
import sys
import tempfile
from datetime import date
from pathlib import Path

import pandas as pd

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from bll_scheduler import (
    answer_local,
    archive_and_reset_audit_log,
    audit_log_to_csv,
    build_ics_filename,
    build_rainedout_sms_blurb,
    build_rainout_email_draft,
    contacts_from_csv,
    contacts_to_csv,
    diff_configs,
    export_ics_bytes,
    generate_schedule,
    get_current_guidelines,
    get_guideline_version,
    list_guideline_versions,
    load_audit_log,
    load_contacts,
    load_generic_spring_sample,
    record_audit_event,
    save_contacts,
    save_new_guideline_version,
    select_affected_recipients,
    send_email_notification,
    simulate_field_closure,
    storage,
)
from bll_scheduler.audit import list_audit_archives

_ENV_KEYS = (
    "BLL_DATA_DIR",
    "BLL_AUTH_DISABLED",
    "XAI_API_KEY",
    "OPENAI_API_KEY",
    "RESEND_API_KEY",
    "BLL_SMTP_HOST",
)


class _TempEnv:
    def __enter__(self) -> Path:
        self._saved = {k: os.environ.get(k) for k in _ENV_KEYS}
        self._tmp = tempfile.TemporaryDirectory(prefix="bll_v2_test_")
        for k in _ENV_KEYS:
            os.environ.pop(k, None)
        os.environ["BLL_DATA_DIR"] = self._tmp.name
        return Path(self._tmp.name)

    def __exit__(self, *_exc) -> None:
        self._tmp.cleanup()
        for k, v in self._saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


_CACHED_SOLVE = None


def _get_sample_solved():
    global _CACHED_SOLVE
    if _CACHED_SOLVE is None:
        cfg = load_generic_spring_sample()
        res = generate_schedule(cfg, stage_time_limit_sec=30.0, polish_time_limit_sec=2.0)
        _CACHED_SOLVE = (cfg, res.schedule_df)
    return _CACHED_SOLVE


def test_audit_log_record_diff_and_rollover():
    with _TempEnv():
        cfg1 = load_generic_spring_sample()
        cfg2 = copy.deepcopy(cfg1)
        cfg2.season_label = "Spring 2027 Updated"
        cfg2.divisions[0].target_games = cfg1.divisions[0].target_games + 1

        diff = diff_configs(cfg1, cfg2)
        assert diff["changed"] is True
        assert diff["top_level"]["season_label"]["before"] == cfg1.season_label
        assert diff["top_level"]["season_label"]["after"] == "Spring 2027 Updated"
        div_code = cfg1.divisions[0].code
        assert diff["divisions"][div_code]["status"] == "modified"
        assert diff["divisions"][div_code]["changes"]["target_games"]["after"] == cfg1.divisions[0].target_games + 1

        e1 = record_audit_event(
            "spring-2027",
            action="config_updated",
            summary="Changed target games",
            user_email="cody@bellairell.org",
            user_name="Cody",
            diff=diff,
        )
        e2 = record_audit_event(
            "spring-2027",
            action="schedule_generated",
            summary="Solved schedule",
            user_email="cody@bellairell.org",
            user_name="Cody",
        )
        entries = load_audit_log("spring-2027")
        assert len(entries) == 2
        assert entries[0]["id"] == e1["id"]
        assert entries[1]["id"] == e2["id"]

        csv_bytes = audit_log_to_csv(entries)
        assert b"config_updated" in csv_bytes and b"schedule_generated" in csv_bytes

        roll = archive_and_reset_audit_log("spring-2027", archived_by="Cody <cody@bellairell.org>")
        assert roll["archived_count"] == 2
        assert roll["archive_path"] is not None and Path(roll["archive_path"]).exists()
        assert load_audit_log("spring-2027") == []
        assert len(list_audit_archives("spring-2027")) == 1


def test_audit_log_central_time_and_compact_diff_tables():
    import csv
    import io
    import json
    from streamlit.testing.v1 import AppTest
    from bll_scheduler.audit import audit_log_path, format_audit_timestamp

    assert format_audit_timestamp("2026-12-30T21:36:00+00:00") == "2026-12-30 03:36 PM CPT"
    assert format_audit_timestamp("2026-08-15T18:05:00Z") == "2026-08-15 01:05 PM CPT"
    assert format_audit_timestamp("2026-12-31T02:10:00") == "2026-12-30 08:10 PM CPT"
    assert format_audit_timestamp("2026-03-08T07:59:00Z") == "2026-03-08 01:59 AM CPT"
    assert format_audit_timestamp("2026-03-08T08:00:00Z") == "2026-03-08 03:00 AM CPT"
    assert format_audit_timestamp("2026-11-01T06:30:00Z") == "2026-11-01 01:30 AM CPT"
    assert format_audit_timestamp("2026-11-01T07:30:00Z") == "2026-11-01 01:30 AM CPT"
    assert format_audit_timestamp("") == ""
    assert format_audit_timestamp("legacy value") == "legacy value"

    with _TempEnv():
        record_audit_event(
            "spring-2027",
            action="schedule_generated",
            summary="Solved schedule",
            user_name="Daniel",
        )
        record_audit_event(
            "spring-2027",
            action="config_updated",
            summary="Changed season dates",
            user_name="Cody",
            diff={
                "changed": True,
                "top_level": {"last_game": {"before": "2027-05-01", "after": "2027-05-08"}},
                "fields": {"Field 1": {"status": "added", "after": {"lights": True}}},
                "divisions": {"Rookie": {"status": "modified", "changes": {"target_games": {"before": 12, "after": 14}}}},
            },
        )
        path = audit_log_path("spring-2027")
        entries = load_audit_log("spring-2027")
        entries[0]["timestamp_utc"] = "2026-08-15T18:05:00Z"
        entries[1]["timestamp_utc"] = "2026-12-30T21:36:00+00:00"
        path.write_text(json.dumps(entries))
        stored = path.read_bytes()

        exported = list(csv.DictReader(io.StringIO(audit_log_to_csv(entries).decode("utf-8"))))
        assert [row["Timestamp (CPT)"] for row in exported] == [
            "2026-08-15 01:05 PM CPT",
            "2026-12-30 03:36 PM CPT",
        ]
        assert "timestamp_utc" not in exported[0]

        def audit_app():
            from bll_scheduler.ui_tabs import render_audit_tab
            render_audit_tab("spring-2027", {"role": "viewer"})

        at = AppTest.from_function(audit_app).run()
        assert not at.exception
        assert len(at.dataframe) == 2
        main, details = at.dataframe
        assert list(main.value.columns) == ["Timestamp (CPT)", "User", "Action", "Summary"]
        assert list(main.value["Timestamp (CPT)"]) == [
            "2026-12-30 03:36 PM CPT",
            "2026-08-15 01:05 PM CPT",
        ]
        assert list(details.value.columns) == ["Timestamp (CPT)", "User", "Field", "Before", "After"]
        assert list(details.value["Timestamp (CPT)"]) == ["2026-12-30 03:36 PM CPT"] * 3
        changes = {row["Field"]: (row["Before"], row["After"]) for _, row in details.value.iterrows()}
        assert changes["last_game"] == ("2027-05-01", "2027-05-08")
        assert changes["divisions.Rookie.target_games"] == ("12", "14")
        assert changes["fields.Field 1"] == ("—", '{"lights": true}')
        assert len(at.expander) == 0

        assert main.proto.row_height == details.proto.row_height == 24
        main_cfg = json.loads(main.proto.columns)
        detail_cfg = json.loads(details.proto.columns)
        for column in ("Timestamp (CPT)", "User"):
            assert main_cfg[column]["width"] == detail_cfg[column]["width"]
        assert any("bll-audit-diffs-heading" in str(el.value) for el in at.get("html"))
        assert path.read_bytes() == stored


def test_ics_export_full_and_filtered():
    cfg, sched_df = _get_sample_solved()
    active = sched_df[sched_df["Type"].isin(["Game", "Practice"])].copy()
    assert len(active) > 0

    full_ics = export_ics_bytes(sched_df, calendar_name="BLL Test", tz_name="America/Chicago", config=cfg).decode("utf-8")
    assert "BEGIN:VCALENDAR" in full_ics
    assert "END:VCALENDAR" in full_ics
    assert "BEGIN:VTIMEZONE" in full_ics
    assert "TZID:America/Chicago" in full_ics
    assert "DTSTART;TZID=America/Chicago:" in full_ics
    assert "DTEND;TZID=America/Chicago:" in full_ics
    assert full_ics.count("BEGIN:VEVENT") == len(active)

    team = cfg.divisions[0].teams[0]
    team_df = active[(active["Home"] == team) | (active["Away"] == team)]
    team_ics = export_ics_bytes(team_df, calendar_name=f"BLL {team}", tz_name="America/Chicago", config=cfg).decode("utf-8")
    assert team_ics.count("BEGIN:VEVENT") == len(team_df)
    assert team_ics.count("BEGIN:VEVENT") < full_ics.count("BEGIN:VEVENT")

    first_date = min(active["Date"])
    week1_df = active[active["Date"].map(lambda d: (d - first_date).days < 7)]
    week1_ics = export_ics_bytes(week1_df, tz_name="America/Chicago", config=cfg).decode("utf-8")
    assert week1_ics.count("BEGIN:VEVENT") == len(week1_df)

    fname = build_ics_filename("Fall 2026", ["AL"], ["AL", "NL"], sel_team="AL-3", sel_types=["Game"], sel_weeks=["Week 1"], all_weeks=["Week 1", "Week 2"])
    assert fname == "BLL_AL-3_Week1_Games.ics"


def test_notifications_recipients_draft_blurb_and_dry_run():
    with _TempEnv():
        raw_csv = (
            "name,email,role,division,team\n"
            "Board Pres,board@bellairell.org,board,,\n"
            "AL Commish,comm_al@bellairell.org,commissioner,AL,\n"
            "NL Commish,comm_nl@bellairell.org,commissioner,NL,\n"
            "Coach AL-3,coach3@bellairell.org,coach,AL,AL-3\n"
            "Parent AL-3,parent3@example.com,family,AL,AL-3\n"
            "Coach NL-1,coachnl1@bellairell.org,coach,NL,NL-1\n"
        )
        parsed = contacts_from_csv(raw_csv)
        saved = save_contacts("fall-2026", parsed)
        assert len(saved) == 6
        assert len(load_contacts("fall-2026")) == 6
        assert b"coach3@bellairell.org" in contacts_to_csv(saved)

        recips = select_affected_recipients(saved, ["AL: AL-3"], include_board=True, include_commissioners=True)
        emails = {r["email"] for r in recips}
        assert "board@bellairell.org" in emails
        assert "comm_al@bellairell.org" in emails
        assert "coach3@bellairell.org" in emails
        assert "parent3@example.com" in emails
        assert "coachnl1@bellairell.org" not in emails
        assert "comm_nl@bellairell.org" not in emails

        rep = {
            "rained_out_count": 1,
            "teams_affected_list": ["AL: AL-3", "AL: AL-5"],
            "moved_events_df": pd.DataFrame([
                {"Change": "Rained Out (Removed)", "Division": "AL", "Type": "Game", "Date": date(2026, 10, 3), "Time": "18:00", "Field": "Weston", "Home": "AL-3", "Away": "AL-5"},
                {"Change": "Scheduled (New Slot)", "Division": "AL", "Type": "Game", "Date": date(2026, 10, 10), "Time": "16:00", "Field": "Weston", "Home": "AL-3", "Away": "AL-5"},
            ]),
        }
        draft = build_rainout_email_draft("Fall 2026", rep, as_of_date=date(2026, 10, 3))
        assert "Fall 2026" in draft["subject"]
        assert "AL-3 vs AL-5" in draft["text_body"]
        assert "UNCHANGED" in draft["text_body"]
        assert "<ul>" in draft["html_body"]

        blurb = build_rainedout_sms_blurb("Fall 2026", rep)
        assert "BLL Fall 2026 Rainout Update" in blurb
        assert "AL-3" in blurb
        assert "All other teams unchanged." in blurb

        res = send_email_notification(list(emails), draft["subject"], draft["text_body"], html_body=draft["html_body"], dry_run=True)
        assert res["sent"] is False
        assert res["dry_run"] is True
        assert res["recipient_count"] == len(emails)
        assert b"Subject:" in res["eml_bytes"] and b"AL-3 vs AL-5" in res["eml_bytes"]


def test_guidelines_versioning_and_storage_stamp():
    with _TempEnv():
        cfg, sched_df = _get_sample_solved()
        active = get_current_guidelines()
        assert active["version_label"] == "RevC — Dec 28, 2026"
        versions_seeded = list_guideline_versions()
        assert len(versions_seeded) == 3
        v1 = get_guideline_version(versions_seeded[-1]["version_id"])
        assert v1["version_label"] == "Fall 2026 RevA"
        assert v1["version_id"].startswith("v001")
        assert len(v1["content_md"]) > 100
        assert "docs.google.com" in v1["drive_doc_url"]

        v2 = save_new_guideline_version(
            version_label="Spring 2027 v1.0",
            content_md="# Spring 2027 Guidelines\n\nUpdated field rules for Spring 2027.",
            changelog="Added Spring 2027 field windows.",
            updated_by="Cody <cody@bellairell.org>",
        )
        assert v2["version_label"] == "Spring 2027 v1.0"
        versions = list_guideline_versions()
        assert len(versions) == 4
        assert versions[0]["version_id"] == v2["version_id"]
        assert versions[-1]["version_id"] == v1["version_id"]
        assert v2["version_number"] == 4

        archived_v1 = get_guideline_version(v1["version_id"])
        assert archived_v1["content_md"] == v1["content_md"]

        meta = storage.save_season_state("spring-2027", cfg, sched_df, saved_by="Cody")
        assert meta["guidelines_version"] == "Spring 2027 v1.0"
        loaded = storage.load_season_state("spring-2027")
        assert loaded["metadata"]["guidelines_version"] == "Spring 2027 v1.0"


def test_assistant_guidelines_and_field_closure():
    with _TempEnv():
        cfg, sched_df = _get_sample_solved()
        orig_len = len(sched_df)

        ans_cov = answer_local("What is the rule on home and away alternation?", cfg, schedule_df=sched_df)
        assert ans_cov["mode"] == "local_guidelines"
        assert ans_cov["found"] is True
        assert "Matching Guidelines" in ans_cov["answer"]

        ans_uncov = answer_local("What is the snack bar reimbursement mileage rate?", cfg, schedule_df=sched_df)
        assert ans_uncov["mode"] == "local_guidelines"
        assert ans_uncov["found"] is False
        assert "Not covered in the current guidelines" in ans_uncov["answer"]

        team = cfg.divisions[0].teams[0]
        ans_team = answer_local(f"How many games does {team} have?", cfg, schedule_df=sched_df)
        assert ans_team["mode"] == "local_stats"
        assert team in ans_team["answer"]

        active = sched_df[sched_df["Type"].isin(["Game", "Practice"])]
        first_row = active.iloc[0]
        sim = simulate_field_closure(cfg, sched_df, first_row["Field"], first_row["Date"], allow_overflow=True)
        assert sim["affected_count"] >= 1
        assert len(sim["affected_teams"]) >= 1
        assert "What-If Simulation" in sim["summary_markdown"]
        assert len(sched_df) == orig_len





def _write_legacy_v001_store(data_dir: Path) -> str:
    """Simulate Cody's live Render disk before RevB: history contains only v001."""
    import json
    from bll_scheduler.guidelines import guidelines_dir

    gdir = guidelines_dir()
    gdir.mkdir(parents=True, exist_ok=True)
    baseline = (REPO_ROOT / "MASTER_RULES.md").read_text(encoding="utf-8")
    filename = "v001_fall-2026-reva.md"
    (gdir / filename).write_text(baseline, encoding="utf-8")
    rec = {
        "version_id": "v001_fall-2026-reva",
        "version_label": "Fall 2026 RevA",
        "version_number": 1,
        "created_at": "2026-09-04T12:00:00+00:00",
        "updated_by": "System (Baseline)",
        "changelog": "Initial baseline imported from Bellaire Little League Master Scheduling Reference (04 September 2026, RevA).",
        "drive_doc_url": "https://docs.google.com/document/d/1oJASCRHK2VSZ45MLQIFoaEzb6lsReTHgRvbnKZ16PrE/edit",
        "drive_docx_url": "https://drive.google.com/file/d/1GvSQPXxiEumS7IPOZWqfGqf-2tCOH_o5/view",
        "filename": filename,
    }
    (gdir / "history.json").write_text(json.dumps([rec], indent=2), encoding="utf-8")
    return baseline


def test_fresh_store_seeds_reva_and_revb():
    with _TempEnv():
        versions = list_guideline_versions()  # newest first
        assert len(versions) == 3
        assert versions[0]["version_label"] == "RevC — Dec 28, 2026"
        assert versions[0]["version_id"].startswith("v003")
        assert versions[0]["version_number"] == 3
        assert versions[1]["version_label"] == "RevB — Dec 28, 2026"
        assert versions[1]["version_id"].startswith("v002")
        assert versions[2]["version_label"] == "Fall 2026 RevA"
        assert versions[2]["version_id"] == "v001_fall-2026-reva"

        revb = get_guideline_version(versions[1]["version_id"])
        assert "Revision B Addendum (December 28, 2026)" in revb["content_md"]

        current = get_current_guidelines()
        assert current["version_label"] == "RevC — Dec 28, 2026"
        assert "Revision B Addendum (December 28, 2026)" in current["content_md"]
        assert "soft, relaxable preference" in current["content_md"]
        # September 4 baseline rules remain in the RevB document.
        assert "Hard end-of-season rule" in current["content_md"]

        v1 = get_guideline_version("v001_fall-2026-reva")
        assert v1["content_md"] == (REPO_ROOT / "MASTER_RULES.md").read_text(encoding="utf-8")

        # Re-reading must not duplicate RevB or RevC.
        assert len(list_guideline_versions()) == 3


def test_existing_v001_store_upgrades_to_revb():
    with _TempEnv() as data_dir:
        baseline = _write_legacy_v001_store(data_dir)
        versions = list_guideline_versions()
        assert len(versions) == 3
        assert versions[0]["version_label"] == "RevC — Dec 28, 2026"
        assert versions[0]["version_id"].startswith("v003")
        assert versions[1]["version_label"] == "RevB — Dec 28, 2026"
        assert versions[1]["version_id"].startswith("v002")
        assert versions[2]["version_id"] == "v001_fall-2026-reva"
        assert versions[2]["version_label"] == "Fall 2026 RevA"

        current = get_current_guidelines()
        assert current["version_label"] == "RevC — Dec 28, 2026"
        archived = get_guideline_version("v001_fall-2026-reva")
        assert archived["content_md"] == baseline
        assert archived["created_at"] == "2026-09-04T12:00:00+00:00"

        # A later user revision becomes active and is never reset by re-initialization.
        v3 = save_new_guideline_version(
            version_label="RevC — Board edit",
            content_md=current["content_md"] + "\n\nBoard note.\n",
            changelog="Board edit after RevB.",
            updated_by="Cody",
        )
        assert v3["version_number"] == 4
        again = list_guideline_versions()
        assert len(again) == 4
        assert get_current_guidelines()["version_label"] == "RevC — Board edit"
        assert [v["version_label"] for v in reversed(again)] == [
            "Fall 2026 RevA",
            "RevB — Dec 28, 2026",
            "RevC — Dec 28, 2026",
            "RevC — Board edit",
        ]


def test_user_revision_after_v001_is_not_overwritten_by_revb_seed():
    with _TempEnv() as data_dir:
        import json
        from bll_scheduler.guidelines import guidelines_dir

        _write_legacy_v001_store(data_dir)
        gdir = guidelines_dir()
        history = json.loads((gdir / "history.json").read_text(encoding="utf-8"))
        user_file = "v002_spring-2027-board.md"
        (gdir / user_file).write_text("# Spring 2027 Board Guidelines\n", encoding="utf-8")
        history.append({
            "version_id": "v002_spring-2027-board",
            "version_label": "Spring 2027 Board",
            "version_number": 2,
            "created_at": "2026-12-20T12:00:00+00:00",
            "updated_by": "Cody",
            "changelog": "User revision published before RevB shipped.",
            "drive_doc_url": history[0]["drive_doc_url"],
            "drive_docx_url": history[0]["drive_docx_url"],
            "filename": user_file,
        })
        (gdir / "history.json").write_text(json.dumps(history, indent=2), encoding="utf-8")

        versions = list_guideline_versions()
        assert len(versions) == 2
        assert get_current_guidelines()["version_label"] == "Spring 2027 Board"
        assert all("RevB" not in v["version_label"] for v in versions)


def test_assistant_answers_revb_rules():
    with _TempEnv():
        cfg, sched_df = _get_sample_solved()
        current = get_current_guidelines()
        assert current["version_label"] == "RevC — Dec 28, 2026"

        coach = answer_local(
            "Are multi-team coach conflicts a soft constraint?",
            cfg,
            schedule_df=sched_df,
        )
        assert coach["mode"] == "local_guidelines"
        assert coach["found"] is True
        assert coach["guidelines_version"] == "RevC — Dec 28, 2026"
        coach_text = coach["answer"].lower()
        assert "coach" in coach_text
        assert "soft" in coach_text

        rain = answer_local(
            "On rainout rescheduling, does the scheduler prefer moving practices over games?",
            cfg,
            schedule_df=sched_df,
        )
        assert rain["mode"] == "local_guidelines"
        assert rain["found"] is True
        rain_text = rain["answer"].lower()
        assert "practice" in rain_text
        assert "game" in rain_text
        assert "prefer" in rain_text


def _all_text(at) -> str:
    parts = [m.value for m in at.markdown] + [c.value for c in at.caption]
    for d in at.dataframe:
        try:
            parts.append(d.value.to_string())
        except Exception:
            pass
    return "\n".join(str(x) for x in parts)


def _assert_about_tab(at) -> None:
    """About the Scheduler: Quick Links first, red same-size headings, constraints as two-column tables."""
    text = _all_text(at)
    assert "About the Bellaire Little League Scheduler" in text, text[:2000]
    for sub in ["What You Can Do Here", "Constraints &amp; Rules We Handle", "Quick Links"]:
        assert sub in text or sub.replace("&amp;", "&") in text, f"Missing About heading {sub!r}"
    assert 'class="about-heading"' in text and "color:#D4202E" in text, "About headings should be league red"
    assert text.index("Quick Links") < text.index("About the Bellaire Little League Scheduler"), "Quick Links should be the first row"

    assert "Draft Tab Text" not in text
    for snippet in [
        "and all of the other desired constraints in one place.",
        "Create a Season Schedule",
        "Ask the Scheduler",
        "Hard Constraints (Always Enforced)",
        "No field overlaps",
        "Rainout history lock",
        "Soft Preferences (Optimized, Never Block a Schedule)",
        "Multi-team coach avoidance",
        "Minimal-disruption rainouts (practices over games)",
        "Ordered Flex Rules (Fallback Only)",
        "Step-by-step relaxation",
    ]:
        assert snippet in text, f"About tab missing text: {snippet!r}"
    assert "**Create a Season Schedule:**" not in text, "About bullet lists should now be tables"

    tables = text.count('<table class="about-table">')
    assert tables >= 5, f"Expected About two-column tables, found {tables}"
    assert '<th>Item</th><th>Description</th>' in text

    link_labels = [getattr(b, "label", None) for b in at.get("link_button")]
    for label in [
        "BLL Scheduling Guidelines (Google Drive)",
        "Season Configuration Spreadsheet (Google Drive)",
        "Scheduling App Shared Folder (Google Drive)",
    ]:
        assert label in link_labels, f"Missing Quick Link {label!r} in {link_labels}"


def _assert_ask_the_scheduler_sidebar(at) -> None:
    text = _all_text(at)
    assert "Ask the Scheduler" in text, "Ask the Scheduler chat missing from the sidebar"
    sidebar = at.sidebar
    chat_inputs = [t for t in sidebar.text_input if t.key == "whatif_prompt_input"]
    assert len(chat_inputs) == 1, "Ask the Scheduler chat input missing from the sidebar"
    assert chat_inputs[0].placeholder == "Ask about schedules, rules, or rainouts…"
    labels = [b.label or "" for b in at.button]
    assert at.button(key="ask_scheduler_send").label == "Send"
    assert "Generate Schedule" in labels and "Run Capacity Check" in labels, labels
    starters = [b for b in sidebar.button if str(b.key or "").startswith("ask_starter_")]
    assert len(starters) == 3
    expanders = [getattr(e, "label", "") for e in sidebar.expander]
    assert not any("Field Closure / Rainout Simulator" in (x or "") for x in expanders), expanders
    assert not any("AI Key Setup" in (x or "") for x in expanders), expanders
    assert not any(b.key == "whatif_sim_btn" for b in sidebar.button)
    assert any(p.proto.popover.label == "AI Key" for p in sidebar.get("popover"))


def test_streamlit_app_renders_all_v2_tabs():
    from streamlit.testing.v1 import AppTest

    with _TempEnv():
        os.environ["BLL_AUTH_DISABLED"] = "1"
        cfg, sched_df = _get_sample_solved()
        storage.save_season_state("smoke-spring", cfg, sched_df, saved_by="SmokeTest")
        storage.set_active_season_id("smoke-spring")

        app_path = REPO_ROOT / "app.py"
        at = AppTest.from_file(str(app_path), default_timeout=30)
        at.run()
        assert not at.exception, f"AppTest raised exceptions: {at.exception}"
        tab_labels = [t.label for t in at.tabs]
        top_expected = [
            "Dashboard",
            "Season Inputs",
            "Schedule Builder",
            "Daily Field Sheets",
            "About the Scheduler",
            "Audit Log",
            "Admin",
        ]
        top_positions = [tab_labels.index(lbl) for lbl in top_expected]
        assert top_positions == sorted(top_positions), f"Unexpected top-level tab order: {tab_labels}"
        assert "Guidelines" not in tab_labels, f"Guidelines should be inside About the Scheduler: {tab_labels}"
        assert "Rainout Rescheduler" in tab_labels, f"Rainout Rescheduler sub-tab should exist inside Schedule Builder: {tab_labels}"
        assert "What-If & Q&A" not in tab_labels, f"Standalone What-If tab should not exist: {tab_labels}"
        _assert_about_tab(at)
        _assert_ask_the_scheduler_sidebar(at)


if __name__ == "__main__":
    tests = [
        test_audit_log_record_diff_and_rollover,
        test_audit_log_central_time_and_compact_diff_tables,
        test_ics_export_full_and_filtered,
        test_notifications_recipients_draft_blurb_and_dry_run,
        test_guidelines_versioning_and_storage_stamp,
        test_fresh_store_seeds_reva_and_revb,
        test_existing_v001_store_upgrades_to_revb,
        test_user_revision_after_v001_is_not_overwritten_by_revb_seed,
        test_assistant_guidelines_and_field_closure,
        test_assistant_answers_revb_rules,
        test_streamlit_app_renders_all_v2_tabs,
    ]
    passed = 0
    for fn in tests:
        fn()
        passed += 1
        print(f"PASS: {fn.__name__}")
    print(f"\nALL {passed}/{len(tests)} V2 APP FEATURE TESTS PASSED")
