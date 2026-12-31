from datetime import date

import pandas as pd
import pytest

from bll_scheduler import assistant
from bll_scheduler.config import BlackoutRule, DivisionConfig, SeasonConfig, SpecialEventRule
from bll_scheduler.holidays import HolidayBlackout
from bll_scheduler.utilization import analyze_league_limits, compute_utilization


def synthetic():
    # Three weeks, Monday-based. Monday and Saturday are open.
    a = DivisionConfig(
        code="X1", name="Synthetic One", teams=["Alpha", "Beta"],
        target_games=2, target_inseason_practices=1,
        allowed_weekdays=[0, 5],
        game_fields=["North"], practice_fields=["North"],
        weekday_game_times=["5:00pm", "6:00pm"],
        weekend_game_times=["9:00am", "10:00am", "11:00am"],
        practice_times=["5:00pm", "6:00pm"],
        game_duration_min=60, practice_duration_min=60,
        max_touches_per_week=2,
    )
    return SeasonConfig(
        league_name="Synthetic", season_label="Test",
        practice_start=date(2030, 1, 28),
        practice_only_end=date(2030, 1, 27),
        games_start=date(2030, 1, 28),
        last_game=date(2030, 2, 16),
        last_practice=date(2030, 2, 16),
        divisions=[a],
    )


def row(day, tm, typ="Game", field="North", league="X1", home="Alpha", away="Beta"):
    return {"Date": day, "Time": tm, "Field": field, "League": league,
            "Type": typ, "Home": home, "Away": away}


def test_overlapping_leagues_and_practice_grids_count_once():
    cfg = synthetic()
    second = DivisionConfig(**{
        **cfg.divisions[0].__dict__,
        "code": "X2", "name": "Synthetic Two", "teams": ["Gamma", "Delta"],
        "weekday_game_times": ["5:30pm"],
        "practice_times": ["5:30pm"],
    })
    cfg.divisions.append(second)
    cfg.__post_init__()
    u = compute_utilization(cfg)
    # Three weeks: Monday has two slots, Saturday has three.
    assert u.fields == ["North"]
    assert u.get("North", "Weeknights").available == 6
    assert u.get("North", "Saturdays").available == 9
    assert u.get("North").available == 15
    assert u.get("North").used == 0


def test_closed_dates_and_partial_blackouts_are_excluded():
    cfg = synthetic()
    cfg.blackouts = [
        BlackoutRule(date(2030, 1, 28), "Closed"),
        BlackoutRule(date(2030, 2, 4), "No games", kind="games_blocked"),
    ]
    cfg.spring_break_start = cfg.spring_break_end = date(2030, 2, 9)
    cfg.special_events = [
        SpecialEventRule(event_name="Closed day", league="X1",
                         start_date=date(2030, 2, 11), end_date=date(2030, 2, 11),
                         event_type="No Other Events", counts_toward_standings=False)
    ]
    u = compute_utilization(cfg)
    # Jan 28 closed (-2), Feb 4 still open for practices, Feb 9 spring break (-3),
    # Feb 11 no events (-2).
    assert u.get("North", "Weeknights").available == 2
    assert u.get("North", "Saturdays").available == 6
    assert u.get("North").available == 8

    cfg.holidays = [
        HolidayBlackout("Holiday", date(2030, 1, 28), date(2030, 2, 4)),
        HolidayBlackout("Inactive", date(2030, 2, 16), active=False),
    ]
    u = compute_utilization(cfg)
    # Feb 9 remains open in this authoritative tracker; Feb 11 remains blocked.
    assert u.get("North").available == 6


def test_shared_practices_open_slots_and_period_totals():
    cfg = synthetic()
    df = pd.DataFrame([
        row("2030-01-28", "5:00pm", "Practice"),
        row("2030-01-28", "5:00pm", "Practice", home="Alpha", away=""),
        row("2030-01-28", "6:00pm", "Open Time Slot", home="", away=""),
        row("2030-02-02", "9:00am", "Game", field="north"),
        row("2030-02-04", "5:00pm", "Scrimmage"),
    ])
    u = compute_utilization(cfg, df)
    total = u.get("North")
    assert (total.used, total.available) == (3, 15)
    assert total.pct == pytest.approx(20)
    assert (u.get("North", "Weeknights").used, u.get("North", "Saturdays").used) == (2, 1)
    jan = u.get("North", group="Month", group_value="2030-01")
    feb = u.get("North", group="Month", group_value="2030-02")
    assert (jan.used, jan.available) == (1, 2)
    assert (feb.used, feb.available) == (2, 13)
    week = u.get("North", group="Week", group_value="2030-01-28")
    assert (week.used, week.available) == (2, 5)


def test_overflow_fields_league_dates_and_zero_capacity():
    cfg = synthetic()
    d = cfg.divisions[0]
    d.overflow_game_fields = ["South@5:00pm"]
    idle = DivisionConfig(**{
        **d.__dict__, "code": "X3", "name": "Synthetic Three",
        "teams": ["Epsilon", "Zeta"], "game_fields": ["West"],
        "practice_fields": [], "overflow_game_fields": [],
    })
    cfg.divisions.append(idle)
    d.last_game = date(2030, 2, 2)
    d.last_practice = date(2030, 2, 2)
    u = compute_utilization(cfg)
    assert "South" not in u.fields
    assert u.get("North").available == 5

    df = pd.DataFrame([row("2030-01-28", "5:00pm", field="South")])
    u = compute_utilization(cfg, df)
    assert (u.get("South").used, u.get("South").available) == (1, 1)
    assert u.outside_events == 0

    cfg.divisions = [d]
    d.allowed_weekdays = []
    u = compute_utilization(cfg, pd.DataFrame())
    assert u.get("North").available == 0
    assert u.get("North").pct is None
    assert u.get("North").label() == "—"


def test_league_limits_distinguish_team_and_field_constraints():
    cfg = synthetic()
    teams_full = []
    for mon, sat in [("2030-01-28", "2030-02-02"), ("2030-02-04", "2030-02-09"), ("2030-02-11", "2030-02-16")]:
        teams_full += [row(mon, "5:00pm", "Practice"), row(sat, "9:00am")]
    limits = analyze_league_limits(cfg, pd.DataFrame(teams_full))
    assert limits[0].classification == "team limit"
    assert "2/2 teams hit 2 touches in 3 of 3 weeks" in limits[0].summary
    assert "eligible fields 40% used" in limits[0].summary

    cfg.divisions[0].target_games = 10
    cfg.divisions[0].max_touches_per_week = 5
    second = DivisionConfig(**{
        **cfg.divisions[0].__dict__, "code": "X2", "name": "Other",
        "teams": ["Gamma", "Delta"],
    })
    cfg.divisions.append(second)
    occupied = []
    for mon, sat in [("2030-01-28", "2030-02-02"), ("2030-02-04", "2030-02-09"), ("2030-02-11", "2030-02-16")]:
        for day, times in [(mon, ["5:00pm", "6:00pm"]), (sat, ["9:00am", "10:00am", "11:00am"])]:
            for i, tm in enumerate(times):
                # Use separate teams so the first league's field is occupied by others.
                occupied.append(row(day, tm, "Practice" if i else "Game", league="X2", home="Gamma", away="Delta"))
    # Give the first league plenty of team-days so only field capacity is binding.
    occupied = []
    cfg.divisions[0].allowed_weekdays = list(range(7))
    cfg.divisions[1].allowed_weekdays = list(range(7))
    cfg.divisions[0].target_games = 2
    from datetime import timedelta
    for offset in range(20):
        day = date(2030, 1, 28) + timedelta(days=offset)
        times = ["9:00am", "10:00am", "11:00am"] if day.weekday() >= 5 else ["5:00pm", "6:00pm"]
        for i, tm in enumerate(times):
            occupied.append(row(day.isoformat(), tm, "Practice" if i else "Game",
                                league="X2", home="Gamma", away="Delta"))
    limits = analyze_league_limits(cfg, pd.DataFrame(occupied))
    assert limits[0].classification == "field limit"
    assert limits[0].field_pct == pytest.approx(100)


def test_assistant_uses_same_utilization(monkeypatch):
    cfg = synthetic()
    df = pd.DataFrame([
        row("2030-01-28", "5:00pm", "Practice"),
        row("2030-02-02", "9:00am"),
    ])
    u = compute_utilization(cfg, df)
    expected = f"**North:** {u.get('North').label()} slots used"
    for q in ("Show field utilization", "What is the field load?", "Which is the busiest field?", "How many games on North?"):
        answer = assistant._try_schedule_stats_answer(q, cfg, df)
        assert expected in answer
        assert "weeknights 1 / 6 (17%)" in answer
        assert "Saturdays 1 / 9 (11%)" in answer
    limits = assistant._try_schedule_stats_answer("What's limiting each league?", cfg, df)
    assert "X1:" in limits
