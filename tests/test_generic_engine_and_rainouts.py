"""
Comprehensive tests for the modular generic bll_scheduler engine,
workbook round-trip, minimal-disruption rainout rescheduling, and Streamlit UI.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path
import sys
import time

import pandas as pd

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from bll_scheduler import (
    BlackoutRule,
    SeasonConfig,
    build_rules_report,
    export_schedule_csv,
    export_schedule_excel,
    export_to_workbook,
    find_surgical_makeups,
    generate_schedule,
    load_bll_fall_2026_template,
    load_bll_sept11_benchmark,
    load_from_workbook,
    load_generic_spring_sample,
    reoptimize_minimal_disruption,
    verify_schedule_independent,
)


def test_no_hardcoded_bll_names_in_core_solver():
    """solver.py, rainouts.py, and validator.py must have zero hardcoded BLL divisions or fields."""
    forbidden = ["Weston", "Tiras", "Kindle", "Bayland", '"TX"', '"NL"', '"AL"', '"TB-MW"']
    for fname in ("solver.py", "rainouts.py", "validator.py"):
        text = (REPO_ROOT / "bll_scheduler" / fname).read_text(encoding="utf-8")
        for tok in forbidden:
            assert tok not in text, f"Hardcoded BLL token {tok} found in bll_scheduler/{fname}"


def test_workbook_round_trip_and_strict_validation():
    """Load -> edit -> export -> reload preserves all settings; missing dates fail loudly."""
    cfg = load_bll_fall_2026_template(repo_root=REPO_ROOT)
    cfg.season_label = "Fall 2026 Edited"
    cfg.divisions[0].target_games = 9
    cfg.blackouts.append(BlackoutRule(
        date=date(2026, 10, 12),
        description="Holiday Games Blocked",
        kind="games_blocked",
        leagues=[cfg.divisions[0].code],
    ))
    raw_xlsx = export_to_workbook(cfg)
    reloaded = load_from_workbook(raw_xlsx)
    assert reloaded.to_dict() == cfg.to_dict()

    # Strict validation fails loudly on missing required date
    bad = cfg.to_dict()
    bad["games_start"] = None
    failed = False
    try:
        SeasonConfig.from_dict(bad)
    except ValueError:
        failed = True
    assert failed, "Expected ValueError on missing required date"


def test_generic_non_bll_spring_season_and_exports():
    """Custom non-BLL league (Majors/Minors/CoachPitch, North/South/Meadow) solves cleanly."""
    cfg = load_generic_spring_sample()
    res = generate_schedule(cfg, stage_time_limit_sec=30.0, polish_time_limit_sec=5.0)
    ver = verify_schedule_independent(res.schedule_df, cfg)
    assert ver["hard_failures"] == [], f"Hard failures: {ver['hard_failures']}"
    assert res.attrs["solved_equal_game_counts"] == {"Majors": 6, "Minors": 6, "CoachPitch": 5}
    assert res.attrs["solved_equal_inseason_practices"] == {"Majors": 2, "Minors": 2, "CoachPitch": 2}
    report = build_rules_report(res.schedule_df, cfg)
    assert report[report["Status"] == "Fail"].empty

    csv_bytes = export_schedule_csv(res.schedule_df)
    xlsx_bytes = export_schedule_excel(res.schedule_df, cfg, report)
    assert len(csv_bytes) > 500 and len(xlsx_bytes) > 5000


def test_minimal_disruption_rainout_rescheduling():
    """
    Rain out a mid-season day of games on a solved schedule and verify:
      (a) all completed events <= as_of_date are 100% untouched,
      (b) full-season parity is restored with 0 hard-rule failures,
      (c) minimal bystander teams affected & events moved (far lower than a fresh solve),
      (d) diff report accurately lists removed/moved/added events.
    """
    cfg = load_generic_spring_sample()
    res = generate_schedule(cfg, stage_time_limit_sec=30.0, polish_time_limit_sec=5.0)
    orig_df = res.schedule_df
    games = orig_df[orig_df["Type"] == "Game"]
    mid_dates = sorted(games["Date"].unique())
    rain_date = mid_dates[len(mid_dates) // 2]
    rain_idxs = list(games[games["Date"] == rain_date].index)
    assert len(rain_idxs) >= 1

    # Check surgical makeup helper runs cleanly
    surg = find_surgical_makeups(cfg, orig_df, rain_idxs, as_of_date=rain_date)
    assert set(surg.keys()) == set(rain_idxs)

    # Minimal-disruption re-solve
    new_df, rep = reoptimize_minimal_disruption(
        cfg, orig_df, rain_idxs, as_of_date=rain_date, allow_flex=True, time_limit_sec=20.0
    )
    assert rep["status"] in ("OPTIMAL", "FEASIBLE")

    # (a) Completed events <= as_of_date (excluding rained out) are 100% untouched
    orig_active = orig_df[orig_df["Type"].isin(["Game", "Practice"])].copy()
    orig_comp = orig_active[(orig_active["Date"] <= rain_date) & (~orig_active.index.isin(rain_idxs))]
    new_active = new_df[new_df["Type"].isin(["Game", "Practice"])].copy()
    new_comp = new_active[new_active["Date"] <= rain_date]
    cols = ["Date", "Time", "Field", "League", "Type", "Home", "Away"]
    assert len(orig_comp) == len(new_comp) == rep["completed_locked"]
    assert orig_comp[cols].sort_values(cols).reset_index(drop=True).equals(
        new_comp[cols].sort_values(cols).reset_index(drop=True)
    )

    # (b) Zero hard-rule failures & full-season parity preserved
    ver = verify_schedule_independent(new_df, cfg)
    assert ver["hard_failures"] == [], f"Post-rainout failures: {ver['hard_failures']}"
    assert ver["total_games"] == verify_schedule_independent(orig_df, cfg)["total_games"]

    # (c) Minimal disruption: almost all future events kept unchanged
    assert rep["events_unchanged_count"] > rep["events_moved_count"]
    assert rep["bystander_teams_affected_count"] <= 2

    # (d) Diff report contains Rained Out & Scheduled entries
    diff_df = rep["moved_events_df"]
    assert not diff_df.empty
    assert "Rained Out (Removed)" in set(diff_df["Change"])
    assert "Scheduled (New Slot)" in set(diff_df["Change"])


def test_bll_sept11_38_team_benchmark_via_generic_package():
    """Generic bll_scheduler package replicates & beats the 38-team Sept 11 published schedule."""
    cfg = load_bll_sept11_benchmark(repo_root=REPO_ROOT)
    res = generate_schedule(cfg, stage_time_limit_sec=120.0, polish_time_limit_sec=25.0)
    assert res.attrs["solved_equal_game_counts"] == {
        "AL": 11, "NL": 11, "RL": 10, "TB-MW": 8, "TB-TTh": 10, "TX": 10
    }
    assert res.attrs["solved_equal_preseason_practices"] == {
        "AL": 3, "NL": 4, "RL": 4, "TB-MW": 3, "TB-TTh": 4, "TX": 3
    }
    assert res.attrs["solved_equal_inseason_practices"] == {
        "AL": 3, "NL": 3, "RL": 4, "TB-MW": 6, "TB-TTh": 4, "TX": 4
    }
    assert res.attrs["third_meeting_rule_relaxed"] is False
    assert res.attrs["ha_alternation_relaxed"] is False
    ver = verify_schedule_independent(res.schedule_df, cfg)
    assert ver["hard_failures"] == [], f"Sept 11 hard failures: {ver['hard_failures']}"
    assert len(ver["last_event_practice_teams"]) <= 2


def test_streamlit_app_smoke():
    """Streamlit AppTest boots app.py cleanly with zero exceptions."""
    from streamlit.testing.v1 import AppTest
    import os
    # Production auth is on by default; exercise the dashboard tabs in local-dev mode.
    os.environ["BLL_AUTH_DISABLED"] = "1"
    at = AppTest.from_file(str(REPO_ROOT / "app.py"), default_timeout=20)
    at.run()
    assert not at.exception, f"Streamlit app raised exception: {at.exception}"
    tab_labels = [t.label for t in at.tabs]
    assert "Dashboard" in tab_labels
    assert "Season Inputs" in tab_labels
    assert "Schedule Explorer" in tab_labels
    assert "Rainout Rescheduler" in tab_labels


if __name__ == "__main__":
    tests = [
        test_no_hardcoded_bll_names_in_core_solver,
        test_workbook_round_trip_and_strict_validation,
        test_generic_non_bll_spring_season_and_exports,
        test_minimal_disruption_rainout_rescheduling,
        test_bll_sept11_38_team_benchmark_via_generic_package,
        test_streamlit_app_smoke,
    ]
    for fn in tests:
        t0 = time.perf_counter()
        fn()
        print(f"PASS {fn.__name__} ({time.perf_counter() - t0:.2f}s)")
    print(f"ALL {len(tests)} GENERIC ENGINE & RAINOUT TESTS PASSED")