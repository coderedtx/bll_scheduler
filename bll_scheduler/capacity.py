"""
Pre-solve capacity check (pure counting, no CP-SAT).

Compares, per division and per shared field group, what the season asks for
against what the calendar and fields can hold. It reuses the solver's own slot
builders (build_division_game_slots / build_division_practice_slots) and the
config's date-blocking helpers so the numbers match what the solver sees.

Checks
------
1. Team-days: each team's open event days vs the events it must fit (official
   games, non-standing special games, scrimmages, in-season practice target),
   with one event per team per day, plus Date-Window weekly caps.
2. Game slots: per shared game-field group, compatible game slots (physical
   overlap + same-field spacing matrix) vs games needed.
3. Window crunches: scrimmage / non-standing special-event windows vs the
   slots inside them (shared across leagues whose windows overlap on a field).
4. Practice slots: per shared practice-field group, team-practice places
   (2 per slot; Prefer Solo noted) after reserving slots for games there.

Severity: Impossible (needs > available), Tight (needs >= 85% of available), OK.

Extension hooks (unused by default): extra_game_fields_by_league lets a
league's secondary game fields count in its field group, and field_minimums
(FieldMinimum) checks a "minimum games per team at field X" requirement.
"""

from __future__ import annotations

import time
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Set, Tuple

from .config import (
    DivisionConfig,
    SeasonConfig,
    field_prefers_solo_practices,
    get_min_game_spacing_minutes,
    time_to_minutes,
)
from .solver import (
    _daterange,
    _division_times_for_date,
    build_division_game_slots,
    build_division_practice_slots,
)

IMPOSSIBLE = "Impossible"
TIGHT = "Tight"
OK = "OK"
TIGHT_RATIO = 0.85
TEAMS_PER_PRACTICE_SLOT = 2

_SEVERITY_ORDER = {IMPOSSIBLE: 0, TIGHT: 1, OK: 2}
_DAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


@dataclass
class FieldMinimum:
    """Optional future rule: each team of league plays >= min_games_per_team games at field."""
    league: str
    field: str
    min_games_per_team: int = 1
    notes: str = ""


@dataclass
class CapacityFinding:
    severity: str
    category: str  # team_days | game_slots | window | practice_slots | field_minimum
    scope: str
    message: str
    suggestion: str = ""
    needed: float = 0
    available: float = 0
    soft: bool = False

    def line(self) -> str:
        text = f"[{self.severity}] {self.message}"
        if self.suggestion and self.severity != OK:
            text += f" Suggested fix: {self.suggestion}"
        return text

    def to_dict(self) -> Dict[str, Any]:
        return {
            "severity": self.severity,
            "category": self.category,
            "scope": self.scope,
            "message": self.message,
            "suggestion": self.suggestion,
            "needed": self.needed,
            "available": self.available,
            "soft": self.soft,
        }


@dataclass
class CapacityReport:
    season_label: str
    findings: List[CapacityFinding] = field(default_factory=list)
    division_details: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    game_field_groups: List[Dict[str, Any]] = field(default_factory=list)
    practice_field_groups: List[Dict[str, Any]] = field(default_factory=list)
    runtime_seconds: float = 0.0

    @property
    def impossible(self) -> List[CapacityFinding]:
        return [f for f in self.findings if f.severity == IMPOSSIBLE]

    @property
    def tight(self) -> List[CapacityFinding]:
        return [f for f in self.findings if f.severity == TIGHT]

    @property
    def overall(self) -> str:
        if self.impossible:
            return IMPOSSIBLE
        if self.tight:
            return TIGHT
        return OK

    def summary_line(self) -> str:
        n_imp, n_tight = len(self.impossible), len(self.tight)
        if n_imp:
            return (
                f"Capacity Check: {n_imp} impossible item(s) and {n_tight} tight item(s) found. "
                "The solver will still run, but the targets flagged Impossible cannot all be met as entered."
            )
        if n_tight:
            return f"Capacity Check: nothing impossible, but {n_tight} tight item(s) to watch."
        return "Capacity Check: every league's days, game slots, and practice slots look sufficient."

    def lines(self, include_ok: bool = True) -> List[str]:
        out = [self.summary_line()]
        for f in sorted(self.findings, key=lambda f: _SEVERITY_ORDER.get(f.severity, 3)):
            if include_ok or f.severity != OK:
                out.append(f.line())
        return out

    def to_text(self, include_ok: bool = True) -> str:
        return "\n".join(self.lines(include_ok=include_ok))

    def to_dict(self) -> Dict[str, Any]:
        return {
            "season_label": self.season_label,
            "overall": self.overall,
            "summary": self.summary_line(),
            "runtime_seconds": self.runtime_seconds,
            "findings": [f.to_dict() for f in self.findings],
            "division_details": self.division_details,
            "game_field_groups": self.game_field_groups,
            "practice_field_groups": self.practice_field_groups,
        }


def _severity_with_min(target: float, minimum: Optional[float], available: float) -> str:
    """Soft and Flex ranges: Impossible only when even the Min cannot fit; below Target is Tight."""
    if minimum is None or minimum >= target:
        return _severity(target, available)
    if minimum > available:
        return IMPOSSIBLE
    if available < target:
        return TIGHT
    return _severity(target, available)


def _severity(needed: float, available: float) -> str:
    if needed > available:
        return IMPOSSIBLE
    if available <= 0:
        return OK
    if needed > 0 and needed >= TIGHT_RATIO * available:
        return TIGHT
    return OK


def _pct(needed: float, available: float) -> str:
    if available <= 0:
        return "n/a"
    return f"{round(100.0 * needed / available)}%"


def _fmt_day(d: date) -> str:
    return f"{_DAY_NAMES[d.weekday()]} {d.month}/{d.day}"


def _plural(n: float, word: str) -> str:
    n_int = int(n) if float(n).is_integer() else n
    return f"{n_int} {word if n == 1 else word + 's'}"


def _fk(name: Any) -> str:
    return str(name or "").strip().casefold()


def _week_key(d: date) -> Tuple[int, int]:
    iso = d.isocalendar()
    return (int(iso[0]), int(iso[1]))


class _UnionFind:
    def __init__(self) -> None:
        self.parent: Dict[str, str] = {}

    def find(self, x: str) -> str:
        self.parent.setdefault(x, x)
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a: str, b: str) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[rb] = ra


def _games_conflict(config, div_map, matrix, a: Dict[str, Any], b: Dict[str, Any]) -> bool:
    a_st, b_st = int(a["start"]), int(b["start"])
    if a_st < b_st + int(b["duration"]) and b_st < a_st + int(a["duration"]):
        return True
    first, second = (a, b) if a_st <= b_st else (b, a)
    gap = int(second["start"]) - int(first["start"])
    fdiv = div_map.get(first["league"])
    fallback = int(fdiv.game_duration_min) if fdiv is not None else None
    required = get_min_game_spacing_minutes(first["league"], second["league"], matrix, game_length_minutes=fallback)
    return gap < required


def _max_compatible_games(config: SeasonConfig, slots: Sequence[Dict[str, Any]]) -> int:
    """Max games placeable from candidate slots, honoring physical overlap and spacing."""
    by_fd: Dict[Tuple[date, str], List[Dict[str, Any]]] = defaultdict(list)
    seen: Set[Tuple[date, str, int, str]] = set()
    for s in slots:
        key = (s["date"], _fk(s["field"]), int(s["start"]), s["league"])
        if key in seen:
            continue
        seen.add(key)
        by_fd[(s["date"], _fk(s["field"]))].append(s)

    div_map = config.division_map()
    matrix = getattr(config, "game_spacing_minutes", None)
    total = 0
    for cands in by_fd.values():
        n = len(cands)
        if n <= 1:
            total += n
            continue
        if n > 20:
            chosen: List[Dict[str, Any]] = []
            for c in sorted(cands, key=lambda s: int(s["start"]) + int(s["duration"])):
                if all(not _games_conflict(config, div_map, matrix, c, o) for o in chosen):
                    chosen.append(c)
            total += len(chosen)
            continue
        conflict = [0] * n
        for i in range(n):
            for j in range(i + 1, n):
                if _games_conflict(config, div_map, matrix, cands[i], cands[j]):
                    conflict[i] |= 1 << j
                    conflict[j] |= 1 << i
        memo: Dict[int, int] = {}

        def best(mask: int) -> int:
            if mask == 0:
                return 0
            if mask in memo:
                return memo[mask]
            i = (mask & -mask).bit_length() - 1
            rest = mask & ~(1 << i)
            res = max(best(rest), 1 + best(rest & ~conflict[i]))
            memo[mask] = res
            return res

        total += best((1 << n) - 1)
    return total


def _non_standing_specials(config: SeasonConfig, code: str) -> List[Any]:
    return [
        se for se in config.active_special_events_for(code)
        if se.event_type == "Exhibition" or (se.event_type == "Game" and not se.counts_toward_standings)
    ]


def _scrimmage_window_slots(
    config: SeasonConfig,
    div: DivisionConfig,
    start: date,
    end: date,
    include_overflow: bool = False,
) -> List[Dict[str, Any]]:
    """Candidate slots exactly as the soft scrimmage pass builds them (any weekday in window)."""
    from .config import parse_overflow_field_spec
    fields = list(div.game_fields)
    if include_overflow and div.overflow_game_fields:
        seen_f = {f.lower() for f in fields}
        for spec in div.overflow_game_fields:
            ov_f, _ = parse_overflow_field_spec(spec)
            if ov_f and ov_f.lower() not in seen_f:
                fields.append(ov_f)
                seen_f.add(ov_f.lower())
    slots: List[Dict[str, Any]] = []
    for d in _daterange(start, end):
        if config.date_blocks_event(d, "Game", div.code, include_special_blocks=False):
            continue
        seen: Set[Tuple[str, str]] = set()
        for t in _division_times_for_date(div, d, "Game"):
            st = time_to_minutes(t)
            for f in fields:
                if (f, t) in seen:
                    continue
                seen.add((f, t))
                slots.append({
                    "date": d, "time": t, "start": st, "duration": int(div.game_duration_min),
                    "field": f, "league": div.code,
                })
    return slots


def _games_needed(n_teams: int, per_team: int) -> int:
    return (n_teams * per_team) // 2


@dataclass
class _DayInfo:
    game_ok: bool
    prac_ok: bool
    in_season: bool
    scrim_ok: bool
    special_ok: bool
    week: Tuple[int, int]
    max_games_week: Optional[int]
    max_prac_week: Optional[int]


def _division_days(config: SeasonConfig, div: DivisionConfig) -> Dict[date, _DayInfo]:
    code = div.code
    dates = config.get_division_dates(div)
    gslots = build_division_game_slots(config, div)
    pslots = build_division_practice_slots(config, div)
    game_dates = {s["date"] for s in gslots}
    prac_dates = {s["date"] for s in pslots}
    in_prac_dates = {s["date"] for s in pslots if s["phase"] == "in"}

    scrim_dates: Set[date] = set()
    sr = config.get_scrimmage_rule(code)
    if sr is not None and sr.is_active():
        scrim_dates = {
            d for d in _daterange(sr.window_start, sr.window_end)
            if not config.date_blocks_event(d, "Game", code, include_special_blocks=False)
        }
    special_dates: Set[date] = set()
    for se in _non_standing_specials(config, code):
        special_dates.update(
            d for d in _daterange(se.start_date, se.end_date)
            if not config.date_blocks_event(d, "Game", code, include_special_blocks=False)
        )

    dwrs = config.date_window_rules_for(code)
    out: Dict[date, _DayInfo] = {}
    for d in sorted(game_dates | prac_dates | scrim_dates | special_dates):
        mg: Optional[int] = None
        mp: Optional[int] = None
        for r in dwrs:
            if r.matches_date(d):
                if r.max_games_per_week is not None:
                    mg = int(r.max_games_per_week) if mg is None else min(mg, int(r.max_games_per_week))
                if r.max_practices_per_week is not None:
                    mp = int(r.max_practices_per_week) if mp is None else min(mp, int(r.max_practices_per_week))
        out[d] = _DayInfo(
            game_ok=d in game_dates,
            prac_ok=d in prac_dates,
            in_season=(d in in_prac_dates) or (d in game_dates and d > dates["practice_only_end"]),
            scrim_ok=d in scrim_dates,
            special_ok=d in special_dates,
            week=_week_key(d),
            max_games_week=mg,
            max_prac_week=mp,
        )
    return out


def _max_inseason_practices(
    days: Dict[date, _DayInfo],
    games_needed: int,
    scrims_needed: int,
    specials_needed: int,
) -> Tuple[int, int]:
    """Max in-season practices one team can fit while fitting its games, scrimmages and specials.

    Exact DP over calendar weeks. Returns (max games fittable, max in-season practices
    when games, scrimmages and specials are all fitted; -1 if they cannot all be fitted).
    """
    weeks: Dict[Tuple[int, int], List[date]] = defaultdict(list)
    for d, info in days.items():
        weeks[info.week].append(d)

    states: Dict[Tuple[int, int, int], int] = {(0, 0, 0): 0}
    for wk in sorted(weeks):
        ds = sorted(weeks[wk])
        options: List[Tuple[int, int, int, int]] = []

        def rec(i: int, g: int, s: int, x: int, p: int) -> None:
            if i == len(ds):
                options.append((g, s, x, p))
                return
            info = days[ds[i]]
            rec(i + 1, g, s, x, p)
            if info.game_ok and (info.max_games_week is None or g + 1 <= info.max_games_week):
                rec(i + 1, g + 1, s, x, p)
            if info.prac_ok and info.in_season and (info.max_prac_week is None or p + 1 <= info.max_prac_week):
                rec(i + 1, g, s, x, p + 1)
            if info.scrim_ok and s < scrims_needed:
                rec(i + 1, g, s + 1, x, p)
            if info.special_ok and x < specials_needed:
                rec(i + 1, g, s, x + 1, p)

        rec(0, 0, 0, 0, 0)
        new_states: Dict[Tuple[int, int, int], int] = {}
        for (g0, s0, x0), p0 in states.items():
            for g, s, x, p in options:
                key = (min(games_needed, g0 + g), min(scrims_needed, s0 + s), min(specials_needed, x0 + x))
                val = p0 + p
                if val > new_states.get(key, -1):
                    new_states[key] = val
        states = new_states

    max_games = max((g for (g, s, x) in states if s >= scrims_needed and x >= specials_needed), default=0)
    max_prac = states.get((games_needed, scrims_needed, specials_needed), -1)
    return max_games, max_prac


def check_capacity(
    config: SeasonConfig,
    *,
    extra_game_fields_by_league: Optional[Mapping[str, Sequence[str]]] = None,
    field_minimums: Optional[Sequence[FieldMinimum]] = None,
) -> CapacityReport:
    """Run the pre-solve capacity check. Pure counting; never raises on odd configs."""
    t0 = time.perf_counter()
    report = CapacityReport(season_label=str(getattr(config, "season_label", "")))
    try:
        _run_checks(config, report, extra_game_fields_by_league or {}, list(field_minimums or []))
        _check_saturday_windows(config, report)
    except Exception as exc:  # the pre-check must never block solving
        report.findings.append(CapacityFinding(
            severity=TIGHT, category="error", scope="season",
            message=f"Capacity check could not finish ({type(exc).__name__}: {exc}).",
        ))
    report.runtime_seconds = round(time.perf_counter() - t0, 4)
    return report


def _check_saturday_windows(config: SeasonConfig, report: CapacityReport) -> None:
    """Report dedicated Saturday capacity for each dated assignment and any fixed-day events that may spill."""
    if not getattr(config, "soft_flex_rules", None):
        return
    from .soft_flex import saturday_split_entries, saturday_window_assignments
    entries = [(r, t) for r, t in saturday_split_entries(config) if r.has_window]
    if not entries:
        return
    div_map = config.division_map()

    def own(div: DivisionConfig, fld: str, start: date, end: date) -> List[Dict[str, Any]]:
        return [
            s for s in _scrimmage_window_slots(config, div, start, end)
            if s["field"].strip().lower() == fld.strip().lower() and s["date"].weekday() == 5
        ]

    for r, t in entries:
        la, lb, fa, fb, pri = t
        if la not in div_map or lb not in div_map:
            continue
        parts = []
        sat_days = set()
        total_slots = 0
        for lg, fld in ((la, fa), (lb, fb)):
            div = div_map[lg]
            start = date.fromisoformat(r.window_start) if r.window_start else config.practice_start
            end = date.fromisoformat(r.window_end) if r.window_end else max(config.last_game, config.last_practice)
            slots = [
                s for s in own(div, fld, start, end)
                if t in saturday_window_assignments(config, s["date"])
            ] if start <= end else []
            # Count only slots on the field itself; the league's assigned field may differ in spelling only.
            n = _max_compatible_games(config, slots) if slots else 0
            total_slots += n
            sat_days.update(s["date"] for s in slots)
            parts.append(f"{lg} on {fld}: {n} game slots")
        start_txt = r.window_start or "season start"
        end_txt = r.window_end or "season end"
        msg = (f"Saturday assignment {start_txt} to {end_txt} ({len(sat_days)} Saturdays): "
               f"{'; '.join(parts)} — {'OK' if total_slots else 'tight'}.")
        report.findings.append(CapacityFinding(
            OK if total_slots else TIGHT, "saturday_window", f"{la}/{lb}", msg,
            "" if total_slots else "Check the date window and Saturday start times.",
            0, total_slots, soft=(pri != "Must"),
        ))

        for lg, fld in ((la, fa), (lb, fb)):
            div = div_map[lg]
            other = fb if lg == la else fa
            events = []
            for se in _non_standing_specials(config, lg):
                if se.start_date == se.end_date:
                    events.append((se.event_name or "special games", se.start_date, 1))
            sr = config.get_scrimmage_rule(lg)
            if sr is not None and sr.is_active() and sr.window_start == sr.window_end:
                events.append(("scrimmages", sr.window_start, int(sr.count)))
            for name, d, count in events:
                if t not in saturday_window_assignments(config, d):
                    continue
                needed = _games_needed(len(div.teams), count)
                slots = own(div, fld, d, d)
                avail = _max_compatible_games(config, slots) if slots else 0
                if needed > avail:
                    extra_slots = own(div, other, d, d)
                    extra = _max_compatible_games(config, extra_slots) if extra_slots else 0
                    if pri == "Must":
                        sev = IMPOSSIBLE
                        tail = " This assignment is Must, so those games cannot move to the other field."
                    else:
                        sev = TIGHT
                        tail = f" The extra game(s) may spill to {other} ({extra} slots there, shared with the other league)."
                    report.findings.append(CapacityFinding(
                        sev, "saturday_window", lg,
                        f"{lg} {name} on {_fmt_day(d)}: {needed} games needed but only {avail} slots on assigned field {fld}.{tail}",
                        "Allow spill to the other field or add a time slot.", needed, avail, soft=(pri != "Must"),
                    ))


def _run_checks(
    config: SeasonConfig,
    report: CapacityReport,
    extra_game_fields_by_league: Mapping[str, Sequence[str]],
    field_minimums: List[FieldMinimum],
) -> None:
    from .soft_flex import FIELD_MIN, GAMES, PRACTICES, find_rule

    sf_active = bool(getattr(config, "soft_flex_rules", None))
    field_minimums = list(field_minimums)
    def _fallback_note(notes: str) -> str:
        txt = str(notes or "")
        i = txt.lower().find("fallback order:")
        if i < 0:
            return ""
        rest = txt[i:]
        j = rest.find(". ")
        return rest[:j] if j > 0 else rest.rstrip(".")

    _sf_field_mins = False
    if sf_active and not field_minimums:
        _sf_field_mins = True
        for r in getattr(config, "soft_flex_rules", []) or []:
            if r.rule == FIELD_MIN and r.field_name and (r.min_value or 0) > 0:
                league_all = str(r.league or "All").strip().lower() in {"all", "all leagues", "any", ""}
                for d0 in config.divisions:
                    if league_all or r.applies_to(d0.code):
                        field_minimums.append(FieldMinimum(
                            league=d0.code, field=r.field_name,
                            min_games_per_team=int(r.min_value or 1),
                            notes=_fallback_note(r.notes),
                        ))

    def _min_for(key: str, code: str) -> Optional[int]:
        if not sf_active:
            return None
        r = find_rule(config, key, code)
        if r is None or r.min_value is None:
            return None
        return int(r.min_value)

    divs = list(config.divisions)
    div_map = config.division_map()

    # ---------------- 1. Team-days ----------------
    for div in divs:
        code = div.code
        n = len(div.teams)
        days = _division_days(config, div)
        sr = config.get_scrimmage_rule(code)
        scrims = int(sr.count) if sr is not None and sr.is_active() else 0
        specials_list = _non_standing_specials(config, code)
        specials = len(specials_list)
        games = int(div.target_games)
        pracs = int(div.target_inseason_practices)

        open_days = len(days)
        game_days = sum(1 for x in days.values() if x.game_ok)
        in_prac_days = sum(1 for x in days.values() if x.prac_ok and x.in_season)
        required = games + specials + scrims + pracs
        parts = [_plural(games, "game")]
        if specials:
            names = sorted({se.event_name or "special game" for se in specials_list})
            parts.append(f"{specials} {'/'.join(names)} game" + ("s" if specials != 1 else ""))
        if scrims:
            parts.append(_plural(scrims, "scrimmage"))
        parts.append(_plural(pracs, "in-season practice"))
        parts_txt = ", ".join(parts)

        max_games, max_prac = _max_inseason_practices(days, games, scrims, specials)
        has_caps = any(x.max_games_week is not None or x.max_prac_week is not None for x in days.values())
        report.division_details[code] = {
            "teams": n,
            "open_event_days": open_days,
            "game_days": game_days,
            "inseason_practice_days": in_prac_days,
            "official_games": games,
            "non_standing_special_games": specials,
            "scrimmages": scrims,
            "inseason_practice_target": pracs,
            "required_events_per_team": required,
            "max_games_per_team_with_caps": max_games,
            "max_inseason_practices_given_games": max_prac,
        }

        # (a) all events vs all open days
        sev = _severity(required, open_days)
        gmin = _min_for(GAMES, code)
        pmin = _min_for(PRACTICES, code)
        if (gmin is not None and gmin < games) or (pmin is not None and pmin < pracs):
            required_min = (gmin if gmin is not None else games) + specials + scrims + (pmin if pmin is not None else pracs)
            sev_rng = _severity_with_min(required, required_min, open_days)
            if sev == IMPOSSIBLE and sev_rng != IMPOSSIBLE:
                sev = sev_rng
        if sev == IMPOSSIBLE:
            msg = (f"{code}: each team needs {required} events ({parts_txt}) but has only "
                   f"{_plural(open_days, 'open day')} — impossible as entered.")
            fix = f"Cut about {required - open_days} event(s) per team or add playable days."
        elif sev == TIGHT:
            msg = (f"{code}: each team needs {required} events ({parts_txt}) and has {open_days} open days "
                   f"({_pct(required, open_days)} used) — tight.")
            fix = "Little slack for rainouts; consider trimming a target or adding a day."
        else:
            msg = (f"{code}: each team needs {required} events ({parts_txt}) and has {open_days} open days "
                   f"({_pct(required, open_days)} used) — OK.")
            fix = ""
        report.findings.append(CapacityFinding(sev, "team_days", code, msg, fix, required, open_days))

        # (b) official games vs game days
        sev_g = _severity(games, game_days)
        if gmin is not None and gmin < games and sev_g == IMPOSSIBLE:
            sev_g = _severity_with_min(games, gmin, game_days)
        if sev_g != OK:
            if sev_g == IMPOSSIBLE:
                msg = (f"{code}: each team needs {games} official games but has only "
                       f"{_plural(game_days, 'day')} it can play games on — impossible as entered.")
                fix = "Lower the game target or allow more game days."
            else:
                msg = (f"{code}: each team needs {games} official games across {game_days} game days "
                       f"({_pct(games, game_days)} used) — tight.")
                fix = "Most game days will be used; rainouts will be hard to make up."
            report.findings.append(CapacityFinding(sev_g, "team_days", code, msg, fix, games, game_days))

        # (c) practices after games, with weekly caps and one event per day
        cap_txt = " with the weekly caps and one event per team per day" if has_caps else " with one event per team per day"
        extras = ""
        if specials:
            extras += f", {specials} special game(s)"
        if scrims:
            extras += f" and {scrims} scrimmage(s)" if specials else f" and {scrims} scrimmage(s)"
        if max_prac < 0:
            if max_games < games:
                report.findings.append(CapacityFinding(
                    IMPOSSIBLE, "team_days", code,
                    f"{code}: allowed days and weekly caps let each team play at most {max_games} official games, "
                    f"but the target is {games} — impossible as entered.",
                    f"Lower the game target to {max_games} or relax the Date-Window caps.",
                    games, max_games,
                ))
            else:
                report.findings.append(CapacityFinding(
                    IMPOSSIBLE, "team_days", code,
                    f"{code}: each team cannot fit its {games} games together with its scrimmages/special games "
                    "on its open days — impossible as entered.",
                    "Widen the scrimmage or special-event window, or lower a target.",
                    games + scrims + specials, open_days,
                ))
        else:
            sev_p = _severity(pracs, max_prac)
            if pmin is not None and pmin < pracs and sev_p == IMPOSSIBLE:
                sev_p = _severity_with_min(pracs, pmin, max_prac)
            if sev_p != OK or has_caps:
                if sev_p == IMPOSSIBLE:
                    msg = (f"{code}: after placing {games} games{extras}, each team can fit at most {max_prac} "
                           f"in-season practices{cap_txt}, but the target is {pracs} — impossible as entered.")
                    fix = f"Lower the in-season practice target to {max_prac} or fewer, relax a weekly cap, or add days."
                elif sev_p == TIGHT:
                    msg = (f"{code}: each team can fit at most {max_prac} in-season practices{cap_txt} after its "
                           f"games, and the target is {pracs} ({_pct(pracs, max_prac)} used) — tight.")
                    fix = "Expect little room to move practices if games shift."
                else:
                    msg = (f"{code}: each team can fit up to {max_prac} in-season practices{cap_txt} after its "
                           f"games; the target is {pracs} — OK.")
                    fix = ""
                report.findings.append(CapacityFinding(sev_p, "team_days", code, msg, fix, pracs, max(max_prac, 0)))

    # ---------------- 2. Game slots per shared field group ----------------
    display: Dict[str, str] = {}
    for div in divs:
        for f in list(div.game_fields) + list(div.practice_fields) + list(div.overflow_game_fields) :
            try:
                from .config import parse_overflow_field_spec
                fname, _ = parse_overflow_field_spec(f)
            except Exception:
                fname = str(f)
            display.setdefault(_fk(fname), fname)
    for m in extra_game_fields_by_league.values():
        for f in m or []:
            display.setdefault(_fk(f), str(f))
    for fm in field_minimums:
        display.setdefault(_fk(fm.field), fm.field)

    uf = _UnionFind()
    league_fields: Dict[str, Set[str]] = {d.code: {_fk(f) for f in d.game_fields} for d in divs}
    secondary: Dict[str, Set[str]] = defaultdict(set)
    for code, fs in (extra_game_fields_by_league or {}).items():
        for f in fs or []:
            secondary[code].add(_fk(f))
    # Field minimums from the Soft and Flex Rules tab are checked on their own (below) and do not
    # merge field groups; minimums passed explicitly by a caller keep the original grouping.
    if not _sf_field_mins:
        for fm in field_minimums:
            secondary[fm.league].add(_fk(fm.field))
    for div in divs:
        allf = sorted(league_fields[div.code] | secondary.get(div.code, set()))
        for f in allf:
            uf.find(f)
        for f in allf[1:]:
            uf.union(allf[0], f)

    groups: Dict[str, Dict[str, Any]] = {}
    for div in divs:
        allf = league_fields[div.code] | secondary.get(div.code, set())
        if not allf:
            continue
        root = uf.find(sorted(allf)[0])
        g = groups.setdefault(root, {"fields": set(), "leagues": [], "secondary": set()})
        g["fields"] |= league_fields[div.code]
        g["secondary"] |= secondary.get(div.code, set()) - league_fields[div.code]
        g["leagues"].append(div.code)

    overflow_allowed = bool(config.flex.active_overflow_game_fields())
    for g in groups.values():
        leagues = g["leagues"]
        fields = g["fields"] | g["secondary"]
        cand: List[Dict[str, Any]] = []
        overflow_cand: List[Dict[str, Any]] = []
        needed = 0
        need_parts: List[str] = []
        overflow_fields: Set[str] = set()
        for code in leagues:
            div = div_map[code]
            n = len(div.teams)
            base = build_division_game_slots(config, div)
            cand.extend(dict(s, league=code) for s in base)
            for f in sorted(secondary.get(code, set())):
                if f in league_fields[code]:
                    continue
                seen_dt: Set[Tuple[date, str]] = set()
                for s in base:
                    if (s["date"], s["time"]) in seen_dt:
                        continue
                    seen_dt.add((s["date"], s["time"]))
                    cand.append(dict(s, field=display.get(f, f), league=code))
            if overflow_allowed and div.overflow_game_fields:
                for s in build_division_game_slots(config, div, include_overflow=True):
                    if s.get("is_overflow"):
                        overflow_cand.append(dict(s, league=code))
                        overflow_fields.add(_fk(s["field"]))
            lg = _games_needed(n, int(div.target_games))
            sr = config.get_scrimmage_rule(code)
            sp = _games_needed(n, int(sr.count)) if sr is not None and sr.is_active() else 0
            xs = _games_needed(n, len(_non_standing_specials(config, code)))
            needed += lg + sp + xs
            txt = f"{code} {lg}"
            extra = []
            if sp:
                extra.append(f"{sp} scrimmage")
            if xs:
                extra.append(f"{xs} special")
            if extra:
                txt += " + " + " + ".join(extra)
            need_parts.append(txt)

        avail = _max_compatible_games(config, cand)
        avail_with_overflow = _max_compatible_games(config, cand + overflow_cand) if overflow_cand else avail
        field_names = ", ".join(sorted(display.get(f, f) for f in fields))
        group_label = f"{field_names} ({'/'.join(leagues)})"
        sev = _severity(needed, avail)
        note = ""
        if sev == IMPOSSIBLE and overflow_cand and needed <= avail_with_overflow:
            sev = TIGHT
            note = (f" Overflow game fields ({', '.join(sorted(display.get(f, f) for f in overflow_fields))}) "
                    f"raise capacity to {avail_with_overflow} if the overflow flex lever is used.")
        elif sev == TIGHT and overflow_cand and avail_with_overflow > avail:
            note = (f" Overflow game fields ({', '.join(sorted(display.get(f, f) for f in overflow_fields))}) "
                    f"provide backup capacity up to {avail_with_overflow} slots.")
        if sev == IMPOSSIBLE:
            msg = (f"Game fields {group_label}: {needed} games needed ({'; '.join(need_parts)}) but only "
                   f"{avail} game slots fit — impossible as entered.{note}")
            fix = "Add a game field or time slot, or lower game/scrimmage targets."
        elif sev == TIGHT:
            msg = (f"Game fields {group_label}: {needed} games needed ({'; '.join(need_parts)}) for "
                   f"{avail} game slots ({_pct(needed, avail)} used) — tight.{note}")
            fix = "Little spare field time for makeups; consider an extra field or slot."
        else:
            msg = (f"Game fields {group_label}: {needed} games needed ({'; '.join(need_parts)}) for "
                   f"{avail} game slots ({_pct(needed, avail)} used) — OK.")
            fix = ""
        report.findings.append(CapacityFinding(sev, "game_slots", group_label, msg, fix, needed, avail))
        report.game_field_groups.append({
            "fields": sorted(display.get(f, f) for f in fields),
            "secondary_fields": sorted(display.get(f, f) for f in g["secondary"]),
            "overflow_fields": sorted(display.get(f, f) for f in overflow_fields),
            "leagues": list(leagues),
            "slots_available": avail,
            "slots_available_with_overflow": avail_with_overflow,
            "games_needed": needed,
            "severity": sev,
        })

        for fm in ([] if _sf_field_mins else field_minimums):
            if fm.league not in leagues or fm.league not in div_map:
                continue
            div = div_map[fm.league]
            fkey = _fk(fm.field)
            fslots = [s for s in cand if _fk(s["field"]) == fkey]
            favail = _max_compatible_games(config, fslots)
            fneed = _games_needed(len(div.teams), int(fm.min_games_per_team))
            fsev = _severity(fneed, favail)
            report.findings.append(CapacityFinding(
                fsev, "field_minimum", f"{fm.league}@{fm.field}",
                f"{fm.league}: at least {fm.min_games_per_team} game(s) per team at {fm.field} needs {fneed} games, "
                f"and {fm.field} offers {favail} slot(s) on {fm.league}'s playable dates — "
                f"{'OK' if fsev == OK else fsev.lower()}." + (f" {fm.notes}." if fm.notes else ""),
                "Allow more dates/times at that field or lower the minimum." if fsev != OK else "",
                fneed, favail,
            ))

    if _sf_field_mins:
        for fm in field_minimums:
            div = div_map.get(fm.league)
            if div is None:
                continue
            fkey = _fk(fm.field)
            base = build_division_game_slots(config, div)
            fslots = [s for s in base if _fk(s["field"]) == fkey]
            if not fslots:
                # Named field is not one of the league's own game fields: use the league's own
                # game dates/times placed on that field as the available slots.
                seen = set()
                for s in base:
                    if (s["date"], s["time"]) in seen:
                        continue
                    seen.add((s["date"], s["time"]))
                    fslots.append(dict(s, field=fm.field, league=div.code))
            favail = _max_compatible_games(config, fslots)
            fneed = _games_needed(len(div.teams), int(fm.min_games_per_team))
            fsev = _severity(fneed, favail)
            others = sorted({
                d2.code for d2 in divs if d2.code != fm.league
                and fkey in {_fk(f) for f in list(d2.game_fields) + list(d2.practice_fields)}
            })
            share = f" {fm.field} is also used by {', '.join(others)}, so not every slot there is free for {fm.league}." if others else ""
            report.findings.append(CapacityFinding(
                fsev, "field_minimum", f"{fm.league}@{fm.field}",
                f"{fm.league}: at least {fm.min_games_per_team} game(s) per team at {fm.field} needs {fneed} games, "
                f"and {fm.field} offers up to {favail} slot(s) on {fm.league}'s playable dates — "
                f"{'OK' if fsev == OK else fsev.lower()}.{share}"
                + (f" {fm.notes}." if fm.notes else ""),
                "Allow more dates/times at that field or lower the minimum." if fsev != OK else "",
                fneed, favail,
            ))

    # ---------------- 3. Window crunches ----------------
    windows: List[Dict[str, Any]] = []
    for div in divs:
        sr = config.get_scrimmage_rule(div.code)
        if sr is not None and sr.is_active():
            windows.append({
                "code": div.code, "kind": "scrimmage", "label": "scrimmages",
                "start": sr.window_start, "end": sr.window_end,
                "games": _games_needed(len(div.teams), int(sr.count)),
                "teams": len(div.teams), "per_team": int(sr.count),
                "slots": _scrimmage_window_slots(config, div, sr.window_start, sr.window_end),
            })
        for se in _non_standing_specials(config, div.code):
            windows.append({
                "code": div.code, "kind": "special", "label": se.event_name or "special games",
                "start": se.start_date, "end": se.end_date,
                "games": _games_needed(len(div.teams), 1),
                "teams": len(div.teams), "per_team": 1,
                "slots": _scrimmage_window_slots(config, div, se.start_date, se.end_date),
            })

    wuf = _UnionFind()
    for i in range(len(windows)):
        wuf.find(str(i))

    def _wfields(w: Dict[str, Any]) -> Set[str]:
        return {_fk(s["field"]) for s in w["slots"]} or {_fk(f) for f in div_map[w["code"]].game_fields}

    for i in range(len(windows)):
        for j in range(i + 1, len(windows)):
            if (_wfields(windows[i]) & _wfields(windows[j])
                    and windows[i]["start"] <= windows[j]["end"] and windows[j]["start"] <= windows[i]["end"]):
                wuf.union(str(i), str(j))
    wgroups: Dict[str, List[int]] = defaultdict(list)
    for i in range(len(windows)):
        wgroups[wuf.find(str(i))].append(i)

    game_dates_cache: Dict[str, Set[date]] = {}
    for idxs in wgroups.values():
        ws = [windows[i] for i in idxs]
        all_slots = [s for w in ws for s in w["slots"]]
        avail = _max_compatible_games(config, all_slots)
        ov_slots = []
        ov_field_names: Set[str] = set()
        if overflow_allowed:
            for w in ws:
                d_w = div_map[w["code"]]
                if d_w.overflow_game_fields:
                    w_ov = _scrimmage_window_slots(config, d_w, w["start"], w["end"], include_overflow=True)
                    ov_slots.extend(w_ov)
                    prim_low = {f.lower() for f in d_w.game_fields}
                    for sl in w_ov:
                        if sl["field"].lower() not in prim_low:
                            ov_field_names.add(sl["field"])
        avail_with_ov = _max_compatible_games(config, all_slots + ov_slots) if ov_slots else avail
        needed = sum(w["games"] for w in ws)
        all_scrim = all(w["kind"] == "scrimmage" for w in ws)
        start = min(w["start"] for w in ws)
        end = max(w["end"] for w in ws)
        span = _fmt_day(start) if start == end else f"{_fmt_day(start)}–{_fmt_day(end)}"
        fields = sorted({s["field"] for s in all_slots})
        parts = [
            f"{w['code']} {w['teams']} teams × {w['per_team']} "
            + ("scrimmage" if w["kind"] == "scrimmage" and w["per_team"] == 1 else w["label"])
            + f" = {w['games']} games"
            for w in ws
        ]
        # Official games that can only be played inside the window also use these slots.
        forced_games = 0
        forced_notes: List[str] = []
        for code in sorted({w["code"] for w in ws}):
            div = div_map[code]
            if code not in game_dates_cache:
                game_dates_cache[code] = {s["date"] for s in build_division_game_slots(config, div)}
            gdates = game_dates_cache[code]
            outside = len({d for d in gdates if not (start <= d <= end)})
            inside = len({d for d in gdates if start <= d <= end})
            if inside and int(div.target_games) > outside:
                per_team = int(div.target_games) - outside
                forced_games += _games_needed(len(div.teams), per_team)
                forced_notes.append(f"{code} at least {per_team}/team")
        needed_total = needed + forced_games
        sev = _severity(needed_total, avail)
        ov_note = ""
        eff_avail = avail
        if sev == IMPOSSIBLE and ov_slots and needed_total <= avail_with_ov:
            eff_avail = avail_with_ov
            sev = TIGHT
            ov_note = (
                f" Overflow game field(s) ({', '.join(sorted(ov_field_names))}) raise window capacity "
                f"from {avail} to {avail_with_ov} slots ({_pct(needed_total, avail_with_ov)} used)."
            )
        what = "Scrimmage window" if all_scrim else "Special-game window"
        label = "/".join(sorted({w["code"] for w in ws}))
        forced_txt = (f", plus official games that must fall in the window ({', '.join(forced_notes)})"
                      if forced_games else "")
        soft_txt = (" Scrimmages are a soft target, so the season can still be scheduled, but some teams would miss scrimmages."
                    if all_scrim else "")
        head = (f"{what} {span} for {label} on {', '.join(fields) or 'its fields'}: {needed} games needed "
                f"({'; '.join(parts)}){forced_txt}")
        if sev == IMPOSSIBLE:
            msg = f"{head}, but only {_plural(avail, 'game slot')} fit in the window — impossible as entered.{soft_txt}"
            fix = "Widen the window by a night or two, allow another field, or lower the count."
        elif sev == TIGHT:
            msg = (f"{head}, for {eff_avail} game slots ({_pct(needed_total, eff_avail)} used) — tight.{ov_note}")
            fix = "Overflow game field will absorb the extra game(s), or widen the window." if ov_note else "Widen the window or reserve window slots before practices are placed."
        else:
            msg = (f"{head}, for {avail} game slots ({_pct(needed_total, avail)} used) — OK on raw slots.")
            fix = ""
        report.findings.append(CapacityFinding(sev, "window", label, msg, fix, needed_total, avail, soft=all_scrim))

    # ---------------- 4. Practice slots per shared practice-field group ----------------
    puf = _UnionFind()
    prac_fields: Dict[str, Set[str]] = {d.code: {_fk(f) for f in d.practice_fields} for d in divs}
    for div in divs:
        sfs = sorted(prac_fields[div.code])
        for f in sfs:
            puf.find(f)
        for f in sfs[1:]:
            puf.union(sfs[0], f)
    pgroups: Dict[str, Dict[str, Any]] = {}
    for div in divs:
        if not prac_fields[div.code]:
            continue
        root = puf.find(sorted(prac_fields[div.code])[0])
        g = pgroups.setdefault(root, {"fields": set(), "leagues": []})
        g["fields"] |= prac_fields[div.code]
        g["leagues"].append(div.code)

    overflow_prac_allowed = bool(config.flex.active_overflow_practice_fields())
    game_slots_all: List[Dict[str, Any]] = []
    for div in divs:
        game_slots_all.extend(dict(s, league=div.code) for s in build_division_game_slots(config, div))

    for g in pgroups.values():
        leagues = g["leagues"]
        fields = g["fields"]
        pslots: List[Dict[str, Any]] = []
        needed = 0
        parts = []
        solo_fields = sorted(
            display.get(f, f) for f in fields if field_prefers_solo_practices(config, display.get(f, f))
        )
        overflow_extra = 0
        for code in leagues:
            div = div_map[code]
            ps = [s for s in build_division_practice_slots(config, div) if s["phase"] == "in"]
            pslots.extend(dict(s, league=code) for s in ps)
            if overflow_prac_allowed and div.overflow_practice_fields:
                for s in build_division_practice_slots(config, div, include_overflow=True):
                    if s.get("is_overflow") and s["phase"] == "in" and _fk(s["field"]) not in fields:
                        overflow_extra += TEAMS_PER_PRACTICE_SLOT
            sr = config.get_scrimmage_rule(code)
            scrims = int(sr.count) if sr is not None and sr.is_active() else 0
            per_team = int(div.target_inseason_practices) + scrims
            needed += len(div.teams) * per_team
            parts.append(
                f"{code} {len(div.teams)} teams × {per_team}"
                + (f" (incl. {scrims} scrimmage day{'s' if scrims != 1 else ''})" if scrims else "")
            )

        # Physical practice capacity: on each field-date keep a maximum set of
        # non-overlapping practice intervals (listed slots of different leagues can
        # overlap each other when practice durations exceed the gap between starts).
        by_fd_all: Dict[Tuple[date, str], List[Dict[str, Any]]] = defaultdict(list)
        seen_ps: Set[Tuple[date, str, int, int]] = set()
        for s in pslots:
            key = (s["date"], _fk(s["field"]), int(s["start"]), int(s["duration"]))
            if key in seen_ps:
                continue
            seen_ps.add(key)
            by_fd_all[key[:2]].append(s)
        def _count_nonoverlap(ivs: Iterable[Tuple[int, int]]) -> int:
            chosen: List[Tuple[int, int]] = []
            for st, du in sorted(set(ivs), key=lambda x: x[0] + x[1]):
                if all(st >= a + b or a >= st + du for a, b in chosen):
                    chosen.append((st, du))
            return len(chosen)

        align = bool(config.flex.active_practice_window_alignment())
        prac_iv: Dict[Tuple[date, str], Set[Tuple[int, int]]] = defaultdict(set)
        all_iv: Dict[Tuple[date, str], Set[Tuple[int, int]]] = defaultdict(set)
        for code in leagues:
            div = div_map[code]
            dur = int(div.practice_duration_min)
            if align:
                dur = min(dur, int(div.window_aligned_practice_duration()))
            for s in build_division_practice_slots(config, div, practice_duration_min=dur):
                if s["phase"] != "in" or _fk(s["field"]) not in fields:
                    continue
                k = (s["date"], _fk(s["field"]))
                prac_iv[k].add((int(s["start"]), dur))
                all_iv[k].add((int(s["start"]), dur))
        for gs in game_slots_all:
            if _fk(gs["field"]) in fields:
                all_iv[(gs["date"], _fk(gs["field"]))].add((int(gs["start"]), int(gs["duration"])))
        practice_capacity = sum(_count_nonoverlap(v) for v in prac_iv.values())
        event_capacity = sum(_count_nonoverlap(all_iv[k]) for k in set(all_iv) | set(prac_iv))
        slots_list = [None] * practice_capacity  # length used below

        games_on_fields = 0
        game_parts = []
        for div in divs:
            gf = {_fk(f) for f in div.game_fields}
            if not gf or not (gf & fields):
                continue
            share = len(gf & fields) / len(gf)
            lg = _games_needed(len(div.teams), int(div.target_games)) + _games_needed(
                len(div.teams), len(_non_standing_specials(config, div.code)))
            g_here = int(round(lg * share))
            if g_here:
                games_on_fields += g_here
                game_parts.append(f"{div.code} {g_here}")

        # Games can use event slots that practices cannot (e.g. a shorter game followed by
        # a practice). Only games beyond that extra room displace practice slots.
        extra_room = max(0, event_capacity - practice_capacity)
        slots_lost = min(practice_capacity, max(0, games_on_fields - extra_room))
        remaining_slots = max(0, len(slots_list) - slots_lost)
        avail = remaining_slots * TEAMS_PER_PRACTICE_SLOT
        field_names = ", ".join(sorted(display.get(f, f) for f in fields))
        label = f"{field_names} ({'/'.join(leagues)})"
        sev = _severity(needed, avail)
        note = ""
        if sev == IMPOSSIBLE and overflow_extra and needed <= avail + overflow_extra:
            sev = TIGHT
            note = f" Overflow practice fields add up to {overflow_extra} team-places if that flex lever is used."
        elif sev == IMPOSSIBLE and needed <= avail + TEAMS_PER_PRACTICE_SLOT:
            # Within one practice slot of the estimate (which apportions games across
            # shared fields); call it tight rather than impossible.
            sev = TIGHT
            note = " The estimate is within one practice slot of capacity, so this is reported as tight rather than impossible."
        solo_note = (
            f" Prefer Solo Practices is on for {', '.join(solo_fields)}, which lowers throughput toward "
            "1 team per slot if honored."
            if solo_fields else ""
        )
        base = (f"Practice fields {label}: about {needed} team-practices needed ({'; '.join(parts)}), counting "
                f"in-season targets; {len(slots_list)} non-overlapping practice slots × 2 teams = {len(slots_list) * 2}, minus about "
                f"{slots_lost} slot(s) taken by games on these fields ({', '.join(game_parts) or 'none'}) leaves "
                f"about {avail} team-places")
        if sev == IMPOSSIBLE:
            msg = f"{base} — impossible as entered.{note}{solo_note}"
            fix = "Add practice fields or slots, or lower practice targets."
        elif sev == TIGHT:
            msg = f"{base} ({_pct(needed, avail)} used) — tight.{note}{solo_note}"
            fix = "Expect practice shortfalls or overflow fields; consider more practice space."
        else:
            msg = f"{base} ({_pct(needed, avail)} used) — OK.{solo_note}"
            fix = ""
        report.findings.append(CapacityFinding(sev, "practice_slots", label, msg, fix, needed, avail))
        report.practice_field_groups.append({
            "fields": sorted(display.get(f, f) for f in fields),
            "leagues": list(leagues),
            "practice_slots": len(slots_list),
            "slots_lost_to_games": slots_lost,
            "team_places_available": avail,
            "team_practices_needed": needed,
            "prefer_solo_fields": solo_fields,
            "severity": sev,
        })
