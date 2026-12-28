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

from bll_scheduler import (
    CoachAssignment,
    DivisionConfig,
    FlexConfig,
    SeasonConfig,
    build_csv_filename,
    build_daily_field_sheet_df,
    build_ics_filename,
    build_rules_report,
    export_daily_sheets_html,
    export_ics_bytes,
    export_schedule_csv,
    export_to_workbook,
    find_coach_conflicts,
    generate_schedule,
    load_from_workbook,
    load_generic_spring_sample,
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
                "Guidelines",
                "What-If & Q&A",
                "Audit Log",
                "Admin",
            ]:
                assert expected in tab_labels, f"Missing tab {expected!r} in {tab_labels}"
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
    ]
    passed = 0
    for fn in tests:
        fn()
        passed += 1
        print(f"PASS: {fn.__name__}")
    print(f"\nALL {passed}/{len(tests)} V3 TESTS PASSED")
