"""
Tests for Stage 3 optimization (symmetry-free team-slot practices, allowed-date-only
practice streak automaton, exact parity/diversity bounds), soft/flex "last event must
be a game", league-specific blackout parsing & scoping, and end-to-end Fall 2026 solve.

Runnable with pytest or directly via:
    python tests/test_stage3_and_rules.py
"""

from collections import Counter, defaultdict
from datetime import date
import logging
import os
import sys
import time

import pandas as pd

logging.disable(logging.CRITICAL)

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

import bellaire_scheduler_app_CP_SAT_v2_REVISED2 as app


def _make_inputs(
    leagues_spec,
    practice_start,
    po_end,
    games_start,
    last_game,
    last_practice,
    allowed_days,
    blackouts_raw=None,
    eleven_wheel=False,
):
    """Build normalized inputs matching load_configuration()."""
    master_info = {
        "Season Type": "Fall",
        "Calendar Year": games_start.year,
        "Practice Start Date": practice_start.isoformat(),
        "Practice-Only Period Start": practice_start.isoformat(),
        "Practice-Only Period End": po_end.isoformat(),
        "Regular Games Start Date": games_start.isoformat(),
        "Last Regular-Season Game": last_game.isoformat(),
        "Last Practice Date": last_practice.isoformat(),
        "Season End Date": max(last_game, last_practice).isoformat(),
        "_11th_wheel": eleven_wheel,
        "_league_targets": {
            lg: {"games": spec["games"], "practices": spec["practices"]}
            for lg, spec in leagues_spec.items()
        },
    }
    league_infos = {}
    team_rows = []
    for lg, spec in leagues_spec.items():
        league_infos[lg] = {
            "Practice Start Date": practice_start.isoformat(),
            "Practice-Only Period Start": practice_start.isoformat(),
            "Practice-Only Period End": po_end.isoformat(),
            "Regular Games Start Date": games_start.isoformat(),
            "Last Regular-Season Game": last_game.isoformat(),
            "Last Practice Date": last_practice.isoformat(),
            "Regular Season Games (per team)": spec["games"],
            "Practices after practice-only (per team)": spec["practices"],
        }
        for i in range(1, spec["n_teams"] + 1):
            team_rows.append({"League": lg, "Team Name": f"{lg}_T{i}"})
    teams_df = pd.DataFrame(team_rows)
    master_n, league_n, blackouts, _ = app.validate_and_normalize_dates(
        master_info, league_infos, blackouts_raw or [], default_year=games_start.year
    )
    # Preserve _11th_wheel and _league_targets across normalization
    master_n["_11th_wheel"] = eleven_wheel
    master_n["_league_targets"] = master_info["_league_targets"]
    return master_n, league_n, teams_df, blackouts, allowed_days


def test_team_slot_practice_equivalence_and_zero_overlaps():
    """
    Verify symmetry-free team-slot practice variables produce valid 2-team practices,
    equal counts per team, zero doubleheaders, and zero physical field overlaps.
    """
    ad = {
        "AL": {d: (d in (0, 2)) for d in range(7)},  # Mon/Wed
    }
    mi, li, tdf, bo, ad = _make_inputs(
        {"AL": {"n_teams": 4, "games": 3, "practices": 3}},
        practice_start=date(2026, 8, 31),
        po_end=date(2026, 9, 4),          # Mon Aug 31, Wed Sep 2 -> 2 preseason dates
        games_start=date(2026, 9, 7),
        last_game=date(2026, 9, 28),      # 7 Mon/Wed dates
        last_practice=date(2026, 9, 28),
        allowed_days=ad,
    )
    sched = app.generate_advanced_schedule(mi, li, tdf, bo, ad)
    assert sched.attrs["primary_optima_proven"] is True
    assert sched.attrs["solved_equal_game_counts"]["AL"] == 3
    assert sched.attrs["solved_equal_preseason_practices"]["AL"] == 2
    assert sched.attrs["solved_equal_inseason_practices"]["AL"] == 3

    pracs = sched[sched["Type"] == "Practice"]
    assert len(pracs) == (4 * (2 + 3)) // 2  # 10 two-team practices
    for _, r in pracs.iterrows():
        assert r["Home"] and r["Away"] and r["Home"] != r["Away"]
        assert r["League"] == "AL"
        assert "90-min practice" in str(r["Notes"])

    report = app.build_rules_report(sched, tdf, mi, ad, bo)
    fails = report[report["Status"] == "Fail"]
    assert fails.empty, f"Unexpected rule failures:\n{fails}"


def test_allowed_date_streak_automaton_exactness():
    """
    Verify that skipping non-play days in the in-season practice streak automaton
    still strictly enforces max 3 consecutive in-season practices across gaps of
    non-allowed days.
    With 1 game and 4 in-season practices across 5 Mon/Wed dates (15 calendar days),
    the ONLY valid schedules place the 1 game on date 2, 3, or 4 (never date 1 or 5,
    which would create 4 consecutive practices).
    """
    ad = {"AL": {d: (d in (0, 2)) for d in range(7)}}  # Mon/Wed only
    mi, li, tdf, bo, ad = _make_inputs(
        {"AL": {"n_teams": 2, "games": 1, "practices": 4}},
        practice_start=date(2026, 9, 7),
        po_end=date(2026, 9, 6),           # no preseason
        games_start=date(2026, 9, 7),
        last_game=date(2026, 9, 21),       # 5 Mon/Wed dates: Sep 7, 9, 14, 16, 21
        last_practice=date(2026, 9, 21),
        allowed_days=ad,
    )
    sched = app.generate_advanced_schedule(mi, li, tdf, bo, ad)
    assert sched.attrs["solved_equal_game_counts"]["AL"] == 1
    assert sched.attrs["solved_equal_inseason_practices"]["AL"] == 4

    ev = sched[sched["Type"].isin(["Game", "Practice"])].sort_values("Date")
    for team in ("AL_T1", "AL_T2"):
        tev = ev[(ev["Home"] == team) | (ev["Away"] == team)]
        streak = 0
        max_streak = 0
        for _, r in tev.iterrows():
            if r["Type"] == "Practice":
                streak += 1
                max_streak = max(max_streak, streak)
            else:
                streak = 0
        assert max_streak <= 3, f"{team} had {max_streak} consecutive practices"


def test_soft_last_event_is_game_passes_when_feasible():
    """
    When ending on a game is feasible, the soft/flex optimizer must achieve 0 teams
    ending on a practice without reducing equal game or practice counts.
    """
    ad = {"AL": {d: (d in (0, 2)) for d in range(7)}}
    mi, li, tdf, bo, ad = _make_inputs(
        {"AL": {"n_teams": 4, "games": 3, "practices": 2}},
        practice_start=date(2026, 9, 7),
        po_end=date(2026, 9, 6),
        games_start=date(2026, 9, 7),
        last_game=date(2026, 9, 23),       # 6 Mon/Wed dates
        last_practice=date(2026, 9, 23),
        allowed_days=ad,
    )
    sched = app.generate_advanced_schedule(mi, li, tdf, bo, ad)
    assert sched.attrs["last_event_practice_teams"] == 0
    assert sched.attrs["last_event_practice_team_list"] == []
    assert sched.attrs["last_event_game_optimal"] is True

    report = app.build_rules_report(sched, tdf, mi, ad, bo)
    row = report[report["Rule"] == "Last event is a game (soft/flex)"].iloc[0]
    assert row["Status"] == "Pass"


def test_soft_last_event_is_game_relaxes_gracefully_when_infeasible():
    """
    When ending on a game is mathematically impossible (here: final date Sep 21 is a
    practices-only blackout and every team needs 3 games + 2 practices across 5 dates,
    so every team MUST practice on Sep 21 after its last game), the solver must NOT fail
    or reduce game/practice counts — it must gracefully relax and report the exceptions.
    """
    ad = {"AL": {d: (d in (0, 2)) for d in range(7)}}
    mi, li, tdf, bo, ad = _make_inputs(
        {"AL": {"n_teams": 4, "games": 3, "practices": 2}},
        practice_start=date(2026, 9, 7),
        po_end=date(2026, 9, 6),
        games_start=date(2026, 9, 7),
        last_game=date(2026, 9, 21),       # 5 Mon/Wed dates: Sep 7, 9, 14, 16, 21
        last_practice=date(2026, 9, 21),
        allowed_days=ad,
        blackouts_raw=[
            {"date_raw": "2026-09-21", "applies_to": "All Leagues", "description": "Practices only (no games)"},
        ],
    )
    sched = app.generate_advanced_schedule(mi, li, tdf, bo, ad)
    # Hard counts preserved!
    assert sched.attrs["solved_equal_game_counts"]["AL"] == 3
    assert sched.attrs["solved_equal_inseason_practices"]["AL"] == 2
    # Soft constraint relaxed cleanly for all 4 teams
    assert sched.attrs["last_event_practice_teams"] == 4
    assert len(sched.attrs["last_event_practice_team_list"]) == 4

    report = app.build_rules_report(sched, tdf, mi, ad, bo)
    fails = report[report["Status"] == "Fail"]
    assert fails.empty, f"Soft relaxation should never cause a Fail row:\n{fails}"
    row = report[report["Rule"] == "Last event is a game (soft/flex)"].iloc[0]
    assert row["Status"] == "Optimized"
    assert "4 team(s) end on a practice" in row["Detail"]


def test_league_specific_blackout_parsing_and_scoping():
    """
    Verify:
      1. parse_blackouts_from_overview recognizes the 'Leagues?' column header.
      2. A TX-only full blackout and TX-only practices-only blackout block TX ONLY
         and never bleed into NL.
      3. generate_advanced_schedule schedules NL on the TX-only blackout date while
         keeping TX completely off it, and build_rules_report passes.
    """
    # 1. Header parsing with 'Leagues?'
    overview_df = pd.DataFrame([
        ["BLACKOUT & NO-EVENT DATES", None, None],
        ["Date", "Description / Reason", "Leagues?"],
        ["2026-09-14", "No games or practices.", "TX"],
        ["2026-09-16", "Practices only.", "Texas League"],
        ["2026-09-21", "No games or practices.", "All Leagues"],
    ])
    parsed = app.parse_blackouts_from_overview(overview_df)
    assert len(parsed) == 3
    assert parsed[0]["applies_to"] == "TX"
    assert parsed[1]["applies_to"] == "Texas League"
    assert parsed[2]["applies_to"] == "All Leagues"

    # 2. Per-league normalization & date_blocks_event scoping
    ad = {
        "TX": {d: (d in (0, 2)) for d in range(7)},  # Mon/Wed
        "NL": {d: (d in (0, 2)) for d in range(7)},  # Mon/Wed (same days to test isolation!)
    }
    mi, li, tdf, bo, ad = _make_inputs(
        {
            "TX": {"n_teams": 4, "games": 2, "practices": 1},
            "NL": {"n_teams": 4, "games": 3, "practices": 0},
        },
        practice_start=date(2026, 9, 14),
        po_end=date(2026, 9, 13),
        games_start=date(2026, 9, 14),
        last_game=date(2026, 9, 23),       # 4 Mon/Wed dates: Sep 14, 16, 21, 23
        last_practice=date(2026, 9, 23),
        allowed_days=ad,
        blackouts_raw=parsed,
    )
    # Sep 14 is TX-only full blackout
    assert app.date_blocks_event(date(2026, 9, 14), "Game", mi, bo, league="TX") is True
    assert app.date_blocks_event(date(2026, 9, 14), "Practice", mi, bo, league="TX") is True
    assert app.date_blocks_event(date(2026, 9, 14), "Game", mi, bo, league="NL") is False
    assert app.date_blocks_event(date(2026, 9, 14), "Practice", mi, bo, league="NL") is False

    # Sep 16 is TX-only practices-only blackout
    assert app.date_blocks_event(date(2026, 9, 16), "Game", mi, bo, league="TX") is True
    assert app.date_blocks_event(date(2026, 9, 16), "Practice", mi, bo, league="TX") is False
    assert app.date_blocks_event(date(2026, 9, 16), "Game", mi, bo, league="NL") is False

    # Sep 21 is global full blackout
    assert app.date_blocks_event(date(2026, 9, 21), "Game", mi, bo, league="TX") is True
    assert app.date_blocks_event(date(2026, 9, 21), "Game", mi, bo, league="NL") is True

    # 3. Full solve: NL has 3 games across the 3 non-global-blackout dates (Sep 14, 16, 23),
    #    so NL MUST play on Sep 14 and Sep 16! Meanwhile TX must have 0 events on Sep 14
    #    and 0 games on Sep 16!
    sched = app.generate_advanced_schedule(mi, li, tdf, bo, ad)
    ev = sched[sched["Type"].isin(["Game", "Practice"])].copy()
    ev["Date"] = pd.to_datetime(ev["Date"]).dt.date

    assert sched.attrs["solved_equal_game_counts"]["NL"] == 3
    assert len(ev[(ev["League"] == "NL") & (ev["Date"] == date(2026, 9, 14))]) > 0
    assert len(ev[(ev["League"] == "TX") & (ev["Date"] == date(2026, 9, 14))]) == 0
    assert len(ev[(ev["League"] == "TX") & (ev["Date"] == date(2026, 9, 16)) & (ev["Type"] == "Game")]) == 0
    assert len(ev[ev["Date"] == date(2026, 9, 21)]) == 0

    report = app.build_rules_report(sched, tdf, mi, ad, bo)
    fails = report[report["Status"] == "Fail"]
    assert fails.empty, f"Unexpected rule failures with league-specific blackouts:\n{fails}"


def test_fall_2026_end_to_end_full_solve():
    """
    Full end-to-end regression test on the real Fall 2026 workbook through ALL stages.
    """
    wb = os.path.join(REPO_ROOT, "inputs", "Bellaire_Little_League_Season_Configuration_Template.xlsx")
    assert os.path.exists(wb)
    with open(wb, "rb") as f:
        ok, mi, li, tdf, bo, dr, ad = app.load_configuration(f)
    assert ok

    t0 = time.perf_counter()
    sched = app.generate_advanced_schedule(mi, li, tdf, bo, ad)
    elapsed = time.perf_counter() - t0

    assert sched.attrs["primary_optima_proven"] is True
    assert sched.attrs["third_meeting_rule_relaxed"] is False
    assert sched.attrs["premature_third_violations"] == 0
    assert sched.attrs["solved_equal_game_counts"] == {"AL": 11, "NL": 11, "RL": 7, "TX": 8}
    assert sched.attrs["solved_equal_preseason_practices"] == {"AL": 3, "NL": 4, "RL": 4, "TX": 2}
    assert sched.attrs["solved_equal_inseason_practices"] == {"AL": 3, "NL": 3, "RL": 7, "TX": 3}
    assert sched.attrs["unique_matchups"] == 102
    assert sched.attrs["last_event_practice_teams"] == 0
    assert elapsed < 180.0, f"End-to-end Fall 2026 solve regressed to {elapsed:.1f}s"

    report = app.build_rules_report(sched, tdf, mi, ad, bo)
    fails = report[report["Status"] == "Fail"]
    assert fails.empty, f"Hard rule failures in Fall 2026 schedule:\n{fails}"


if __name__ == "__main__":
    tests = [
        test_team_slot_practice_equivalence_and_zero_overlaps,
        test_allowed_date_streak_automaton_exactness,
        test_soft_last_event_is_game_passes_when_feasible,
        test_soft_last_event_is_game_relaxes_gracefully_when_infeasible,
        test_league_specific_blackout_parsing_and_scoping,
        test_fall_2026_end_to_end_full_solve,
    ]
    for fn in tests:
        t0 = time.perf_counter()
        fn()
        print(f"PASS {fn.__name__} ({time.perf_counter() - t0:.2f}s)")
    print(f"ALL {len(tests)} TESTS PASSED")
