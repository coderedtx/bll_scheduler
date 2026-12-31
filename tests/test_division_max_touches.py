
import io
from collections import Counter
from pathlib import Path

import openpyxl
import pandas as pd
import pytest

from bll_scheduler.config import (
    MAX_TOUCHES_COLUMN, SeasonConfig, build_blank_template_csv_bytes,
    build_blank_template_xlsx_bytes, export_config_to_csv_bytes,
    export_to_workbook, load_config_from_csv_bytes, load_from_workbook,
    load_generic_spring_sample, max_touches_errors, parse_config_csv_sections,
)
from bll_scheduler.solver import generate_schedule
from bll_scheduler.validator import verify_schedule_independent

ROOT = Path(__file__).resolve().parent.parent
SPRING = ROOT / "inputs" / "Bellaire_Little_League_Spring_2027_Configuration.xlsx"
COL = "Max touches per week?"


def values(cfg):
    return {d.code: d.max_touches_per_week for d in cfg.divisions}


def workbook(cfg, mutate=None):
    wb = openpyxl.load_workbook(io.BytesIO(export_to_workbook(cfg)))
    if mutate:
        mutate(wb)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def weekly_counts(df):
    counts = Counter()
    for _, row in df.iterrows():
        if row["Type"] not in ("Game", "Practice"):
            continue
        iso = pd.Timestamp(row["Date"]).isocalendar()
        for t in (row["Home"], row["Away"]):
            if t is not None and str(t).strip() not in ("", "nan", "None"):
                counts[(row["League"], str(t), int(iso[0]), int(iso[1]))] += 1
    return counts


def test_each_division_enforces_its_own_weekly_touches():
    cfg = load_generic_spring_sample()
    limits = [1, 2, 3]
    for d, limit in zip(cfg.divisions, limits):
        d.max_touches_per_week = limit
        d.target_games = 3
        d.target_inseason_practices = 2
    res = generate_schedule(cfg, stage_time_limit_sec=10, polish_time_limit_sec=3)
    counts = weekly_counts(res.schedule_df)
    assert counts
    for (code, team, year, week), count in counts.items():
        assert count <= values(cfg)[code], (code, team, year, week, count)
    assert {k[0] for k in counts} == {d.code for d in cfg.divisions}


@pytest.mark.parametrize("fmt", ["json", "xlsx", "csv"])
def test_legacy_global_cap_migrates_and_is_not_exported(fmt):
    cfg = load_from_workbook(SPRING)
    if fmt == "json":
        data = cfg.to_dict()
        data["max_events_per_team_per_week"] = 3
        for d in data["divisions"]:
            d.pop("max_touches_per_week")
        loaded = SeasonConfig.from_dict(data)
    else:
        def make_legacy(wb):
            ws = wb["Divisions"]
            headers = [c.value for c in ws[1]]
            ws.delete_cols(headers.index(COL) + 1)
            wb["Season Overview"].append(["Max Events Per Week", 3])
        raw = workbook(cfg, make_legacy)
        if fmt == "csv":
            from bll_scheduler.config import _workbook_bytes_to_csv_bytes
            loaded = load_config_from_csv_bytes(_workbook_bytes_to_csv_bytes(raw))
        else:
            loaded = load_from_workbook(raw)
    assert values(loaded) == {"TX": 3, "NL": 3, "AL": 3, "RL": 2, "TB-MW": 3, "TB-TTh": 3}
    assert "max_events_per_team_per_week" not in loaded.to_dict()
    exported = openpyxl.load_workbook(io.BytesIO(export_to_workbook(loaded)))
    assert "Max Events Per Week" not in [r[0] for r in exported["Season Overview"].iter_rows(values_only=True)]
    assert b"Max Events Per Week" not in export_config_to_csv_bytes(loaded)


def test_old_config_without_any_cap_is_prefilled():
    cfg = load_generic_spring_sample()
    data = cfg.to_dict()
    for d in data["divisions"]:
        d.pop("max_touches_per_week")
    loaded = SeasonConfig.from_dict(data)
    assert values(loaded) == {d.code: len(set(d.allowed_weekdays)) for d in cfg.divisions}
    assert values(load_from_workbook(SPRING))["RL"] == 2


@pytest.mark.parametrize("fmt", ["xlsx", "csv"])
def test_required_touches_round_trip_and_templates(fmt):
    assert MAX_TOUCHES_COLUMN == COL
    cfg = load_generic_spring_sample()
    for d, v in zip(cfg.divisions, [1, 4, 7]):
        d.max_touches_per_week = v
    if fmt == "xlsx":
        raw = export_to_workbook(cfg)
        ws = openpyxl.load_workbook(io.BytesIO(raw))["Divisions"]
        headers = [c.value for c in ws[1]]
        cell = ws.cell(2, headers.index(COL) + 1)
        assert cell.fill.fgColor.rgb.endswith("FEF9E7")
        loaded = load_from_workbook(raw)
        blank = openpyxl.load_workbook(io.BytesIO(build_blank_template_xlsx_bytes()))["Divisions"]
        headers = [c.value for c in blank[1]]
        assert COL in headers
        assert "Required" in blank.cell(1, headers.index(COL) + 1).comment.text
        assert blank.cell(2, headers.index(COL) + 1).fill.fgColor.rgb.endswith("FEF9E7")
        assert any(dv.type == "whole" and not dv.allow_blank for dv in blank.data_validations.dataValidation)
    else:
        loaded = load_config_from_csv_bytes(export_config_to_csv_bytes(cfg))
        assert COL in parse_config_csv_sections(build_blank_template_csv_bytes())["Divisions"][0]
    assert values(loaded) == values(cfg)


@pytest.mark.parametrize("bad", [None, 0, 8, 2.5, "abc", True])
def test_invalid_touches_block_solving(bad):
    cfg = load_generic_spring_sample()
    cfg.divisions[0].max_touches_per_week = bad
    assert max_touches_errors(cfg)
    with pytest.raises(ValueError, match="Max touches per week"):
        generate_schedule(cfg, stage_time_limit_sec=1, polish_time_limit_sec=1)


@pytest.mark.parametrize("fmt", ["json", "xlsx", "csv"])
def test_explicit_blank_is_not_silently_prefilled(fmt):
    cfg = load_generic_spring_sample()
    code = cfg.divisions[0].code
    cfg.divisions[0].max_touches_per_week = None
    if fmt == "json":
        loaded = SeasonConfig.from_json(cfg.to_json())
    elif fmt == "xlsx":
        loaded = load_from_workbook(export_to_workbook(cfg))
    else:
        loaded = load_config_from_csv_bytes(export_config_to_csv_bytes(cfg))
    assert values(loaded)[code] is None
    assert max_touches_errors(loaded)


def test_validator_reports_weekly_touch_violation():
    cfg = load_generic_spring_sample()
    d = cfg.divisions[0]
    d.max_touches_per_week = 1
    df = pd.DataFrame([
        {"Date": "2027-03-15", "Day": "Mon", "Time": "5:30pm", "Field": d.game_fields[0],
         "League": d.code, "Type": "Game", "Home": d.teams[0], "Away": d.teams[1]},
        {"Date": "2027-03-17", "Day": "Wed", "Time": "5:30pm", "Field": d.practice_fields[0],
         "League": d.code, "Type": "Practice", "Home": d.teams[0], "Away": ""},
    ])
    result = verify_schedule_independent(df, cfg)
    assert any("Max touches per week?" in msg for msg in result["hard_failures"])


@pytest.mark.parametrize("fmt", ["source", "xlsx", "csv"])
def test_spring_2027_explicit_division_touches(fmt):
    cfg = load_from_workbook(SPRING)
    wb = openpyxl.load_workbook(SPRING, data_only=True)
    stored = {
        row[0]: row[1]
        for row in wb["Override Texas"].iter_rows(values_only=True)
        if row and row[0]
    }
    assert stored[COL] == 3
    if fmt == "xlsx":
        cfg = load_from_workbook(export_to_workbook(cfg))
    elif fmt == "csv":
        cfg = load_config_from_csv_bytes(export_config_to_csv_bytes(cfg))
    assert values(cfg) == {"TX": 3, "AL": 3, "NL": 3, "RL": 2, "TB-MW": 2, "TB-TTh": 2}
