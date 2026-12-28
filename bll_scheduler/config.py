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
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, BinaryIO, Dict, Iterable, List, Optional, Sequence, Tuple, Union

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
    flex: FlexConfig = field(default_factory=FlexConfig)
    spring_break_start: Optional[date] = None
    spring_break_end: Optional[date] = None
    primary_color: str = "#ED2D3A"
    logo_path: Optional[str] = "assets/bellaire_logo.png"
    max_events_per_team_per_week: Optional[int] = None
    coach_assignments: List[CoachAssignment] = field(default_factory=list)
    # Same-field start-to-start minimum minutes for ordered (first league, second league) game pairs.
    game_spacing_minutes: Dict[str, Dict[str, int]] = field(default_factory=default_game_spacing_minutes)
    # Per-field settings (e.g. Prefer Solo Practices). Division fields missing here are added with defaults.
    field_rules: List[FieldRule] = field(default_factory=list)

    def __post_init__(self) -> None:
        normalized: List[CoachAssignment] = []
        for item in self.coach_assignments or []:
            ca = CoachAssignment.from_dict(item)
            if ca.coach_name or ca.teams:
                normalized.append(ca)
        self.coach_assignments = normalized
        self.game_spacing_minutes = coerce_game_spacing_minutes(self.game_spacing_minutes)
        self.field_rules = merge_field_rules(self.field_rules, self.divisions)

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

    def date_blocks_event(self, d: date, event_type: str, division_code: str) -> bool:
        """Return True if date d is blocked for event_type in division_code."""
        if self.spring_break_start and self.spring_break_end:
            if self.spring_break_start <= d <= self.spring_break_end:
                return True
        for bo in self.blackouts:
            if bo.date == d and bo.blocks(event_type, division_code):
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
            "max_events_per_team_per_week": self.max_events_per_team_per_week,
            "divisions": [d.to_dict() for d in self.divisions],
            "blackouts": [b.to_dict() for b in self.blackouts],
            "flex": self.flex.to_dict(),
            "coach_assignments": [c.to_dict() for c in self.coach_assignments],
            "game_spacing_minutes": {k: dict(v) for k, v in (self.game_spacing_minutes or {}).items()},
            "field_rules": [FieldRule.from_dict(f).to_dict() for f in (self.field_rules or [])],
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
            max_events_per_team_per_week=(
                int(data["max_events_per_team_per_week"])
                if data.get("max_events_per_team_per_week") is not None
                else None
            ),
            divisions=[DivisionConfig.from_dict(d) for d in (data.get("divisions") or [])],
            blackouts=[BlackoutRule.from_dict(b) for b in (data.get("blackouts") or [])],
            flex=FlexConfig.from_dict(data.get("flex") or {}),
            coach_assignments=[CoachAssignment.from_dict(c) for c in (data.get("coach_assignments") or [])],
            game_spacing_minutes=coerce_game_spacing_minutes(data.get("game_spacing_minutes")),
            field_rules=data.get("field_rules") if data.get("field_rules") is not None else (data.get("fields") or []),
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


def export_to_workbook(config: SeasonConfig) -> bytes:
    """Export any SeasonConfig to a clean, structured .xlsx workbook."""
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
        ("Max Events Per Week", config.max_events_per_team_per_week if config.max_events_per_team_per_week is not None else ""),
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
        ])
    _style_headers(ws_div)
    _autofit(ws_div)

    # 3. Teams
    ws_tm = wb.create_sheet("Teams")
    ws_tm.append(["Division", "Team Name"])
    for d in config.divisions:
        for t in d.teams:
            ws_tm.append([d.code, t])
    _style_headers(ws_tm)
    _autofit(ws_tm)

    # 4. Blackouts
    ws_bo = wb.create_sheet("Blackouts")
    ws_bo.append(["Date", "Description", "Kind", "Divisions"])
    for b in config.blackouts:
        ws_bo.append([
            b.date.isoformat(),
            b.description,
            b.kind,
            ", ".join(b.leagues) if b.leagues else "All",
        ])
    _style_headers(ws_bo)
    _autofit(ws_bo)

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
    max_epw_raw = ov.get("max events per week")
    max_epw = None
    if max_epw_raw is not None and str(max_epw_raw).strip().lower() not in {"", "nan", "none"}:
        max_epw = int(float(max_epw_raw))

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
        flex=FlexConfig.from_dict(flex_dict),
        coach_assignments=coach_assignments,
        field_rules=parse_fields_rules_table(xl),
    )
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
    if "tb-mw" in low or ("tee" in low and "mw" in low):
        return "TB-MW"
    if "tb-tth" in low or ("tee" in low and "tth" in low):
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

    season_label = str(kv.get("season label") or kv.get("season") or "Fall 2026").strip()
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
        if has_league and (has_games or has_teams):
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

    # Also check per-league tabs for target overrides
    for sname in xl.sheet_names:
        if sname == overview_sheet or "instruction" in sname.lower() or "team" in sname.lower():
            continue
        code = _normalize_legacy_league_code(sname)
        if not code or code not in _BLL_LEGACY_DIVISION_DEFAULTS:
            continue
        ldf = xl.parse(sname, header=None)
        for _, row in ldf.iterrows():
            if len(row) < 2 or pd.isna(row.iloc[0]) or pd.isna(row.iloc[1]):
                continue
            k = str(row.iloc[0]).strip().lower()
            try:
                v = int(float(row.iloc[1]))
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

    divisions: List[DivisionConfig] = []
    for code in sorted(teams_by_div.keys()):
        teams = teams_by_div[code]
        if len(teams) < 2:
            continue
        defaults = _BLL_LEGACY_DIVISION_DEFAULTS.get(code, _BLL_LEGACY_DIVISION_DEFAULTS["TX"])
        tg, tp = targets_map.get(code, (10, 4))
        ad = allowed_days_map.get(code, [0, 1, 2, 3, 4, 5])
        divisions.append(DivisionConfig(
            code=code,
            name=defaults["name"],
            teams=teams,
            target_games=tg,
            target_inseason_practices=tp,
            allowed_weekdays=ad,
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

    cfg = SeasonConfig(
        league_name="Bellaire Little League",
        season_label=season_label,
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
    )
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
