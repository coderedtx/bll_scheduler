"""League-agnostic Holidays & Blackout Dates tracker and seasonal holiday suggestions.

Provides structured, toggleable holiday/blackout ranges (Active on/off, Category,
Start/End Date, Scope, optional Division scoping) with full backward compatibility
for single-day BlackoutRule entries and legacy Spring Break date ranges.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

HOLIDAY_CATEGORIES: Tuple[str, ...] = (
    "School Break",
    "Jewish Holiday",
    "Civic / Federal",
    "League / Custom",
)

HOLIDAY_SCOPES: Tuple[str, ...] = (
    "All Events",
    "Games Only",
    "Practices Only",
)

_SCOPE_TO_KIND: Dict[str, str] = {
    "all events": "full",
    "full": "full",
    "no events": "full",
    "games only": "games_blocked",
    "no games": "games_blocked",
    "games_blocked": "games_blocked",
    "practices only": "practices_blocked",
    "no practices": "practices_blocked",
    "practices_blocked": "practices_blocked",
}

_KIND_TO_SCOPE: Dict[str, str] = {
    "full": "All Events",
    "games_blocked": "Games Only",
    "practices_blocked": "Practices Only",
}


def normalize_holiday_scope(raw: Any) -> str:
    """Normalize a scope/kind label to one of HOLIDAY_SCOPES."""
    key = str(raw or "").strip().lower()
    kind = _SCOPE_TO_KIND.get(key, "full")
    return _KIND_TO_SCOPE[kind]


def scope_to_blackout_kind(scope: Any) -> str:
    """Map a user-facing Scope string to a BlackoutRule.kind value."""
    key = str(scope or "").strip().lower()
    return _SCOPE_TO_KIND.get(key, "full")


def blackout_kind_to_scope(kind: Any) -> str:
    """Map a BlackoutRule.kind value to a user-facing Scope string."""
    key = str(kind or "").strip().lower()
    return _KIND_TO_SCOPE.get(key, "All Events")


def normalize_holiday_category(raw: Any) -> str:
    """Normalize a category string to one of HOLIDAY_CATEGORIES."""
    s = str(raw or "").strip()
    low = s.lower()
    for cat in HOLIDAY_CATEGORIES:
        if low == cat.lower():
            return cat
    if any(k in low for k in ("jewish", "passover", "rosh", "yom kippur", "hanukkah", "chanukah", "sukkot")):
        return "Jewish Holiday"
    if any(k in low for k in ("school", "spring break", "winter break", "fall break", "thanksgiving")):
        return "School Break"
    if any(k in low for k in ("civic", "federal", "memorial", "labor", "mlk", "martin luther", "president", "veteran", "independence", "easter", "good friday", "new year")):
        return "Civic / Federal"
    return "League / Custom"


def infer_holiday_category(name: str) -> str:
    """Infer a reasonable default category from a holiday/blackout description."""
    return normalize_holiday_category(name)


def _parse_iso_date(val: Any, field_name: str) -> date:
    if isinstance(val, date) and not hasattr(val, "hour"):
        return val
    if hasattr(val, "date") and callable(val.date):
        return val.date()
    s = str(val or "").strip()
    if not s:
        raise ValueError(f"Missing required date for {field_name}")
    s = s.split("T")[0].split(" ")[0]
    return date.fromisoformat(s)


def _parse_bool_flag(val: Any, default: bool = True) -> bool:
    if val is None:
        return default
    if isinstance(val, bool):
        return val
    if isinstance(val, (int, float)):
        return bool(val)
    s = str(val).strip().lower()
    if s in {"1", "true", "yes", "y", "on", "active"}:
        return True
    if s in {"0", "false", "no", "n", "off", "inactive"}:
        return False
    return default


@dataclass
class HolidayBlackout:
    """A toggleable holiday or multi-day blackout range."""

    name: str
    start_date: date
    end_date: Optional[date] = None
    category: str = "League / Custom"
    scope: str = "All Events"
    active: bool = True
    leagues: List[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.name = str(self.name or "").strip() or "Blackout"
        self.start_date = _parse_iso_date(self.start_date, "holiday.start_date")
        if self.end_date is None:
            self.end_date = self.start_date
        else:
            self.end_date = _parse_iso_date(self.end_date, "holiday.end_date")
        self.category = normalize_holiday_category(self.category)
        self.scope = normalize_holiday_scope(self.scope)
        self.active = _parse_bool_flag(self.active, True)
        self.leagues = [
            str(x).strip() for x in (self.leagues or [])
            if str(x).strip() and str(x).strip().lower() not in {"all", "none", "nan"}
        ]

    @property
    def kind(self) -> str:
        return scope_to_blackout_kind(self.scope)

    def iter_dates(self) -> List[date]:
        if self.end_date is None or self.end_date < self.start_date:
            return []
        days = (self.end_date - self.start_date).days + 1
        return [self.start_date + timedelta(days=i) for i in range(days)]

    def applies_to(self, division_code: str) -> bool:
        if not self.leagues:
            return True
        return division_code in self.leagues

    def blocks(self, d: date, event_type: str, division_code: str) -> bool:
        if not self.active:
            return False
        if self.end_date is None or not (self.start_date <= d <= self.end_date):
            return False
        if not self.applies_to(division_code):
            return False
        et = str(event_type).strip().lower()
        k = self.kind
        if k == "full":
            return True
        if k == "games_blocked":
            return et == "game"
        if k == "practices_blocked":
            return et == "practice"
        return True

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "start_date": self.start_date.isoformat(),
            "end_date": (self.end_date or self.start_date).isoformat(),
            "category": self.category,
            "scope": self.scope,
            "active": bool(self.active),
            "leagues": list(self.leagues),
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "HolidayBlackout":
        start = _parse_iso_date(data.get("start_date") or data.get("date"), "holiday.start_date")
        end_raw = data.get("end_date")
        end = _parse_iso_date(end_raw, "holiday.end_date") if end_raw else start
        name = str(data.get("name") or data.get("description") or "Blackout").strip()
        cat_raw = data.get("category")
        category = normalize_holiday_category(cat_raw) if cat_raw else infer_holiday_category(name)
        scope_raw = data.get("scope") or data.get("kind") or "All Events"
        return cls(
            name=name,
            start_date=start,
            end_date=end,
            category=category,
            scope=normalize_holiday_scope(scope_raw),
            active=_parse_bool_flag(data.get("active"), True),
            leagues=[str(x).strip() for x in (data.get("leagues") or []) if str(x).strip()],
        )


def expand_holidays_to_blackout_rules(holidays: Sequence[HolidayBlackout]) -> List[Any]:
    """Expand active HolidayBlackout entries into deduplicated BlackoutRule objects."""
    from .config import BlackoutRule

    rules: List[BlackoutRule] = []
    seen = set()
    for h in holidays:
        if not h.active:
            continue
        k = h.kind
        lgs = tuple(h.leagues)
        for d in h.iter_dates():
            key = (d, k, lgs, h.name)
            if key in seen:
                continue
            seen.add(key)
            rules.append(
                BlackoutRule(
                    date=d,
                    description=h.name,
                    kind=k,
                    leagues=list(h.leagues),
                )
            )
    rules.sort(key=lambda r: (r.date, r.description, r.kind))
    return rules


def blackout_rules_to_holidays(
    blackouts: Sequence[Any],
    spring_break_start: Optional[date] = None,
    spring_break_end: Optional[date] = None,
) -> List[HolidayBlackout]:
    """Convert legacy BlackoutRule rows (+ optional Spring Break range) into HolidayBlackout entries.

    Contiguous single-day rules sharing the same description, kind, and divisions
    are merged cleanly into a single multi-day HolidayBlackout row.
    """
    entries: List[HolidayBlackout] = []
    sorted_bos = sorted(
        blackouts or [],
        key=lambda b: (
            (b.description or "").strip().lower(),
            (b.kind or "full").strip().lower(),
            tuple(b.leagues or []),
            b.date,
        ),
    )

    for b in sorted_bos:
        desc = (b.description or "").strip() or "Blackout"
        scope = blackout_kind_to_scope(b.kind)
        lgs = list(b.leagues or [])
        if (
            entries
            and entries[-1].name.lower() == desc.lower()
            and entries[-1].scope == scope
            and entries[-1].leagues == lgs
            and entries[-1].end_date is not None
            and b.date <= entries[-1].end_date + timedelta(days=1)
        ):
            if b.date > entries[-1].end_date:
                entries[-1].end_date = b.date
        else:
            entries.append(
                HolidayBlackout(
                    name=desc,
                    start_date=b.date,
                    end_date=b.date,
                    category=infer_holiday_category(desc),
                    scope=scope,
                    active=True,
                    leagues=lgs,
                )
            )

    if spring_break_start and spring_break_end and spring_break_start <= spring_break_end:
        already_has_sb = any(
            ("spring break" in e.name.lower() and not any(t in e.name.lower() for t in ("post-spring break", "pre-spring break", "post spring break", "pre spring break", "after spring break", "before spring break")))
            or (e.start_date <= spring_break_start and (e.end_date or e.start_date) >= spring_break_end)
            for e in entries
        )
        if not already_has_sb:
            entries.append(
                HolidayBlackout(
                    name="Spring Break",
                    start_date=spring_break_start,
                    end_date=spring_break_end,
                    category="School Break",
                    scope="All Events",
                    active=True,
                    leagues=[],
                )
            )

    entries.sort(key=lambda h: (h.start_date, h.end_date or h.start_date, h.name.lower()))
    return entries


def _nth_weekday_of_month(year: int, month: int, weekday: int, n: int) -> date:
    first = date(year, month, 1)
    offset = (weekday - first.weekday()) % 7
    return first + timedelta(days=offset + 7 * (n - 1))


def _last_weekday_of_month(year: int, month: int, weekday: int) -> date:
    nxt = date(year + 1, 1, 1) if month == 12 else date(year, month + 1, 1)
    last = nxt - timedelta(days=1)
    offset = (last.weekday() - weekday) % 7
    return last - timedelta(days=offset)


def _easter_sunday(year: int) -> date:
    """Anonymous Gregorian algorithm (Meeus/Jones/Butcher) for Easter Sunday."""
    a = year % 19
    b = year // 100
    c = year % 100
    d = b // 4
    e = b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i = c // 4
    k = c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month = (h + l - 7 * m + 114) // 31
    day = ((h + l - 7 * m + 114) % 31) + 1
    return date(year, month, day)


# Accurate Jewish holiday dates (Erev through full observance days) for 2024-2032.
_JEWISH_HOLIDAYS_BY_YEAR: Dict[int, List[Tuple[str, Tuple[int, int], Tuple[int, int]]]] = {
    2024: [("Passover (1st-2nd Nights)", (4, 22), (4, 24)), ("Rosh Hashanah", (10, 2), (10, 4)), ("Yom Kippur", (10, 11), (10, 12))],
    2025: [("Passover (1st-2nd Nights)", (4, 12), (4, 14)), ("Rosh Hashanah", (9, 22), (9, 24)), ("Yom Kippur", (10, 1), (10, 2))],
    2026: [("Passover (1st-2nd Nights)", (4, 1), (4, 3)), ("Rosh Hashanah", (9, 11), (9, 13)), ("Yom Kippur", (9, 20), (9, 21))],
    2027: [("Passover (1st-2nd Nights)", (4, 21), (4, 23)), ("Rosh Hashanah", (10, 1), (10, 3)), ("Yom Kippur", (10, 10), (10, 11))],
    2028: [("Passover (1st-2nd Nights)", (4, 10), (4, 12)), ("Rosh Hashanah", (9, 20), (9, 22)), ("Yom Kippur", (9, 29), (9, 30))],
    2029: [("Passover (1st-2nd Nights)", (3, 30), (4, 1)), ("Rosh Hashanah", (9, 9), (9, 11)), ("Yom Kippur", (9, 18), (9, 19))],
    2030: [("Passover (1st-2nd Nights)", (4, 17), (4, 19)), ("Rosh Hashanah", (9, 27), (9, 29)), ("Yom Kippur", (10, 6), (10, 7))],
    2031: [("Passover (1st-2nd Nights)", (4, 7), (4, 9)), ("Rosh Hashanah", (9, 17), (9, 19)), ("Yom Kippur", (9, 26), (9, 27))],
    2032: [("Passover (1st-2nd Nights)", (3, 26), (3, 28)), ("Rosh Hashanah", (9, 5), (9, 7)), ("Yom Kippur", (9, 14), (9, 15))],
}


def _candidates_for_year(year: int) -> List[HolidayBlackout]:
    """Build standard school, Jewish, and civic/federal holiday candidates for a calendar year."""
    out: List[HolidayBlackout] = []

    mlk = _nth_weekday_of_month(year, 1, 0, 3)
    out.append(HolidayBlackout("MLK Day", mlk, mlk, "Civic / Federal", "All Events", True))

    pres = _nth_weekday_of_month(year, 2, 0, 3)
    out.append(HolidayBlackout("Presidents Day", pres, pres, "Civic / Federal", "All Events", True))

    sb_mon = _nth_weekday_of_month(year, 3, 0, 2)
    out.append(HolidayBlackout("Spring Break", sb_mon, sb_mon + timedelta(days=4), "School Break", "All Events", True))

    easter = _easter_sunday(year)
    out.append(
        HolidayBlackout(
            "Good Friday / Easter Weekend",
            easter - timedelta(days=2),
            easter,
            "Civic / Federal",
            "All Events",
            True,
        )
    )

    memorial = _last_weekday_of_month(year, 5, 0)
    out.append(HolidayBlackout("Memorial Day", memorial, memorial, "Civic / Federal", "All Events", True))

    july4 = date(year, 7, 4)
    out.append(HolidayBlackout("Independence Day", july4, july4, "Civic / Federal", "All Events", True))

    labor = _nth_weekday_of_month(year, 9, 0, 1)
    out.append(HolidayBlackout("Labor Day", labor, labor, "Civic / Federal", "All Events", True))

    veterans = date(year, 11, 11)
    out.append(HolidayBlackout("Veterans Day", veterans, veterans, "Civic / Federal", "All Events", True))

    thanksgiving = _nth_weekday_of_month(year, 11, 3, 4)
    out.append(
        HolidayBlackout(
            "Thanksgiving Break",
            thanksgiving - timedelta(days=1),
            thanksgiving + timedelta(days=1),
            "School Break",
            "All Events",
            True,
        )
    )

    for name, (sm, sd), (em, ed) in _JEWISH_HOLIDAYS_BY_YEAR.get(year, []):
        out.append(
            HolidayBlackout(
                name=name,
                start_date=date(year, sm, sd),
                end_date=date(year, em, ed),
                category="Jewish Holiday",
                scope="All Events",
                active=True,
            )
        )

    out.sort(key=lambda h: (h.start_date, h.end_date or h.start_date, h.name.lower()))
    return out


def _ranges_overlap(a_start: date, a_end: date, b_start: date, b_end: date) -> bool:
    return a_start <= b_end and b_start <= a_end


def _norm_key(name: str) -> str:
    low = name.lower()
    for token in (
        "spring break", "passover", "rosh hashanah", "yom kippur", "easter",
        "good friday", "memorial day", "labor day", "thanksgiving", "mlk",
        "presidents day", "veterans day", "independence day",
    ):
        if token in low:
            return token
    return low.strip()


def suggest_holidays_for_season(
    season_start: date,
    season_end: date,
    existing: Optional[Iterable[HolidayBlackout]] = None,
) -> List[HolidayBlackout]:
    """Return suggested seasonal holidays overlapping [season_start, season_end] not already in existing.

    Existing rows are never overwritten or modified.
    """
    if season_end < season_start:
        return []

    existing_list = list(existing or [])
    existing_keys = {(_norm_key(e.name), e.start_date.year) for e in existing_list}

    suggestions: List[HolidayBlackout] = []
    for yr in range(season_start.year, season_end.year + 1):
        for cand in _candidates_for_year(yr):
            c_end = cand.end_date or cand.start_date
            if not _ranges_overlap(cand.start_date, c_end, season_start, season_end):
                continue
            key = (_norm_key(cand.name), cand.start_date.year)
            if key in existing_keys:
                continue
            if any(
                e.start_date == cand.start_date and (e.end_date or e.start_date) == c_end
                for e in existing_list
            ):
                continue
            suggestions.append(cand)
            existing_keys.add(key)

    suggestions.sort(key=lambda h: (h.start_date, h.end_date or h.start_date, h.name.lower()))
    return suggestions
