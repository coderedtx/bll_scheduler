"""
Rainout rescheduling engine:
  Mode 1: Surgical Makeup (ranked legal open slots for individual rained-out events).
  Mode 2: Minimal-Disruption Remaining-Season Re-Solve (locks all completed events
          <= as_of_date inside CP-SAT and minimizes teams affected first, then events
          moved, while restoring full-season parity and honoring ordered flex rules).
"""

from __future__ import annotations

import itertools
import os
import re
import time
from collections import defaultdict
from datetime import date, timedelta
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

import pandas as pd
from ortools.sat.python import cp_model

from .config import (
    DivisionConfig,
    SeasonConfig,
    format_time_str,
    parse_optional_date,
    time_to_minutes,
    field_prefers_solo_practices,
)
from .solver import (
    add_game_spacing_constraints,
    build_division_game_slots,
    build_division_practice_slots,
    build_open_slots,
)


def _safe_name(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9_]+", "_", str(s))


def _to_date(val: Any) -> date:
    d = parse_optional_date(val)
    if d is None:
        raise ValueError(f"Cannot parse date: {val!r}")
    return d


def _normalize_active_df(schedule_df: pd.DataFrame) -> pd.DataFrame:
    df = schedule_df.copy()
    df["_orig_idx"] = df.index
    df = df[df["Type"].isin(["Game", "Practice"])].copy()
    df["Date"] = df["Date"].map(_to_date)
    df["Time"] = df["Time"].map(format_time_str)
    df["Home"] = df["Home"].fillna("").astype(str).str.strip()
    df["Away"] = df["Away"].fillna("").astype(str).str.strip()
    df["_start_min"] = df["Time"].map(time_to_minutes)
    return df


# ---------------------------------------------------------------------------
# Mode 1: Surgical Makeup
# ---------------------------------------------------------------------------

def find_surgical_makeups(
    config: SeasonConfig,
    schedule_df: pd.DataFrame,
    rained_out_indices: Sequence[int],
    as_of_date: Optional[date] = None,
    allow_overflow: bool = True,
    max_candidates: int = 10,
) -> Dict[int, pd.DataFrame]:
    """
    For each rained-out event index in schedule_df, return a ranked DataFrame of
    legal open makeup slots on dates > as_of_date (or >= event date).
    """
    active = _normalize_active_df(schedule_df)
    div_map = config.division_map()
    attrs = getattr(schedule_df, "attrs", {}) or {}
    active_prac_durs: Dict[str, int] = attrs.get("active_practice_durations") or {}
    excl_set = set(int(i) for i in rained_out_indices)
    kept = active[~active["_orig_idx"].isin(excl_set)].copy()

    # Build occupied physical intervals & team busy dates from kept events
    occ_intervals: Dict[Tuple[date, str], List[Tuple[int, int]]] = defaultdict(list)
    team_busy: Dict[Tuple[str, str], Set[date]] = defaultdict(set)
    team_date_times: Dict[Tuple[str, str, date], List[str]] = defaultdict(list)

    for _, r in kept.iterrows():
        div = div_map.get(r["League"])
        if r["Type"] == "Game":
            dur = int(div.game_duration_min) if div else 90
        else:
            dur = int(active_prac_durs.get(r["League"], div.practice_duration_min if div else 90))
        st = int(r["_start_min"])
        occ_intervals[(r["Date"], r["Field"])].append((st, st + dur))
        for t in (r["Home"], r["Away"]):
            if t:
                team_busy[(r["League"], t)].add(r["Date"])
                team_date_times[(r["League"], t, r["Date"])].append(r["Time"])

    def _field_free(dt: date, fld: str, st: int, dur: int) -> bool:
        en = st + dur
        for a, b in occ_intervals.get((dt, fld), []):
            if st < b and a < en:
                return False
        return True

    results: Dict[int, pd.DataFrame] = {}
    for orig_idx in rained_out_indices:
        match = active[active["_orig_idx"] == int(orig_idx)]
        if match.empty:
            results[int(orig_idx)] = pd.DataFrame()
            continue
        ev = match.iloc[0]
        code = ev["League"]
        div = div_map.get(code)
        if div is None:
            results[int(orig_idx)] = pd.DataFrame()
            continue

        min_d = (as_of_date + timedelta(days=1)) if as_of_date else (ev["Date"] + timedelta(days=1))
        et = ev["Type"]
        if et == "Game":
            slots = build_division_game_slots(config, div, include_overflow=allow_overflow, min_date=min_d)
        else:
            pdur = int(active_prac_durs.get(code, div.practice_duration_min))
            slots = build_division_practice_slots(
                config, div, practice_duration_min=pdur, include_overflow=allow_overflow, min_date=min_d
            )

        ev_teams = [t for t in (ev["Home"], ev["Away"]) if t]
        late_set = {format_time_str(x) for x in div.late_times}
        early_set = {format_time_str(x) for x in div.early_times}

        cands = []
        for s in slots:
            dt = s["date"]
            fld = s["field"]
            tm = s["time"]
            st = int(s["start"])
            dur = int(s["duration"])
            if not _field_free(dt, fld, st, dur):
                continue
            # No doubleheaders
            if any(dt in team_busy[(code, t)] for t in ev_teams):
                continue
            # Fri-late -> Sat-early rest
            rest_bad = False
            if dt.weekday() == 5 and tm in early_set:
                fri = dt - timedelta(days=1)
                if any(any(x in late_set for x in team_date_times.get((code, t, fri), [])) for t in ev_teams):
                    rest_bad = True
            if dt.weekday() == 4 and tm in late_set:
                sat = dt + timedelta(days=1)
                if any(any(x in early_set for x in team_date_times.get((code, t, sat), [])) for t in ev_teams):
                    rest_bad = True
            if rest_bad:
                continue

            # Score: prefer primary field, closer date to original rainout, non-late slot
            days_away = abs((dt - ev["Date"]).days)
            score = 100 - days_away - (25 if s.get("is_overflow") else 0) - (5 if tm in late_set else 0)
            cands.append({
                "Date": dt,
                "Day": dt.strftime("%a"),
                "Time": tm,
                "Field": fld,
                "Overflow": bool(s.get("is_overflow")),
                "Days After Rainout": (dt - ev["Date"]).days,
                "Score": score,
            })

        cand_df = pd.DataFrame(cands)
        if not cand_df.empty:
            cand_df = cand_df.sort_values(["Score", "Date", "Time"], ascending=[False, True, True]).head(max_candidates).reset_index(drop=True)
        results[int(orig_idx)] = cand_df

    return results


def apply_surgical_makeups(
    schedule_df: pd.DataFrame,
    config: SeasonConfig,
    moves: Dict[int, Dict[str, Any]],
) -> pd.DataFrame:
    """Apply selected surgical makeup moves {orig_idx: {'Date': ..., 'Time': ..., 'Field': ...}}."""
    df = schedule_df[schedule_df["Type"].isin(["Game", "Practice"])].copy()
    div_map = config.division_map()
    attrs = dict(getattr(schedule_df, "attrs", {}) or {})
    active_prac_durs: Dict[str, int] = attrs.get("active_practice_durations") or {}

    for orig_idx, target in moves.items():
        if orig_idx in df.index:
            dt = _to_date(target["Date"])
            df.at[orig_idx, "Date"] = dt
            df.at[orig_idx, "Day"] = dt.strftime("%a")
            df.at[orig_idx, "Time"] = format_time_str(target["Time"])
            df.at[orig_idx, "Field"] = str(target["Field"])

    df["Date"] = df["Date"].map(_to_date)
    rows = []
    for _, r in df.iterrows():
        div = div_map.get(r["League"])
        dur = int(div.game_duration_min) if (r["Type"] == "Game" and div) else int(active_prac_durs.get(r["League"], div.practice_duration_min if div else 90))
        d_row = r.to_dict()
        d_row["_duration_min"] = dur
        rows.append(d_row)

    open_rows = build_open_slots(config, rows)
    clean_rows = [{k: v for k, v in r.items() if not k.startswith("_")} for r in rows] + open_rows
    out = pd.DataFrame(clean_rows, columns=["Date", "Day", "Time", "Field", "League", "Type", "Home", "Away"])
    if not out.empty:
        out["_sm"] = out["Time"].map(time_to_minutes)
        out = out.sort_values(["Date", "_sm", "Field", "League"]).drop(columns=["_sm"]).reset_index(drop=True)
    out.attrs.update(attrs)
    return out


# ---------------------------------------------------------------------------
# Mode 2: Minimal-Disruption Remaining-Season Re-Solve (CP-SAT)
# ---------------------------------------------------------------------------

def reoptimize_minimal_disruption(
    config: SeasonConfig,
    current_schedule_df: pd.DataFrame,
    rained_out_indices: Sequence[int],
    as_of_date: date,
    allow_flex: bool = True,
    time_limit_sec: float = 60.0,
) -> Tuple[pd.DataFrame, Dict[str, Any]]:
    """
    Lock every completed event (Date <= as_of_date and not rained out) inside CP-SAT,
    drop the rained-out events, and re-solve the remaining season (Date > as_of_date)
    to restore full-season parity while preferring to move and change PRACTICES rather
    than GAMES: bystander teams' games are protected first, then their practices, then
    the number of moved games, then the number of moved practices.
    """
    from .config import migrate_weekly_touches, max_touches_errors
    migrate_weekly_touches(config)
    touch_errors = max_touches_errors(config)
    if touch_errors:
        raise ValueError("Invalid SeasonConfig:\n - " + "\n - ".join(touch_errors))
    t0 = time.perf_counter()
    as_of = _to_date(as_of_date)
    excl_set = set(int(i) for i in rained_out_indices)
    active = _normalize_active_df(current_schedule_df)
    div_map = config.division_map()
    div_codes = [d.code for d in config.divisions]
    orig_attrs = dict(getattr(current_schedule_df, "attrs", {}) or {})
    base_prac_durs: Dict[str, int] = {
        d.code: int((orig_attrs.get("active_practice_durations") or {}).get(d.code, d.practice_duration_min))
        for d in config.divisions
    }

    # Partition events:
    #   completed: Date <= as_of and NOT rained out (100% LOCKED!)
    #   rained_out: index in excl_set (DROPPED & RECOVERED)
    #   baseline_future: Date > as_of and NOT rained out (TRY TO KEEP INTACT!)
    completed_df = active[(active["Date"] <= as_of) & (~active["_orig_idx"].isin(excl_set))].copy()
    rained_out_df = active[active["_orig_idx"].isin(excl_set)].copy()
    baseline_future_df = active[(active["Date"] > as_of) & (~active["_orig_idx"].isin(excl_set))].copy()

    # Teams directly involved in a rained-out event
    rainout_teams: Set[Tuple[str, str]] = set()
    for _, r in rained_out_df.iterrows():
        for t in (r["Home"], r["Away"]):
            if t:
                rainout_teams.add((r["League"], t))

    # Original full-season targets per division (from current_schedule_df so parity matches published plan)
    orig_total_games: Dict[str, int] = {}
    orig_total_pre_prac: Dict[str, int] = {}
    orig_total_in_prac: Dict[str, int] = {}
    for div in config.divisions:
        code = div.code
        po_end = config.get_division_dates(div)["practice_only_end"]
        sub = active[active["League"] == code]
        g_cnts = {t: 0 for t in div.teams}
        pre_cnts = {t: 0 for t in div.teams}
        in_cnts = {t: 0 for t in div.teams}
        for _, r in sub.iterrows():
            if r["Type"] == "Game":
                if r["Home"] in g_cnts:
                    g_cnts[r["Home"]] += 1
                if r["Away"] in g_cnts:
                    g_cnts[r["Away"]] += 1
            else:
                for t in (r["Home"], r["Away"]):
                    if t in pre_cnts:
                        if r["Date"] <= po_end:
                            pre_cnts[t] += 1
                        else:
                            in_cnts[t] += 1
        orig_total_games[code] = max(g_cnts.values(), default=div.target_games)
        orig_total_pre_prac[code] = max(pre_cnts.values(), default=0)
        orig_total_in_prac[code] = max(in_cnts.values(), default=div.target_inseason_practices)

    # Fixed historical state from completed_df (Date <= as_of)
    hist_games: Dict[Tuple[str, str], int] = defaultdict(int)
    hist_home: Dict[Tuple[str, str], int] = defaultdict(int)
    hist_away: Dict[Tuple[str, str], int] = defaultdict(int)
    hist_pair_cnt: Dict[Tuple[str, Tuple[str, str]], int] = defaultdict(int)
    hist_pair_last_home: Dict[Tuple[str, Tuple[str, str]], str] = {}
    hist_opponents_seen: Dict[Tuple[str, str], Set[str]] = defaultdict(set)
    hist_pre_prac: Dict[Tuple[str, str], int] = defaultdict(int)
    hist_in_prac: Dict[Tuple[str, str], int] = defaultdict(int)
    hist_streak: Dict[Tuple[str, str], int] = defaultdict(int)
    hist_late_fri: Set[Tuple[str, str]] = set()

    for _, r in completed_df.sort_values(["Date", "_start_min"]).iterrows():
        code = r["League"]
        div = div_map.get(code)
        if div is None:
            continue
        po_end = config.get_division_dates(div)["practice_only_end"]
        late_set = {format_time_str(x) for x in div.late_times}
        if r["Date"] == as_of and as_of.weekday() == 4 and r["Time"] in late_set:
            for t in (r["Home"], r["Away"]):
                if t:
                    hist_late_fri.add((code, t))
        if r["Type"] == "Game":
            h, a = r["Home"], r["Away"]
            hist_games[(code, h)] += 1
            hist_games[(code, a)] += 1
            hist_home[(code, h)] += 1
            hist_away[(code, a)] += 1
            pair = tuple(sorted([h, a]))
            hist_pair_cnt[(code, pair)] += 1
            hist_pair_last_home[(code, pair)] = h
            hist_opponents_seen[(code, h)].add(a)
            hist_opponents_seen[(code, a)].add(h)
            if r["Date"] > po_end:
                hist_streak[(code, h)] = 0
                hist_streak[(code, a)] = 0
        else:
            is_pre = r["Date"] <= po_end
            for t in (r["Home"], r["Away"]):
                if not t:
                    continue
                if is_pre:
                    hist_pre_prac[(code, t)] += 1
                else:
                    hist_in_prac[(code, t)] += 1
                    hist_streak[(code, t)] += 1

    # Ordered flex passes:
    #   Pass 0: Strict primary (same field/duration/solo rules as original, strict H/A & 3rd meeting)
    #   Pass 1: Unlock overflow fields + practice window alignment + odd-team solo practices
    #   Pass 2: Also allow H/A alternation flex + relaxed 3rd meeting if still infeasible
    orig_flex_active = set(orig_attrs.get("flex_rules_activated") or [])
    passes = [
        {
            "name": "strict",
            "overflow_games": ("overflow_game_fields" in orig_flex_active),
            "overflow_pracs": ("overflow_practice_fields" in orig_flex_active),
            "align_prac": ("practice_window_alignment" in orig_flex_active),
            "solo_odd": ("solo_practices_odd_leagues" in orig_flex_active),
            "ha_strict": True,
            "third_strict": True,
        }
    ]
    if allow_flex:
        passes.append({
            "name": "flex_fields_and_practices",
            "overflow_games": True,
            "overflow_pracs": True,
            "align_prac": True,
            "solo_odd": True,
            "ha_strict": True,
            "third_strict": True,
        })
        passes.append({
            "name": "flex_ha_and_third",
            "overflow_games": True,
            "overflow_pracs": True,
            "align_prac": True,
            "solo_odd": True,
            "ha_strict": False,
            "third_strict": False,
        })

    min_future_date = as_of + timedelta(days=1)
    pairs_by_div = {
        d.code: list(itertools.combinations(range(len(d.teams)), 2))
        for d in config.divisions
    }

    best_solution = None
    used_pass = None

    for pcfg in passes:
        model = cp_model.CpModel()
        teams_rain_future: Dict[str, Dict[Tuple[str, date], List[Any]]] = {}
        g_slots_by_div: Dict[str, List[Dict[str, Any]]] = {}
        p_slots_by_div: Dict[str, List[Dict[str, Any]]] = {}
        prac_durs_used: Dict[str, int] = {}

        game_vars: Dict[Tuple[str, int, int], cp_model.IntVar] = {}
        pair_date_meet: Dict[Tuple[str, int, date], cp_model.IntVar] = {}
        pair_date_home_i: Dict[Tuple[str, int, date], cp_model.IntVar] = {}
        team_prac_vars: Dict[Tuple[str, str, int], cp_model.IntVar] = {}
        phys_intervals: Dict[Tuple[date, str], List[cp_model.IntervalVar]] = defaultdict(list)
        rain_game_occs: List[Tuple[str, Dict[str, Any], Any]] = []

        # Split by event type so rainout re-solves prefer moving practices over games
        # (Cody, Dec 28 2026: "the preference is to move and change practices rather than games").
        bystander_game_affected_vars: Dict[Tuple[str, str], cp_model.IntVar] = {}
        bystander_practice_affected_vars: Dict[Tuple[str, str], cp_model.IntVar] = {}
        moved_game_vars: List[cp_model.IntVar] = []
        moved_practice_vars: List[cp_model.IntVar] = []
        overflow_occ_vars: List[cp_model.IntVar] = []
        prefer_solo_shared_vars: List[cp_model.IntVar] = []
        last_prac_vars: List[cp_model.IntVar] = []
        ha_imb_vars: List[cp_model.IntVar] = []
        ha_viol_vars: List[cp_model.IntVar] = []
        prem_3rd_vars: List[cp_model.IntVar] = []

        for div in config.divisions:
            code = div.code
            teams = div.teams
            n_teams = len(teams)
            pairs = pairs_by_div[code]
            pdur = div.window_aligned_practice_duration() if pcfg["align_prac"] else base_prac_durs[code]
            prac_durs_used[code] = pdur

            gslots = build_division_game_slots(
                config, div, include_overflow=pcfg["overflow_games"], min_date=min_future_date
            )
            pslots = build_division_practice_slots(
                config, div, practice_duration_min=pdur, include_overflow=pcfg["overflow_pracs"], min_date=min_future_date
            )
            g_slots_by_div[code] = gslots
            p_slots_by_div[code] = pslots
            gdates = sorted({s["date"] for s in gslots})
            gdate_set = set(gdates)
            early_set = {format_time_str(x) for x in div.early_times}
            late_set = {format_time_str(x) for x in div.late_times}

            # Slot lookup for matching baseline future events
            gslot_lookup = {(s["date"], s["time"], s["field"]): sidx for sidx, s in enumerate(gslots)}
            pslot_lookup = {(s["date"], s["time"], s["field"]): pidx for pidx, s in enumerate(pslots)}

            team_game_vars: Dict[str, List[cp_model.IntVar]] = defaultdict(list)
            team_date_game_vars: Dict[Tuple[str, date], List[cp_model.IntVar]] = defaultdict(list)
            pair_date_vars: Dict[Tuple[int, date], List[cp_model.IntVar]] = defaultdict(list)
            slot_gvars: List[List[cp_model.IntVar]] = [[] for _ in range(len(gslots))]

            for pidx, (i, j) in enumerate(pairs):
                ti, tj = teams[i], teams[j]
                for sidx, s in enumerate(gslots):
                    v = model.NewBoolVar(f"rg_{_safe_name(code)}_{pidx}_{sidx}")
                    game_vars[(code, pidx, sidx)] = v
                    slot_gvars[sidx].append(v)
                    dt = s["date"]
                    pair_date_vars[(pidx, dt)].append(v)
                    for t in (ti, tj):
                        team_game_vars[t].append(v)
                        team_date_game_vars[(t, dt)].append(v)

            for sidx, s in enumerate(gslots):
                sv = slot_gvars[sidx]
                if not sv:
                    continue
                occ = model.NewBoolVar(f"rgocc_{_safe_name(code)}_{sidx}")
                model.Add(sum(sv) == occ)
                rain_game_occs.append((code, s, occ))
                if s.get("is_overflow"):
                    overflow_occ_vars.append(occ)
                iv = model.NewOptionalIntervalVar(
                    s["start"], s["duration"], s["start"] + s["duration"],
                    occ, f"rgiv_{_safe_name(code)}_{sidx}",
                )
                phys_intervals[(s["date"], s["field"])].append(iv)

            # Full-season equal games: hist + future == orig_total_games[code]
            for t in teams:
                rem_g = max(0, orig_total_games[code] - hist_games[(code, t)])
                model.Add(sum(team_game_vars[t]) == rem_g)
                for dt in gdates:
                    model.Add(sum(team_date_game_vars[(t, dt)]) <= 1)

            # Per-pair, per-date meeting & Home/Away orientation continuing from hist_pair_last_home
            team_home_future: Dict[str, List[cp_model.IntVar]] = defaultdict(list)
            team_away_future: Dict[str, List[cp_model.IntVar]] = defaultdict(list)
            for pidx, (i, j) in enumerate(pairs):
                ti, tj = teams[i], teams[j]
                pair_key = tuple(sorted([ti, tj]))
                hist_lh = hist_pair_last_home.get((code, pair_key))
                last_hi: Any = (1 if hist_lh == ti else 0) if hist_lh is not None else None
                has_met: Any = 1 if hist_lh is not None else None

                for di, dt in enumerate(gdates):
                    dv = pair_date_vars.get((pidx, dt), [])
                    if not dv:
                        continue
                    m = model.NewBoolVar(f"rm_{_safe_name(code)}_{pidx}_{di}")
                    model.Add(sum(dv) == m)
                    pair_date_meet[(code, pidx, dt)] = m

                    hi = model.NewBoolVar(f"rhi_{_safe_name(code)}_{pidx}_{di}")
                    hj = model.NewBoolVar(f"rhj_{_safe_name(code)}_{pidx}_{di}")
                    model.Add(hi + hj == m)
                    pair_date_home_i[(code, pidx, dt)] = hi
                    team_home_future[ti].append(hi)
                    team_away_future[tj].append(hi)
                    team_home_future[tj].append(hj)
                    team_away_future[ti].append(hj)

                    if last_hi is not None and has_met is not None:
                        if isinstance(has_met, int) and has_met == 1:
                            # Already met in completed history!
                            if pcfg["ha_strict"]:
                                model.Add(hi + last_hi == 1).OnlyEnforceIf(m)
                            else:
                                viol = model.NewBoolVar(f"rhav_{_safe_name(code)}_{pidx}_{di}")
                                model.Add(hi + last_hi + viol >= 1).OnlyEnforceIf(m)
                                model.Add(hi + last_hi - viol <= 1).OnlyEnforceIf(m)
                                ha_viol_vars.append(viol)
                            new_last = model.NewBoolVar(f"rlhi_{_safe_name(code)}_{pidx}_{di}")
                            model.Add(new_last == hi).OnlyEnforceIf(m)
                            model.Add(new_last == last_hi).OnlyEnforceIf(m.Not())
                            last_hi = new_last
                        else:
                            if pcfg["ha_strict"]:
                                model.Add(hi + last_hi == 1).OnlyEnforceIf([has_met, m])
                            else:
                                viol = model.NewBoolVar(f"rhav_{_safe_name(code)}_{pidx}_{di}")
                                model.Add(hi + last_hi + viol >= 1).OnlyEnforceIf([has_met, m])
                                model.Add(hi + last_hi - viol <= 1).OnlyEnforceIf([has_met, m])
                                ha_viol_vars.append(viol)
                            new_last = model.NewBoolVar(f"rlhi_{_safe_name(code)}_{pidx}_{di}")
                            model.Add(new_last == hi).OnlyEnforceIf(m)
                            model.Add(new_last == last_hi).OnlyEnforceIf(m.Not())
                            new_met = model.NewBoolVar(f"rhmy_{_safe_name(code)}_{pidx}_{di}")
                            model.Add(new_met >= has_met)
                            model.Add(new_met >= m)
                            model.Add(new_met <= has_met + m)
                            last_hi = new_last
                            has_met = new_met
                    else:
                        last_hi = hi
                        has_met = m

            for t in teams:
                hc = hist_home[(code, t)] + sum(team_home_future[t])
                ac = hist_away[(code, t)] + sum(team_away_future[t])
                diff = model.NewIntVar(0, orig_total_games[code], f"rhad_{_safe_name(code)}_{_safe_name(t)}")
                model.Add(diff >= hc - ac)
                model.Add(diff >= ac - hc)
                ha_imb_vars.append(diff)

            # Third-meeting sequencing accounting for completed history
            if n_teams >= 3 and gdates and orig_total_games[code] >= 3:
                pair_lookup = {frozenset((i, j)): pidx for pidx, (i, j) in enumerate(pairs)}
                met1_before: Dict[Tuple[int, int], Any] = {}
                met2_before: Dict[Tuple[int, int], Any] = {}
                for pidx, (i, j) in enumerate(pairs):
                    pk = tuple(sorted([teams[i], teams[j]]))
                    hc_pair = hist_pair_cnt[(code, pk)]
                    prev1: Any = 1 if hc_pair >= 1 else None
                    prev2: Any = 1 if hc_pair >= 2 else None
                    for di, dt in enumerate(gdates):
                        met1_before[(pidx, di)] = prev1
                        met2_before[(pidx, di)] = prev2
                        m_now = pair_date_meet.get((code, pidx, dt))
                        if m_now is None:
                            continue
                        if isinstance(prev1, int) and prev1 == 1:
                            if not (isinstance(prev2, int) and prev2 == 1):
                                if prev2 is None:
                                    prev2 = m_now
                                else:
                                    n2 = model.NewBoolVar(f"rm2_{_safe_name(code)}_{pidx}_{di}")
                                    model.Add(n2 >= prev2)
                                    model.Add(n2 >= m_now)
                                    model.Add(n2 <= prev2 + m_now)
                                    prev2 = n2
                        elif prev1 is None:
                            prev1 = m_now
                        else:
                            n1 = model.NewBoolVar(f"rm1_{_safe_name(code)}_{pidx}_{di}")
                            model.Add(n1 >= prev1)
                            model.Add(n1 >= m_now)
                            model.Add(n1 <= prev1 + m_now)
                            both = model.NewBoolVar(f"rmb_{_safe_name(code)}_{pidx}_{di}")
                            model.Add(both <= prev1)
                            model.Add(both <= m_now)
                            model.Add(both >= prev1 + m_now - 1)
                            if prev2 is None:
                                prev2 = both
                            else:
                                n2 = model.NewBoolVar(f"rm2_{_safe_name(code)}_{pidx}_{di}")
                                model.Add(n2 >= prev2)
                                model.Add(n2 >= both)
                                model.Add(n2 <= prev2 + both)
                                prev2 = n2
                            prev1 = n1

                team_cov: Dict[Tuple[int, int], Any] = {}
                for ti_idx in range(n_teams):
                    opp_pidxs = [pair_lookup[frozenset((ti_idx, oi))] for oi in range(n_teams) if oi != ti_idx]
                    for di in range(len(gdates)):
                        reqs = [met1_before[(p, di)] for p in opp_pidxs]
                        if any(r is None for r in reqs):
                            team_cov[(ti_idx, di)] = 0
                        elif all(isinstance(r, int) and r == 1 for r in reqs):
                            team_cov[(ti_idx, di)] = 1
                        else:
                            var_reqs = [r for r in reqs if not (isinstance(r, int) and r == 1)]
                            cov = model.NewBoolVar(f"rcov_{_safe_name(code)}_{ti_idx}_{di}")
                            for r in var_reqs:
                                model.Add(cov <= r)
                            model.Add(cov >= sum(var_reqs) - (len(var_reqs) - 1))
                            team_cov[(ti_idx, di)] = cov

                for pidx, (i, j) in enumerate(pairs):
                    for di, dt in enumerate(gdates):
                        m_now = pair_date_meet.get((code, pidx, dt))
                        m2 = met2_before.get((pidx, di))
                        if m_now is None or m2 is None:
                            continue
                        ci, cj = team_cov[(i, di)], team_cov[(j, di)]
                        if isinstance(m2, int) and m2 == 1:
                            is3 = m_now
                        else:
                            is3 = model.NewBoolVar(f"ris3_{_safe_name(code)}_{pidx}_{di}")
                            model.Add(is3 <= m_now)
                            model.Add(is3 <= m2)
                            model.Add(is3 >= m_now + m2 - 1)
                        if (isinstance(ci, int) and ci == 1) and (isinstance(cj, int) and cj == 1):
                            continue
                        if (isinstance(ci, int) and ci == 0) or (isinstance(cj, int) and cj == 0):
                            if pcfg["third_strict"]:
                                model.Add(is3 == 0)
                            else:
                                prem_3rd_vars.append(is3)
                        else:
                            prem = model.NewBoolVar(f"rprem_{_safe_name(code)}_{pidx}_{di}")
                            if not (isinstance(ci, int) and ci == 1):
                                model.Add(prem >= is3 - ci)
                            if not (isinstance(cj, int) and cj == 1):
                                model.Add(prem >= is3 - cj)
                            if pcfg["third_strict"]:
                                model.Add(prem == 0)
                            else:
                                prem_3rd_vars.append(prem)

            # Practices (future slots)
            allow_solo = div.allow_solo_practices or (pcfg["solo_odd"] and n_teams % 2 == 1)
            team_pre_f: Dict[str, List[cp_model.IntVar]] = defaultdict(list)
            team_in_f: Dict[str, List[cp_model.IntVar]] = defaultdict(list)
            team_date_pvars: Dict[Tuple[str, date], List[cp_model.IntVar]] = defaultdict(list)

            for pidx, ps in enumerate(pslots):
                occ = model.NewBoolVar(f"rpocc_{_safe_name(code)}_{pidx}")
                if ps.get("is_overflow"):
                    overflow_occ_vars.append(occ)
                tvs = []
                for t in teams:
                    tv = model.NewBoolVar(f"rtp_{_safe_name(code)}_{_safe_name(t)}_{pidx}")
                    team_prac_vars[(code, t, pidx)] = tv
                    tvs.append(tv)
                    team_date_pvars[(t, ps["date"])].append(tv)
                    if ps["phase"] == "pre":
                        team_pre_f[t].append(tv)
                    else:
                        team_in_f[t].append(tv)
                prefer_solo_here = field_prefers_solo_practices(config, ps["field"])
                if allow_solo or prefer_solo_here:
                    model.Add(sum(tvs) >= occ)
                    model.Add(sum(tvs) <= 2 * occ)
                else:
                    model.Add(sum(tvs) == 2 * occ)
                if prefer_solo_here:
                    shared = model.NewBoolVar(f"rpsolo_{_safe_name(code)}_{pidx}")
                    model.Add(shared >= sum(tvs) - 1)
                    prefer_solo_shared_vars.append(shared)
                iv = model.NewOptionalIntervalVar(
                    ps["start"], ps["duration"], ps["start"] + ps["duration"],
                    occ, f"rpiv_{_safe_name(code)}_{pidx}",
                )
                phys_intervals[(ps["date"], ps["field"])].append(iv)

            all_dates = sorted(set(gdates) | {s["date"] for s in pslots})
            rain_future = teams_rain_future.setdefault(code, {})
            for touch_t in teams:
                for touch_dt in all_dates:
                    vs = list(team_date_game_vars.get((touch_t, touch_dt), [])) + list(team_date_pvars.get((touch_t, touch_dt), []))
                    if vs:
                        rain_future[(touch_t, touch_dt)] = vs
            in_dates = sorted({s["date"] for s in pslots if s["phase"] == "in"} | set(gdates))
            max_str = max(1, int(div.max_consecutive_practices))

            for t in teams:
                rem_pre = max(0, orig_total_pre_prac[code] - hist_pre_prac[(code, t)])
                rem_in = max(0, orig_total_in_prac[code] - hist_in_prac[(code, t)])
                if team_pre_f[t] or rem_pre > 0:
                    model.Add(sum(team_pre_f[t]) == rem_pre)
                if team_in_f[t] or rem_in > 0:
                    model.Add(sum(team_in_f[t]) == rem_in)
                for dt in all_dates:
                    gv = team_date_game_vars.get((t, dt), [])
                    pv = team_date_pvars.get((t, dt), [])
                    if gv or pv:
                        model.Add(sum(gv) + sum(pv) <= 1)

                # Fri-late -> Sat-early across as_of boundary!
                if (code, t) in hist_late_fri:
                    sat = as_of + timedelta(days=1)
                    sat_early_vars = [
                        game_vars[(code, pidx, sidx)]
                        for pidx, (i, j) in enumerate(pairs)
                        if teams[i] == t or teams[j] == t
                        for sidx, s in enumerate(gslots)
                        if s["date"] == sat and s["time"] in early_set
                    ] + [
                        team_prac_vars[(code, t, pidx)]
                        for pidx, ps in enumerate(pslots)
                        if ps["date"] == sat and ps["time"] in early_set
                    ]
                    if sat_early_vars:
                        model.Add(sum(sat_early_vars) == 0)

                # Future Fri-late -> Sat-early rest
                for dt in all_dates:
                    if dt.weekday() == 4:
                        sat = dt + timedelta(days=1)
                        if sat in all_dates:
                            fl = [
                                game_vars[(code, pidx, sidx)]
                                for pidx, (i, j) in enumerate(pairs)
                                if teams[i] == t or teams[j] == t
                                for sidx, s in enumerate(gslots)
                                if s["date"] == dt and s["time"] in late_set
                            ] + [
                                team_prac_vars[(code, t, pidx)]
                                for pidx, ps in enumerate(pslots)
                                if ps["date"] == dt and ps["time"] in late_set
                            ]
                            se = [
                                game_vars[(code, pidx, sidx)]
                                for pidx, (i, j) in enumerate(pairs)
                                if teams[i] == t or teams[j] == t
                                for sidx, s in enumerate(gslots)
                                if s["date"] == sat and s["time"] in early_set
                            ] + [
                                team_prac_vars[(code, t, pidx)]
                                for pidx, ps in enumerate(pslots)
                                if ps["date"] == sat and ps["time"] in early_set
                            ]
                            if fl and se:
                                model.Add(sum(fl) + sum(se) <= 1)

                # Consecutive in-season practice streak continuing from hist_streak
                act_in = [dt for dt in in_dates if team_date_game_vars.get((t, dt)) or team_date_pvars.get((t, dt))]
                prev_st: Any = min(max_str, hist_streak[(code, t)])
                gocc_list: List[Optional[cp_model.IntVar]] = []
                pocc_list: List[Optional[cp_model.IntVar]] = []
                for di, dt in enumerate(act_in):
                    gv = team_date_game_vars.get((t, dt), [])
                    pv = team_date_pvars.get((t, dt), [])
                    gocc = None
                    pocc = None
                    if gv:
                        gocc = model.NewBoolVar(f"rtg_{_safe_name(code)}_{_safe_name(t)}_{di}")
                        model.Add(sum(gv) == gocc)
                    if pv:
                        pocc = model.NewBoolVar(f"rtdp_{_safe_name(code)}_{_safe_name(t)}_{di}")
                        model.Add(sum(pv) == pocc)
                    gocc_list.append(gocc)
                    pocc_list.append(pocc)
                    if pocc is not None:
                        sv = model.NewIntVar(0, max_str, f"rpst_{_safe_name(code)}_{_safe_name(t)}_{di}")
                        if gocc is not None:
                            model.Add(sv == 0).OnlyEnforceIf(gocc)
                            model.Add(sv == prev_st + 1).OnlyEnforceIf(pocc)
                            model.Add(sv == prev_st).OnlyEnforceIf([gocc.Not(), pocc.Not()])
                        else:
                            model.Add(sv == prev_st + 1).OnlyEnforceIf(pocc)
                            model.Add(sv == prev_st).OnlyEnforceIf(pocc.Not())
                        prev_st = sv
                    elif gocc is not None:
                        sv = model.NewIntVar(0, max_str, f"rpst_{_safe_name(code)}_{_safe_name(t)}_{di}")
                        model.Add(sv == 0).OnlyEnforceIf(gocc)
                        model.Add(sv == prev_st).OnlyEnforceIf(gocc.Not())
                        prev_st = sv

                # Soft "last event is a game"
                if config.flex.soft_last_event_is_game and act_in:
                    n_act = len(act_in)
                    hga_arr: List[Optional[cp_model.IntVar]] = [None] * n_act
                    for k in range(n_act - 2, -1, -1):
                        ng = gocc_list[k + 1]
                        nh = hga_arr[k + 1]
                        if ng is None:
                            hga_arr[k] = nh
                        elif nh is None:
                            hga_arr[k] = ng
                        else:
                            hga = model.NewBoolVar(f"rhga_{_safe_name(code)}_{_safe_name(t)}_{k}")
                            model.Add(hga >= ng)
                            model.Add(hga >= nh)
                            model.Add(hga <= ng + nh)
                            hga_arr[k] = hga
                    eop = model.NewBoolVar(f"reop_{_safe_name(code)}_{_safe_name(t)}")
                    last_prac_vars.append(eop)
                    for k in range(n_act):
                        pk = pocc_list[k]
                        if pk is None:
                            continue
                        if hga_arr[k] is None:
                            model.Add(eop >= pk)
                        else:
                            model.Add(eop >= pk - hga_arr[k])

            # ---------------------------------------------------------------
            # Minimal-Disruption variables against baseline_future_df!
            # ---------------------------------------------------------------
            team_idx_map = {t: idx for idx, t in enumerate(teams)}
            pair_idx_map = {frozenset((i, j)): pidx for pidx, (i, j) in enumerate(pairs)}
            for t in teams:
                bystander_game_affected_vars[(code, t)] = model.NewBoolVar(f"bystg_{_safe_name(code)}_{_safe_name(t)}")
                bystander_practice_affected_vars[(code, t)] = model.NewBoolVar(f"bystp_{_safe_name(code)}_{_safe_name(t)}")

            div_base = baseline_future_df[baseline_future_df["League"] == code]
            for b_i, (_, br) in enumerate(div_base.iterrows()):
                b_teams = [t for t in (br["Home"], br["Away"]) if t in team_idx_map]
                if br["Type"] == "Game" and len(b_teams) == 2:
                    i_idx = team_idx_map[b_teams[0]]
                    j_idx = team_idx_map[b_teams[1]]
                    pidx = pair_idx_map.get(frozenset((i_idx, j_idx)))
                    sidx = gslot_lookup.get((br["Date"], br["Time"], br["Field"]))
                    if pidx is not None and sidx is not None:
                        kept_v = game_vars[(code, pidx, sidx)]
                        moved_v = model.NewBoolVar(f"movg_{_safe_name(code)}_{b_i}")
                        model.Add(moved_v == 1 - kept_v)
                        moved_game_vars.append(moved_v)
                        for t in b_teams:
                            if (code, t) not in rainout_teams:
                                model.Add(bystander_game_affected_vars[(code, t)] >= moved_v)
                        # Hint keeping the original slot!
                        model.AddHint(kept_v, 1)
                    else:
                        # Slot no longer exists -> forced move
                        for t in b_teams:
                            if (code, t) not in rainout_teams:
                                model.Add(bystander_game_affected_vars[(code, t)] == 1)
                elif br["Type"] == "Practice" and b_teams:
                    pidx = pslot_lookup.get((br["Date"], br["Time"], br["Field"]))
                    if pidx is not None:
                        tvs = [team_prac_vars[(code, t, pidx)] for t in b_teams]
                        moved_v = model.NewBoolVar(f"movp_{_safe_name(code)}_{b_i}")
                        for tv in tvs:
                            model.Add(moved_v >= 1 - tv)
                            model.AddHint(tv, 1)
                        moved_practice_vars.append(moved_v)
                        for t in b_teams:
                            if (code, t) not in rainout_teams:
                                model.Add(bystander_practice_affected_vars[(code, t)] >= moved_v)

        # Per-division weekly touches, including completed events in the same week.
        for div in config.divisions:
            code = div.code
            weekly_touches = defaultdict(list)
            for (t, dt), vs in teams_rain_future.get(code, {}).items():
                weekly_touches[(t, dt.isocalendar()[0], dt.isocalendar()[1])].extend(vs)
            historical = defaultdict(int)
            for _, r in completed_df.iterrows():
                if r["League"] != code:
                    continue
                iso = r["Date"].isocalendar()
                for t in (r["Home"], r["Away"]):
                    if t:
                        historical[(t, iso[0], iso[1])] += 1
            for wk, vs in weekly_touches.items():
                if vs:
                    model.Add(sum(vs) <= max(0, int(div.max_touches_per_week) - historical[wk]))

        for ivs in phys_intervals.values():
            if len(ivs) > 1:
                model.AddNoOverlap(ivs)
        add_game_spacing_constraints(model, config, rain_game_occs)

        # Primary: avoid disrupting bystander teams' GAMES, then their practices;
        # Secondary: minimize moved games, then moved practices (practices absorb rainouts first).
        # Soft and Flex Rules tab: 'Rainouts: move practices before games' = No weighs them equally.
        _w_bystander_prac, _w_moved_prac = 5000, 600
        if getattr(config, "soft_flex_rules", None):
            from .soft_flex import rainouts_prefer_practices
            if not rainouts_prefer_practices(config):
                _w_bystander_prac, _w_moved_prac = 25000, 4000
        model.Minimize(
            25000 * sum(bystander_game_affected_vars.values())
            + _w_bystander_prac * sum(bystander_practice_affected_vars.values())
            + 4000 * sum(moved_game_vars)
            + _w_moved_prac * sum(moved_practice_vars)
            + 100 * sum(overflow_occ_vars)
            + 20 * sum(last_prac_vars)
            + 5 * sum(ha_imb_vars)
            + 500 * sum(ha_viol_vars)
            + 500 * sum(prem_3rd_vars)
            # Soft Prefer Solo Practices tie-breaker (far below any disruption weight)
            + 2 * sum(prefer_solo_shared_vars)
        )

        solver = cp_model.CpSolver()
        solver.parameters.max_time_in_seconds = float(time_limit_sec)
        solver.parameters.random_seed = 42
        from .solver import _default_num_workers
        solver.parameters.num_search_workers = _default_num_workers()
        status = solver.Solve(model)
        if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            best_solution = (
                solver, status, g_slots_by_div, p_slots_by_div,
                game_vars, pair_date_home_i, team_prac_vars, prac_durs_used,
                ha_viol_vars, prem_3rd_vars,
            )
            used_pass = pcfg
            break

    if best_solution is None or used_pass is None:
        raise RuntimeError(
            "Minimal-disruption rainout re-solve proved infeasible even with flex levers enabled. "
            "Check remaining calendar capacity or blackouts."
        )

    (
        solver, status, g_slots_by_div, p_slots_by_div,
        game_vars, pair_date_home_i, team_prac_vars, prac_durs_used,
        ha_viol_vars, prem_3rd_vars,
    ) = best_solution

    # Assemble final schedule: locked completed events + newly solved future events + open slots
    final_rows: List[Dict[str, Any]] = []
    for _, r in completed_df.iterrows():
        div = div_map.get(r["League"])
        dur = int(div.game_duration_min) if (r["Type"] == "Game" and div) else int(prac_durs_used.get(r["League"], 90))
        final_rows.append({
            "Date": r["Date"],
            "Day": r["Date"].strftime("%a"),
            "Time": r["Time"],
            "Field": r["Field"],
            "League": r["League"],
            "Type": r["Type"],
            "Home": r["Home"],
            "Away": r["Away"],
            "_duration_min": dur,
        })

    new_future_rows: List[Dict[str, Any]] = []
    for div in config.divisions:
        code = div.code
        teams = div.teams
        pairs = pairs_by_div[code]
        for pidx, (i, j) in enumerate(pairs):
            ti, tj = teams[i], teams[j]
            for sidx, s in enumerate(g_slots_by_div[code]):
                if solver.Value(game_vars[(code, pidx, sidx)]) == 1:
                    hi_v = pair_date_home_i.get((code, pidx, s["date"]))
                    is_i_home = (solver.Value(hi_v) == 1) if hi_v is not None else True
                    row = {
                        "Date": s["date"],
                        "Day": s["date"].strftime("%a"),
                        "Time": s["time"],
                        "Field": s["field"],
                        "League": code,
                        "Type": "Game",
                        "Home": ti if is_i_home else tj,
                        "Away": tj if is_i_home else ti,
                        "_duration_min": int(s["duration"]),
                    }
                    final_rows.append(row)
                    new_future_rows.append(row)
        for pidx, ps in enumerate(p_slots_by_div[code]):
            assigned = [t for t in teams if solver.Value(team_prac_vars[(code, t, pidx)]) == 1]
            if not assigned:
                continue
            row = {
                "Date": ps["date"],
                "Day": ps["date"].strftime("%a"),
                "Time": ps["time"],
                "Field": ps["field"],
                "League": code,
                "Type": "Practice",
                "Home": assigned[0],
                "Away": assigned[1] if len(assigned) > 1 else "",
                "_duration_min": int(ps["duration"]),
            }
            final_rows.append(row)
            new_future_rows.append(row)

    open_rows = build_open_slots(config, final_rows)
    clean_rows = [{k: v for k, v in r.items() if not k.startswith("_")} for r in final_rows] + open_rows
    new_df = pd.DataFrame(clean_rows, columns=["Date", "Day", "Time", "Field", "League", "Type", "Home", "Away"])
    if not new_df.empty:
        new_df["_sm"] = new_df["Time"].map(time_to_minutes)
        new_df = new_df.sort_values(["Date", "_sm", "Field", "League"]).drop(columns=["_sm"]).reset_index(drop=True)

    # Compute exact before/after diff on future events
    def _event_sig(r: Dict[str, Any]) -> Tuple[Any, ...]:
        pair = tuple(sorted([r["Home"], r["Away"]]))
        return (r["League"], r["Type"], r["Date"], r["Time"], r["Field"], pair)

    base_sigs = {_event_sig(r.to_dict()): r.to_dict() for _, r in baseline_future_df.iterrows()}
    new_sigs = {_event_sig(r): r for r in new_future_rows}

    unchanged_sigs = set(base_sigs.keys()) & set(new_sigs.keys())
    removed_sigs = set(base_sigs.keys()) - set(new_sigs.keys())
    added_sigs = set(new_sigs.keys()) - set(base_sigs.keys())

    diff_rows: List[Dict[str, Any]] = []
    affected_teams_set: Set[str] = set()
    bystander_teams_set: Set[str] = set()

    for _, r in rained_out_df.iterrows():
        diff_rows.append({
            "Change": "Rained Out (Removed)",
            "Division": r["League"],
            "Type": r["Type"],
            "Date": r["Date"],
            "Time": r["Time"],
            "Field": r["Field"],
            "Home": r["Home"],
            "Away": r["Away"],
        })
        for t in (r["Home"], r["Away"]):
            if t:
                affected_teams_set.add(f"{r['League']}: {t}")

    for sig in sorted(removed_sigs):
        r = base_sigs[sig]
        diff_rows.append({
            "Change": "Moved (Old Slot)",
            "Division": r["League"],
            "Type": r["Type"],
            "Date": r["Date"],
            "Time": r["Time"],
            "Field": r["Field"],
            "Home": r["Home"],
            "Away": r["Away"],
        })
        for t in (r["Home"], r["Away"]):
            if t:
                affected_teams_set.add(f"{r['League']}: {t}")
                if (r["League"], t) not in rainout_teams:
                    bystander_teams_set.add(f"{r['League']}: {t}")

    for sig in sorted(added_sigs):
        r = new_sigs[sig]
        diff_rows.append({
            "Change": "Scheduled (New Slot)",
            "Division": r["League"],
            "Type": r["Type"],
            "Date": r["Date"],
            "Time": r["Time"],
            "Field": r["Field"],
            "Home": r["Home"],
            "Away": r["Away"],
        })
        for t in (r["Home"], r["Away"]):
            if t:
                affected_teams_set.add(f"{r['League']}: {t}")
                if (r["League"], t) not in rainout_teams:
                    bystander_teams_set.add(f"{r['League']}: {t}")

    moved_events_df = pd.DataFrame(diff_rows)

    flex_used: List[str] = []
    if used_pass["name"] != "strict":
        flex_used.append(used_pass["name"])
    if not used_pass["ha_strict"] and sum(int(solver.Value(v)) for v in ha_viol_vars) > 0:
        flex_used.append("ha_alternation_flex")
    if not used_pass["third_strict"] and sum(int(solver.Value(v)) for v in prem_3rd_vars) > 0:
        flex_used.append("third_meeting_flex")

    new_attrs = dict(orig_attrs)
    new_attrs["active_practice_durations"] = prac_durs_used
    new_attrs["ha_alternation_relaxed"] = (not used_pass["ha_strict"])
    new_attrs["third_meeting_rule_relaxed"] = (not used_pass["third_strict"])
    if flex_used:
        new_attrs["flex_rules_activated"] = sorted(set(new_attrs.get("flex_rules_activated") or []) | set(flex_used))
    new_df.attrs.update(new_attrs)

    disruption_report = {
        "status": solver.StatusName(status),
        "solve_seconds": round(time.perf_counter() - t0, 3),
        "completed_locked": int(len(completed_df)),
        "rained_out_count": int(len(rained_out_df)),
        "teams_affected_count": len(affected_teams_set),
        "teams_affected_list": sorted(affected_teams_set),
        "bystander_teams_affected_count": len(bystander_teams_set),
        "bystander_teams_affected_list": sorted(bystander_teams_set),
        "events_moved_count": len(removed_sigs),
        "games_moved_count": sum(1 for sig in removed_sigs if sig[1] == "Game"),
        "practices_moved_count": sum(1 for sig in removed_sigs if sig[1] == "Practice"),
        "events_unchanged_count": len(unchanged_sigs),
        "new_events_added_count": len(added_sigs),
        "moved_events_df": moved_events_df,
        "flex_levers_used": flex_used,
    }
    return new_df, disruption_report
