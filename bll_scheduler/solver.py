"""
Generic, configuration-driven CP-SAT Little League scheduling engine.

Zero hardcoded division codes, dates, or field names. All rules, fields,
time windows, durations, blackouts, and ordered flex levers are read
strictly from SeasonConfig.

Solve stages:
  1) Games-only feasibility at descending parity-valid equal game counts
     (+ ordered overflow_game_fields flex lever if strict cannot reach target).
  2) Strict third-meeting sequencing (exact O(N^2 * D) Boolean chains;
     relaxes only if CP-SAT proves all-strict infeasible).
  3a) Equal preseason & in-season practices (symmetry-free team-slot model +
      allowed-date-only streak automaton + ordered practice flex levers:
      practice_window_alignment -> solo_practices_odd_leagues ->
      overflow_practice_fields).
  3c) Opponent diversity & 3rd+ meeting minimization.
  3d) Soft/flex "last event must be a game" minimization.
  4) Home/away orientation, chronological alternation (strict first, flex
     fallback only if proven infeasible), and H/A + early/late + field fairness.
  5) Open Time Slot generation for remaining primary capacity.
"""

from __future__ import annotations

import itertools
import os
from pathlib import Path
import re
import time
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

import pandas as pd
from ortools.sat.python import cp_model

from .validator import find_coach_conflicts
from .config import (
    DivisionConfig,
    SeasonConfig,
    format_time_str,
    parse_optional_date,
    parse_overflow_field_spec,
    time_to_minutes,
    get_min_game_spacing_minutes,
    field_prefers_solo_practices,
)


# Soft penalty per shared (2-team) practice slot on a field with Prefer Solo Practices = Yes.
PREFER_SOLO_PRACTICE_WEIGHT = 8
# Soft penalty per weeknight-rotation miss from the Soft and Flex Rules tab (Priority below Must).
SOFT_FLEX_WEEKNIGHT_WEIGHT = 60


@dataclass
class SolveResult:
    """Structured output from generate_schedule()."""
    schedule_df: pd.DataFrame
    solve_seconds: float
    stage_timings: Dict[str, float]
    flex_log: List[Dict[str, Any]]
    attrs: Dict[str, Any]
    # Pre-solve capacity check (runs before any CP-SAT stage; never blocks solving).
    capacity_report: Optional[Any] = None


def _safe_name(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9_]+", "_", str(s))


def _daterange(start: date, end: date) -> List[date]:
    if end < start:
        return []
    return [start + timedelta(days=i) for i in range((end - start).days + 1)]


def _is_weekend(d: date) -> bool:
    return d.weekday() >= 5


def _division_times_for_date(div: DivisionConfig, d: date, event_type: str) -> List[str]:
    if event_type == "Practice" and div.practice_times and not _is_weekend(d):
        return [format_time_str(t) for t in div.practice_times]
    if _is_weekend(d):
        src = div.weekend_game_times or div.weekday_game_times
    else:
        src = div.weekday_game_times or div.weekend_game_times
    return [format_time_str(t) for t in src]


def add_game_spacing_constraints(
    model: cp_model.CpModel,
    config: SeasonConfig,
    game_occs: Sequence[Tuple[str, Dict[str, Any], Any]],
) -> int:
    """Forbid two games on the same field and date whose start-to-start gap is below
    the configured minimum for (first league, second league).

    ``game_occs`` is a sequence of (division_code, game_slot, occupancy BoolVar).
    Returns the number of spacing constraints added.
    """
    matrix = getattr(config, "game_spacing_minutes", None)
    div_map = config.division_map()
    by_field_date: Dict[Tuple[date, str], List[Tuple[str, Dict[str, Any], Any]]] = defaultdict(list)
    for code, slot, occ in game_occs:
        by_field_date[(slot["date"], slot["field"])].append((code, slot, occ))

    added = 0
    for items in by_field_date.values():
        if len(items) < 2:
            continue
        for i in range(len(items)):
            for j in range(i + 1, len(items)):
                c1, s1, o1 = items[i]
                c2, s2, o2 = items[j]
                if o1 is o2:
                    continue
                if s1["start"] <= s2["start"]:
                    first, second = (c1, s1), (c2, s2)
                else:
                    first, second = (c2, s2), (c1, s1)
                gap = int(second[1]["start"]) - int(first[1]["start"])
                fdiv = div_map.get(first[0])
                fallback = int(fdiv.game_duration_min) if fdiv is not None else None
                required = get_min_game_spacing_minutes(first[0], second[0], matrix, game_length_minutes=fallback)
                if gap < required:
                    model.Add(o1 + o2 <= 1)
                    added += 1
    return added


def build_division_game_slots(
    config: SeasonConfig,
    div: DivisionConfig,
    include_overflow: bool = False,
    min_date: Optional[date] = None,
    include_field_minimums: bool = False,
) -> List[Dict[str, Any]]:
    """Build all legal game slots for a division."""
    dates_info = config.get_division_dates(div)
    start_d = dates_info["games_start"]
    if min_date is not None and min_date > start_d:
        start_d = min_date
    end_d = dates_info["last_game"]
    allowed_set = set(div.allowed_weekdays)
    primary_fields = list(div.game_fields)

    overflow_specs: List[Tuple[str, Optional[str]]] = []
    if include_overflow:
        for spec in div.overflow_game_fields:
            overflow_specs.append(parse_overflow_field_spec(spec))

    field_order_ranks: Dict[str, int] = {}
    field_min_extra_fields: List[str] = []
    if getattr(config, "soft_flex_rules", None):
        from .soft_flex import field_minimum_rules, game_field_order_for
        for idx_fo, fname in enumerate(game_field_order_for(config, div.code)):
            field_order_ranks[fname.lower()] = idx_fo
        if include_field_minimums:
            prim_low = {f.lower() for f in primary_fields}
            for fmr in field_minimum_rules(config):
                if fmr.applies_to(div.code) and fmr.field_name and fmr.field_name.lower() not in prim_low:
                    if fmr.field_name not in field_min_extra_fields:
                        field_min_extra_fields.append(fmr.field_name)

    zero_game_dwrs = [
        r for r in config.date_window_rules_for(div.code)
        if r.max_games_per_week is not None and int(r.max_games_per_week) == 0
    ]
    slots: List[Dict[str, Any]] = []
    for d in _daterange(start_d, end_d):
        if d.weekday() not in config.allowed_game_weekdays_for(div, d):
            continue
        if config.date_blocks_event(d, "Game", div.code):
            continue
        if any(r.matches_date(d) for r in zero_game_dwrs):
            continue
        times = _division_times_for_date(div, d, "Game")
        seen_ft: Set[Tuple[str, str]] = set()
        for t in times:
            st = time_to_minutes(t)
            for f in primary_fields:
                if (f, t) in seen_ft:
                    continue
                seen_ft.add((f, t))
                slots.append({
                    "date": d,
                    "time": t,
                    "start": st,
                    "duration": int(div.game_duration_min),
                    "field": f,
                    "is_overflow": False,
                    "is_field_min": False,
                    "field_min_tier": 0,
                    "field_order_rank": field_order_ranks.get(f.lower(), 0),
                })
        for fm_field in field_min_extra_fields:
            for t in times:
                if (fm_field, t) in seen_ft:
                    continue
                seen_ft.add((fm_field, t))
                st = time_to_minutes(t)
                slots.append({
                    "date": d,
                    "time": t,
                    "start": st,
                    "duration": int(div.game_duration_min),
                    "field": fm_field,
                    "is_overflow": False,
                    "is_field_min": True,
                    "field_min_tier": 1 if d.weekday() < 5 else 2,
                    "field_order_rank": field_order_ranks.get(fm_field.lower(), 0),
                })
        for ov_field, ov_time in overflow_specs:
            ov_times = [ov_time] if ov_time else times
            for t in ov_times:
                if (ov_field, t) in seen_ft:
                    continue
                seen_ft.add((ov_field, t))
                st = time_to_minutes(t)
                slots.append({
                    "date": d,
                    "time": t,
                    "start": st,
                    "duration": int(div.game_duration_min),
                    "field": ov_field,
                    "is_overflow": True,
                    "is_field_min": False,
                    "field_min_tier": 3,
                    "field_order_rank": field_order_ranks.get(ov_field.lower(), len(primary_fields)),
                })
    return slots


def build_division_practice_slots(
    config: SeasonConfig,
    div: DivisionConfig,
    practice_duration_min: Optional[int] = None,
    include_overflow: bool = False,
    min_date: Optional[date] = None,
) -> List[Dict[str, Any]]:
    """Build all legal practice slots (preseason and in-season) for a division."""
    dates_info = config.get_division_dates(div)
    start_d = dates_info["practice_start"]
    if min_date is not None and min_date > start_d:
        start_d = min_date
    end_d = dates_info["last_practice"]
    po_end = dates_info["practice_only_end"]
    allowed_set = set(div.allowed_weekdays)
    primary_fields = list(div.practice_fields)
    dur = int(practice_duration_min if practice_duration_min is not None else div.practice_duration_min)

    overflow_specs: List[Tuple[str, Optional[str]]] = []
    if include_overflow:
        for spec in div.overflow_practice_fields:
            overflow_specs.append(parse_overflow_field_spec(spec))

    zero_prac_dwrs = [
        r for r in config.date_window_rules_for(div.code)
        if r.max_practices_per_week is not None and int(r.max_practices_per_week) == 0
    ]
    slots: List[Dict[str, Any]] = []
    for d in _daterange(start_d, end_d):
        if d.weekday() not in allowed_set:
            continue
        if config.date_blocks_event(d, "Practice", div.code):
            continue
        if any(r.matches_date(d) for r in zero_prac_dwrs):
            continue
        phase = "pre" if d <= po_end else "in"
        times = _division_times_for_date(div, d, "Practice")
        seen_ft: Set[Tuple[str, str]] = set()
        for t in times:
            st = time_to_minutes(t)
            for f in primary_fields:
                if (f, t) in seen_ft:
                    continue
                seen_ft.add((f, t))
                slots.append({
                    "date": d,
                    "time": t,
                    "start": st,
                    "duration": dur,
                    "field": f,
                    "phase": phase,
                    "is_overflow": False,
                })
        for ov_field, ov_time in overflow_specs:
            ov_times = [ov_time] if ov_time else times
            for t in ov_times:
                if (ov_field, t) in seen_ft:
                    continue
                seen_ft.add((ov_field, t))
                st = time_to_minutes(t)
                slots.append({
                    "date": d,
                    "time": t,
                    "start": st,
                    "duration": dur,
                    "field": ov_field,
                    "phase": phase,
                    "is_overflow": True,
                })
    return slots


def build_open_slots(
    config: SeasonConfig,
    scheduled_rows: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """Generate Open Time Slot rows for unused primary game/practice field capacity."""
    occupied: Dict[Tuple[date, str], List[Tuple[int, int]]] = defaultdict(list)
    for row in scheduled_rows:
        if row.get("Type") == "Open Time Slot":
            continue
        d = row["Date"]
        f = row["Field"]
        st = time_to_minutes(row["Time"])
        dur = int(row.get("_duration_min", 90))
        occupied[(d, f)].append((st, st + dur))

    def _is_free(d: date, f: str, st: int, dur: int) -> bool:
        en = st + dur
        for a, b in occupied.get((d, f), []):
            if st < b and a < en:
                return False
        return True

    open_rows: List[Dict[str, Any]] = []
    seen: Set[Tuple[date, str, str]] = set()
    for div in config.divisions:
        dates_info = config.get_division_dates(div)
        allowed_set = set(div.allowed_weekdays)
        for d in _daterange(dates_info["practice_start"], max(dates_info["last_game"], dates_info["last_practice"])):
            if d.weekday() not in allowed_set:
                continue
            if config.date_blocks_event(d, "Game", div.code) and config.date_blocks_event(d, "Practice", div.code):
                continue
            times = _division_times_for_date(div, d, "Game")
            for f in div.game_fields:
                for t in times:
                    if (d, f, t) in seen:
                        continue
                    st = time_to_minutes(t)
                    if _is_free(d, f, st, int(div.game_duration_min)):
                        seen.add((d, f, t))
                        open_rows.append({
                            "Date": d,
                            "Day": d.strftime("%a"),
                            "Time": t,
                            "Field": f,
                            "League": div.code,
                            "Type": "Open Time Slot",
                            "Home": "",
                            "Away": "",
                        })
    return open_rows


_LOW_MEMORY_LIMIT_BYTES = 1024 * 1024 * 1024  # 1 GiB, covers Render Starter (512 MB)


def _cgroup_memory_limit_bytes() -> Optional[int]:
    """Return the container memory limit in bytes, or None when unlimited/unknown."""
    candidates = (
        Path("/sys/fs/cgroup/memory.max"),
        Path("/sys/fs/cgroup/memory/memory.limit_in_bytes"),
    )
    for path in candidates:
        try:
            raw = path.read_text(encoding="utf-8").strip()
        except OSError:
            continue
        if not raw or raw == "max":
            continue
        try:
            value = int(raw)
        except ValueError:
            continue
        # cgroup v1 reports a huge sentinel when no limit is set.
        if value <= 0 or value >= (1 << 60):
            continue
        return value
    return None


def _default_num_workers() -> int:
    """Choose CP-SAT workers, keeping memory low on small containers.

    BLL_SOLVER_WORKERS overrides everything. Otherwise a cgroup memory limit
    of 1 GiB or less, or a Render host whose limit cannot be read, uses 1 worker
    because CP-SAT copies the model for each worker. Containers with up to 2 GiB use at most 2 workers.
    """
    raw = os.environ.get("BLL_SOLVER_WORKERS", "").strip()
    if raw:
        try:
            return max(1, int(raw))
        except ValueError:
            pass
    limit = _cgroup_memory_limit_bytes()
    if limit is not None and limit <= _LOW_MEMORY_LIMIT_BYTES:
        return 1
    # Render Standard (2 GB) can exhaust memory with the unrestricted worker count.
    if limit is not None and limit <= 2 * 1024 * 1024 * 1024:
        return max(1, min(2, os.cpu_count() or 4))
    if limit is None and os.environ.get("RENDER", "").strip():
        return 1
    return max(1, min(8, os.cpu_count() or 4))


def _make_solver(max_time_sec: float, num_workers: Optional[int] = None) -> cp_model.CpSolver:
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = float(max_time_sec)
    solver.parameters.random_seed = 42
    cap = _default_num_workers()
    if num_workers is None:
        chosen = cap
    else:
        chosen = min(max(1, int(num_workers)), cap)
    solver.parameters.num_search_workers = chosen
    return solver


def _release_solver_memory() -> None:
    """Collect cyclic garbage after finished CP-SAT models are dropped."""
    import gc
    gc.collect()


def _add_hint_from_solver(
    model: cp_model.CpModel,
    prev_solver: Optional[cp_model.CpSolver],
    prev_ctx: Optional[Dict[str, Any]],
    new_ctx: Dict[str, Any],
) -> None:
    if prev_solver is None or prev_ctx is None:
        return
    prev_fixed_games = prev_ctx.get("fixed_games")
    for key, new_var in new_ctx.get("game_vars", {}).items():
        if prev_fixed_games is not None:
            model.AddHint(new_var, 1 if key in prev_fixed_games else 0)
            continue
        old_var = prev_ctx.get("game_vars", {}).get(key)
        if old_var is not None:
            try:
                model.AddHint(new_var, int(prev_solver.Value(old_var)))
            except Exception:
                pass
    for key, new_var in new_ctx.get("team_prac_vars", {}).items():
        old_var = prev_ctx.get("team_prac_vars", {}).get(key)
        if old_var is not None:
            try:
                model.AddHint(new_var, int(prev_solver.Value(old_var)))
            except Exception:
                pass
    # Hint pair_date_meet & compute an exact alternating H/A orientation hint for Stage 4
    meet_vals: Dict[Tuple[str, int, date], int] = {}
    for key, new_var in new_ctx.get("pair_date_meet", {}).items():
        old_var = prev_ctx.get("pair_date_meet", {}).get(key)
        if old_var is not None:
            try:
                mv = int(prev_solver.Value(old_var))
                model.AddHint(new_var, mv)
                meet_vals[key] = mv
            except Exception:
                pass
    hi_map = new_ctx.get("pair_date_home_i", {})
    if hi_map and meet_vals:
        by_pair: Dict[Tuple[str, int], List[date]] = defaultdict(list)
        for (code, pidx, dt), mv in meet_vals.items():
            if mv == 1:
                by_pair[(code, pidx)].append(dt)
        hi_assigned: Dict[Tuple[str, int, date], int] = {}
        team_ha_bal: Dict[Tuple[str, int], int] = defaultdict(int)
        for (code, pidx), dts in by_pair.items():
            dts.sort()
            # Alternate chronologically: start with 1 or 0 to balance simple parity
            first_hi = 1 if (pidx % 2 == 0) else 0
            for idx_d, dt in enumerate(dts):
                hi_assigned[(code, pidx, dt)] = first_hi if (idx_d % 2 == 0) else (1 - first_hi)
        for key, new_hi in hi_map.items():
            model.AddHint(new_hi, hi_assigned.get(key, 0))


def _schedule_rice_day_rows(config: SeasonConfig) -> List[Dict[str, Any]]:
    """Build non-standing Exhibition rows for Rice Day when enabled and in-season."""
    rice_dates = sorted(config.rice_day_active_dates())
    if not rice_dates:
        return []
    rd = config.rice_day
    rows: List[Dict[str, Any]] = []
    start_base = time_to_minutes(rd.start_time)
    for div in config.divisions:
        if not rd.league or div.code.strip().upper() != rd.league.strip().upper():
            continue
        teams = list(div.teams)
        if len(teams) < 2:
            continue
        n_games = len(teams) // 2
        step_min = int(div.game_duration_min) + int(rd.minutes_between_games)
        # Distribute games across rice_dates (single day -> all games on start_date)
        per_day_idx: Dict[date, int] = defaultdict(int)
        for g_idx in range(n_games):
            dt = rice_dates[g_idx % len(rice_dates)]
            slot_num = per_day_idx[dt]
            per_day_idx[dt] += 1
            st_min = start_base + slot_num * step_min
            hh, mm = divmod(st_min, 60)
            suffix = "am" if hh < 12 else "pm"
            h12 = hh % 12 or 12
            t_str = f"{h12}:{mm:02d}{suffix}"
            rows.append({
                "Date": dt,
                "Day": dt.strftime("%a"),
                "Time": t_str,
                "Field": rd.field_name,
                "League": div.code,
                "Type": "Exhibition",
                "Home": teams[2 * g_idx],
                "Away": teams[2 * g_idx + 1],
                "Event": "Rice Day",
                "Counts Toward Standings": "No",
                "_duration_min": int(div.game_duration_min),
            })
    return rows



def _scrimmage_anchor_date(task: Dict[str, Any], div: Any) -> Optional[date]:
    """Earliest in-window date on the league's earliest allowed weekday."""
    allowed = sorted(set(div.allowed_weekdays))
    if not allowed:
        return task.get("start")
    first_wd = allowed[0]
    d = task["start"]
    end = task["end"]
    while d <= end:
        if d.weekday() == first_wd:
            return d
        d += timedelta(days=1)
    return task.get("start")


def _schedule_non_standing_games(
    config: SeasonConfig,
    existing_rows: List[Dict[str, Any]],
    time_limit_sec: float = 15.0,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """
    Soft CP-SAT pass for:
      1. Pre-season scrimmages (active ScrimmageRule with count > 0 and explicit window)
      2. Non-standing Special Events (Exhibition, or Game with Counts Toward Standings = No)

    Always respects existing_rows (no field overlap, no team double-booking on the same day,
    and full 5x5 game spacing matrix against both existing and new games). Strictly soft so
    it can never make the season infeasible; returns (new_rows, scrimmage_shortfalls).
    """
    div_map = config.division_map()

    # Build list of non-standing scheduling tasks:
    # Each task = (task_id, div_code, kind, event_name, win_start, win_end, target_per_team, restrict_weekdays)
    tasks: List[Dict[str, Any]] = []
    for d in config.divisions:
        sr = config.get_scrimmage_rule(d.code)
        if sr is not None and sr.is_active():
            tasks.append({
                "task_id": f"scrim_{d.code}",
                "code": d.code,
                "type": "Scrimmage",
                "event_name": "Pre-Season Scrimmage",
                "start": sr.window_start,
                "end": sr.window_end,
                "target": int(sr.count),
                # Scrimmages are soft, non-standing events: use any open slot in the configured window,
                # regardless of the league's regular weekdays or official games start date.
                "restrict_weekdays": False,
            })
        for se_idx, se in enumerate(config.active_special_events_for(d.code)):
            if se.event_type == "Exhibition" or (se.event_type == "Game" and not se.counts_toward_standings):
                tasks.append({
                    "task_id": f"se_{d.code}_{se_idx}",
                    "code": d.code,
                    "type": "Exhibition" if se.event_type == "Exhibition" else "Game",
                    "event_name": se.event_name,
                    "start": se.start_date,
                    "end": se.end_date,
                    "target": 1,
                    "restrict_weekdays": False,
                })

    if not tasks:
        return [], []

    # Index existing events for conflict, spacing & Fri-late -> Sat-early rest checks
    existing_team_dates: Set[Tuple[str, date]] = set()
    existing_team_fri_late: Set[Tuple[str, date]] = set()
    existing_team_sat_early: Set[Tuple[str, date]] = set()
    existing_field_intervals: Dict[Tuple[date, str], List[Tuple[int, int, str, str]]] = defaultdict(list)
    for r in existing_rows:
        dt = r["Date"]
        t_norm = format_time_str(r["Time"])
        st = time_to_minutes(r["Time"])
        dur = int(r.get("_duration_min") or 90)
        r_div = div_map.get(r["League"])
        r_late = {format_time_str(x) for x in r_div.late_times} if r_div else set()
        r_early = {format_time_str(x) for x in r_div.early_times} if r_div else set()
        existing_field_intervals[(dt, r["Field"])].append((st, st + dur, r["League"], r["Type"]))
        for tm_key in ("Home", "Away"):
            tm = r.get(tm_key)
            if tm:
                existing_team_dates.add((tm, dt))
                if dt.weekday() == 4 and t_norm in r_late:
                    existing_team_fri_late.add((tm, dt))
                if dt.weekday() == 5 and t_norm in r_early:
                    existing_team_sat_early.add((tm, dt))

    spacing_matrix = config.game_spacing_minutes or default_game_spacing_minutes()

    model = cp_model.CpModel()
    phys_intervals: Dict[Tuple[date, str], List[cp_model.IntervalVar]] = defaultdict(list)
    new_game_occs: List[Tuple[str, Dict[str, Any], Any]] = []
    team_date_new_vars: Dict[Tuple[str, date], List[cp_model.IntVar]] = defaultdict(list)
    task_vars: Dict[str, Dict[Tuple[int, int], cp_model.IntVar]] = {}
    task_slots: Dict[str, List[Dict[str, Any]]] = {}
    task_pairs: Dict[str, List[Tuple[int, int]]] = {}
    team_task_counts: Dict[Tuple[str, str], cp_model.IntVar] = {}
    obj_terms: List[Any] = []

    for task in tasks:
        tid = task["task_id"]
        code = task["code"]
        div = div_map[code]
        teams = div.teams
        n = len(teams)
        if n < 2:
            continue
        pairs = [(i, j) for i in range(n) for j in range(i + 1, n)]
        task_pairs[tid] = pairs

        # Build candidate slots in [start, end]
        cand_dates = [
            d for d in _daterange(task["start"], task["end"])
            if not config.date_blocks_event(d, "Game", code, include_special_blocks=False)
        ]
        if task["restrict_weekdays"]:
            allowed = set(div.allowed_weekdays)
            wk_dates = [d for d in cand_dates if d.weekday() in allowed]
            if wk_dates:
                cand_dates = wk_dates

        cand_fields: List[Tuple[str, bool, int]] = [(f, False, idx_f) for idx_f, f in enumerate(div.game_fields)]
        if config.flex.active_overflow_game_fields():
            for idx_ov, spec in enumerate(div.overflow_game_fields):
                ov_f, _ = parse_overflow_field_spec(spec)
                if ov_f and all(ov_f.lower() != cf[0].lower() for cf in cand_fields):
                    cand_fields.append((ov_f, True, len(div.game_fields) + idx_ov))

        slots: List[Dict[str, Any]] = []
        for d in cand_dates:
            times = _division_times_for_date(div, d, "Game")
            seen_ft: Set[Tuple[str, str]] = set()
            for t in times:
                st = time_to_minutes(t)
                dur = int(div.game_duration_min)
                end_min = st + dur
                for f, is_ov, f_rank in cand_fields:
                    if (f, t) in seen_ft:
                        continue
                    seen_ft.add((f, t))
                    # Check overlap and game spacing against existing_rows on (d, f)
                    conflict = False
                    for est, eend, elg, etype in existing_field_intervals.get((d, f), []):
                        if st < eend and est < end_min:
                            conflict = True
                            break
                        if etype in ("Game", "Scrimmage", "Exhibition"):
                            if st <= est:
                                req = get_min_game_spacing_minutes(code, elg, spacing_matrix, game_length_minutes=dur)
                                if (est - st) < req:
                                    conflict = True
                                    break
                            else:
                                ediv = div_map.get(elg)
                                ef = int(ediv.game_duration_min) if ediv else None
                                req = get_min_game_spacing_minutes(elg, code, spacing_matrix, game_length_minutes=ef)
                                if (st - est) < req:
                                    conflict = True
                                    break
                    if not conflict:
                        slots.append({
                            "date": d,
                            "time": t,
                            "start": st,
                            "duration": dur,
                            "field": f,
                            "is_overflow": is_ov,
                            "field_order_rank": f_rank,
                        })
        task_slots[tid] = slots
        tvars: Dict[Tuple[int, int], cp_model.IntVar] = {}
        task_vars[tid] = tvars
        if not slots:
            continue

        slot_vars: Dict[int, List[cp_model.IntVar]] = defaultdict(list)
        team_vars: Dict[str, List[cp_model.IntVar]] = defaultdict(list)
        pair_vars: Dict[int, List[cp_model.IntVar]] = defaultdict(list)

        div_early = {format_time_str(x) for x in div.early_times}
        div_late = {format_time_str(x) for x in div.late_times}
        for sidx, sl in enumerate(slots):
            dt = sl["date"]
            is_sat_early = (dt.weekday() == 5 and format_time_str(sl["time"]) in div_early)
            is_fri_late = (dt.weekday() == 4 and format_time_str(sl["time"]) in div_late)
            for pidx, (i, j) in enumerate(pairs):
                ti, tj = teams[i], teams[j]
                if (ti, dt) in existing_team_dates or (tj, dt) in existing_team_dates:
                    continue
                if is_sat_early and ((ti, dt - timedelta(days=1)) in existing_team_fri_late or (tj, dt - timedelta(days=1)) in existing_team_fri_late):
                    continue
                if is_fri_late and ((ti, dt + timedelta(days=1)) in existing_team_sat_early or (tj, dt + timedelta(days=1)) in existing_team_sat_early):
                    continue
                v = model.NewBoolVar(f"ns_{_safe_name(tid)}_{pidx}_{sidx}")
                tvars[(pidx, sidx)] = v
                slot_vars[sidx].append(v)
                team_vars[ti].append(v)
                team_vars[tj].append(v)
                pair_vars[pidx].append(v)
                team_date_new_vars[(ti, dt)].append(v)
                team_date_new_vars[(tj, dt)].append(v)

        for sidx, sl in enumerate(slots):
            sv = slot_vars.get(sidx)
            if not sv:
                continue
            occ = model.NewBoolVar(f"nsocc_{_safe_name(tid)}_{sidx}")
            model.Add(sum(sv) == occ)
            new_game_occs.append((code, sl, occ))
            iv = model.NewOptionalIntervalVar(
                sl["start"], sl["duration"], sl["start"] + sl["duration"],
                occ, f"nsiv_{_safe_name(tid)}_{sidx}",
            )
            phys_intervals[(sl["date"], sl["field"])].append(iv)

        # At most 1 meeting per pair within the same task (distinct opponents preferred)
        for pidx, pvs in pair_vars.items():
            if len(pvs) > 1:
                model.Add(sum(pvs) <= 1)

        # Team count <= target, maximize total scheduled + min team count for fairness
        tgt = int(task["target"])
        min_cnt = model.NewIntVar(0, tgt, f"nsmin_{_safe_name(tid)}")
        for t in teams:
            cv = model.NewIntVar(0, tgt, f"nscnt_{_safe_name(tid)}_{_safe_name(t)}")
            tv = team_vars.get(t, [])
            model.Add(cv == (sum(tv) if tv else 0))
            model.Add(min_cnt <= cv)
            team_task_counts[(tid, t)] = cv
            obj_terms.append(100 * cv)
        obj_terms.append(50 * min_cnt)

    # Softly prefer regular league days without restricting scrimmages to them.
    scrim_rest: Dict[Tuple[str, str, date, str], List[Any]] = defaultdict(list)
    for task in tasks:
        tid = task["task_id"]
        code = task["code"]
        div = div_map[code]
        early = {format_time_str(x) for x in div.early_times}
        late = {format_time_str(x) for x in div.late_times}
        for (pidx, sidx), v in task_vars.get(tid, {}).items():
            sl = task_slots[tid][sidx]
            dt = sl["date"]
            tm = format_time_str(sl["time"])
            if task["type"] == "Scrimmage" and dt.weekday() not in set(div.allowed_weekdays):
                obj_terms.append(-1 * v)
            if task["type"] == "Scrimmage":
                # Prefer the earliest in-window date on the league's earliest allowed
                # weekday (Mon 2/8 for AL). Later window dates come next, earliest
                # first; dates before that anchor come after those, nearest first.
                # Overflow is penalized more than any short-window date penalty, so a
                # primary/secondary field on another night beats overflow earlier.
                anchor = _scrimmage_anchor_date(task, div)
                if anchor is not None:
                    if dt >= anchor:
                        date_pen = (dt - anchor).days
                    else:
                        date_pen = 20 + (anchor - dt).days
                    if date_pen:
                        obj_terms.append(-2 * int(date_pen) * v)
                if dt.weekday() >= 5:
                    obj_terms.append(-8 * v)
            if sl.get("is_overflow"):
                obj_terms.append(-60 * v)
            elif sl.get("field_order_rank", 0) > 0:
                obj_terms.append(-1 * int(sl["field_order_rank"]) * v)
            i, j = task_pairs[tid][pidx]
            for team in (div.teams[i], div.teams[j]):
                if dt.weekday() == 4 and tm in late:
                    scrim_rest[(code, team, dt, "fri")].append(v)
                elif dt.weekday() == 5 and tm in early:
                    scrim_rest[(code, team, dt, "sat")].append(v)
    for (code, team, dt, kind), fri_vars in scrim_rest.items():
        if kind == "fri":
            sat_vars = scrim_rest.get((code, team, dt + timedelta(days=1), "sat"), [])
            if sat_vars:
                model.Add(sum(fri_vars) + sum(sat_vars) <= 1)

    # Dated Saturday assignments also apply to scrimmages and special events.
    if getattr(config, "soft_flex_rules", None):
        from .soft_flex import saturday_window_assignments
        for ns_code, ns_slot, ns_occ in new_game_occs:
            ns_day = ns_slot["date"]
            if ns_day.weekday() != 5:
                continue
            for la, lb, fa, fb, pri in saturday_window_assignments(config, ns_day):
                wrong_field = fb if ns_code == la else fa if ns_code == lb else None
                ns_field = ns_slot["field"].strip().lower()
                if wrong_field and ns_field == wrong_field.strip().lower():
                    if pri == "Must":
                        model.Add(ns_occ == 0)
                    else:
                        # Lower than the value of placing a game, so a full field may spill over.
                        obj_terms.append(-10 * ns_occ)
                elif wrong_field and ns_field not in {fa.strip().lower(), fb.strip().lower()}:
                    # Prefer the pair's other field before a third field when spilling.
                    obj_terms.append(-10 * ns_occ)

    # At most 1 new event per team per day across all tasks
    for vs in team_date_new_vars.values():
        if len(vs) > 1:
            model.Add(sum(vs) <= 1)

    # Physical no-overlap & game spacing across all new non-standing games
    for ivs in phys_intervals.values():
        if len(ivs) > 1:
            model.AddNoOverlap(ivs)
    add_game_spacing_constraints(model, config, new_game_occs)

    if obj_terms:
        model.Maximize(sum(obj_terms))
    solver = _make_solver(time_limit_sec, num_workers=4)
    status = solver.Solve(model)

    new_rows: List[Dict[str, Any]] = []
    shortfalls: List[Dict[str, Any]] = []
    if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        for task in tasks:
            tid = task["task_id"]
            code = task["code"]
            div = div_map[code]
            teams = div.teams
            pairs = task_pairs.get(tid, [])
            slots = task_slots.get(tid, [])
            tvars = task_vars.get(tid, {})
            sched_by_team: Dict[str, int] = {t: 0 for t in teams}
            for (pidx, sidx), v in tvars.items():
                if solver.Value(v) == 1:
                    i, j = pairs[pidx]
                    sl = slots[sidx]
                    ti, tj = teams[i], teams[j]
                    sched_by_team[ti] += 1
                    sched_by_team[tj] += 1
                    new_rows.append({
                        "Date": sl["date"],
                        "Day": sl["date"].strftime("%a"),
                        "Time": sl["time"],
                        "Field": sl["field"],
                        "League": code,
                        "Type": task["type"],
                        "Home": ti,
                        "Away": tj,
                        "Event": task["event_name"],
                        "Counts Toward Standings": "No",
                        "_duration_min": int(sl["duration"]),
                    })
            if task["type"] == "Scrimmage":
                tgt = int(task["target"])
                for t in teams:
                    got = sched_by_team[t]
                    if got < tgt:
                        shortfalls.append({
                            "league": code,
                            "team": t,
                            "target": tgt,
                            "scheduled": got,
                            "shortfall": tgt - got,
                        })
    else:
        for task in tasks:
            if task["type"] == "Scrimmage":
                code = task["code"]
                tgt = int(task["target"])
                for t in div_map[code].teams:
                    shortfalls.append({
                        "league": code,
                        "team": t,
                        "target": tgt,
                        "scheduled": 0,
                        "shortfall": tgt,
                    })

    return new_rows, shortfalls


def generate_schedule(
    config: SeasonConfig,
    stage_time_limit_sec: float = 120.0,
    polish_time_limit_sec: float = 45.0,
) -> SolveResult:
    """
    Solve a full Little League season schedule from a generic SeasonConfig.
    """
    from .config import max_touches_errors, migrate_weekly_touches
    migrate_weekly_touches(config)
    config.validate_or_raise()
    touch_errors = max_touches_errors(config)
    if touch_errors:
        raise ValueError("Invalid SeasonConfig:\n - " + "\n - ".join(touch_errors))
    t_total_start = time.perf_counter()
    # First thing the model checks: quick counting-only capacity pre-check.
    from .capacity import check_capacity
    capacity_report = check_capacity(config)
    stage_timings: Dict[str, float] = {"capacity_check": capacity_report.runtime_seconds}
    flex_log: List[Dict[str, Any]] = []

    divs: List[DivisionConfig] = list(config.divisions)
    div_map: Dict[str, DivisionConfig] = {d.code: d for d in divs}
    div_codes: List[str] = [d.code for d in divs]
    pairs_by_div: Dict[str, List[Tuple[int, int]]] = {
        d.code: list(itertools.combinations(range(len(d.teams)), 2))
        for d in divs
    }

    # Mutable slot tables (strict primary first; flex levers only rebuild affected divisions)
    active_overflow_game_divs: Set[str] = set()
    active_overflow_prac_divs: Set[str] = set()
    active_solo_prac_divs: Set[str] = {d.code for d in divs if d.allow_solo_practices}
    active_prac_durations: Dict[str, int] = {d.code: int(d.practice_duration_min) for d in divs}

    game_slots: Dict[str, List[Dict[str, Any]]] = {}
    prac_slots: Dict[str, List[Dict[str, Any]]] = {}

    active_field_min_divs: Set[str] = set()

    def _rebuild_game_slots(code: str) -> None:
        game_slots[code] = build_division_game_slots(
            config,
            div_map[code],
            include_overflow=(code in active_overflow_game_divs),
            include_field_minimums=(code in active_field_min_divs),
        )

    def _rebuild_prac_slots(code: str) -> None:
        prac_slots[code] = build_division_practice_slots(
            config,
            div_map[code],
            practice_duration_min=active_prac_durations[code],
            include_overflow=(code in active_overflow_prac_divs),
        )

    for code in div_codes:
        _rebuild_game_slots(code)
        _rebuild_prac_slots(code)

    # -----------------------------------------------------------------------
    # Stage 1: Parity-valid maximum equal games per division
    # -----------------------------------------------------------------------
    def _upper_bound_games(code: str) -> int:
        d = div_map[code]
        n = len(d.teams)
        slots = game_slots[code]
        gdates = sorted({s["date"] for s in slots})
        by_slot_cap = (2 * len(slots)) // n if n else 0
        by_date_cap = len(gdates)
        ub = min(int(d.target_games), by_slot_cap, by_date_cap)
        if n % 2 == 1 and ub % 2 == 1:
            ub -= 1
        return max(0, ub)

    def _valid_game_counts(code: str) -> List[int]:
        n = len(div_map[code].teams)
        ub = _upper_bound_games(code)
        step = 2 if (n % 2 == 1) else 1
        return list(range(ub, -1, -step))

    def _solve_games_only_feasibility(counts: Dict[str, int]) -> Tuple[bool, Optional[cp_model.CpSolver]]:
        model = cp_model.CpModel()
        phys_intervals: Dict[Tuple[date, str], List[cp_model.IntervalVar]] = defaultdict(list)
        s1_game_occs: List[Tuple[str, Dict[str, Any], Any]] = []

        for code in div_codes:
            d = div_map[code]
            n = len(d.teams)
            g_eq = counts[code]
            slots = game_slots[code]
            if g_eq == 0:
                continue
            total_games_needed = (n * g_eq) // 2
            occ_by_date: Dict[date, List[cp_model.IntVar]] = defaultdict(list)
            all_occ: List[cp_model.IntVar] = []
            for sidx, s in enumerate(slots):
                occ = model.NewBoolVar(f"s1_{_safe_name(code)}_{sidx}")
                all_occ.append(occ)
                occ_by_date[s["date"]].append(occ)
                iv = model.NewOptionalIntervalVar(
                    s["start"], s["duration"], s["start"] + s["duration"],
                    occ, f"s1iv_{_safe_name(code)}_{sidx}",
                )
                phys_intervals[(s["date"], s["field"])].append(iv)
            model.Add(sum(all_occ) == total_games_needed)
            s1_game_occs.extend((code, s, occ) for s, occ in zip(slots, all_occ))
            for dt, ovars in occ_by_date.items():
                model.Add(sum(ovars) <= n // 2)

            # Optional Date-Window Rules: weekly game caps (aggregate check in Stage 1)
            for dwr in config.date_window_rules_for(code):
                if dwr.max_games_per_week is None:
                    continue
                by_wk: Dict[Tuple[int, int], List[cp_model.IntVar]] = defaultdict(list)
                for idx_s, sl in enumerate(slots):
                    if dwr.matches_date(sl["date"]):
                        iso = sl["date"].isocalendar()
                        by_wk[(iso[0], iso[1])].append(all_occ[idx_s])
                for wvars in by_wk.values():
                    if wvars:
                        model.Add(2 * sum(wvars) <= n * int(dwr.max_games_per_week))

            # Fri-late -> Sat-early team capacity check at aggregate level
            late_set = {format_time_str(t) for t in d.late_times}
            early_set = {format_time_str(t) for t in d.early_times}
            for dt in sorted(occ_by_date.keys()):
                if dt.weekday() == 4:
                    sat = dt + timedelta(days=1)
                    if sat in occ_by_date:
                        fri_late = [all_occ[i] for i, s in enumerate(slots) if s["date"] == dt and s["time"] in late_set]
                        sat_early = [all_occ[i] for i, s in enumerate(slots) if s["date"] == sat and s["time"] in early_set]
                        if fri_late and sat_early:
                            model.Add(2 * sum(fri_late) + 2 * sum(sat_early) <= n)

        for ivs in phys_intervals.values():
            if len(ivs) > 1:
                model.AddNoOverlap(ivs)
        add_game_spacing_constraints(model, config, s1_game_occs)

        solver = _make_solver(min(30.0, stage_time_limit_sec), num_workers=4)
        status = solver.Solve(model)
        return status in (cp_model.OPTIMAL, cp_model.FEASIBLE), solver

    def _run_stage1() -> Dict[str, int]:
        candidates = {code: _valid_game_counts(code) for code in div_codes}
        best_counts = {code: candidates[code][0] for code in div_codes}
        ok, _ = _solve_games_only_feasibility(best_counts)
        if ok:
            return best_counts
        # Greedy/exact search over descending total team-games
        combos = list(itertools.product(*[candidates[c] for c in div_codes]))
        combos.sort(
            key=lambda vec: (
                sum(vec[i] * len(div_map[div_codes[i]].teams) for i in range(len(div_codes))),
                sum(vec),
            ),
            reverse=True,
        )
        for vec in combos:
            cand = {div_codes[i]: vec[i] for i in range(len(div_codes))}
            ok, _ = _solve_games_only_feasibility(cand)
            if ok:
                return cand
        return {code: 0 for code in div_codes}

    t1 = time.perf_counter()
    solved_games = _run_stage1()

    # Ordered Flex Lever 1: Overflow game fields ONLY for divisions short of target
    if config.flex.active_overflow_game_fields():
        short_divs = [
            c for c in div_codes
            if solved_games[c] < div_map[c].target_games and div_map[c].overflow_game_fields
        ]
        if short_divs:
            prev_games = dict(solved_games)
            for c in short_divs:
                active_overflow_game_divs.add(c)
                _rebuild_game_slots(c)
            flexed_games = _run_stage1()
            for c in short_divs:
                if flexed_games[c] > prev_games[c]:
                    flex_log.append({
                        "lever": "overflow_game_fields",
                        "division": c,
                        "fields": list(div_map[c].overflow_game_fields),
                        "strict_games": prev_games[c],
                        "flexed_games": flexed_games[c],
                    })
                else:
                    # Didn't help this division — turn overflow back off
                    active_overflow_game_divs.discard(c)
                    _rebuild_game_slots(c)
            solved_games = _run_stage1()
    stage_timings["stage1_games"] = round(time.perf_counter() - t1, 3)

    # Activate named-field minimum candidate slots (e.g. a league's named-field minimum) AFTER Stage 1 so
    # home leagues' official game counts are already locked and cannot be reduced.
    if getattr(config, "soft_flex_rules", None):
        from .soft_flex import field_minimum_rules
        for _fmr in field_minimum_rules(config):
            for _code in div_codes:
                if _fmr.applies_to(_code):
                    active_field_min_divs.add(_code)
                    if div_map[_code].overflow_game_fields and config.flex.active_overflow_game_fields():
                        active_overflow_game_divs.add(_code)
                    _rebuild_game_slots(_code)

    # -----------------------------------------------------------------------
    # Shared Core Model Builder (Stages 2, 3a, 3c, 3d, 4)
    # -----------------------------------------------------------------------
    def _build_model(
        *,
        include_practices: bool = False,
        include_third_meeting: bool = True,
        strict_fixed: Optional[Dict[str, bool]] = None,
        include_orientation: bool = False,
        ha_alternation_strict: bool = True,
        include_last_event_game: bool = False,
        fixed_pre_practices: Optional[Dict[str, int]] = None,
        fixed_in_practices: Optional[Dict[str, int]] = None,
        fixed_overflow_game_cap: Optional[Dict[str, int]] = None,
        fixed_games: Optional[Set[Tuple[str, int, int]]] = None,
        locked_external_rows: Optional[List[Dict[str, Any]]] = None,
    ) -> Tuple[cp_model.CpModel, Dict[str, Any]]:
        model = cp_model.CpModel()
        ctx: Dict[str, Any] = {
            "game_vars": {},
            "pair_count_vars": {},
            "pair_used_vars": {},
            "pair_date_vars": defaultdict(list),
            "pair_date_meet": {},
            "pair_date_home_i": {},
            "team_date_game_vars": defaultdict(list),
            "team_game_vars": defaultdict(list),
            "early_game_vars": defaultdict(list),
            "late_game_vars": defaultdict(list),
            "field_game_vars": defaultdict(list),
            "strict_flags": {},
            "premature_third_vars": [],
            "third_meeting_excess": [],
            "overflow_game_occ_by_div": defaultdict(list),
            "overflow_prac_occ_by_div": defaultdict(list),
            "ha_alt_violation_vars": [],
            "team_prac_vars": {},
            "prac_slot_occ": {},
            "pre_prac_count": {},
            "in_prac_count": {},
            "last_event_practice_vars": {},
            "physical_intervals": defaultdict(list),
            # Soft Prefer Solo Practices: shared (2-team) practice slots on flagged fields
            "prefer_solo_shared_vars": [],
            "game_slot_occs": [],
            "home_count_vars": {},
            "away_count_vars": {},
            "fixed_games": fixed_games,
        }
        fixed_field_intervals: Dict[Tuple[date, str], List[Tuple[int, int]]] = defaultdict(list)
        fixed_team_game_dates: Dict[Tuple[str, str], Set[date]] = defaultdict(set)
        fixed_team_late_fri: Dict[Tuple[str, str], Set[date]] = defaultdict(set)
        fixed_team_early_sat: Dict[Tuple[str, str], Set[date]] = defaultdict(set)
        fixed_pair_dates: Dict[Tuple[str, int], List[date]] = defaultdict(list)
        ext_field_intervals: Dict[Tuple[date, str], List[Tuple[int, int]]] = defaultdict(list)
        ext_team_dates: Dict[Tuple[str, str], Set[date]] = defaultdict(set)
        ext_team_late_fri: Dict[Tuple[str, str], Set[date]] = defaultdict(set)
        ext_team_early_sat: Dict[Tuple[str, str], Set[date]] = defaultdict(set)
        if locked_external_rows:
            for er in locked_external_rows:
                e_dt = er["Date"]
                e_st = time_to_minutes(er["Time"])
                e_dur = int(er.get("_duration_min") or 90)
                e_code = er["League"]
                e_div = div_map.get(e_code)
                e_early = {format_time_str(x) for x in e_div.early_times} if e_div else set()
                e_late = {format_time_str(x) for x in e_div.late_times} if e_div else set()
                e_tn = format_time_str(er["Time"])
                ext_field_intervals[(e_dt, er["Field"])].append((e_st, e_st + e_dur))
                for e_tm in (er.get("Home"), er.get("Away")):
                    if e_tm:
                        ext_team_dates[(e_code, e_tm)].add(e_dt)
                        if e_dt.weekday() == 4 and e_tn in e_late:
                            ext_team_late_fri[(e_code, e_tm)].add(e_dt)
                        if e_dt.weekday() == 5 and e_tn in e_early:
                            ext_team_early_sat[(e_code, e_tm)].add(e_dt)
        if fixed_games is not None:
            for fg_code, fg_pidx, fg_sidx in fixed_games:
                fg_div = div_map[fg_code]
                fg_i, fg_j = pairs_by_div[fg_code][fg_pidx]
                fg_ti, fg_tj = fg_div.teams[fg_i], fg_div.teams[fg_j]
                fg_s = game_slots[fg_code][fg_sidx]
                fg_dt = fg_s["date"]
                fixed_field_intervals[(fg_dt, fg_s["field"])].append(
                    (int(fg_s["start"]), int(fg_s["start"]) + int(fg_s["duration"]))
                )
                fixed_pair_dates[(fg_code, fg_pidx)].append(fg_dt)
                fg_early = {format_time_str(t) for t in fg_div.early_times}
                fg_late = {format_time_str(t) for t in fg_div.late_times}
                for fg_t in (fg_ti, fg_tj):
                    fixed_team_game_dates[(fg_code, fg_t)].add(fg_dt)
                    if fg_dt.weekday() == 4 and fg_s["time"] in fg_late:
                        fixed_team_late_fri[(fg_code, fg_t)].add(fg_dt)
                    if fg_dt.weekday() == 5 and fg_s["time"] in fg_early:
                        fixed_team_early_sat[(fg_code, fg_t)].add(fg_dt)
            for k_fp in fixed_pair_dates:
                fixed_pair_dates[k_fp].sort()

        for code in div_codes:
            d = div_map[code]
            teams = d.teams
            n_teams = len(teams)
            pairs = pairs_by_div[code]
            slots = game_slots[code]
            g_eq = solved_games[code]
            gdates = sorted({s["date"] for s in slots})
            early_set = {format_time_str(t) for t in d.early_times}
            late_set = {format_time_str(t) for t in d.late_times}
            target_cap = max(1, g_eq)

            if fixed_games is not None:
                if include_orientation:
                    team_home_terms_fg: Dict[str, List[Any]] = defaultdict(list)
                    team_away_terms_fg: Dict[str, List[Any]] = defaultdict(list)
                    for pidx, (i, j) in enumerate(pairs):
                        dts = fixed_pair_dates.get((code, pidx))
                        if not dts:
                            continue
                        ti, tj = teams[i], teams[j]
                        prev_hi = None
                        for idx_d, dt in enumerate(dts):
                            hi = model.NewBoolVar(f"hi_{_safe_name(code)}_{pidx}_{idx_d}")
                            ctx["pair_date_home_i"][(code, pidx, dt)] = hi
                            team_home_terms_fg[ti].append(hi)
                            team_away_terms_fg[tj].append(hi)
                            team_home_terms_fg[tj].append(1 - hi)
                            team_away_terms_fg[ti].append(1 - hi)
                            if prev_hi is not None:
                                if ha_alternation_strict:
                                    model.Add(hi + prev_hi == 1)
                                else:
                                    viol = model.NewBoolVar(f"haviol_{_safe_name(code)}_{pidx}_{idx_d}")
                                    model.Add(hi + prev_hi + viol >= 1)
                                    model.Add(hi + prev_hi - viol <= 1)
                                    ctx["ha_alt_violation_vars"].append(viol)
                            prev_hi = hi
                    for t in teams:
                        hc = model.NewIntVar(0, g_eq, f"hc_{_safe_name(code)}_{_safe_name(t)}")
                        ac = model.NewIntVar(0, g_eq, f"ac_{_safe_name(code)}_{_safe_name(t)}")
                        model.Add(hc == sum(team_home_terms_fg[t]))
                        model.Add(ac == sum(team_away_terms_fg[t]))
                        ctx["home_count_vars"][(code, t)] = hc
                        ctx["away_count_vars"][(code, t)] = ac
            else:
                strict_flag = model.NewBoolVar(f"strict_3rd_{_safe_name(code)}")
                ctx["strict_flags"][code] = strict_flag
                if strict_fixed is not None and code in strict_fixed:
                    model.Add(strict_flag == (1 if strict_fixed[code] else 0))

                slot_game_vars: List[List[cp_model.IntVar]] = [[] for _ in range(len(slots))]
                for pidx, (i, j) in enumerate(pairs):
                    ti, tj = teams[i], teams[j]
                    pair_all = []
                    for sidx, s in enumerate(slots):
                        v = model.NewBoolVar(f"g_{_safe_name(code)}_{pidx}_{sidx}")
                        if locked_external_rows:
                            s_st = int(s["start"])
                            s_en = s_st + int(s["duration"])
                            s_dt = s["date"]
                            if (
                                any(s_st < ge and gs < s_en for gs, ge in ext_field_intervals.get((s_dt, s["field"]), ()))
                                or s_dt in ext_team_dates.get((code, ti), ())
                                or s_dt in ext_team_dates.get((code, tj), ())
                            ):
                                model.Add(v == 0)
                        ctx["game_vars"][(code, pidx, sidx)] = v
                        pair_all.append(v)
                        dt = s["date"]
                        ctx["pair_date_vars"][(code, pidx, dt)].append(v)
                        for t in (ti, tj):
                            ctx["team_date_game_vars"][(code, t, dt)].append(v)
                            ctx["team_game_vars"][(code, t)].append(v)
                            if s["time"] in early_set:
                                ctx["early_game_vars"][(code, t)].append(v)
                            if s["time"] in late_set:
                                ctx["late_game_vars"][(code, t)].append(v)
                            ctx["field_game_vars"][(code, t, s["field"])].append(v)
                        slot_game_vars[sidx].append(v)

                    cnt = model.NewIntVar(0, target_cap, f"pcnt_{_safe_name(code)}_{pidx}")
                    model.Add(cnt == sum(pair_all))
                    ctx["pair_count_vars"][(code, pidx)] = cnt
                    used = model.NewBoolVar(f"pused_{_safe_name(code)}_{pidx}")
                    ctx["pair_used_vars"][(code, pidx)] = used
                    model.Add(cnt >= used)
                    model.Add(cnt <= target_cap * used)
                    ex3 = model.NewIntVar(0, target_cap, f"ex3_{_safe_name(code)}_{pidx}")
                    model.Add(ex3 >= cnt - 2)
                    ctx["third_meeting_excess"].append(ex3)

                if pairs:
                    model.Add(2 * sum(ctx["pair_used_vars"][(code, p)] for p in range(len(pairs))) <= n_teams * g_eq)

                # Physical game intervals (1 optional interval per legal slot)
                for sidx, s in enumerate(slots):
                    sv = slot_game_vars[sidx]
                    if not sv:
                        continue
                    occ = model.NewBoolVar(f"gocc_{_safe_name(code)}_{sidx}")
                    model.Add(sum(sv) == occ)
                    ctx["game_slot_occs"].append((code, s, occ))
                    if s.get("is_overflow"):
                        ctx["overflow_game_occ_by_div"][code].append(occ)
                    iv = model.NewOptionalIntervalVar(
                        s["start"], s["duration"], s["start"] + s["duration"],
                        occ, f"giv_{_safe_name(code)}_{sidx}",
                    )
                    ctx["physical_intervals"][(s["date"], s["field"])].append(iv)

                if fixed_overflow_game_cap is not None and code in fixed_overflow_game_cap:
                    ov_list = ctx["overflow_game_occ_by_div"][code]
                    if ov_list:
                        model.Add(sum(ov_list) <= fixed_overflow_game_cap[code])

                # Equal games & at most 1 game/team/date
                for t in teams:
                    model.Add(sum(ctx["team_game_vars"][(code, t)]) == g_eq)
                    for dt in gdates:
                        model.Add(sum(ctx["team_date_game_vars"][(code, t, dt)]) <= 1)

                # Optional Date-Window Rules: per-team max games per ISO week within window
                for dwr in config.date_window_rules_for(code):
                    if dwr.max_games_per_week is None:
                        continue
                    for t in teams:
                        by_wk_g: Dict[Tuple[int, int], List[cp_model.IntVar]] = defaultdict(list)
                        for dt in gdates:
                            if dwr.matches_date(dt):
                                iso = dt.isocalendar()
                                by_wk_g[(iso[0], iso[1])].extend(ctx["team_date_game_vars"].get((code, t, dt), []))
                        for wvars in by_wk_g.values():
                            if wvars:
                                model.Add(sum(wvars) <= int(dwr.max_games_per_week))

                # Fri-late -> Sat-early rest for games
                gdate_set = set(gdates)
                for dt in gdates:
                    if dt.weekday() == 4:
                        sat = dt + timedelta(days=1)
                        if sat in gdate_set:
                            for t in teams:
                                fri_l = [
                                    ctx["game_vars"][(code, pidx, sidx)]
                                    for pidx, (i, j) in enumerate(pairs)
                                    if teams[i] == t or teams[j] == t
                                    for sidx, s in enumerate(slots)
                                    if s["date"] == dt and s["time"] in late_set
                                ]
                                sat_e = [
                                    ctx["game_vars"][(code, pidx, sidx)]
                                    for pidx, (i, j) in enumerate(pairs)
                                    if teams[i] == t or teams[j] == t
                                    for sidx, s in enumerate(slots)
                                    if s["date"] == sat and s["time"] in early_set
                                ]
                                if fri_l and sat_e:
                                    model.Add(sum(fri_l) + sum(sat_e) <= 1)

                # Per-pair, per-date meeting indicators (shared by 3rd-meeting & H/A alternation)
                pair_lookup = {frozenset((i, j)): pidx for pidx, (i, j) in enumerate(pairs)}
                for pidx in range(len(pairs)):
                    for dt in gdates:
                        dvars = ctx["pair_date_vars"][(code, pidx, dt)]
                        if not dvars:
                            continue
                        m = model.NewBoolVar(f"meet_{_safe_name(code)}_{pidx}_{dt.isoformat()}")
                        model.Add(sum(dvars) == m)
                        ctx["pair_date_meet"][(code, pidx, dt)] = m

                # Exact O(N^2 * D) Third-Meeting Sequencing (pruned via exact pigeonhole bounds)
                # Theorem: A non-premature 3rd meeting between (i, j) requires team i to have met all
                # (n_teams - 1) opponents at least once AND met j twice beforehand => >= n_teams prior games
                # (and >= n_teams prior game dates) => g_eq >= n_teams + 1 and date index di >= n_teams.
                pair_max_two_enforced = False
                if include_third_meeting and g_eq >= 3 and n_teams >= 3 and gdates:
                    is_strict_true = (strict_fixed is not None and strict_fixed.get(code) is True)
                    if g_eq <= n_teams:
                        # Every 3rd+ meeting is mathematically guaranteed premature!
                        for pidx in range(len(pairs)):
                            cnt = ctx["pair_count_vars"][(code, pidx)]
                            if is_strict_true:
                                model.Add(cnt <= 2)
                            else:
                                model.Add(cnt <= 2).OnlyEnforceIf(strict_flag)
                                # ex3 is already >= cnt - 2; add to premature_third_vars
                                ex3_v = model.NewIntVar(0, target_cap, f"prem3_{_safe_name(code)}_{pidx}")
                                model.Add(ex3_v >= cnt - 2)
                                ctx["premature_third_vars"].append(ex3_v)
                        if is_strict_true:
                            pair_max_two_enforced = True
                    elif is_strict_true and len(gdates) > n_teams:
                        # Strict mode with g_eq >= n_teams + 1:
                        # 1. For di < n_teams, no 3rd meeting is legal => sum(m[0..n_teams-1]) <= 2
                        met_before: Dict[Tuple[int, int], Any] = {}
                        met_twice_before: Dict[Tuple[int, int], Any] = {}
                        for pidx in range(len(pairs)):
                            early_ms = [
                                ctx["pair_date_meet"][(code, pidx, dt)]
                                for dt in gdates[:n_teams]
                                if (code, pidx, dt) in ctx["pair_date_meet"]
                            ]
                            if len(early_ms) >= 3:
                                model.Add(sum(early_ms) <= 2)
                            # Initialize m1_before[n_teams] = OR(early_ms) and m2_before[n_teams] = (sum(early_ms) == 2)
                            if early_ms:
                                prev_m1 = model.NewBoolVar(f"m1i_{_safe_name(code)}_{pidx}")
                                model.AddMaxEquality(prev_m1, early_ms)
                                if len(early_ms) >= 2:
                                    prev_m2 = model.NewBoolVar(f"m2i_{_safe_name(code)}_{pidx}")
                                    s_early = sum(early_ms)
                                    model.Add(s_early >= 2 * prev_m2)
                                    model.Add(s_early <= 1 + prev_m2)
                                else:
                                    prev_m2 = None
                            else:
                                prev_m1 = None
                                prev_m2 = None

                            for di in range(n_teams, len(gdates)):
                                dt = gdates[di]
                                met_before[(pidx, di)] = prev_m1
                                met_twice_before[(pidx, di)] = prev_m2
                                m_now = ctx["pair_date_meet"].get((code, pidx, dt))
                                if m_now is None or di == len(gdates) - 1:
                                    continue
                                if prev_m1 is None:
                                    prev_m1 = m_now
                                else:
                                    new_m1 = model.NewBoolVar(f"m1_{_safe_name(code)}_{pidx}_{di}")
                                    model.AddMaxEquality(new_m1, [prev_m1, m_now])
                                    if prev_m2 is None:
                                        new_m2 = model.NewBoolVar(f"m2_{_safe_name(code)}_{pidx}_{di}")
                                        model.Add(new_m2 <= prev_m1)
                                        model.Add(new_m2 <= m_now)
                                        model.Add(new_m2 >= prev_m1 + m_now - 1)
                                    else:
                                        both = model.NewBoolVar(f"mb_{_safe_name(code)}_{pidx}_{di}")
                                        model.Add(both <= prev_m1)
                                        model.Add(both <= m_now)
                                        model.Add(both >= prev_m1 + m_now - 1)
                                        new_m2 = model.NewBoolVar(f"m2_{_safe_name(code)}_{pidx}_{di}")
                                        model.AddMaxEquality(new_m2, [prev_m2, both])
                                    prev_m1 = new_m1
                                    prev_m2 = new_m2

                        # 2. Per-team full coverage only needed for di >= n_teams
                        team_covered: Dict[Tuple[int, int], Any] = {}
                        for ti_idx in range(n_teams):
                            opp_pidxs = [pair_lookup[frozenset((ti_idx, oi))] for oi in range(n_teams) if oi != ti_idx]
                            for di in range(n_teams, len(gdates)):
                                reqs = [met_before[(p, di)] for p in opp_pidxs]
                                if any(r is None for r in reqs):
                                    team_covered[(ti_idx, di)] = 0
                                else:
                                    cov = model.NewBoolVar(f"cov_{_safe_name(code)}_{ti_idx}_{di}")
                                    model.AddMinEquality(cov, reqs)
                                    team_covered[(ti_idx, di)] = cov

                        # 3. Third+ meeting on date di >= n_teams requires both teams covered
                        for pidx, (i, j) in enumerate(pairs):
                            for di in range(n_teams, len(gdates)):
                                dt = gdates[di]
                                m_now = ctx["pair_date_meet"].get((code, pidx, dt))
                                m2_prev = met_twice_before.get((pidx, di))
                                if m_now is None or m2_prev is None:
                                    continue
                                cov_i = team_covered[(i, di)]
                                cov_j = team_covered[(j, di)]
                                # Under strict_true: if m_now == 1 and m2_prev == 1, then cov_i == 1 and cov_j == 1
                                if (isinstance(cov_i, int) and cov_i == 0) or (isinstance(cov_j, int) and cov_j == 0):
                                    model.Add(m_now + m2_prev <= 1)
                                else:
                                    model.Add(m_now + m2_prev - 1 <= cov_i)
                                    model.Add(m_now + m2_prev - 1 <= cov_j)
                    else:
                        # General fallback (when strict_flag is free in Stage 2 or len(gdates) <= n_teams)
                        met_before = {}
                        met_twice_before = {}
                        for pidx in range(len(pairs)):
                            prev_m1 = None
                            prev_m2 = None
                            for di, dt in enumerate(gdates):
                                met_before[(pidx, di)] = prev_m1
                                met_twice_before[(pidx, di)] = prev_m2
                                m_now = ctx["pair_date_meet"].get((code, pidx, dt))
                                if m_now is None:
                                    continue
                                if prev_m1 is None:
                                    prev_m1 = m_now
                                else:
                                    new_m1 = model.NewBoolVar(f"m1_{_safe_name(code)}_{pidx}_{di}")
                                    model.AddMaxEquality(new_m1, [prev_m1, m_now])
                                    if prev_m2 is None:
                                        new_m2 = model.NewBoolVar(f"m2_{_safe_name(code)}_{pidx}_{di}")
                                        model.Add(new_m2 <= prev_m1)
                                        model.Add(new_m2 <= m_now)
                                        model.Add(new_m2 >= prev_m1 + m_now - 1)
                                    else:
                                        both = model.NewBoolVar(f"mb_{_safe_name(code)}_{pidx}_{di}")
                                        model.Add(both <= prev_m1)
                                        model.Add(both <= m_now)
                                        model.Add(both >= prev_m1 + m_now - 1)
                                        new_m2 = model.NewBoolVar(f"m2_{_safe_name(code)}_{pidx}_{di}")
                                        model.AddMaxEquality(new_m2, [prev_m2, both])
                                    prev_m1 = new_m1
                                    prev_m2 = new_m2

                        team_covered = {}
                        for ti_idx in range(n_teams):
                            opp_pidxs = [pair_lookup[frozenset((ti_idx, oi))] for oi in range(n_teams) if oi != ti_idx]
                            for di in range(len(gdates)):
                                if di < n_teams - 1:
                                    team_covered[(ti_idx, di)] = 0
                                    continue
                                reqs = [met_before[(p, di)] for p in opp_pidxs]
                                if any(r is None for r in reqs):
                                    team_covered[(ti_idx, di)] = 0
                                else:
                                    cov = model.NewBoolVar(f"cov_{_safe_name(code)}_{ti_idx}_{di}")
                                    model.AddMinEquality(cov, reqs)
                                    team_covered[(ti_idx, di)] = cov

                        for pidx, (i, j) in enumerate(pairs):
                            for di, dt in enumerate(gdates):
                                m_now = ctx["pair_date_meet"].get((code, pidx, dt))
                                m2_prev = met_twice_before.get((pidx, di))
                                if m_now is None or m2_prev is None:
                                    continue
                                cov_i = team_covered[(i, di)]
                                cov_j = team_covered[(j, di)]
                                is_3rd = model.NewBoolVar(f"is3_{_safe_name(code)}_{pidx}_{di}")
                                model.Add(is_3rd <= m_now)
                                model.Add(is_3rd <= m2_prev)
                                model.Add(is_3rd >= m_now + m2_prev - 1)
                                if (isinstance(cov_i, int) and cov_i == 0) or (isinstance(cov_j, int) and cov_j == 0):
                                    model.Add(is_3rd == 0).OnlyEnforceIf(strict_flag)
                                    ctx["premature_third_vars"].append(is_3rd)
                                else:
                                    prem = model.NewBoolVar(f"prem_{_safe_name(code)}_{pidx}_{di}")
                                    model.Add(prem >= is_3rd - cov_i)
                                    model.Add(prem >= is_3rd - cov_j)
                                    model.Add(prem == 0).OnlyEnforceIf(strict_flag)
                                    ctx["premature_third_vars"].append(prem)

                # Home/Away orientation & chronological alternation (Stage 4)
                # Compact exact encoding: eliminate redundant hj (hj = m_now - hi), and when pair_count <= 2
                # under strict alternation, -1 <= 2*sum(hi) - cnt <= 1 is 100% exact with zero OnlyEnforceIf!
                if include_orientation:
                    team_home_terms: Dict[str, List[Any]] = defaultdict(list)
                    team_away_terms: Dict[str, List[Any]] = defaultdict(list)

                    for pidx, (i, j) in enumerate(pairs):
                        ti, tj = teams[i], teams[j]
                        pair_hi_list: List[cp_model.IntVar] = []
                        last_home_i = None
                        has_met_yet = None
                        use_compact_max2 = pair_max_two_enforced and ha_alternation_strict
                        for di, dt in enumerate(gdates):
                            m_now = ctx["pair_date_meet"].get((code, pidx, dt))
                            if m_now is None:
                                continue
                            hi = model.NewBoolVar(f"hi_{_safe_name(code)}_{pidx}_{di}")
                            model.Add(hi <= m_now)
                            ctx["pair_date_home_i"][(code, pidx, dt)] = hi
                            pair_hi_list.append(hi)
                            team_home_terms[ti].append(hi)
                            team_away_terms[tj].append(hi)
                            team_home_terms[tj].append(m_now - hi)
                            team_away_terms[ti].append(m_now - hi)

                            if not use_compact_max2:
                                if last_home_i is not None and has_met_yet is not None:
                                    if ha_alternation_strict:
                                        model.Add(hi + last_home_i == 1).OnlyEnforceIf([has_met_yet, m_now])
                                    else:
                                        viol = model.NewBoolVar(f"haviol_{_safe_name(code)}_{pidx}_{di}")
                                        model.Add(hi + last_home_i + viol >= 1).OnlyEnforceIf([has_met_yet, m_now])
                                        model.Add(hi + last_home_i - viol <= 1).OnlyEnforceIf([has_met_yet, m_now])
                                        ctx["ha_alt_violation_vars"].append(viol)

                                    if di < len(gdates) - 1:
                                        new_last = model.NewBoolVar(f"lhi_{_safe_name(code)}_{pidx}_{di}")
                                        model.Add(new_last == hi).OnlyEnforceIf(m_now)
                                        model.Add(new_last == last_home_i).OnlyEnforceIf(m_now.Not())
                                        new_met = model.NewBoolVar(f"hmy_{_safe_name(code)}_{pidx}_{di}")
                                        model.AddMaxEquality(new_met, [has_met_yet, m_now])
                                        last_home_i = new_last
                                        has_met_yet = new_met
                                else:
                                    last_home_i = hi
                                    has_met_yet = m_now

                        if use_compact_max2 and pair_hi_list:
                            cnt = ctx["pair_count_vars"][(code, pidx)]
                            s_hi = sum(pair_hi_list)
                            model.Add(2 * s_hi - cnt <= 1)
                            model.Add(2 * s_hi - cnt >= -1)

                    for t in teams:
                        hc = model.NewIntVar(0, g_eq, f"hc_{_safe_name(code)}_{_safe_name(t)}")
                        ac = model.NewIntVar(0, g_eq, f"ac_{_safe_name(code)}_{_safe_name(t)}")
                        model.Add(hc == sum(team_home_terms[t]))
                        model.Add(ac == sum(team_away_terms[t]))
                        ctx["home_count_vars"][(code, t)] = hc
                        ctx["away_count_vars"][(code, t)] = ac

            # Practices (Stages 3a, 3c, 3d, 4) — symmetry-free team-slot model
            if include_practices:
                pslots = prac_slots[code]
                allow_solo = (code in active_solo_prac_divs)
                pre_cap = len({s["date"] for s in pslots if s["phase"] == "pre"})
                in_cap = min(int(d.target_inseason_practices), len({s["date"] for s in pslots if s["phase"] == "in"}))

                pre_eq = model.NewIntVar(0, pre_cap, f"pre_eq_{_safe_name(code)}")
                in_eq = model.NewIntVar(0, in_cap, f"in_eq_{_safe_name(code)}")
                if fixed_pre_practices is not None and code in fixed_pre_practices:
                    model.Add(pre_eq == fixed_pre_practices[code])
                if fixed_in_practices is not None and code in fixed_in_practices:
                    model.Add(in_eq == fixed_in_practices[code])
                ctx["pre_prac_count"][code] = pre_eq
                ctx["in_prac_count"][code] = in_eq

                team_pre_vars: Dict[str, List[cp_model.IntVar]] = defaultdict(list)
                team_in_vars: Dict[str, List[cp_model.IntVar]] = defaultdict(list)
                team_date_prac_vars: Dict[Tuple[str, date], List[cp_model.IntVar]] = defaultdict(list)

                ctx.setdefault("team_date_prac_vars_by_div", {})[code] = team_date_prac_vars
                for pidx, ps in enumerate(pslots):
                    ps_st = int(ps["start"])
                    ps_en = ps_st + int(ps["duration"])
                    if ext_field_intervals and any(
                        ps_st < ge and gs < ps_en for gs, ge in ext_field_intervals.get((ps["date"], ps["field"]), ())
                    ):
                        continue
                    if fixed_games is not None:
                        if any(ps_st < ge and gs < ps_en for gs, ge in fixed_field_intervals.get((ps["date"], ps["field"]), ())):
                            continue
                    slot_tvs = []
                    ps_dt = ps["date"]
                    ps_is_fri_late = (ps_dt.weekday() == 4 and ps["time"] in late_set)
                    ps_is_sat_early = (ps_dt.weekday() == 5 and ps["time"] in early_set)
                    for t in teams:
                        if ext_team_dates:
                            if ps_dt in ext_team_dates.get((code, t), ()):
                                continue
                            if ps_is_sat_early and (ps_dt - timedelta(days=1)) in ext_team_late_fri.get((code, t), ()):
                                continue
                            if ps_is_fri_late and (ps_dt + timedelta(days=1)) in ext_team_early_sat.get((code, t), ()):
                                continue
                        if fixed_games is not None:
                            if ps_dt in fixed_team_game_dates.get((code, t), ()):
                                continue
                            if ps_is_sat_early and (ps_dt - timedelta(days=1)) in fixed_team_late_fri.get((code, t), ()):
                                continue
                            if ps_is_fri_late and (ps_dt + timedelta(days=1)) in fixed_team_early_sat.get((code, t), ()):
                                continue
                        tv = model.NewBoolVar(f"tp_{_safe_name(code)}_{_safe_name(t)}_{pidx}")
                        ctx["team_prac_vars"][(code, t, pidx)] = tv
                        slot_tvs.append(tv)
                        team_date_prac_vars[(t, ps_dt)].append(tv)
                        if ps["phase"] == "pre":
                            team_pre_vars[t].append(tv)
                        else:
                            team_in_vars[t].append(tv)
                    if not slot_tvs:
                        continue
                    occ = model.NewBoolVar(f"pocc_{_safe_name(code)}_{pidx}")
                    ctx["prac_slot_occ"][(code, pidx)] = occ
                    if ps.get("is_overflow"):
                        ctx["overflow_prac_occ_by_div"][code].append(occ)

                    # Fields flagged Prefer Solo Practices may host a 1-team practice even when
                    # the division otherwise requires paired practices (permission only, never forced).
                    prefer_solo_here = field_prefers_solo_practices(config, ps["field"])
                    bye_sat_solo = False
                    if ps["date"].weekday() == 5 and getattr(config, "soft_flex_rules", None):
                        from .soft_flex import bye_practice_rule_for
                        bye_sat_solo = bye_practice_rule_for(config, code) is not None
                    if allow_solo or prefer_solo_here or bye_sat_solo:
                        # 0, 1, or 2 teams may share a practice slot
                        model.Add(sum(slot_tvs) >= occ)
                        model.Add(sum(slot_tvs) <= 2 * occ)
                    else:
                        # Strict shared practice: either empty (0) or exactly 2 teams
                        model.Add(sum(slot_tvs) == 2 * occ)
                    if prefer_solo_here:
                        shared = model.NewBoolVar(f"psolo_{_safe_name(code)}_{pidx}")
                        model.Add(shared >= sum(slot_tvs) - 1)
                        ctx["prefer_solo_shared_vars"].append(shared)

                    iv = model.NewOptionalIntervalVar(
                        ps["start"], ps["duration"], ps["start"] + ps["duration"],
                        occ, f"piv_{_safe_name(code)}_{pidx}",
                    )
                    ctx["physical_intervals"][(ps["date"], ps["field"])].append(iv)

                # Equal practices & 1 event/team/day (game + practice <= 1)
                all_event_dates = sorted(set(gdates) | {s["date"] for s in pslots})
                in_season_dates = sorted({s["date"] for s in pslots if s["phase"] == "in"} | set(gdates))
                max_streak = max(1, int(d.max_consecutive_practices))

                for t in teams:
                    model.Add(sum(team_pre_vars[t]) == pre_eq)
                    model.Add(sum(team_in_vars[t]) == in_eq)
                    for dt in all_event_dates:
                        g_on_d = ctx["team_date_game_vars"].get((code, t, dt), [])
                        p_on_d = team_date_prac_vars.get((t, dt), [])
                        if g_on_d or p_on_d:
                            model.Add(sum(g_on_d) + sum(p_on_d) <= 1)

                    # Allowed-date-only streak automaton (max_consecutive_practices in-season)
                    fg_tdates = fixed_team_game_dates.get((code, t), set()) if fixed_games is not None else set()
                    active_in_dates = [
                        dt for dt in in_season_dates
                        if (dt in fg_tdates) or ctx["team_date_game_vars"].get((code, t, dt)) or team_date_prac_vars.get((t, dt))
                    ]
                    gocc_by_idx: List[Optional[cp_model.IntVar]] = []
                    pocc_by_idx: List[Optional[cp_model.IntVar]] = []
                    prev_streak: Optional[cp_model.IntVar] = None

                    for di, dt in enumerate(active_in_dates):
                        is_fixed_g = (dt in fg_tdates)
                        gv = [] if is_fixed_g else ctx["team_date_game_vars"].get((code, t, dt), [])
                        pv = team_date_prac_vars.get((t, dt), [])
                        gocc = None
                        pocc = None
                        if gv:
                            gocc = model.NewBoolVar(f"tg_{_safe_name(code)}_{_safe_name(t)}_{di}")
                            model.Add(sum(gv) == gocc)
                        if pv:
                            pocc = model.NewBoolVar(f"tdp_{_safe_name(code)}_{_safe_name(t)}_{di}")
                            model.Add(sum(pv) == pocc)
                        gocc_by_idx.append(gocc)
                        pocc_by_idx.append(pocc)

                        if is_fixed_g:
                            prev_streak = None
                        elif pocc is not None:
                            st_var = model.NewIntVar(0, max_streak, f"pstr_{_safe_name(code)}_{_safe_name(t)}_{di}")
                            if prev_streak is None:
                                model.Add(st_var == pocc)
                            else:
                                if gocc is not None:
                                    model.Add(st_var == 0).OnlyEnforceIf(gocc)
                                    model.Add(st_var == prev_streak + 1).OnlyEnforceIf(pocc)
                                    model.Add(st_var == prev_streak).OnlyEnforceIf([gocc.Not(), pocc.Not()])
                                else:
                                    model.Add(st_var == prev_streak + 1).OnlyEnforceIf(pocc)
                                    model.Add(st_var == prev_streak).OnlyEnforceIf(pocc.Not())
                            prev_streak = st_var
                        elif gocc is not None and prev_streak is not None:
                            st_var = model.NewIntVar(0, max_streak, f"pstr_{_safe_name(code)}_{_safe_name(t)}_{di}")
                            model.Add(st_var == 0).OnlyEnforceIf(gocc)
                            model.Add(st_var == prev_streak).OnlyEnforceIf(gocc.Not())
                            prev_streak = st_var

                    # Soft/flex "last event must be a game" indicator
                    if include_last_event_game and active_in_dates:
                        ends_on_prac = model.NewBoolVar(f"eop_{_safe_name(code)}_{_safe_name(t)}")
                        ctx["last_event_practice_vars"][(code, t)] = ends_on_prac
                        if fixed_games is not None:
                            last_fg = max(fg_tdates) if fg_tdates else None
                            for k, dt in enumerate(active_in_dates):
                                pk = pocc_by_idx[k]
                                if pk is not None and (last_fg is None or dt > last_fg):
                                    model.Add(ends_on_prac >= pk)
                        else:
                            n_act = len(active_in_dates)
                            has_game_after: List[Optional[cp_model.IntVar]] = [None] * n_act
                            for k in range(n_act - 2, -1, -1):
                                ng = gocc_by_idx[k + 1]
                                nh = has_game_after[k + 1]
                                if ng is None:
                                    has_game_after[k] = nh
                                elif nh is None:
                                    has_game_after[k] = ng
                                else:
                                    hga = model.NewBoolVar(f"hga_{_safe_name(code)}_{_safe_name(t)}_{k}")
                                    model.AddMaxEquality(hga, [ng, nh])
                                    has_game_after[k] = hga
                            for k in range(n_act):
                                pk = pocc_by_idx[k]
                                if pk is None:
                                    continue
                                hga = has_game_after[k]
                                if hga is None:
                                    model.Add(ends_on_prac >= pk)
                                else:
                                    model.Add(ends_on_prac >= pk - hga)

                    # Optional Date-Window Rules: per-team max practices per ISO week within window
                    for dwr in config.date_window_rules_for(code):
                        if dwr.max_practices_per_week is None:
                            continue
                        by_wk_p: Dict[Tuple[int, int], List[cp_model.IntVar]] = defaultdict(list)
                        for dt in all_event_dates:
                            if dwr.matches_date(dt):
                                iso = dt.isocalendar()
                                by_wk_p[(iso[0], iso[1])].extend(team_date_prac_vars.get((t, dt), []))
                        for wvars in by_wk_p.values():
                            if wvars:
                                model.Add(sum(wvars) <= int(dwr.max_practices_per_week))

                    # Reserve capacity for active pre-season scrimmages so Stage 3 doesn't pack every
                    # allowed day in the scrimmage window with practices (skip when exact scrimmages are already locked).
                    sr_rule = config.get_scrimmage_rule(code)
                    if sr_rule is not None and sr_rule.is_active() and not locked_external_rows:
                        win_pdates = sorted({ps['date'] for ps in pslots if sr_rule.window_start <= ps['date'] <= sr_rule.window_end})
                        if win_pdates:
                            win_pvars = [v for dt in win_pdates for v in team_date_prac_vars.get((t, dt), [])]
                            if win_pvars:
                                model.Add(sum(win_pvars) <= max(0, len(win_pdates) - int(sr_rule.count)))

                    # Required max touches (games + practices + locked scrimmages/special games) per team per ISO week
                    touches = div_map[code].max_touches_per_week
                    if touches is not None:
                        by_week: Dict[Tuple[int, int], List[cp_model.IntVar]] = defaultdict(list)
                        fg_by_week: Dict[Tuple[int, int], int] = defaultdict(int)
                        ext_counted: Set[date] = set()
                        for ext_r in (locked_external_rows or []):
                            if str(ext_r.get("League") or "").strip() != code:
                                continue
                            ext_h = str(ext_r.get("Home") or "").strip()
                            ext_a = str(ext_r.get("Away") or "").strip()
                            if t == ext_h or t == ext_a:
                                ext_dt = parse_optional_date(ext_r.get("Date"))
                                if ext_dt is not None and ext_dt not in ext_counted:
                                    ext_counted.add(ext_dt)
                                    e_iso = ext_dt.isocalendar()
                                    fg_by_week[(e_iso[0], e_iso[1])] += 1
                        if not locked_external_rows:
                            for se_p in config.active_special_events_for(code):
                                if se_p.event_type == "Exhibition" or (se_p.event_type == "Game" and not se_p.counts_toward_standings):
                                    se_iso = se_p.start_date.isocalendar()
                                    fg_by_week[(se_iso[0], se_iso[1])] += 1
                        for dt in all_event_dates:
                            iso = dt.isocalendar()
                            wk = (iso[0], iso[1])
                            if dt in fg_tdates:
                                if dt not in ext_counted:
                                    fg_by_week[wk] += 1
                            else:
                                by_week[wk].extend(ctx["team_date_game_vars"].get((code, t, dt), []))
                            by_week[wk].extend(team_date_prac_vars.get((t, dt), []))
                        for wk, wvars in by_week.items():
                            if wvars:
                                model.Add(sum(wvars) <= max(0, int(touches) - fg_by_week[wk]))

                # Fri-late -> Sat-early rest including practices
                for dt in all_event_dates:
                    if dt.weekday() == 4:
                        sat = dt + timedelta(days=1)
                        if sat in all_event_dates:
                            for t in teams:
                                fri_p = [
                                    ctx["team_prac_vars"][(code, t, pidx)]
                                    for pidx, ps in enumerate(pslots)
                                    if ps["date"] == dt and ps["time"] in late_set and (code, t, pidx) in ctx["team_prac_vars"]
                                ]
                                sat_p = [
                                    ctx["team_prac_vars"][(code, t, pidx)]
                                    for pidx, ps in enumerate(pslots)
                                    if ps["date"] == sat and ps["time"] in early_set and (code, t, pidx) in ctx["team_prac_vars"]
                                ]
                                fri_g = [] if fixed_games is not None else [
                                    ctx["game_vars"][(code, pidx, sidx)]
                                    for pidx, (i, j) in enumerate(pairs)
                                    if teams[i] == t or teams[j] == t
                                    for sidx, s in enumerate(slots)
                                    if s["date"] == dt and s["time"] in late_set
                                ]
                                sat_g = [] if fixed_games is not None else [
                                    ctx["game_vars"][(code, pidx, sidx)]
                                    for pidx, (i, j) in enumerate(pairs)
                                    if teams[i] == t or teams[j] == t
                                    for sidx, s in enumerate(slots)
                                    if s["date"] == sat and s["time"] in early_set
                                ]
                                if (fri_p or fri_g) and (sat_p or sat_g):
                                    model.Add(sum(fri_p) + sum(fri_g) + sum(sat_p) + sum(sat_g) <= 1)

        # Enforce each division's weekly limit while choosing games, before practices are added.
        if not include_practices:
            for code_w, div_w in div_map.items():
                touches_w = div_w.max_touches_per_week
                if touches_w is None:
                    continue
                for team_w in div_w.teams:
                    weeks_w: Dict[Tuple[int, int], List[Any]] = defaultdict(list)
                    fixed_w: Dict[Tuple[int, int], int] = defaultdict(int)
                    for (cw, tw, dt_w), vars_w in ctx["team_date_game_vars"].items():
                        if cw == code_w and tw == team_w:
                            iso_w = dt_w.isocalendar()
                            weeks_w[(iso_w[0], iso_w[1])].extend(vars_w)
                    if fixed_games is not None:
                        for dt_w in fixed_team_game_dates.get((code_w, team_w), set()):
                            iso_w = dt_w.isocalendar()
                            fixed_w[(iso_w[0], iso_w[1])] += 1
                    # Reserve 1 touch in ISO weeks containing a non-standing special game/exhibition for this league
                    for se_w in config.active_special_events_for(code_w):
                        if se_w.event_type == "Exhibition" or (se_w.event_type == "Game" and not se_w.counts_toward_standings):
                            se_iso = se_w.start_date.isocalendar()
                            fixed_w[(se_iso[0], se_iso[1])] += 1
                    for wk_w, vars_w in weeks_w.items():
                        if vars_w:
                            model.Add(sum(vars_w) <= max(0, int(touches_w) - fixed_w[wk_w]))

        # Soft and Flex Rules tab (optional): per-league weekly activity caps and weeknight rotation.
        if getattr(config, "soft_flex_rules", None):
            _add_soft_flex_constraints(
                model, ctx, config, div_map, include_practices, fixed_games, fixed_team_game_dates,
                game_slots=game_slots, prac_slots=prac_slots,
            )

        # Global physical field NoOverlap across all divisions
        # Track (start, end, occ) per (date, field) for LP-tightening time-point cliques
        slot_occs_by_df: Dict[Tuple[date, str], List[Tuple[int, int, Any]]] = defaultdict(list)
        for _code, _s, _occ in ctx["game_slot_occs"]:
            slot_occs_by_df[(_s["date"], _s["field"])].append((_s["start"], _s["start"] + _s["duration"], _occ))
        if include_practices:
            for (_code, _pidx), _occ in ctx["prac_slot_occ"].items():
                _ps = prac_slots[_code][_pidx]
                slot_occs_by_df[(_ps["date"], _ps["field"])].append((_ps["start"], _ps["start"] + _ps["duration"], _occ))
        for _df_items in slot_occs_by_df.values():
            if len(_df_items) < 2:
                continue
            # Check maximal cliques at each unique start time
            _starts = sorted({st for st, _, _ in _df_items})
            _seen_cliques: Set[Tuple[int, ...]] = set()
            for _t in _starts:
                _active = [occ for st, en, occ in _df_items if st <= _t < en]
                if len(_active) >= 2:
                    _key = tuple(id(v) for v in _active)
                    if _key not in _seen_cliques:
                        _seen_cliques.add(_key)
                        model.AddAtMostOne(_active)

        for ivs in ctx["physical_intervals"].values():
            if len(ivs) > 1:
                model.AddNoOverlap(ivs)

        # Same-field start-to-start game spacing matrix (intra- and inter-league)
        add_game_spacing_constraints(model, config, ctx["game_slot_occs"])

        return model, ctx

    # -----------------------------------------------------------------------
    # Stage 2: Strict third-meeting sequencing (+ minimum overflow games)
    # -----------------------------------------------------------------------
    t2 = time.perf_counter()
    strict_fixed: Dict[str, bool] = {c: True for c in div_codes}
    s2_model, s2_ctx = _build_model(include_practices=False, include_third_meeting=True, strict_fixed=strict_fixed)
    def _s2_penalty_expr(c_ctx: Dict[str, Any]) -> Any:
        terms: List[Any] = []
        ov_g = [v for lst in c_ctx["overflow_game_occ_by_div"].values() for v in lst]
        if ov_g:
            terms.append(30 * sum(ov_g))
        if c_ctx.get("field_min_shortfall_vars"):
            terms.append(500 * sum(c_ctx["field_min_shortfall_vars"]))
        if c_ctx.get("soft_flex_penalty_vars"):
            terms.append(200 * sum(c_ctx["soft_flex_penalty_vars"]))
        if c_ctx.get("sat_split_penalties"):
            terms.append(120 * sum(c_ctx["sat_split_penalties"]))
        if c_ctx.get("field_min_extra_penalties"):
            terms.append(sum(c_ctx["field_min_extra_penalties"]))
        return sum(terms) if terms else None

    s2_pen = _s2_penalty_expr(s2_ctx)
    if s2_pen is not None:
        s2_model.Minimize(s2_pen)
    s2_solver = _make_solver(stage_time_limit_sec)
    s2_status = s2_solver.Solve(s2_model)
    third_meeting_relaxed = False

    if s2_status == cp_model.INFEASIBLE:
        # Only relax when CP-SAT proves all-strict infeasible
        third_meeting_relaxed = True
        s2_model, s2_ctx = _build_model(include_practices=False, include_third_meeting=True, strict_fixed=None)
        s2_pen_rel = _s2_penalty_expr(s2_ctx)
        s2_model.Maximize(
            10000 * sum(s2_ctx["strict_flags"].values())
            - 100 * sum(s2_ctx["premature_third_vars"])
            - (s2_pen_rel if s2_pen_rel is not None else 0)
        )
        s2_solver = _make_solver(stage_time_limit_sec)
        s2_status = s2_solver.Solve(s2_model)
        if s2_status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            raise RuntimeError("Stage 2 failed to find a feasible game schedule.")
        strict_fixed = {c: bool(s2_solver.Value(s2_ctx["strict_flags"][c])) for c in div_codes}
    elif s2_status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        raise RuntimeError(f"Stage 2 timed out with status {s2_solver.StatusName(s2_status)}.")

    stage_timings["stage2_third_meeting"] = round(time.perf_counter() - t2, 3)

    def _extract_fixed_games(slv: cp_model.CpSolver, c: Dict[str, Any]) -> Set[Tuple[str, int, int]]:
        if c.get("fixed_games") is not None:
            return set(c["fixed_games"])
        return {k for k, v in c.get("game_vars", {}).items() if slv.Value(v) == 1}

    active_fixed_games: Set[Tuple[str, int, int]] = _extract_fixed_games(s2_solver, s2_ctx)

    # Place scrimmages (and non-standing special games) BEFORE Stage 3a practices when toggled on.
    pre_rice_rows: List[Dict[str, Any]] = []
    pre_non_standing_rows: List[Dict[str, Any]] = []
    pre_scrimmage_shortfalls: List[Dict[str, Any]] = []
    scrims_placed_early = False
    if getattr(config, "soft_flex_rules", None):
        from .soft_flex import place_scrimmages_before_practices
        if place_scrimmages_before_practices(config):
            t_scrim = time.perf_counter()
            pre_rice_rows = _schedule_rice_day_rows(config)
            s2_game_rows: List[Dict[str, Any]] = []
            for fg_code, fg_pidx, fg_sidx in active_fixed_games:
                fg_div = div_map[fg_code]
                fg_i, fg_j = pairs_by_div[fg_code][fg_pidx]
                fg_s = game_slots[fg_code][fg_sidx]
                s2_game_rows.append({
                    "Date": fg_s["date"],
                    "Day": fg_s["date"].strftime("%a"),
                    "Time": fg_s["time"],
                    "Field": fg_s["field"],
                    "League": fg_code,
                    "Type": "Game",
                    "Home": fg_div.teams[fg_i],
                    "Away": fg_div.teams[fg_j],
                    "_duration_min": int(fg_s["duration"]),
                })
            pre_non_standing_rows, pre_scrimmage_shortfalls = _schedule_non_standing_games(
                config, s2_game_rows + pre_rice_rows,
            )
            scrims_placed_early = True
            stage_timings["stage2b_scrimmages"] = round(time.perf_counter() - t_scrim, 3)

    locked_ext = (pre_rice_rows + pre_non_standing_rows) if scrims_placed_early else None

    # -----------------------------------------------------------------------
    # Stage 3a: Maximize equal in-season (priority) & preseason practices + ordered flex
    # -----------------------------------------------------------------------
    t3a = time.perf_counter()

    def _solve_stage3a(
        prev_solver: Optional[cp_model.CpSolver] = None,
        prev_ctx: Optional[Dict[str, Any]] = None,
        use_fixed_games: bool = True,
        time_cap: Optional[float] = None,
    ):
        def _build_3a(with_hint: bool):
            m, c = _build_model(
                include_practices=True,
                include_third_meeting=not use_fixed_games,
                strict_fixed=strict_fixed,
                fixed_games=active_fixed_games if use_fixed_games else None,
                locked_external_rows=locked_ext,
            )
            if with_hint:
                _add_hint_from_solver(m, prev_solver, prev_ctx, c)
            sf_pen = sum(c["soft_flex_penalty_vars"]) if c.get("soft_flex_penalty_vars") else 0
            has_active_sf = any(r.is_set for r in getattr(config, "soft_flex_rules", None) or [])
            if has_active_sf:
                # Required in-season practices strictly outrank extra preseason practices.
                p_expr = 200 * sum(c["in_prac_count"].values()) + 20 * sum(c["pre_prac_count"].values()) - 5 * sf_pen
                if c.get("saturday_window_practice_penalties"):
                    # Prefer the assigned Saturday field without giving up required practices.
                    p_expr -= 3 * sum(c["saturday_window_practice_penalties"])
                if c.get("soft_flex_date_penalties"):
                    # Honor flex date/window rules whenever achievable without sacrificing practices.
                    p_expr -= 3 * sum(c["soft_flex_date_penalties"])
                if c.get("bye_practice_miss_vars"):
                    p_expr -= 4 * sum(c["bye_practice_miss_vars"])
            else:
                p_expr = sum(c["in_prac_count"].values()) + sum(c["pre_prac_count"].values())
            m.Maximize(p_expr)
            return m, c

        m, c = _build_3a(with_hint=True)
        lim = time_cap if time_cap is not None else min(45.0 if use_fixed_games else 60.0, stage_time_limit_sec)
        slv = _make_solver(lim)
        st = slv.Solve(m)
        if st == cp_model.UNKNOWN:
            # Retry once cleanly without hint and with more workers if CP-SAT timed out.
            m, c = _build_3a(with_hint=False)
            slv = _make_solver(min(60.0, stage_time_limit_sec))
            st = slv.Solve(m)
        if st not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            raise RuntimeError(f"Stage 3a failed with status {slv.StatusName(st)}.")
        pre_res = {code: int(slv.Value(c["pre_prac_count"][code])) for code in div_codes}
        in_res = {code: int(slv.Value(c["in_prac_count"][code])) for code in div_codes}
        return m, c, slv, st, pre_res, in_res

    def _short_practice_divs(pre_res: Dict[str, int], in_res: Dict[str, int]) -> List[str]:
        out = []
        for code in div_codes:
            d = div_map[code]
            pre_dates = len({s["date"] for s in prac_slots[code] if s["phase"] == "pre"})
            if in_res[code] < d.target_inseason_practices or (pre_dates > 0 and pre_res[code] < pre_dates):
                out.append(code)
        return out

    s3_model, s3_ctx, s3_solver, s3_status, s3_pre, s3_in = _solve_stage3a(s2_solver, s2_ctx)
    # Stage 2 model is no longer needed once Stage 3a has copied its hints.
    s2_model = None
    s2_solver = None
    s2_ctx = None
    _release_solver_memory()

    # Ordered Practice Flex Levers (follows Soft and Flex Rules bend order when present)
    prac_lever_order = ["practice_window_alignment", "solo_practices_odd_leagues", "overflow_practice_fields"]
    if getattr(config, "soft_flex_rules", None):
        from .soft_flex import flex_lever_order
        prac_lever_order = [lv for lv in flex_lever_order(config) if lv in prac_lever_order]

    for _lever in prac_lever_order:
        if _lever == "practice_window_alignment" and config.flex.active_practice_window_alignment():
            short = _short_practice_divs(s3_pre, s3_in)
            align = [
                c for c in short
                if div_map[c].window_aligned_practice_duration() < active_prac_durations[c]
            ]
            if align:
                prev_pre, prev_in = dict(s3_pre), dict(s3_in)
                for c in align:
                    active_prac_durations[c] = div_map[c].window_aligned_practice_duration()
                    _rebuild_prac_slots(c)
                s3_model, s3_ctx, s3_solver, s3_status, s3_pre, s3_in = _solve_stage3a(s3_solver, s3_ctx)
                for c in align:
                    flex_log.append({
                        "lever": "practice_window_alignment",
                        "division": c,
                        "duration_min": active_prac_durations[c],
                        "strict_practices": (prev_pre[c], prev_in[c]),
                        "flexed_practices": (s3_pre[c], s3_in[c]),
                    })
        elif _lever == "solo_practices_odd_leagues" and config.flex.active_solo_practices_odd_leagues():
            short = _short_practice_divs(s3_pre, s3_in)
            odd_short = [c for c in short if len(div_map[c].teams) % 2 == 1 and c not in active_solo_prac_divs]
            if odd_short:
                prev_pre, prev_in = dict(s3_pre), dict(s3_in)
                for c in odd_short:
                    active_solo_prac_divs.add(c)
                s3_model, s3_ctx, s3_solver, s3_status, s3_pre, s3_in = _solve_stage3a(s3_solver, s3_ctx)
                for c in odd_short:
                    flex_log.append({
                        "lever": "solo_practices_odd_leagues",
                        "division": c,
                        "n_teams": len(div_map[c].teams),
                        "strict_practices": (prev_pre[c], prev_in[c]),
                        "flexed_practices": (s3_pre[c], s3_in[c]),
                    })
        elif _lever == "overflow_practice_fields" and config.flex.active_overflow_practice_fields():
            short = _short_practice_divs(s3_pre, s3_in)
            ov_p_short = [c for c in short if div_map[c].overflow_practice_fields]
            if getattr(config, "soft_flex_rules", None):
                from .soft_flex import overflow_practice_allowed
                ov_p_short = [c for c in ov_p_short if overflow_practice_allowed(config, c)]
            if ov_p_short:
                prev_pre, prev_in = dict(s3_pre), dict(s3_in)
                for c in ov_p_short:
                    active_overflow_prac_divs.add(c)
                    _rebuild_prac_slots(c)
                s3_model, s3_ctx, s3_solver, s3_status, s3_pre, s3_in = _solve_stage3a(s3_solver, s3_ctx)
                for c in ov_p_short:
                    flex_log.append({
                        "lever": "overflow_practice_fields",
                        "division": c,
                        "fields": list(div_map[c].overflow_practice_fields),
                        "strict_practices": (prev_pre[c], prev_in[c]),
                        "flexed_practices": (s3_pre[c], s3_in[c]),
                    })

    if _short_practice_divs(s3_pre, s3_in):
        try:
            jm, jc, jslv, jst, jpre, jin = _solve_stage3a(
                s3_solver, s3_ctx, use_fixed_games=False, time_cap=min(30.0, stage_time_limit_sec)
            )
            if (sum(jin.values()), sum(jpre.values())) > (sum(s3_in.values()), sum(s3_pre.values())):
                s3_model, s3_ctx, s3_solver, s3_status, s3_pre, s3_in = jm, jc, jslv, jst, jpre, jin
                active_fixed_games = _extract_fixed_games(jslv, jc)
        except RuntimeError:
            pass

    stage_timings["stage3a_practices"] = round(time.perf_counter() - t3a, 3)

    # -----------------------------------------------------------------------
    # Stage 3d: Pure Soft "last event must be a game" minimization
    # -----------------------------------------------------------------------
    t3d = time.perf_counter()
    best_last_prac_count: Optional[int] = None
    s3d_solver, s3d_ctx, s3d_status = s3_solver, s3_ctx, s3_status
    if config.flex.soft_last_event_is_game:
        s3d_model, s3d_ctx = _build_model(
            include_practices=True,
            include_third_meeting=False,
            strict_fixed=strict_fixed,
            include_last_event_game=True,
            fixed_pre_practices=s3_pre,
            fixed_in_practices=s3_in,
            fixed_games=active_fixed_games,
            locked_external_rows=locked_ext,
        )
        _add_hint_from_solver(s3d_model, s3_solver, s3_ctx, s3d_ctx)
        if s3d_ctx["last_event_practice_vars"]:
            s3d_model.Minimize(sum(s3d_ctx["last_event_practice_vars"].values()))
            s3d_solver = _make_solver(min(15.0, stage_time_limit_sec))
            s3d_status = s3d_solver.Solve(s3d_model)
            if s3d_status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
                best_last_prac_count = sum(
                    int(s3d_solver.Value(v)) for v in s3d_ctx["last_event_practice_vars"].values()
                )
                # If fixed-games left teams ending on a practice, run one bounded joint check
                # so games on the final week can shift to eliminate last-event practices.
                if best_last_prac_count > 0:
                    j3d_model, j3d_ctx = _build_model(
                        include_practices=True,
                        include_third_meeting=True,
                        strict_fixed=strict_fixed,
                        include_last_event_game=True,
                        fixed_pre_practices=s3_pre,
                        fixed_in_practices=s3_in,
                        fixed_games=None,
                        locked_external_rows=locked_ext,
                    )
                    _add_hint_from_solver(j3d_model, s3d_solver, s3d_ctx, j3d_ctx)
                    j3d_model.Minimize(sum(j3d_ctx["last_event_practice_vars"].values()))
                    j3d_solver = _make_solver(min(20.0, stage_time_limit_sec))
                    j3d_model.Add(sum(j3d_ctx["last_event_practice_vars"].values()) <= best_last_prac_count)
                    j3d_status = j3d_solver.Solve(j3d_model)
                    if j3d_status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
                        j_cnt = sum(
                            int(j3d_solver.Value(v)) for v in j3d_ctx["last_event_practice_vars"].values()
                        )
                        if j_cnt < best_last_prac_count:
                            best_last_prac_count = j_cnt
                            s3d_model, s3d_ctx, s3d_solver, s3d_status = j3d_model, j3d_ctx, j3d_solver, j3d_status
                            active_fixed_games = _extract_fixed_games(j3d_solver, j3d_ctx)
            else:
                s3d_solver, s3d_ctx, s3d_status = s3_solver, s3_ctx, s3_status
    best_ov_game_cap: Dict[str, int] = {}
    stage_timings["stage3d_last_event_game"] = round(time.perf_counter() - t3d, 3)
    if s3_solver is not s3d_solver:
        s3_model = None
        s3_solver = None
        s3_ctx = None
    _release_solver_memory()

    # -----------------------------------------------------------------------
    # Stage 4: Home/Away orientation, chronological alternation & fairness
    # -----------------------------------------------------------------------
    t4 = time.perf_counter()
    ha_relaxed = False

    def _run_stage4(strict_ha: bool, use_fixed_games: bool = True):
        m, c = _build_model(
            include_practices=True,
            include_third_meeting=not use_fixed_games,
            strict_fixed=strict_fixed,
            include_orientation=True,
            ha_alternation_strict=strict_ha,
            include_last_event_game=config.flex.soft_last_event_is_game,
            fixed_pre_practices=s3_pre,
            fixed_in_practices=s3_in,
            fixed_overflow_game_cap=best_ov_game_cap or None,
            fixed_games=active_fixed_games if use_fixed_games else None,
            locked_external_rows=locked_ext,
        )
        _add_hint_from_solver(m, s3d_solver, s3d_ctx, c)
        if config.flex.soft_last_event_is_game and c["last_event_practice_vars"] and best_last_prac_count is not None:
            m.Add(sum(c["last_event_practice_vars"].values()) <= best_last_prac_count)

        # Fairness penalties: H/A imbalance, early/late spread, field spread
        ha_penalties = []
        el_penalties = []
        for code in div_codes:
            d = div_map[code]
            g_eq = solved_games[code]
            for t in d.teams:
                hc = c["home_count_vars"][(code, t)]
                ac = c["away_count_vars"][(code, t)]
                diff = m.NewIntVar(0, g_eq, f"hadiff_{_safe_name(code)}_{_safe_name(t)}")
                m.Add(diff >= hc - ac)
                m.Add(diff >= ac - hc)
                ha_penalties.append(diff)

                ev = c["early_game_vars"].get((code, t), [])
                lv = c["late_game_vars"].get((code, t), [])
                if ev and lv:
                    ed = m.NewIntVar(0, g_eq, f"eldiff_{_safe_name(code)}_{_safe_name(t)}")
                    m.Add(ed >= sum(ev) - sum(lv))
                    m.Add(ed >= sum(lv) - sum(ev))
                    el_penalties.append(ed)

        # Soft, relaxable multi-team coach conflict minimization (never hard/infeasible)
        coach_conflict_vars = []
        valid_coaches = getattr(config, "coach_assignments", None) or []
        if valid_coaches and getattr(config, "soft_flex_rules", None):
            from .soft_flex import coach_avoidance_enabled
            if not coach_avoidance_enabled(config):
                valid_coaches = []
        if valid_coaches:
            team_to_div = {t: code for code in div_codes for t in div_map[code].teams}
            # Build per-team per-date event entries: (var, start_min, end_min, event_uid)
            team_day_events: Dict[Tuple[str, date], List[Tuple[Any, int, int, Tuple[Any, ...]]]] = defaultdict(list)
            coach_teams_needed = {
                t for ca in valid_coaches for t in ca.teams if t in team_to_div
            }
            for t in coach_teams_needed:
                code = team_to_div[t]
                teams_list = div_map[code].teams
                pairs = pairs_by_div[code]
                slots = game_slots[code]
                if c.get("fixed_games") is not None:
                    for fg_code, pidx, sidx in c["fixed_games"]:
                        if fg_code != code:
                            continue
                        i, j = pairs[pidx]
                        if teams_list[i] == t or teams_list[j] == t:
                            s = slots[sidx]
                            st_m = int(s["start"]) if "start" in s else time_to_minutes(s["time"])
                            team_day_events[(t, s["date"])].append(
                                (1, st_m, st_m + int(s["duration"]), ("G", code, pidx, sidx))
                            )
                else:
                    for pidx, (i, j) in enumerate(pairs):
                        if teams_list[i] == t or teams_list[j] == t:
                            for sidx, s in enumerate(slots):
                                v = c["game_vars"].get((code, pidx, sidx))
                                if v is not None:
                                    st_m = int(s["start"]) if "start" in s else time_to_minutes(s["time"])
                                    team_day_events[(t, s["date"])].append(
                                        (v, st_m, st_m + int(s["duration"]), ("G", code, pidx, sidx))
                                    )
                pslots = prac_slots[code]
                for psidx, ps in enumerate(pslots):
                    v = c["team_prac_vars"].get((code, t, psidx))
                    if v is not None:
                        st_m = int(ps["start"]) if "start" in ps else time_to_minutes(ps["time"])
                        team_day_events[(t, ps["date"])].append(
                            (v, st_m, st_m + int(ps["duration"]), ("P", code, psidx))
                        )

            for cidx, ca in enumerate(valid_coaches):
                cteams = [t for t in ca.teams if t in team_to_div]
                if len(cteams) < 2:
                    continue
                for ti_idx in range(len(cteams)):
                    for tj_idx in range(ti_idx + 1, len(cteams)):
                        t1, t2 = cteams[ti_idx], cteams[tj_idx]
                        if t1 == t2:
                            continue
                        same_div = team_to_div[t1] == team_to_div[t2]
                        dates_1 = {dt for (tm, dt) in team_day_events.keys() if tm == t1}
                        dates_2 = {dt for (tm, dt) in team_day_events.keys() if tm == t2}
                        for dt in sorted(dates_1 & dates_2):
                            ev1 = team_day_events[(t1, dt)]
                            ev2 = team_day_events[(t2, dt)]
                            # Group ev1 by (start_min, end_min, same_uid_if_same_div)
                            groups1: Dict[Tuple[Any, ...], List[Any]] = defaultdict(list)
                            for v1, s1, e1, uid1 in ev1:
                                key1 = (s1, e1, uid1) if same_div else (s1, e1)
                                groups1[key1].append(v1)
                            pair_constraints = []
                            for key1, vars1 in groups1.items():
                                s1, e1 = key1[0], key1[1]
                                excl_uid = key1[2] if same_div else None
                                ov_vars2 = [
                                    v2 for v2, s2, e2, uid2 in ev2
                                    if s1 < e2 and s2 < e1 and (excl_uid is None or uid2 != excl_uid)
                                ]
                                if ov_vars2:
                                    pair_constraints.append((vars1, ov_vars2))
                            if pair_constraints:
                                ov = m.NewBoolVar(f"coach_ov_{cidx}_{ti_idx}_{tj_idx}_{dt.isoformat()}")
                                for vars1, ov_vars2 in pair_constraints:
                                    m.Add(sum(vars1) + sum(ov_vars2) <= 1 + ov)
                                coach_conflict_vars.append(ov)
        c["coach_conflict_vars"] = coach_conflict_vars

        _w = {
            "prefer_solo": PREFER_SOLO_PRACTICE_WEIGHT,
            "pair_used": 100,
            "third_excess": 50,
            "overflow_game": 30,
            "overflow_prac": 10,
            "ha_alt": 1000,
            "last_event": 400,
            "coach": 250,
        }
        if getattr(config, "soft_flex_rules", None):
            from .soft_flex import stage4_soft_weights
            _w = stage4_soft_weights(config)

        obj = (
            _w["pair_used"] * sum(c["pair_used_vars"].values())
            - _w["third_excess"] * sum(c["third_meeting_excess"])
            - 500 * sum(c["premature_third_vars"])
            - _w["ha_alt"] * sum(c["ha_alt_violation_vars"])
            - 20 * sum(ha_penalties)
            - 3 * sum(el_penalties)
            - _w["overflow_game"] * sum(v for lst in c["overflow_game_occ_by_div"].values() for v in lst)
            - _w["overflow_prac"] * sum(v for lst in c["overflow_prac_occ_by_div"].values() for v in lst)
            - (_w["last_event"] * sum(c["last_event_practice_vars"].values()) if (config.flex.soft_last_event_is_game and c["last_event_practice_vars"]) else 0)
            - (_w["coach"] * sum(coach_conflict_vars) if coach_conflict_vars else 0)
            - (_w["prefer_solo"] * sum(c["prefer_solo_shared_vars"]) if c.get("prefer_solo_shared_vars") else 0)
            - (200 * sum(c["soft_flex_penalty_vars"]) if c.get("soft_flex_penalty_vars") else 0)
            - (300 * sum(c["soft_flex_date_penalties"]) if c.get("soft_flex_date_penalties") else 0)
            - (180 * sum(c["bye_practice_miss_vars"]) if c.get("bye_practice_miss_vars") else 0)
            - (120 * sum(c["sat_split_penalties"]) if c.get("sat_split_penalties") else 0)
            - (500 * sum(c["field_min_shortfall_vars"]) if c.get("field_min_shortfall_vars") else 0)
            - (sum(c["field_min_extra_penalties"]) if c.get("field_min_extra_penalties") else 0)
        )
        m.Maximize(obj)
        slv = _make_solver(polish_time_limit_sec)
        st = slv.Solve(m)
        return m, c, slv, st

    s4_model, s4_ctx, s4_solver, s4_status = _run_stage4(strict_ha=True, use_fixed_games=True)
    _fg_coach_rem = (
        sum(int(s4_solver.Value(v)) for v in s4_ctx.get("coach_conflict_vars", []))
        if s4_status in (cp_model.OPTIMAL, cp_model.FEASIBLE)
        else 0
    )
    if s4_status not in (cp_model.OPTIMAL, cp_model.FEASIBLE) or _fg_coach_rem > 0:
        jm4, jc4, jslv4, jst4 = _run_stage4(strict_ha=True, use_fixed_games=False)
        if jst4 in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            s4_model, s4_ctx, s4_solver, s4_status = jm4, jc4, jslv4, jst4
    if s4_status not in (cp_model.OPTIMAL, cp_model.FEASIBLE) and config.flex.active_ha_alternation_flex():
        ha_relaxed = True
        s4_model, s4_ctx, s4_solver, s4_status = _run_stage4(strict_ha=False)
        flex_log.append({
            "lever": "ha_alternation_flex",
            "division": "ALL",
            "violations": sum(int(s4_solver.Value(v)) for v in s4_ctx["ha_alt_violation_vars"]),
        })

    if s4_status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        raise RuntimeError(f"Stage 4 failed with status {s4_solver.StatusName(s4_status)}.")

    stage_timings["stage4_orientation_fairness"] = round(time.perf_counter() - t4, 3)
    s3d_model = None
    s3d_solver = None
    s3d_ctx = None
    s3_model = None
    s3_solver = None
    s3_ctx = None
    _release_solver_memory()

    # -----------------------------------------------------------------------
    # Extract Schedule DataFrame
    # -----------------------------------------------------------------------
    rows: List[Dict[str, Any]] = []
    for code in div_codes:
        d = div_map[code]
        teams = d.teams
        pairs = pairs_by_div[code]
        slots = game_slots[code]
        fg_set = s4_ctx.get("fixed_games")
        for pidx, (i, j) in enumerate(pairs):
            ti, tj = teams[i], teams[j]
            for sidx, s in enumerate(slots):
                is_g = ((code, pidx, sidx) in fg_set) if fg_set is not None else (s4_solver.Value(s4_ctx["game_vars"][(code, pidx, sidx)]) == 1)
                if is_g:
                    hi_var = s4_ctx["pair_date_home_i"].get((code, pidx, s["date"]))
                    is_i_home = (s4_solver.Value(hi_var) == 1) if hi_var is not None else True
                    se_matches = [
                        se for se in config.active_special_events_for(code, s["date"])
                        if se.event_type == "Game" and se.counts_toward_standings
                    ]
                    ev_label = se_matches[0].event_name if se_matches else ""
                    rows.append({
                        "Date": s["date"],
                        "Day": s["date"].strftime("%a"),
                        "Time": s["time"],
                        "Field": s["field"],
                        "League": code,
                        "Type": "Game",
                        "Home": ti if is_i_home else tj,
                        "Away": tj if is_i_home else ti,
                        "Event": ev_label,
                        "Counts Toward Standings": "Yes",
                        "_duration_min": int(s["duration"]),
                    })

        pslots = prac_slots[code]
        for pidx, ps in enumerate(pslots):
            assigned = [t for t in teams if (code, t, pidx) in s4_ctx["team_prac_vars"] and s4_solver.Value(s4_ctx["team_prac_vars"][(code, t, pidx)]) == 1]
            if not assigned:
                continue
            rows.append({
                "Date": ps["date"],
                "Day": ps["date"].strftime("%a"),
                "Time": ps["time"],
                "Field": ps["field"],
                "League": code,
                "Type": "Practice",
                "Home": assigned[0],
                "Away": assigned[1] if len(assigned) > 1 else "",
                "Event": "",
                "Counts Toward Standings": "",
                "_duration_min": int(ps["duration"]),
            })

    if scrims_placed_early:
        rice_rows = pre_rice_rows
        non_standing_rows = pre_non_standing_rows
        rows.extend(rice_rows)
        rows.extend(non_standing_rows)
        scrimmage_shortfalls = pre_scrimmage_shortfalls
    else:
        rice_rows = _schedule_rice_day_rows(config)
        rows.extend(rice_rows)
        non_standing_rows, scrimmage_shortfalls = _schedule_non_standing_games(config, rows)
        rows.extend(non_standing_rows)

    open_rows = build_open_slots(config, rows)
    for orow in open_rows:
        orow.setdefault("Event", "")
        orow.setdefault("Counts Toward Standings", "")
    clean_rows = [{k: v for k, v in r.items() if not k.startswith("_")} for r in rows] + open_rows
    sched_df = pd.DataFrame(
        clean_rows,
        columns=["Date", "Day", "Time", "Field", "League", "Type", "Home", "Away", "Event", "Counts Toward Standings"],
    )
    if not sched_df.empty:
        sched_df["_sort_min"] = sched_df["Time"].map(time_to_minutes)
        sched_df = sched_df.sort_values(["Date", "_sort_min", "Field", "League"]).drop(columns=["_sort_min"]).reset_index(drop=True)

    total_sec = round(time.perf_counter() - t_total_start, 3)
    overflow_games_used = {
        c: sum(int(s4_solver.Value(v)) for v in s4_ctx["overflow_game_occ_by_div"][c])
        for c in div_codes
        if s4_ctx["overflow_game_occ_by_div"][c]
    }
    overflow_pracs_used = {
        c: sum(int(s4_solver.Value(v)) for v in s4_ctx["overflow_prac_occ_by_div"][c])
        for c in div_codes
        if s4_ctx["overflow_prac_occ_by_div"][c]
    }
    last_prac_teams = (
        sum(int(s4_solver.Value(v)) for v in s4_ctx["last_event_practice_vars"].values())
        if s4_ctx.get("last_event_practice_vars")
        else 0
    )

    sched_df.attrs["active_practice_durations"] = dict(active_prac_durations)
    coach_conflicts_found = find_coach_conflicts(sched_df, config)
    coach_conflict_details = [
        {
            **cc,
            "date": cc["date"].isoformat() if hasattr(cc["date"], "isoformat") else str(cc["date"]),
        }
        for cc in coach_conflicts_found
    ]

    attrs: Dict[str, Any] = {
        "solved_equal_game_counts": solved_games,
        "solved_equal_preseason_practices": s3_pre,
        "solved_equal_inseason_practices": s3_in,
        "third_meeting_rule_relaxed": third_meeting_relaxed,
        "premature_third_violations": sum(int(s4_solver.Value(v)) for v in s4_ctx["premature_third_vars"]),
        "ha_alternation_relaxed": ha_relaxed,
        "ha_alternation_violations": sum(int(s4_solver.Value(v)) for v in s4_ctx["ha_alt_violation_vars"]),
        "last_event_practice_teams": last_prac_teams,
        "coach_conflicts_remaining": len(coach_conflict_details),
        "coach_conflict_details": coach_conflict_details,
        "flex_rules_activated": sorted({entry["lever"] for entry in flex_log}),
        "flex_log": flex_log,
        "overflow_games_used": overflow_games_used,
        "overflow_practices_used": overflow_pracs_used,
        "active_practice_durations": dict(active_prac_durations),
        "primary_optima_proven": (
            s2_status == cp_model.OPTIMAL and s3_status == cp_model.OPTIMAL
        ),
        "stage_timings": stage_timings,
        "scrimmage_shortfalls": scrimmage_shortfalls,
        "scrimmages_scheduled": sum(1 for r in non_standing_rows if r.get("Type") == "Scrimmage"),
        "exhibitions_scheduled": len(rice_rows) + sum(1 for r in non_standing_rows if r.get("Type") == "Exhibition"),
        "total_solve_seconds": total_sec,
        "capacity_report": capacity_report.to_dict(),
    }
    sched_df.attrs.update(attrs)
    return SolveResult(
        schedule_df=sched_df,
        solve_seconds=total_sec,
        stage_timings=stage_timings,
        flex_log=flex_log,
        attrs=attrs,
        capacity_report=capacity_report,
    )


def _add_soft_flex_constraints(
    model: cp_model.CpModel,
    ctx: Dict[str, Any],
    config: SeasonConfig,
    div_map: Dict[str, DivisionConfig],
    include_practices: bool,
    fixed_games: Optional[Set[Tuple[str, int, int]]],
    fixed_team_game_dates: Dict[Tuple[str, str], Set[date]],
    game_slots: Optional[Dict[str, List[Dict[str, Any]]]] = None,
    prac_slots: Optional[Dict[str, List[Dict[str, Any]]]] = None,
) -> None:
    """
    Apply enforceable rows of the optional 'Soft and Flex Rules' tab:
      * Max activities (games + practices) per team per ISO week, per league.
      * Weeknight assignment:
          - Rotate mode: each team uses at most N of the listed weeknights per ISO week,
            scoped by Counts ('Games only' vs 'All activities'), plus optional 'league uses
            all listed nights every week'. Hard when Priority == 'Must', soft penalty otherwise.
          - Fixed mode: each team gets ONE primary weeknight from Allowed Nights for the
            entire season (hard when Priority == 'Must', soft penalty otherwise), with optional
            'league uses all listed nights every week' (each listed night assigned teams).
      * Minimum games per team at a named field (e.g. a league's named-field minimum) with ordered fallback
        (weeknight at field -> Saturday at field -> overflow fallback field).
      * Saturday dedicated-field split between two leagues sharing two fields (e.g. two leagues on two shared fields).
    No-op when the tab is missing or those rows are blank.
    """
    from .soft_flex import (
        field_minimum_rules,
        max_activities_for,
        normalize_weeknight_mode,
        saturday_split_rules,
        weeknight_rule_for,
    )

    prac_by_div = ctx.get("team_date_prac_vars_by_div", {}) if include_practices else {}
    penalties: List[Any] = ctx.setdefault("soft_flex_penalty_vars", [])
    fm_shortfalls: List[Any] = ctx.setdefault("field_min_shortfall_vars", [])
    fm_extra: List[Any] = ctx.setdefault("field_min_extra_penalties", [])
    sat_penalties: List[Any] = ctx.setdefault("sat_split_penalties", [])

    def game_terms(code: str, t: str, dt: date) -> Tuple[List[Any], bool]:
        if fixed_games is not None:
            return [], dt in fixed_team_game_dates.get((code, t), set())
        return list(ctx["team_date_game_vars"].get((code, t, dt), [])), False

    def prac_terms(code: str, t: str, dt: date) -> List[Any]:
        tdp = prac_by_div.get(code)
        if not tdp:
            return []
        return list(tdp.get((t, dt), []))

    # --- 1. Per-league weekly activity cap & weeknight rules ---
    for code, d in div_map.items():
        teams = d.teams
        safe = _safe_name(code)
        dates: Set[date] = set()
        for (c2, _t2, dt) in ctx["team_date_game_vars"].keys():
            if c2 == code:
                dates.add(dt)
        if fixed_games is not None:
            for t in teams:
                dates |= set(fixed_team_game_dates.get((code, t), set()))
        tdp = prac_by_div.get(code)
        if tdp:
            for (_t, dt) in tdp.keys():
                dates.add(dt)
        if not dates:
            continue

        # Max activities (games + practices) per team per ISO week.
        # The required division field replaces legacy rows.
        from .config import _MISSING_TOUCHES
        touches = getattr(d, "max_touches_per_week", _MISSING_TOUCHES)
        cap = max_activities_for(config, code) if touches is _MISSING_TOUCHES else None
        if cap is not None:
            for t in teams:
                by_week: Dict[Tuple[int, int], List[Any]] = defaultdict(list)
                fixed_by_week: Dict[Tuple[int, int], int] = defaultdict(int)
                for dt in dates:
                    iso = dt.isocalendar()
                    wk = (iso[0], iso[1])
                    gv, gfix = game_terms(code, t, dt)
                    if gfix:
                        fixed_by_week[wk] += 1
                    by_week[wk].extend(gv)
                    by_week[wk].extend(prac_terms(code, t, dt))
                for wk in set(by_week) | set(fixed_by_week):
                    terms = by_week.get(wk, [])
                    limit = max(0, int(cap) - fixed_by_week.get(wk, 0))
                    if terms:
                        model.Add(sum(terms) <= limit)

        # Weeknight assignment (Rotate or Fixed)
        wr = weeknight_rule_for(config, code)
        if wr is None:
            continue
        mode = normalize_weeknight_mode(wr.mode_toggle)
        nights = [n for n in wr.allowed_nights if n <= 4]
        if not nights:
            continue
        hard = (wr.priority == "Must")
        counts_scope = wr.counts or "All activities"
        use_games = (counts_scope != "Practices only")
        use_pracs = (counts_scope != "Games only") and include_practices

        if mode == "rotate":
            n_per = wr.nights_per_week
            if not n_per:
                continue
            # If Games only and games are already fixed, nothing left to constrain here.
            if not use_pracs and fixed_games is not None:
                continue
            weeks: Dict[Tuple[int, int], Dict[int, List[date]]] = defaultdict(lambda: defaultdict(list))
            for dt in dates:
                if dt.weekday() in nights:
                    iso = dt.isocalendar()
                    weeks[(iso[0], iso[1])][dt.weekday()].append(dt)
            for t in teams:
                for wk, by_night in weeks.items():
                    used_vars = []
                    for wd, dts in by_night.items():
                        terms: List[Any] = []
                        const = False
                        for dt in dts:
                            if use_games:
                                gv, gfix = game_terms(code, t, dt)
                                const = const or gfix
                                terms.extend(gv)
                            if use_pracs:
                                terms.extend(prac_terms(code, t, dt))
                        if const:
                            used_vars.append(1)
                        elif terms:
                            u = model.NewBoolVar(f"wn_{safe}_{_safe_name(t)}_{wk[1]}_{wd}")
                            model.AddMaxEquality(u, terms)
                            used_vars.append(u)
                    if len(used_vars) <= int(n_per):
                        continue
                    if hard:
                        model.Add(sum(used_vars) <= int(n_per))
                    else:
                        viol = model.NewIntVar(0, len(nights), f"wnviol_{safe}_{_safe_name(t)}_{wk[1]}")
                        model.Add(viol >= sum(used_vars) - int(n_per))
                        penalties.append(viol)
            if _yes(wr.setting_min):
                for wk, by_night in weeks.items():
                    if any(wd not in by_night for wd in nights):
                        continue
                    for wd in nights:
                        terms = []
                        const = False
                        for t in teams:
                            for dt in by_night[wd]:
                                if use_games:
                                    gv, gfix = game_terms(code, t, dt)
                                    const = const or gfix
                                    terms.extend(gv)
                                if use_pracs:
                                    terms.extend(prac_terms(code, t, dt))
                        if const or not terms:
                            continue
                        if hard:
                            model.Add(sum(terms) >= 1)
                        else:
                            miss = model.NewBoolVar(f"wnmiss_{safe}_{wk[1]}_{wd}")
                            model.Add(sum(terms) + miss >= 1)
                            penalties.append(miss)

        elif mode == "fixed":
            if not use_pracs and fixed_games is not None:
                continue
            fix_wn: Dict[Tuple[str, int], cp_model.IntVar] = {}
            for t in teams:
                t_vars = []
                for wd in nights:
                    v = model.NewBoolVar(f"fixwn_{safe}_{_safe_name(t)}_{wd}")
                    fix_wn[(t, wd)] = v
                    t_vars.append(v)
                model.Add(sum(t_vars) == 1)
            # League uses all listed nights (assign at least 2 teams per night when possible so pairs can play)
            if _yes(wr.setting_min) and len(nights) >= 2:
                min_per = 2 if len(teams) >= 2 * len(nights) else 1
                for wd in nights:
                    model.Add(sum(fix_wn[(t, wd)] for t in teams) >= min_per)
            for t in teams:
                for dt in sorted(dates):
                    wd = dt.weekday()
                    if wd not in nights:
                        continue
                    terms = []
                    const = False
                    if use_games:
                        gv, gfix = game_terms(code, t, dt)
                        const = const or gfix
                        terms.extend(gv)
                    if use_pracs:
                        terms.extend(prac_terms(code, t, dt))
                    if not const and not terms:
                        continue
                    chosen = fix_wn[(t, wd)]
                    if hard:
                        if const:
                            model.Add(chosen == 1)
                        else:
                            model.Add(sum(terms) <= chosen)
                    else:
                        if const:
                            viol = model.NewBoolVar(f"fwnv_{safe}_{_safe_name(t)}_{dt.isoformat()}")
                            model.Add(viol >= 1 - chosen)
                            penalties.append(50 * viol)
                        else:
                            viol = model.NewBoolVar(f"fwnv_{safe}_{_safe_name(t)}_{dt.isoformat()}")
                            model.Add(sum(terms) <= chosen + viol)
                            penalties.append(50 * viol)

    # --- 2. Minimum games per team at a named field (runs whenever games are variables) ---
    if fixed_games is None and game_slots:
        for fmr in field_minimum_rules(config):
            target_f = fmr.field_name.strip().lower()
            min_g = int(fmr.min_value or 0)
            if not target_f or min_g <= 0:
                continue
            hard_fm = (fmr.priority == "Must")
            for code, d in div_map.items():
                if not fmr.applies_to(code):
                    continue
                slots = game_slots.get(code, [])
                if not slots:
                    continue
                safe = _safe_name(code)
                fb_fields = {parse_overflow_field_spec(sp)[0].lower() for sp in d.overflow_game_fields}
                target_sidxs = {i for i, sl in enumerate(slots) if sl["field"].strip().lower() == target_f}
                fb_sidxs = {i for i, sl in enumerate(slots) if sl["field"].strip().lower() in fb_fields}
                qual_sidxs = target_sidxs | fb_sidxs
                if not qual_sidxs:
                    continue
                # Per-team minimum
                teams = d.teams
                for t_idx, t in enumerate(teams):
                    t_qual = []
                    n_t = len(teams)
                    pidx = 0
                    for i in range(n_t):
                        for j in range(i + 1, n_t):
                            if i == t_idx or j == t_idx:
                                for sidx in qual_sidxs:
                                    gv = ctx["game_vars"].get((code, pidx, sidx))
                                    if gv is not None:
                                        t_qual.append(gv)
                            pidx += 1
                    if not t_qual:
                        continue
                    if hard_fm:
                        model.Add(sum(t_qual) >= min_g)
                    else:
                        sh = model.NewIntVar(0, min_g, f"fmsh_{safe}_{_safe_name(t)}")
                        model.Add(sum(t_qual) + sh >= min_g)
                        fm_shortfalls.append(sh)
                # Ordered fallback tier preferences on occupied slots
                for c2, sl, occ in ctx["game_slot_occs"]:
                    if c2 != code:
                        continue
                    if sl.get("is_field_min"):
                        tier = int(sl.get("field_min_tier", 1))
                        fm_extra.append((2 if tier == 1 else 15) * occ)
                    elif sl.get("field_order_rank", 0) > 0 and not sl.get("is_overflow"):
                        fm_extra.append(int(sl["field_order_rank"]) * occ)

    # --- 3. Saturday dedicated-field split between two leagues sharing two fields ---
    sat_rules = saturday_split_rules(config)
    if sat_rules and (fixed_games is None or include_practices):
        occ_by_div_df: Dict[Tuple[str, date, str], List[Any]] = defaultdict(list)
        const_by_div_df: Dict[Tuple[str, date, str], int] = defaultdict(int)
        if fixed_games is None:
            for c2, sl, occ in ctx["game_slot_occs"]:
                if sl["date"].weekday() == 5:
                    occ_by_div_df[(c2, sl["date"], sl["field"].strip().lower())].append(occ)
        else:
            for c2, _pidx, sidx in fixed_games:
                sl = game_slots[c2][sidx]
                if sl["date"].weekday() == 5:
                    const_by_div_df[(c2, sl["date"], sl["field"].strip().lower())] += 1
        if include_practices:
            for (c2, _t, pidx), pv in ctx["team_prac_vars"].items():
                ps = prac_slots[c2][pidx]
                if ps["date"].weekday() == 5:
                    occ_by_div_df[(c2, ps["date"], ps["field"].strip().lower())].append(pv)
        from .soft_flex import saturday_split_entries, saturday_window_assignments
        for sat_rule, (la, lb, fa, fb, pri) in saturday_split_entries(config):
            if la not in div_map or lb not in div_map:
                continue
            fa_l, fb_l = fa.strip().lower(), fb.strip().lower()
            all_keys = set(occ_by_div_df.keys()) | set(const_by_div_df.keys())
            sats = sorted({
                dt for (c2, dt, fl) in all_keys
                if c2 in (la, lb) and fl in (fa_l, fb_l)
            })
            hard_sat = (pri == "Must")
            for dt in sats:
                windowed = saturday_window_assignments(config, dt)
                match = next((t for t in windowed if frozenset(t[:2]) == frozenset((la, lb))), None)
                if sat_rule.has_window:
                    if not sat_rule.in_window(dt) or match != (la, lb, fa, fb, pri):
                        continue
                    wrong = (
                        occ_by_div_df.get((la, dt, fb_l), [])
                        + occ_by_div_df.get((lb, dt, fa_l), [])
                    )
                    for k, v in enumerate(wrong):
                        if hard_sat:
                            model.Add(v == 0)
                        else:
                            sat_penalties.append(50 * v)
                            ctx.setdefault("saturday_window_practice_penalties", []).append(v)
                    continue
                if match is not None:
                    continue  # a dated window overrides an undated split on that Saturday
                la_fa = occ_by_div_df.get((la, dt, fa_l), [])
                la_fb = occ_by_div_df.get((la, dt, fb_l), [])
                lb_fa = occ_by_div_df.get((lb, dt, fa_l), [])
                lb_fb = occ_by_div_df.get((lb, dt, fb_l), [])
                c_la_fa = const_by_div_df.get((la, dt, fa_l), 0)
                c_la_fb = const_by_div_df.get((la, dt, fb_l), 0)
                c_lb_fa = const_by_div_df.get((lb, dt, fa_l), 0)
                c_lb_fb = const_by_div_df.get((lb, dt, fb_l), 0)
                has_la = bool(la_fa or la_fb or c_la_fa or c_la_fb)
                has_lb = bool(lb_fa or lb_fb or c_lb_fa or c_lb_fb)
                if not has_la or not has_lb:
                    continue
                # assign_1 == 1 => la gets fa, lb gets fb; assign_1 == 0 => la gets fb, lb gets fa
                assign_1 = model.NewBoolVar(f"satsplit_{_safe_name(la)}_{_safe_name(lb)}_{dt.isoformat()}")
                if c_la_fa + c_lb_fb > c_la_fb + c_lb_fa:
                    model.Add(assign_1 == 1)
                elif c_la_fb + c_lb_fa > c_la_fa + c_lb_fb:
                    model.Add(assign_1 == 0)
                for k, v in enumerate(la_fa + lb_fb):
                    if hard_sat:
                        model.Add(v <= assign_1)
                    else:
                        viol = model.NewBoolVar(f"ssv1_{_safe_name(la)}_{dt.isoformat()}_{k}")
                        model.Add(viol >= v - assign_1)
                        sat_penalties.append(50 * viol)
                for k, v in enumerate(la_fb + lb_fa):
                    if hard_sat:
                        model.Add(v <= 1 - assign_1)
                    else:
                        viol = model.NewBoolVar(f"ssv0_{_safe_name(la)}_{dt.isoformat()}_{k}")
                        model.Add(viol >= v - (1 - assign_1))
                        sat_penalties.append(50 * viol)


    # --- 4. Bye-team practice on Saturday game days (generic, soft/flex or hard) ---
    if include_practices:
        from .soft_flex import (
            bye_practice_rule_for,
            preferred_last_practice_for,
            preferred_window_days_rules_for,
        )
        bye_miss_vars: List[Any] = ctx.setdefault("bye_practice_miss_vars", [])
        date_penalties: List[Any] = ctx.setdefault("soft_flex_date_penalties", [])

        for code, d in div_map.items():
            safe = _safe_name(code)
            teams = d.teams
            tdp = prac_by_div.get(code) or {}
            br = bye_practice_rule_for(config, code)
            if br is not None and tdp:
                hard_bye = (br.priority == "Must")
                sat_prac_dates = sorted({dt for (_t, dt) in tdp.keys() if dt.weekday() == 5})
                for dt in sat_prac_dates:
                    if fixed_games is not None:
                        playing = {t for t in teams if dt in fixed_team_game_dates.get((code, t), set())}
                        if len(playing) < 2:
                            continue
                        for t in teams:
                            if t in playing:
                                continue
                            p_vars = list(tdp.get((t, dt), []))
                            if not p_vars:
                                continue
                            if hard_bye:
                                model.Add(sum(p_vars) >= 1)
                            else:
                                miss = model.NewBoolVar(f"byemiss_{safe}_{_safe_name(t)}_{dt.isoformat()}")
                                model.Add(sum(p_vars) + miss >= 1)
                                bye_miss_vars.append(miss)
                    else:
                        all_g = []
                        for t in teams:
                            all_g.extend(ctx["team_date_game_vars"].get((code, t, dt), []))
                        if not all_g:
                            continue
                        div_plays = model.NewBoolVar(f"byediv_{safe}_{dt.isoformat()}")
                        model.AddMaxEquality(div_plays, all_g)
                        for t in teams:
                            p_vars = list(tdp.get((t, dt), []))
                            if not p_vars:
                                continue
                            g_vars = list(ctx["team_date_game_vars"].get((code, t, dt), []))
                            if hard_bye:
                                model.Add(sum(g_vars) + sum(p_vars) >= div_plays)
                            else:
                                miss = model.NewBoolVar(f"byemiss_{safe}_{_safe_name(t)}_{dt.isoformat()}")
                                model.Add(sum(g_vars) + sum(p_vars) + miss >= div_plays)
                                bye_miss_vars.append(miss)

            # --- 5. Preferred last practice date (FLEX rule) ---
            plp = preferred_last_practice_for(config, code)
            if plp is not None and tdp:
                cutoff_dt, plp_prio = plp
                hard_plp = (plp_prio == "Must")
                for (t, dt), p_vars in tdp.items():
                    if dt > cutoff_dt and p_vars:
                        if hard_plp:
                            model.Add(sum(p_vars) == 0)
                        else:
                            date_penalties.extend(p_vars)

    # --- 6. Preferred allowed days in date window (FLEX rule; applies to games & practices) ---
    from .soft_flex import preferred_window_days_rules_for as _pwr_for
    _dp: List[Any] = ctx.setdefault("soft_flex_date_penalties", [])
    for code, d in div_map.items():
        tdp = prac_by_div.get(code) or {}
        for pwr in _pwr_for(config, code):
            allowed_set = set(pwr.allowed_nights)
            hard_pwr = (pwr.priority == "Must")
            c_scope = pwr.counts or "All activities"
            u_games = (c_scope != "Practices only")
            u_pracs = (c_scope != "Games only") and include_practices
            w_start = date.fromisoformat(pwr.window_start) if pwr.window_start else date.min
            w_end = date.fromisoformat(pwr.window_end) if pwr.window_end else date.max
            if u_pracs and tdp:
                for (t, dt), p_vars in tdp.items():
                    if w_start <= dt <= w_end and dt.weekday() not in allowed_set and p_vars:
                        if hard_pwr:
                            model.Add(sum(p_vars) == 0)
                        else:
                            _dp.extend(p_vars)
            if u_games and fixed_games is None:
                for (c2, t, dt), g_vars in ctx["team_date_game_vars"].items():
                    if c2 == code and w_start <= dt <= w_end and dt.weekday() not in allowed_set and g_vars:
                        if hard_pwr:
                            model.Add(sum(g_vars) == 0)
                        else:
                            _dp.extend(g_vars)


def _yes(raw: Any) -> bool:
    return str(raw or "").strip().lower() in {"yes", "y", "true", "1"}
