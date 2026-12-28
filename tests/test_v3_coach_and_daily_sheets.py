"""
Tests for v3 features:
  1. Soft, relaxable multi-team coach conflict constraint (config round-trip, solver
     0-conflict avoidance when feasible, graceful relaxation when unavoidable, validator
     soft-only reporting).
  2. Filter-aware .csv filename + exact row-count parity with filtered .ics export.
  3. Daily Field Sheets builder (chronological order, gap-to-next minutes, tight
     turnaround flag, Bellaire-branded print-ready HTML with @media print page breaks).
  4. Streamlit AppTest verifying all tabs including Daily Field Sheets render with 0 errors.
"""

from __future__ import annotations

import csv
import io
import os
import tempfile
from datetime import date
from pathlib import Path

import pandas as pd

from bll_scheduler.exports import bll_website_division_name

from bll_scheduler import (
    CoachAssignment,
    DivisionConfig,
    FlexConfig,
    SeasonConfig,
    build_bll_website_records,
    build_csv_filename,
    build_daily_field_sheet_df,
    build_ics_filename,
    build_json_filename,
    export_bll_website_json,
    build_rules_report,
    export_daily_sheets_html,
    export_ics_bytes,
    export_schedule_csv,
    export_to_workbook,
    find_coach_conflicts,
    generate_schedule,
    load_from_workbook,
    load_generic_spring_sample,
    load_bll_fall_2026_template,
    reoptimize_minimal_disruption,
    storage,
    verify_schedule_independent,
)

REPO_ROOT = Path(__file__).resolve().parent.parent


def _make_mini_two_div_config(
    *,
    single_slot_unavoidable: bool,
    coaches: list,
) -> SeasonConfig:
    if single_slot_unavoidable:
        # Both divisions have only 1 game date and 1 identical time slot -> overlap unavoidable
        times = ["5:30pm"]
        last_g = date(2027, 4, 5)
    else:
        # Two non-overlapping weekday slots -> solver can easily separate the two teams
        times = ["5:30pm", "7:00pm"]
        last_g = date(2027, 4, 12)

    div_a = DivisionConfig(
        code="AL",
        name="American League",
        teams=["AL-1", "AL-2"],
        allowed_weekdays=[0],  # Monday only
        game_fields=["FieldA"],
        practice_fields=["FieldA"],
        weekday_game_times=times,
        weekend_game_times=times,
        game_duration_min=90,
        practice_duration_min=90,
        target_games=1,
        target_inseason_practices=0,
    )
    div_b = DivisionConfig(
        code="RL",
        name="Rookie League",
        teams=["RL-1", "RL-2"],
        allowed_weekdays=[0],  # Monday only
        game_fields=["FieldB"],
        practice_fields=["FieldB"],
        weekday_game_times=times,
        weekend_game_times=times,
        game_duration_min=90,
        practice_duration_min=90,
        target_games=1,
        target_inseason_practices=0,
    )
    return SeasonConfig(
        league_name="Test Little League",
        season_label="Spring 2027 Mini",
        practice_start=date(2027, 4, 4),
        practice_only_end=date(2027, 4, 4),
        games_start=date(2027, 4, 5),
        last_game=last_g,
        last_practice=date(2027, 4, 4),
        divisions=[div_a, div_b],
        flex=FlexConfig(enabled=True, soft_last_event_is_game=False),
        coach_assignments=coaches,
    )


def test_coach_assignments_json_and_workbook_roundtrip():
    cfg = load_generic_spring_sample()
    t1 = cfg.divisions[0].teams[0]
    t2 = cfg.divisions[1].teams[0]
    t3 = cfg.divisions[2].teams[0]
    cfg.coach_assignments = [
        CoachAssignment(coach_name="Coach Smith", teams=[t1, t2]),
        CoachAssignment.from_dict({"coach_name": "Coach Jones", "teams": [t2, t3]}),
    ]

    # Dict / JSON round-trip (including raw dict normalization via __post_init__)
    raw_dict = cfg.to_dict()
    assert len(raw_dict["coach_assignments"]) == 2
    reloaded_json = SeasonConfig.from_json(cfg.to_json())
    assert len(reloaded_json.coach_assignments) == 2
    assert reloaded_json.coach_assignments[0].coach_name == "Coach Smith"
    assert reloaded_json.coach_assignments[0].teams == [t1, t2]
    assert reloaded_json.coach_assignments[1].coach_name == "Coach Jones"
    assert reloaded_json.coach_assignments[1].teams == [t2, t3]

    # Excel workbook round-trip ("Coach Conflicts" sheet)
    wb_bytes = export_to_workbook(cfg)
    reloaded_wb = load_from_workbook(wb_bytes)
    assert len(reloaded_wb.coach_assignments) == 2
    assert reloaded_wb.coach_assignments[0].coach_name == "Coach Smith"
    assert reloaded_wb.coach_assignments[0].teams == [t1, t2]
    assert reloaded_wb.coach_assignments[1].coach_name == "Coach Jones"
    assert reloaded_wb.coach_assignments[1].teams == [t2, t3]


def test_soft_coach_conflict_avoidance_when_feasible():
    cfg = _make_mini_two_div_config(
        single_slot_unavoidable=False,
        coaches=[{"coach_name": "Coach Smith", "teams": ["AL-1", "RL-1"]}],
    )
    res = generate_schedule(cfg, stage_time_limit_sec=15.0, polish_time_limit_sec=15.0)
    assert res.attrs["coach_conflicts_remaining"] == 0
    assert res.attrs["coach_conflict_details"] == []

    ver = verify_schedule_independent(res.schedule_df, cfg)
    assert ver["hard_failures"] == [], f"Unexpected hard failures: {ver['hard_failures']}"
    assert ver["coach_conflicts"] == 0

    rep = build_rules_report(res.schedule_df, cfg)
    row = rep[rep["Rule"] == "Multi-Team Coach Conflicts (Soft)"].iloc[0]
    assert row["Category"] == "Soft"
    assert row["Status"] == "Pass"


def test_soft_coach_conflict_relaxes_cleanly_when_unavoidable():
    cfg = _make_mini_two_div_config(
        single_slot_unavoidable=True,
        coaches=[CoachAssignment(coach_name="Coach Smith", teams=["AL-1", "RL-1"])],
    )
    # Must NOT fail or raise infeasibility!
    res = generate_schedule(cfg, stage_time_limit_sec=15.0, polish_time_limit_sec=15.0)
    assert res.attrs["coach_conflicts_remaining"] == 1
    assert len(res.attrs["coach_conflict_details"]) == 1
    detail = res.attrs["coach_conflict_details"][0]
    assert detail["coach_name"] == "Coach Smith"
    assert {detail["team_1"], detail["team_2"]} == {"AL-1", "RL-1"}
    assert detail["overlap_min"] == 90

    ver = verify_schedule_independent(res.schedule_df, cfg)
    assert ver["hard_failures"] == [], f"Soft coach conflict must never be a hard failure: {ver['hard_failures']}"
    assert ver["coach_conflicts"] == 1
    assert any("Coach Smith" in w for w in ver["soft_warnings"])

    rep = build_rules_report(res.schedule_df, cfg)
    row = rep[rep["Rule"] == "Multi-Team Coach Conflicts (Soft)"].iloc[0]
    assert row["Category"] == "Soft"
    assert row["Status"] == "Warn"
    assert "Coach Smith" in row["Details"]


def test_filtered_csv_filename_and_ics_row_parity():
    assert build_csv_filename({
        "season_label": "Fall 2026",
        "sel_team": "AL-3",
        "sel_types": ["Game"],
    }) == "BLL_AL-3_Games.csv"

    assert build_csv_filename({
        "season_label": "Fall 2026",
        "sel_divs": ["Texas"],
        "all_divs": ["Texas", "National", "American"],
        "sel_weeks": ["Week 3"],
        "all_weeks": ["Week 1", "Week 2", "Week 3"],
    }) == "BLL_Texas_Week3.csv"

    assert build_csv_filename({}) == "BLL_Schedule_Filtered.csv"

    # Parity check between filtered CSV rows and filtered ICS VEVENTs
    cfg = _make_mini_two_div_config(single_slot_unavoidable=False, coaches=[])
    res = generate_schedule(cfg, stage_time_limit_sec=15.0, polish_time_limit_sec=15.0)
    filtered = res.schedule_df[
        (res.schedule_df["Type"] == "Game")
        & ((res.schedule_df["Home"] == "AL-1") | (res.schedule_df["Away"] == "AL-1"))
    ].copy()
    csv_bytes = export_schedule_csv(filtered)
    ics_bytes = export_ics_bytes(filtered, calendar_name="AL-1 Games", config=cfg)

    csv_rows = list(csv.DictReader(io.StringIO(csv_bytes.decode("utf-8"))))
    ics_events = ics_bytes.decode("utf-8").count("BEGIN:VEVENT")
    assert len(csv_rows) == len(filtered) == ics_events == 1

    ics_fn = build_ics_filename("Spring 2027", ["AL"], ["AL", "RL"], sel_team="AL-1", sel_types=["Game"])
    csv_fn = build_csv_filename("Spring 2027", ["AL"], ["AL", "RL"], sel_team="AL-1", sel_types=["Game"])
    assert ics_fn.replace(".ics", ".csv") == csv_fn


def test_daily_field_sheet_builder_and_print_html():
    cfg = _make_mini_two_div_config(single_slot_unavoidable=False, coaches=[])
    # Synthetic schedule with 3 chronological events on Weston (one tight 10-min gap, one 20-min gap) + 1 on Tiras
    sched = pd.DataFrame([
        {"Date": date(2027, 4, 5), "Day": "Mon", "Time": "6:40pm", "Field": "Weston", "League": "AL", "Type": "Game", "Home": "AL-2", "Away": "AL-1"},
        {"Date": date(2027, 4, 5), "Day": "Mon", "Time": "5:00pm", "Field": "Weston", "League": "AL", "Type": "Game", "Home": "AL-1", "Away": "AL-2"},
        {"Date": date(2027, 4, 5), "Day": "Mon", "Time": "8:30pm", "Field": "Weston", "League": "RL", "Type": "Practice", "Home": "RL-1", "Away": "RL-2"},
        {"Date": date(2027, 4, 5), "Day": "Mon", "Time": "5:30pm", "Field": "Tiras", "League": "RL", "Type": "Game", "Home": "RL-1", "Away": "RL-2"},
    ])
    sheet_df = build_daily_field_sheet_df(sched, cfg, dates=[date(2027, 4, 5)])
    assert len(sheet_df) == 4

    weston = sheet_df[sheet_df["Field"] == "Weston"].reset_index(drop=True)
    assert list(weston["Start"]) == ["5:00pm", "6:40pm", "8:30pm"]
    assert list(weston["End"]) == ["6:30pm", "8:10pm", "10:00pm"]
    assert int(weston.loc[0, "Gap to Next (min)"]) == 10
    assert bool(weston.loc[0, "Tight Turnaround"]) is True
    assert int(weston.loc[1, "Gap to Next (min)"]) == 20
    assert bool(weston.loc[1, "Tight Turnaround"]) is False
    assert pd.isna(weston.loc[2, "Gap to Next (min)"])
    assert bool(weston.loc[2, "Tight Turnaround"]) is False
    assert list(weston["Notes / Umpire"]) == ["", "", ""]

    html_bytes = export_daily_sheets_html(sheet_df, cfg)
    html_text = html_bytes.decode("utf-8")
    assert "@media print" in html_text
    assert "page-break-after: always" in html_text
    assert "Weston Field — Daily Sheet" in html_text
    assert "Tiras Field — Daily Sheet" in html_text
    assert "10 min (Tight)" in html_text


def test_streamlit_app_renders_daily_field_sheets_and_coach_editor():
    from streamlit.testing.v1 import AppTest

    prev_dir = os.environ.get("BLL_DATA_DIR")
    prev_auth = os.environ.get("BLL_AUTH_DISABLED")
    with tempfile.TemporaryDirectory(prefix="bll_v3_ui_") as tmp:
        try:
            os.environ["BLL_DATA_DIR"] = tmp
            os.environ["BLL_AUTH_DISABLED"] = "1"
            cfg = _make_mini_two_div_config(
                single_slot_unavoidable=False,
                coaches=[CoachAssignment(coach_name="Coach Smith", teams=["AL-1", "RL-1"])],
            )
            res = generate_schedule(cfg, stage_time_limit_sec=15.0, polish_time_limit_sec=15.0)
            storage.save_season_state("v3-smoke", cfg, res.schedule_df, saved_by="SmokeTest")
            storage.set_active_season_id("v3-smoke")

            at = AppTest.from_file(str(REPO_ROOT / "app.py"), default_timeout=30)
            at.run()
            assert not at.exception, f"AppTest raised exceptions: {at.exception}"
            tab_labels = [t.label for t in at.tabs]
            for expected in [
                "Dashboard",
                "Season Inputs",
                "Schedule Explorer",
                "Daily Field Sheets",
                "Rainout Rescheduler",
                "About the Scheduler",
                "Guidelines",
                "Audit Log",
                "Admin",
            ]:
                assert expected in tab_labels, f"Missing tab {expected!r} in {tab_labels}"
            assert "What-If & Q&A" not in tab_labels, tab_labels
            headers = [h.value for h in at.header] + [h.value for h in at.subheader]
            assert "About the Bellaire Little League Scheduler" in headers, headers
            assert "Ask the Scheduler" in headers, headers
            md = "\n".join(m.value for m in at.markdown)
            assert "**Create a Season Schedule:**" in md
            assert "Constraints & Rules We Handle" in headers
            assert "**Rainout history lock:**" in md
            link_labels = [getattr(b, "label", None) for b in at.get("link_button")]
            assert "Scheduling App Shared Folder (Google Drive)" in link_labels, link_labels
            assert any("Ask a question" in (t.label or "") for t in at.text_input)
        finally:
            if prev_dir is None:
                os.environ.pop("BLL_DATA_DIR", None)
            else:
                os.environ["BLL_DATA_DIR"] = prev_dir
            if prev_auth is None:
                os.environ.pop("BLL_AUTH_DISABLED", None)
            else:
                os.environ["BLL_AUTH_DISABLED"] = prev_auth



def test_rainout_prefers_moving_practices_over_games():
    """
    Cody (Dec 28, 2026): on rainout rescheduling, prefer moving practices rather than games.

    Scenario: A vs B is rained out on Mon 3/8. The only later day A and B can play is
    Wed 3/10 (they practice on Mon 3/15), and both 3/10 Diamond slots are taken:
      - 5:30pm Game C vs D  (could move to the open Mon 3/15 7:00pm slot)
      - 7:00pm Practice E vs F (could move to Wed 3/17)
    A and B can also free Mon 3/15 by moving their own practice.
    Either way a practice can absorb the change, so no game should move.
    """
    from bll_scheduler import DivisionConfig, FlexConfig, SeasonConfig, reoptimize_minimal_disruption

    cfg = SeasonConfig(
        league_name="Test League",
        season_label="Rainout Practice Preference",
        practice_start=date(2027, 3, 1),
        practice_only_end=date(2027, 3, 5),
        games_start=date(2027, 3, 8),
        last_game=date(2027, 3, 15),
        last_practice=date(2027, 3, 17),
        logo_path=None,
        divisions=[
            DivisionConfig(
                code="D1",
                name="D1",
                teams=["A", "B", "C", "D", "E", "F"],
                target_games=1,
                target_inseason_practices=1,
                allowed_weekdays=[0, 2],
                game_fields=["Diamond"],
                practice_fields=["Diamond"],
                weekday_game_times=["5:30pm", "7:00pm"],
                game_duration_min=90,
                practice_duration_min=90,
            )
        ],
        flex=FlexConfig(enabled=False),
    )
    rows = [
        (date(2027, 3, 1), "Mon", "5:30pm", "Diamond", "D1", "Practice", "A", "B"),
        (date(2027, 3, 1), "Mon", "7:00pm", "Diamond", "D1", "Practice", "C", "D"),
        (date(2027, 3, 3), "Wed", "5:30pm", "Diamond", "D1", "Practice", "E", "F"),
        (date(2027, 3, 8), "Mon", "5:30pm", "Diamond", "D1", "Game", "A", "B"),
        (date(2027, 3, 8), "Mon", "7:00pm", "Diamond", "D1", "Game", "E", "F"),
        (date(2027, 3, 10), "Wed", "5:30pm", "Diamond", "D1", "Game", "C", "D"),
        (date(2027, 3, 10), "Wed", "7:00pm", "Diamond", "D1", "Practice", "E", "F"),
        (date(2027, 3, 15), "Mon", "5:30pm", "Diamond", "D1", "Practice", "A", "B"),
        (date(2027, 3, 17), "Wed", "5:30pm", "Diamond", "D1", "Practice", "C", "D"),
    ]
    df = pd.DataFrame(rows, columns=["Date", "Day", "Time", "Field", "League", "Type", "Home", "Away"])
    rain_idx = df.index[(df["Date"] == date(2027, 3, 8)) & (df["Type"] == "Game") & (df["Home"] == "A")].tolist()
    assert len(rain_idx) == 1

    new_df, rep = reoptimize_minimal_disruption(
        cfg, df, rain_idx, as_of_date=date(2027, 3, 8), allow_flex=False, time_limit_sec=10.0
    )
    assert rep["status"] in ("OPTIMAL", "FEASIBLE")
    assert "games_moved_count" in rep and "practices_moved_count" in rep
    assert rep["games_moved_count"] + rep["practices_moved_count"] == rep["events_moved_count"]

    # The rained-out game is made up, and the existing C vs D game stays in its slot.
    active = new_df[new_df["Type"].isin(["Game", "Practice"])]
    cd = active[(active["Type"] == "Game") & (active["Date"] == date(2027, 3, 10)) & (active["Time"] == "5:30pm")]
    assert len(cd) == 1 and {cd.iloc[0]["Home"], cd.iloc[0]["Away"]} == {"C", "D"}
    makeup = active[(active["Type"] == "Game") & (active["Date"] > date(2027, 3, 8))]
    makeup_pairs = [{r["Home"], r["Away"]} for _, r in makeup.iterrows()]
    assert {"A", "B"} in makeup_pairs

    assert rep["games_moved_count"] == 0, rep["moved_events_df"].to_string()
    assert rep["practices_moved_count"] >= 1, rep["moved_events_df"].to_string()
    ver = verify_schedule_independent(new_df, cfg)
    assert ver["hard_failures"] == [], ver["hard_failures"]



def test_bll_website_json_schema_games_practices_and_open_slots():
    import json

    cfg = load_bll_fall_2026_template()
    sched = pd.DataFrame([
        {"Date": date(2026, 9, 14), "Day": "Mon", "Time": "5:30pm", "Field": "Weston", "League": "AL", "Type": "Game", "Home": "AL Blue Jays", "Away": "AL Mariners"},
        {"Date": date(2026, 8, 31), "Day": "Mon", "Time": "5:30pm", "Field": "Bayland", "League": "AL", "Type": "Practice", "Home": "AL Team 3", "Away": "AL Team 5"},
        {"Date": date(2026, 8, 31), "Day": "Mon", "Time": "5:00pm", "Field": "Gee", "League": "TB-MW", "Type": "Practice", "Home": "TB Team 1", "Away": ""},
        {"Date": date(2026, 8, 31), "Day": "Mon", "Time": "05:00pm", "Field": "Gee", "League": "TB-TTh", "Type": "Open Time Slot", "Home": "", "Away": ""},
        {"Date": "2026-09-01", "Day": "Tue", "Time": "12:00pm", "Field": "Fox", "League": "TX", "Type": "Game", "Home": "TX Aggies", "Away": "TX Cougars"},
        {"Date": date(2026, 9, 1), "Day": "Tue", "Time": "9:00am", "Field": "Kindle", "League": "RL", "Type": "Practice", "Home": "", "Away": "Rookie Angels"},
        {"Date": date(2026, 9, 1), "Day": "Tue", "Time": "7:00pm", "Field": "Tiras", "League": "NL", "Type": "Open Time Slot", "Home": "", "Away": ""},
        {"Date": date(2026, 9, 2), "Day": "Wed", "Time": "6:15pm", "Field": "Fox", "League": "CUSTOM", "Type": "Game", "Home": "C1", "Away": "C2"},
    ])
    recs = build_bll_website_records(sched, cfg)
    keys = ["type", "division", "home", "away", "team", "date", "time", "venue"]
    assert recs, "expected records"
    for r in recs:
        assert list(r.keys()) == keys, r
        assert all(isinstance(v, str) for v in r.values()), r
        assert r["type"] in ("G", "P")

    # Open slots excluded: 3 games + shared practice (2) + single practices (2) = 7
    assert len(recs) == 7, recs

    games = [r for r in recs if r["type"] == "G"]
    g = [r for r in games if r["home"] == "AL Blue Jays"][0]
    assert g == {
        "type": "G", "division": "American League", "home": "AL Blue Jays", "away": "AL Mariners",
        "team": "AL Blue Jays", "date": "2026-09-14", "time": "5:30 PM", "venue": "Weston",
    }, g
    noon = [r for r in games if r["home"] == "TX Aggies"][0]
    assert noon["time"] == "12:00 PM" and noon["division"] == "TX League" and noon["date"] == "2026-09-01"
    custom = [r for r in games if r["home"] == "C1"][0]
    assert custom["division"] == "CUSTOM" and custom["team"] == "C1"

    practices = [r for r in recs if r["type"] == "P"]
    shared = [r for r in practices if r["venue"] == "Bayland"]
    assert len(shared) == 2, shared
    assert {r["team"] for r in shared} == {"AL Team 3", "AL Team 5"}
    for r in shared:
        assert r["home"] == "" and r["away"] == "" and r["division"] == "American League"
        assert r["date"] == "2026-08-31" and r["time"] == "5:30 PM"
    single = [r for r in practices if r["team"] == "TB Team 1"][0]
    assert single["division"] == "Tee Ball" and single["home"] == "" and single["away"] == ""
    away_only = [r for r in practices if r["team"] == "Rookie Angels"][0]
    assert away_only["division"] == "Rookie Ball" and away_only["time"] == "9:00 AM"

    # Chronological sort by (date, time, venue, division, team)
    order = [(r["date"], r["time"], r["venue"]) for r in recs]
    assert order[0][0] == "2026-08-31"
    dates = [r["date"] for r in recs]
    assert dates == sorted(dates), dates

    text = export_bll_website_json(sched, cfg)
    parsed = json.loads(text)
    assert parsed == recs
    assert '"time": "5:30 PM"' in text
    assert build_bll_website_records(sched.iloc[0:0], cfg) == []
    assert json.loads(export_bll_website_json(None)) == []

    # Division naming: website names for known BLL codes, config display name otherwise
    assert bll_website_division_name("TX", cfg) == "TX League"
    assert bll_website_division_name("NL", cfg) == "National League"
    assert bll_website_division_name("AL", cfg) == "American League"
    assert bll_website_division_name("RL", cfg) == "Rookie Ball"
    assert bll_website_division_name("TB-MW", cfg) == "Tee Ball"
    assert bll_website_division_name("T-Ball") == "Tee Ball"
    spring = load_generic_spring_sample()
    d0 = spring.divisions[0]
    expected = bll_website_division_name(d0.code, spring)
    assert expected in (d0.name, "TX League", "National League", "American League", "Rookie Ball", "Tee Ball"), (d0.code, d0.name, expected)


def test_build_json_filename_matches_csv_granularity():
    assert build_json_filename() == "BLL_Website_Schedule.json"
    assert build_json_filename({}) == "BLL_Website_Schedule.json"
    assert build_json_filename({"season_label": "Fall 2026"}) == "BLL_Website_Schedule.json"
    assert build_json_filename({"season_label": "Fall 2026", "sel_team": "AL-3", "sel_types": ["Game"]}) == "BLL_Website_AL-3_Games.json"
    assert build_json_filename(
        {"season_label": "Fall 2026", "sel_divs": ["TX"], "all_divs": ["AL", "NL", "TX"], "sel_types": ["Practice"]}
    ) == "BLL_Website_TX_Practices.json"
    csv_name = build_csv_filename({"sel_team": "AL-3", "sel_types": ["Game"]})
    assert build_json_filename({"sel_team": "AL-3", "sel_types": ["Game"]}) == "BLL_Website_" + csv_name[len("BLL_"):-len(".csv")] + ".json"


def test_streamlit_schedule_explorer_has_bll_website_json_button():
    from streamlit.testing.v1 import AppTest

    prev_dir = os.environ.get("BLL_DATA_DIR")
    prev_auth = os.environ.get("BLL_AUTH_DISABLED")
    with tempfile.TemporaryDirectory(prefix="bll_json_ui_") as tmp:
        try:
            os.environ["BLL_DATA_DIR"] = tmp
            os.environ["BLL_AUTH_DISABLED"] = "1"
            cfg = _make_mini_two_div_config(single_slot_unavoidable=False, coaches=[])
            res = generate_schedule(cfg, stage_time_limit_sec=15.0, polish_time_limit_sec=15.0)
            storage.save_season_state("json-smoke", cfg, res.schedule_df, saved_by="SmokeTest")
            storage.set_active_season_id("json-smoke")

            at = AppTest.from_file(str(REPO_ROOT / "app.py"), default_timeout=30)
            at.run()
            assert not at.exception, f"AppTest raised exceptions: {at.exception}"
            labels = [getattr(b, "label", None) for b in at.get("download_button")]
            assert "Download BLL Website JSON (.json)" in labels, labels
            assert "Download Filtered CSV (.csv)" in labels, labels
            captions = "\n".join(c.value for c in at.caption)
            assert "bellairell.org/schedule/" in captions, captions
        finally:
            if prev_dir is None:
                os.environ.pop("BLL_DATA_DIR", None)
            else:
                os.environ["BLL_DATA_DIR"] = prev_dir
            if prev_auth is None:
                os.environ.pop("BLL_AUTH_DISABLED", None)
            else:
                os.environ["BLL_AUTH_DISABLED"] = prev_auth


if __name__ == "__main__":
    tests = [
        test_coach_assignments_json_and_workbook_roundtrip,
        test_soft_coach_conflict_avoidance_when_feasible,
        test_soft_coach_conflict_relaxes_cleanly_when_unavoidable,
        test_filtered_csv_filename_and_ics_row_parity,
        test_daily_field_sheet_builder_and_print_html,
        test_streamlit_app_renders_daily_field_sheets_and_coach_editor,
        test_rainout_prefers_moving_practices_over_games,
        test_bll_website_json_schema_games_practices_and_open_slots,
        test_build_json_filename_matches_csv_granularity,
        test_streamlit_schedule_explorer_has_bll_website_json_button,
    ]
    passed = 0
    for fn in tests:
        fn()
        passed += 1
        print(f"PASS: {fn.__name__}")
    print(f"\nALL {passed}/{len(tests)} V3 TESTS PASSED")
