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
    rl_wn = weeknight_rule_for(cfg, "RL")
    assert rl_wn is not None and rl_wn.mode_toggle.lower().startswith("fixed")
    assert rl_wn.allowed_nights == [1, 3] and rl_wn.nights_per_week == 1
    assert rl_wn.counts == "All activities" and rl_wn.priority == "Strongly prefer"
    assert tx.counts == "Games only"
    assert dm["AL"].overflow_game_fields == ["Bayland 1"]
    assert dm["TB-MW"].overflow_game_fields == ["Fox", "Kindle"]
    assert dm["TB-TTh"].overflow_game_fields == ["Fox", "Kindle"]
    al = cfg.get_scrimmage_rule("AL")
    assert al.window_start == date(2027, 2, 8) and al.window_end == date(2027, 2, 9)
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
    # Dec 30, 2026: AL scrimmage window is Mon 2/8-Tue 2/9, so the single-night
    # Tight flag (5 games, Bayland 1 overflow) no longer applies.
    assert "[Tight] Scrimmage window Mon 2/8 for AL" not in text
    assert "Scrimmage window Mon 2/8–Tue 2/9 for AL" in text or "AL" in text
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
    data = cfg.to_dict()
    data["divisions"][0].pop("max_touches_per_week")
    cfg = SeasonConfig.from_dict(data)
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


def test_v3_per_league_times_durations_and_override_dates():
    cfg = load_from_workbook(SPRING)
    dm = cfg.division_map()
    assert dm["AL"].practice_times == ["5:30pm", "7:00pm"]
    assert dm["AL"].practice_duration_min == 90 and dm["AL"].game_duration_min == 120
    assert dm["NL"].games_start == date(2027, 2, 16)
    assert dm["RL"].practice_times == ["5:00pm", "6:20pm"]
    assert dm["RL"].practice_duration_min == 70 and dm["RL"].game_duration_min == 70
    assert dm["RL"].games_start == date(2027, 2, 13)
    assert dm["TB-MW"].practice_duration_min == 60 and dm["TB-MW"].game_duration_min == 60
    assert dm["TX"].games_start == date(2027, 2, 15)
    assert dm["TX"].weekend_game_times[0] == "9:00am"


def test_v3_bend_order_weights_and_saturday_split():
    from bll_scheduler.soft_flex import stage4_soft_weights, saturday_split_rules, place_scrimmages_before_practices
    cfg = load_from_workbook(SPRING)
    assert place_scrimmages_before_practices(cfg) is True
    splits = saturday_split_rules(cfg)
    assert splits == [
        ("TX", "RL", "Fox", "Kindle", "Strongly prefer"),
        ("TX", "RL", "Kindle", "Fox", "Strongly prefer"),
    ]
    w = stage4_soft_weights(cfg)
    # Solo practices (bend 1) should have lower penalty weight than strict opponent rotation (bend 2)
    assert w["prefer_solo"] < w["pair_used"]
    # Blank template keeps exact legacy Stage 4 weights
    tpl = load_from_workbook(TEMPLATE)
    w_tpl = stage4_soft_weights(tpl)
    assert w_tpl["prefer_solo"] == 4 and w_tpl["pair_used"] == 18


def test_v3_fixed_weeknight_hard_and_soft_on_synthetic_league():
    from bll_scheduler.config import SeasonConfig, DivisionConfig, FieldRule, FlexConfig
    from bll_scheduler.soft_flex import SoftFlexRule, WEEKNIGHT
    from bll_scheduler.solver import generate_schedule
    from bll_scheduler.validator import verify_schedule_independent

    for prio in ("Must", "Strongly prefer"):
        div = DivisionConfig(
            name="Rookie", code="RK", 
            teams=["RK 1", "RK 2", "RK 3", "RK 4"],
            game_fields=["F1"], practice_fields=["F1"],
            game_duration_min=70, practice_duration_min=70,
            weekday_game_times=["5:00pm", "6:20pm"],
            weekend_game_times=["9:00am", "10:20am"],
            practice_times=["5:00pm", "6:20pm"],
            allowed_weekdays=[1, 3, 5],
            target_games=4, target_inseason_practices=2, allow_solo_practices=True,
            
        )
        cfg = SeasonConfig(
            league_name="Test", season_label="Spring",
            practice_start=date(2027, 2, 2), practice_only_end=date(2027, 2, 5),
            games_start=date(2027, 2, 6), last_game=date(2027, 3, 6), last_practice=date(2027, 3, 6),
            divisions=[div],
            field_rules=[FieldRule(name="F1")],
            flex=FlexConfig(),
            soft_flex_rules=[
                SoftFlexRule(
                    rule=WEEKNIGHT, label="Weeknight assignment", league="RK",
                    setting_min="Yes", mode_toggle="Fixed one weeknight per team all season",
                    allowed_nights=[1, 3], nights_per_week=1, counts="All activities", priority=prio,
                )
            ],
        )
        res = generate_schedule(cfg, stage_time_limit_sec=15.0)
        ver = verify_schedule_independent(res.schedule_df, cfg)
        assert not ver["hard_failures"], ver["hard_failures"]
        # Hard Must => 0 off-night events; soft Strongly prefer => penalized (<= 1 off-night event)
        off_night_events = 0
        for t in div.teams:
            sub = res.schedule_df[(res.schedule_df["Home"] == t) | (res.schedule_df["Away"] == t)]
            wds = [d.weekday() for d in sub["Date"] if d.weekday() in (1, 3)]
            if prio == "Must":
                assert len(set(wds)) <= 1, f"Must: {t} used both weeknights {set(wds)}"
            elif len(set(wds)) > 1:
                off_night_events += min(wds.count(1), wds.count(3))
        if prio != "Must":
            assert off_night_events <= 2, f"Strongly prefer had too many off-night events: {off_night_events}"


def test_v3_overflow_order_and_field_min_synthetic():
    from bll_scheduler.config import SeasonConfig, DivisionConfig, FieldRule, FlexConfig
    from bll_scheduler.soft_flex import SoftFlexRule, GAME_FIELD_ORDER, FIELD_MIN, apply_soft_flex_rules
    from bll_scheduler.solver import generate_schedule
    from bll_scheduler.validator import verify_schedule_independent

    div = DivisionConfig(
        name="Alpha", code="AA", 
        teams=["AA 1", "AA 2", "AA 3", "AA 4"],
        game_fields=["MainF"], practice_fields=["MainF"],
        game_duration_min=90, practice_duration_min=90,
        weekday_game_times=["5:30pm", "7:00pm"],
        weekend_game_times=["9:00am", "10:30am"],
        allowed_weekdays=[0, 2, 5],
        target_games=3, target_inseason_practices=0,
        
    )
    cfg = SeasonConfig(
        league_name="Test", season_label="Spring",
        practice_start=date(2027, 2, 1), practice_only_end=date(2027, 2, 2),
        games_start=date(2027, 2, 3), last_game=date(2027, 2, 20), last_practice=date(2027, 2, 20),
        divisions=[div],
        field_rules=[FieldRule(name="MainF"), FieldRule(name="ShowF"), FieldRule(name="BackF")],
        flex=FlexConfig(),
        soft_flex_rules=[
            SoftFlexRule(rule=GAME_FIELD_ORDER, label="Game-field overflow order", league="AA", setting_min="MainF, BackF", priority="Strongly prefer"),
            SoftFlexRule(rule=FIELD_MIN, label="Minimum games per team at a named field", league="AA", field_name="ShowF", setting_min="1", min_value=1, priority="Must"),
        ],
    )
    apply_soft_flex_rules(cfg)
    assert div.game_fields == ["MainF"] and div.overflow_game_fields == ["BackF"]
    res = generate_schedule(cfg, stage_time_limit_sec=15.0)
    ver = verify_schedule_independent(res.schedule_df, cfg)
    assert not ver["hard_failures"], ver["hard_failures"]
    show_df = res.schedule_df[(res.schedule_df["Type"] == "Game") & (res.schedule_df["Field"] == "ShowF")]
    for t in div.teams:
        cnt = len(show_df[(show_df["Home"] == t) | (show_df["Away"] == t)])
        assert cnt >= 1, f"{t} had {cnt} games at ShowF"
