"""
Soft and Flex Rules tab (Dec 29, 2026).

A generic, optional workbook tab named "Soft and Flex Rules" that holds general
soft/flex rules as one rule per row, with Yes/No toggles, number boxes, min/target/max
ranges, a Counts scope (Games only / All activities / Practices only), a Priority
(Must / Strongly prefer / Nice to have), and a Bend Order.

Backward compatibility: a missing or blank tab means exactly the previous behavior.
Rows whose input cells are all blank are treated as "not set" and change nothing.

Nothing here is league- or season-specific.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date as _date
from typing import Any, Dict, List, Optional, Sequence, Tuple

SOFT_FLEX_SHEET = "Soft and Flex Rules"
SOFT_FLEX_HEADERS: Tuple[str, ...] = (
    "Rule",
    "League (or All)",
    "Field (if any)",
    "Setting / Min",
    "Target",
    "Max",
    "Mode / Toggle",
    "Allowed Nights",
    "Nights per Week (N)",
    "Counts",
    "Priority",
    "Bend Order",
    "Notes / Plain-English description",
    "Window Start",
    "Window End",
)
PRIORITIES = ("Must", "Strongly prefer", "Nice to have")
COUNTS_OPTIONS = ("Games only", "All activities", "Practices only")
WEEKNIGHT_MODES = (
    "Fixed one weeknight per team all season",
    "Rotate N of listed nights per team per week",
)

# Rule keys
GAMES = "games_per_team"
PRACTICES = "practices_per_team"
SCRIMMAGES = "scrimmages_per_team"
SCRIM_BEFORE_PRACTICE = "place_scrimmages_before_practices"
MAX_ACTIVITIES = "max_activities_per_week"
WEEKNIGHT = "weeknight_assignment"
GAME_FIELD_ORDER = "game_field_overflow_order"
PRACTICE_FIELD_ORDER = "practice_field_overflow_order"
PREFERRED_LAST_PRACTICE = "preferred_last_practice_date"
PREFERRED_WINDOW_DAYS = "preferred_allowed_days_in_window"
FIELD_MIN = "min_games_at_field"
SATURDAY = "saturday_arrangement"
LAST_EVENT = "last_event_is_game"
BYE_PRACTICE = "bye_team_practice"
COACH = "multi_team_coach"
OVERFLOW_PRAC = "overflow_practice_fields"
PRACTICE_ONLY_NIGHTS = "practice_only_nights_allow_other_games"
OPENING_DAY = "opening_day_blocks_practices"
RAINOUTS = "rainouts_move_practices_first"
SOLO = "prefer_solo_practices"
OPP_ROTATION = "strict_opponent_rotation"
WEEKDAY_TIMES = "weekday_times"
PRACTICE_TIMES = "practice_times"
PRACTICE_DURATION = "practice_duration_min"
SATURDAY_TIMES = "saturday_times"
BEND = "bend_order"

# Canonical rule labels written to the sheet.
RULE_LABELS: Dict[str, str] = {
    GAMES: "Games per team",
    PRACTICES: "In-season practices per team",
    SCRIMMAGES: "Scrimmages per team",
    SCRIM_BEFORE_PRACTICE: "Place scrimmages before practices",
    MAX_ACTIVITIES: "Max activities (games + practices) per team per week",
    WEEKNIGHT: "Weeknight assignment",
    GAME_FIELD_ORDER: "Game-field overflow order",
    PRACTICE_FIELD_ORDER: "Practice-field overflow order",
    PREFERRED_LAST_PRACTICE: "Preferred last practice date",
    PREFERRED_WINDOW_DAYS: "Preferred allowed days in window",
    FIELD_MIN: "Minimum games per team at a named field",
    SATURDAY: "Saturday field/time arrangement",
    LAST_EVENT: "Last event of season must be a game",
    BYE_PRACTICE: "Bye-team practice after last Saturday game",
    COACH: "Multi-team coach overlap avoidance",
    OVERFLOW_PRAC: "Overflow practice fields allowed",
    PRACTICE_ONLY_NIGHTS: "Practice-only nights still allow other leagues' games",
    OPENING_DAY: "Opening Day / special event blocks practices too",
    RAINOUTS: "Rainouts: move practices before games",
    SOLO: "Prefer solo practices (reference only)",
    OPP_ROTATION: "Strict opponent rotation / balance",
    WEEKDAY_TIMES: "Weekday start times",
    PRACTICE_TIMES: "Practice start times",
    PRACTICE_DURATION: "Practice length (minutes)",
    SATURDAY_TIMES: "Saturday start times",
    BEND: "Bend order",
}

# Order matters: longer / more specific phrases first.
_RULE_PATTERNS: List[Tuple[str, Tuple[str, ...]]] = [
    (MAX_ACTIVITIES, ("max activities",)),
    (MAX_ACTIVITIES, ("activities", "week")),
    (SCRIM_BEFORE_PRACTICE, ("scrimmage", "before")),
    (SCRIMMAGES, ("scrimmage",)),
    (GAME_FIELD_ORDER, ("game-field", "overflow")),
    (GAME_FIELD_ORDER, ("game field", "overflow")),
    (GAME_FIELD_ORDER, ("game-field", "order")),
    (PRACTICE_FIELD_ORDER, ("practice-field", "order")),
    (PRACTICE_FIELD_ORDER, ("practice field", "order")),
    (PRACTICE_FIELD_ORDER, ("practice-field", "overflow", "order")),
    (PRACTICE_FIELD_ORDER, ("practice field", "overflow", "order")),
    (PREFERRED_LAST_PRACTICE, ("preferred", "last practice")),
    (PREFERRED_LAST_PRACTICE, ("last practice", "date")),
    (PREFERRED_WINDOW_DAYS, ("preferred", "allowed days")),
    (PREFERRED_WINDOW_DAYS, ("allowed days", "window")),
    (PRACTICE_TIMES, ("practice", "start time")),
    (PRACTICE_DURATION, ("practice", "length")),
    (PRACTICE_DURATION, ("event length",)),
    (SATURDAY_TIMES, ("saturday", "start time")),
    (PRACTICES, ("practice", "per team")),
    (WEEKNIGHT, ("weeknight",)),
    (FIELD_MIN, ("minimum games",)),
    (GAMES, ("games per team",)),
    (FIELD_MIN, ("games per team at",)),
    (BYE_PRACTICE, ("bye",)),
    (SATURDAY, ("saturday",)),
    (LAST_EVENT, ("last event",)),
    (COACH, ("coach",)),
    (OVERFLOW_PRAC, ("overflow practice",)),
    (PRACTICE_ONLY_NIGHTS, ("practice-only",)),
    (PRACTICE_ONLY_NIGHTS, ("practice only night",)),
    (OPENING_DAY, ("opening day",)),
    (OPENING_DAY, ("blocks practices",)),
    (RAINOUTS, ("rainout",)),
    (SOLO, ("solo",)),
    (OPP_ROTATION, ("opponent",)),
    (WEEKDAY_TIMES, ("weekday", "time")),
    (BEND, ("bend",)),
]

# Bend-order lever names -> internal lever ids used by the solver.
LEVER_IDS: Dict[str, str] = {
    "odd-team": "solo_practices_odd_leagues",
    "prefer solo practices": "prefer_solo_practices",
    "solo practices": "prefer_solo_practices",
    "strict opponent rotation": "strict_opponent_rotation",
    "opponent rotation": "strict_opponent_rotation",
    "overflow game fields": "overflow_game_fields",
    "practice window alignment": "practice_window_alignment",
    "overflow practice fields": "overflow_practice_fields",
    "home/away": "ha_alternation_flex",
    "home / away": "ha_alternation_flex",
}
FLEX_LEVERS = (
    "overflow_game_fields",
    "practice_window_alignment",
    "solo_practices_odd_leagues",
    "overflow_practice_fields",
    "ha_alternation_flex",
)
DEFAULT_FLEX_LEVER_ORDER = list(FLEX_LEVERS)

# Which rules the solver / capacity check actually act on (for Notes and About).
ENFORCEMENT: Dict[str, str] = {
    GAMES: "Target enforced (solver aims for Target); Min/Max used by the capacity check (Min decides Impossible, Target decides Tight).",
    PRACTICES: "Target enforced (required in-season practices take priority over extra preseason practices); Min/Max used by the capacity check.",
    SCRIMMAGES: "Counts come from the Scrimmage & Special Games tab; Min/Target/Max here are stored for reference.",
    SCRIM_BEFORE_PRACTICE: "Enforced: Yes places pre-season scrimmages (and non-standing special games) ahead of Stage 3 practices.",
    MAX_ACTIVITIES: "Enforced: caps games + practices per team per ISO week for that league.",
    WEEKNIGHT: "Enforced: both Fixed (one weeknight all season) and Rotate (N of listed nights per week) modes, respecting Counts (Games only vs All activities). Hard when Priority is Must, otherwise a soft penalty.",
    GAME_FIELD_ORDER: "Enforced: ordered game fields per league (fields beyond primary become overflow game fields used only when earlier fields are full; also counted in capacity check and validator).",
    PRACTICE_FIELD_ORDER: "Enforced: sets primary practice fields (Field column) and overflow practice fields (Setting / Min column, or None for no overflow).",
    PREFERRED_LAST_PRACTICE: "Enforced: avoids practices after the cutoff date when solvable (hard if Must, soft/flex penalty otherwise so required practices are never sacrificed).",
    PREFERRED_WINDOW_DAYS: "Enforced: restricts a league to Allowed Nights inside Window Start..Window End (hard if Must, soft/flex penalty otherwise).",
    FIELD_MIN: "Enforced: solver places at least Min games per team at the named field using the fallback order (weeknight at field without costing home leagues games -> Saturday at field -> overflow fallback field), and checked by the capacity check.",
    SATURDAY: "Enforced: when toggled Yes with two leagues and two shared fields, assigns each league its own field per Saturday (hard when Must, soft penalty otherwise). With Window Start / Window End, the first league uses the first field and the second league uses the second field during those inclusive dates.",
    LAST_EVENT: "Enforced as a soft rule (same switch as 'Soft Rule: Last Event Must Be a Game').",
    BYE_PRACTICE: "Enforced: when Yes, encourages (or requires if Must) a Saturday practice slot for any team with a Saturday bye on a game day (solo allowed on Saturday).",
    COACH: "Enforced as a soft rule; No turns off multi-team coach overlap avoidance.",
    OVERFLOW_PRAC: "Enforced: No stops that league from using its overflow practice fields.",
    PRACTICE_ONLY_NIGHTS: "Yes matches current behavior (practice-only blackouts apply only to the listed leagues). No is read but not yet enforced.",
    OPENING_DAY: "Enforced: No lets that league practice (but not play games) during its 'No Other Events' special-event dates; Yes keeps the full block.",
    RAINOUTS: "Enforced: Yes keeps the practice-first rainout preference; No weighs moved games and practices equally.",
    SOLO: "Reference only: the per-field toggle stays on Fields & Rules. Priority and Bend Order feed the bend order.",
    OPP_ROTATION: "Approximated via bend-order weights in Stage 4; Priority and Bend Order control how early opponent balance bends.",
    WEEKDAY_TIMES: "Enforced: replaces that league's weekday game start times.",
    PRACTICE_TIMES: "Enforced: sets that league's weekday practice start times (Saturdays keep Saturday start times).",
    PRACTICE_DURATION: "Enforced: sets that league's practice length in minutes (and game length too when Counts = All activities).",
    SATURDAY_TIMES: "Enforced: replaces that league's Saturday start times.",
    BEND: "Enforced for Stage 3a practice flex levers (exact order) and approximated via ordered weights for Stage 4 soft preferences.",
}


def classify_rule(label: Any) -> Optional[str]:
    s = str(label or "").strip().lower()
    if not s or s == "nan":
        return None
    for key, pats in _RULE_PATTERNS:
        if all(p in s for p in pats):
            return key
    return None


def _blank(v: Any) -> bool:
    if v is None:
        return True
    try:
        import math
        if isinstance(v, float) and math.isnan(v):
            return True
    except Exception:
        pass
    return str(v).strip().lower() in {"", "nan", "none"}


def _text(v: Any) -> str:
    return "" if _blank(v) else str(v).strip()


def _int(v: Any) -> Optional[int]:
    if _blank(v):
        return None
    try:
        return int(round(float(str(v).strip())))
    except (TypeError, ValueError):
        return None


def _yes_no(v: Any) -> Optional[bool]:
    if _blank(v):
        return None
    if isinstance(v, bool):
        return v
    s = str(v).strip().lower()
    if s in {"yes", "y", "true", "1", "on"}:
        return True
    if s in {"no", "n", "false", "0", "off"}:
        return False
    return None


def normalize_priority(v: Any) -> str:
    s = _text(v).lower()
    if not s:
        return ""
    if s.startswith("must") or s in {"hard", "required"}:
        return "Must"
    if s.startswith("strong"):
        return "Strongly prefer"
    if s.startswith("nice") or s.startswith("prefer"):
        return "Nice to have"
    return _text(v)


def normalize_counts(v: Any) -> str:
    s = _text(v).lower()
    if not s:
        return ""
    if "game" in s and "all" not in s and "practice" not in s:
        return "Games only"
    if "practice" in s and "all" not in s and "game" not in s:
        return "Practices only"
    if "all" in s or ("game" in s and "practice" in s):
        return "All activities"
    return _text(v)


def normalize_weeknight_mode(v: Any) -> str:
    s = _text(v).lower()
    if not s:
        return ""
    if s.startswith("fixed"):
        return "fixed"
    if s.startswith("rotat"):
        return "rotate"
    return s


@dataclass
class SoftFlexRule:
    rule: str                      # canonical key
    label: str = ""                # label as written
    league: str = "All"            # division code, comma-separated codes, or "All"
    field_name: str = ""
    setting_min: str = ""          # raw Setting / Min cell
    min_value: Optional[int] = None
    target: Optional[int] = None
    max_value: Optional[int] = None
    mode_toggle: str = ""          # raw Mode / Toggle cell
    allowed_nights: List[int] = field(default_factory=list)
    nights_per_week: Optional[int] = None
    counts: str = ""               # "Games only" | "All activities" | "Practices only" | ""
    priority: str = ""
    bend_order: Optional[int] = None
    notes: str = ""
    row_number: int = 0
    window_start: str = ""         # inclusive ISO date; blank = season start
    window_end: str = ""           # inclusive ISO date; blank = season end

    def __post_init__(self) -> None:
        if self.rule == PREFERRED_LAST_PRACTICE and self.setting_min:
            norm = _window_text(self.setting_min)
            if norm:
                self.setting_min = norm

    @property
    def has_window(self) -> bool:
        return bool(self.window_start or self.window_end)

    def in_window(self, d: Any) -> bool:
        if not self.has_window:
            return True
        if hasattr(d, "date") and callable(d.date):
            d = d.date()
        try:
            if self.window_start and d < _date.fromisoformat(self.window_start):
                return False
            if self.window_end and d > _date.fromisoformat(self.window_end):
                return False
        except (TypeError, ValueError):
            return False
        return True

    @property
    def is_set(self) -> bool:
        """A row counts as set when any input cell (not Priority/Bend Order/Notes) is filled."""
        return bool(
            self.setting_min or self.target is not None or self.max_value is not None
            or self.mode_toggle or self.allowed_nights or self.nights_per_week is not None
            or (self.rule in {FIELD_MIN, PRACTICE_FIELD_ORDER} and self.field_name)
            or (self.rule == PREFERRED_LAST_PRACTICE and self.window_end)
        )

    @property
    def toggle(self) -> Optional[bool]:
        return _yes_no(self.mode_toggle)

    def league_codes(self) -> List[str]:
        lg = str(self.league or "All").strip()
        if not lg or lg.lower() in {"all", "all leagues", "any"}:
            return []
        from .config import _extract_league_code
        out = []
        for tok in re.split(r"[,;/]+", lg):
            tok = tok.strip()
            if tok:
                out.append(_extract_league_code(tok) or tok)
        return out

    def applies_to(self, div_code: str) -> bool:
        codes = self.league_codes()
        if not codes:
            return True
        from .config import _league_matches
        for c in codes:
            if _league_matches(c, div_code) or c.upper() == str(div_code).upper():
                return True
        return False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "rule": self.rule,
            "label": self.label,
            "league": self.league,
            "field_name": self.field_name,
            "setting_min": self.setting_min,
            "min_value": self.min_value,
            "target": self.target,
            "max_value": self.max_value,
            "mode_toggle": self.mode_toggle,
            "allowed_nights": list(self.allowed_nights),
            "nights_per_week": self.nights_per_week,
            "counts": self.counts,
            "priority": self.priority,
            "bend_order": self.bend_order,
            "notes": self.notes,
            "row_number": self.row_number,
            **({"window_start": self.window_start} if self.window_start else {}),
            **({"window_end": self.window_end} if self.window_end else {}),
        }

    @classmethod
    def from_dict(cls, data: Any) -> "SoftFlexRule":
        if isinstance(data, SoftFlexRule):
            return data
        d = dict(data or {})
        return cls(
            rule=str(d.get("rule") or ""),
            label=str(d.get("label") or ""),
            league=str(d.get("league") or "All"),
            field_name=str(d.get("field_name") or ""),
            setting_min=(_window_text(d.get("setting_min")) or str(d.get("setting_min") or "")) if str(d.get("rule") or "") == PREFERRED_LAST_PRACTICE else str(d.get("setting_min") or ""),
            min_value=d.get("min_value"),
            target=d.get("target"),
            max_value=d.get("max_value"),
            mode_toggle=str(d.get("mode_toggle") or ""),
            allowed_nights=[int(x) for x in (d.get("allowed_nights") or [])],
            nights_per_week=d.get("nights_per_week"),
            counts=str(d.get("counts") or ""),
            priority=str(d.get("priority") or ""),
            bend_order=d.get("bend_order"),
            notes=str(d.get("notes") or ""),
            row_number=int(d.get("row_number") or 0),
            window_start=_window_text(d.get("window_start")),
            window_end=_window_text(d.get("window_end")),
        )


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------

def _league_code(raw: Any) -> str:
    s = _text(raw)
    if not s or s.lower() in {"all", "all leagues", "any"}:
        return "All"
    from .config import _extract_league_code
    if "," in s or "/" in s or ";" in s:
        toks = [_extract_league_code(t.strip()) or t.strip() for t in re.split(r"[,;/]+", s) if t.strip()]
        return ", ".join(toks) if toks else "All"
    return _extract_league_code(s) or s


def _window_text(v: Any) -> str:
    if _blank(v):
        return ""
    from .config import parse_optional_date
    try:
        d = parse_optional_date(v)
    except Exception:
        d = None
    return d.isoformat() if d is not None else _text(v)


def parse_soft_flex_rows(rows: Sequence[Sequence[Any]]) -> List[SoftFlexRule]:
    """Parse a grid (list of rows) that contains the Soft and Flex Rules header."""
    from .config import parse_weekdays_list

    header_idx = None
    cols: Dict[str, int] = {}
    for i, row in enumerate(rows):
        low = [_text(c).lower() for c in row]
        if "rule" in low and any(v.startswith("priority") for v in low):
            header_idx = i
            for j, v in enumerate(low):
                if v == "rule":
                    cols["rule"] = j
                elif v.startswith("league"):
                    cols["league"] = j
                elif v.startswith("field"):
                    cols["field"] = j
                elif v.startswith("setting"):
                    cols["setting"] = j
                elif v == "target":
                    cols["target"] = j
                elif v == "max":
                    cols["max"] = j
                elif v.startswith("mode") or v.startswith("toggle"):
                    cols["mode"] = j
                elif v.startswith("allowed nights"):
                    cols["nights"] = j
                elif v.startswith("nights per week") or v in {"n"}:
                    cols["n"] = j
                elif v.startswith("counts") or v.startswith("scope"):
                    cols["counts"] = j
                elif v.startswith("priority"):
                    cols["priority"] = j
                elif v.startswith("bend"):
                    cols["bend"] = j
                elif v.startswith("notes"):
                    cols["notes"] = j
                elif v.startswith("window start"):
                    cols["window_start"] = j
                elif v.startswith("window end"):
                    cols["window_end"] = j
            break
    if header_idx is None:
        return []

    def cell(row: Sequence[Any], key: str) -> Any:
        j = cols.get(key)
        if j is None or j >= len(row):
            return None
        return row[j]

    out: List[SoftFlexRule] = []
    bend_section = False
    for i in range(header_idx + 1, len(rows)):
        row = list(rows[i])
        label = _text(cell(row, "rule"))
        if not label or label.startswith("*"):
            continue
        key = classify_rule(label)
        if label.lower().startswith("bend order") and _int(cell(row, "bend")) is None:
            bend_section = True
            continue
        if key is None and not bend_section:
            continue
        if key == BEND and not _text(cell(row, "league")) and _int(cell(row, "bend")) is None and not _text(cell(row, "setting")):
            bend_section = True
            continue
        if bend_section and key != BEND:
            key = BEND
        setting_raw = cell(row, "setting")
        if key == BEND:
            lever_label = label if classify_rule(label) != BEND else _text(setting_raw)
            out.append(SoftFlexRule(
                rule=BEND,
                label=lever_label or label,
                league=_league_code(cell(row, "league")),
                setting_min=_text(setting_raw) if lever_label != _text(setting_raw) else "",
                priority=normalize_priority(cell(row, "priority")),
                bend_order=_int(cell(row, "bend")),
                notes=_text(cell(row, "notes")),
                row_number=i + 1,
            ))
            continue
        min_val = _int(setting_raw) if key in {GAMES, PRACTICES, SCRIMMAGES, FIELD_MIN, PRACTICE_DURATION} else None
        r = SoftFlexRule(
            rule=key,
            label=label,
            league=_league_code(cell(row, "league")),
            field_name=_text(cell(row, "field")),
            setting_min=_text(setting_raw),
            min_value=min_val,
            target=_int(cell(row, "target")),
            max_value=_int(cell(row, "max")),
            mode_toggle=_text(cell(row, "mode")),
            allowed_nights=parse_weekdays_list(_text(cell(row, "nights"))) if not _blank(cell(row, "nights")) else [],
            nights_per_week=_int(cell(row, "n")),
            counts=normalize_counts(cell(row, "counts")),
            priority=normalize_priority(cell(row, "priority")),
            bend_order=_int(cell(row, "bend")),
            notes=_text(cell(row, "notes")),
            row_number=i + 1,
            window_start=_window_text(cell(row, "window_start")),
            window_end=_window_text(cell(row, "window_end")),
        )
        if key == MAX_ACTIVITIES and r.max_value is None:
            r.max_value = _int(setting_raw)
        out.append(r)
    return out


def parse_soft_flex_sheet(xl: Any) -> List[SoftFlexRule]:
    """Read the optional 'Soft and Flex Rules' sheet from an open pandas ExcelFile."""
    name = next((s for s in xl.sheet_names if s.strip().lower() == SOFT_FLEX_SHEET.lower()), None)
    if name is None:
        return []
    df = xl.parse(name, header=None)
    rows = [list(r) for r in df.itertuples(index=False, name=None)]
    return parse_soft_flex_rows(rows)


# ---------------------------------------------------------------------------
# Lookups
# ---------------------------------------------------------------------------

def _rules(config: Any) -> List[SoftFlexRule]:
    return list(getattr(config, "soft_flex_rules", None) or [])


def find_rule(config: Any, key: str, div_code: Optional[str] = None, set_only: bool = True) -> Optional[SoftFlexRule]:
    """Most specific row for key: a league-specific row beats an All row."""
    best = None
    for r in _rules(config):
        if r.rule != key:
            continue
        if set_only and not r.is_set and key not in {BEND}:
            continue
        if div_code is None:
            if best is None:
                best = r
            continue
        if not r.applies_to(div_code):
            continue
        specific = bool(r.league_codes())
        if best is None or (specific and not best.league_codes()):
            best = r
    return best


def target_range(config: Any, key: str, div_code: str) -> Tuple[Optional[int], Optional[int], Optional[int]]:
    r = find_rule(config, key, div_code)
    if r is None:
        return None, None, None
    return r.min_value, r.target, r.max_value


def max_activities_for(config: Any, div_code: str) -> Optional[int]:
    r = find_rule(config, MAX_ACTIVITIES, div_code)
    if r is None:
        return None
    return r.max_value


def weeknight_rule_for(config: Any, div_code: str) -> Optional[SoftFlexRule]:
    r = find_rule(config, WEEKNIGHT, div_code)
    if r is None or not r.mode_toggle:
        return None
    return r


def place_scrimmages_before_practices(config: Any) -> bool:
    r = find_rule(config, SCRIM_BEFORE_PRACTICE)
    return r is not None and r.toggle is True


def game_field_order_for(config: Any, div_code: str) -> List[str]:
    r = find_rule(config, GAME_FIELD_ORDER, div_code)
    if r is None:
        return []
    raw = r.setting_min or r.field_name
    if not raw:
        return []
    return [tok.strip() for tok in re.split(r"[,;>]+", raw) if tok.strip()]


def field_minimum_rules(config: Any) -> List[SoftFlexRule]:
    return [r for r in _rules(config) if r.rule == FIELD_MIN and r.field_name and (r.min_value or 0) > 0]


def saturday_split_entries(config: Any):
    """Active Saturday split rules together with (league_a, league_b, field_a, field_b, priority)."""
    out = []
    for r in _rules(config):
        if r.rule != SATURDAY:
            continue
        if r.toggle is False:
            continue
        if r.toggle is not True and not r.field_name:
            continue
        lgs = r.league_codes()
        flds = [f.strip() for f in re.split(r"[,;/]+", r.field_name or "") if f.strip()]
        if len(lgs) >= 2 and len(flds) >= 2:
            out.append((r, (lgs[0], lgs[1], flds[0], flds[1], r.priority or "Strongly prefer")))
    return out


def saturday_split_rules(config: Any) -> List[Tuple[str, str, str, str, str]]:
    """Return active Saturday dedicated-field split pairs: (league_a, league_b, field_a, field_b, priority)."""
    return [t for _, t in saturday_split_entries(config)]


def saturday_window_assignments(config: Any, d: Any) -> List[Tuple[str, str, str, str, str]]:
    """Directional assignments in effect on date d. The first league listed takes the first field."""
    if getattr(d, "weekday", None) is None or d.weekday() != 5:
        return []
    out = []
    seen = set()
    for r, t in saturday_split_entries(config):
        if r.has_window and r.in_window(d):
            key = frozenset((t[0], t[1]))
            if key in seen:
                continue
            seen.add(key)
            out.append(t)
    return out


def overflow_practice_allowed(config: Any, div_code: str) -> bool:
    r = find_rule(config, OVERFLOW_PRAC, div_code)
    if r is None or r.toggle is None:
        return True
    return bool(r.toggle)


def practice_field_order_for(config: Any, div_code: str) -> Tuple[Optional[List[str]], Optional[List[str]]]:
    r = find_rule(config, PRACTICE_FIELD_ORDER, div_code)
    if r is None:
        return None, None
    prim: Optional[List[str]] = None
    ov: Optional[List[str]] = None
    if r.field_name:
        prim = [f.strip() for f in re.split(r"[,;]+", r.field_name) if f.strip()]
    if r.setting_min:
        s = r.setting_min.strip()
        if s.lower() in {"none", "off", "-"}:
            ov = []
        else:
            ov = [f.strip() for f in re.split(r"[,;]+", s) if f.strip()]
    return prim, ov


def bye_practice_rule_for(config: Any, div_code: str) -> Optional[SoftFlexRule]:
    r = find_rule(config, BYE_PRACTICE, div_code)
    if r is None or r.toggle is not True:
        return None
    return r


def preferred_last_practice_for(config: Any, div_code: str) -> Optional[Tuple[_date, str]]:
    r = find_rule(config, PREFERRED_LAST_PRACTICE, div_code)
    if r is None:
        return None
    raw = r.window_end or r.setting_min
    if not raw:
        return None
    from .config import parse_optional_date
    d = parse_optional_date(raw)
    if d is None:
        return None
    return d, (r.priority or "Strongly prefer")


def preferred_window_days_rules_for(config: Any, div_code: str) -> List[SoftFlexRule]:
    out: List[SoftFlexRule] = []
    for r in _rules(config):
        if r.rule != PREFERRED_WINDOW_DAYS or not r.is_set:
            continue
        if not r.applies_to(div_code):
            continue
        if r.allowed_nights and (r.window_start or r.window_end):
            out.append(r)
    return out


def opening_day_allows_practices(config: Any, div_code: str) -> bool:
    r = find_rule(config, OPENING_DAY, div_code)
    return r is not None and r.toggle is False


def coach_avoidance_enabled(config: Any) -> bool:
    r = find_rule(config, COACH)
    return not (r is not None and r.toggle is False)


def rainouts_prefer_practices(config: Any) -> bool:
    r = find_rule(config, RAINOUTS)
    return not (r is not None and r.toggle is False)


def bend_order(config: Any) -> List[Tuple[int, str, str]]:
    """Return (order, lever id or label, priority) sorted by bend order."""
    out = []
    for r in _rules(config):
        if r.rule != BEND or r.bend_order is None:
            continue
        lab = r.label.lower()
        lever = next((lid for phrase, lid in LEVER_IDS.items() if phrase in lab), r.label)
        out.append((int(r.bend_order), lever, r.priority))
    return sorted(out, key=lambda x: x[0])


def flex_lever_order(config: Any) -> List[str]:
    """Order of the existing solver flex levers. Default order unless bend rows reorder them."""
    bo = bend_order(config)
    if not bo:
        return list(DEFAULT_FLEX_LEVER_ORDER)
    ranked = [lid for _, lid, _ in bo if lid in FLEX_LEVERS]
    seen: List[str] = []
    for lid in ranked:
        if lid not in seen:
            seen.append(lid)
    for lid in DEFAULT_FLEX_LEVER_ORDER:
        if lid not in seen:
            seen.append(lid)
    return seen


def stage4_soft_weights(config: Any) -> Dict[str, int]:
    """
    Weighted approximation of bend order for Stage 4 soft objectives.
    Returns default weights when no bend_order rows are present (100% backward compatible).
    Earlier-bending items get lower weights so the solver yields them first.
    """
    defaults = {
        "prefer_solo": 8,
        "pair_used": 100,
        "third_excess": 50,
        "overflow_game": 30,
        "overflow_prac": 10,
        "ha_alt": 1000,
        "last_event": 400,
        "coach": 250,
    }
    bo = bend_order(config)
    if not bo:
        return defaults
    # Rank map: smaller rank = bends FIRST = smaller penalty weight.
    rank = {lid: idx for idx, (_, lid, _) in enumerate(bo)}
    out = dict(defaults)
    solo_r = rank.get("prefer_solo_practices")
    opp_r = rank.get("strict_opponent_rotation")
    if solo_r is not None and solo_r <= 1:
        out["prefer_solo"] = 4 if solo_r == 0 else 6
    if opp_r is not None and opp_r <= 1:
        # Still reward opponent diversity, but below overflow/last-event/coach/HA
        out["pair_used"] = 18 if opp_r == 1 else 10
        out["third_excess"] = 9 if opp_r == 1 else 5
    return out


# ---------------------------------------------------------------------------
# Apply to a loaded SeasonConfig
# ---------------------------------------------------------------------------

def _parse_times(raw: str) -> List[str]:
    from .config import format_time_str
    out = []
    for tok in str(raw or "").replace(";", ",").split(","):
        tok = tok.strip()
        if tok:
            try:
                out.append(format_time_str(tok))
            except Exception:
                out.append(tok)
    return out


def apply_soft_flex_rules(config: Any) -> Any:
    """Apply the settings that map onto existing config fields. No-op when no rows are set."""
    rules = _rules(config)
    if not rules:
        return config
    from .config import FieldRule, merge_field_rules, parse_overflow_field_spec

    for div in config.divisions:
        g = find_rule(config, GAMES, div.code)
        if g is not None and g.target is not None:
            div.target_games = int(g.target)
        p = find_rule(config, PRACTICES, div.code)
        if p is not None and p.target is not None:
            div.target_inseason_practices = int(p.target)
        wt = find_rule(config, WEEKDAY_TIMES, div.code)
        if wt is not None and wt.setting_min:
            times = _parse_times(wt.setting_min)
            if times:
                old = set(div.weekday_game_times)
                div.weekday_game_times = times
                div.early_times = [t for t in div.early_times if t not in old] + [times[0]]
                div.late_times = [t for t in div.late_times if t not in old] + ([times[-1]] if len(times) > 1 else [])
        pt = find_rule(config, PRACTICE_TIMES, div.code)
        if pt is not None and pt.setting_min:
            ptimes = _parse_times(pt.setting_min)
            if ptimes:
                div.practice_times = ptimes
        pdur = find_rule(config, PRACTICE_DURATION, div.code)
        if pdur is not None:
            val = pdur.min_value if pdur.min_value is not None else (pdur.target if pdur.target is not None else _int(pdur.setting_min))
            if val is not None and val > 0:
                div.practice_duration_min = int(val)
                if pdur.counts == "All activities":
                    div.game_duration_min = int(val)
        st = find_rule(config, SATURDAY_TIMES, div.code)
        if st is not None and st.setting_min:
            stimes = _parse_times(st.setting_min)
            if stimes:
                old_w = set(div.weekend_game_times)
                div.weekend_game_times = stimes
                if stimes[0] not in div.early_times:
                    div.early_times = [t for t in div.early_times if t not in old_w] + [stimes[0]]
        gfo = game_field_order_for(config, div.code)
        if gfo:
            existing_primary = {f.lower(): f for f in div.game_fields}
            existing_ov = {parse_overflow_field_spec(s)[0].lower() for s in div.overflow_game_fields}
            new_primary = [existing_primary[f.lower()] for f in gfo if f.lower() in existing_primary]
            for f in div.game_fields:
                if f not in new_primary:
                    new_primary.append(f)
            if new_primary:
                div.game_fields = new_primary
            for f in gfo:
                if f.lower() not in existing_primary and f.lower() not in existing_ov:
                    div.overflow_game_fields.append(f)
                    existing_ov.add(f.lower())
        p_prim, p_ov = practice_field_order_for(config, div.code)
        if p_prim is not None:
            div.practice_fields = list(p_prim)
        if p_ov is not None:
            div.overflow_practice_fields = list(p_ov)

    le = find_rule(config, LAST_EVENT)
    if le is not None and le.toggle is not None:
        config.flex.soft_last_event_is_game = bool(le.toggle)

    config.field_rules = merge_field_rules(config.field_rules, config.divisions)
    return config


def validate_soft_flex_rules(config: Any) -> List[str]:
    errors: List[str] = []
    codes = {d.code.upper() for d in getattr(config, "divisions", []) or []}
    for r in _rules(config):
        where = f"Soft and Flex Rules row {r.row_number} ({r.label or r.rule})"
        for lg in r.league_codes():
            if lg.lower() not in {"", "all", "all leagues", "any", "tb"} and codes and lg.upper() not in codes:
                errors.append(f"{where}: unknown league {lg!r}.")
        if r.priority and r.priority not in PRIORITIES:
            errors.append(f"{where}: Priority must be one of {', '.join(PRIORITIES)} (got {r.priority!r}).")
        if r.counts and r.counts not in COUNTS_OPTIONS:
            errors.append(f"{where}: Counts must be one of {', '.join(COUNTS_OPTIONS)} (got {r.counts!r}).")
        if r.rule in {GAMES, PRACTICES, SCRIMMAGES}:
            vals = [v for v in (r.min_value, r.target, r.max_value) if v is not None]
            if any(v < 0 for v in vals):
                errors.append(f"{where}: counts cannot be negative.")
            if r.min_value is not None and r.target is not None and r.min_value > r.target:
                errors.append(f"{where}: Min ({r.min_value}) is above Target ({r.target}).")
            if r.target is not None and r.max_value is not None and r.target > r.max_value:
                errors.append(f"{where}: Target ({r.target}) is above Max ({r.max_value}).")
        if r.rule == MAX_ACTIVITIES and r.max_value is not None and r.max_value < 1:
            errors.append(f"{where}: Max activities per week must be at least 1.")
        if r.rule == PRACTICE_DURATION and r.is_set:
            val = r.min_value if r.min_value is not None else r.target
            if val is None or val <= 0:
                errors.append(f"{where}: Practice length must be a positive number of minutes.")
        if r.rule == WEEKNIGHT and r.mode_toggle:
            mode = normalize_weeknight_mode(r.mode_toggle)
            if mode not in {"fixed", "rotate"}:
                errors.append(
                    f"{where}: Mode must be '{WEEKNIGHT_MODES[0]}' or '{WEEKNIGHT_MODES[1]}' (got {r.mode_toggle!r})."
                )
            if mode == "rotate":
                if not r.allowed_nights:
                    errors.append(f"{where}: Rotate mode needs an Allowed Nights list.")
                if r.nights_per_week is None or r.nights_per_week < 1:
                    errors.append(f"{where}: Rotate mode needs Nights per Week (N) of at least 1.")
                elif r.allowed_nights and r.nights_per_week > len(r.allowed_nights):
                    errors.append(f"{where}: N ({r.nights_per_week}) is more than the number of allowed nights.")
            elif mode == "fixed":
                if not r.allowed_nights:
                    errors.append(f"{where}: Fixed mode needs an Allowed Nights list (e.g. Tue, Thu).")
        if r.rule == FIELD_MIN and r.is_set and not r.field_name:
            errors.append(f"{where}: a Field is required.")
        if r.has_window:
            parsed = []
            for name, val in (("Window Start", r.window_start), ("Window End", r.window_end)):
                if not val:
                    parsed.append(None)
                    continue
                try:
                    parsed.append(_date.fromisoformat(val))
                except ValueError:
                    parsed.append(None)
                    errors.append(f"{where}: {name} must be a date, for example 2027-03-27 (got {val!r}).")
            if parsed[0] and parsed[1] and parsed[0] > parsed[1]:
                errors.append(f"{where}: Window Start ({r.window_start}) is after Window End ({r.window_end}).")
            if r.rule not in {SATURDAY, PREFERRED_LAST_PRACTICE, PREFERRED_WINDOW_DAYS}:
                errors.append(f"{where}: Window Start / Window End apply to Saturday arrangement or date-window flex rules only.")
    windowed = [(r, t) for r, t in saturday_split_entries(config) if r.has_window]
    for i, (r1, t1) in enumerate(windowed):
        for r2, t2 in windowed[i + 1:]:
            if frozenset(t1[:2]) != frozenset(t2[:2]):
                continue
            lo = max(r1.window_start or "0001-01-01", r2.window_start or "0001-01-01")
            hi = min(r1.window_end or "9999-12-31", r2.window_end or "9999-12-31")
            if lo <= hi:
                errors.append(
                    f"Soft and Flex Rules rows {r1.row_number} and {r2.row_number}: "
                    f"Saturday date windows for {t1[0]}, {t1[1]} overlap."
                )
    return errors


# ---------------------------------------------------------------------------
# Workbook writing (used for structured exports and the template builder)
# ---------------------------------------------------------------------------

def rule_to_row(r: SoftFlexRule) -> List[Any]:
    from .config import format_weekdays_list
    setting: Any = r.setting_min
    if r.min_value is not None and r.rule in {GAMES, PRACTICES, SCRIMMAGES, FIELD_MIN, PRACTICE_DURATION}:
        setting = r.min_value
    return [
        r.label or RULE_LABELS.get(r.rule, r.rule),
        r.league or "All",
        r.field_name,
        setting,
        r.target if r.target is not None else "",
        r.max_value if r.max_value is not None else "",
        r.mode_toggle,
        format_weekdays_list(r.allowed_nights) if r.allowed_nights else "",
        r.nights_per_week if r.nights_per_week is not None else "",
        r.counts,
        r.priority,
        r.bend_order if r.bend_order is not None else "",
        r.notes,
        r.window_start,
        r.window_end,
    ]


def write_soft_flex_sheet(wb: Any, rules: Sequence[SoftFlexRule], title_note: str = "") -> Any:
    """Create (or replace) the Soft and Flex Rules sheet in an openpyxl workbook."""
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.worksheet.datavalidation import DataValidation

    if SOFT_FLEX_SHEET in wb.sheetnames:
        del wb[SOFT_FLEX_SHEET]
    ws = wb.create_sheet(SOFT_FLEX_SHEET)
    ws.append(["SOFT AND FLEX RULES"])
    ws["A1"].font = Font(bold=True, size=14, color="ED2D3A")
    ws.append([title_note or (
        "One rule per row. Yellow cells are inputs. Leave a row's input cells blank to keep the scheduler's current behavior. "
        "Counts: Games only / All activities / Practices only. Priority: Must / Strongly prefer / Nice to have. Bend Order: 1 = first thing the solver gives up. "
        "Saturday windows: first league on the first field, second league on the second field; dates are inclusive."
    )])
    ws["A2"].alignment = Alignment(wrap_text=True, vertical="top")
    ws.append([])
    ws.append(list(SOFT_FLEX_HEADERS))
    header_fill = PatternFill(start_color="ED2D3A", end_color="ED2D3A", fill_type="solid")
    for c in ws[4]:
        c.fill = header_fill
        c.font = Font(bold=True, color="FFFFFF")
        c.alignment = Alignment(wrap_text=True, vertical="center")
    input_fill = PatternFill(start_color="FFF2CC", end_color="FFF2CC", fill_type="solid")
    bend_started = False
    for r in rules:
        if r.rule == BEND and not bend_started:
            bend_started = True
            ws.append(["BEND ORDER (1 = first to bend)"])
            ws.cell(ws.max_row, 1).font = Font(bold=True, color="ED2D3A")
        ws.append(rule_to_row(r))
        for col in list(range(2, 13)) + [14, 15]:
            ws.cell(ws.max_row, col).fill = input_fill
        ws.cell(ws.max_row, 13).alignment = Alignment(wrap_text=True, vertical="top")
    last = max(ws.max_row + 20, 100)
    dv_mode = DataValidation(
        type="list",
        formula1='"Yes,No,Fixed one weeknight per team all season,Rotate N of listed nights per team per week"',
        allow_blank=True,
    )
    dv_counts = DataValidation(type="list", formula1='"Games only,All activities,Practices only"', allow_blank=True)
    dv_pri = DataValidation(type="list", formula1='"Must,Strongly prefer,Nice to have"', allow_blank=True)
    ws.add_data_validation(dv_mode)
    ws.add_data_validation(dv_counts)
    ws.add_data_validation(dv_pri)
    dv_mode.add(f"G5:G{last}")
    dv_counts.add(f"J5:J{last}")
    dv_pri.add(f"K5:K{last}")
    widths = [46, 14, 16, 24, 9, 9, 32, 18, 12, 16, 16, 11, 90, 14, 14]
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[chr(64 + i)].width = w
    ws.freeze_panes = "B5"
    return ws
