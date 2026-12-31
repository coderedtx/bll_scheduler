"""Tests for generic Soft & Flex rules: inert when off/absent, applied when on, flex-safe."""

from datetime import date
import pytest

from bll_scheduler.config import (
    DivisionConfig,
    FlexConfig,
    SeasonConfig,
    SpecialEventRule,
    parse_optional_date,
)
from bll_scheduler.soft_flex import (
    BYE_PRACTICE,
    PRACTICE_FIELD_ORDER,
    PREFERRED_LAST_PRACTICE,
    PREFERRED_WINDOW_DAYS,
    SoftFlexRule,
    apply_soft_flex_rules,
    validate_soft_flex_rules,
)
from bll_scheduler.solver import generate_schedule
from bll_scheduler.validator import verify_schedule_independent


def _generic_config(
    n_teams: int = 4,
    allowed_weekdays=(0, 2, 5),
    target_games: int = 3,
    target_practices: int = 2,
    max_touches: int = 3,
    soft_flex_rules=None,
    special_events=None,
    last_game=date(2028, 3, 25),
    last_practice=date(2028, 4, 8),
) -> SeasonConfig:
    teams = [f"Club {i + 1}" for i in range(n_teams)]
    div = DivisionConfig(
        code="DIV-A",
        name="Division Alpha",
        teams=teams,
        target_games=target_games,
        target_inseason_practices=target_practices,
        allowed_weekdays=list(allowed_weekdays),
        game_fields=["North", "South"],
        overflow_game_fields=[],
        practice_fields=["North", "South", "East"],
        overflow_practice_fields=["West"],
        weekday_game_times=["5:30pm", "7:00pm"],
        weekend_game_times=["9:00am", "10:30am", "12:00pm", "1:30pm"],
        game_duration_min=90,
        practice_duration_min=90,
        max_touches_per_week=max_touches,
    )
    cfg = SeasonConfig(
        league_name="Generic Youth League",
        season_label="Test Season 2028",
        practice_start=date(2028, 2, 28),
        practice_only_end=date(2028, 3, 4),
        games_start=date(2028, 3, 6),
        last_game=last_game,
        last_practice=last_practice,
        divisions=[div],
        flex=FlexConfig(enabled=True),
        special_events=list(special_events or []),
        soft_flex_rules=list(soft_flex_rules or []),
    )
    apply_soft_flex_rules(cfg)
    return cfg


def test_practice_field_overflow_order_inert_when_absent_and_applied_when_on():
    cfg_off = _generic_config()
    assert cfg_off.divisions[0].practice_fields == ["North", "South", "East"]
    assert cfg_off.divisions[0].overflow_practice_fields == ["West"]

    rule = SoftFlexRule(
        rule=PRACTICE_FIELD_ORDER,
        label="Practice-field overflow order",
        league="DIV-A",
        field_name="North, South",
        setting_min="East",
        priority="Must",
    )
    cfg_on = _generic_config(soft_flex_rules=[rule])
    assert validate_soft_flex_rules(cfg_on) == []
    assert cfg_on.divisions[0].practice_fields == ["North", "South"]
    assert cfg_on.divisions[0].overflow_practice_fields == ["East"]

    # Setting overflow to 'None' clears overflow practice fields completely
    rule_none = SoftFlexRule(
        rule=PRACTICE_FIELD_ORDER,
        label="Practice-field overflow order",
        league="DIV-A",
        field_name="North",
        setting_min="None",
        priority="Must",
    )
    cfg_none = _generic_config(soft_flex_rules=[rule_none])
    assert cfg_none.divisions[0].practice_fields == ["North"]
    assert cfg_none.divisions[0].overflow_practice_fields == []


def test_preferred_last_practice_date_inert_when_absent_and_applied_when_on():
    # When absent, practices may be placed freely through last_practice (2028-04-08)
    cfg_off = _generic_config(target_games=2, target_practices=2)
    res_off = generate_schedule(cfg_off, stage_time_limit_sec=10.0, polish_time_limit_sec=5.0)
    assert verify_schedule_independent(res_off.schedule_df, cfg_off)["hard_failures"] == []

    # When ON as Strongly prefer with cutoff 2028-03-25 (plenty of room before cutoff), 0 practices after cutoff
    cutoff = date(2028, 3, 25)
    rule = SoftFlexRule(
        rule=PREFERRED_LAST_PRACTICE,
        label="Preferred last practice date",
        league="DIV-A",
        setting_min=cutoff.isoformat(),
        window_end=cutoff.isoformat(),
        priority="Strongly prefer",
    )
    cfg_on = _generic_config(target_games=2, target_practices=2, soft_flex_rules=[rule])
    assert validate_soft_flex_rules(cfg_on) == []
    res_on = generate_schedule(cfg_on, stage_time_limit_sec=10.0, polish_time_limit_sec=5.0)
    df = res_on.schedule_df
    pracs = df[df["Type"] == "Practice"]
    late = [d for d in pracs["Date"].map(parse_optional_date) if d > cutoff]
    assert late == []


def test_preferred_allowed_days_in_window_inert_when_absent_and_applied_when_on():
    # Restrict week 2028-03-20..2028-03-26 to Monday (0) only, as Must
    rule = SoftFlexRule(
        rule=PREFERRED_WINDOW_DAYS,
        label="Preferred allowed days in window",
        league="DIV-A",
        allowed_nights=[0],
        counts="All activities",
        priority="Must",
        window_start="2028-03-20",
        window_end="2028-03-26",
    )
    cfg_on = _generic_config(target_games=2, target_practices=2, soft_flex_rules=[rule])
    assert validate_soft_flex_rules(cfg_on) == []
    res_on = generate_schedule(cfg_on, stage_time_limit_sec=10.0, polish_time_limit_sec=5.0)
    df = res_on.schedule_df
    act = df[df["Type"].isin(["Game", "Practice"])].copy()
    act["_d"] = act["Date"].map(parse_optional_date)
    in_win = act[(act["_d"] >= date(2028, 3, 20)) & (act["_d"] <= date(2028, 3, 26))]
    assert all(d.weekday() == 0 for d in in_win["_d"])


def test_bye_team_practice_inert_when_off_and_applied_when_on():
    # 3-team odd division playing Saturdays (5) + Mondays (0)
    # When OFF (mode_toggle='No'), solo Saturday practices are NOT forced
    rule_off = SoftFlexRule(
        rule=BYE_PRACTICE,
        label="Bye-team practice after last Saturday game",
        league="DIV-A",
        mode_toggle="No",
        priority="Strongly prefer",
    )
    cfg_off = _generic_config(
        n_teams=3,
        allowed_weekdays=(0, 5),
        target_games=2,
        target_practices=2,
        max_touches=2,
        soft_flex_rules=[rule_off],
    )
    res_off = generate_schedule(cfg_off, stage_time_limit_sec=10.0, polish_time_limit_sec=5.0)
    assert verify_schedule_independent(res_off.schedule_df, cfg_off)["hard_failures"] == []

    # When ON (mode_toggle='Yes', Priority='Strongly prefer'), Saturday bye team gets a Saturday practice
    rule_on = SoftFlexRule(
        rule=BYE_PRACTICE,
        label="Bye-team practice after last Saturday game",
        league="DIV-A",
        mode_toggle="Yes",
        priority="Strongly prefer",
    )
    cfg_on = _generic_config(
        n_teams=3,
        allowed_weekdays=(0, 5),
        target_games=4,
        target_practices=2,
        max_touches=2,
        last_game=date(2028, 4, 8),
        last_practice=date(2028, 4, 8),
        soft_flex_rules=[rule_on],
    )
    res_on = generate_schedule(cfg_on, stage_time_limit_sec=10.0, polish_time_limit_sec=5.0)
    df = res_on.schedule_df
    assert verify_schedule_independent(df, cfg_on)["hard_failures"] == []
    act = df[df["Type"].isin(["Game", "Practice"])].copy()
    act["_d"] = act["Date"].map(parse_optional_date)
    sat_g = act[(act["Type"] == "Game") & (act["_d"].map(lambda x: x.weekday() == 5))]
    sat_p = act[(act["Type"] == "Practice") & (act["_d"].map(lambda x: x.weekday() == 5))]
    assert not sat_g.empty
    hits = 0
    for sd in sorted(sat_g["_d"].unique()):
        playing = set(sat_g[sat_g["_d"] == sd]["Home"]) | set(sat_g[sat_g["_d"] == sd]["Away"])
        byes = [t for t in cfg_on.divisions[0].teams if t not in playing]
        practicing = set(sat_p[sat_p["_d"] == sd]["Home"]) | set(sat_p[sat_p["_d"] == sd]["Away"])
        for bt in byes:
            if bt in practicing:
                hits += 1
    assert hits >= 1


def test_max_touches_per_week_counts_non_standing_special_games():
    # Non-standing special game on Sat 2028-03-18 must count toward max_touches_per_week=2
    se = SpecialEventRule(
        event_name="Exhibition Day",
        league="DIV-A",
        start_date=date(2028, 3, 18),
        end_date=date(2028, 3, 18),
        event_type="Game",
        counts_toward_standings=False,
    )
    cfg = _generic_config(
        n_teams=4,
        allowed_weekdays=(0, 2, 5),
        target_games=3,
        target_practices=2,
        max_touches=2,
        special_events=[se],
    )
    res = generate_schedule(cfg, stage_time_limit_sec=10.0, polish_time_limit_sec=5.0)
    val = verify_schedule_independent(res.schedule_df, cfg)
    assert val["hard_failures"] == []
