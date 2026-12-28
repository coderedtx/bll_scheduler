"""
Tests for ordered flex-rule support and the 38-team Sept 11 published Fall 2026
Bellaire Little League replication benchmark.

Runnable with pytest or directly via:
    python tests/test_sept11_replication.py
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
            "Season End Date": max(last_game, last_practice).isoformat(),
            "Regular Season Games (per team)": spec["games"],
            "Practices after practice-only (per team)": spec["practices"],
        }
        for i in range(1, spec["n_teams"] + 1):
            team_rows.append({"League": lg, "Team Name": f"{lg} Team {i}"})
    teams_df = pd.DataFrame(team_rows)
    master_info, league_infos, blackouts, _ = app.validate_and_normalize_dates(
        master_info, league_infos, blackouts_raw or [], default_year=games_start.year
    )
    return master_info, league_infos, teams_df, blackouts, allowed_days


def test_flex_rules_stay_inactive_when_strict_meets_targets():
    """
    When strict primary rules already achieve all configured game and practice
    targets, enabling flex_rules must NOT activate any flex lever.
    """
    ad = {"AL": {d: (d in (0, 2)) for d in range(7)}}
    mi, li, tdf, bo, ad = _make_inputs(
        {"AL": {"n_teams": 4, "games": 3, "practices": 1}},
        practice_start=date(2026, 9, 7),
        po_end=date(2026, 9, 9),       # 2 pre dates: Sep 7, Sep 9
        games_start=date(2026, 9, 14),
        last_game=date(2026, 9, 28),   # 5 in-season Mon/Wed dates
        last_practice=date(2026, 9, 28),
        allowed_days=ad,
    )
    sched = app.generate_advanced_schedule(mi, li, tdf, bo, ad, flex_rules={"enabled": True})
    assert sched.attrs["solved_equal_game_counts"]["AL"] == 3
    assert sched.attrs["solved_equal_preseason_practices"]["AL"] == 2
    assert sched.attrs["solved_equal_inseason_practices"]["AL"] == 1
    assert sched.attrs["flex_rules_activated"] == []
    assert sched.attrs["overflow_games_used"] == {}
    assert sched.attrs["overflow_practices_used"] == {}
    assert sched.attrs["solo_practices_used"] == {}
    assert sched.attrs["ha_alternation_relaxed"] is False

    report = app.build_rules_report(sched, tdf, mi, ad, bo)
    assert report[report["Status"] == "Fail"].empty
    flex_row = report[report["Rule"] == "Ordered flex levers"].iloc[0]
    assert flex_row["Status"] == "Pass"


def test_ordered_overflow_game_flex_unlocks_only_when_needed():
    """
    10-team TX on 2 Mon/Wed dates has 2 primary fields * 2 times = 4 games/night
    = 8 games total -> strict cap = 1 game/team (5 games), short of target 2.
    With overflow_game_fields={"TX": ["Tiras"]}, TX unlocks Tiras to reach 2
    games/team (10 games total) using the minimum 2 overflow games on Tiras.
    """
    ad = {"TX": {d: (d in (0, 2)) for d in range(7)}}
    mi, li, tdf, bo, ad = _make_inputs(
        {"TX": {"n_teams": 10, "games": 2, "practices": 0}},
        practice_start=date(2026, 9, 14),
        po_end=date(2026, 9, 13),
        games_start=date(2026, 9, 14),
        last_game=date(2026, 9, 16),   # 2 Mon/Wed dates -> 8 primary slots (need 10)
        last_practice=date(2026, 9, 16),
        allowed_days=ad,
    )
    # Strict first: capped at 1 game/team (parity-valid: 10*1=10 even)
    strict_sched = app.generate_advanced_schedule(mi, li, tdf, bo, ad)
    assert strict_sched.attrs["solved_equal_game_counts"]["TX"] == 1
    assert strict_sched.attrs["flex_rules_activated"] == []

    # With ordered overflow game flex: reaches target 2 games/team with exact minimum 2 Tiras games
    flex_sched = app.generate_advanced_schedule(
        mi, li, tdf, bo, ad,
        flex_rules={"overflow_game_fields": {"TX": ["Tiras"]}},
    )
    assert flex_sched.attrs["solved_equal_game_counts"]["TX"] == 2
    assert "overflow_game_fields" in flex_sched.attrs["flex_rules_activated"]
    assert flex_sched.attrs["overflow_games_used"].get("TX") == 2

    report = app.build_rules_report(flex_sched, tdf, mi, ad, bo)
    assert report[report["Status"] == "Fail"].empty


def test_generic_solo_practice_flex_for_odd_team_league():
    """
    A 3-team TB-MW league cannot achieve odd practice counts (3 preseason) or
    in-season practices alongside games under strict 2-team-only practice rules.
    With solo_practices_odd_leagues + practice_window_alignment enabled, it hits
    full preseason & in-season targets cleanly.
    """
    ad = {"TB-MW": {d: (d in (0, 2)) for d in range(7)}}
    mi, li, tdf, bo, ad = _make_inputs(
        {"TB-MW": {"n_teams": 3, "games": 2, "practices": 1}},
        practice_start=date(2026, 9, 7),
        po_end=date(2026, 9, 9),       # 2 pre dates
        games_start=date(2026, 9, 14),
        last_game=date(2026, 9, 21),   # 3 in-season Mon/Wed dates -> 2 games + 1 practice
        last_practice=date(2026, 9, 21),
        allowed_days=ad,
    )
    flex_sched = app.generate_advanced_schedule(
        mi, li, tdf, bo, ad,
        flex_rules={"practice_window_alignment": True, "solo_practices_odd_leagues": True},
    )
    assert flex_sched.attrs["solved_equal_game_counts"]["TB-MW"] == 2
    assert flex_sched.attrs["solved_equal_preseason_practices"]["TB-MW"] == 2
    assert flex_sched.attrs["solved_equal_inseason_practices"]["TB-MW"] == 1
    assert "solo_practices_odd_leagues" in flex_sched.attrs["flex_rules_activated"]
    assert flex_sched.attrs["solo_practices_used"].get("TB-MW", 0) >= 3

    report = app.build_rules_report(flex_sched, tdf, mi, ad, bo)
    assert report[report["Status"] == "Fail"].empty


def test_sept11_38_team_fall_2026_replication_benchmark():
    """
    Full 38-team Sept 11 published Fall 2026 Bellaire Little League replication
    benchmark using ordered flex rules.

    Verifies that our solver matches 100% of published game & practice counts across
    all 6 leagues while BEATING BLL's published plan on physical overlaps (0 vs 1),
    chronological home/away alternation (0 vs 37 broken pairs), home/away balance,
    and teams ending on a practice (2 vs 10).
    """
    wb = os.path.join(REPO_ROOT, "inputs", "Bellaire_Little_League_Season_Configuration_Template.xlsx")
    with open(wb, "rb") as f:
        ok, master_info, league_infos, _, blackouts, _, allowed_days = app.load_configuration(f)
    assert ok

    teams_38 = pd.DataFrame([
        # TX League (11)
        *[{"League": "TX", "Team Name": t} for t in [
            "TX AZ Wildcats", "TX Aggies", "TX Auburn Tigers", "TX Boilermakers",
            "TX Clemson Tigers", "TX Cougars", "TX KY Wildcats", "TX Longhorns",
            "TX Nittany Lions", "TX Spartans", "TX Wolverines",
        ]],
        # National League (8)
        *[{"League": "NL", "Team Name": t} for t in [
            "NL Astros", "NL Braves", "NL Cardinals", "NL Marlins",
            "NL Mets", "NL Padres", "NL Pirates", "NL Rockies",
        ]],
        # American League (6)
        *[{"League": "AL", "Team Name": t} for t in [
            "AL Astros", "AL Blue Jays", "AL Mariners", "AL Rangers",
            "AL Red Sox", "AL White Sox",
        ]],
        # Rookie Ball (6)
        *[{"League": "RL", "Team Name": t} for t in [
            "Rookie Angels", "Rookie Astros", "Rookie Athletics",
            "Rookie Rangers", "Rookie Rockies", "Rookie Yankees",
        ]],
        # Tee Ball MW (3)
        *[{"League": "TB-MW", "Team Name": t} for t in [
            "Tee Ball Astros", "Tee Ball Dodgers", "Tee Ball Marlins",
        ]],
        # Tee Ball TTh (4)
        *[{"League": "TB-TTh", "Team Name": t} for t in [
            "Tee Ball Cardinals", "Tee Ball Mets", "Tee Ball Pirates", "Tee Ball Rays",
        ]],
    ])
    assert len(teams_38) == 38

    targets = {
        "TX": (10, 4),
        "NL": (11, 3),
        "AL": (11, 3),
        "RL": (10, 4),
        "TB-MW": (8, 6),
        "TB-TTh": (10, 4),
    }
    m_info = dict(master_info)
    m_info["_league_targets"] = {lg: {"games": g, "practices": p} for lg, (g, p) in targets.items()}
    l_infos = {lg: dict(info) for lg, info in league_infos.items()}
    for lg, (g, p) in targets.items():
        l_infos.setdefault(lg, {})
        l_infos[lg]["Regular Season Games (per team)"] = g
        l_infos[lg]["Practices after practice-only (per team)"] = p

    lbk = {k: dict(v) for k, v in (m_info.get("_league_blackout_kinds") or {}).items()}
    lbk.setdefault("NL", {})[date(2026, 9, 22)] = "games_blocked"
    lbk.setdefault("RL", {})[date(2026, 9, 22)] = "games_blocked"
    m_info["_league_blackout_kinds"] = lbk

    ad = {k: dict(v) for k, v in allowed_days.items()}
    ad["TB-MW"] = {0: True, 1: False, 2: True, 3: False, 4: False, 5: False, 6: False}
    ad["TB-TTh"] = {0: False, 1: True, 2: False, 3: True, 4: False, 5: False, 6: False}

    sched = app.generate_advanced_schedule(
        m_info, l_infos, teams_38, blackouts, ad,
        flex_rules={"enabled": True},
    )

    # Exact match on all 6 leagues' published game & practice counts
    assert sched.attrs["solved_equal_game_counts"] == {
        "AL": 11, "NL": 11, "RL": 10, "TB-MW": 8, "TB-TTh": 10, "TX": 10
    }
    assert sched.attrs["solved_equal_preseason_practices"] == {
        "AL": 3, "NL": 4, "RL": 4, "TB-MW": 3, "TB-TTh": 4, "TX": 3
    }
    assert sched.attrs["solved_equal_inseason_practices"] == {
        "AL": 3, "NL": 3, "RL": 4, "TB-MW": 6, "TB-TTh": 4, "TX": 4
    }

    # Strict rules preserved (beats published Sept 11 plan!)
    assert sched.attrs["primary_optima_proven"] is True
    assert sched.attrs["third_meeting_rule_relaxed"] is False
    assert sched.attrs["premature_third_violations"] == 0
    assert sched.attrs["ha_alternation_relaxed"] is False
    assert sched.attrs["ha_alternation_violations"] == 0
    assert sched.attrs["last_event_practice_teams"] <= 2

    # Independent verification of premature 3rds and H/A alternation
    assert len(app.find_third_before_coverage_violations(sched, teams_38)) == 0
    games = sched[sched["Type"] == "Game"].copy()
    games["Date"] = pd.to_datetime(games["Date"]).dt.date
    for lg, grp in games.groupby("League"):
        grp = grp.sort_values(["Date", "Time"])
        hist = defaultdict(list)
        for _, r in grp.iterrows():
            hist[tuple(sorted([r["Home"], r["Away"]]))].append(r["Home"])
        for pair, homes in hist.items():
            for a, b in zip(homes, homes[1:]):
                assert a != b, f"H/A alternation violated in {lg} for {pair}: {homes}"

    # Zero Fail rows in rules report
    report = app.build_rules_report(sched, teams_38, m_info, ad, blackouts)
    fails = report[report["Status"] == "Fail"]
    assert fails.empty, f"Unexpected Fail rows in Sept 11 benchmark:\n{fails}"


if __name__ == "__main__":
    tests = [
        test_flex_rules_stay_inactive_when_strict_meets_targets,
        test_ordered_overflow_game_flex_unlocks_only_when_needed,
        test_generic_solo_practice_flex_for_odd_team_league,
        test_sept11_38_team_fall_2026_replication_benchmark,
    ]
    for fn in tests:
        t0 = time.perf_counter()
        fn()
        print(f"PASS {fn.__name__} ({time.perf_counter() - t0:.2f}s)")
    print(f"ALL {len(tests)} TESTS PASSED")
