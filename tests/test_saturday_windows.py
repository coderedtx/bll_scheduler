from datetime import date, datetime
import io

import pandas as pd
import pytest

from bll_scheduler.capacity import check_capacity
from bll_scheduler.config import (
    SeasonConfig, DivisionConfig, FieldRule, FlexConfig, ScrimmageRule,
    SpecialEventRule, load_from_workbook, export_to_workbook,
)
from bll_scheduler.soft_flex import (
    SATURDAY, SOFT_FLEX_HEADERS, SoftFlexRule, rule_to_row, parse_soft_flex_rows,
    saturday_split_rules, saturday_window_assignments, validate_soft_flex_rules,
)
from bll_scheduler.solver import generate_schedule, _schedule_non_standing_games
from bll_scheduler.validator import verify_schedule_independent
ROOT = __import__("pathlib").Path(__file__).resolve().parent.parent
SPRING = ROOT / "inputs" / "Bellaire_Little_League_Spring_2027_Configuration.xlsx"
TEMPLATE = ROOT / "inputs" / "Bellaire_Little_League_Season_Configuration_Template.xlsx"


def _cfg(priority="Must", n_alpha=2, times=None):
    times = times or ["9:00am", "10:30am"]
    divs = [
        DivisionConfig(
            name=c, code=c, teams=[f"{c} {i}" for i in range(1, (n_alpha if c == "AA" else 2) + 1)],
            game_fields=["F1", "F2"], practice_fields=["F1", "F2"],
            game_duration_min=90, practice_duration_min=90,
            weekend_game_times=list(times), weekday_game_times=["5:30pm"],
            allowed_weekdays=[5], target_games=3, target_inseason_practices=0,
        )
        for c in ("AA", "BB")
    ]
    rules = [
        SoftFlexRule(rule=SATURDAY, label="Saturday field/time arrangement", league="AA, BB",
                     field_name="F1, F2", mode_toggle="Yes", priority=priority,
                     window_start="2027-03-06", window_end="2027-03-13"),
        SoftFlexRule(rule=SATURDAY, label="Saturday field/time arrangement", league="AA, BB",
                     field_name="F2, F1", mode_toggle="Yes", priority=priority,
                     window_start="2027-03-20", window_end="2027-03-27"),
    ]
    return SeasonConfig(
        league_name="Synthetic", season_label="Test",
        practice_start=date(2027, 3, 1), practice_only_end=date(2027, 3, 2),
        games_start=date(2027, 3, 3), last_game=date(2027, 3, 27), last_practice=date(2027, 3, 27),
        divisions=divs, field_rules=[FieldRule(name="F1"), FieldRule(name="F2")],
        flex=FlexConfig(), soft_flex_rules=rules,
    )


def test_spring_windows_and_template():
    cfg = load_from_workbook(SPRING)
    assert saturday_window_assignments(cfg, date(2027, 1, 30)) == [("TX", "RL", "Fox", "Kindle", "Strongly prefer")]
    assert saturday_window_assignments(cfg, date(2027, 3, 27)) == [("TX", "RL", "Fox", "Kindle", "Strongly prefer")]
    assert saturday_window_assignments(cfg, date(2027, 4, 3)) == [("TX", "RL", "Kindle", "Fox", "Strongly prefer")]
    assert saturday_window_assignments(cfg, date(2027, 5, 1)) == [("TX", "RL", "Kindle", "Fox", "Strongly prefer")]
    assert not validate_soft_flex_rules(cfg)
    assert not any(r.has_window for r in load_from_workbook(TEMPLATE).soft_flex_rules)


def test_window_roundtrip_and_legacy_sheet():
    cfg = _cfg()
    cfg.soft_flex_rules[0].window_start = ""
    rows = [list(SOFT_FLEX_HEADERS)] + [rule_to_row(r) for r in cfg.soft_flex_rules]
    rows[1][SOFT_FLEX_HEADERS.index("Window Start")] = datetime(2027, 3, 6)
    parsed = parse_soft_flex_rows(rows)
    assert (parsed[0].window_start, parsed[0].window_end) == ("2027-03-06", "2027-03-13")
    assert SoftFlexRule.from_dict(parsed[1].to_dict()).window_end == "2027-03-27"

    exported = load_from_workbook(io.BytesIO(export_to_workbook(load_from_workbook(SPRING))))
    assert saturday_window_assignments(exported, date(2027, 4, 3)) == [("TX", "RL", "Kindle", "Fox", "Strongly prefer")]

    old = SoftFlexRule(rule=SATURDAY, label="Saturday field/time arrangement", league="AA, BB",
                       field_name="F1, F2", mode_toggle="Yes", priority="Strongly prefer")
    legacy = parse_soft_flex_rows([list(SOFT_FLEX_HEADERS[:13]), rule_to_row(old)[:13]])
    assert len(legacy) == 1 and not legacy[0].has_window
    assert "window_start" not in legacy[0].to_dict()
    assert "window_end" not in legacy[0].to_dict()
    cfg.soft_flex_rules = legacy
    assert saturday_split_rules(cfg) == [("AA", "BB", "F1", "F2", "Strongly prefer")]
    assert saturday_window_assignments(cfg, date(2027, 3, 6)) == []
    assert not any(f.category == "saturday_window" for f in check_capacity(cfg).findings)


def test_invalid_and_overlapping_windows():
    cfg = _cfg()
    cfg.soft_flex_rules[1].window_start = "2027-03-13"
    assert any("overlap" in e for e in validate_soft_flex_rules(cfg))
    cfg.soft_flex_rules[1].window_start = "2027-04-01"
    assert any("after Window End" in e for e in validate_soft_flex_rules(cfg))
    cfg.soft_flex_rules[1].window_start = "not a date"
    assert any("must be a date" in e for e in validate_soft_flex_rules(cfg))


@pytest.mark.parametrize("priority", ["Must", "Strongly prefer"])
def test_solver_swaps_fields_by_window(priority):
    cfg = _cfg(priority)
    res = generate_schedule(cfg, stage_time_limit_sec=10, polish_time_limit_sec=5)
    df = res.schedule_df
    ev = df[(df["Type"] == "Game")]
    assert len(ev) == 6
    for _, r in ev.iterrows():
        d = pd.Timestamp(r["Date"]).date()
        first = "F1" if d <= date(2027, 3, 13) else "F2"
        expected = first if r["League"] == "AA" else ("F2" if first == "F1" else "F1")
        assert r["Field"] == expected
    ver = verify_schedule_independent(res.schedule_df, cfg)
    assert not ver["hard_failures"]
    assert not [w for w in ver["soft_warnings"] if "Saturday field assignment" in w]


@pytest.mark.parametrize("priority", ["Must", "Strongly prefer"])
def test_validator_reports_wrong_saturday_field(priority):
    cfg = _cfg(priority)
    df = pd.DataFrame([{
        "Date": date(2027, 3, 20), "Day": "Sat", "Time": "9:00am", "Field": "F1",
        "League": "AA", "Type": "Game", "Home": "AA 1", "Away": "AA 2",
        "Event": "", "Counts Toward Standings": "Yes",
    }])
    ver = verify_schedule_independent(df, cfg)
    target = ver["hard_failures"] if priority == "Must" else ver["soft_warnings"]
    other = ver["soft_warnings"] if priority == "Must" else ver["hard_failures"]
    assert any("Saturday field assignment" in m for m in target)
    assert not any("Saturday field assignment" in m for m in other)
    for r in cfg.soft_flex_rules:
        r.window_start = r.window_end = ""
    legacy = verify_schedule_independent(df, cfg)
    assert not any("Saturday field assignment" in m for m in legacy["hard_failures"] + legacy["soft_warnings"])


def test_special_games_use_assigned_field_and_soft_spill():
    cfg = _cfg("Strongly prefer", n_alpha=6)
    d = date(2027, 3, 20)
    # AA has F2 on this date: 2 slots for 3 AA games, so 2 go to F2 and 1 spills to F1.
    cfg.special_events = [
        SpecialEventRule(event_name="Special", league=c, start_date=d, end_date=d,
                         event_type="Game", counts_toward_standings=False)
        for c in ("AA", "BB")
    ]
    rows, _ = _schedule_non_standing_games(cfg, [])
    aa = [r["Field"] for r in rows if r["League"] == "AA"]
    assert len(aa) == 3
    assert aa.count("F2") == 2 and aa.count("F1") == 1
    rep = check_capacity(cfg)
    assert any(f.category == "saturday_window" and f.severity == "Tight" and "F1" in f.message for f in rep.findings)

    cfg.soft_flex_rules[1].priority = "Must"
    rows, _ = _schedule_non_standing_games(cfg, [])
    assert [r["Field"] for r in rows if r["League"] == "AA"] == ["F2", "F2"]
    rep = check_capacity(cfg)
    assert any(f.category == "saturday_window" and f.severity == "Impossible" for f in rep.findings)


def test_scrimmage_uses_dated_assignment():
    cfg = _cfg("Strongly prefer")
    d = date(2027, 3, 20)
    cfg.scrimmages = [ScrimmageRule(league=c, count=1, window_start=d, window_end=d) for c in ("AA", "BB")]
    rows, _ = _schedule_non_standing_games(cfg, [])
    assert {(r["League"], r["Field"]) for r in rows} == {("AA", "F2"), ("BB", "F1")}


def test_season_inputs_editor_preserves_windows():
    import ast
    from pathlib import Path
    # Importing app.py runs Streamlit; execute only the editor conversion helper.
    src = (Path(__file__).resolve().parent.parent / "app.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "_soft_flex_from_editor")
    ns = {"pd": pd}
    exec(compile(ast.Module(body=[fn], type_ignores=[]), "app.py", "exec"), ns)
    cfg = _cfg()
    df = pd.DataFrame([rule_to_row(r) for r in cfg.soft_flex_rules], columns=list(SOFT_FLEX_HEADERS))
    out = ns["_soft_flex_from_editor"](df, cfg)
    assert [(r.window_start, r.window_end, r.field_name) for r in out] == [
        (r.window_start, r.window_end, r.field_name) for r in cfg.soft_flex_rules
    ]
