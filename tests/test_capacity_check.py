"""Pre-solve capacity check tests."""
import copy
import time
from datetime import date
from pathlib import Path

import pytest

from bll_scheduler.capacity import IMPOSSIBLE, OK, FieldMinimum, check_capacity
from bll_scheduler.config import (
    ScrimmageRule,
    load_bll_fall_2026_template,
    load_bll_sept11_benchmark,
    load_from_workbook,
    load_generic_spring_sample,
)

REPO = Path(__file__).resolve().parents[1]
SPRING_2027 = REPO / "inputs" / "Bellaire_Little_League_Spring_2027_Configuration.xlsx"


@pytest.mark.parametrize("loader", [load_bll_fall_2026_template, load_bll_sept11_benchmark, load_generic_spring_sample])
def test_benchmarks_have_no_impossible_items(loader):
    report = check_capacity(loader())
    assert report.impossible == [], [f.line() for f in report.impossible]
    assert report.findings


def test_synthetic_too_many_targets_reports_impossible_with_numbers():
    cfg = load_generic_spring_sample()
    div = cfg.divisions[0]
    div.target_games = 40
    div.target_inseason_practices = 40
    report = check_capacity(cfg)
    hits = [f for f in report.impossible if f.scope == div.code and f.category == "team_days"]
    assert hits, report.to_text()
    f = hits[0]
    assert f.needed == 80
    assert f.needed > f.available
    assert str(int(f.available)) in f.message
    assert "80" in f.message
    assert "impossible as entered" in f.message


def test_single_night_scrimmage_with_too_few_slots_is_flagged():
    cfg = load_from_workbook(SPRING_2027)
    # Without overflow game fields, AL (10 teams => 5 games) on a single Monday night has only 4 slots.
    for d in cfg.divisions:
        if d.code == "AL":
            d.overflow_game_fields = []
    cfg.scrimmages = [
        ScrimmageRule(league="AL", count=1, window_start=date(2027, 2, 8), window_end=date(2027, 2, 8))
        if s.league == "AL" else s
        for s in cfg.scrimmages
    ]
    report = check_capacity(cfg)
    flagged = [
        f for f in report.findings
        if f.category == "window" and "AL" in f.scope and f.needed > f.available
    ]
    assert flagged, report.to_text()
    f = flagged[0]
    assert f.severity == IMPOSSIBLE
    assert f.needed == 5
    assert f.available == 4


def test_spring_2027_runtime_under_5s_and_flags_known_tight_spots():
    cfg = load_from_workbook(SPRING_2027)
    t0 = time.perf_counter()
    report = check_capacity(cfg)
    assert time.perf_counter() - t0 < 5.0
    text = report.to_text()
    assert "RL" in text
    # Dec 30, 2026: Rookie stays at 10 games / 10 practices even though Saturday-only
    # games leave only 7 playable Saturdays (capacity reports Impossible; target unchanged).
    # AL scrimmage window is Mon 2/8-Tue 2/9, so the old single-night Tight flag is gone.
    rl = report.division_details["RL"]
    assert rl["inseason_practice_target"] == 10
    assert rl["official_games"] == 10
    # Dec 30, 2026 final: Rookie weekday games allowed from 3/29, so RL 10 games/10 practices is feasible (Tight, not Impossible).
    assert not any(
        f.severity == "Impossible" and f.scope == "RL"
        for f in report.findings
    )
    assert not any(
        "Scrimmage window Mon 2/8 for AL" in f.message
        for f in report.findings
    )
    # Tiras/Weston game group shared by AL/NL stays tight.
    assert any(f.category == "game_slots" and f.severity == "Tight" and "Weston" in f.scope for f in report.findings)


def test_generate_schedule_attaches_capacity_report_first():
    from bll_scheduler.solver import generate_schedule
    cfg = load_generic_spring_sample()
    res = generate_schedule(cfg)
    assert res.capacity_report is not None
    assert res.capacity_report.overall in (OK, "Tight", IMPOSSIBLE)
    assert "capacity_check" in res.stage_timings
    assert "capacity_report" in res.schedule_df.attrs


def test_rules_report_starts_with_capacity_check():
    from bll_scheduler.solver import generate_schedule
    from bll_scheduler.validator import build_rules_report
    cfg = load_generic_spring_sample()
    res = generate_schedule(cfg)
    rr = build_rules_report(res.schedule_df, cfg)
    assert rr.iloc[0]["Rule"] == "Pre-Solve Capacity Check"


def test_field_minimum_hook_reports_secondary_field():
    cfg = load_from_workbook(SPRING_2027)
    report = check_capacity(
        cfg,
        extra_game_fields_by_league={"TX": ["Weston"]},
        field_minimums=[FieldMinimum(league="TX", field="Weston", min_games_per_team=1)],
    )
    assert any(f.category == "field_minimum" and f.scope == "TX@Weston" for f in report.findings)
    assert any("Weston" in g["secondary_fields"] for g in report.game_field_groups)
