"""Tests for Pre-season Scrimmages, Special Events, Rice Day, and Date-Window Rules."""

from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path

import openpyxl
import pandas as pd

from bll_scheduler.config import (
    DateWindowRule,
    DivisionConfig,
    RiceDayConfig,
    ScrimmageRule,
    SeasonConfig,
    SpecialEventRule,
    export_to_workbook,
    load_bll_fall_2026_template,
    load_from_workbook,
)
from bll_scheduler.exports import (
    build_bll_website_records,
    export_bll_website_json,
    export_ics_bytes,
    export_schedule_csv,
)
from bll_scheduler.solver import generate_schedule
from bll_scheduler.validator import build_rules_report, verify_schedule_independent


def _mini_spring_config(**kwargs) -> SeasonConfig:
    base = dict(
        league_name="Bellaire Little League",
        season_label="Spring 2027 Test",
        practice_start=date(2027, 2, 1),
        practice_only_end=date(2027, 2, 13),
        games_start=date(2027, 2, 15),
        last_game=date(2027, 3, 27),
        last_practice=date(2027, 3, 27),
        divisions=[
            DivisionConfig(
                code="AL",
                name="American League",
                teams=["AL 1", "AL 2", "AL 3", "AL 4"],
                target_games=4,
                target_inseason_practices=2,
                allowed_weekdays=[0, 2, 4, 5],
                game_fields=["Tiras", "Weston"],
                practice_fields=["Tiras", "Weston"],
                weekday_game_times=["5:30pm", "7:30pm"],
                weekend_game_times=["9:00am", "11:00am"],
                game_duration_min=120,
                practice_duration_min=90,
            ),
            DivisionConfig(
                code="RL",
                name="Rookie League",
                teams=["RL 1", "RL 2", "RL 3", "RL 4"],
                target_games=4,
                target_inseason_practices=2,
                allowed_weekdays=[1, 3, 5],
                game_fields=["Kindle", "Fox"],
                practice_fields=["Kindle", "Fox"],
                weekday_game_times=["5:30pm", "7:00pm"],
                weekend_game_times=["9:00am", "10:30am"],
                game_duration_min=90,
                practice_duration_min=90,
            ),
        ],
    )
    base.update(kwargs)
    return SeasonConfig(**base)


def test_json_and_excel_round_trip():
    cfg = _mini_spring_config(
        scrimmages=[
            ScrimmageRule("AL", 1, date(2027, 2, 8), date(2027, 2, 13)),
            ScrimmageRule("RL", 2, date(2027, 2, 9), date(2027, 2, 13)),
        ],
        special_events=[
            SpecialEventRule("Moms Weekend", "AL", date(2027, 3, 5), date(2027, 3, 5), "Game", True),
            SpecialEventRule("Moms Weekend", "RL", date(2027, 3, 6), date(2027, 3, 6), "Game", False),
            SpecialEventRule("All-Star Showcase", "AL", date(2027, 3, 13), date(2027, 3, 13), "Exhibition", False),
        ],
        rice_day=RiceDayConfig(
            enabled=True,
            start_date=date(2027, 3, 20),
            end_date=date(2027, 3, 20),
            no_games_at_other_fields=True,
            start_time="10:00am",
            minutes_between_games=60,
        ),
        date_window_rules=[
            DateWindowRule("RL", date(2027, 2, 15), date(2027, 3, 6), [5], 1, 2, "Early Sat only"),
            DateWindowRule("RL", date(2027, 3, 8), date(2027, 3, 27), [1, 3, 5], 2, 1, "Late ramp-up"),
        ],
    )

    # JSON round-trip
    cfg_json = SeasonConfig.from_json(cfg.to_json())
    assert len(cfg_json.scrimmages) == 2
    assert cfg_json.scrimmages[0].window_start == date(2027, 2, 8)
    assert len(cfg_json.special_events) == 3
    assert cfg_json.special_events[0].counts_toward_standings is True
    assert cfg_json.special_events[1].counts_toward_standings is False
    assert cfg_json.rice_day.enabled is True
    assert cfg_json.rice_day.no_games_at_other_fields is True
    assert len(cfg_json.date_window_rules) == 2
    assert cfg_json.date_window_rules[0].allowed_game_days == [5]
    assert cfg_json.date_window_rules[0].max_games_per_week == 1

    # Structured Excel round-trip
    wb_bytes = export_to_workbook(cfg_json)
    cfg_xl = load_from_workbook(wb_bytes)
    assert len(cfg_xl.scrimmages) == 2
    assert cfg_xl.scrimmages[1].count == 2
    assert len(cfg_xl.special_events) == 3
    assert cfg_xl.special_events[2].event_type == "Exhibition"
    assert cfg_xl.rice_day.enabled is True
    assert cfg_xl.rice_day.start_date == date(2027, 3, 20)
    assert len(cfg_xl.date_window_rules) == 2
    assert cfg_xl.date_window_rules[1].max_practices_per_week == 1


def test_backward_compatibility_legacy_workbook_and_master_template(tmp_path):
    # Master template loads cleanly with disabled Rice Day, 10:00am start time, and 0 active scrimmages
    tpl = load_bll_fall_2026_template()
    assert tpl.rice_day.enabled is False
    assert tpl.rice_day.start_time == "10:00am"
    assert [s for s in tpl.scrimmages if s.is_active()] == []
    assert tpl.special_events == []
    assert tpl.date_window_rules == []

    # Legacy JSON without any new keys loads cleanly
    raw = tpl.to_dict()
    for k in ("scrimmages", "special_events", "rice_day", "date_window_rules"):
        raw.pop(k, None)
    old_json = SeasonConfig.from_dict(raw)
    assert old_json.scrimmages == []
    assert old_json.special_events == []
    assert old_json.rice_day.enabled is False
    assert old_json.date_window_rules == []

    # Legacy workbook with old sheet name + bogus Rice Day datetime 2026-08-21
    src = Path("inputs/Bellaire_Little_League_Season_Configuration_Template.xlsx")
    wb = openpyxl.load_workbook(src)
    ws = wb["Scrimmage & Special Games"]
    ws.title = "Scrimmages & Special"
    ws["B17"] = datetime(2026, 8, 21, 0, 0)  # bogus date-only datetime for Start Time
    legacy_path = tmp_path / "legacy_scrim.xlsx"
    wb.save(legacy_path)
    loaded = load_from_workbook(legacy_path)
    assert loaded.rice_day.start_time == "10:00am"
    assert [s for s in loaded.scrimmages if s.is_active()] == []


def test_scrimmages_scheduled_in_window_and_excluded_from_standings():
    cfg = _mini_spring_config(
        scrimmages=[ScrimmageRule("AL", 1, date(2027, 2, 8), date(2027, 2, 13))],
    )
    res = generate_schedule(cfg, stage_time_limit_sec=15.0, polish_time_limit_sec=5.0)
    df = res.schedule_df
    scrims = df[df["Type"] == "Scrimmage"]
    assert len(scrims) == 2  # 4 AL teams * 1 scrimmage / 2
    assert all(date(2027, 2, 8) <= d <= date(2027, 2, 13) for d in scrims["Date"])
    assert all(v == "No" for v in scrims["Counts Toward Standings"])
    assert res.attrs["scrimmage_shortfalls"] == []

    ver = verify_schedule_independent(df, cfg)
    assert ver["hard_failures"] == [], ver["hard_failures"]
    al_summary = [x for x in ver["division_summary"] if x["Division"] == "AL"][0]
    assert al_summary["Games/Team"] == 4  # Scrimmage excluded from official game total
    assert ver["total_scrimmages"] == 2


def test_scrimmage_shortfall_is_soft_and_reported():
    # Impossible scrimmage count (3 scrimmages in a 1-day window) must NOT fail the solve
    cfg = _mini_spring_config(
        scrimmages=[ScrimmageRule("AL", 3, date(2027, 2, 8), date(2027, 2, 8))],
    )
    res = generate_schedule(cfg, stage_time_limit_sec=15.0, polish_time_limit_sec=5.0)
    ver = verify_schedule_independent(res.schedule_df, cfg)
    assert ver["hard_failures"] == [], ver["hard_failures"]
    assert len(ver["scrimmage_shortfalls"]) == 4  # all 4 AL teams short of 3


def test_special_events_standing_vs_non_standing_and_no_other_events():
    cfg = _mini_spring_config(
        special_events=[
            SpecialEventRule("Moms Weekend", "AL", date(2027, 3, 5), date(2027, 3, 5), "Game", True),
            SpecialEventRule("Moms Weekend", "RL", date(2027, 3, 6), date(2027, 3, 6), "Game", False),
            SpecialEventRule("Team Pictures", "AL", date(2027, 3, 13), date(2027, 3, 13), "No Other Events", False),
        ],
    )
    res = generate_schedule(cfg, stage_time_limit_sec=15.0, polish_time_limit_sec=5.0)
    df = res.schedule_df
    ver = verify_schedule_independent(df, cfg)
    assert ver["hard_failures"] == [], ver["hard_failures"]

    # RL gets non-standing Moms Weekend games on 2027-03-06, excluded from official 4-game total
    rl_mw = df[(df["League"] == "RL") & (df["Event"] == "Moms Weekend")]
    assert len(rl_mw) == 2
    assert all(v == "No" for v in rl_mw["Counts Toward Standings"])
    rl_summary = [x for x in ver["division_summary"] if x["Division"] == "RL"][0]
    assert rl_summary["Games/Team"] == 4

    # AL has zero events on 2027-03-13 (No Other Events)
    al_pic = df[(df["League"] == "AL") & (df["Date"] == date(2027, 3, 13)) & (df["Type"] != "Open Time Slot")]
    assert al_pic.empty


def test_rice_day_schedules_exhibitions_and_blocks_other_fields():
    cfg = _mini_spring_config(
        rice_day=RiceDayConfig(
            enabled=True,
            start_date=date(2027, 3, 20),
            end_date=date(2027, 3, 20),
            no_games_at_other_fields=True,
            start_time="10:00am",
            minutes_between_games=60,
        ),
    )
    res = generate_schedule(cfg, stage_time_limit_sec=15.0, polish_time_limit_sec=5.0)
    df = res.schedule_df
    ver = verify_schedule_independent(df, cfg)
    assert ver["hard_failures"] == [], ver["hard_failures"]

    rice = df[(df["Type"] == "Exhibition") & (df["Event"] == "Rice Day")]
    assert len(rice) == 2
    assert list(rice["Time"]) == ["10:00am", "1:00pm"]
    assert all(f == "Rice University" for f in rice["Field"])
    assert all(v == "No" for v in rice["Counts Toward Standings"])

    # No RL games on Rice Day
    rl_on_rice = df[(df["League"] == "RL") & (df["Type"] == "Game") & (df["Date"] == date(2027, 3, 20))]
    assert rl_on_rice.empty


def test_date_window_rules_enforce_game_days_and_weekly_caps():
    cfg = _mini_spring_config(
        date_window_rules=[
            DateWindowRule("RL", date(2027, 2, 15), date(2027, 3, 6), [5], 1, 1, "Sat game + max 1 prac/wk"),
        ],
    )
    res = generate_schedule(cfg, stage_time_limit_sec=15.0, polish_time_limit_sec=5.0)
    df = res.schedule_df
    ver = verify_schedule_independent(df, cfg)
    assert ver["hard_failures"] == [], ver["hard_failures"]
    assert ver["date_window_violations"] == 0

    # All RL standing games in [2027-02-15, 2027-03-06] must be on Saturday (weekday 5)
    rl_early = df[
        (df["League"] == "RL")
        & (df["Type"] == "Game")
        & (df["Date"] >= date(2027, 2, 15))
        & (df["Date"] <= date(2027, 3, 6))
    ]
    assert all(d.weekday() == 5 for d in rl_early["Date"])

    # Validator catches an injected Date-Window violation
    bad = pd.concat([
        df,
        pd.DataFrame([{
            "Date": date(2027, 2, 16),  # Tuesday inside Sat-only window
            "Day": "Tue",
            "Time": "5:30pm",
            "Field": "Kindle",
            "League": "RL",
            "Type": "Game",
            "Home": "RL 1",
            "Away": "RL 2",
            "Event": "",
            "Counts Toward Standings": "Yes",
        }]),
    ], ignore_index=True)
    bad_ver = verify_schedule_independent(bad, cfg)
    assert bad_ver["date_window_violations"] >= 1


def test_exports_include_scrimmage_exhibition_event_and_non_standing_tags():
    cfg = _mini_spring_config(
        scrimmages=[ScrimmageRule("AL", 1, date(2027, 2, 8), date(2027, 2, 13))],
        rice_day=RiceDayConfig(True, date(2027, 3, 20), date(2027, 3, 20), True, "10:00am", 60),
    )
    res = generate_schedule(cfg, stage_time_limit_sec=15.0, polish_time_limit_sec=5.0)
    df = res.schedule_df

    # CSV has Event and Counts Toward Standings columns
    csv_text = export_schedule_csv(df).decode("utf-8")
    header = csv_text.splitlines()[0]
    assert "Event" in header and "Counts Toward Standings" in header
    assert "Rice Day" in csv_text and "Scrimmage" in csv_text

    # ICS has Scrimmage, Exhibition, and Non-Standing notation
    ics_text = export_ics_bytes(df, config=cfg).decode("utf-8")
    assert "Rice Day" in ics_text
    assert "Scrimmage" in ics_text
    assert "Non-Standing" in ics_text

    # Website JSON has S/E records with standings="No" while standard Games keep exact 8 keys
    recs = json.loads(export_bll_website_json(df, cfg))
    s_recs = [r for r in recs if r["type"] == "S"]
    e_recs = [r for r in recs if r["type"] == "E"]
    std_g = [r for r in recs if r["type"] == "G" and "event" not in r]
    assert len(s_recs) == 2 and all(r.get("standings") == "No" for r in s_recs)
    assert len(e_recs) == 2 and all(r.get("event") == "Rice Day" and r.get("standings") == "No" for r in e_recs)
    assert std_g and all(list(r.keys()) == ["type", "division", "home", "away", "team", "date", "time", "venue"] for r in std_g)

    # Rules report includes Date-Window Rules and Pre-Season Scrimmages rows
    rep = build_rules_report(df, cfg)
    rules = set(rep["Rule"].tolist())
    assert "Date-Window Rules (Allowed Days & Weekly Caps)" in rules
    assert "Pre-Season Scrimmages (Soft)" in rules


def test_scrimmages_use_nonregular_days_and_dates_after_official_start():
    from bll_scheduler.config import BlackoutRule
    from bll_scheduler.solver import _schedule_non_standing_games

    cfg = _mini_spring_config(
        practice_only_end=date(2027, 2, 7),
        games_start=date(2027, 2, 8),
        scrimmages=[ScrimmageRule("AL", 1, date(2027, 2, 8), date(2027, 2, 13))],
    )
    al = cfg.divisions[0]
    al.allowed_weekdays = [0, 2, 4]
    al.game_fields = ["Tiras"]
    al.weekday_game_times = ["5:30pm"]

    def busy(day):
        return [
            {"Date": date(2027, 2, day), "Day": date(2027, 2, day).strftime("%a"),
             "Time": "5:30pm", "Field": "Tiras" if i == 0 else "Weston", "League": "AL",
             "Type": "Game" if i == 0 else "Practice",
             "Home": al.teams[i], "Away": al.teams[i + 1], "Event": "",
             "Counts Toward Standings": "Yes", "_duration_min": 120}
            for i in (0, 2)
        ]

    # Official games occupy both regular days after the season starts; Saturday is blacked out.
    existing = busy(8) + busy(10) + busy(11) + busy(12)
    cfg.blackouts = [BlackoutRule(date=date(2027, 2, 13), description="No games or practices", kind="full", leagues=[])]
    rows, shortfalls = _schedule_non_standing_games(cfg, existing)
    assert len(shortfalls) == 2  # One Tuesday slot fits only two teams.
    assert {r["Date"] for r in rows} == {date(2027, 2, 9)}  # Tuesday, not an AL regular day
    assert len(rows) == 1  # Only one field/time slot on Tuesday.
    assert all(r["Counts Toward Standings"] == "No" for r in rows)

    # Tuesday blackout: Friday (after official start) is the remaining open day.
    existing = busy(8) + busy(10) + busy(11)
    cfg.blackouts.append(BlackoutRule(date=date(2027, 2, 9), description="No games or practices", kind="full", leagues=[]))
    rows, shortfalls = _schedule_non_standing_games(cfg, existing)
    assert {r["Date"] for r in rows} == {date(2027, 2, 12)}

    # With two open Tuesday slots, all four teams scrimmage on a nonregular day.
    cfg.blackouts = [BlackoutRule(date=date(2027, 2, 13), description="No games or practices", kind="full", leagues=[])]
    rows, shortfalls = _schedule_non_standing_games(cfg, busy(8) + busy(10) + busy(12))
    assert shortfalls == []
    assert len(rows) == 2
    assert {r["Date"] for r in rows} == {date(2027, 2, 9), date(2027, 2, 11)}
    df = pd.DataFrame(busy(8) + busy(10) + busy(12) + rows)
    ver = verify_schedule_independent(df, cfg)
    assert ver["allowed_day_violations"] == 0
    assert ver["blackout_violations"] == 0
    assert ver["doubleheaders"] == 0
    assert ver["field_overlaps"] == 0


def test_spring_2027_al_scrimmage_window_through_tuesday_feb_9():
    # Cody, Dec 30, 2026: AL's 5th scrimmage may use another evening before official
    # games start Wed 2/10. Tue 2/9 can share Weston/Tiras with NL, so the window is
    # Mon 2/8-Tue 2/9 and does not extend past Tue 2/9.
    cfg = load_from_workbook(Path(__file__).resolve().parents[1] / "inputs" / "Bellaire_Little_League_Spring_2027_Configuration.xlsx")
    sr = cfg.get_scrimmage_rule("AL")
    assert sr.count == 1
    assert (sr.window_start, sr.window_end) == (date(2027, 2, 8), date(2027, 2, 9))


def test_spring_2027_rookie_games_are_saturday_only():
    cfg = load_from_workbook(Path(__file__).resolve().parents[1] / "inputs" / "Bellaire_Little_League_Spring_2027_Configuration.xlsx")
    rl = cfg.division_map()["RL"]
    assert set(rl.allowed_weekdays) == {1, 3, 5}
    assert rl.target_games == 10
    # Through 3/27: Saturday-only games
    for d in (date(2027, 2, 16), date(2027, 3, 18), date(2027, 3, 20)):
        assert cfg.allowed_game_weekdays_for(rl, d) == {5}
    # Starting 3/29: Tue/Thu/Sat games allowed
    for d in (date(2027, 4, 13), date(2027, 4, 15)):
        assert cfg.allowed_game_weekdays_for(rl, d) == {1, 3, 5}


def test_spring_2027_al_fifth_scrimmage_uses_weston_or_tiras_not_bayland():
    from bll_scheduler.solver import _schedule_non_standing_games
    cfg = load_from_workbook(Path(__file__).resolve().parents[1] / "inputs" / "Bellaire_Little_League_Spring_2027_Configuration.xlsx")
    rows, shortfalls = _schedule_non_standing_games(cfg, [])
    # AL has 10 teams (even) so zero AL shortfalls; NL has 13 teams (odd) so at most 1 parity shortfall
    assert [s for s in shortfalls if s["league"] == "AL"] == []
    assert len([s for s in shortfalls if s["league"] == "NL"]) <= 1
    al = [r for r in rows if r["League"] == "AL" and r["Type"] == "Scrimmage"]
    assert len(al) == 5
    assert all(r["Field"] in ("Weston", "Tiras") for r in al)
    assert all(r["Date"] <= date(2027, 2, 9) for r in al)
    assert sum(1 for r in al if r["Date"] == date(2027, 2, 8)) == 4
    extra = [r for r in al if r["Date"] != date(2027, 2, 8)]
    assert len(extra) == 1
    assert extra[0]["Date"] == date(2027, 2, 9)
    assert extra[0]["Field"] in ("Weston", "Tiras")
