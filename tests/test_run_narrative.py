"""Tests for the generic Dashboard run summary."""
from __future__ import annotations

import copy
from pathlib import Path

import pandas as pd
import pytest

from bll_scheduler import soft_flex as sf
from bll_scheduler.capacity import check_capacity
from bll_scheduler.config import ScrimmageRule, load_generic_spring_sample
from bll_scheduler.narrative import RunNarrative, build_run_narrative
from bll_scheduler.solver import generate_schedule
from bll_scheduler.validator import verify_schedule_independent

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def solved():
    cfg = load_generic_spring_sample()
    res = generate_schedule(cfg, stage_time_limit_sec=5.0, polish_time_limit_sec=2.0)
    return cfg, res


def test_generic_sample_solve(solved):
    cfg, res = solved
    n = build_run_narrative(res.schedule_df, cfg)
    assert isinstance(n, RunNarrative)
    assert "0 hard rule violations" in n.headline
    assert " in " in n.headline
    assert "Every league hit its game target" in n.headline
    assert 3 <= len(n.bullets) <= 5
    assert n.headline in n.markdown and n.headline in n.plain_text
    assert "**" not in n.plain_text
    assert "primary fields" in n.plain_text
    assert "Every league hit its in-season practice target" in n.plain_text


def test_shortfalls_and_soft_flex(solved):
    base, res = solved
    cfg = copy.deepcopy(base)
    df = res.schedule_df.copy()
    d0, d1 = cfg.divisions[0], cfg.divisions[1]
    d0.name = "Sunrise League"
    d0.target_games = 30
    d0.target_inseason_practices = 12
    cfg.scrimmages = [
        ScrimmageRule(league=d0.code, count=1, window_start=cfg.practice_start, window_end=cfg.practice_only_end)
    ]
    d0.overflow_game_fields = ["Backup Field"]
    d0.overflow_practice_fields = ["Backup Field@5:00pm"]

    # Move one game and one practice to a backup field to exercise overflow reporting.
    for typ in ("Game", "Practice"):
        idx = df.index[(df["League"] == d0.code) & (df["Type"] == typ)][0]
        df.at[idx, "Field"] = "Backup Field"

    cfg.soft_flex_rules = [
        sf.SoftFlexRule(rule=sf.PRACTICES, league=d0.code, setting_min="10", min_value=10),
        sf.SoftFlexRule(rule=sf.FIELD_MIN, league=d0.code, field_name="Backup Field", min_value=1),
        sf.SoftFlexRule(
            rule=sf.WEEKNIGHT, league=d0.code, mode_toggle=sf.WEEKNIGHT_MODES[0],
            allowed_nights=[0, 1, 2, 3, 4], counts="All activities",
        ),
        sf.SoftFlexRule(
            rule=sf.WEEKNIGHT, league=d1.code, mode_toggle=sf.WEEKNIGHT_MODES[1],
            allowed_nights=[0, 1, 2, 3, 4], nights_per_week=2, counts="Games only",
        ),
    ]
    # Give the two leagues a shared Saturday split and create a spill.
    saturdays = [
        i for i in df.index
        if df.at[i, "League"] in (d0.code, d1.code)
        and df.at[i, "Type"] in ("Game", "Practice")
        and pd.Timestamp(df.at[i, "Date"]).weekday() == 5
    ]
    if not saturdays:
        i = df.index[(df["League"] == d0.code) & (df["Type"] == "Practice")][-1]
        dt = pd.Timestamp(df.at[i, "Date"])
        dt = dt + pd.Timedelta(days=(5 - dt.weekday()) % 7)
        df.at[i, "Date"] = dt.date()
    else:
        i = saturdays[0]
    league = df.at[i, "League"]
    if league == d0.code:
        la, lb = d0.code, d1.code
    else:
        la, lb = d1.code, d0.code
    df.at[i, "Field"] = "West Field"
    sat = pd.Timestamp(df.at[i, "Date"]).date()
    cfg.soft_flex_rules.append(sf.SoftFlexRule(
        rule=sf.SATURDAY, league=f"{la}, {lb}", field_name="East Field, West Field",
        mode_toggle="Yes", priority="Strongly prefer",
        window_start=sat.isoformat(), window_end=sat.isoformat(),
    ))

    ver = verify_schedule_independent(res.schedule_df, base)
    ver = dict(ver)
    ver["hard_failures"] = ["one", "two"]
    df.attrs["flex_rules_activated"] = ["overflow_practice_fields"]
    df.attrs["flex_log"] = [{"lever": "overflow_practice_fields", "division": d0.code}]
    n = build_run_narrative(df, cfg, capacity_report=check_capacity(cfg), verification=ver, runtime_sec=65)
    text = n.plain_text
    assert "2 hard rule violations" in n.headline
    assert "1 minute 5 seconds" in n.headline
    assert "Sunrise League came up short" in n.headline
    assert "target of 30" in text
    assert "scrimmages per team versus a target of 1" in text
    assert "Below the configured practice minimum" in text
    assert "Sunrise League" in text and "minimum 10" in text
    assert "overflow fields for" in text
    assert "Backup Field" in text
    assert "met their minimum of 1 game at Backup Field" in text
    assert "kept to one fixed weeknight" in text
    assert "stayed within 2 weeknights per week" in text
    assert "spillover" in text and f"{sat.month}/{sat.day}" in text
    assert "Not enough room" in text
    assert "overflow_practice_fields" not in text
    assert 3 <= len(n.bullets) <= 5


def test_overflow_games_are_reported(solved):
    base, res = solved
    cfg = copy.deepcopy(base)
    df = res.schedule_df.copy()
    d = cfg.divisions[0]
    d.overflow_game_fields = ["Backup Field"]
    i = df.index[(df["League"] == d.code) & (df["Type"] == "Game")][0]
    df.at[i, "Field"] = "Backup Field"
    n = build_run_narrative(df, cfg, verification={"hard_failures": []})
    assert "Overflow game fields:" in n.plain_text
    assert "Backup Field" in n.plain_text


def test_empty_and_missing_optional_fields(solved):
    cfg, res = solved
    for empty in (None, pd.DataFrame()):
        n = build_run_narrative(empty, cfg)
        assert "No schedule" in n.headline
        assert n.bullets == []

    df = res.schedule_df.copy()
    df.attrs = {}
    df = df.drop(columns=[c for c in ("Counts Toward Standings", "Event") if c in df.columns])
    df = df.astype(object).where(pd.notna(df), None)
    n = build_run_narrative(df, cfg, verification={"hard_failures": []})
    assert "0 hard rule violations" in n.headline
    assert "seconds" not in n.headline and "minute" not in n.headline
    assert "Capacity and tight spots" not in n.plain_text
    # Without saved run history, do not claim that no adjustments were made.
    assert "No flexible adjustments were needed" not in n.plain_text
    assert 3 <= len(n.bullets) <= 5

    n2 = build_run_narrative(
        df, cfg, verification={"hard_failures": []},
        attrs={"flex_rules_activated": []}, runtime_sec=0,
    )
    assert "No flexible adjustments were needed" in n2.plain_text


def test_capacity_report_from_attributes_and_tight_items(solved):
    cfg, res = solved
    df = res.schedule_df.copy()
    df.attrs = {
        "capacity_report": {
            "findings": [
                {"severity": "Tight", "category": "game_slots", "scope": "x",
                 "message": "Game fields North Field: 9 games needed for 10 game slots (90% used) — tight."},
                {"severity": "OK", "category": "game_slots", "scope": "y", "message": "Plenty of room"},
            ]
        }
    }
    n = build_run_narrative(df, cfg, verification={"hard_failures": []})
    assert "Tight spots: Game fields North Field: 9 games needed for 10 game slots (90% used)." in n.plain_text
    assert "Plenty of room" not in n.plain_text


def test_narrative_has_no_hardcoded_bll_names():
    text = (ROOT / "bll_scheduler" / "narrative.py").read_text(encoding="utf-8")
    forbidden = [
        "Weston", "Tiras", "Kindle", "Bayland", "Bellaire", "Gee",
        '"TX"', '"NL"', '"AL"', '"RL"', '"TB-MW"', '"TB-TTh"',
        "American League", "National League", "Texas League", "Rookie League",
        "2027",
    ]
    for tok in forbidden:
        assert tok not in text, f"Hardcoded token {tok!r} found in narrative.py"
    import re
    assert not re.search(r"\bFox\b", text)


def test_dashboard_renders_before_and_after_schedule(solved, tmp_path, monkeypatch):
    from streamlit.testing.v1 import AppTest

    monkeypatch.setenv("BLL_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("BLL_AUTH_DISABLED", "1")
    cfg, res = solved

    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30)
    at.session_state["_shared_autoload_done"] = True
    at.run()
    assert not at.exception, list(at.exception)
    assert not any("Schedule Run Summary" in m.value for m in at.tabs[0].markdown)

    at.session_state["season_config"] = cfg
    at.session_state["solve_result"] = res
    at.session_state["schedule_df"] = res.schedule_df
    at.run()
    assert not at.exception, list(at.exception)
    dash = at.tabs[0]
    md = "\n".join(m.value for m in dash.markdown)
    assert "### Schedule Run Summary" in md
    assert "0 hard rule violations" in md
    assert any(e.label == "Copy or download this summary" for e in dash.expander)

    # A reloaded schedule may have no separate solve result.
    at.session_state["solve_result"] = None
    at.run()
    assert not at.exception, list(at.exception)
    assert any("Schedule Run Summary" in m.value for m in at.tabs[0].markdown)
