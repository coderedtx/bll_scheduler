"""Soft and Flex Rules tab: loading, validation, capacity ranges, solver wiring, backward compatibility."""
import io
from datetime import date
from pathlib import Path

import openpyxl
import pytest

from bll_scheduler.capacity import check_capacity
from bll_scheduler.config import SeasonConfig, export_to_workbook, load_from_workbook
from bll_scheduler.soft_flex import (
    SOFT_FLEX_SHEET,
    bend_order,
    flex_lever_order,
    max_activities_for,
    weeknight_rule_for,
)

ROOT = Path(__file__).resolve().parent.parent
TEMPLATE = ROOT / "inputs" / "Bellaire_Little_League_Season_Configuration_Template.xlsx"
SPRING = ROOT / "inputs" / "Bellaire_Little_League_Spring_2027_Configuration.xlsx"


def _sheet_rows(path):
    wb = openpyxl.load_workbook(path)
    assert SOFT_FLEX_SHEET in wb.sheetnames
    return wb[SOFT_FLEX_SHEET]


def test_template_has_tab_with_dropdowns_and_blank_inputs_keep_behavior():
    ws = _sheet_rows(TEMPLATE)
    dvs = [(str(d.sqref), d.formula1) for d in ws.data_validations.dataValidation]
    assert any("Must,Strongly prefer,Nice to have" in (f or "") for _, f in dvs)
    assert any("Yes,No" in (f or "") for _, f in dvs)
    cfg = load_from_workbook(TEMPLATE)
    assert cfg.soft_flex_rules
    base = load_from_workbook(TEMPLATE)
    # Blank input cells change nothing: targets equal the Fall template values.
    assert {d.code: (d.target_games, d.target_inseason_practices) for d in cfg.divisions} == {
        "AL": (11, 3), "NL": (11, 3), "RL": (7, 7), "TB-MW": (7, 7), "TB-TTh": (7, 7), "TX": (10, 4)
    }
    assert all(not r.is_set for r in cfg.soft_flex_rules if r.rule != "bend_order")


def test_missing_tab_is_backward_compatible(tmp_path):
    wb = openpyxl.load_workbook(SPRING)
    del wb[SOFT_FLEX_SHEET]
    p = tmp_path / "no_tab.xlsx"
    wb.save(p)
    cfg = load_from_workbook(p)
    assert cfg.soft_flex_rules == []
    rl = cfg.division_map()["RL"]
    assert (rl.target_games, rl.target_inseason_practices) == (10, 10)


def test_spring_values_loaded():
    cfg = load_from_workbook(SPRING)
    dm = cfg.division_map()
    assert (dm["RL"].target_games, dm["RL"].target_inseason_practices) == (10, 10)
    assert dm["TB-MW"].weekday_game_times == ["5:15pm", "6:30pm"]
    assert dm["TB-TTh"].weekday_game_times == ["5:15pm", "6:30pm"]
    assert max_activities_for(cfg, "RL") == 2
    assert max_activities_for(cfg, "TX") is None
    tx = weeknight_rule_for(cfg, "TX")
    assert tx is not None and tx.allowed_nights == [0, 2, 4] and tx.nights_per_week == 2
    assert tx.setting_min.lower() == "yes"
    assert weeknight_rule_for(cfg, "RL") is None  # awaiting Cody
    al = cfg.get_scrimmage_rule("AL")
    assert al.window_start == date(2027, 2, 8) and al.window_end == date(2027, 2, 8)
    assert cfg.rice_day.enabled is False
    bo = bend_order(cfg)
    assert bo[0][1] == "prefer_solo_practices" and bo[1][1] == "strict_opponent_rotation"
    assert flex_lever_order(cfg) == [
        "overflow_game_fields", "practice_window_alignment", "solo_practices_odd_leagues",
        "overflow_practice_fields", "ha_alternation_flex",
    ]


def test_spring_capacity_flags_al_scrimmage_and_reports_weston_minimum():
    cfg = load_from_workbook(SPRING)
    text = check_capacity(cfg).to_text()
    assert "[Impossible] Scrimmage window Mon 2/8 for AL" in text
    assert "5 games" in text and "only 4 game slots" in text
    assert "TX: at least 1 game(s) per team at Weston" in text
    assert "Game fields Fox, Kindle (RL/TX)" in text  # field groups not merged by the minimum


def test_json_and_structured_export_round_trip():
    cfg = load_from_workbook(SPRING)
    again = SeasonConfig.from_json(cfg.to_json())
    assert len(again.soft_flex_rules) == len(cfg.soft_flex_rules)
    data = export_to_workbook(cfg)
    wb = openpyxl.load_workbook(io.BytesIO(data))
    assert SOFT_FLEX_SHEET in wb.sheetnames
    rt = load_from_workbook(data)
    assert len(rt.soft_flex_rules) == len(cfg.soft_flex_rules)
    assert max_activities_for(rt, "RL") == 2
    assert weeknight_rule_for(rt, "TX").nights_per_week == 2


def test_validation_rejects_bad_priority_and_ranges():
    cfg = load_from_workbook(SPRING)
    row = next(r for r in cfg.soft_flex_rules if r.rule == "games_per_team" and r.league == "TX")
    row.priority = "Sometimes"
    row.min_value = 20
    errs = cfg.validate()
    assert any("Priority" in e for e in errs)
    assert any("Min" in e for e in errs)


def _small_config():
    from bll_scheduler.config import load_generic_spring_sample
    return load_generic_spring_sample()


def test_max_activities_per_week_is_enforced():
    from bll_scheduler.soft_flex import SoftFlexRule
    from bll_scheduler.solver import generate_schedule
    cfg = _small_config()
    code = cfg.divisions[0].code
    cfg.soft_flex_rules = [SoftFlexRule(rule="max_activities_per_week", label="Max activities", league=code, max_value=2, priority="Must")]
    res = generate_schedule(cfg, stage_time_limit_sec=20)
    df = res.schedule_df
    df = df[df["League"] == code]
    weeks = {}
    for _, row in df.iterrows():
        d = row["Date"]
        d = d if isinstance(d, date) and not hasattr(d, "date") else d.date()
        teams = [row.get("Home"), row.get("Away")]
        iso = d.isocalendar()
        for t in teams:
            if t is None or str(t).strip() in {"", "nan", "None"}:
                continue
            weeks[(str(t).strip(), iso[0], iso[1])] = weeks.get((str(t).strip(), iso[0], iso[1]), 0) + 1
    assert weeks
    assert max(weeks.values()) <= 2


def test_capacity_uses_min_for_impossible_and_target_for_tight():
    from bll_scheduler.capacity import _severity_with_min, IMPOSSIBLE, TIGHT, OK
    assert _severity_with_min(10, 8, 7) == IMPOSSIBLE
    assert _severity_with_min(10, 8, 9) == TIGHT
    assert _severity_with_min(10, 8, 12) == OK
    assert _severity_with_min(10, None, 9) == IMPOSSIBLE
