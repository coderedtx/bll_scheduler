"""
Generic schedule rule checker & independent verifier for any SeasonConfig.

Zero hardcoded division codes or field names.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from typing import Any, Dict, List, Optional, Set, Tuple

import pandas as pd

from .config import (
    DivisionConfig,
    SeasonConfig,
    format_time_str,
    parse_optional_date,
    parse_overflow_field_spec,
    time_to_minutes,
    get_min_game_spacing_minutes,
)


def _to_date(val: Any) -> date:
    d = parse_optional_date(val)
    if d is None:
        raise ValueError(f"Cannot parse date: {val!r}")
    return d


def _active_events(schedule_df: pd.DataFrame) -> pd.DataFrame:
    if schedule_df is None or schedule_df.empty:
        return pd.DataFrame(columns=["Date", "Day", "Time", "Field", "League", "Type", "Home", "Away"])
    df = schedule_df[schedule_df["Type"].isin(["Game", "Practice"])].copy()
    df["Date"] = df["Date"].map(_to_date)
    df["Time"] = df["Time"].map(format_time_str)
    df["Home"] = df["Home"].fillna("").astype(str).str.strip()
    df["Away"] = df["Away"].fillna("").astype(str).str.strip()
    df["_start_min"] = df["Time"].map(time_to_minutes)
    return df.sort_values(["Date", "_start_min", "Field"]).reset_index(drop=True)


def find_third_meeting_violations(schedule_df: pd.DataFrame, config: SeasonConfig) -> List[Dict[str, Any]]:
    """Find any 3rd+ meeting between two teams before both have played every other division opponent."""
    df = _active_events(schedule_df)
    games = df[df["Type"] == "Game"]
    div_map = config.division_map()
    violations: List[Dict[str, Any]] = []

    for code, grp in games.groupby("League"):
        div = div_map.get(code)
        if div is None or len(div.teams) < 3:
            continue
        all_teams = set(div.teams)
        grp = grp.sort_values(["Date", "_start_min"])
        pair_counts: Dict[Tuple[str, str], int] = defaultdict(int)
        opponents_seen: Dict[str, Set[str]] = defaultdict(set)

        for dt, day_grp in grp.groupby("Date", sort=True):
            for _, r in day_grp.iterrows():
                h, a = r["Home"], r["Away"]
                pair = tuple(sorted([h, a]))
                if pair_counts[pair] >= 2:
                    need_h = all_teams - {h}
                    need_a = all_teams - {a}
                    if not (need_h.issubset(opponents_seen[h]) and need_a.issubset(opponents_seen[a])):
                        violations.append({
                            "Division": code,
                            "Date": dt,
                            "Home": h,
                            "Away": a,
                            "Meeting": pair_counts[pair] + 1,
                        })
            for _, r in day_grp.iterrows():
                h, a = r["Home"], r["Away"]
                pair = tuple(sorted([h, a]))
                pair_counts[pair] += 1
                opponents_seen[h].add(a)
                opponents_seen[a].add(h)
    return violations


def find_coach_conflicts(schedule_df: pd.DataFrame, config: SeasonConfig) -> List[Dict[str, Any]]:
    """
    Find overlapping events on the same date for any two distinct teams coached
    by the same person (including across divisions). Soft check only.
    """
    assignments = getattr(config, "coach_assignments", None) or []
    if not assignments:
        return []
    df = _active_events(schedule_df)
    if df.empty:
        return []
    div_map = config.division_map()
    attrs = getattr(schedule_df, "attrs", {}) or {}
    active_prac_durs: Dict[str, int] = attrs.get("active_practice_durations") or {}

    events_by_team: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for idx, r in df.iterrows():
        code = r["League"]
        div = div_map.get(code)
        if r["Type"] == "Game":
            dur = int(div.game_duration_min) if div else 90
        else:
            dur = int(active_prac_durs.get(code, div.practice_duration_min if div else 90))
        ev = {
            "row_idx": int(idx),
            "date": r["Date"],
            "start_min": int(r["_start_min"]),
            "end_min": int(r["_start_min"]) + dur,
            "time": r["Time"],
            "field": r["Field"],
            "league": code,
            "type": r["Type"],
        }
        if r["Home"]:
            events_by_team[r["Home"]].append(ev)
        if r["Away"] and r["Away"] != r["Home"]:
            events_by_team[r["Away"]].append(ev)

    conflicts: List[Dict[str, Any]] = []
    for ca in assignments:
        cname = ca.coach_name if hasattr(ca, "coach_name") else str(ca.get("coach_name", "")).strip()
        teams = list(ca.teams if hasattr(ca, "teams") else (ca.get("teams") or []))
        if len(teams) < 2:
            continue
        for i in range(len(teams)):
            for j in range(i + 1, len(teams)):
                t1, t2 = teams[i], teams[j]
                if t1 == t2:
                    continue
                for e1 in events_by_team.get(t1, []):
                    for e2 in events_by_team.get(t2, []):
                        if e1["date"] != e2["date"]:
                            continue
                        if e1["row_idx"] == e2["row_idx"]:
                            # Same game or shared practice on same field is not a conflict
                            continue
                        if e1["start_min"] < e2["end_min"] and e2["start_min"] < e1["end_min"]:
                            ov = min(e1["end_min"], e2["end_min"]) - max(e1["start_min"], e2["start_min"])
                            conflicts.append({
                                "coach_name": cname or "Unnamed Coach",
                                "date": e1["date"],
                                "team_1": t1,
                                "event_1": f"{e1['type']} {e1['time']} ({e1['field']})",
                                "team_2": t2,
                                "event_2": f"{e2['type']} {e2['time']} ({e2['field']})",
                                "overlap_min": int(ov),
                            })
    conflicts.sort(key=lambda c: (c["date"], c["coach_name"], c["team_1"], c["team_2"]))
    return conflicts


def find_game_spacing_violations(schedule_df: pd.DataFrame, config: SeasonConfig) -> List[Dict[str, Any]]:
    """Find consecutive games on the same field and date whose start-to-start gap is
    strictly less than the configured minimum for (first league, second league).

    Uses ``config.game_spacing_minutes`` (the Fall 2026 intra/inter-league matrix by
    default). Exact duplicate rows of the same game are ignored. A custom division not
    in the matrix falls back to the first game's configured game length.
    """
    df = _active_events(schedule_df)
    games = df[df["Type"] == "Game"]
    if games.empty:
        return []
    div_map = config.division_map()
    matrix = getattr(config, "game_spacing_minutes", None)
    violations: List[Dict[str, Any]] = []

    for (dt, fld), grp in games.groupby(["Date", "Field"], sort=True):
        grp = grp.drop_duplicates(subset=["Time", "League", "Home", "Away"])
        rows = grp.sort_values(["_start_min"], kind="stable").to_dict("records")
        for a, b in zip(rows, rows[1:]):
            first_div = div_map.get(a["League"])
            fallback = int(first_div.game_duration_min) if first_div is not None else None
            required = get_min_game_spacing_minutes(
                a["League"], b["League"], matrix, game_length_minutes=fallback
            )
            gap = int(b["_start_min"]) - int(a["_start_min"])
            if gap < required:
                violations.append({
                    "date": dt,
                    "field": fld,
                    "first_league": a["League"],
                    "second_league": b["League"],
                    "first_time": a["Time"],
                    "second_time": b["Time"],
                    "first_game": f"{a['Home']} vs {a['Away']}".strip(),
                    "second_game": f"{b['Home']} vs {b['Away']}".strip(),
                    "gap_minutes": gap,
                    "required_minutes": int(required),
                })
    return violations


def verify_schedule_independent(schedule_df: pd.DataFrame, config: SeasonConfig) -> Dict[str, Any]:
    """
    Independently verify every hard and soft rule on schedule_df against config.
    Returns a structured dict with hard_failures, soft_warnings, and detailed metrics.
    """
    df = _active_events(schedule_df)
    div_map = config.division_map()
    attrs = getattr(schedule_df, "attrs", {}) or {}
    active_prac_durs: Dict[str, int] = attrs.get("active_practice_durations") or {}

    hard_failures: List[str] = []
    soft_warnings: List[str] = []

    # 1. Physical field overlaps
    field_overlaps = 0
    intervals_by_df: Dict[Tuple[date, str], List[Tuple[int, int, str]]] = defaultdict(list)
    for _, r in df.iterrows():
        code = r["League"]
        div = div_map.get(code)
        if r["Type"] == "Game":
            dur = int(div.game_duration_min) if div else 90
        else:
            dur = int(active_prac_durs.get(code, div.practice_duration_min if div else 90))
        st = int(r["_start_min"])
        intervals_by_df[(r["Date"], r["Field"])].append((st, st + dur, f"{code} {r['Type']} {r['Home']} vs {r['Away']}"))
    for (dt, fld), ivs in intervals_by_df.items():
        ivs_sorted = sorted(ivs, key=lambda x: x[0])
        for (a1, b1, lbl1), (a2, b2, lbl2) in zip(ivs_sorted, ivs_sorted[1:]):
            if a2 < b1:
                field_overlaps += 1
                hard_failures.append(f"Field overlap on {dt} at {fld}: ({lbl1}) vs ({lbl2})")

    # 2. Doubleheaders (1 event/team/day)
    doubleheaders = 0
    team_day_counts: Dict[Tuple[str, str, date], int] = defaultdict(int)
    for _, r in df.iterrows():
        for t in (r["Home"], r["Away"]):
            if t:
                team_day_counts[(r["League"], t, r["Date"])] += 1
    for (code, t, dt), cnt in team_day_counts.items():
        if cnt > 1:
            doubleheaders += 1
            hard_failures.append(f"Doubleheader: {code} {t} has {cnt} events on {dt}")

    # 3. Allowed days, blackouts, legal fields
    allowed_day_viols = 0
    blackout_viols = 0
    field_viols = 0
    for _, r in df.iterrows():
        code = r["League"]
        div = div_map.get(code)
        if div is None:
            continue
        dt = r["Date"]
        et = r["Type"]
        fld = r["Field"]
        tm = r["Time"]
        if dt.weekday() not in set(div.allowed_weekdays):
            allowed_day_viols += 1
            hard_failures.append(f"Disallowed weekday {dt} ({dt.strftime('%a')}) for {code} {et}")
        if config.date_blocks_event(dt, et, code):
            blackout_viols += 1
            hard_failures.append(f"Blackout violation on {dt} for {code} {et}")
        if et == "Game":
            legal_f = set(div.game_fields) | {parse_overflow_field_spec(s)[0] for s in div.overflow_game_fields}
            if fld not in legal_f:
                field_viols += 1
                hard_failures.append(f"Illegal game field {fld} for {code} on {dt}")
        else:
            legal_f = set(div.practice_fields) | {parse_overflow_field_spec(s)[0] for s in div.overflow_practice_fields}
            if fld not in legal_f:
                field_viols += 1
                hard_failures.append(f"Illegal practice field {fld} for {code} on {dt} {tm}")

    # 4. Fri-late -> Sat-early rest
    rest_viols = 0
    team_events_by_date: Dict[Tuple[str, str, date], List[str]] = defaultdict(list)
    for _, r in df.iterrows():
        for t in (r["Home"], r["Away"]):
            if t:
                team_events_by_date[(r["League"], t, r["Date"])].append(r["Time"])
    for (code, t, dt), times in list(team_events_by_date.items()):
        if dt.weekday() != 4:
            continue
        div = div_map.get(code)
        if not div:
            continue
        late_set = {format_time_str(x) for x in div.late_times}
        early_set = {format_time_str(x) for x in div.early_times}
        sat = dt + timedelta(days=1)
        sat_times = team_events_by_date.get((code, t, sat), [])
        if any(x in late_set for x in times) and any(x in early_set for x in sat_times):
            rest_viols += 1
            hard_failures.append(f"Fri-late -> Sat-early rest violation for {code} {t} on {dt}/{sat}")

    # 5. Equal games, equal practices, max consecutive practices, H/A alternation, last-event-is-game
    equal_game_viols = 0
    equal_prac_viols = 0
    streak_viols = 0
    ha_alt_viols = 0
    last_event_prac_teams: List[str] = []
    ha_imbalance_by_div: Dict[str, int] = {}
    division_summary: List[Dict[str, Any]] = []

    for div in config.divisions:
        code = div.code
        dates_info = config.get_division_dates(div)
        po_end = dates_info["practice_only_end"]
        sub = df[df["League"] == code]
        g_sub = sub[sub["Type"] == "Game"]
        p_sub = sub[sub["Type"] == "Practice"]

        g_counts = {t: 0 for t in div.teams}
        h_counts = {t: 0 for t in div.teams}
        a_counts = {t: 0 for t in div.teams}
        pre_counts = {t: 0 for t in div.teams}
        in_counts = {t: 0 for t in div.teams}

        for _, r in g_sub.iterrows():
            if r["Home"] in g_counts:
                g_counts[r["Home"]] += 1
                h_counts[r["Home"]] += 1
            if r["Away"] in g_counts:
                g_counts[r["Away"]] += 1
                a_counts[r["Away"]] += 1

        for _, r in p_sub.iterrows():
            is_pre = r["Date"] <= po_end
            for t in (r["Home"], r["Away"]):
                if t in pre_counts:
                    if is_pre:
                        pre_counts[t] += 1
                    else:
                        in_counts[t] += 1

        if len(set(g_counts.values())) > 1:
            equal_game_viols += 1
            hard_failures.append(f"Unequal game counts in {code}: {g_counts}")
        if len(set(pre_counts.values())) > 1 or len(set(in_counts.values())) > 1:
            equal_prac_viols += 1
            hard_failures.append(f"Unequal practice counts in {code}: pre={pre_counts}, in={in_counts}")

        for t in div.teams:
            t_in = sub[(sub["Date"] > po_end) & ((sub["Home"] == t) | (sub["Away"] == t))].sort_values(["Date", "_start_min"])
            streak = 0
            max_seen = 0
            for _, r in t_in.iterrows():
                if r["Type"] == "Practice":
                    streak += 1
                    max_seen = max(max_seen, streak)
                else:
                    streak = 0
            if max_seen > div.max_consecutive_practices:
                streak_viols += 1
                hard_failures.append(f"Consecutive practice streak {max_seen} > {div.max_consecutive_practices} for {code} {t}")
            if not t_in.empty and t_in.iloc[-1]["Type"] == "Practice":
                last_event_prac_teams.append(f"{code}: {t}")

        pair_hist: Dict[Tuple[str, str], List[str]] = defaultdict(list)
        for _, r in g_sub.sort_values(["Date", "_start_min"]).iterrows():
            pair = tuple(sorted([r["Home"], r["Away"]]))
            pair_hist[pair].append(r["Home"])
        for pair, homes in pair_hist.items():
            for x, y in zip(homes, homes[1:]):
                if x == y:
                    ha_alt_viols += 1
                    if not attrs.get("ha_alternation_relaxed", False):
                        hard_failures.append(f"H/A alternation violation in {code} for {pair}: {homes}")

        max_ha_imb = max((abs(h_counts[t] - a_counts[t]) for t in div.teams), default=0)
        ha_imbalance_by_div[code] = max_ha_imb
        g_val = next(iter(g_counts.values()), 0)
        pre_val = next(iter(pre_counts.values()), 0)
        in_val = next(iter(in_counts.values()), 0)
        division_summary.append({
            "Division": code,
            "Name": div.name,
            "Teams": len(div.teams),
            "Games/Team": g_val,
            "Target Games": div.target_games,
            "Pre Practices/Team": pre_val,
            "In-Season Practices/Team": in_val,
            "Target In-Season Practices": div.target_inseason_practices,
            "Max H/A Imbalance": max_ha_imb,
        })

    # 6. Third-meeting sequencing
    third_viols = find_third_meeting_violations(df, config)
    if third_viols and not attrs.get("third_meeting_rule_relaxed", False):
        for v in third_viols:
            hard_failures.append(f"Premature 3rd meeting in {v['Division']} on {v['Date']}: {v['Home']} vs {v['Away']}")

    if last_event_prac_teams:
        soft_warnings.append(
            f"{len(last_event_prac_teams)} team(s) end the season on a practice: {', '.join(last_event_prac_teams[:6])}"
            + ("..." if len(last_event_prac_teams) > 6 else "")
        )

    # 6b. Same-field consecutive game spacing (Fall 2026 intra/inter-league matrix)
    spacing_viols = find_game_spacing_violations(df, config)
    for v in spacing_viols:
        hard_failures.append(
            f"Game spacing on {v['date']} at {v['field']}: {v['first_league']} {v['first_time']} -> "
            f"{v['second_league']} {v['second_time']} is {v['gap_minutes']} min start-to-start, "
            f"below the {v['required_minutes']} min minimum for {v['first_league']} -> {v['second_league']}"
        )

    # 7. Multi-team coach conflicts (strictly soft)
    coach_conflicts = find_coach_conflicts(df, config)
    if coach_conflicts:
        sample = "; ".join(
            f"{c['coach_name']} ({c['team_1']} {c['event_1']} vs {c['team_2']} {c['event_2']} on {c['date']})"
            for c in coach_conflicts[:3]
        )
        suffix = f" (+{len(coach_conflicts) - 3} more)" if len(coach_conflicts) > 3 else ""
        soft_warnings.append(
            f"{len(coach_conflicts)} multi-team coach conflict(s) (soft): {sample}{suffix}"
        )

    return {
        "hard_failures": hard_failures,
        "soft_warnings": soft_warnings,
        "field_overlaps": field_overlaps,
        "doubleheaders": doubleheaders,
        "allowed_day_violations": allowed_day_viols,
        "blackout_violations": blackout_viols,
        "field_violations": field_viols,
        "rest_violations": rest_viols,
        "equal_game_violations": equal_game_viols,
        "equal_practice_violations": equal_prac_viols,
        "streak_violations": streak_viols,
        "third_meeting_violations": len(third_viols),
        "ha_alternation_violations": ha_alt_viols,
        "last_event_practice_teams": last_event_prac_teams,
        "coach_conflicts": len(coach_conflicts),
        "game_spacing_violations": len(spacing_viols),
        "game_spacing_violation_details": spacing_viols,
        "coach_conflict_details": coach_conflicts,
        "ha_imbalance_by_div": ha_imbalance_by_div,
        "division_summary": division_summary,
        "total_games": int((df["Type"] == "Game").sum()),
        "total_practices": int((df["Type"] == "Practice").sum()),
        "total_open_slots": int((schedule_df["Type"] == "Open Time Slot").sum()) if schedule_df is not None and not schedule_df.empty else 0,
    }


def build_rules_report(schedule_df: pd.DataFrame, config: SeasonConfig) -> pd.DataFrame:
    """Build a human-readable Rules Report DataFrame for Dashboard and Excel export."""
    res = verify_schedule_independent(schedule_df, config)
    attrs = getattr(schedule_df, "attrs", {}) or {}
    flex_activated = attrs.get("flex_rules_activated") or []

    rows = [
        {
            "Rule": "Equal Regular-Season Games",
            "Category": "Hard",
            "Status": "Pass" if res["equal_game_violations"] == 0 else "Fail",
            "Details": "All teams in each division have equal game counts" if res["equal_game_violations"] == 0 else f"{res['equal_game_violations']} division(s) unequal",
        },
        {
            "Rule": "Equal Preseason & In-Season Practices",
            "Category": "Hard",
            "Status": "Pass" if res["equal_practice_violations"] == 0 else "Fail",
            "Details": "All teams in each division have equal practice counts" if res["equal_practice_violations"] == 0 else f"{res['equal_practice_violations']} division(s) unequal",
        },
        {
            "Rule": "Zero Team Doubleheaders (1 Event/Team/Day)",
            "Category": "Hard",
            "Status": "Pass" if res["doubleheaders"] == 0 else "Fail",
            "Details": "0 doubleheaders" if res["doubleheaders"] == 0 else f"{res['doubleheaders']} doubleheader(s) found",
        },
        {
            "Rule": "Zero Physical Field Overlaps",
            "Category": "Hard",
            "Status": "Pass" if res["field_overlaps"] == 0 else "Fail",
            "Details": "0 physical field clashes" if res["field_overlaps"] == 0 else f"{res['field_overlaps']} overlap(s) found",
        },
        {
            "Rule": "Allowed Play Days",
            "Category": "Hard",
            "Status": "Pass" if res["allowed_day_violations"] == 0 else "Fail",
            "Details": "All events on division-approved weekdays" if res["allowed_day_violations"] == 0 else f"{res['allowed_day_violations']} violation(s)",
        },
        {
            "Rule": "Blackouts & Spring Break",
            "Category": "Hard",
            "Status": "Pass" if res["blackout_violations"] == 0 else "Fail",
            "Details": "All typed & division-scoped blackouts respected" if res["blackout_violations"] == 0 else f"{res['blackout_violations']} violation(s)",
        },
        {
            "Rule": "Legal Division Fields",
            "Category": "Hard",
            "Status": "Pass" if res["field_violations"] == 0 else "Fail",
            "Details": "All events on primary or authorized overflow fields" if res["field_violations"] == 0 else f"{res['field_violations']} violation(s)",
        },
        {
            "Rule": "Same-Field Game Spacing (Start-to-Start)",
            "Category": "Hard",
            "Status": "Pass" if res.get("game_spacing_violations", 0) == 0 else "Fail",
            "Details": (
                "Consecutive games on the same field meet the league spacing matrix"
                if res.get("game_spacing_violations", 0) == 0
                else f"{res['game_spacing_violations']} game pair(s) below the configured start-to-start spacing"
            ),
        },
        {
            "Rule": "Friday-Late -> Saturday-Early Rest",
            "Category": "Hard",
            "Status": "Pass" if res["rest_violations"] == 0 else "Fail",
            "Details": "0 rest violations" if res["rest_violations"] == 0 else f"{res['rest_violations']} violation(s)",
        },
        {
            "Rule": "Max Consecutive In-Season Practices",
            "Category": "Hard",
            "Status": "Pass" if res["streak_violations"] == 0 else "Fail",
            "Details": "All divisions within max consecutive practice cap" if res["streak_violations"] == 0 else f"{res['streak_violations']} streak violation(s)",
        },
        {
            "Rule": "Third-Meeting Sequencing",
            "Category": "Hard (Flex if Infeasible)",
            "Status": "Pass" if res["third_meeting_violations"] == 0 else ("Warn" if attrs.get("third_meeting_rule_relaxed") else "Fail"),
            "Details": "0 premature 3rd meetings" if res["third_meeting_violations"] == 0 else f"{res['third_meeting_violations']} premature 3rd meeting(s)",
        },
        {
            "Rule": "Chronological Home/Away Alternation",
            "Category": "Hard (Flex if Infeasible)",
            "Status": "Pass" if res["ha_alternation_violations"] == 0 else ("Warn" if attrs.get("ha_alternation_relaxed") else "Fail"),
            "Details": "100% repeat matchups alternate Home/Away" if res["ha_alternation_violations"] == 0 else f"{res['ha_alternation_violations']} repeat violation(s)",
        },
        {
            "Rule": "Last Event Must Be a Game",
            "Category": "Soft / Flex",
            "Status": "Pass" if len(res["last_event_practice_teams"]) == 0 else "Warn",
            "Details": "All teams finish the season on a game" if not res["last_event_practice_teams"] else f"{len(res['last_event_practice_teams'])} team(s) end on a practice (soft rule flexed)",
        },
        {
            "Rule": "Multi-Team Coach Conflicts (Soft)",
            "Category": "Soft",
            "Status": "Pass" if res["coach_conflicts"] == 0 else "Warn",
            "Details": (
                "0 multi-team coach overlaps"
                if res["coach_conflicts"] == 0
                else (
                    f"{res['coach_conflicts']} overlap(s): "
                    + "; ".join(
                        f"{c['coach_name']} ({c['team_1']} vs {c['team_2']} on {c['date']} — {c['event_1']} / {c['event_2']})"
                        for c in res["coach_conflict_details"][:3]
                    )
                    + (f" (+{res['coach_conflicts'] - 3} more)" if res["coach_conflicts"] > 3 else "")
                )
            ),
        },
        {
            "Rule": "Ordered Flex Levers",
            "Category": "Info",
            "Status": "Pass" if not flex_activated else "Warn",
            "Details": "Strict primary rules only (0 flex levers used)" if not flex_activated else "Activated: " + ", ".join(flex_activated),
        },
    ]
    return pd.DataFrame(rows)
