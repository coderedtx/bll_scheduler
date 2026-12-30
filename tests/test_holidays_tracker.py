"""Unit tests for the Holidays & Blackout Dates Tracker, seasonal suggestions, and BS-42 UI rules."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from bll_scheduler import (
    BlackoutRule,
    HolidayBlackout,
    SeasonConfig,
    blackout_rules_to_holidays,
    expand_holidays_to_blackout_rules,
    export_to_workbook,
    load_from_workbook,
    load_generic_spring_sample,
    suggest_holidays_for_season,
)
from bll_scheduler.config import export_config_to_csv_bytes, load_config_from_csv_bytes

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_holiday_active_toggle_and_scopes():
    cfg = load_generic_spring_sample()
    div_code = cfg.divisions[0].code
    other_code = cfg.divisions[1].code
    cfg.holidays = [
        HolidayBlackout("Spring Break", date(2027, 3, 8), date(2027, 3, 12), "School Break", "All Events", active=True),
        HolidayBlackout("Passover (1st-2nd Nights)", date(2027, 4, 21), date(2027, 4, 23), "Jewish Holiday", "All Events", active=False),
        HolidayBlackout("League Event", date(2027, 4, 10), date(2027, 4, 10), "League / Custom", "Games Only", active=True, leagues=[div_code]),
        HolidayBlackout("Field Maint", date(2027, 4, 11), date(2027, 4, 11), "League / Custom", "Practices Only", active=True),
    ]
    cfg.blackouts = expand_holidays_to_blackout_rules(cfg.holidays)
    cfg.spring_break_start = None
    cfg.spring_break_end = None

    # Active multi-day All Events blocks every date in [start, end]
    for day in range(8, 13):
        d = date(2027, 3, day)
        assert cfg.date_blocks_event(d, "Game", div_code) is True
        assert cfg.date_blocks_event(d, "Practice", div_code) is True

    # Inactive holiday does NOT block
    assert cfg.date_blocks_event(date(2027, 4, 22), "Game", div_code) is False
    assert cfg.date_blocks_event(date(2027, 4, 22), "Practice", div_code) is False

    # Toggling Active back ON immediately blocks
    cfg.holidays[1].active = True
    assert cfg.date_blocks_event(date(2027, 4, 22), "Game", div_code) is True

    # Games Only + division-scoped
    assert cfg.date_blocks_event(date(2027, 4, 10), "Game", div_code) is True
    assert cfg.date_blocks_event(date(2027, 4, 10), "Practice", div_code) is False
    assert cfg.date_blocks_event(date(2027, 4, 10), "Game", other_code) is False

    # Practices Only
    assert cfg.date_blocks_event(date(2027, 4, 11), "Practice", div_code) is True
    assert cfg.date_blocks_event(date(2027, 4, 11), "Game", div_code) is False


def test_legacy_blackouts_and_spring_break_conversion():
    rules = [
        BlackoutRule(date=date(2026, 9, 11), description="Rosh Hashanah", kind="full", leagues=[]),
        BlackoutRule(date=date(2026, 9, 12), description="Rosh Hashanah", kind="full", leagues=[]),
        BlackoutRule(date=date(2026, 9, 13), description="Rosh Hashanah", kind="full", leagues=[]),
        BlackoutRule(date=date(2026, 9, 21), description="Yom Kippur", kind="games_blocked", leagues=["AL"]),
    ]
    hols = blackout_rules_to_holidays(
        rules,
        spring_break_start=date(2027, 3, 15),
        spring_break_end=date(2027, 3, 19),
    )
    by_name = {h.name: h for h in hols}
    assert by_name["Rosh Hashanah"].start_date == date(2026, 9, 11)
    assert by_name["Rosh Hashanah"].end_date == date(2026, 9, 13)
    assert by_name["Rosh Hashanah"].category == "Jewish Holiday"
    assert by_name["Rosh Hashanah"].scope == "All Events"
    assert by_name["Yom Kippur"].scope == "Games Only"
    assert by_name["Yom Kippur"].leagues == ["AL"]
    assert by_name["Spring Break"].start_date == date(2027, 3, 15)
    assert by_name["Spring Break"].end_date == date(2027, 3, 19)
    assert by_name["Spring Break"].category == "School Break"


def test_suggest_holidays_spring_2027_and_fall_2026_no_overwrite():
    # Spring 2027 window: Feb 1 -> May 15, 2027
    sp = suggest_holidays_for_season(date(2027, 2, 1), date(2027, 5, 15))
    sp_names = {h.name: h for h in sp}
    assert "Presidents Day" in sp_names
    assert "Spring Break" in sp_names
    assert "Good Friday / Easter Weekend" in sp_names
    assert sp_names["Good Friday / Easter Weekend"].start_date == date(2027, 3, 26)
    assert sp_names["Good Friday / Easter Weekend"].end_date == date(2027, 3, 28)
    assert "Passover (1st-2nd Nights)" in sp_names
    assert sp_names["Passover (1st-2nd Nights)"].start_date == date(2027, 4, 21)
    assert sp_names["Passover (1st-2nd Nights)"].end_date == date(2027, 4, 23)
    assert sp_names["Passover (1st-2nd Nights)"].category == "Jewish Holiday"

    # Fall 2026 window: Aug 24 -> Nov 25, 2026
    fa = suggest_holidays_for_season(date(2026, 8, 24), date(2026, 11, 25))
    fa_names = {h.name: h for h in fa}
    assert "Labor Day" in fa_names
    assert fa_names["Labor Day"].start_date == date(2026, 9, 7)
    assert "Rosh Hashanah" in fa_names
    assert fa_names["Rosh Hashanah"].start_date == date(2026, 9, 11)
    assert "Yom Kippur" in fa_names
    assert fa_names["Yom Kippur"].start_date == date(2026, 9, 20)
    assert "Thanksgiving Break" in fa_names

    # Never overwrite existing holidays
    existing = [
        HolidayBlackout("Spring Break", date(2027, 3, 15), date(2027, 3, 19), "School Break", "All Events", active=False),
    ]
    sp_more = suggest_holidays_for_season(date(2027, 2, 1), date(2027, 5, 15), existing=existing)
    assert all("spring break" not in h.name.lower() for h in sp_more)


def test_holidays_xlsx_and_csv_roundtrip():
    cfg = load_generic_spring_sample()
    cfg.holidays = [
        HolidayBlackout("Spring Break", date(2027, 3, 15), date(2027, 3, 19), "School Break", "All Events", active=True),
        HolidayBlackout("Passover (1st-2nd Nights)", date(2027, 4, 21), date(2027, 4, 23), "Jewish Holiday", "All Events", active=False),
        HolidayBlackout("Memorial Day", date(2027, 5, 31), date(2027, 5, 31), "Civic / Federal", "Games Only", active=True),
    ]
    cfg.blackouts = expand_holidays_to_blackout_rules(cfg.holidays)
    cfg.spring_break_start = None
    cfg.spring_break_end = None

    xlsx_bytes = export_to_workbook(cfg)
    loaded_xlsx = load_from_workbook(xlsx_bytes)
    assert len(loaded_xlsx.holidays) == 3
    by_name = {h.name: h for h in loaded_xlsx.holidays}
    assert by_name["Spring Break"].active is True
    assert by_name["Spring Break"].end_date == date(2027, 3, 19)
    assert by_name["Passover (1st-2nd Nights)"].active is False
    assert by_name["Memorial Day"].scope == "Games Only"
    # Expanded blackouts only include active rows (5 days + 1 day = 6)
    assert len(loaded_xlsx.blackouts) == 6

    csv_bytes = export_config_to_csv_bytes(cfg)
    assert b"#SECTION,Holidays" in csv_bytes
    loaded_csv = load_config_from_csv_bytes(csv_bytes)
    assert len(loaded_csv.holidays) == 3
    csv_by_name = {h.name: h for h in loaded_csv.holidays}
    assert csv_by_name["Passover (1st-2nd Nights)"].active is False
    assert csv_by_name["Memorial Day"].scope == "Games Only"
    assert len(loaded_csv.blackouts) == 6


def test_holidays_module_is_generic_and_app_ui_rules():
    hol_src = (REPO_ROOT / "bll_scheduler" / "holidays.py").read_text(encoding="utf-8")
    for forbidden in ("Bellaire", "BLL", "Weston", "Tiras", "Kindle", "Bayland"):
        assert forbidden not in hol_src

    app_src = (REPO_ROOT / "app.py").read_text(encoding="utf-8")
    assert "Include Spring Break Blackout" not in app_src
    assert "Suggest Holidays for Season" in app_src
    assert "Oswald" in app_src
    assert "bll-sidebar-brand-title" in app_src
    # Dashboard tab (:first-of-type) is insulated from non-Dashboard compact spacing CSS
    assert '[role="tabpanel"]:not(:first-of-type) [data-testid="stVerticalBlock"]' in app_src
    # Multi-Team Coaches sits inside 9. Soft and Flex Rules (optional)
    idx_sec9 = app_src.index('with st.expander("9. Soft and Flex Rules (optional)"')
    idx_coaches = app_src.index('with st.container(key="season_inputs_coaches"):')
    assert idx_coaches > idx_sec9
