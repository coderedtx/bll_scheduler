"""Configuration-driven field utilization and league constraint analysis.

Method
------
For every field and date, collect the game and practice slots of all leagues
allowed to use that field, using the same slot builders as the solver. Those
builders honor division dates, allowed weekdays, date-window rules, blackouts,
holidays, Spring Break, and special no-event dates. Configured scrimmage,
special-event, and dedicated exhibition-day windows add their own slots.
Monday-Friday are weeknights; Saturday and Sunday are separate.

Overlapping grids are not added together. On each field and day, available
capacity is the largest number of candidate slots that can occur together
without physical overlap and while respecting game-to-game spacing. Thus a
game grid and a practice grid on the same time range describe one shared
resource. Adjacent slots (one ends when the next starts) are compatible.

Backup (overflow and named-field) slots are included only on the field/day
where the active schedule actually uses that league's backup permission.
Unused backup capacity therefore does not dilute utilization.

Usage counts physical events: Game, Practice, Scrimmage, and Exhibition.
Open Time Slots do not count. Teams sharing a practice occupy one field slot.
Totals and percentages are weighted: sum(used) / sum(available).
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from functools import lru_cache
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

import pandas as pd

from .config import (
    SeasonConfig,
    format_weekdays_list,
    get_min_game_spacing_minutes,
    parse_optional_date,
    parse_overflow_field_spec,
    time_to_minutes,
    valid_max_touches,
)

ACTIVE_TYPES = ("Game", "Practice", "Scrimmage", "Exhibition")
GAME_TYPES = ("Game", "Scrimmage", "Exhibition")

METHOD_TEXT = (
    "Available slots come from the configured game and practice time grids of every league "
    "allowed on each field, across that league's season dates and its scrimmage and special-event "
    "windows. Blackouts, holidays, Spring Break, no-event dates, and disallowed days are excluded. "
    "When time grids overlap, each field and day counts only the largest number of slots that can "
    "be used without overlapping and while honoring game spacing. Backup overflow fields count on "
    "days the active schedule uses that backup permission. Used slots are scheduled games, practices, "
    "scrimmages, and exhibitions; a shared practice uses one slot, and open time slots are not counted. "
    "Weeknights are Monday through Friday."
)


@dataclass(frozen=True)
class Slot:
    date: date
    field: str
    start: int
    duration: int
    league: str
    kind: str
    backup: bool = False

    @property
    def end(self) -> int:
        return self.start + self.duration


@dataclass
class Usage:
    used: int = 0
    available: int = 0
    remaining: int = 0

    @property
    def pct(self) -> Optional[float]:
        return (100.0 * self.used / self.available) if self.available else None

    def add(self, other: "Usage") -> None:
        self.used += other.used
        self.available += other.available
        self.remaining += other.remaining

    def ratio(self) -> str:
        return f"{self.used} / {self.available}" if self.available or self.used else "—"

    def label(self, with_pct: bool = True) -> str:
        if not self.available:
            return f"{self.used} / 0" if self.used else "—"
        return f"{self.used} / {self.available} ({format_pct(self.pct)})" if with_pct else self.ratio()


@dataclass
class Utilization:
    fields: List[str] = field(default_factory=list)
    daily: Dict[Tuple[str, date], Usage] = field(default_factory=dict)
    candidates: Dict[Tuple[str, date], List[Slot]] = field(default_factory=dict)
    events: List[Slot] = field(default_factory=list)
    team_events: List[Dict[str, Any]] = field(default_factory=list)
    outside_events: int = 0
    skipped_events: int = 0
    overlap_events: int = 0

    def get(self, fld: Optional[str] = None, period: Optional[str] = None,
            group: Optional[str] = None, group_value: Optional[str] = None) -> Usage:
        out = Usage()
        key = _fkey(fld) if fld is not None else None
        for (fk, d), u in self.daily.items():
            if key is not None and fk != key:
                continue
            if period and period != "All" and day_group(d) != period:
                continue
            if group and period_key(d, group) != group_value:
                continue
            out.add(u)
        return out


def format_pct(value: Optional[float]) -> str:
    if value is None:
        return "—"
    # Avoid displaying a value just below 100% as fully used.
    if 99.5 <= value < 100:
        return f"{value:.1f}%" if value < 99.95 else "99.9%"
    return f"{value:.0f}%"


def day_group(d: date) -> str:
    if d.weekday() == 5:
        return "Saturdays"
    if d.weekday() == 6:
        return "Sundays"
    return "Weeknights"


def week_start(d: date) -> date:
    return d - timedelta(days=d.weekday())


def period_key(d: date, group: str) -> str:
    if group == "Month":
        return d.strftime("%Y-%m")
    if group == "Week":
        return week_start(d).isoformat()
    return "All"


def _text(v: Any) -> str:
    if v is None:
        return ""
    try:
        if pd.isna(v):
            return ""
    except (TypeError, ValueError):
        pass
    return str(v).strip()


def _fkey(v: Any) -> str:
    return _text(v).casefold()


def _date(v: Any) -> Optional[date]:
    if not _text(v):
        return None
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    try:
        return parse_optional_date(v)
    except (TypeError, ValueError):
        return None


def _minutes(v: Any) -> int:
    if isinstance(v, datetime):
        return v.hour * 60 + v.minute
    if isinstance(v, time):
        return v.hour * 60 + v.minute
    return time_to_minutes(v)


def overlap(a: Slot, b: Slot) -> bool:
    return a.start < b.end and b.start < a.end


class _Conflicts:
    def __init__(self, config: SeasonConfig):
        self.matrix = getattr(config, "game_spacing_minutes", None)
        self.divs = config.division_map()
        self.spacing: Dict[Tuple[str, str], int] = {}

    def __call__(self, a: Slot, b: Slot) -> bool:
        if overlap(a, b):
            return True
        if a.kind != "Practice" and b.kind != "Practice":
            first, second = (a, b) if a.start <= b.start else (b, a)
            key = (first.league, second.league)
            if key not in self.spacing:
                div = self.divs.get(first.league)
                self.spacing[key] = get_min_game_spacing_minutes(
                    first.league, second.league, self.matrix,
                    game_length_minutes=int(div.game_duration_min) if div else first.duration,
                )
            return second.start - first.start < self.spacing[key]
        return False


def _max_compatible(cands: Sequence[Slot], conflict: _Conflicts,
                    fixed: Sequence[Slot] = ()) -> int:
    """Maximum compatible candidate count, optionally around already scheduled events."""
    unique: Dict[Tuple[Any, ...], Slot] = {}
    for c in cands:
        if c.duration > 0 and not any(conflict(c, f) for f in fixed):
            unique.setdefault((c.start, c.duration, c.league, c.kind == "Practice"), c)
    items = sorted(unique.values(), key=lambda s: (s.start, s.end, s.league, s.kind))
    if not items:
        return 0

    def greedy() -> int:
        chosen: List[Slot] = []
        for c in sorted(items, key=lambda s: (s.end, s.start)):
            if all(not conflict(c, o) for o in chosen):
                chosen.append(c)
        return len(chosen)

    # Interval greedy is optimal when every conflict is a physical overlap.
    spacing_extra = any(
        not overlap(a, b) and conflict(a, b)
        for i, a in enumerate(items) for b in items[i + 1:]
    )
    lower = greedy()
    if not spacing_extra or len(items) == 1:
        return lower

    # Dynamic programming over chronological choices. State retains physical end
    # and the most recent game, which governs spacing to the next game.
    n = len(items)
    calls = 0

    @lru_cache(maxsize=None)
    def best(i: int, end: int, game_idx: int) -> int:
        nonlocal calls
        calls += 1
        if calls > 12000:
            raise OverflowError
        while i < n and items[i].start < end:
            i += 1
        if i == n:
            return 0
        c = items[i]
        result = best(i + 1, end, game_idx)
        ok = game_idx < 0 or c.kind == "Practice" or not conflict(items[game_idx], c)
        if ok:
            ng = game_idx if c.kind == "Practice" else i
            result = max(result, 1 + best(i + 1, c.end, ng))
        return result

    try:
        return max(lower, best(0, -1, -1))
    except OverflowError:
        return lower


def _schedule_attrs(schedule_df: Optional[pd.DataFrame], solve_result: Any = None) -> Dict[str, Any]:
    attrs: Dict[str, Any] = {}
    if solve_result is not None:
        sr_attrs = getattr(solve_result, "attrs", None)
        if isinstance(sr_attrs, dict):
            attrs.update(sr_attrs)
        log = getattr(solve_result, "flex_log", None)
        if log:
            attrs["flex_log"] = log
    if schedule_df is not None:
        attrs.update(getattr(schedule_df, "attrs", {}) or {})
    return attrs


def compute_utilization(
    config: SeasonConfig,
    schedule_df: Optional[pd.DataFrame] = None,
    solve_result: Any = None,
) -> Utilization:
    from . import solver
    from .soft_flex import overflow_practice_allowed

    attrs = _schedule_attrs(schedule_df, solve_result)
    durations: Dict[str, int] = {
        d.code: int(d.practice_duration_min) for d in config.divisions
    }
    for entry in attrs.get("flex_log") or []:
        if isinstance(entry, dict) and entry.get("lever") == "practice_window_alignment":
            code = entry.get("division")
            if code in durations and entry.get("duration_min"):
                durations[code] = int(entry["duration_min"])
    for code, dur in (attrs.get("active_practice_durations") or {}).items():
        if code in durations and dur:
            durations[code] = int(dur)

    result = Utilization()
    names: Dict[str, str] = {}

    def register(f: Any, show: bool = True) -> str:
        text = _text(f)
        k = text.casefold()
        if k:
            names.setdefault(k, text)
            if show and names[k] not in result.fields:
                result.fields.append(names[k])
        return k

    candidates: Dict[Tuple[str, date], List[Slot]] = defaultdict(list)
    backups: Dict[Tuple[str, date], List[Slot]] = defaultdict(list)

    def spring(d: date) -> bool:
        # The holiday tracker, when present, is authoritative for date blocks.
        if config.holidays:
            return False
        return bool(
            config.spring_break_start and config.spring_break_end
            and config.spring_break_start <= d <= config.spring_break_end
        )

    def add(c: Slot) -> None:
        if not c.field or c.duration <= 0 or spring(c.date):
            return
        k = register(c.field, show=not c.backup)
        c = Slot(c.date, names[k], c.start, c.duration, c.league, c.kind, c.backup)
        (backups if c.backup else candidates)[(k, c.date)].append(c)

    for div in config.divisions:
        pdur = durations[div.code]
        for fn, kind, kwargs in (
            (solver.build_division_game_slots, "Game", {"include_field_minimums": True}),
            (solver.build_division_practice_slots, "Practice", {"practice_duration_min": pdur}),
        ):
            allow_overflow = (
                config.flex.active_overflow_game_fields() if kind == "Game"
                else config.flex.active_overflow_practice_fields() and overflow_practice_allowed(config, div.code)
            )
            for s in fn(config, div, include_overflow=allow_overflow, **kwargs):
                add(Slot(
                    s["date"], _text(s["field"]), int(s["start"]), int(s["duration"]),
                    div.code, kind, bool(s.get("is_overflow") or s.get("is_field_min")),
                ))

        windows: List[Tuple[date, date, str]] = []
        sr = config.get_scrimmage_rule(div.code)
        if sr is not None and sr.is_active():
            windows.append((sr.window_start, sr.window_end, "Scrimmage"))
        for se in config.active_special_events_for(div.code):
            if se.event_type == "Exhibition" or (se.event_type == "Game" and not se.counts_toward_standings):
                windows.append((se.start_date, se.end_date, "Exhibition" if se.event_type == "Exhibition" else "Game"))
        if len(div.teams) >= 2:
            for start, end, kind in windows:
                for d in solver._daterange(start, end):
                    if config.date_blocks_event(d, "Game", div.code, include_special_blocks=False):
                        continue
                    if any(se.event_type == "No Other Events" for se in config.active_special_events_for(div.code, d)):
                        continue
                    timed_fields: List[Tuple[str, List[str], bool]] = [
                        (f, solver._division_times_for_date(div, d, "Game"), False) for f in div.game_fields
                    ]
                    if config.flex.active_overflow_game_fields():
                        for spec in div.overflow_game_fields:
                            f, _ = parse_overflow_field_spec(spec)
                            timed_fields.append((f, solver._division_times_for_date(div, d, "Game"), True))
                    for f, times, backup in timed_fields:
                        for t in times:
                            add(Slot(d, _text(f), _minutes(t), int(div.game_duration_min), div.code, kind, backup))

    for r in solver._schedule_rice_day_rows(config):
        add(Slot(
            _date(r["Date"]), _text(r["Field"]), _minutes(r["Time"]),
            int(r.get("_duration_min") or 90), _text(r["League"]), "Exhibition",
        ))

    event_fields: Dict[Tuple[str, date], List[Slot]] = defaultdict(list)
    divs = config.division_map()
    seen: Dict[Tuple[Any, ...], Slot] = {}
    if schedule_df is not None and not schedule_df.empty:
        for r in schedule_df.to_dict("records"):
            typ = _text(r.get("Type"))
            if typ not in ACTIVE_TYPES:
                continue
            d = _date(r.get("Date"))
            try:
                st = _minutes(r.get("Time"))
            except (TypeError, ValueError):
                st = None
            f = _text(r.get("Field"))
            if d is None or st is None:
                result.skipped_events += 1
                continue
            code = _text(r.get("League"))
            div = divs.get(code)
            if typ == "Practice":
                dur = durations.get(code, 90)
            else:
                dur = int(div.game_duration_min) if div is not None else 90
            teams = list(dict.fromkeys(t for t in (_text(r.get("Home")), _text(r.get("Away"))) if t))
            cts = _text(r.get("Counts Toward Standings")).lower()
            result.team_events.append({
                "date": d, "league": code, "type": typ, "teams": teams,
                "official": typ == "Game" and cts not in ("no", "false", "0"),
                "field": f, "start": st,
            })
            if not f:
                result.skipped_events += 1
                continue
            k = register(f, show=False)
            e = Slot(d, names[k], st, dur, code, typ)
            dedupe = (d, k, st, dur, code, typ)
            # Multiple rows for the same practice can represent teams sharing it.
            if dedupe in seen and typ == "Practice":
                continue
            if any(x == e for x in event_fields[(k, d)]):
                # Exact duplicate game rows also describe one physical event only when
                # the original rows are identical; retain distinct overlapping games as conflicts.
                previous_team = [
                    te for te in result.team_events[:-1]
                    if te["date"] == d and _fkey(te["field"]) == k and te["start"] == st
                    and te["league"] == code and te["type"] == typ and te["teams"] == teams
                ]
                if previous_team:
                    result.team_events.pop()
                    continue
            seen[dedupe] = e
            event_fields[(k, d)].append(e)
            result.events.append(e)

    conflict = _Conflicts(config)
    cache: Dict[Tuple[Any, ...], int] = {}

    def sig(slots: Iterable[Slot]) -> Tuple[Any, ...]:
        return tuple(sorted((s.start, s.duration, s.league, s.kind == "Practice") for s in slots))

    def maximum(cs: Sequence[Slot], fixed: Sequence[Slot] = ()) -> int:
        key = (sig(cs), sig(fixed))
        if key not in cache:
            cache[key] = _max_compatible(cs, conflict, fixed)
        return cache[key]

    for key in sorted(set(candidates) | set(backups) | set(event_fields), key=lambda x: (x[1], x[0])):
        cs = list(candidates.get(key, []))
        es = event_fields.get(key, [])
        for b in backups.get(key, []):
            backup_family = "Practice" if b.kind == "Practice" else "Game"
            activated = any(
                e.league == b.league
                and ("Practice" if e.kind == "Practice" else "Game") == backup_family
                and not any(
                    p.league == e.league and p.start == e.start
                    and (("Practice" if p.kind == "Practice" else "Game") == backup_family)
                    for p in candidates.get(key, [])
                )
                and any(
                    bb.league == e.league and bb.start == e.start
                    and (("Practice" if bb.kind == "Practice" else "Game") == backup_family)
                    for bb in backups.get(key, [])
                )
                for e in es
            )
            if activated:
                cs.append(b)
        if not cs and not es:
            continue
        fk, d = key
        if names.get(fk) and names[fk] not in result.fields:
            result.fields.append(names[fk])
        result.candidates[key] = cs
        available = maximum(cs)
        remaining = maximum(cs, es) if es else available
        result.daily[key] = Usage(used=len(es), available=available, remaining=remaining)
        for e in es:
            if not any(
                c.league == e.league and c.start == e.start
                and (c.kind == "Practice") == (e.kind == "Practice")
                for c in cs
            ):
                result.outside_events += 1
        ordered = sorted(es, key=lambda e: (e.start, e.end))
        max_end = None
        for e in ordered:
            if max_end is not None and e.start < max_end:
                result.overlap_events += 1
            max_end = e.end if max_end is None else max(max_end, e.end)

    return result


@dataclass
class LeagueLimit:
    league: str
    classification: str
    summary: str
    details: List[str] = field(default_factory=list)
    field_pct: Optional[float] = None


def _get(obj: Any, key: str, default: Any = None) -> Any:
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _finding_applies(f: Any, code: str) -> bool:
    scope = _text(_get(f, "scope", ""))
    category = _text(_get(f, "category", ""))
    if scope == code:
        return True
    if category in ("game_slots", "practice_slots") and scope.endswith(")") and "(" in scope:
        scope = scope[scope.rfind("(") + 1:-1]
    return code in [p.strip() for p in scope.split("/")]


def _short_date(d: date) -> str:
    return f"{d.strftime('%b')} {d.day}"


def analyze_league_limits(
    config: SeasonConfig,
    schedule_df: Optional[pd.DataFrame],
    utilization: Optional[Utilization] = None,
    solve_result: Any = None,
    capacity_report: Any = None,
) -> List[LeagueLimit]:
    """Explain whether team availability or eligible field capacity limits each league."""
    from .soft_flex import preferred_last_practice_for, preferred_window_days_rules_for, weeknight_rule_for

    u = utilization or compute_utilization(config, schedule_df, solve_result=solve_result)
    attrs = _schedule_attrs(schedule_df, solve_result)
    if capacity_report is None and solve_result is not None:
        capacity_report = getattr(solve_result, "capacity_report", None)
    if capacity_report is None:
        capacity_report = attrs.get("capacity_report")
    if capacity_report is None:
        from .capacity import check_capacity
        capacity_report = check_capacity(config)
    findings = list(_get(capacity_report, "findings", []) or [])
    conflict = _Conflicts(config)
    events: Dict[Tuple[str, date], List[Slot]] = defaultdict(list)
    for e in u.events:
        events[(_fkey(e.field), e.date)].append(e)

    out: List[LeagueLimit] = []
    for div in config.divisions:
        code = div.code
        teams = list(dict.fromkeys(div.teams))
        n = len(teams)
        if not n:
            out.append(LeagueLimit(code, "No teams", f"{code}: no teams are configured."))
            continue
        dates = config.get_division_dates(div)
        team_set = set(teams)
        own = [e for e in u.team_events if e["league"] == code]

        eligible: Dict[Tuple[Any, ...], Tuple[Slot, bool, set]] = {}
        for key, cs in u.candidates.items():
            for c in cs:
                if c.league != code:
                    continue
                k = (key[0], c.date, c.start, c.duration)
                blocked = any(conflict(c, e) for e in events.get(key, []))
                if k not in eligible:
                    eligible[k] = (c, blocked, set())
                eligible[k][2].add(c.kind)

        def field_rate(kind: Optional[str] = None) -> Tuple[int, int, float]:
            vals = [(c, b) for c, b, kinds in eligible.values()
                    if kind is None or kind in kinds or (kind == "Game" and kinds & {"Scrimmage", "Exhibition"})]
            total = len(vals)
            used = sum(1 for _, b in vals if b)
            return used, total, (used / total if total else 0.0)

        fu, ft, fr = field_rate()
        gu, gt, gr = field_rate("Game")
        pu, pt, pr = field_rate("Practice")

        regular_days = sorted({
            c.date for c, _, kinds in eligible.values() if kinds & {"Game", "Practice"}
            and not c.backup
        })
        # A league using only backup fields still needs a calendar basis.
        if not regular_days:
            regular_days = sorted({c.date for c, _, _ in eligible.values()})
        weeks = sorted({week_start(d) for d in regular_days} | {
            week_start(e["date"]) for e in own if e["type"] in ("Game", "Practice")
        })

        touches: Counter = Counter()
        team_days: Counter = Counter()
        games: Counter = Counter()
        practices: Counter = Counter()
        scrims: Counter = Counter()
        for e in own:
            for t in e["teams"]:
                if t not in team_set:
                    continue
                team_days[(t, e["date"])] += 1
                if e["type"] in ("Game", "Practice"):
                    touches[(t, week_start(e["date"]))] += 1
                if e["official"]:
                    games[t] += 1
                elif e["type"] == "Practice" and e["date"] > dates["practice_only_end"]:
                    practices[t] += 1
                elif e["type"] == "Scrimmage":
                    scrims[t] += 1

        short_games = [t for t in teams if games[t] < int(div.target_games)]
        short_prac = [t for t in teams if practices[t] < int(div.target_inseason_practices)]
        sr = config.get_scrimmage_rule(code)
        short_scrim = [t for t in teams if sr is not None and sr.is_active() and scrims[t] < int(sr.count)]
        shortfalls: List[str] = []
        if short_games:
            lo = min(games[t] for t in teams)
            shortfalls.append(f"{len(short_games)}/{n} teams are below {div.target_games} official games (lowest: {lo})")
        if short_prac:
            lo = min(practices[t] for t in teams)
            shortfalls.append(f"{len(short_prac)}/{n} teams are below {div.target_inseason_practices} in-season practices (lowest: {lo})")
        if short_scrim:
            shortfalls.append(f"{len(short_scrim)}/{n} teams are below {sr.count} scrimmage(s)")

        cap = getattr(div, "max_touches_per_week", None)
        weekly_team_weeks = 0
        weekly_rate = 0.0
        weekly_text = ""
        if valid_max_touches(cap) and weeks:
            cap = int(cap)
            per_team = [sum(touches[(t, w)] >= cap for w in weeks) for t in teams]
            weekly_team_weeks = sum(per_team)
            weekly_rate = weekly_team_weeks / (n * len(weeks))
            all_hit = sum(all(touches[(t, w)] >= cap for t in teams) for w in weeks)
            majority_hit = sum(sum(touches[(t, w)] >= cap for t in teams) >= max(1, (n + 1) // 2) for w in weeks)
            if all_hit and (all_hit == majority_hit or all_hit / len(weeks) >= 0.5):
                weekly_text = f"{n}/{n} teams hit {cap} touches in {all_hit} of {len(weeks)} weeks"
            elif majority_hit:
                weekly_text = (
                    f"at least half of its {n} teams hit {cap} touches in {majority_hit} of {len(weeks)} weeks"
                )
            else:
                reached = sum(1 for x in per_team if x > 0)
                weekly_text = f"{reached}/{n} teams hit {cap} touches in at least one of {len(weeks)} weeks"

        # One event per team per day: compare occupied team-days with regular open days.
        regular_set = set(regular_days)
        occupied_days = sum(1 for (t, d), v in team_days.items() if d in regular_set and v)
        possible_days = n * len(regular_set)
        day_rate = occupied_days / possible_days if possible_days else 0.0

        relevant = [
            f for f in findings
            if _text(_get(f, "severity")) in ("Impossible", "Tight") and _finding_applies(f, code)
        ]
        team_findings = [f for f in relevant if _text(_get(f, "category")) == "team_days"]
        field_findings = [
            f for f in relevant
            if _text(_get(f, "category")) in ("game_slots", "practice_slots", "window", "saturday_window", "field_minimum")
        ]

        # Date-window limits are team-side weekly limits on a specific event type.
        window_lines: List[str] = []
        window_limited = False
        for rule in config.date_window_rules_for(code):
            for kind, limit in (("Game", rule.max_games_per_week), ("Practice", rule.max_practices_per_week)):
                if limit is None or int(limit) <= 0:
                    continue
                wc: Counter = Counter()
                wdays = {
                    week_start(c.date) for c, _, kinds in eligible.values()
                    if kind in kinds and rule.matches_date(c.date)
                }
                for e in own:
                    if not rule.matches_date(e["date"]):
                        continue
                    if (kind == "Game" and e["official"]) or (kind == "Practice" and e["type"] == "Practice"):
                        for t in e["teams"]:
                            if t in team_set:
                                wc[(t, week_start(e["date"]))] += 1
                if wdays:
                    hits = sum(wc[(t, w)] >= int(limit) for t in teams for w in wdays)
                    rate = hits / (n * len(wdays))
                    if rate >= 0.5:
                        window_limited = True
                        plural = "games" if kind == "Game" else "practices"
                        if int(limit) == 1:
                            plural = plural[:-1]
                        window_lines.append(
                            f"The limit of {int(limit)} {plural} per team per week from "
                            f"{_short_date(rule.window_start)} to {_short_date(rule.window_end)} "
                            f"was reached in {format_pct(100 * rate)} of team-weeks."
                        )

        pref_lines: List[str] = []
        pref = preferred_last_practice_for(config, code)
        pref_limited = False
        if pref is not None:
            pdte, priority = pref
            later = [
                c for c, b, kinds in eligible.values()
                if "Practice" in kinds and c.date > pdte
            ]
            later_actual = [e for e in own if e["type"] == "Practice" and e["date"] > pdte]
            own_prac = [e["date"] for e in own if e["type"] == "Practice"]
            if later and own_prac:
                last_actual = max(own_prac)
                if not later_actual:
                    pref_limited = True
                    pref_lines.append(
                        f"Practices ended {_short_date(last_actual)}, within the preferred end date "
                        f"of {_short_date(pdte)}; later practice dates remained unused."
                    )
                else:
                    pref_lines.append(
                        f"{len(later_actual)} practice(s) were held after the preferred end date of {_short_date(pdte)}."
                    )
        for rule in preferred_window_days_rules_for(config, code):
            inside = [e for e in own if rule.in_window(e["date"])]
            if rule.allowed_nights:
                span = f"{rule.window_start or 'season start'} to {rule.window_end or 'season end'}"
                pref_lines.append(
                    f"Preferred days for {span}: {format_weekdays_list(rule.allowed_nights)}; "
                    f"{len(inside)} event(s) scheduled in that window."
                )
        wn = weeknight_rule_for(config, code)
        if wn is not None and wn.allowed_nights and wn.nights_per_week:
            pref_lines.append(
                f"Weeknight preference: {wn.nights_per_week} of "
                f"{format_weekdays_list(wn.allowed_nights)} per team each week"
                + (f" ({wn.counts.lower()})." if wn.counts else ".")
            )

        flex_lines: List[str] = []
        overflow_flex = False
        for entry in attrs.get("flex_log") or []:
            if not isinstance(entry, dict) or entry.get("division") != code:
                continue
            lever = _text(entry.get("lever"))
            if lever in ("overflow_game_fields", "overflow_practice_fields"):
                overflow_flex = True
                kind = "game" if "game" in lever else "practice"
                fields_used = entry.get("fields") or []
                flex_lines.append(
                    f"The solver enabled backup {kind} fields"
                    + (f" ({', '.join(map(str, fields_used))})." if fields_used else ".")
                )
            elif lever == "practice_window_alignment":
                flex_lines.append(f"The solver shortened practices to {entry.get('duration_min')} minutes to fit more in.")

        solved_games = (attrs.get("solved_equal_game_counts") or {}).get(code)
        if isinstance(solved_games, (int, float)) and solved_games < int(div.target_games):
            flex_lines.append(f"The solver placed {int(solved_games)} official games per team; the target was {div.target_games}.")

        weekly_limited = weekly_rate >= 0.5
        days_limited = day_rate >= 0.80
        capacity_team_impossible = any(_text(_get(f, "severity")) == "Impossible" for f in team_findings)

        game_field_limited = (gt > 0 and gr >= 0.85) or (gt == 0 and int(div.target_games) > 0)
        prac_field_limited = (pt > 0 and pr >= 0.85) or (pt == 0 and int(div.target_inseason_practices) > 0)

        def finding_kind(f: Any) -> str:
            cat = _text(_get(f, "category"))
            if cat == "practice_slots":
                return "Practice"
            return "Game"

        if short_games or short_prac or short_scrim:
            field_limited = (
                bool((short_games or short_scrim) and game_field_limited)
                or bool(short_prac and prac_field_limited)
                or any(
                    (_text(_get(f, "severity")) == "Impossible")
                    and ((finding_kind(f) == "Practice" and short_prac) or (finding_kind(f) == "Game" and (short_games or short_scrim)))
                    for f in field_findings
                )
            )
        else:
            field_limited = fr >= 0.90 or (game_field_limited and prac_field_limited)
            # A tight pre-solve check supports a field constraint when actual usage is also high.
            if not field_limited and fr >= 0.80 and field_findings and overflow_flex:
                field_limited = True

        team_limited = weekly_limited or days_limited or (capacity_team_impossible and bool(short_prac or short_games))
        if not team_limited and window_limited and (short_games or short_prac or day_rate >= 0.65):
            team_limited = True

        if team_limited and field_limited:
            classification = "team and field limits"
        elif field_limited:
            classification = "field limit"
        elif team_limited:
            classification = "team limit"
        elif pref_limited and not (short_games or short_prac):
            classification = "team limit"
        else:
            classification = "no clear limit"

        if weekly_limited:
            reason = weekly_text
        elif days_limited:
            reason = (
                f"teams used {format_pct(100 * day_rate)} of their allowed days "
                f"({format_weekdays_list(div.allowed_weekdays)}; one event per day)"
            )
        elif capacity_team_impossible and (short_prac or short_games):
            reason = (
                f"allowed days ({format_weekdays_list(div.allowed_weekdays)}) and weekly limits "
                "cannot fit all target events"
            )
        elif window_limited and team_limited:
            reason = "teams reached a date-window limit on weekly games or practices"
        elif classification == "team limit" and pref_limited and pref is not None:
            reason = f"practices stopped by the preferred date of {_short_date(pref[0])}"
        elif field_limited:
            if short_prac and prac_field_limited and not (short_games and game_field_limited):
                reason = f"practice slots on eligible fields are {format_pct(100 * pr)} occupied"
            elif (short_games or short_scrim) and game_field_limited:
                reason = f"game slots on eligible fields are {format_pct(100 * gr)} occupied"
            else:
                reason = "few slots remain on the fields this league can use"
        elif short_games or short_prac or short_scrim:
            reason = "some targets were not met, although neither team days nor fields are mostly full"
        else:
            reason = "teams and fields both have room for more events"

        field_text = (
            f"eligible fields {format_pct(100 * fr)} used" if ft
            else "no eligible field slots"
        )
        summary = f"{code}: {reason} ({classification}); {field_text}."
        if shortfalls:
            targets = []
            if short_games:
                targets.append("games")
            if short_prac:
                targets.append("practices")
            if short_scrim:
                targets.append("scrimmages")
            summary += " Below target for " + " and ".join(targets) + "."

        details: List[str] = []
        if weekly_text:
            details.append(weekly_text[0].upper() + weekly_text[1:] + f" ({format_pct(weekly_rate * 100)} of team-weeks at the weekly cap).")
        else:
            details.append("No weekly touch limit is configured.")
        details.append(
            f"Allowed days: {format_weekdays_list(div.allowed_weekdays)}. "
            f"Teams used {occupied_days} of {possible_days} team-days ({format_pct(day_rate * 100)}); "
            "each team can have one event per day."
        )
        details.append(
            f"Last game date: {_short_date(dates['last_game'])}; last practice date: {_short_date(dates['last_practice'])}."
        )
        if own:
            last_game = max((e["date"] for e in own if e["type"] == "Game"), default=None)
            last_practice = max((e["date"] for e in own if e["type"] == "Practice"), default=None)
            bits = []
            if last_game:
                bits.append(f"last scheduled game {_short_date(last_game)}")
            if last_practice:
                bits.append(f"last scheduled practice {_short_date(last_practice)}")
            if bits:
                txt = "; ".join(bits)
                details.append(txt[0].upper() + txt[1:] + ".")
        details.extend(window_lines)
        details.extend(pref_lines)
        field_names = list(dict.fromkeys(c.field for c, _, _ in eligible.values()))
        details.append(
            f"Eligible fields: {', '.join(field_names) or 'none'}. "
            + (f"Game slots occupied: {gu}/{gt} ({format_pct(100 * gr)}). " if gt else "No eligible game slots. ")
            + (f"Practice slots occupied: {pu}/{pt} ({format_pct(100 * pr)})." if pt else "No eligible practice slots.")
        )
        details.extend(s[0].upper() + s[1:] + "." for s in shortfalls)
        details.extend(flex_lines)
        for f in relevant:
            details.append(f"Capacity check ({_text(_get(f, 'severity')).lower()}): {_text(_get(f, 'message'))}")
        out.append(LeagueLimit(code, classification, summary, details, 100 * fr if ft else None))
    return out


def utilization_markdown(u: Utilization, fields: Optional[Sequence[str]] = None) -> str:
    lines = ["**Active Schedule Field Utilization:**"]
    selected = list(fields) if fields is not None else list(u.fields)
    has_sunday = any(d.weekday() == 6 for _, d in u.daily)
    for f in selected:
        total = u.get(f)
        parts = [
            f"weeknights {u.get(f, 'Weeknights').label()}",
            f"Saturdays {u.get(f, 'Saturdays').label()}",
        ]
        if has_sunday:
            parts.append(f"Sundays {u.get(f, 'Sundays').label()}")
        lines.append(f"- **{f}:** {total.label()} slots used; " + "; ".join(parts))
    if fields is None and len(u.fields) > 1:
        lines.append(f"- **All fields:** {u.get().label()} slots used")
    if not selected:
        lines.append("- No configured field slots.")
    lines.append("")
    lines.append("Available slots exclude closed dates and count overlapping time grids only once.")
    return "\n".join(lines)
