"""
Configuration dataclasses, validation, Excel workbook I/O, and presets.

All solver, validator, and rainout logic reads strictly from SeasonConfig
without any hardcoded league codes, dates, or field names.
"""

from __future__ import annotations

import io
import json
import os
import re
from dataclasses import asdict, dataclass, field
from .holidays import (
    HOLIDAY_CATEGORIES,
    HOLIDAY_SCOPES,
    HolidayBlackout,
    blackout_rules_to_holidays,
    expand_holidays_to_blackout_rules,
    suggest_holidays_for_season,
)
from datetime import date, datetime, time as dt_time, timedelta
from pathlib import Path
from typing import Any, BinaryIO, Dict, Iterable, List, Optional, Sequence, Set, Tuple, Union

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
import pandas as pd

WEEKDAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
WEEKDAY_NAME_TO_INT = {
    "mon": 0, "monday": 0,
    "tue": 1, "tues": 1, "tuesday": 1,
    "wed": 2, "wednesday": 2,
    "thu": 3, "thur": 3, "thurs": 3, "thursday": 3,
    "fri": 4, "friday": 4,
    "sat": 5, "saturday": 5,
    "sun": 6, "sunday": 6,
}


# ---------------------------------------------------------------------------
# Time & date helpers
# ---------------------------------------------------------------------------

def time_to_minutes(t: Any) -> int:
    """Parse '5:30pm', '9:00 AM', '17:30' -> minutes since midnight."""
    s = str(t or "").strip().lower().replace(" ", "")
    m = re.match(r"^(\d{1,2}):(\d{2})(am|pm)?$", s)
    if not m:
        raise ValueError(f"Invalid time string: {t!r}")
    hh = int(m.group(1))
    mm = int(m.group(2))
    ampm = m.group(3)
    if ampm == "pm" and hh != 12:
        hh += 12
    elif ampm == "am" and hh == 12:
        hh = 0
    if not (0 <= hh <= 23 and 0 <= mm <= 59):
        raise ValueError(f"Time out of range: {t!r}")
    return hh * 60 + mm


def format_time_str(t: str) -> str:
    """Normalize time string to compact lowercase e.g. '5:30pm', '9:00am'."""
    mins = time_to_minutes(t)
    hh, mm = divmod(mins, 60)
    ampm = "am" if hh < 12 else "pm"
    h12 = hh % 12
    if h12 == 0:
        h12 = 12
    return f"{h12}:{mm:02d}{ampm}"


def parse_date_strict(value: Any, field_name: str = "date") -> date:
    """Parse a date strictly; raises ValueError if missing or unparseable."""
    d = parse_optional_date(value)
    if d is None:
        raise ValueError(f"Missing or invalid required date for '{field_name}': {value!r}")
    return d


def parse_optional_date(value: Any, default_year: Optional[int] = None) -> Optional[date]:
    """Parse Excel dates, ISO strings, M/D/YYYY, or M/D (with default_year)."""
    if value is None:
        return None
    if isinstance(value, float) and pd.isna(value):
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, pd.Timestamp):
        if pd.isna(value):
            return None
        return value.date()
    s = str(value).strip()
    if not s or s.lower() in {"nan", "none", "nat", "tbd", "n/a", "-"}:
        return None
    # Strip trailing time or weekday parens
    s_clean = re.sub(r"\s*\([^)]*\)\s*", " ", s).strip()
    # Try ISO first
    for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%m/%d/%y", "%b %d, %Y", "%B %d, %Y", "%b %d %Y", "%B %d %Y"):
        try:
            return datetime.strptime(s_clean, fmt).date()
        except ValueError:
            pass
    # Try M/D without year if default_year is known
    m = re.match(r"^(\d{1,2})/(\d{1,2})$", s_clean)
    if m and default_year is not None:
        return date(default_year, int(m.group(1)), int(m.group(2)))
    # Try pandas fallback
    try:
        ts = pd.to_datetime(s_clean, errors="raise")
        if not pd.isna(ts):
            return ts.date()
    except Exception:
        pass
    return None


def parse_overflow_field_spec(spec: str) -> Tuple[str, Optional[str]]:
    """
    Parse an overflow field specification:
      'Tiras' -> ('Tiras', None)
      'Gee@7:30pm' -> ('Gee', '7:30pm')
    """
    s = str(spec).strip()
    if "@" in s:
        fld, tm = s.split("@", 1)
        return fld.strip(), format_time_str(tm.strip())
    return s, None


def format_overflow_field_spec(field_name: str, time_str: Optional[str] = None) -> str:
    if time_str:
        return f"{field_name}@{format_time_str(time_str)}"
    return field_name


def parse_weekdays_list(raw: Any) -> List[int]:
    """Parse weekday list from ints, comma-separated names ('Mon, Wed, Fri'), etc."""
    if raw is None:
        return []
    if isinstance(raw, (list, tuple, set)):
        out = []
        for item in raw:
            if isinstance(item, int) and 0 <= item <= 6:
                out.append(item)
            else:
                k = str(item).strip().lower()
                if k in WEEKDAY_NAME_TO_INT:
                    out.append(WEEKDAY_NAME_TO_INT[k])
        return sorted(set(out))
    s = str(raw).strip()
    if not s or s.lower() in {"nan", "none"}:
        return []
    out = []
    for tok in re.split(r"[,;/\s]+", s):
        tok_l = tok.strip().lower()
        if not tok_l:
            continue
        if tok_l.isdigit() and 0 <= int(tok_l) <= 6:
            out.append(int(tok_l))
        elif tok_l in WEEKDAY_NAME_TO_INT:
            out.append(WEEKDAY_NAME_TO_INT[tok_l])
    return sorted(set(out))


def format_weekdays_list(days: Sequence[int]) -> str:
    return ", ".join(WEEKDAY_NAMES[d] for d in sorted(set(days)) if 0 <= d <= 6)


def _parse_csv_list(raw: Any) -> List[str]:
    if raw is None:
        return []
    if isinstance(raw, (list, tuple)):
        return [str(x).strip() for x in raw if str(x).strip()]
    s = str(raw).strip()
    if not s or s.lower() in {"nan", "none"}:
        return []
    return [tok.strip() for tok in s.split(",") if tok.strip()]


def _parse_bool(raw: Any, default: bool = False) -> bool:
    if raw is None:
        return default
    if isinstance(raw, bool):
        return raw
    if isinstance(raw, (int, float)):
        if pd.isna(raw):
            return default
        return bool(int(raw))
    s = str(raw).strip().lower()
    if s in {"1", "true", "yes", "y", "on", "x", "enabled"}:
        return True
    if s in {"0", "false", "no", "n", "off", "disabled", ""}:
        return False
    return default


# ---------------------------------------------------------------------------
# Canonical Dataclasses
# ---------------------------------------------------------------------------

@dataclass
class BlackoutRule:
    """A calendar blackout rule, optionally scoped to specific divisions."""
    date: date
    description: str = ""
    kind: str = "full"  # "full" | "games_blocked" | "practices_blocked"
    leagues: List[str] = field(default_factory=list)  # empty => applies to all divisions

    def applies_to(self, division_code: str) -> bool:
        if not self.leagues:
            return True
        return division_code in self.leagues

    def blocks(self, event_type: str, division_code: str) -> bool:
        if not self.applies_to(division_code):
            return False
        et = str(event_type).strip().lower()
        k = (self.kind or "full").strip().lower()
        if k == "full":
            return True
        if k == "games_blocked":
            return et == "game"
        if k == "practices_blocked":
            return et == "practice"
        return True

    def to_dict(self) -> Dict[str, Any]:
        return {
            "date": self.date.isoformat(),
            "description": self.description,
            "kind": self.kind,
            "leagues": list(self.leagues),
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "BlackoutRule":
        return cls(
            date=parse_date_strict(data["date"], "blackout.date"),
            description=str(data.get("description", "")),
            kind=str(data.get("kind", "full")).strip().lower() or "full",
            leagues=[str(x).strip() for x in (data.get("leagues") or []) if str(x).strip()],
        )


# ---------------------------------------------------------------------------
# Same-field game spacing (start-to-start minutes) — Fall 2026 observed matrix
# ---------------------------------------------------------------------------

SPACING_LEAGUE_CODES: Tuple[str, ...] = ("AL", "NL", "TX", "RL", "TB")

# Default start-to-start slot spacing of the FIRST game's league, from the
# published Fall 2026 schedule (AL/NL 5:30 -> 7:30, TX 5:30 -> 7:00,
# Rookie 5:00 -> 6:20, Tee Ball 5:00 -> 6:15).
FIRST_LEAGUE_SLOT_MINUTES: Dict[str, int] = {"AL": 120, "NL": 120, "TX": 90, "RL": 80, "TB": 75}

# Ordered pairs (first league -> second league) whose same-field, same-day game
# spacing was directly observed in the published Fall 2026 schedule.
OBSERVED_FALL_2026_GAME_SPACING: Dict[Tuple[str, str], Dict[str, Any]] = {
    ("AL", "AL"): {"minutes": 120, "note": "5:30 PM -> 7:30 PM, 15x"},
    ("NL", "NL"): {"minutes": 120, "note": "5:30 PM -> 7:30 PM, 23x (1x 105 min: 5:30 PM -> 7:15 PM)"},
    ("TX", "TX"): {"minutes": 90, "note": "5:30 PM -> 7:00 PM, 21x (4x 105 min: 5:30 PM -> 7:15 PM)"},
    ("RL", "RL"): {"minutes": 80, "note": "5:00 PM -> 6:20 PM, 10x"},
    ("TB", "TB"): {"minutes": 75, "note": "5:00 PM -> 6:15 PM, 10x"},
    ("TX", "AL"): {"minutes": 120, "note": "Tiras Field, 5:30 PM -> 7:30 PM, 6x"},
    ("AL", "TX"): {"minutes": 90, "note": "Tiras Field, 5:30 PM -> 7:00 PM, 3x final (5x Sept 11 snapshot)"},
}

# Observed inter-league mixed game/practice handoffs (documented; the game
# spacing check itself applies to game -> game pairs only).
OBSERVED_FALL_2026_MIXED_HANDOFFS: List[Dict[str, Any]] = [
    {
        "first": "TB (Game or Practice)",
        "second": "TX Practice",
        "minutes": 75,
        "note": "Gee Field, 6:15 PM -> 7:30 PM",
    },
    {
        "first": "AL Practice",
        "second": "TX Practice",
        "minutes": 90,
        "note": "Tiras Field, 5:30 PM -> 7:00 PM (both directions observed)",
    },
]


def _build_default_game_spacing() -> Dict[str, Dict[str, int]]:
    matrix: Dict[str, Dict[str, int]] = {}
    for first in SPACING_LEAGUE_CODES:
        matrix[first] = {}
        for second in SPACING_LEAGUE_CODES:
            observed = OBSERVED_FALL_2026_GAME_SPACING.get((first, second))
            matrix[first][second] = int(observed["minutes"]) if observed else int(FIRST_LEAGUE_SLOT_MINUTES[first])
    return matrix


DEFAULT_GAME_SPACING_MINUTES: Dict[str, Dict[str, int]] = _build_default_game_spacing()


def normalize_spacing_division_code(code: Any) -> str:
    """Map division codes to the spacing-matrix league key (TB-MW / TB-TTh / TB -> TB)."""
    s = str(code or "").strip().upper().replace("_", "-")
    compact = re.sub(r"[\s-]+", "", s)
    if compact in {"TB", "TBMW", "TBTTH", "TBALL", "TEEBALL"} or compact.startswith("TB") or compact.startswith("TEEBALL") or compact.startswith("TBALL"):
        return "TB"
    aliases = {
        "AMERICANLEAGUE": "AL",
        "NATIONALLEAGUE": "NL",
        "TEXASLEAGUE": "TX",
        "TXLEAGUE": "TX",
        "ROOKIELEAGUE": "RL",
        "ROOKIEBALL": "RL",
        "ROOKIE": "RL",
    }
    return aliases.get(compact, s)


def default_game_spacing_minutes() -> Dict[str, Dict[str, int]]:
    """Return a fresh deep copy of the default spacing matrix."""
    return {k: dict(v) for k, v in DEFAULT_GAME_SPACING_MINUTES.items()}


def coerce_game_spacing_minutes(raw: Any) -> Dict[str, Dict[str, int]]:
    """Merge a (possibly partial or missing) spacing matrix over the defaults."""
    matrix = default_game_spacing_minutes()
    if not isinstance(raw, dict):
        return matrix
    for first, row in raw.items():
        if not isinstance(row, dict):
            continue
        fkey = normalize_spacing_division_code(first)
        target = matrix.setdefault(fkey, {})
        for second, val in row.items():
            try:
                target[normalize_spacing_division_code(second)] = int(val)
            except (TypeError, ValueError):
                continue
    return matrix


def get_min_game_spacing_minutes(
    first_div: Any,
    second_div: Any,
    matrix: Optional[Dict[str, Dict[str, int]]] = None,
    game_length_minutes: Optional[int] = None,
) -> int:
    """Minimum start-to-start minutes between a game of ``first_div`` and the next
    game of ``second_div`` on the same field and date.

    TB-MW / TB-TTh / TB normalize to TB. If the first league is not in the matrix
    (custom division), fall back to ``game_length_minutes`` when given, otherwise
    to 0 (no spacing requirement beyond the physical no-overlap rule).
    """
    src = matrix if isinstance(matrix, dict) and matrix else DEFAULT_GAME_SPACING_MINUTES
    a = normalize_spacing_division_code(first_div)
    b = normalize_spacing_division_code(second_div)
    row = src.get(a)
    if not isinstance(row, dict):
        # tolerate un-normalized keys in a custom matrix
        for k, v in src.items():
            if normalize_spacing_division_code(k) == a and isinstance(v, dict):
                row = v
                break
    if isinstance(row, dict):
        if b in row:
            try:
                return int(row[b])
            except (TypeError, ValueError):
                pass
        for k, v in row.items():
            if normalize_spacing_division_code(k) == b:
                try:
                    return int(v)
                except (TypeError, ValueError):
                    break
        # First league known, second league custom: use the first league's own spacing.
        if a in row:
            try:
                return int(row[a])
            except (TypeError, ValueError):
                pass
    if game_length_minutes is not None:
        try:
            return max(0, int(game_length_minutes))
        except (TypeError, ValueError):
            return 0
    return 0


MAX_TOUCHES_COLUMN = "Max touches per week?"


class _MissingTouches:
    pass


_MISSING_TOUCHES = _MissingTouches()


def parse_max_touches(value: Any) -> Any:
    """Normalize a touches value; retain invalid values so solving reports them."""
    if value is _MISSING_TOUCHES:
        return value
    if value is None or value is pd.NA or value is pd.NaT:
        return None
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, str) and value.strip().lower() in {"", "nan", "none", "<na>"}:
        return None
    try:
        f = float(value)
    except (TypeError, ValueError, OverflowError):
        return str(value)
    import math
    if math.isnan(f):
        return None
    if not math.isfinite(f):
        return str(value)
    if f.is_integer():
        return int(f)
    return f


def valid_max_touches(value: Any) -> bool:
    v = parse_max_touches(value) if value is not _MISSING_TOUCHES else None
    return isinstance(v, int) and not isinstance(v, bool) and 1 <= v <= 7


def migrate_weekly_touches(config: Any) -> None:
    """Prefill only absent legacy division values. Explicit blanks stay blank."""
    from .soft_flex import MAX_ACTIVITIES, max_activities_for

    legacy_global = parse_max_touches(getattr(config, "max_events_per_team_per_week", None))
    for div in config.divisions or []:
        current = getattr(div, "max_touches_per_week", _MISSING_TOUCHES)
        if current is _MISSING_TOUCHES:
            existing = max_activities_for(config, div.code)
            candidates = [parse_max_touches(v) for v in (existing, legacy_global) if v is not None]
            candidates = [v for v in candidates if v is not None]
            if candidates:
                if all(valid_max_touches(v) for v in candidates):
                    div.max_touches_per_week = min(int(v) for v in candidates)
                else:
                    div.max_touches_per_week = next(v for v in candidates if not valid_max_touches(v))
            else:
                days = {int(d) for d in (div.allowed_weekdays or [])}
                for w in config.date_window_rules_for(div.code):
                    days.update(int(d) for d in (w.allowed_game_days or []))
                div.max_touches_per_week = min(7, max(1, len(days)))
        else:
            div.max_touches_per_week = parse_max_touches(current)
    config.max_events_per_team_per_week = None


def sync_legacy_touch_rules(config: Any) -> None:
    """Keep stored legacy weekly rows consistent with the authoritative division field."""
    from dataclasses import replace
    from .soft_flex import MAX_ACTIVITIES

    out = []
    for r in config.soft_flex_rules or []:
        if r.rule != MAX_ACTIVITIES or r.max_value is None:
            out.append(r)
            continue
        affected = [d for d in config.divisions if r.applies_to(d.code)]
        if not affected:
            out.append(r)
            continue
        values = {str(d.max_touches_per_week) for d in affected}
        if len(values) == 1:
            v = affected[0].max_touches_per_week
            out.append(replace(r, max_value=v if valid_max_touches(v) else None, setting_min=""))
        else:
            for d in affected:
                v = d.max_touches_per_week
                out.append(replace(r, league=d.code, max_value=v if valid_max_touches(v) else None, setting_min=""))
    config.soft_flex_rules = out


def max_touches_errors(config: Any) -> List[str]:
    errors = []
    for div in config.divisions or []:
        if not valid_max_touches(getattr(div, "max_touches_per_week", None)):
            errors.append(
                f'Division {div.code!r}: "{MAX_TOUCHES_COLUMN}" is required and must be a whole number from 1 to 7 '
                "(Season Inputs > 2. Divisions, Targets, Allowed Days, Fields & Time Windows)."
            )
    return errors


@dataclass
class DivisionConfig:
    """Generic configuration for one Little League division."""
    code: str
    name: str
    teams: List[str]
    target_games: int = 10
    target_inseason_practices: int = 4
    allowed_weekdays: List[int] = field(default_factory=lambda: [0, 1, 2, 3, 4, 5])
    game_fields: List[str] = field(default_factory=list)
    overflow_game_fields: List[str] = field(default_factory=list)
    practice_fields: List[str] = field(default_factory=list)
    overflow_practice_fields: List[str] = field(default_factory=list)
    weekday_game_times: List[str] = field(default_factory=lambda: ["5:30pm", "7:00pm"])
    weekend_game_times: List[str] = field(default_factory=lambda: ["9:00am", "10:30am", "12:00pm", "1:30pm", "3:00pm"])
    practice_times: List[str] = field(default_factory=list)  # if empty, uses weekday/weekend game times
    game_duration_min: int = 90
    practice_duration_min: int = 90
    flex_practice_duration_min: Optional[int] = None
    early_times: List[str] = field(default_factory=lambda: ["5:00pm", "5:30pm", "9:00am", "9:30am", "10:00am"])
    late_times: List[str] = field(default_factory=lambda: ["7:00pm", "7:30pm"])
    # Optional per-division date overrides
    practice_start: Optional[date] = None
    practice_only_end: Optional[date] = None
    games_start: Optional[date] = None
    last_game: Optional[date] = None
    last_practice: Optional[date] = None
    # Special practice rules
    allow_solo_practices: bool = False
    max_consecutive_practices: int = 3
    # Required per-team limit on touches (games + practices) in one Mon-Sun week.
    max_touches_per_week: Any = _MISSING_TOUCHES

    def window_aligned_practice_duration(self) -> int:
        """Compute practice duration aligned to the gap between consecutive weekday times."""
        if self.flex_practice_duration_min is not None:
            return int(self.flex_practice_duration_min)
        if len(self.weekday_game_times) >= 2:
            mins = sorted(time_to_minutes(t) for t in self.weekday_game_times)
            gap = min(b - a for a, b in zip(mins, mins[1:]) if b > a)
            return min(int(self.practice_duration_min), int(gap))
        return int(self.practice_duration_min)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "code": self.code,
            "name": self.name,
            "teams": list(self.teams),
            "target_games": int(self.target_games),
            "target_inseason_practices": int(self.target_inseason_practices),
            "allowed_weekdays": sorted(set(int(d) for d in self.allowed_weekdays)),
            "game_fields": list(self.game_fields),
            "overflow_game_fields": list(self.overflow_game_fields),
            "practice_fields": list(self.practice_fields),
            "overflow_practice_fields": list(self.overflow_practice_fields),
            "weekday_game_times": list(self.weekday_game_times),
            "weekend_game_times": list(self.weekend_game_times),
            "practice_times": list(self.practice_times),
            "game_duration_min": int(self.game_duration_min),
            "practice_duration_min": int(self.practice_duration_min),
            "flex_practice_duration_min": self.flex_practice_duration_min,
            "early_times": list(self.early_times),
            "late_times": list(self.late_times),
            "practice_start": self.practice_start.isoformat() if self.practice_start else None,
            "practice_only_end": self.practice_only_end.isoformat() if self.practice_only_end else None,
            "games_start": self.games_start.isoformat() if self.games_start else None,
            "last_game": self.last_game.isoformat() if self.last_game else None,
            "last_practice": self.last_practice.isoformat() if self.last_practice else None,
            "allow_solo_practices": bool(self.allow_solo_practices),
            "max_consecutive_practices": int(self.max_consecutive_practices),
            **(
                {"max_touches_per_week": parse_max_touches(self.max_touches_per_week)}
                if self.max_touches_per_week is not _MISSING_TOUCHES else {}
            ),
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "DivisionConfig":
        return cls(
            code=str(data["code"]).strip(),
            name=str(data.get("name") or data["code"]).strip(),
            teams=[str(t).strip() for t in (data.get("teams") or []) if str(t).strip()],
            target_games=int(data.get("target_games", 10)),
            target_inseason_practices=int(data.get("target_inseason_practices", 4)),
            allowed_weekdays=parse_weekdays_list(data.get("allowed_weekdays", [0, 1, 2, 3, 4, 5])),
            game_fields=list(data.get("game_fields") or []),
            overflow_game_fields=list(data.get("overflow_game_fields") or []),
            practice_fields=list(data.get("practice_fields") or data.get("game_fields") or []),
            overflow_practice_fields=list(data.get("overflow_practice_fields") or []),
            weekday_game_times=list(data.get("weekday_game_times") or ["5:30pm", "7:00pm"]),
            weekend_game_times=list(data.get("weekend_game_times") or ["9:00am", "10:30am", "12:00pm", "1:30pm", "3:00pm"]),
            practice_times=list(data.get("practice_times") or []),
            game_duration_min=int(data.get("game_duration_min", 90)),
            practice_duration_min=int(data.get("practice_duration_min", 90)),
            flex_practice_duration_min=(
                int(data["flex_practice_duration_min"])
                if data.get("flex_practice_duration_min") is not None
                else None
            ),
            early_times=list(data.get("early_times") or ["5:00pm", "5:30pm", "9:00am", "9:30am", "10:00am"]),
            late_times=list(data.get("late_times") or ["7:00pm", "7:30pm"]),
            practice_start=parse_optional_date(data.get("practice_start")),
            practice_only_end=parse_optional_date(data.get("practice_only_end")),
            games_start=parse_optional_date(data.get("games_start")),
            last_game=parse_optional_date(data.get("last_game")),
            last_practice=parse_optional_date(data.get("last_practice")),
            allow_solo_practices=bool(data.get("allow_solo_practices", False)),
            max_consecutive_practices=int(data.get("max_consecutive_practices", 3)),
            max_touches_per_week=parse_max_touches(data.get("max_touches_per_week", _MISSING_TOUCHES)),
        )


@dataclass
class FlexConfig:
    """
    Ordered flex-rule levers. Strict primary rules are ALWAYS tried first;
    enabled flex levers unlock ONLY when strict rules cannot achieve targets.
    """
    enabled: bool = True
    allow_overflow_game_fields: bool = True
    allow_practice_window_alignment: bool = True
    allow_solo_practices_odd_leagues: bool = True
    allow_overflow_practice_fields: bool = True
    allow_ha_alternation_flex: bool = True
    soft_last_event_is_game: bool = True

    def active_overflow_game_fields(self) -> bool:
        return self.enabled and self.allow_overflow_game_fields

    def active_practice_window_alignment(self) -> bool:
        return self.enabled and self.allow_practice_window_alignment

    def active_solo_practices_odd_leagues(self) -> bool:
        return self.enabled and self.allow_solo_practices_odd_leagues

    def active_overflow_practice_fields(self) -> bool:
        return self.enabled and self.allow_overflow_practice_fields

    def active_ha_alternation_flex(self) -> bool:
        return self.enabled and self.allow_ha_alternation_flex

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "FlexConfig":
        if not isinstance(data, dict):
            return cls()
        return cls(
            enabled=_parse_bool(data.get("enabled"), True),
            allow_overflow_game_fields=_parse_bool(data.get("allow_overflow_game_fields"), True),
            allow_practice_window_alignment=_parse_bool(data.get("allow_practice_window_alignment"), True),
            allow_solo_practices_odd_leagues=_parse_bool(data.get("allow_solo_practices_odd_leagues"), True),
            allow_overflow_practice_fields=_parse_bool(data.get("allow_overflow_practice_fields"), True),
            allow_ha_alternation_flex=_parse_bool(data.get("allow_ha_alternation_flex"), True),
            soft_last_event_is_game=_parse_bool(data.get("soft_last_event_is_game"), True),
        )



@dataclass
class CoachAssignment:
    """Soft, relaxable constraint linking one coach to 2+ teams (can span divisions)."""
    coach_name: str
    teams: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "coach_name": self.coach_name,
            "teams": list(self.teams),
        }

    @classmethod
    def from_dict(cls, data: Union["CoachAssignment", Dict[str, Any]]) -> "CoachAssignment":
        if isinstance(data, cls):
            return cls(coach_name=data.coach_name.strip(), teams=list(data.teams))
        raw_teams = data.get("teams")
        if isinstance(raw_teams, str):
            teams = _parse_csv_list(raw_teams)
        else:
            teams = [str(t).strip() for t in (raw_teams or []) if str(t).strip()]
        seen: set = set()
        clean_teams: List[str] = []
        for t in teams:
            if t not in seen:
                seen.add(t)
                clean_teams.append(t)
        return cls(
            coach_name=str(data.get("coach_name", "") or "").strip(),
            teams=clean_teams,
        )


@dataclass
class FieldRule:
    """Generic per-field settings (one row per physical field)."""
    name: str
    # Soft preference: reward practices with exactly 1 team on this field and
    # penalize shared (multi-team) practices. Never a hard constraint.
    prefer_solo_practices: bool = False
    notes: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "prefer_solo_practices": bool(self.prefer_solo_practices),
            "notes": self.notes,
        }

    @classmethod
    def from_dict(cls, data: Union["FieldRule", Dict[str, Any], str]) -> "FieldRule":
        if isinstance(data, FieldRule):
            return cls(name=str(data.name).strip(), prefer_solo_practices=bool(data.prefer_solo_practices), notes=str(data.notes or ""))
        if isinstance(data, str):
            return cls(name=data.strip())
        data = dict(data or {})
        notes = str(data.get("notes") or "").strip()
        if notes.lower() in {"nan", "none"}:
            notes = ""
        return cls(
            name=str(data.get("name") or data.get("field") or "").strip(),
            prefer_solo_practices=_parse_bool(data.get("prefer_solo_practices"), False),
            notes=notes,
        )


def _field_key(name: Any) -> str:
    return str(name or "").strip().casefold()


def _division_field_names(divisions: Sequence["DivisionConfig"]) -> List[str]:
    """All physical field names referenced by divisions (overflow 'Field@time' specs unwrapped)."""
    names: List[str] = []
    seen: set = set()
    for d in divisions or []:
        specs = (
            list(d.game_fields) + list(d.practice_fields)
            + list(d.overflow_game_fields) + list(d.overflow_practice_fields)
        )
        for spec in specs:
            try:
                fname, _ = parse_overflow_field_spec(spec)
            except Exception:
                fname = str(spec).strip()
            if fname and _field_key(fname) not in seen:
                seen.add(_field_key(fname))
                names.append(fname)
    return names


def merge_field_rules(raw: Any, divisions: Sequence["DivisionConfig"]) -> List[FieldRule]:
    """Normalize explicit field rules and add any division field not listed (Prefer Solo = No)."""
    rules: List[FieldRule] = []
    seen: set = set()
    if isinstance(raw, dict):
        raw = [dict(v, name=k) if isinstance(v, dict) else {"name": k, "prefer_solo_practices": v} for k, v in raw.items()]
    for item in raw or []:
        fr = FieldRule.from_dict(item)
        if not fr.name or _field_key(fr.name) in seen:
            continue
        seen.add(_field_key(fr.name))
        rules.append(fr)
    for name in _division_field_names(divisions):
        if _field_key(name) not in seen:
            seen.add(_field_key(name))
            rules.append(FieldRule(name=name))
    return rules


def field_prefers_solo_practices(config: Any, field_name: Any) -> bool:
    """True if the named physical field has Prefer Solo Practices turned on."""
    key = _field_key(field_name)
    if not key:
        return False
    for fr in getattr(config, "field_rules", None) or []:
        fr = FieldRule.from_dict(fr)
        if _field_key(fr.name) == key:
            return bool(fr.prefer_solo_practices)
    return False



SPECIAL_EVENT_TYPES = ("Game", "Exhibition", "No Other Events")
DATE_WINDOW_RULES_SHEET = "Date-Window Rules"
DATE_WINDOW_RULES_HEADERS = (
    "League",
    "Window Start",
    "Window End",
    "Allowed Game Days",
    "Max Games / Week",
    "Max Practices / Week",
    "Notes",
)
SCRIMMAGE_TABLE_HEADERS = ("League", "Number of Scrimmages (0–3)", "Window Start", "Window End")
SPECIAL_EVENTS_HEADERS = (
    "Event Name",
    "League",
    "Start Date",
    "End Date",
    "Event Type",
    "Counts Toward Standings",
)


def _league_matches(rule_league: str, div_code: str) -> bool:
    """Case-insensitive division match; 'TB' also matches 'TB-MW'/'TB-TTh'."""
    rl = str(rule_league or "").strip().upper()
    dc = str(div_code or "").strip().upper()
    if not rl or not dc:
        return False
    if rl == dc:
        return True
    if rl == "TB" and dc.startswith("TB"):
        return True
    return False


def _extract_league_code(raw: Any) -> str:
    """Extract league code from labels like 'Texas League (TX)' or plain 'TX'."""
    s = str(raw or "").strip()
    if not s or s.lower() in {"nan", "none"}:
        return ""
    m = re.search(r"\(([^)]+)\)", s)
    if m:
        return m.group(1).strip()
    low = s.lower()
    if "texas" in low:
        return "TX"
    if "national" in low:
        return "NL"
    if "american" in low:
        return "AL"
    if "rookie" in low:
        return "RL"
    if "t-ball mw" in low or "tb-mw" in low:
        return "TB-MW"
    if "t-ball tth" in low or "tb-tth" in low:
        return "TB-TTh"
    if "t-ball" in low or "tee ball" in low:
        return "TB"
    return s


def _normalize_time_str(val: Any, default: str = "10:00am") -> str:
    """Parse a time cell (time, string, or datetime) into a clean time string.
    Ignores bogus date-only datetimes like 2026-08-21 00:00:00."""
    if val is None or (isinstance(val, float) and pd.isna(val)):
        return default
    if isinstance(val, datetime):
        if val.hour == 0 and val.minute == 0 and val.second == 0:
            return default
        hh, mm = val.hour, val.minute
        suffix = "am" if hh < 12 else "pm"
        h12 = hh % 12 or 12
        return f"{h12}:{mm:02d}{suffix}"
    if isinstance(val, dt_time):
        hh, mm = val.hour, val.minute
        suffix = "am" if hh < 12 else "pm"
        h12 = hh % 12 or 12
        return f"{h12}:{mm:02d}{suffix}"
    s = str(val).strip()
    if not s or s.lower() in {"nan", "none"}:
        return default
    # Reject ISO date strings like "2026-08-21" or "2026-08-21 00:00:00"
    if re.match(r"^\d{4}-\d{2}-\d{2}(\s+00:00(:00)?)?$", s):
        return default
    try:
        mins = time_to_minutes(s)
        hh, mm = divmod(mins, 60)
        suffix = "am" if hh < 12 else "pm"
        h12 = hh % 12 or 12
        return f"{h12}:{mm:02d}{suffix}"
    except ValueError:
        return default


def _normalize_special_event_type(raw: Any) -> str:
    s = str(raw or "").strip().lower()
    if s in {"exhibition", "exhib", "rice", "rice exhibition"}:
        return "Exhibition"
    if s in {"no other events", "no_other_events", "blackout", "block", "none"}:
        return "No Other Events"
    return "Game"


@dataclass
class ScrimmageRule:
    """Pre-season scrimmage count and explicit date window for one league."""
    league: str
    count: int = 0
    window_start: Optional[date] = None
    window_end: Optional[date] = None

    def is_active(self) -> bool:
        return (
            int(self.count or 0) > 0
            and isinstance(self.window_start, date)
            and isinstance(self.window_end, date)
            and self.window_start <= self.window_end
        )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "league": self.league,
            "count": int(self.count or 0),
            "window_start": self.window_start.isoformat() if self.window_start else None,
            "window_end": self.window_end.isoformat() if self.window_end else None,
        }

    @classmethod
    def from_dict(cls, data: Union["ScrimmageRule", Dict[str, Any]]) -> "ScrimmageRule":
        if isinstance(data, ScrimmageRule):
            return cls(
                league=str(data.league).strip(),
                count=int(data.count or 0),
                window_start=data.window_start,
                window_end=data.window_end,
            )
        data = dict(data or {})
        cnt_raw = data.get("count", 0)
        try:
            cnt = int(float(cnt_raw)) if cnt_raw is not None and str(cnt_raw).strip() != "" else 0
        except (ValueError, TypeError):
            cnt = 0
        return cls(
            league=_extract_league_code(data.get("league", "")),
            count=max(0, min(3, cnt)),
            window_start=parse_optional_date(data.get("window_start")),
            window_end=parse_optional_date(data.get("window_end")),
        )


@dataclass
class SpecialEventRule:
    """One league-scoped special event row (e.g. Moms Weekend for one league)."""
    event_name: str
    league: str
    start_date: date
    end_date: date
    event_type: str = "Game"  # "Game" | "Exhibition" | "No Other Events"
    counts_toward_standings: bool = True

    def __post_init__(self) -> None:
        self.event_name = str(self.event_name or "").strip()
        self.league = _extract_league_code(self.league)
        self.event_type = _normalize_special_event_type(self.event_type)
        if self.event_type in ("Exhibition", "No Other Events"):
            self.counts_toward_standings = False
        else:
            self.counts_toward_standings = bool(self.counts_toward_standings)

    def matches_league(self, div_code: str) -> bool:
        return _league_matches(self.league, div_code)

    def matches_date(self, d: date) -> bool:
        return self.start_date <= d <= self.end_date

    def to_dict(self) -> Dict[str, Any]:
        return {
            "event_name": self.event_name,
            "league": self.league,
            "start_date": self.start_date.isoformat(),
            "end_date": self.end_date.isoformat(),
            "event_type": self.event_type,
            "counts_toward_standings": bool(self.counts_toward_standings),
        }

    @classmethod
    def from_dict(cls, data: Union["SpecialEventRule", Dict[str, Any]]) -> "SpecialEventRule":
        if isinstance(data, SpecialEventRule):
            return cls(
                event_name=data.event_name,
                league=data.league,
                start_date=data.start_date,
                end_date=data.end_date,
                event_type=data.event_type,
                counts_toward_standings=data.counts_toward_standings,
            )
        data = dict(data or {})
        sd = parse_date_strict(data.get("start_date") or data.get("date"), "special_event.start_date")
        ed = parse_optional_date(data.get("end_date")) or sd
        ev_type = _normalize_special_event_type(data.get("event_type", "Game"))
        default_standings = ev_type == "Game"
        return cls(
            event_name=str(data.get("event_name") or "").strip(),
            league=_extract_league_code(data.get("league", "")),
            start_date=sd,
            end_date=ed,
            event_type=ev_type,
            counts_toward_standings=_parse_bool(data.get("counts_toward_standings"), default_standings),
        )


@dataclass
class RiceDayConfig:
    """Optional Rice Day / exhibition block configuration."""
    enabled: bool = False
    start_date: Optional[date] = None
    end_date: Optional[date] = None
    no_games_at_other_fields: bool = True
    start_time: str = "10:00am"
    minutes_between_games: int = 60
    league: str = "AL"
    field_name: str = "Rice University"

    def __post_init__(self) -> None:
        self.enabled = bool(self.enabled)
        if self.start_date is not None and self.end_date is None:
            self.end_date = self.start_date
        self.no_games_at_other_fields = bool(self.no_games_at_other_fields)
        self.start_time = _normalize_time_str(self.start_time, default="10:00am")
        try:
            self.minutes_between_games = max(0, int(self.minutes_between_games))
        except (ValueError, TypeError):
            self.minutes_between_games = 60
        self.league = _extract_league_code(self.league) or "AL"
        self.field_name = str(self.field_name or "Rice University").strip() or "Rice University"

    def effective_dates(self) -> List[date]:
        if not self.enabled or not isinstance(self.start_date, date):
            return []
        end = self.end_date if isinstance(self.end_date, date) else self.start_date
        if end < self.start_date:
            return []
        out: List[date] = []
        cur = self.start_date
        while cur <= end:
            out.append(cur)
            cur += timedelta(days=1)
        return out

    def is_active_for_season(self, season_start: date, season_end: date) -> bool:
        dates = self.effective_dates()
        if not dates:
            return False
        return dates[-1] >= (season_start - timedelta(days=14)) and dates[0] <= (season_end + timedelta(days=14))

    def to_dict(self) -> Dict[str, Any]:
        return {
            "enabled": bool(self.enabled),
            "start_date": self.start_date.isoformat() if self.start_date else None,
            "end_date": self.end_date.isoformat() if self.end_date else None,
            "no_games_at_other_fields": bool(self.no_games_at_other_fields),
            "start_time": self.start_time,
            "minutes_between_games": int(self.minutes_between_games),
            "league": self.league,
            "field_name": self.field_name,
        }

    @classmethod
    def from_dict(cls, data: Union["RiceDayConfig", Dict[str, Any], None]) -> "RiceDayConfig":
        if isinstance(data, RiceDayConfig):
            return cls(
                enabled=data.enabled,
                start_date=data.start_date,
                end_date=data.end_date,
                no_games_at_other_fields=data.no_games_at_other_fields,
                start_time=data.start_time,
                minutes_between_games=data.minutes_between_games,
                league=data.league,
                field_name=data.field_name,
            )
        if not data:
            return cls()
        data = dict(data)
        sd = parse_optional_date(data.get("start_date") or data.get("date"))
        ed = parse_optional_date(data.get("end_date")) or sd
        mbg_raw = data.get("minutes_between_games", 60)
        try:
            mbg = int(float(mbg_raw)) if mbg_raw is not None and str(mbg_raw).strip() != "" else 60
        except (ValueError, TypeError):
            mbg = 60
        return cls(
            enabled=_parse_bool(data.get("enabled"), False),
            start_date=sd,
            end_date=ed,
            no_games_at_other_fields=_parse_bool(data.get("no_games_at_other_fields"), True),
            start_time=_normalize_time_str(data.get("start_time"), default="10:00am"),
            minutes_between_games=mbg,
            league=str(data.get("league") or "AL").strip() or "AL",
            field_name=str(data.get("field_name") or "Rice University").strip() or "Rice University",
        )


@dataclass
class DateWindowRule:
    """Optional date-range override for a league's allowed game days and weekly caps."""
    league: str
    window_start: date
    window_end: date
    allowed_game_days: List[int] = field(default_factory=list)
    max_games_per_week: Optional[int] = None
    max_practices_per_week: Optional[int] = None
    notes: str = ""

    def __post_init__(self) -> None:
        self.league = _extract_league_code(self.league)
        self.allowed_game_days = sorted({int(d) for d in (self.allowed_game_days or []) if 0 <= int(d) <= 6})
        self.max_games_per_week = int(self.max_games_per_week) if self.max_games_per_week is not None else None
        self.max_practices_per_week = int(self.max_practices_per_week) if self.max_practices_per_week is not None else None
        self.notes = str(self.notes or "").strip()
        if self.notes.lower() in {"nan", "none"}:
            self.notes = ""

    def matches_league(self, div_code: str) -> bool:
        return _league_matches(self.league, div_code)

    def matches_date(self, d: date) -> bool:
        return self.window_start <= d <= self.window_end

    def to_dict(self) -> Dict[str, Any]:
        return {
            "league": self.league,
            "window_start": self.window_start.isoformat(),
            "window_end": self.window_end.isoformat(),
            "allowed_game_days": list(self.allowed_game_days),
            "max_games_per_week": self.max_games_per_week,
            "max_practices_per_week": self.max_practices_per_week,
            "notes": self.notes,
        }

    @classmethod
    def from_dict(cls, data: Union["DateWindowRule", Dict[str, Any]]) -> "DateWindowRule":
        if isinstance(data, DateWindowRule):
            return cls(
                league=data.league,
                window_start=data.window_start,
                window_end=data.window_end,
                allowed_game_days=list(data.allowed_game_days),
                max_games_per_week=data.max_games_per_week,
                max_practices_per_week=data.max_practices_per_week,
                notes=data.notes,
            )
        data = dict(data or {})
        ws = parse_date_strict(data.get("window_start"), "date_window_rule.window_start")
        we = parse_date_strict(data.get("window_end"), "date_window_rule.window_end")
        agd_raw = data.get("allowed_game_days")
        if agd_raw is None or (isinstance(agd_raw, float) and pd.isna(agd_raw)) or str(agd_raw).strip() == "":
            agd: List[int] = []
        else:
            agd = parse_weekdays_list(agd_raw)

        def _opt_int(v: Any) -> Optional[int]:
            if v is None or (isinstance(v, float) and pd.isna(v)):
                return None
            s = str(v).strip()
            if not s or s.lower() in {"nan", "none"}:
                return None
            return int(float(s))

        return cls(
            league=_extract_league_code(data.get("league", "")),
            window_start=ws,
            window_end=we,
            allowed_game_days=agd,
            max_games_per_week=_opt_int(data.get("max_games_per_week")),
            max_practices_per_week=_opt_int(data.get("max_practices_per_week")),
            notes=str(data.get("notes") or "").strip(),
        )


@dataclass
class SeasonConfig:
    """Canonical configuration for any Little League season."""
    league_name: str
    season_label: str
    practice_start: date
    practice_only_end: date
    games_start: date
    last_game: date
    last_practice: date
    divisions: List[DivisionConfig] = field(default_factory=list)
    blackouts: List[BlackoutRule] = field(default_factory=list)
    holidays: List[HolidayBlackout] = field(default_factory=list)
    flex: FlexConfig = field(default_factory=FlexConfig)
    spring_break_start: Optional[date] = None
    spring_break_end: Optional[date] = None
    primary_color: str = "#ED2D3A"
    logo_path: Optional[str] = "assets/bellaire_logo.png"
    # Accepted only for legacy input; migrated to each division during initialization.
    max_events_per_team_per_week: Optional[int] = None
    coach_assignments: List[CoachAssignment] = field(default_factory=list)
    # Same-field start-to-start minimum minutes for ordered (first league, second league) game pairs.
    game_spacing_minutes: Dict[str, Dict[str, int]] = field(default_factory=default_game_spacing_minutes)
    # Per-field settings (e.g. Prefer Solo Practices). Division fields missing here are added with defaults.
    field_rules: List[FieldRule] = field(default_factory=list)
    # Pre-season scrimmages (per-league count + explicit date window).
    scrimmages: List[ScrimmageRule] = field(default_factory=list)
    # Per-league special event rows (e.g. Moms Weekend).
    special_events: List[SpecialEventRule] = field(default_factory=list)
    # Optional Rice Day exhibition block.
    rice_day: RiceDayConfig = field(default_factory=RiceDayConfig)
    # Optional mid-season date-window cadence overrides (allowed game days + weekly caps).
    date_window_rules: List[DateWindowRule] = field(default_factory=list)
    # Optional 'Soft and Flex Rules' tab rows (empty = previous behavior).
    soft_flex_rules: List[Any] = field(default_factory=list)

    def __post_init__(self) -> None:
        normalized: List[CoachAssignment] = []
        for item in self.coach_assignments or []:
            ca = CoachAssignment.from_dict(item)
            if ca.coach_name or ca.teams:
                normalized.append(ca)
        self.coach_assignments = normalized
        self.game_spacing_minutes = coerce_game_spacing_minutes(self.game_spacing_minutes)
        self.field_rules = merge_field_rules(self.field_rules, self.divisions)
        self.scrimmages = [ScrimmageRule.from_dict(s) for s in (self.scrimmages or []) if _extract_league_code(s.league if isinstance(s, ScrimmageRule) else (s or {}).get("league", ""))]
        self.special_events = [SpecialEventRule.from_dict(e) for e in (self.special_events or [])]
        self.rice_day = RiceDayConfig.from_dict(self.rice_day)
        self.date_window_rules = [DateWindowRule.from_dict(r) for r in (self.date_window_rules or [])]
        from .soft_flex import SoftFlexRule
        self.soft_flex_rules = [SoftFlexRule.from_dict(r) for r in (self.soft_flex_rules or [])]
        migrate_weekly_touches(self)

    def division_map(self) -> Dict[str, DivisionConfig]:
        return {d.code: d for d in self.divisions}

    def get_division_dates(self, div: Union[str, DivisionConfig]) -> Dict[str, date]:
        d = self.division_map()[div] if isinstance(div, str) else div
        return {
            "practice_start": d.practice_start or self.practice_start,
            "practice_only_end": d.practice_only_end or self.practice_only_end,
            "games_start": d.games_start or self.games_start,
            "last_game": d.last_game or self.last_game,
            "last_practice": d.last_practice or self.last_practice,
        }

    def get_scrimmage_rule(self, division_code: str) -> Optional[ScrimmageRule]:
        for sr in self.scrimmages or []:
            if _league_matches(sr.league, division_code):
                return sr
        return None

    def active_special_events_for(self, division_code: str, d: Optional[date] = None) -> List[SpecialEventRule]:
        out: List[SpecialEventRule] = []
        for se in self.special_events or []:
            if not se.matches_league(division_code):
                continue
            if d is not None and not se.matches_date(d):
                continue
            out.append(se)
        return out

    def date_window_rules_for(self, division_code: str) -> List[DateWindowRule]:
        return [r for r in (self.date_window_rules or []) if r.matches_league(division_code)]

    def allowed_game_weekdays_for(self, div: DivisionConfig, d: date) -> Set[int]:
        """Return allowed game weekdays for div on date d, honoring any active DateWindowRule."""
        matching = [r for r in self.date_window_rules_for(div.code) if r.matches_date(d) and r.allowed_game_days]
        if matching:
            allowed: Set[int] = set()
            for r in matching:
                allowed.update(r.allowed_game_days)
            return allowed
        return set(div.allowed_weekdays)

    def rice_day_active_dates(self) -> Set[date]:
        if not self.rice_day or not self.rice_day.enabled:
            return set()
        s_start = min([self.practice_start, self.games_start])
        s_end = max([self.last_game, self.last_practice])
        if not self.rice_day.is_active_for_season(s_start, s_end):
            return set()
        return set(self.rice_day.effective_dates())

    def effective_holidays(self) -> List[HolidayBlackout]:
        """Return structured holiday/blackout tracker rows, converting legacy blackouts if needed."""
        if self.holidays:
            return list(self.holidays)
        return blackout_rules_to_holidays(
            self.blackouts,
            spring_break_start=self.spring_break_start,
            spring_break_end=self.spring_break_end,
        )

    def date_blocks_event(self, d: date, event_type: str, division_code: str, include_special_blocks: bool = True) -> bool:
        """Return True if date d is blocked for event_type in division_code."""
        if self.holidays:
            for hb in self.holidays:
                if hb.blocks(d, event_type, division_code):
                    return True
        else:
            if self.spring_break_start and self.spring_break_end:
                if self.spring_break_start <= d <= self.spring_break_end:
                    return True
            for bo in self.blackouts:
                if bo.date == d and bo.blocks(event_type, division_code):
                    return True
        if include_special_blocks:
            for se in self.active_special_events_for(division_code, d):
                if se.event_type in ("No Other Events", "Exhibition"):
                    if (
                        se.event_type == "No Other Events"
                        and str(event_type).strip().lower() == "practice"
                        and self.soft_flex_rules
                    ):
                        from .soft_flex import opening_day_allows_practices
                        if opening_day_allows_practices(self, division_code):
                            continue
                    return True
                if se.event_type == "Game" and not se.counts_toward_standings:
                    return True
            rice_dates = self.rice_day_active_dates()
            if d in rice_dates:
                if _league_matches(self.rice_day.league, division_code):
                    return True
                if self.rice_day.no_games_at_other_fields and event_type == "Game":
                    return True
        return False

    def validate(self) -> List[str]:
        """Return list of human-readable validation errors (empty if valid)."""
        errors: List[str] = []
        if not self.league_name or not self.league_name.strip():
            errors.append("League Name is required.")
        if not self.season_label or not self.season_label.strip():
            errors.append("Season Label is required.")
        for fname in ("practice_start", "practice_only_end", "games_start", "last_game", "last_practice"):
            val = getattr(self, fname, None)
            if not isinstance(val, date):
                errors.append(f"Required season date '{fname}' is missing or invalid.")
        if isinstance(self.games_start, date) and isinstance(self.last_game, date):
            if self.games_start > self.last_game:
                errors.append(f"games_start ({self.games_start}) must be on or before last_game ({self.last_game}).")
        if isinstance(self.practice_start, date) and isinstance(self.last_practice, date):
            if self.practice_start > self.last_practice:
                errors.append(f"practice_start ({self.practice_start}) must be on or before last_practice ({self.last_practice}).")
        if (self.spring_break_start is None) != (self.spring_break_end is None):
            errors.append("Both spring_break_start and spring_break_end must be set (or both empty).")
        elif self.spring_break_start and self.spring_break_end and self.spring_break_start > self.spring_break_end:
            errors.append("spring_break_start must be on or before spring_break_end.")
        if not self.divisions:
            errors.append("At least one division with >= 2 teams is required.")

        seen_codes = set()
        for div in self.divisions:
            if not div.code or not div.code.strip():
                errors.append("A division is missing its code.")
                continue
            if div.code in seen_codes:
                errors.append(f"Duplicate division code: {div.code!r}.")
            seen_codes.add(div.code)
            if len(div.teams) < 2:
                errors.append(f"Division {div.code!r} must have at least 2 teams (has {len(div.teams)}).")
            if len(set(div.teams)) != len(div.teams):
                errors.append(f"Division {div.code!r} has duplicate team names.")
            if div.target_games < 0:
                errors.append(f"Division {div.code!r} target_games cannot be negative.")
            if div.target_inseason_practices < 0:
                errors.append(f"Division {div.code!r} target_inseason_practices cannot be negative.")
            if not div.allowed_weekdays:
                errors.append(f"Division {div.code!r} must have at least one allowed play day.")
            if not div.game_fields:
                errors.append(f"Division {div.code!r} must have at least one primary game field.")
            if not div.practice_fields:
                errors.append(f"Division {div.code!r} must have at least one primary practice field.")
            if not div.weekday_game_times and not div.weekend_game_times:
                errors.append(f"Division {div.code!r} must have at least one game time slot.")
            for tlist_name in ("weekday_game_times", "weekend_game_times", "practice_times", "early_times", "late_times"):
                for tm in getattr(div, tlist_name):
                    try:
                        time_to_minutes(tm)
                    except ValueError as exc:
                        errors.append(f"Division {div.code!r} {tlist_name}: {exc}")
            for spec in div.overflow_practice_fields + div.overflow_game_fields:
                try:
                    parse_overflow_field_spec(spec)
                except ValueError as exc:
                    errors.append(f"Division {div.code!r} overflow spec {spec!r}: {exc}")
            if div.game_duration_min <= 0 or div.practice_duration_min <= 0:
                errors.append(f"Division {div.code!r} durations must be positive.")

        for bo in self.blackouts:
            if bo.kind not in {"full", "games_blocked", "practices_blocked"}:
                errors.append(f"Blackout on {bo.date} has invalid kind {bo.kind!r}.")
        for hb in self.holidays or []:
            if hb.end_date is not None and hb.start_date > hb.end_date:
                errors.append(f"Holiday {hb.name!r}: start_date ({hb.start_date}) > end_date ({hb.end_date}).")
            if hb.scope not in HOLIDAY_SCOPES:
                errors.append(f"Holiday {hb.name!r} has invalid scope {hb.scope!r}.")

        for sr in self.scrimmages or []:
            if sr.count < 0 or sr.count > 3:
                errors.append(f"Scrimmage rule for {sr.league!r} count must be 0-3 (got {sr.count}).")
            if sr.window_start and sr.window_end and sr.window_start > sr.window_end:
                errors.append(f"Scrimmage rule for {sr.league!r}: window_start ({sr.window_start}) > window_end ({sr.window_end}).")

        for se in self.special_events or []:
            if not se.event_name:
                errors.append(f"Special event for {se.league!r} on {se.start_date} is missing an Event Name.")
            if not se.league:
                errors.append(f"Special event {se.event_name!r} is missing a League.")
            if se.start_date > se.end_date:
                errors.append(f"Special event {se.event_name!r} ({se.league}): start_date ({se.start_date}) > end_date ({se.end_date}).")
            if se.event_type not in SPECIAL_EVENT_TYPES:
                errors.append(f"Special event {se.event_name!r} has invalid event_type {se.event_type!r}.")

        if self.rice_day and self.rice_day.enabled:
            if self.rice_day.start_date and self.rice_day.end_date and self.rice_day.start_date > self.rice_day.end_date:
                errors.append(f"Rice Day start_date ({self.rice_day.start_date}) > end_date ({self.rice_day.end_date}).")

        for dwr in self.date_window_rules or []:
            if not dwr.league:
                errors.append("Date-Window Rule is missing a League.")
            if dwr.window_start > dwr.window_end:
                errors.append(f"Date-Window Rule for {dwr.league!r}: window_start ({dwr.window_start}) > window_end ({dwr.window_end}).")
            if dwr.max_games_per_week is not None and dwr.max_games_per_week < 0:
                errors.append(f"Date-Window Rule for {dwr.league!r}: max_games_per_week cannot be negative.")
            if dwr.max_practices_per_week is not None and dwr.max_practices_per_week < 0:
                errors.append(f"Date-Window Rule for {dwr.league!r}: max_practices_per_week cannot be negative.")

        if self.soft_flex_rules:
            from .soft_flex import validate_soft_flex_rules
            errors.extend(validate_soft_flex_rules(self))

        return errors

    def validate_or_raise(self) -> None:
        errs = self.validate()
        if errs:
            raise ValueError("Invalid SeasonConfig:\n - " + "\n - ".join(errs))

    def to_dict(self) -> Dict[str, Any]:
        return {
            "league_name": self.league_name,
            "season_label": self.season_label,
            "practice_start": self.practice_start.isoformat(),
            "practice_only_end": self.practice_only_end.isoformat(),
            "games_start": self.games_start.isoformat(),
            "last_game": self.last_game.isoformat(),
            "last_practice": self.last_practice.isoformat(),
            "spring_break_start": self.spring_break_start.isoformat() if self.spring_break_start else None,
            "spring_break_end": self.spring_break_end.isoformat() if self.spring_break_end else None,
            "primary_color": self.primary_color,
            "logo_path": self.logo_path,
            "divisions": [d.to_dict() for d in self.divisions],
            "blackouts": [b.to_dict() for b in self.blackouts],
            "holidays": [h.to_dict() for h in (self.holidays or [])],
            "flex": self.flex.to_dict(),
            "coach_assignments": [c.to_dict() for c in self.coach_assignments],
            "game_spacing_minutes": {k: dict(v) for k, v in (self.game_spacing_minutes or {}).items()},
            "field_rules": [FieldRule.from_dict(f).to_dict() for f in (self.field_rules or [])],
            "scrimmages": [ScrimmageRule.from_dict(s).to_dict() for s in (self.scrimmages or [])],
            "special_events": [SpecialEventRule.from_dict(e).to_dict() for e in (self.special_events or [])],
            "rice_day": RiceDayConfig.from_dict(self.rice_day).to_dict(),
            "date_window_rules": [DateWindowRule.from_dict(r).to_dict() for r in (self.date_window_rules or [])],
            "soft_flex_rules": [r.to_dict() for r in (self.soft_flex_rules or [])],
        }

    def to_json(self, indent: int = 2) -> str:
        return json.dumps(self.to_dict(), indent=indent)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "SeasonConfig":
        return cls(
            league_name=str(data.get("league_name", "Little League")).strip(),
            season_label=str(data.get("season_label", "Season")).strip(),
            practice_start=parse_date_strict(data.get("practice_start"), "practice_start"),
            practice_only_end=parse_date_strict(data.get("practice_only_end"), "practice_only_end"),
            games_start=parse_date_strict(data.get("games_start"), "games_start"),
            last_game=parse_date_strict(data.get("last_game"), "last_game"),
            last_practice=parse_date_strict(data.get("last_practice"), "last_practice"),
            spring_break_start=parse_optional_date(data.get("spring_break_start")),
            spring_break_end=parse_optional_date(data.get("spring_break_end")),
            primary_color=str(data.get("primary_color") or "#ED2D3A"),
            logo_path=data.get("logo_path"),
            max_events_per_team_per_week=parse_max_touches(
                data.get("max_events_per_team_per_week", data.get("Max Events Per Week"))
            ),
            divisions=[DivisionConfig.from_dict(d) for d in (data.get("divisions") or [])],
            blackouts=[BlackoutRule.from_dict(b) for b in (data.get("blackouts") or [])],
            holidays=[HolidayBlackout.from_dict(h) for h in (data.get("holidays") or [])],
            flex=FlexConfig.from_dict(data.get("flex") or {}),
            coach_assignments=[CoachAssignment.from_dict(c) for c in (data.get("coach_assignments") or [])],
            game_spacing_minutes=coerce_game_spacing_minutes(data.get("game_spacing_minutes")),
            field_rules=data.get("field_rules") if data.get("field_rules") is not None else (data.get("fields") or []),
            scrimmages=[ScrimmageRule.from_dict(s) for s in (data.get("scrimmages") or [])],
            special_events=[SpecialEventRule.from_dict(e) for e in (data.get("special_events") or [])],
            rice_day=RiceDayConfig.from_dict(data.get("rice_day")),
            date_window_rules=[DateWindowRule.from_dict(r) for r in (data.get("date_window_rules") or [])],
            soft_flex_rules=list(data.get("soft_flex_rules") or []),
        )

    @classmethod
    def from_json(cls, raw: str) -> "SeasonConfig":
        return cls.from_dict(json.loads(raw))


# ---------------------------------------------------------------------------
# Structured Excel Workbook Export & Import (100% lossless round-trip)
# ---------------------------------------------------------------------------

STRUCTURED_SHEETS = {"Season Overview", "Divisions", "Teams", "Blackouts", "Flex Rules"}
FIELDS_RULES_SHEET = "Fields & Rules"
# Template tab renamed Dec 28, 2026. The loader does not depend on this tab's name, so older
# workbooks that still call it "Scrimmages & Special" continue to load unchanged.
SCRIMMAGE_SHEET = "Scrimmage & Special Games"
LEGACY_SCRIMMAGE_SHEET_NAMES = ("Scrimmages & Special",)
FIELDS_RULES_HEADERS = ("Field", "Prefer Solo Practices", "Notes")


def _style_touches_column(ws: Any, last_row: int) -> None:
    from openpyxl.comments import Comment
    from openpyxl.styles import PatternFill
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.datavalidation import DataValidation

    col = next(c.column for c in ws[1] if c.value == MAX_TOUCHES_COLUMN)
    ws.cell(1, col).comment = Comment(
        "Required. Whole number from 1 to 7: maximum touches (games + practices) per team in one Monday-Sunday week.",
        "Scheduler",
    )
    for row in range(2, last_row + 1):
        ws.cell(row, col).fill = PatternFill(start_color="FEF9E7", end_color="FEF9E7", fill_type="solid")
    dv = DataValidation(type="whole", operator="between", formula1="1", formula2="7", allow_blank=False)
    dv.errorTitle = "Required value"
    dv.error = "Enter a whole number from 1 to 7."
    dv.showErrorMessage = True
    ws.add_data_validation(dv)
    letter = get_column_letter(col)
    dv.add(f"{letter}2:{letter}{max(last_row, 100)}")


def export_to_workbook(config: SeasonConfig) -> bytes:
    """Export any SeasonConfig to a clean, structured .xlsx workbook."""
    migrate_weekly_touches(config)
    config.validate_or_raise()
    wb = openpyxl.Workbook()
    header_fill = PatternFill(start_color="ED2D3A", end_color="ED2D3A", fill_type="solid")
    header_font = Font(bold=True, color="FFFFFF")

    def _style_headers(ws):
        for cell in ws[1]:
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = Alignment(horizontal="left", vertical="center")
        ws.freeze_panes = "A2"

    def _autofit(ws):
        for col in ws.columns:
            max_len = 0
            col_letter = col[0].column_letter
            for cell in col:
                val = "" if cell.value is None else str(cell.value)
                max_len = max(max_len, len(val))
            ws.column_dimensions[col_letter].width = min(max(max_len + 3, 12), 48)

    # 1. Season Overview
    ws_ov = wb.active
    ws_ov.title = "Season Overview"
    ws_ov.append(["Field", "Value"])
    ov_rows = [
        ("League Name", config.league_name),
        ("Season Label", config.season_label),
        ("Practice Start", config.practice_start.isoformat()),
        ("Practice-Only End", config.practice_only_end.isoformat()),
        ("Games Start", config.games_start.isoformat()),
        ("Last Game", config.last_game.isoformat()),
        ("Last Practice", config.last_practice.isoformat()),
        ("Spring Break Start", config.spring_break_start.isoformat() if config.spring_break_start else ""),
        ("Spring Break End", config.spring_break_end.isoformat() if config.spring_break_end else ""),
        ("Primary Color", config.primary_color),
        ("Logo Path", config.logo_path or ""),
    ]
    for k, v in ov_rows:
        ws_ov.append([k, v])
    _style_headers(ws_ov)
    _autofit(ws_ov)

    # 2. Divisions
    ws_div = wb.create_sheet("Divisions")
    ws_div.append([
        "Code", "Name", "Target Games", "Target In-Season Practices",
        "Allowed Days", "Game Fields", "Overflow Game Fields",
        "Practice Fields", "Overflow Practice Fields",
        "Weekday Game Times", "Weekend Game Times", "Practice Times",
        "Game Duration (min)", "Practice Duration (min)", "Flex Practice Duration (min)",
        "Early Times", "Late Times",
        "Allow Solo Practices", "Max Consecutive Practices",
        "Practice Start Override", "Practice-Only End Override",
        "Games Start Override", "Last Game Override", "Last Practice Override",
        MAX_TOUCHES_COLUMN,
    ])
    for d in config.divisions:
        ws_div.append([
            d.code,
            d.name,
            d.target_games,
            d.target_inseason_practices,
            format_weekdays_list(d.allowed_weekdays),
            ", ".join(d.game_fields),
            ", ".join(d.overflow_game_fields),
            ", ".join(d.practice_fields),
            ", ".join(d.overflow_practice_fields),
            ", ".join(d.weekday_game_times),
            ", ".join(d.weekend_game_times),
            ", ".join(d.practice_times),
            d.game_duration_min,
            d.practice_duration_min,
            d.flex_practice_duration_min if d.flex_practice_duration_min is not None else "",
            ", ".join(d.early_times),
            ", ".join(d.late_times),
            "Yes" if d.allow_solo_practices else "No",
            d.max_consecutive_practices,
            d.practice_start.isoformat() if d.practice_start else "",
            d.practice_only_end.isoformat() if d.practice_only_end else "",
            d.games_start.isoformat() if d.games_start else "",
            d.last_game.isoformat() if d.last_game else "",
            d.last_practice.isoformat() if d.last_practice else "",
            parse_max_touches(d.max_touches_per_week),
        ])
    _style_headers(ws_div)
    _style_touches_column(ws_div, max(2, ws_div.max_row))
    _autofit(ws_div)

    # 3. Teams
    ws_tm = wb.create_sheet("Teams")
    ws_tm.append(["Division", "Team Name"])
    for d in config.divisions:
        for t in d.teams:
            ws_tm.append([d.code, t])
    _style_headers(ws_tm)
    _autofit(ws_tm)

    # 4. Blackouts (expanded active dates for backward compatibility)
    active_blackouts = (
        expand_holidays_to_blackout_rules(config.holidays)
        if config.holidays
        else list(config.blackouts)
    )
    ws_bo = wb.create_sheet("Blackouts")
    ws_bo.append(["Date", "Description", "Kind", "Divisions"])
    for b in active_blackouts:
        ws_bo.append([
            b.date.isoformat(),
            b.description,
            b.kind,
            ", ".join(b.leagues) if b.leagues else "All",
        ])
    _style_headers(ws_bo)
    _autofit(ws_bo)

    # 4b. Holidays (structured toggleable tracker — written when populated to preserve lossless legacy round-trip)
    if config.holidays:
        ws_hol = wb.create_sheet("Holidays")
        ws_hol.append(["Active", "Holiday / Event", "Category", "Start Date", "End Date", "Scope", "Divisions"])
        for h in config.holidays:
            ws_hol.append([
                "Yes" if h.active else "No",
                h.name,
                h.category,
                h.start_date.isoformat(),
                (h.end_date or h.start_date).isoformat(),
                h.scope,
                ", ".join(h.leagues) if h.leagues else "All",
            ])
        _style_headers(ws_hol)
        _autofit(ws_hol)

    # 5. Flex Rules
    ws_fl = wb.create_sheet("Flex Rules")
    ws_fl.append(["Rule", "Enabled"])
    for k, v in config.flex.to_dict().items():
        ws_fl.append([k, "Yes" if v else "No"])
    _style_headers(ws_fl)
    _autofit(ws_fl)

    # 6. Coach Conflicts (Optional soft multi-team coach constraints)
    if config.coach_assignments:
        ws_cc = wb.create_sheet("Coach Conflicts")
        ws_cc.append(["Coach Name", "Teams"])
        for ca in config.coach_assignments:
            ws_cc.append([ca.coach_name, ", ".join(ca.teams)])
        _style_headers(ws_cc)
        _autofit(ws_cc)

    # 7. Fields & Rules (generic per-field settings)
    ws_fr = wb.create_sheet(FIELDS_RULES_SHEET)
    ws_fr.append(list(FIELDS_RULES_HEADERS))
    for fr in merge_field_rules(config.field_rules, config.divisions):
        ws_fr.append([fr.name, "Yes" if fr.prefer_solo_practices else "No", fr.notes])
    _style_headers(ws_fr)
    _autofit(ws_fr)

    # 8. Scrimmage & Special Games (pre-season scrimmages, Special Events, Rice Day)
    ws_ss = wb.create_sheet(SCRIMMAGE_SHEET)
    ws_ss.append(["PRE-SEASON SCRIMMAGES"])
    ws_ss.append(list(SCRIMMAGE_TABLE_HEADERS))
    for sr in config.scrimmages or []:
        ws_ss.append([
            sr.league,
            int(sr.count),
            sr.window_start.isoformat() if sr.window_start else "",
            sr.window_end.isoformat() if sr.window_end else "",
        ])
    ws_ss.append([])
    ws_ss.append(["RICE DAY"])
    rd = config.rice_day or RiceDayConfig()
    ws_ss.append(["Enable Rice Day?", "Yes" if rd.enabled else "No"])
    ws_ss.append(["Start Date", rd.start_date.isoformat() if rd.start_date else ""])
    ws_ss.append(["End Date", rd.end_date.isoformat() if rd.end_date else ""])
    ws_ss.append(["No Games at Other Fields", "Yes" if rd.no_games_at_other_fields else "No"])
    ws_ss.append(["Start Time of First Game", rd.start_time])
    ws_ss.append(["Minutes Between Games", int(rd.minutes_between_games)])
    ws_ss.append([])
    ws_ss.append(["SPECIAL EVENTS"])
    ws_ss.append(list(SPECIAL_EVENTS_HEADERS))
    for se in config.special_events or []:
        ws_ss.append([
            se.event_name,
            se.league,
            se.start_date.isoformat(),
            se.end_date.isoformat(),
            se.event_type,
            "Yes" if se.counts_toward_standings else "No",
        ])
    _autofit(ws_ss)

    # 9. Date-Window Rules (optional mid-season cadence overrides)
    if config.date_window_rules:
        ws_dw = wb.create_sheet(DATE_WINDOW_RULES_SHEET)
        ws_dw.append(list(DATE_WINDOW_RULES_HEADERS))
        for dwr in config.date_window_rules:
            ws_dw.append([
                dwr.league,
                dwr.window_start.isoformat(),
                dwr.window_end.isoformat(),
                format_weekdays_list(dwr.allowed_game_days) if dwr.allowed_game_days else "",
                dwr.max_games_per_week if dwr.max_games_per_week is not None else "",
                dwr.max_practices_per_week if dwr.max_practices_per_week is not None else "",
                dwr.notes,
            ])
        _style_headers(ws_dw)
        _autofit(ws_dw)

    # 10. Soft and Flex Rules (optional general soft/flex rules)
    if config.soft_flex_rules:
        from .soft_flex import write_soft_flex_sheet
        write_soft_flex_sheet(wb, config.soft_flex_rules)

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def parse_fields_rules_table(xl: pd.ExcelFile) -> List[FieldRule]:
    """
    Read the per-field table on a 'Fields & Rules' sheet, if present.

    Works for both the structured export (header on row 1) and the legacy BLL
    template (table appended below the human reference notes). Returns [] when the
    sheet or the 'Prefer Solo Practices' column is absent (older workbooks).
    """
    if FIELDS_RULES_SHEET not in xl.sheet_names:
        return []
    df = xl.parse(FIELDS_RULES_SHEET, header=None)
    header_row = None
    col_field = col_pref = col_notes = None
    for i in range(len(df)):
        vals = [str(v).strip().lower() if pd.notna(v) else "" for v in df.iloc[i].tolist()]
        if "prefer solo practices" in vals and ("field" in vals or "field name" in vals):
            header_row = i
            col_pref = vals.index("prefer solo practices")
            col_field = vals.index("field") if "field" in vals else vals.index("field name")
            col_notes = vals.index("notes") if "notes" in vals else None
            break
    if header_row is None:
        return []

    def _cell(row: Any, idx: Optional[int]) -> Any:
        if idx is None or idx >= len(row):
            return None
        v = row.iloc[idx]
        return None if (v is None or (isinstance(v, float) and pd.isna(v))) else v

    rules: List[FieldRule] = []
    for i in range(header_row + 1, len(df)):
        row = df.iloc[i]
        raw_name = _cell(row, col_field)
        if raw_name is None:
            # Stop at the first blank field cell after the table starts.
            if rules:
                break
            continue
        name = str(raw_name).strip()
        if not name or name.lower() == "nan" or name.startswith(("*", "•")):
            continue
        rules.append(FieldRule(
            name=name,
            prefer_solo_practices=_parse_bool(_cell(row, col_pref), False),
            notes=str(_cell(row, col_notes) or "").strip(),
        ))
    return rules


def parse_scrimmage_special_sheet(
    xl: pd.ExcelFile,
) -> Tuple[List[ScrimmageRule], List[SpecialEventRule], RiceDayConfig]:
    """
    Parse the 'Scrimmage & Special Games' (or legacy 'Scrimmages & Special') sheet.
    Returns (scrimmages, special_events, rice_day).
    Backward-compatible: older workbooks without windows or Special Events load cleanly.
    """
    sheet_name = None
    for cand in (SCRIMMAGE_SHEET,) + LEGACY_SCRIMMAGE_SHEET_NAMES:
        if cand in xl.sheet_names:
            sheet_name = cand
            break
    if sheet_name is None:
        return [], [], RiceDayConfig()

    df = xl.parse(sheet_name, header=None)

    def _cell(row: Any, idx: Optional[int]) -> Any:
        if idx is None or idx >= len(row):
            return None
        v = row.iloc[idx]
        return None if (v is None or (isinstance(v, float) and pd.isna(v))) else v

    # 1. Pre-season scrimmages table
    scrimmages: List[ScrimmageRule] = []
    scrim_hdr = None
    col_lg = col_cnt = col_ws = col_we = None
    for i in range(len(df)):
        vals = [str(v).strip().lower() if pd.notna(v) else "" for v in df.iloc[i].tolist()]
        if "league" in vals and any("scrimmage" in v for v in vals):
            scrim_hdr = i
            col_lg = vals.index("league")
            col_cnt = next(idx for idx, v in enumerate(vals) if "scrimmage" in v)
            col_ws = next((idx for idx, v in enumerate(vals) if "window start" in v or v == "start date"), None)
            col_we = next((idx for idx, v in enumerate(vals) if "window end" in v or v == "end date"), None)
            break
    if scrim_hdr is not None:
        for i in range(scrim_hdr + 1, len(df)):
            row = df.iloc[i]
            raw_lg = _cell(row, col_lg)
            if raw_lg is None:
                if scrimmages:
                    break
                continue
            s_lg = str(raw_lg).strip()
            low_lg = s_lg.lower()
            if not s_lg or low_lg.startswith(("*", "•", "rice ", "special event", "enable rice")):
                break
            code = _extract_league_code(s_lg)
            raw_cnt = _cell(row, col_cnt)
            try:
                cnt = int(float(raw_cnt)) if raw_cnt is not None and str(raw_cnt).strip() != "" else 0
            except (ValueError, TypeError):
                cnt = 0
            ws = parse_optional_date(_cell(row, col_ws))
            we = parse_optional_date(_cell(row, col_we))
            scrimmages.append(ScrimmageRule(league=code, count=max(0, min(3, cnt)), window_start=ws, window_end=we))

    # 2. Rice Day block
    rice_enabled = False
    rice_start: Optional[date] = None
    rice_end: Optional[date] = None
    rice_block_others = True
    rice_start_time = "10:00am"
    rice_minutes_between = 60
    for i in range(len(df)):
        row = df.iloc[i]
        k = str(_cell(row, 0) or "").strip().lower()
        v = _cell(row, 1)
        if not k:
            continue
        if "enable rice" in k:
            rice_enabled = _parse_bool(v, False)
        elif k in {"start date", "rice day start date", "rice exhibition start date"} or "rice exhibition date" in k:
            d = parse_optional_date(v)
            if d is not None:
                rice_start = d
                if "rice exhibition date" in k and rice_end is None:
                    rice_end = d
        elif k in {"end date", "rice day end date", "rice exhibition end date"}:
            d = parse_optional_date(v)
            if d is not None:
                rice_end = d
        elif "no games at other fields" in k:
            rice_block_others = _parse_bool(v, True)
        elif "start time of first game" in k:
            rice_start_time = _normalize_time_str(v, default="10:00am")
        elif "minutes between games" in k:
            try:
                if v is not None and str(v).strip() != "":
                    rice_minutes_between = max(0, int(float(v)))
            except (ValueError, TypeError):
                pass
    rice_day = RiceDayConfig(
        enabled=rice_enabled,
        start_date=rice_start,
        end_date=rice_end or rice_start,
        no_games_at_other_fields=rice_block_others,
        start_time=rice_start_time,
        minutes_between_games=rice_minutes_between,
    )

    # 3. Special Events table
    special_events: List[SpecialEventRule] = []
    se_hdr = None
    c_name = c_lg = c_sd = c_ed = c_type = c_std = None
    for i in range(len(df)):
        vals = [str(v).strip().lower() if pd.notna(v) else "" for v in df.iloc[i].tolist()]
        if "event name" in vals and "league" in vals:
            se_hdr = i
            c_name = vals.index("event name")
            c_lg = vals.index("league")
            c_sd = next((idx for idx, v in enumerate(vals) if v in {"start date", "date"}), None)
            c_ed = next((idx for idx, v in enumerate(vals) if v == "end date"), None)
            c_type = next((idx for idx, v in enumerate(vals) if v in {"event type", "type"}), None)
            c_std = next((idx for idx, v in enumerate(vals) if "standings" in v), None)
            break
    if se_hdr is not None:
        for i in range(se_hdr + 1, len(df)):
            row = df.iloc[i]
            raw_name = _cell(row, c_name)
            raw_lg = _cell(row, c_lg)
            if raw_name is None and raw_lg is None:
                if special_events:
                    break
                continue
            name = str(raw_name or "").strip()
            if not name or name.lower() == "nan" or name.startswith(("*", "•", "#")) or name.lower().startswith("e.g."):
                continue
            lg = _extract_league_code(raw_lg)
            sd = parse_optional_date(_cell(row, c_sd))
            if not lg or sd is None:
                continue
            ed = parse_optional_date(_cell(row, c_ed)) or sd
            ev_type = _normalize_special_event_type(_cell(row, c_type))
            counts = _parse_bool(_cell(row, c_std), ev_type == "Game")
            special_events.append(SpecialEventRule(
                event_name=name,
                league=lg,
                start_date=sd,
                end_date=ed,
                event_type=ev_type,
                counts_toward_standings=counts,
            ))

    return scrimmages, special_events, rice_day


def parse_date_window_rules_table(xl: pd.ExcelFile) -> List[DateWindowRule]:
    """
    Parse the optional Date-Window Rules table from 'Date-Window Rules' (structured
    export), 'Season Overview Master' (BLL template), or 'Fields & Rules'.
    Returns [] if absent or empty.
    """
    candidate_sheets = [
        s for s in (DATE_WINDOW_RULES_SHEET, "Season Overview Master", FIELDS_RULES_SHEET)
        if s in xl.sheet_names
    ]
    for sname in candidate_sheets:
        df = xl.parse(sname, header=None)
        hdr = None
        c_lg = c_ws = c_we = c_days = c_mg = c_mp = c_notes = None
        for i in range(len(df)):
            vals = [str(v).strip().lower() if pd.notna(v) else "" for v in df.iloc[i].tolist()]
            if "league" in vals and "window start" in vals and "window end" in vals:
                hdr = i
                c_lg = vals.index("league")
                c_ws = vals.index("window start")
                c_we = vals.index("window end")
                c_days = next((idx for idx, v in enumerate(vals) if "allowed game days" in v), None)
                c_mg = next((idx for idx, v in enumerate(vals) if "max games" in v), None)
                c_mp = next((idx for idx, v in enumerate(vals) if "max practices" in v), None)
                c_notes = next((idx for idx, v in enumerate(vals) if v == "notes"), None)
                break
        if hdr is None:
            continue

        def _cell(row: Any, idx: Optional[int]) -> Any:
            if idx is None or idx >= len(row):
                return None
            v = row.iloc[idx]
            return None if (v is None or (isinstance(v, float) and pd.isna(v))) else v

        def _opt_int(v: Any) -> Optional[int]:
            if v is None:
                return None
            s = str(v).strip()
            if not s or s.lower() in {"nan", "none"}:
                return None
            return int(float(s))

        rules: List[DateWindowRule] = []
        for i in range(hdr + 1, len(df)):
            row = df.iloc[i]
            raw_lg = _cell(row, c_lg)
            if raw_lg is None:
                if rules:
                    break
                continue
            s_lg = str(raw_lg).strip()
            if not s_lg or s_lg.lower() == "nan" or s_lg.startswith(("*", "•", "#")) or s_lg.lower().startswith("e.g."):
                continue
            ws = parse_optional_date(_cell(row, c_ws))
            we = parse_optional_date(_cell(row, c_we))
            if ws is None or we is None:
                continue
            raw_days = _cell(row, c_days)
            days = parse_weekdays_list(raw_days) if raw_days is not None and str(raw_days).strip() != "" else []
            rules.append(DateWindowRule(
                league=_extract_league_code(s_lg),
                window_start=ws,
                window_end=we,
                allowed_game_days=days,
                max_games_per_week=_opt_int(_cell(row, c_mg)),
                max_practices_per_week=_opt_int(_cell(row, c_mp)),
                notes=str(_cell(row, c_notes) or "").strip(),
            ))
        return rules
    return []


def _load_structured_workbook(xl: pd.ExcelFile) -> SeasonConfig:
    ov_df = xl.parse("Season Overview")
    ov: Dict[str, Any] = {}
    for _, row in ov_df.iterrows():
        k = str(row.iloc[0]).strip()
        v = row.iloc[1] if len(row) > 1 else None
        if k and k.lower() != "nan":
            ov[k.lower()] = v

    league_name = str(ov.get("league name") or "Little League").strip()
    season_label = str(ov.get("season label") or "Season").strip()
    practice_start = parse_date_strict(ov.get("practice start"), "Practice Start")
    practice_only_end = parse_date_strict(ov.get("practice-only end"), "Practice-Only End")
    games_start = parse_date_strict(ov.get("games start"), "Games Start")
    last_game = parse_date_strict(ov.get("last game"), "Last Game")
    last_practice = parse_date_strict(ov.get("last practice"), "Last Practice")
    sb_start = parse_optional_date(ov.get("spring break start"))
    sb_end = parse_optional_date(ov.get("spring break end"))
    primary_color = str(ov.get("primary color") or "#ED2D3A").strip()
    if primary_color.lower() in {"nan", "none", ""}:
        primary_color = "#ED2D3A"
    logo_path_raw = ov.get("logo path")
    logo_path = None if (logo_path_raw is None or str(logo_path_raw).strip().lower() in {"", "nan", "none"}) else str(logo_path_raw).strip()
    max_epw_raw = ov.get("max events per week", ov.get("max_events_per_team_per_week"))
    max_epw = parse_max_touches(max_epw_raw)

    # Teams
    teams_by_div: Dict[str, List[str]] = {}
    if "Teams" in xl.sheet_names:
        tm_df = xl.parse("Teams")
        for _, row in tm_df.iterrows():
            dc = str(row.iloc[0]).strip()
            tn = str(row.iloc[1]).strip() if len(row) > 1 else ""
            if dc and tn and dc.lower() != "nan" and tn.lower() != "nan":
                teams_by_div.setdefault(dc, []).append(tn)

    # Divisions
    div_df = xl.parse("Divisions")
    touches_column = False
    for col in list(div_df.columns):
        normalized_col = str(col).strip().lower()
        if normalized_col in {MAX_TOUCHES_COLUMN.lower(), "max_touches_per_week"}:
            div_df = div_df.rename(columns={col: MAX_TOUCHES_COLUMN})
            touches_column = True
    divisions: List[DivisionConfig] = []
    for _, row in div_df.iterrows():
        code = str(row.get("Code", "")).strip()
        if not code or code.lower() == "nan":
            continue
        flex_dur_raw = row.get("Flex Practice Duration (min)")
        flex_dur = None
        if flex_dur_raw is not None and str(flex_dur_raw).strip().lower() not in {"", "nan", "none"}:
            flex_dur = int(float(flex_dur_raw))
        divisions.append(DivisionConfig(
            code=code,
            name=str(row.get("Name") or code).strip(),
            teams=teams_by_div.get(code, []),
            target_games=int(float(row.get("Target Games", 10))),
            target_inseason_practices=int(float(row.get("Target In-Season Practices", 4))),
            allowed_weekdays=parse_weekdays_list(row.get("Allowed Days")),
            game_fields=_parse_csv_list(row.get("Game Fields")),
            overflow_game_fields=_parse_csv_list(row.get("Overflow Game Fields")),
            practice_fields=_parse_csv_list(row.get("Practice Fields")),
            overflow_practice_fields=_parse_csv_list(row.get("Overflow Practice Fields")),
            weekday_game_times=_parse_csv_list(row.get("Weekday Game Times")),
            weekend_game_times=_parse_csv_list(row.get("Weekend Game Times")),
            practice_times=_parse_csv_list(row.get("Practice Times")),
            game_duration_min=int(float(row.get("Game Duration (min)", 90))),
            practice_duration_min=int(float(row.get("Practice Duration (min)", 90))),
            flex_practice_duration_min=flex_dur,
            early_times=_parse_csv_list(row.get("Early Times")),
            late_times=_parse_csv_list(row.get("Late Times")),
            allow_solo_practices=_parse_bool(row.get("Allow Solo Practices"), False),
            max_consecutive_practices=int(float(row.get("Max Consecutive Practices", 3))),
            practice_start=parse_optional_date(row.get("Practice Start Override")),
            practice_only_end=parse_optional_date(row.get("Practice-Only End Override")),
            games_start=parse_optional_date(row.get("Games Start Override")),
            last_game=parse_optional_date(row.get("Last Game Override")),
            last_practice=parse_optional_date(row.get("Last Practice Override")),
            max_touches_per_week=(
                parse_max_touches(row.get(MAX_TOUCHES_COLUMN))
                if touches_column else _MISSING_TOUCHES
            ),
        ))

    # Blackouts
    blackouts: List[BlackoutRule] = []
    if "Blackouts" in xl.sheet_names:
        bo_df = xl.parse("Blackouts")
        for _, row in bo_df.iterrows():
            d = parse_optional_date(row.get("Date"))
            if d is None:
                continue
            desc = str(row.get("Description", "") or "").strip()
            if desc.lower() == "nan":
                desc = ""
            kind = str(row.get("Kind", "full") or "full").strip().lower()
            if kind not in {"full", "games_blocked", "practices_blocked"}:
                kind = "full"
            divs_raw = str(row.get("Divisions", "") or "").strip()
            if not divs_raw or divs_raw.lower() in {"all", "nan", "none"}:
                lgs: List[str] = []
            else:
                lgs = _parse_csv_list(divs_raw)
            blackouts.append(BlackoutRule(date=d, description=desc, kind=kind, leagues=lgs))

    # Holidays (structured toggleable tracker; overrides legacy blackouts when present)
    holidays: List[HolidayBlackout] = []
    if "Holidays" in xl.sheet_names:
        hol_df = xl.parse("Holidays")
        for _, row in hol_df.iterrows():
            sd = parse_optional_date(row.get("Start Date"))
            if sd is None:
                continue
            ed = parse_optional_date(row.get("End Date")) or sd
            hname = str(row.get("Holiday / Event", "") or "").strip()
            if hname.lower() == "nan" or not hname:
                hname = "Blackout"
            hcat = str(row.get("Category", "") or "").strip()
            if hcat.lower() == "nan":
                hcat = ""
            hscope = str(row.get("Scope", "All Events") or "All Events").strip()
            if hscope.lower() == "nan":
                hscope = "All Events"
            hactive = _parse_bool(row.get("Active"), True)
            hdivs_raw = str(row.get("Divisions", "") or "").strip()
            if not hdivs_raw or hdivs_raw.lower() in {"all", "nan", "none"}:
                hlgs: List[str] = []
            else:
                hlgs = _parse_csv_list(hdivs_raw)
            holidays.append(HolidayBlackout(
                name=hname,
                start_date=sd,
                end_date=ed,
                category=hcat or None,
                scope=hscope,
                active=hactive,
                leagues=hlgs,
            ))
    if holidays:
        blackouts = expand_holidays_to_blackout_rules(holidays)
        sb_start, sb_end = None, None

    # Flex Rules
    flex_dict: Dict[str, Any] = {}
    if "Flex Rules" in xl.sheet_names:
        fl_df = xl.parse("Flex Rules")
        for _, row in fl_df.iterrows():
            k = str(row.iloc[0]).strip()
            v = row.iloc[1] if len(row) > 1 else True
            if k and k.lower() != "nan":
                flex_dict[k] = _parse_bool(v, True)

    # Coach Conflicts (optional)
    coach_assignments: List[CoachAssignment] = []
    if "Coach Conflicts" in xl.sheet_names:
        cc_df = xl.parse("Coach Conflicts")
        for _, row in cc_df.iterrows():
            cname = str(row.get("Coach Name", row.iloc[0] if len(row) > 0 else "") or "").strip()
            if not cname or cname.lower() == "nan":
                continue
            teams_raw = row.get("Teams", row.iloc[1] if len(row) > 1 else "")
            teams_list = _parse_csv_list(teams_raw)
            coach_assignments.append(CoachAssignment(coach_name=cname, teams=teams_list))

    cfg = SeasonConfig(
        league_name=league_name,
        season_label=season_label,
        practice_start=practice_start,
        practice_only_end=practice_only_end,
        games_start=games_start,
        last_game=last_game,
        last_practice=last_practice,
        spring_break_start=sb_start,
        spring_break_end=sb_end,
        primary_color=primary_color,
        logo_path=logo_path,
        max_events_per_team_per_week=max_epw,
        divisions=divisions,
        blackouts=blackouts,
        holidays=holidays,
        flex=FlexConfig.from_dict(flex_dict),
        coach_assignments=coach_assignments,
        field_rules=parse_fields_rules_table(xl),
        scrimmages=parse_scrimmage_special_sheet(xl)[0],
        special_events=parse_scrimmage_special_sheet(xl)[1],
        rice_day=parse_scrimmage_special_sheet(xl)[2],
        date_window_rules=parse_date_window_rules_table(xl),
        soft_flex_rules=parse_soft_flex_sheet(xl),
    )
    apply_soft_flex_rules(cfg)
    cfg.validate_or_raise()
    return cfg


# ---------------------------------------------------------------------------
# Legacy BLL Workbook Adapter (used ONLY when loading legacy BLL templates)
# ---------------------------------------------------------------------------

_BLL_LEGACY_DIVISION_DEFAULTS: Dict[str, Dict[str, Any]] = {
    "TX": {
        "name": "Texas League",
        "game_fields": ["Kindle", "Fox"],
        "overflow_game_fields": ["Tiras"],
        "practice_fields": ["Kindle", "Fox"],
        "overflow_practice_fields": ["Tiras", "Gee@7:30pm"],
        "weekday_game_times": ["5:30pm", "7:00pm"],
        "weekend_game_times": ["9:00am", "10:30am", "12:00pm", "1:30pm", "3:00pm"],
        "game_duration_min": 90,
        "practice_duration_min": 90,
        "early_times": ["5:30pm", "9:00am", "9:30am", "10:00am"],
        "late_times": ["7:00pm", "7:30pm"],
    },
    "NL": {
        "name": "National League",
        "game_fields": ["Tiras", "Weston"],
        "overflow_game_fields": [],
        "practice_fields": ["Tiras", "Weston", "Bayland"],
        "overflow_practice_fields": [],
        "weekday_game_times": ["5:30pm", "7:30pm"],
        "weekend_game_times": ["9:00am", "11:00am", "1:00pm", "3:00pm"],
        "game_duration_min": 120,
        "practice_duration_min": 90,
        "early_times": ["5:30pm", "9:00am", "9:30am", "10:00am"],
        "late_times": ["7:00pm", "7:30pm"],
    },
    "AL": {
        "name": "American League",
        "game_fields": ["Tiras", "Weston"],
        "overflow_game_fields": [],
        "practice_fields": ["Tiras", "Weston", "Bayland"],
        "overflow_practice_fields": [],
        "weekday_game_times": ["5:30pm", "7:30pm"],
        "weekend_game_times": ["9:00am", "11:00am", "1:00pm", "3:00pm"],
        "game_duration_min": 120,
        "practice_duration_min": 90,
        "early_times": ["5:30pm", "9:00am", "9:30am", "10:00am"],
        "late_times": ["7:00pm", "7:30pm"],
    },
    "RL": {
        "name": "Rookie League",
        "game_fields": ["Fox", "Kindle"],
        "overflow_game_fields": [],
        "practice_fields": ["Fox", "Kindle", "Gee"],
        "overflow_practice_fields": [],
        "weekday_game_times": ["5:00pm", "6:20pm"],
        "weekend_game_times": ["9:00am", "10:30am", "12:00pm", "1:30pm", "3:00pm"],
        "game_duration_min": 80,
        "practice_duration_min": 90,
        "early_times": ["5:00pm", "5:30pm", "9:00am", "9:30am", "10:00am"],
        "late_times": ["6:20pm", "7:00pm", "7:30pm"],
    },
    "TB": {
        "name": "Tee Ball",
        "game_fields": ["Gee"],
        "overflow_game_fields": [],
        "practice_fields": ["Gee"],
        "overflow_practice_fields": [],
        "weekday_game_times": ["5:00pm", "6:15pm"],
        "weekend_game_times": ["9:00am", "10:30am", "12:00pm", "1:30pm", "3:00pm"],
        "game_duration_min": 75,
        "practice_duration_min": 90,
        "early_times": ["5:00pm", "5:30pm", "9:00am", "9:30am", "10:00am"],
        "late_times": ["6:15pm", "7:00pm", "7:30pm"],
    },
    "TB-MW": {
        "name": "Tee Ball (Mon/Wed)",
        "game_fields": ["Gee"],
        "overflow_game_fields": [],
        "practice_fields": ["Gee"],
        "overflow_practice_fields": [],
        "weekday_game_times": ["5:00pm", "6:15pm"],
        "weekend_game_times": ["9:00am", "10:30am", "12:00pm", "1:30pm", "3:00pm"],
        "game_duration_min": 75,
        "practice_duration_min": 90,
        "early_times": ["5:00pm", "9:00am"],
        "late_times": ["6:15pm"],
    },
    "TB-TTh": {
        "name": "Tee Ball (Tue/Thu)",
        "game_fields": ["Gee"],
        "overflow_game_fields": [],
        "practice_fields": ["Gee"],
        "overflow_practice_fields": [],
        "weekday_game_times": ["5:00pm", "6:15pm"],
        "weekend_game_times": ["9:00am", "10:30am", "12:00pm", "1:30pm", "3:00pm"],
        "game_duration_min": 75,
        "practice_duration_min": 90,
        "early_times": ["5:00pm", "9:00am"],
        "late_times": ["6:15pm"],
    },
}


def _normalize_legacy_league_code(raw: Any) -> Optional[str]:
    s = str(raw or "").strip()
    if not s or s.lower() == "nan":
        return None
    low = s.lower()
    if low in {"tx", "texas", "texas league"} or "texas" in low:
        return "TX"
    if low in {"nl", "national", "national league"} or "national" in low:
        return "NL"
    if low in {"al", "american", "american league"} or "american" in low:
        return "AL"
    if low in {"rl", "rookie", "rookie league", "rookie ball"} or "rookie" in low:
        return "RL"
    if "tb-mw" in low or (("tee" in low or "t-ball" in low or "tball" in low) and "mw" in low):
        return "TB-MW"
    if "tb-tth" in low or (("tee" in low or "t-ball" in low or "tball" in low) and "tth" in low):
        return "TB-TTh"
    if low in {"tb", "t-ball", "tball", "tee ball"} or "tee ball" in low or "t-ball" in low:
        return "TB"
    return s.upper()


def _classify_blackout_kind(desc: str) -> str:
    low = str(desc or "").lower()
    if any(k in low for k in ("no games or practices", "no games and no practices", "full blackout", "no events", "closed")):
        return "full"
    if any(k in low for k in ("no games", "games blocked", "games only blocked", "practice only", "practices only", "practices allowed", "no game")):
        return "games_blocked"
    if any(k in low for k in ("no practice", "practices blocked")):
        return "practices_blocked"
    return "full"


def _load_legacy_bll_workbook(xl: pd.ExcelFile) -> SeasonConfig:
    """
    Parse the legacy Bellaire Little League Season Configuration Template
    ('Season Overview Master' + per-league/Teams sheets) into SeasonConfig.
    """
    # Find overview sheet
    overview_sheet = None
    for sname in xl.sheet_names:
        if "overview" in sname.lower() and "master" in sname.lower():
            overview_sheet = sname
            break
    if overview_sheet is None:
        for sname in xl.sheet_names:
            if "overview" in sname.lower():
                overview_sheet = sname
                break
    if overview_sheet is None:
        raise ValueError(
            "Workbook must contain either structured sheets ('Season Overview', 'Divisions', 'Teams') "
            "or a legacy 'Season Overview Master' sheet."
        )

    ov_df = xl.parse(overview_sheet, header=None)

    # Extract key-value pairs from overview sheet
    kv: Dict[str, Any] = {}
    for _, row in ov_df.iterrows():
        for c in range(min(len(row) - 1, 4)):
            key = str(row.iloc[c]).strip() if pd.notna(row.iloc[c]) else ""
            if not key:
                continue
            val = row.iloc[c + 1] if c + 1 < len(row) else None
            if pd.notna(val):
                kv.setdefault(key.lower(), val)

    season_label = str(
        kv.get("season label")
        or next((v for k, v in kv.items() if "season label" in k), None)
        or kv.get("season")
        or "Fall 2026"
    ).strip()
    year_match = re.search(r"(20\d{2})", season_label)
    default_year = int(year_match.group(1)) if year_match else None

    def _find_date(patterns: Sequence[str], label: str, required: bool = True) -> Optional[date]:
        for k, v in kv.items():
            if any(p in k for p in patterns):
                d = parse_optional_date(v, default_year=default_year)
                if d is not None:
                    return d
        if required:
            raise ValueError(f"Required date '{label}' not found in '{overview_sheet}'.")
        return None

    practice_start = _find_date(["practice start", "first practice", "start of practice"], "practice_start")
    practice_only_end = _find_date(["practice-only period end", "practice-only end", "practice only end", "preseason end", "end of practice-only"], "practice_only_end")
    games_start = _find_date(["regular games start", "games start", "first game", "opening day", "regular season start"], "games_start")
    last_game = _find_date(["last regular-season game", "last regular season game", "last game", "regular season end", "end of games"], "last_game")
    last_practice = _find_date(["last practice", "practice end", "end of practices"], "last_practice", required=False) or last_game
    sb_start = _find_date(["spring break start"], "spring_break_start", required=False)
    sb_end = _find_date(["spring break end"], "spring_break_end", required=False)

    assert practice_start and practice_only_end and games_start and last_game and last_practice

    # Parse blackouts (supporting both 'Leagues?' and 'Applies To' columns!)
    blackouts: List[BlackoutRule] = []
    for r_idx in range(len(ov_df)):
        row_vals = [str(v).strip() if pd.notna(v) else "" for v in ov_df.iloc[r_idx]]
        row_low = [v.lower() for v in row_vals]
        if any("blackout" in v and "date" in v for v in row_low) or (
            any(v == "date" for v in row_low) and any("reason" in v or "description" in v or "event" in v for v in row_low)
        ):
            # Found blackout table header
            date_col = next((i for i, v in enumerate(row_low) if "date" in v), 0)
            desc_col = next((i for i, v in enumerate(row_low) if any(k in v for k in ("reason", "desc", "event", "notes", "name"))), date_col + 1)
            lg_col = next((i for i, v in enumerate(row_low) if any(k in v for k in ("applies", "league", "division"))), None)
            for rr in range(r_idx + 1, len(ov_df)):
                rvals = list(ov_df.iloc[rr])
                if all(pd.isna(x) or str(x).strip() == "" for x in rvals[:4]):
                    break
                d = parse_optional_date(rvals[date_col] if date_col < len(rvals) else None, default_year=default_year)
                if d is None:
                    # Stop if we hit a new section header
                    first_txt = str(rvals[0]).strip().lower() if pd.notna(rvals[0]) else ""
                    if first_txt and not re.search(r"\d", first_txt):
                        break
                    continue
                desc = str(rvals[desc_col]).strip() if (desc_col < len(rvals) and pd.notna(rvals[desc_col])) else ""
                kind = _classify_blackout_kind(desc)
                scoped: List[str] = []
                if lg_col is not None and lg_col < len(rvals) and pd.notna(rvals[lg_col]):
                    raw_lg = str(rvals[lg_col]).strip()
                    if raw_lg and raw_lg.lower() not in {"all", "all leagues", "everyone", "all divisions"}:
                        for tok in re.split(r"[,;/]+", raw_lg):
                            nc = _normalize_legacy_league_code(tok)
                            if nc:
                                scoped.append(nc)
                blackouts.append(BlackoutRule(date=d, description=desc, kind=kind, leagues=scoped))

    # Parse allowed days grid from overview sheet
    allowed_days_map: Dict[str, List[int]] = {}
    for r_idx in range(len(ov_df)):
        row_low = [str(v).strip().lower() if pd.notna(v) else "" for v in ov_df.iloc[r_idx]]
        day_cols: Dict[int, int] = {}
        for c_idx, txt in enumerate(row_low):
            if txt in WEEKDAY_NAME_TO_INT:
                day_cols[WEEKDAY_NAME_TO_INT[txt]] = c_idx
        if len(day_cols) >= 5:
            code_col = next((i for i, v in enumerate(row_low) if v == "code"), None)
            lg_col = code_col if code_col is not None else 0
            for rr in range(r_idx + 1, len(ov_df)):
                rvals = list(ov_df.iloc[rr])
                raw_lg = str(rvals[lg_col]).strip() if (lg_col < len(rvals) and pd.notna(rvals[lg_col])) else ""
                if not raw_lg:
                    break
                nc = _normalize_legacy_league_code(raw_lg)
                if not nc or nc not in _BLL_LEGACY_DIVISION_DEFAULTS:
                    continue
                days = [wd for wd, c_idx in day_cols.items() if c_idx < len(rvals) and _parse_bool(rvals[c_idx], False)]
                if days:
                    allowed_days_map[nc] = sorted(days)

    # Parse league targets & team counts from overview sheet
    targets_map: Dict[str, Tuple[int, int]] = {}
    team_counts_map: Dict[str, int] = {}
    for r_idx in range(len(ov_df)):
        row_low = [str(v).strip().lower() if pd.notna(v) else "" for v in ov_df.iloc[r_idx]]
        has_league = any("league" in v or "division" in v for v in row_low)
        has_games = any("game" in v for v in row_low)
        has_teams = any("team" in v for v in row_low)
        is_date_window_hdr = any("window start" in v for v in row_low)
        if has_league and (has_games or has_teams) and not is_date_window_hdr:
            code_col = next((i for i, v in enumerate(row_low) if v == "code"), None)
            lg_col = code_col if code_col is not None else next((i for i, v in enumerate(row_low) if "league" in v or "division" in v), 0)
            tm_col = next((i for i, v in enumerate(row_low) if "team" in v), None)
            gm_col = next((i for i, v in enumerate(row_low) if "game" in v and "practice" not in v), None)
            pr_col = next((i for i, v in enumerate(row_low) if "practice" in v), None)
            for rr in range(r_idx + 1, len(ov_df)):
                rvals = list(ov_df.iloc[rr])
                raw_lg = str(rvals[lg_col]).strip() if (lg_col < len(rvals) and pd.notna(rvals[lg_col])) else ""
                if not raw_lg:
                    break
                nc = _normalize_legacy_league_code(raw_lg)
                if not nc or nc not in _BLL_LEGACY_DIVISION_DEFAULTS:
                    continue
                if tm_col is not None and tm_col < len(rvals) and pd.notna(rvals[tm_col]):
                    try:
                        team_counts_map[nc] = int(float(rvals[tm_col]))
                    except ValueError:
                        pass
                g_val = None
                p_val = None
                if gm_col is not None and gm_col < len(rvals) and pd.notna(rvals[gm_col]):
                    try:
                        g_val = int(float(rvals[gm_col]))
                    except ValueError:
                        pass
                if pr_col is not None and pr_col < len(rvals) and pd.notna(rvals[pr_col]):
                    try:
                        p_val = int(float(rvals[pr_col]))
                    except ValueError:
                        pass
                if g_val is not None or p_val is not None:
                    prev_g, prev_p = targets_map.get(nc, (10, 4))
                    targets_map[nc] = (g_val if g_val is not None else prev_g, p_val if p_val is not None else prev_p)

    # Parse teams from Teams sheet
    teams_by_div: Dict[str, List[str]] = {}
    for sname in xl.sheet_names:
        if "team" in sname.lower():
            tdf = xl.parse(sname)
            cols_low = [str(c).strip().lower() for c in tdf.columns]
            lg_col = next((i for i, c in enumerate(cols_low) if "league" in c or "division" in c), None)
            nm_col = next((i for i, c in enumerate(cols_low) if "team" in c or "name" in c), None)
            if lg_col is not None and nm_col is not None:
                for _, row in tdf.iterrows():
                    nc = _normalize_legacy_league_code(row.iloc[lg_col])
                    tn = str(row.iloc[nm_col]).strip() if pd.notna(row.iloc[nm_col]) else ""
                    if nc and tn and tn.lower() != "nan":
                        teams_by_div.setdefault(nc, []).append(tn)
            else:
                # Try headerless scan
                raw_t = xl.parse(sname, header=None)
                for r_idx in range(len(raw_t)):
                    rl = [str(v).strip().lower() if pd.notna(v) else "" for v in raw_t.iloc[r_idx]]
                    lc = next((i for i, c in enumerate(rl) if "league" in c or "division" in c), None)
                    nc_idx = next((i for i, c in enumerate(rl) if "team" in c or "name" in c), None)
                    if lc is not None and nc_idx is not None and lc != nc_idx:
                        for rr in range(r_idx + 1, len(raw_t)):
                            rv = list(raw_t.iloc[rr])
                            code = _normalize_legacy_league_code(rv[lc] if lc < len(rv) else None)
                            tn = str(rv[nc_idx]).strip() if (nc_idx < len(rv) and pd.notna(rv[nc_idx])) else ""
                            if code and tn and tn.lower() != "nan":
                                teams_by_div.setdefault(code, []).append(tn)
                        break

    # Also check per-league Override tabs for target & key-date overrides
    date_overrides_map: Dict[str, Dict[str, Optional[date]]] = {}
    master_dates = {
        "practice_start": practice_start,
        "practice_only_end": practice_only_end,
        "games_start": games_start,
        "last_game": last_game,
        "last_practice": last_practice,
    }
    for sname in xl.sheet_names:
        if sname == overview_sheet or "instruction" in sname.lower() or "team" in sname.lower():
            continue
        code = _normalize_legacy_league_code(sname)
        if not code or code not in _BLL_LEGACY_DIVISION_DEFAULTS:
            continue
        ldf = xl.parse(sname, header=None)
        dov = date_overrides_map.setdefault(code, {})
        for _, row in ldf.iterrows():
            if len(row) < 2 or pd.isna(row.iloc[0]) or pd.isna(row.iloc[1]):
                continue
            k = str(row.iloc[0]).strip().lower()
            raw_v = row.iloc[1]
            # Key date overrides (only stored when different from Season Overview Master)
            dkey = None
            if any(p in k for p in ("practice start", "first practice", "start of practice")):
                dkey = "practice_start"
            elif any(p in k for p in ("practice-only period end", "practice-only end", "practice only end", "preseason end")):
                dkey = "practice_only_end"
            elif any(p in k for p in ("regular games start", "games start", "first game", "regular season start")):
                dkey = "games_start"
            elif any(p in k for p in ("last regular-season game", "last regular season game", "last game")):
                dkey = "last_game"
            elif any(p in k for p in ("last practice", "practice end", "end of practices")):
                dkey = "last_practice"
            if dkey is not None:
                parsed_d = parse_optional_date(raw_v, default_year=default_year)
                if parsed_d is not None and parsed_d != master_dates.get(dkey):
                    dov[dkey] = parsed_d
                continue
            try:
                v = int(float(raw_v))
            except (ValueError, TypeError):
                continue
            prev_g, prev_p = targets_map.get(code, (10, 4))
            if "regular season games" in k or ("games" in k and "per team" in k):
                targets_map[code] = (v, prev_p)
            elif "practices after" in k or ("in-season" in k and "practice" in k):
                targets_map[code] = (prev_g, v)

    # Synthesize rosters only if no named teams were provided on a Teams tab
    if not teams_by_div:
        for code, cnt in team_counts_map.items():
            if cnt >= 2:
                teams_by_div[code] = [f"{code} Team {i + 1}" for i in range(cnt)]

    # Check 'Fields & Rules' Primary Fields table for Bayland 1 / Bayland 2 practice-field overrides
    bayland_split_leagues: set = set()
    if FIELDS_RULES_SHEET in xl.sheet_names:
        fr_df = xl.parse(FIELDS_RULES_SHEET, header=None)
        for r_idx in range(len(fr_df)):
            rvals = [str(v).strip() if pd.notna(v) else "" for v in fr_df.iloc[r_idx]]
            if not rvals or not rvals[0]:
                continue
            nc = _normalize_legacy_league_code(rvals[0])
            if nc and any("bayland 1" in v.lower() or "bayland 2" in v.lower() for v in rvals[1:4]):
                bayland_split_leagues.add(nc)

    legacy_touches: Dict[str, Any] = {}
    for sname in xl.sheet_names:
        code = _normalize_legacy_league_code(sname)
        if not code:
            continue
        ldf = xl.parse(sname, header=None)
        for _, row in ldf.iterrows():
            if len(row) < 2 or pd.isna(row.iloc[0]):
                continue
            if str(row.iloc[0]).strip().lower() in {MAX_TOUCHES_COLUMN.lower(), "max_touches_per_week"}:
                legacy_touches[code] = parse_max_touches(row.iloc[1])

    divisions: List[DivisionConfig] = []
    for code in sorted(teams_by_div.keys()):
        teams = teams_by_div[code]
        if len(teams) < 2:
            continue
        defaults = _BLL_LEGACY_DIVISION_DEFAULTS.get(code, _BLL_LEGACY_DIVISION_DEFAULTS["TX"])
        tg, tp = targets_map.get(code, (10, 4))
        ad = allowed_days_map.get(code, [0, 1, 2, 3, 4, 5])
        pfields = list(defaults["practice_fields"])
        if code in bayland_split_leagues:
            pfields = [f for f in pfields if f != "Bayland"] + ["Bayland 1", "Bayland 2"]
        divisions.append(DivisionConfig(
            code=code,
            name=defaults["name"],
            teams=teams,
            target_games=tg,
            target_inseason_practices=tp,
            allowed_weekdays=ad,
            game_fields=list(defaults["game_fields"]),
            overflow_game_fields=list(defaults["overflow_game_fields"]),
            practice_fields=pfields,
            overflow_practice_fields=list(defaults["overflow_practice_fields"]),
            weekday_game_times=list(defaults["weekday_game_times"]),
            weekend_game_times=list(defaults["weekend_game_times"]),
            practice_times=[],
            game_duration_min=int(defaults["game_duration_min"]),
            practice_duration_min=int(defaults["practice_duration_min"]),
            early_times=list(defaults["early_times"]),
            late_times=list(defaults["late_times"]),
            practice_start=date_overrides_map.get(code, {}).get("practice_start"),
            practice_only_end=date_overrides_map.get(code, {}).get("practice_only_end"),
            games_start=date_overrides_map.get(code, {}).get("games_start"),
            last_game=date_overrides_map.get(code, {}).get("last_game"),
            last_practice=date_overrides_map.get(code, {}).get("last_practice"),
            max_touches_per_week=legacy_touches.get(code, _MISSING_TOUCHES),
        ))

    cfg = SeasonConfig(
        league_name="Bellaire Little League",
        season_label=season_label,
        max_events_per_team_per_week=parse_max_touches(kv.get("max events per week", kv.get("max_events_per_team_per_week"))),
        practice_start=practice_start,
        practice_only_end=practice_only_end,
        games_start=games_start,
        last_game=last_game,
        last_practice=last_practice,
        spring_break_start=sb_start,
        spring_break_end=sb_end,
        primary_color="#ED2D3A",
        logo_path="assets/bellaire_logo.png",
        divisions=divisions,
        blackouts=blackouts,
        flex=FlexConfig(enabled=True),
        field_rules=parse_fields_rules_table(xl),
        scrimmages=parse_scrimmage_special_sheet(xl)[0],
        special_events=parse_scrimmage_special_sheet(xl)[1],
        rice_day=parse_scrimmage_special_sheet(xl)[2],
        date_window_rules=parse_date_window_rules_table(xl),
        soft_flex_rules=parse_soft_flex_sheet(xl),
    )
    apply_soft_flex_rules(cfg)
    cfg.validate_or_raise()
    return cfg


def load_from_workbook(file_or_path: Union[str, Path, bytes, BinaryIO]) -> SeasonConfig:
    """
    Load a SeasonConfig from either:
      1. A structured generic workbook (exported by export_to_workbook), or
      2. A legacy Bellaire Little League Excel configuration template.
    """
    if isinstance(file_or_path, (str, Path)):
        xl = pd.ExcelFile(file_or_path, engine="openpyxl")
    elif isinstance(file_or_path, (bytes, bytearray)):
        xl = pd.ExcelFile(io.BytesIO(file_or_path), engine="openpyxl")
    else:
        data = file_or_path.read()
        if hasattr(file_or_path, "seek"):
            try:
                file_or_path.seek(0)
            except Exception:
                pass
        xl = pd.ExcelFile(io.BytesIO(data), engine="openpyxl")

    sheet_set = set(xl.sheet_names)
    if {"Season Overview", "Divisions", "Teams"}.issubset(sheet_set):
        return _load_structured_workbook(xl)
    return _load_legacy_bll_workbook(xl)


# ---------------------------------------------------------------------------
# Built-in Presets
# ---------------------------------------------------------------------------

def _default_repo_root() -> Path:
    return Path(__file__).resolve().parent.parent


def load_bll_fall_2026_template(repo_root: Optional[Union[str, Path]] = None) -> SeasonConfig:
    """Load the Bellaire Little League Fall 2026 workbook template (31 teams)."""
    root = Path(repo_root) if repo_root else _default_repo_root()
    wb_path = root / "inputs" / "Bellaire_Little_League_Season_Configuration_Template.xlsx"
    if not wb_path.exists():
        raise FileNotFoundError(f"BLL Fall 2026 template not found at {wb_path}")
    cfg = load_from_workbook(wb_path)
    # Match the strict Fall 2026 template defaults (flex off until user enables)
    cfg.flex = FlexConfig(enabled=False)
    return cfg


def load_bll_sept11_benchmark(repo_root: Optional[Union[str, Path]] = None) -> SeasonConfig:
    """Load the 38-team Sept 11 published Fall 2026 benchmark with ordered flex enabled."""
    base = load_bll_fall_2026_template(repo_root=repo_root)
    teams_38 = {
        "TX": [
            "TX AZ Wildcats", "TX Aggies", "TX Auburn Tigers", "TX Boilermakers",
            "TX Clemson Tigers", "TX Cougars", "TX KY Wildcats", "TX Longhorns",
            "TX Nittany Lions", "TX Spartans", "TX Wolverines",
        ],
        "NL": [
            "NL Astros", "NL Braves", "NL Cardinals", "NL Marlins",
            "NL Mets", "NL Padres", "NL Pirates", "NL Rockies",
        ],
        "AL": [
            "AL Astros", "AL Blue Jays", "AL Mariners", "AL Rangers",
            "AL Red Sox", "AL White Sox",
        ],
        "RL": [
            "Rookie Angels", "Rookie Astros", "Rookie Athletics",
            "Rookie Rangers", "Rookie Rockies", "Rookie Yankees",
        ],
        "TB-MW": ["Tee Ball Astros", "Tee Ball Dodgers", "Tee Ball Marlins"],
        "TB-TTh": ["Tee Ball Cardinals", "Tee Ball Mets", "Tee Ball Pirates", "Tee Ball Rays"],
    }
    targets = {
        "TX": (10, 4),
        "NL": (11, 3),
        "AL": (11, 3),
        "RL": (10, 4),
        "TB-MW": (8, 6),
        "TB-TTh": (10, 4),
    }
    base_divs = base.division_map()
    allowed_overrides = {
        "TB-MW": [0, 2],
        "TB-TTh": [1, 3],
    }

    divisions: List[DivisionConfig] = []
    for code in ["AL", "NL", "RL", "TB-MW", "TB-TTh", "TX"]:
        defaults = _BLL_LEGACY_DIVISION_DEFAULTS[code]
        ad = allowed_overrides.get(code) or (base_divs[code].allowed_weekdays if code in base_divs else [0, 1, 2, 3, 4, 5])
        tg, tp = targets[code]
        divisions.append(DivisionConfig(
            code=code,
            name=defaults["name"],
            teams=list(teams_38[code]),
            target_games=tg,
            target_inseason_practices=tp,
            allowed_weekdays=list(ad),
            game_fields=list(defaults["game_fields"]),
            overflow_game_fields=list(defaults["overflow_game_fields"]),
            practice_fields=list(defaults["practice_fields"]),
            overflow_practice_fields=list(defaults["overflow_practice_fields"]),
            weekday_game_times=list(defaults["weekday_game_times"]),
            weekend_game_times=list(defaults["weekend_game_times"]),
            practice_times=[],
            game_duration_min=int(defaults["game_duration_min"]),
            practice_duration_min=int(defaults["practice_duration_min"]),
            early_times=list(defaults["early_times"]),
            late_times=list(defaults["late_times"]),
        ))

    blackouts = list(base.blackouts)
    # Add Sept 22 games_blocked for NL & RL as in the published Sept 11 plan
    blackouts.append(BlackoutRule(
        date=date(2026, 9, 22),
        description="Sept 22 Games Blocked (NL & RL)",
        kind="games_blocked",
        leagues=["NL", "RL"],
    ))

    cfg = SeasonConfig(
        league_name="Bellaire Little League",
        season_label="Fall 2026 (Sept 11 Benchmark)",
        practice_start=base.practice_start,
        practice_only_end=base.practice_only_end,
        games_start=base.games_start,
        last_game=base.last_game,
        last_practice=base.last_practice,
        spring_break_start=base.spring_break_start,
        spring_break_end=base.spring_break_end,
        primary_color="#ED2D3A",
        logo_path="assets/bellaire_logo.png",
        divisions=divisions,
        blackouts=blackouts,
        flex=FlexConfig(enabled=True),
        field_rules=list(base.field_rules),
    )
    cfg.validate_or_raise()
    return cfg


def load_generic_spring_sample() -> SeasonConfig:
    """A clean non-BLL Spring season sample proving 100% generic configurability."""
    cfg = SeasonConfig(
        league_name="Oakridge Youth Baseball",
        season_label="Spring 2027",
        practice_start=date(2027, 3, 1),
        practice_only_end=date(2027, 3, 12),
        games_start=date(2027, 3, 15),
        last_game=date(2027, 4, 24),
        last_practice=date(2027, 4, 24),
        spring_break_start=date(2027, 3, 29),
        spring_break_end=date(2027, 4, 2),
        primary_color="#1B4965",
        logo_path=None,
        divisions=[
            DivisionConfig(
                code="Majors",
                name="Majors (11-12)",
                teams=["Eagles", "Falcons", "Hawks", "Owls"],
                target_games=6,
                target_inseason_practices=2,
                allowed_weekdays=[0, 2, 5],  # Mon, Wed, Sat
                game_fields=["North Field"],
                overflow_game_fields=["South Field"],
                practice_fields=["North Field", "Meadow Diamond"],
                weekday_game_times=["5:30pm", "7:30pm"],
                weekend_game_times=["9:00am", "11:00am", "1:00pm"],
                game_duration_min=120,
                practice_duration_min=90,
                early_times=["5:30pm", "9:00am"],
                late_times=["7:30pm"],
            ),
            DivisionConfig(
                code="Minors",
                name="Minors (9-10)",
                teams=["Bears", "Lions", "Tigers", "Wolves"],
                target_games=6,
                target_inseason_practices=2,
                allowed_weekdays=[1, 3, 5],  # Tue, Thu, Sat
                game_fields=["South Field"],
                overflow_game_fields=["North Field"],
                practice_fields=["South Field", "Meadow Diamond"],
                weekday_game_times=["5:30pm", "7:00pm"],
                weekend_game_times=["9:00am", "10:30am", "12:00pm", "1:30pm"],
                game_duration_min=90,
                practice_duration_min=90,
                early_times=["5:30pm", "9:00am"],
                late_times=["7:00pm"],
            ),
            DivisionConfig(
                code="CoachPitch",
                name="Coach Pitch (7-8)",
                teams=["Comets", "Meteors", "Rockets", "Stars"],
                target_games=5,
                target_inseason_practices=2,
                allowed_weekdays=[0, 2, 5],  # Mon, Wed, Sat
                game_fields=["Meadow Diamond"],
                practice_fields=["Meadow Diamond"],
                weekday_game_times=["5:00pm", "6:15pm"],
                weekend_game_times=["9:00am", "10:30am", "12:00pm"],
                game_duration_min=75,
                practice_duration_min=75,
                early_times=["5:00pm", "9:00am"],
                late_times=["6:15pm"],
            ),
        ],
        blackouts=[
            BlackoutRule(
                date=date(2027, 4, 10),
                description="Opening Day Parade (Games Blocked)",
                kind="games_blocked",
                leagues=[],
            ),
        ],
        flex=FlexConfig(enabled=True),
    )
    cfg.validate_or_raise()
    return cfg


# Soft and Flex Rules tab (optional). Imported at the bottom so soft_flex can import config helpers.
from .soft_flex import apply_soft_flex_rules, parse_soft_flex_sheet  # noqa: E402,F401


# ---------------------------------------------------------------------------
# Multi-section CSV export & import (lossless; Excel / Google Sheets friendly)
# ---------------------------------------------------------------------------
#
# One .csv file holds every workbook tab as a section introduced by a marker row
# ``#SECTION,<SHEET NAME>``. Each section lists the sheet rows exactly as the
# structured .xlsx export writes them, so a CSV round-trip is as lossless as the
# workbook round-trip. Loading rebuilds an in-memory workbook and reuses the
# existing Excel loader.

CSV_SECTION_MARKER = "#SECTION"

# Friendly section aliases accepted on upload (normalized: upper, non-alnum -> _).
_CSV_SECTION_ALIASES = {
    "SEASON_SETTINGS": "Season Overview",
    "SEASON_OVERVIEW": "Season Overview",
    "DIVISIONS": "Divisions",
    "TEAMS": "Teams",
    "BLACKOUTS": "Blackouts",
    "HOLIDAYS": "Holidays",
    "HOLIDAYS & BLACKOUTS": "Holidays",
    "FLEX_RULES": "Flex Rules",
    "COACH_ASSIGNMENTS": "Coach Conflicts",
    "COACH_CONFLICTS": "Coach Conflicts",
    "FIELDS": "Fields & Rules",
    "FIELDS_RULES": "Fields & Rules",
    "SCRIMMAGES_SPECIAL_EVENTS": SCRIMMAGE_SHEET,
    "SCRIMMAGE_SPECIAL_GAMES": SCRIMMAGE_SHEET,
    "DATE_WINDOW_RULES": "Date-Window Rules",
    "SOFT_FLEX_RULES": "Soft and Flex Rules",
    "SOFT_AND_FLEX_RULES": "Soft and Flex Rules",
}


def _csv_section_to_sheet(name: str) -> str:
    key = re.sub(r"[^A-Z0-9]+", "_", str(name or "").strip().upper()).strip("_")
    if key in _CSV_SECTION_ALIASES:
        return _CSV_SECTION_ALIASES[key]
    return str(name or "").strip()


def _csv_cell_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.date().isoformat() if (value.hour, value.minute, value.second) == (0, 0, 0) else value.isoformat(sep=" ")
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def _workbook_bytes_to_csv_bytes(xlsx_bytes: bytes) -> bytes:
    import csv
    import openpyxl

    wb = openpyxl.load_workbook(io.BytesIO(xlsx_bytes), data_only=True)
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\r\n")
    for idx, ws in enumerate(wb.worksheets):
        if idx:
            writer.writerow([])
        writer.writerow([CSV_SECTION_MARKER, ws.title])
        rows = [[_csv_cell_text(v) for v in row] for row in ws.iter_rows(values_only=True)]
        while rows and not any(c.strip() for c in rows[-1]):
            rows.pop()
        for row in rows:
            while row and not row[-1].strip():
                row.pop()
            writer.writerow(row)
    # UTF-8 BOM so Excel opens the file with the right encoding on double-click.
    return buf.getvalue().encode("utf-8-sig")


def export_config_to_csv_bytes(cfg: SeasonConfig) -> bytes:
    """Export any SeasonConfig to a multi-section .csv (lossless round-trip with load_config_from_csv_bytes)."""
    return _workbook_bytes_to_csv_bytes(export_to_workbook(cfg))


def _blank_template_workbook_bytes() -> bytes:
    """Structured workbook with every tab and header row but no season data."""
    import openpyxl
    from openpyxl.styles import Alignment, Font, PatternFill
    from .soft_flex import SOFT_FLEX_HEADERS, SOFT_FLEX_SHEET

    wb = openpyxl.Workbook()
    header_fill = PatternFill(start_color="ED2D3A", end_color="ED2D3A", fill_type="solid")
    header_font = Font(bold=True, color="FFFFFF")

    def _sheet(title: str, headers: Sequence[str], first: bool = False):
        ws = wb.active if first else wb.create_sheet(title)
        ws.title = title
        ws.append(list(headers))
        for cell in ws[1]:
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = Alignment(horizontal="left", vertical="center")
        ws.freeze_panes = "A2"
        for i, h in enumerate(headers, start=1):
            ws.column_dimensions[openpyxl.utils.get_column_letter(i)].width = min(max(len(str(h)) + 3, 12), 48)
        return ws

    ws_ov = _sheet("Season Overview", ["Field", "Value"], first=True)
    for k in (
        "League Name", "Season Label", "Practice Start", "Practice-Only End", "Games Start",
        "Last Game", "Last Practice", "Spring Break Start", "Spring Break End", "Primary Color",
        "Logo Path",
    ):
        ws_ov.append([k, ""])
    ws_div = _sheet("Divisions", [
        "Code", "Name", "Target Games", "Target In-Season Practices",
        "Allowed Days", "Game Fields", "Overflow Game Fields",
        "Practice Fields", "Overflow Practice Fields",
        "Weekday Game Times", "Weekend Game Times", "Practice Times",
        "Game Duration (min)", "Practice Duration (min)", "Flex Practice Duration (min)",
        "Early Times", "Late Times",
        "Allow Solo Practices", "Max Consecutive Practices",
        "Practice Start Override", "Practice-Only End Override",
        "Games Start Override", "Last Game Override", "Last Practice Override",
        MAX_TOUCHES_COLUMN,
    ])
    _style_touches_column(ws_div, 21)
    _sheet("Teams", ["Division", "Team Name"])
    _sheet("Blackouts", ["Date", "Description", "Kind", "Divisions"])
    _sheet("Holidays", ["Active", "Holiday / Event", "Category", "Start Date", "End Date", "Scope", "Divisions"])
    ws_fl = _sheet("Flex Rules", ["Rule", "Enabled"])
    for k in FlexConfig().to_dict().keys():
        ws_fl.append([k, ""])
    _sheet("Coach Conflicts", ["Coach Name", "Teams"])
    _sheet(FIELDS_RULES_SHEET, list(FIELDS_RULES_HEADERS))
    ws_ss = wb.create_sheet(SCRIMMAGE_SHEET)
    ws_ss.append(["PRE-SEASON SCRIMMAGES"])
    ws_ss.append(list(SCRIMMAGE_TABLE_HEADERS))
    ws_ss.append([])
    ws_ss.append(["RICE DAY"])
    for label in ("Enable Rice Day?", "Start Date", "End Date", "No Games at Other Fields",
                  "Start Time of First Game", "Minutes Between Games"):
        ws_ss.append([label, ""])
    ws_ss.append([])
    ws_ss.append(["SPECIAL EVENTS"])
    ws_ss.append(list(SPECIAL_EVENTS_HEADERS))
    _sheet("Date-Window Rules", list(DATE_WINDOW_RULES_HEADERS))
    ws_sf = wb.create_sheet(SOFT_FLEX_SHEET)
    ws_sf.append(["SOFT AND FLEX RULES"])
    ws_sf.append(["One rule per row. Leave a row's input cells blank to keep the scheduler's current behavior."])
    ws_sf.append([])
    ws_sf.append(list(SOFT_FLEX_HEADERS))
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def build_blank_template_xlsx_bytes() -> bytes:
    """Blank structured season configuration workbook (.xlsx) with headers only."""
    return _blank_template_workbook_bytes()


def build_blank_template_csv_bytes() -> bytes:
    """Blank multi-section season configuration template (.csv) with headers only."""
    return _workbook_bytes_to_csv_bytes(_blank_template_workbook_bytes())


def _decode_csv_bytes(raw_bytes: Union[bytes, str]) -> str:
    if isinstance(raw_bytes, str):
        return raw_bytes.lstrip("\ufeff")
    data = bytes(raw_bytes)
    for enc in ("utf-8-sig", "utf-16", "cp1252", "latin-1"):
        try:
            if enc == "utf-16" and not data.startswith((b"\xff\xfe", b"\xfe\xff")):
                continue
            return data.decode(enc).lstrip("\ufeff")
        except (UnicodeDecodeError, UnicodeError):
            continue
    return data.decode("utf-8", errors="replace").lstrip("\ufeff")


def parse_config_csv_sections(raw_bytes: Union[bytes, str]) -> Dict[str, List[List[str]]]:
    """Split a multi-section config CSV into {sheet_name: rows}. Tolerates BOM, blank lines, trailing commas."""
    import csv

    text = _decode_csv_bytes(raw_bytes)
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t")
        delim = dialect.delimiter
    except csv.Error:
        delim = ","
    rows = list(csv.reader(io.StringIO(text), delimiter=delim))
    sections: Dict[str, List[List[str]]] = {}
    current: Optional[str] = None
    for row in rows:
        cells = [str(c).strip() if c is not None else "" for c in row]
        while cells and cells[-1] == "":
            cells.pop()
        if cells and cells[0].lstrip("\ufeff").strip().upper().startswith(CSV_SECTION_MARKER):
            name = cells[1] if len(cells) > 1 else cells[0].split(",", 1)[-1]
            if cells[0].strip().upper() != CSV_SECTION_MARKER and "," in cells[0]:
                name = cells[0].split(",", 1)[1]
            current = _csv_section_to_sheet(name)
            sections.setdefault(current, [])
            continue
        if current is None:
            continue
        sections[current].append(cells)
    for name, sec in sections.items():
        while sec and not any(sec[-1]):
            sec.pop()
    return sections


def _csv_normalize_cell(value: str) -> Any:
    """Blank -> None; Excel boolean exports TRUE/FALSE -> Yes/No (only for whole-cell booleans)."""
    if value is None or value == "":
        return None
    low = str(value).strip().lower()
    if low == "true":
        return "Yes"
    if low == "false":
        return "No"
    return value


def load_config_from_csv_bytes(raw_bytes: Union[bytes, str], source_name: str = "uploaded.csv") -> SeasonConfig:
    """Load a SeasonConfig from a multi-section .csv produced by export_config_to_csv_bytes (or edited in Excel)."""
    import openpyxl

    sections = parse_config_csv_sections(raw_bytes)
    if not sections:
        raise ValueError(
            f"'{source_name}' is not a season configuration CSV: no '#SECTION,<name>' marker rows were found. "
            "Download the CSV template from 'Download Season Configuration Template' to get the expected layout."
        )
    if not {"Season Overview", "Divisions"}.issubset(sections):
        missing = sorted({"Season Overview", "Divisions"} - set(sections))
        raise ValueError(
            f"'{source_name}' is missing required section(s): " + ", ".join(missing)
            + ". Expected sections such as #SECTION,Season Overview and #SECTION,Divisions."
        )
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for sheet_name, rows in sections.items():
        ws = wb.create_sheet(sheet_name[:31] or "Sheet")
        for row in rows:
            ws.append([_csv_normalize_cell(c) for c in row])
    buf = io.BytesIO()
    wb.save(buf)
    try:
        return load_from_workbook(buf.getvalue())
    except Exception as exc:
        raise ValueError(f"Could not read season configuration CSV '{source_name}': {exc}") from exc
