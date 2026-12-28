"""Prefer Solo Practices per-field soft preference + Scrimmage sheet rename compatibility."""
import io
import shutil
from datetime import date
from pathlib import Path

import openpyxl

from bll_scheduler.config import (
    DivisionConfig,
    FieldRule,
    FlexConfig,
    SeasonConfig,
    export_to_workbook,
    field_prefers_solo_practices,
    load_bll_fall_2026_template,
    load_bll_sept11_benchmark,
    load_from_workbook,
    load_generic_spring_sample,
)
from bll_scheduler.solver import generate_schedule
from bll_scheduler.validator import verify_schedule_independent

REPO_ROOT = Path(__file__).resolve().parent.parent
TEMPLATE = REPO_ROOT / "inputs" / "Bellaire_Little_League_Season_Configuration_Template.xlsx"


def _flags(cfg):
    return {f.name: f.prefer_solo_practices for f in cfg.field_rules}


def test_template_lists_bayland_1_and_2_as_prefer_solo_and_keeps_existing_fields():
    cfg = load_bll_fall_2026_template(repo_root=REPO_ROOT)
    flags = _flags(cfg)
    assert flags["Bayland 1"] is True
    assert flags["Bayland 2"] is True
    for name in ("Tiras", "Weston", "Kindle", "Fox", "Gee", "Bayland"):
        assert flags[name] is False, name
    # Fall 2026 divisions still practice on the original single Bayland field.
    dm = cfg.division_map()
    assert "Bayland" in dm["AL"].practice_fields and "Bayland" in dm["NL"].practice_fields
    assert "Bayland 1" not in dm["AL"].practice_fields
    bench = load_bll_sept11_benchmark(repo_root=REPO_ROOT)
    assert _flags(bench)["Bayland 1"] is True and _flags(bench)["Bayland 2"] is True


def test_field_rules_json_and_excel_round_trip():
    cfg = load_bll_fall_2026_template(repo_root=REPO_ROOT)
    for f in cfg.field_rules:
        if f.name == "Weston":
            f.prefer_solo_practices = True
    cfg.field_rules = list(cfg.field_rules)
    js = SeasonConfig.from_json(cfg.to_json())
    assert js.to_dict() == cfg.to_dict()
    assert _flags(js)["Weston"] is True

    raw = export_to_workbook(cfg)
    wb = openpyxl.load_workbook(io.BytesIO(raw))
    assert "Fields & Rules" in wb.sheetnames
    rows = list(wb["Fields & Rules"].iter_rows(values_only=True))
    assert rows[0][:2] == ("Field", "Prefer Solo Practices")
    reloaded = load_from_workbook(raw)
    assert reloaded.to_dict() == cfg.to_dict()
    # Legacy template -> structured export -> reload keeps Bayland 1/2 flags.
    orig = load_bll_fall_2026_template(repo_root=REPO_ROOT)
    again = load_from_workbook(export_to_workbook(orig))
    assert _flags(again)["Bayland 1"] is True and _flags(again)["Bayland 2"] is True


def test_backward_compatible_when_fields_or_column_absent(tmp_path):
    # Older JSON without field_rules
    cfg = load_generic_spring_sample()
    data = cfg.to_dict()
    data.pop("field_rules")
    old = SeasonConfig.from_dict(data)
    assert old.field_rules and all(not f.prefer_solo_practices for f in old.field_rules)
    assert not field_prefers_solo_practices(old, "Meadow Diamond")

    # Older structured workbook without the Fields & Rules sheet
    raw = export_to_workbook(load_generic_spring_sample())
    wb = openpyxl.load_workbook(io.BytesIO(raw))
    del wb["Fields & Rules"]
    buf = io.BytesIO()
    wb.save(buf)
    loaded = load_from_workbook(buf.getvalue())
    assert all(not f.prefer_solo_practices for f in loaded.field_rules)

    # Older legacy workbook whose Fields & Rules sheet has no Prefer Solo Practices column
    legacy = tmp_path / "old_template.xlsx"
    shutil.copy(TEMPLATE, legacy)
    wb = openpyxl.load_workbook(legacy)
    ws = wb["Fields & Rules"]
    for row in ws.iter_rows(min_row=31):
        for c in row:
            c.value = None
    wb["Scrimmage & Special Games"].title = "Scrimmages & Special"
    wb.save(legacy)
    old_cfg = load_from_workbook(legacy)
    assert all(not f.prefer_solo_practices for f in old_cfg.field_rules)
    assert {d.code for d in old_cfg.divisions} == {d.code for d in load_bll_fall_2026_template().divisions}


def test_template_scrimmage_sheet_renamed_and_old_name_still_loads(tmp_path):
    wb = openpyxl.load_workbook(TEMPLATE)
    assert "Scrimmage & Special Games" in wb.sheetnames
    assert "Scrimmages & Special" not in wb.sheetnames
    old = tmp_path / "old_name.xlsx"
    wb["Scrimmage & Special Games"].title = "Scrimmages & Special"
    wb.save(old)
    assert load_from_workbook(old).to_dict() == load_from_workbook(TEMPLATE).to_dict()


def _solo_cfg(prefer, teams, last_practice, prac_in, allowed):
    return SeasonConfig(
        league_name="Test League",
        season_label="Solo Test",
        practice_start=date(2027, 3, 1),
        practice_only_end=date(2027, 3, 1),
        games_start=date(2027, 3, 2),
        last_game=date(2027, 3, 26),
        last_practice=last_practice,
        divisions=[DivisionConfig(
            code="X", name="X", teams=list(teams), target_games=3,
            target_inseason_practices=prac_in, allowed_weekdays=allowed,
            game_fields=["North"], practice_fields=["Bayland 1"],
            weekday_game_times=["5:30pm"], weekend_game_times=["9:00am"],
        )],
        flex=FlexConfig(enabled=False),
        field_rules=[FieldRule(name="Bayland 1", prefer_solo_practices=prefer)],
    )


def _practice_sizes(df):
    pr = df[(df["Type"] == "Practice") & (df["Field"] == "Bayland 1")]
    return [1 if not str(r["Away"] or "").strip() else 2 for _, r in pr.iterrows()]


def test_solver_prefers_solo_practices_on_flagged_field():
    base = generate_schedule(_solo_cfg(False, ["A", "B", "C", "D"], date(2027, 3, 26), 2, [0, 2, 4]),
                             stage_time_limit_sec=10, polish_time_limit_sec=10)
    assert set(_practice_sizes(base.schedule_df)) == {2}

    cfg = _solo_cfg(True, ["A", "B", "C", "D"], date(2027, 3, 26), 2, [0, 2, 4])
    res = generate_schedule(cfg, stage_time_limit_sec=10, polish_time_limit_sec=10)
    sizes = _practice_sizes(res.schedule_df)
    assert sizes and all(s == 1 for s in sizes), sizes
    assert verify_schedule_independent(res.schedule_df, cfg)["hard_failures"] == []


def test_solver_falls_back_to_shared_practice_when_capacity_requires_it():
    cfg = _solo_cfg(True, ["A", "B"], date(2027, 3, 1), 0, [0])
    res = generate_schedule(cfg, stage_time_limit_sec=10, polish_time_limit_sec=10)
    assert _practice_sizes(res.schedule_df) == [2]
    assert verify_schedule_independent(res.schedule_df, cfg)["hard_failures"] == []


def test_about_tab_lists_prefer_solo_soft_preference():
    from bll_scheduler.ui_tabs import ABOUT_SOFT_PREFERENCES
    assert any("solo" in label.lower() for label, _ in ABOUT_SOFT_PREFERENCES)
