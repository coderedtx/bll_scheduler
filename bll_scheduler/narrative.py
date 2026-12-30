"""Generic, plain-English summary of a generated schedule."""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd

from . import soft_flex as sf
from .config import format_time_str, parse_optional_date, parse_overflow_field_spec, time_to_minutes


FLEX_LABELS = {
    "overflow_game_fields": "overflow fields for games",
    "practice_window_alignment": "adjusting practice times",
    "solo_practices_odd_leagues": "solo practices for leagues with an odd number of teams",
    "overflow_practice_fields": "overflow fields for practices",
    "ha_alternation_flex": "relaxing home-and-away alternation",
    "prefer_solo_practices": "allowing solo practices",
    "strict_opponent_rotation": "repeating some opponents",
}

ACTIVE = {"Game", "Practice", "Scrimmage", "Exhibition"}


@dataclass
class RunNarrative:
    headline: str
    bullets: List[str] = field(default_factory=list)
    markdown: str = ""
    plain_text: str = ""

    def __post_init__(self) -> None:
        self.markdown = self.markdown or "\n".join(
            [f"**{self.headline}**", ""] + [f"- {b}" for b in self.bullets]
        )
        self.plain_text = self.plain_text or "\n".join(
            [self.headline] + ["- " + b.replace("**", "") for b in self.bullets]
        )


def _get(obj: Any, key: str, default: Any = None) -> Any:
    if obj is None:
        return default
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _text(v: Any) -> str:
    if v is None:
        return ""
    try:
        if pd.isna(v):
            return ""
    except (TypeError, ValueError):
        pass
    return str(v).strip()


def _norm(v: Any) -> str:
    return _text(v).lower()


def _date(v: Any) -> Optional[date]:
    if v is None:
        return None
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    try:
        return parse_optional_date(v)
    except (TypeError, ValueError):
        return None


def _day(d: date) -> str:
    return f"{d.strftime('%a')} {d.month}/{d.day}"


def _num(v: Any) -> str:
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


def _range(vals: List[int]) -> str:
    if not vals:
        return "0"
    lo, hi = min(vals), max(vals)
    return str(lo) if lo == hi else f"{lo}–{hi}"


def _join(items: List[str]) -> str:
    items = [str(x) for x in items]
    if len(items) <= 1:
        return "".join(items)
    if len(items) == 2:
        return f"{items[0]} and {items[1]}"
    return ", ".join(items[:-1]) + ", and " + items[-1]


def _short_list(items: List[str], limit: int = 6) -> str:
    if len(items) <= limit:
        return _join(items)
    return ", ".join(items[:limit]) + f", and {len(items) - limit} more"


def _duration(sec: float) -> str:
    if sec < 60:
        if sec < 10:
            return f"{sec:.1f} seconds"
        return f"{round(sec):.0f} seconds"
    total = int(round(sec))
    m, s = divmod(total, 60)
    out = f"{m} minute" + ("" if m == 1 else "s")
    if s:
        out += f" {s} second" + ("" if s == 1 else "s")
    return out


def _remove_parentheses(s: str) -> str:
    prev = None
    while prev != s:
        prev = s
        s = re.sub(r"\s*\([^()]*\)", "", s)
    return s


def build_run_narrative(
    schedule_df: Optional[pd.DataFrame],
    config: Any,
    capacity_report: Any = None,
    verification: Optional[Dict[str, Any]] = None,
    attrs: Optional[Dict[str, Any]] = None,
    runtime_sec: Optional[float] = None,
    result: Any = None,
) -> RunNarrative:
    """Build a headline and up to five bullets for any configured season."""
    if schedule_df is None or schedule_df.empty:
        return RunNarrative(headline="No schedule has been generated yet.")

    meta: Dict[str, Any] = {}
    if result is not None:
        meta.update(getattr(result, "attrs", None) or {})
    meta.update(getattr(schedule_df, "attrs", None) or {})
    if attrs:
        meta.update(attrs)

    if capacity_report is None:
        capacity_report = meta.get("capacity_report")
    if capacity_report is None and result is not None:
        capacity_report = getattr(result, "capacity_report", None)

    if verification is None:
        try:
            from .validator import verify_schedule_independent
            verification = verify_schedule_independent(schedule_df, config)
        except (KeyError, ValueError, TypeError, AttributeError):
            verification = {}
    verification = verification or {}

    if runtime_sec is None:
        runtime_sec = meta.get("total_solve_seconds", meta.get("runtime_sec"))
    if runtime_sec is None and result is not None:
        runtime_sec = getattr(result, "solve_seconds", None)

    divisions = list(getattr(config, "divisions", None) or [])
    by_code = {d.code: d for d in divisions}

    def name(code: Any) -> str:
        d = by_code.get(code)
        if d is None:
            return str(code)
        n = str(getattr(d, "name", "") or code)
        return n

    names = {d.code: name(d.code) for d in divisions}

    def readable(s: str) -> str:
        for code in sorted(names, key=len, reverse=True):
            full = names[code]
            if full == code:
                continue
            # Avoid replacing a code that already appears inside its full name.
            if re.search(r"(?<![\w-])" + re.escape(str(code)) + r"(?![\w-])", full):
                continue
            s = re.sub(r"(?<![\w-])" + re.escape(str(code)) + r"(?![\w-])", lambda m, full=full: full, s)
        return s

    events: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for raw in schedule_df.to_dict("records"):
        typ = _text(raw.get("Type"))
        code = _text(raw.get("League"))
        if typ not in ACTIVE or code not in by_code:
            continue
        dt = _date(raw.get("Date"))
        if dt is None:
            continue
        d = by_code[code]
        team_set = set(d.teams)
        teams = []
        for k in ("Home", "Away"):
            t = _text(raw.get(k))
            if t and t in team_set and t not in teams:
                teams.append(t)
        tm = _text(raw.get("Time"))
        try:
            minutes = time_to_minutes(format_time_str(tm)) if tm else 0
        except (TypeError, ValueError, KeyError):
            minutes = 0
        cts = _norm(raw.get("Counts Toward Standings", "Yes"))
        events[code].append({
            "date": dt,
            "time": tm,
            "minutes": minutes,
            "field": _text(raw.get("Field")),
            "type": typ,
            "teams": teams,
            "official": typ == "Game" and cts not in {"no", "false", "0"},
        })

    counts: Dict[str, Dict[str, Dict[str, int]]] = {}
    period_end: Dict[str, Optional[date]] = {}
    for d in divisions:
        c = {k: {t: 0 for t in d.teams} for k in ("games", "scrims", "practices")}
        po = None
        gs = getattr(d, "games_start", None) or getattr(config, "games_start", None)
        if hasattr(config, "get_division_dates"):
            info = config.get_division_dates(d)
            po = _date(info.get("practice_only_end"))
            gs = info.get("games_start") or gs
        if po is None and gs is not None:
            from datetime import timedelta
            po = _date(gs) - timedelta(days=1)
        period_end[d.code] = po
        for e in events[d.code]:
            for t in e["teams"]:
                if e["official"]:
                    c["games"][t] += 1
                if e["type"] == "Scrimmage":
                    c["scrims"][t] += 1
                if e["type"] == "Practice" and (po is None or e["date"] > po):
                    c["practices"][t] += 1
        counts[d.code] = c

    def short_stats(key: str, targets: Dict[str, int]) -> List[str]:
        out = []
        for d in divisions:
            target = targets.get(d.code, 0)
            vals = list(counts[d.code][key].values())
            below = [v for v in vals if v < target]
            if below and target > 0:
                noun = {"games": "official games", "scrims": "scrimmages", "practices": "in-season practices"}[key]
                scope = ""
                if len(below) < len(vals):
                    scope = f" for {len(below)} of {len(vals)} teams"
                out.append(f"{names[d.code]} has {_range(vals)} {noun} per team versus a target of {target}{scope}")
        return out

    game_targets = {d.code: int(getattr(d, "target_games", 0) or 0) for d in divisions}
    prac_targets = {d.code: int(getattr(d, "target_inseason_practices", 0) or 0) for d in divisions}
    scrim_targets: Dict[str, int] = {}
    for d in divisions:
        target = 0
        if hasattr(config, "get_scrimmage_rule"):
            sr = config.get_scrimmage_rule(d.code)
            if sr is not None and (not hasattr(sr, "is_active") or sr.is_active()):
                target = int(getattr(sr, "count", 0) or 0)
        scrim_targets[d.code] = target

    game_short = short_stats("games", game_targets)
    short_game_leagues = [
        names[d.code]
        for d in divisions
        if any(v < game_targets[d.code] for v in counts[d.code]["games"].values())
    ]

    # Headline
    hard = verification.get("hard_failures")
    if hard is None:
        head = "The schedule is ready"
    elif len(hard) == 0:
        head = "The schedule solved with 0 hard rule violations"
    else:
        n = len(hard)
        head = f"The schedule was generated with {n} hard rule violation" + ("" if n == 1 else "s")
    if runtime_sec is not None:
        try:
            head += f" in {_duration(float(runtime_sec))}"
        except (TypeError, ValueError):
            pass
    head += ". "
    if not short_game_leagues:
        head += "Every league hit its game target."
    elif len(short_game_leagues) == len(divisions):
        head += (
            f"{short_game_leagues[0]} came up short of its game target."
            if len(short_game_leagues) == 1
            else "Every league came up short of its game target."
        )
    else:
        head += f"{_join(short_game_leagues)} came up short of the game target; the other leagues hit theirs."

    bullets: List[str] = []

    # Capacity
    findings = list(_get(capacity_report, "findings", []) or [])
    impossible: List[str] = []
    tight: List[str] = []
    seen = set()
    for f in findings:
        sev = str(_get(f, "severity", ""))
        if sev not in ("Impossible", "Tight"):
            continue
        msg = str(_get(f, "message", "") or "").strip()
        if not msg:
            continue
        cat = str(_get(f, "category", ""))
        scope = str(_get(f, "scope", ""))
        needed, available = _get(f, "needed"), _get(f, "available")
        key: Tuple[Any, ...] = (sev, cat, scope, needed, available) if cat == "team_days" and needed is not None else (sev, msg)
        if key in seen:
            continue
        seen.add(key)
        original = str(_get(f, "message", "") or "")
        msg = re.split(r"\s+[—–]\s+(?:impossible as entered|impossible|tight)", msg, maxsplit=1)[0]
        msg = re.sub(r"\s*Suggested fix:.*$", "", msg)
        msg = _remove_parentheses(msg).strip().rstrip(".")
        backup = re.search(r"Overflow game fields (.*?) provide backup capacity up to (\d+) slots", original)
        if backup:
            msg += f", with up to {backup.group(2)} available if overflow fields are used"
        msg = re.sub(r"^(.+?): each team needs (\d+) official games but has only (\d+) days it can play games on$",
                     r"\1 needs \2 official games per team but has only \3 game days", msg)
        msg = re.sub(r"^(.+?): each team needs (\d+) official games across (\d+) game days$",
                     r"\1 needs \2 official games per team across \3 game days", msg)
        msg = re.sub(r"^(.+?): each team can fit at most (\d+) in-season practices with the weekly caps and one event per team per day after its games, and the target is (\d+)$",
                     r"\1 can fit at most \2 in-season practices per team (target \3)", msg)
        msg = re.sub(r", for (\d+)", r" for \1", msg)
        msg = re.sub(r"\.\s+The extra game may spill", ", so the extra game may spill", msg)
        msg = re.sub(r"\.\s+", ", ", msg)
        pct = re.search(r"\((\d+)% used\)", original)
        msg = readable(msg)
        if pct and not backup:
            if msg.endswith(")"):
                msg = msg[:-1] + f"; {pct.group(1)}% used)"
            else:
                msg += f" ({pct.group(1)}% used)"
        elif pct and backup:
            msg = msg.replace(", with up to", f" ({pct.group(1)}% used), with up to", 1)
        if _get(f, "soft", False) and sev == "Impossible":
            tight.append(msg)
        elif sev == "Impossible":
            impossible.append(msg)
        else:
            tight.append(msg)
    if impossible or tight:
        parts = []
        if impossible:
            parts.append("Not enough room to meet every target: " + "; ".join(impossible) + ".")
        if tight:
            # Show the most useful tight spots without making the card unwieldy.
            shown = tight[:6]
            extra = len(tight) - len(shown)
            s = "Tight spots: " + "; ".join(shown)
            if extra:
                s += f"; plus {extra} more in the Capacity Check"
            parts.append(s + ".")
        bullets.append("**Capacity and tight spots:** " + " ".join(parts))

    # Field minimums and overflow
    min_fields: Dict[str, set] = defaultdict(set)
    for r in sf.field_minimum_rules(config):
        for d in divisions:
            if r.applies_to(d.code):
                min_fields[d.code].add(_norm(r.field_name))

    overflow_games: Counter = Counter()
    named_games: Counter = Counter()
    other_games: Counter = Counter()
    overflow_pracs: Counter = Counter()
    for d in divisions:
        primary = {_norm(f) for f in (getattr(d, "game_fields", None) or [])}
        ov = {_norm(parse_overflow_field_spec(f)[0]) for f in (getattr(d, "overflow_game_fields", None) or [])}
        pprimary = {_norm(f) for f in (getattr(d, "practice_fields", None) or [])}
        pov = {_norm(parse_overflow_field_spec(f)[0]) for f in (getattr(d, "overflow_practice_fields", None) or [])}
        for e in events[d.code]:
            fld = _norm(e["field"])
            if e["type"] in {"Game", "Scrimmage", "Exhibition"}:
                if primary and fld not in primary:
                    if fld in min_fields[d.code]:
                        named_games[(d.code, e["field"])] += 1
                    elif fld in ov:
                        overflow_games[(d.code, e["field"])] += 1
                    else:
                        other_games[(d.code, e["field"])] += 1
            elif e["type"] == "Practice" and pprimary and fld not in pprimary:
                if fld in pov or not pov:
                    overflow_pracs[d.code] += 1

    game_parts: List[str] = []
    if game_short:
        game_parts.append("; ".join(game_short) + ".")
    else:
        game_parts.append("All leagues received every official game they asked for.")

    other_game_mins = []
    for d in divisions:
        mn, _, _ = sf.target_range(config, sf.GAMES, d.code)
        if mn:
            below = [(t, v) for t, v in counts[d.code]["games"].items() if v < mn]
            if below and mn != game_targets[d.code]:
                other_game_mins.append(_minimum_phrase(names[d.code], below, len(d.teams), mn, "games"))
    if other_game_mins:
        game_parts.append("Below the game minimum: " + "; ".join(other_game_mins) + ".")

    scrim_short = short_stats("scrims", scrim_targets)
    n_scrims = sum(1 for d in divisions for e in events[d.code] if e["type"] == "Scrimmage")
    if scrim_short:
        game_parts.append("; ".join(scrim_short) + ".")
    elif any(scrim_targets.values()):
        game_parts.append(f"All {n_scrims} scrimmages were placed, meeting every team's scrimmage target.")

    if overflow_games:
        pieces = [f"{names[c]} used {f} for {n} game{'s' if n != 1 else ''}" for (c, f), n in overflow_games.items()]
        game_parts.append("Overflow game fields: " + "; ".join(pieces) + ".")
    elif other_games:
        pieces = [f"{names[c]} played {n} game{'s' if n != 1 else ''} at {f}" for (c, f), n in other_games.items()]
        game_parts.append("Outside primary fields: " + "; ".join(pieces) + ".")
    elif named_games:
        pieces = [f"{names[c]} played {n} game{'s' if n != 1 else ''} at {f}" for (c, f), n in named_games.items()]
        game_parts.append("No overflow game fields were needed; " + "; ".join(pieces) + " to meet a field requirement, and all other games and scrimmages were on primary fields.")
    else:
        game_parts.append("All games and scrimmages were placed on primary fields, with no overflow fields needed.")
    if overflow_games and other_games:
        pieces = [f"{names[c]} played {n} game{'s' if n != 1 else ''} at {f}" for (c, f), n in other_games.items()]
        game_parts.append("Also outside primary fields: " + "; ".join(pieces) + ".")
    bullets.append("**Games, scrimmages, and fields:** " + " ".join(game_parts))

    # Practices
    hit_prac = []
    short_prac = []
    below_min = []
    for d in divisions:
        vals = list(counts[d.code]["practices"].values())
        target = prac_targets[d.code]
        desc = f"{names[d.code]} {_range(vals)} per team"
        if any(v < target for v in vals):
            short_prac.append(f"{desc} (target {target})")
        else:
            hit_prac.append(d.code)
        mn, _, _ = sf.target_range(config, sf.PRACTICES, d.code)
        if mn:
            below = [(t, v) for t, v in counts[d.code]["practices"].items() if v < mn]
            if below:
                below_min.append(_minimum_phrase(names[d.code], below, len(d.teams), mn, ""))
    prac_parts = []
    if hit_prac:
        if len(hit_prac) == len(divisions):
            prac_parts.append("Every league hit its in-season practice target.")
        else:
            prac_parts.append(f"{_join([names[c] for c in hit_prac])} hit the in-season practice target.")
    if short_prac:
        prac_parts.append("Short of the in-season practice target: " + "; ".join(short_prac) + ".")
    if below_min:
        prac_parts.append("Below the configured practice minimum: " + "; ".join(below_min) + ".")
    total_ov_prac = sum(overflow_pracs.values())
    if total_ov_prac:
        detail = ", ".join(f"{names[c]} {n}" for c, n in overflow_pracs.items())
        if len(overflow_pracs) == 1:
            only = next(iter(overflow_pracs))
            prac_parts.append(f"{names[only]} used overflow fields for {total_ov_prac} practice{'s' if total_ov_prac != 1 else ''}.")
        else:
            prac_parts.append(
                f"{total_ov_prac} practice{'s' if total_ov_prac != 1 else ''} used overflow fields ({detail})."
            )
    if prac_parts:
        bullets.append("**Practices:** " + " ".join(prac_parts))

    # Flex levers, named fields, weeknights
    soft_parts: List[str] = []
    levers: Dict[str, List[str]] = {}
    for entry in meta.get("flex_log", None) or (getattr(result, "flex_log", None) if result is not None else None) or []:
        if isinstance(entry, dict) and entry.get("lever"):
            lv = str(entry["lever"])
            levers.setdefault(lv, [])
            dc = entry.get("division")
            if dc:
                dn = names.get(dc, str(dc))
                if dn not in levers[lv]:
                    levers[lv].append(dn)
    for lv in meta.get("flex_rules_activated", None) or []:
        levers.setdefault(str(lv), [])
    extra_relaxed = []
    if meta.get("third_meeting_rule_relaxed"):
        extra_relaxed.append("relaxing the spacing between repeat matchups")
    if meta.get("ha_alternation_relaxed") and "ha_alternation_flex" not in levers:
        extra_relaxed.append(FLEX_LABELS["ha_alternation_flex"])
    if levers or extra_relaxed:
        items = []
        for lv, ds in levers.items():
            label = FLEX_LABELS.get(lv, lv.replace("_", " "))
            items.append(label + (f" ({_join(ds)})" if ds else ""))
        items.extend(extra_relaxed)
        soft_parts.append("The scheduler made some adjustments to fit more in: " + "; ".join(items) + ".")
    elif "flex_rules_activated" in meta or "flex_log" in meta:
        soft_parts.append("No flexible adjustments were needed.")

    for r in sf.field_minimum_rules(config):
        for d in divisions:
            if not r.applies_to(d.code):
                continue
            target_f = _norm(r.field_name)
            minimum = int(r.min_value or 0)
            got = {t: 0 for t in d.teams}
            fallback = {t: 0 for t in d.teams}
            fb = {_norm(parse_overflow_field_spec(f)[0]) for f in (getattr(d, "overflow_game_fields", None) or [])}
            for e in events[d.code]:
                if e["official"]:
                    for t in e["teams"]:
                        if _norm(e["field"]) == target_f:
                            got[t] += 1
                        elif _norm(e["field"]) in fb:
                            fallback[t] += 1
            met = sum(1 for t in d.teams if got[t] >= minimum)
            s = f"{met} of {len(d.teams)} {names[d.code]} teams met their minimum of {minimum} game{'s' if minimum != 1 else ''} at {r.field_name}"
            fb_met = [t for t in d.teams if got[t] < minimum and got[t] + fallback[t] >= minimum]
            if fb_met:
                s += f"; {len(fb_met)} more met it using a fallback field"
            soft_parts.append(s + ".")

    for d in divisions:
        wr = sf.weeknight_rule_for(config, d.code)
        if wr is None:
            continue
        mode = sf.normalize_weeknight_mode(wr.mode_toggle)
        nights = {n for n in wr.allowed_nights if n <= 4}
        if not nights or mode not in ("fixed", "rotate"):
            continue
        scope = wr.counts or "All activities"
        used: Dict[str, set] = defaultdict(set)
        weekly: Dict[str, Dict[Tuple[int, int], set]] = defaultdict(lambda: defaultdict(set))
        for e in events[d.code]:
            wd = e["date"].weekday()
            if wd not in nights:
                continue
            include = (e["official"] and scope != "Practices only") or (
                e["type"] == "Practice" and scope != "Games only"
            )
            if not include:
                continue
            for t in e["teams"]:
                used[t].add(wd)
                weekly[t][e["date"].isocalendar()[:2]].add(wd)
        if mode == "fixed":
            bad = [t for t in d.teams if len(used[t]) > 1]
            ok = len(d.teams) - len(bad)
            s = f"{ok} of {len(d.teams)} {names[d.code]} teams kept to one fixed weeknight"
            if bad:
                s += f" ({_short_list(bad)} used more than one)"
            soft_parts.append(s + ".")
        elif wr.nights_per_week:
            limit = int(wr.nights_per_week)
            bad_weeks = sum(1 for t in d.teams for ns in weekly[t].values() if len(ns) > limit)
            bad = [t for t in d.teams if any(len(ns) > limit for ns in weekly[t].values())]
            ok = len(d.teams) - len(bad)
            s = (
                f"{ok} of {len(d.teams)} {names[d.code]} teams stayed within {limit} "
                f"weeknight{'s' if limit != 1 else ''} per week"
            )
            if bad_weeks:
                s += f" ({bad_weeks} team-week{'s' if bad_weeks != 1 else ''} went over: {_short_list(bad)})"
            soft_parts.append(s + ".")
    if soft_parts:
        bullets.append("**Preferences and flex rules:** " + " ".join(soft_parts))

    # Saturdays and season finish
    finish_parts: List[str] = []
    entries = sf.saturday_split_entries(config) if getattr(config, "soft_flex_rules", None) else []
    pairs = []
    for r, tup in entries:
        pair = frozenset((tup[0], tup[1]))
        if pair not in [p[0] for p in pairs]:
            pairs.append((pair, tup))
    for pair, (a0, b0, _, _, _) in pairs:
        pair_entries = [(r, t) for r, t in entries if frozenset((t[0], t[1])) == pair]

        def resolve(lg: str) -> str:
            if lg in by_code:
                return lg
            for d in divisions:
                if str(d.code).upper() == str(lg).upper() or str(getattr(d, "name", "")).lower() == str(lg).lower():
                    return d.code
            return lg

        a, b = resolve(a0), resolve(b0)
        all_dates = sorted({e["date"] for c in (a, b) for e in events[c] if e["date"].weekday() == 5})
        considered: List[date] = []
        spills: Dict[date, List[str]] = defaultdict(list)
        for dt in all_dates:
            directional = sf.saturday_window_assignments(config, dt)
            match = next((t for t in directional if frozenset((resolve(t[0]), resolve(t[1]))) == frozenset((a, b))), None)
            if match is None:
                undated = next((t for r, t in pair_entries if not r.has_window), None)
                if undated is None:
                    continue
                match_t = undated
            else:
                match_t = match
            la, lb, fa, fb, _ = match_t
            la, lb = resolve(la), resolve(lb)
            fa_n, fb_n = _norm(fa), _norm(fb)
            ea = [e for e in events[la] if e["date"] == dt and _norm(e["field"]) in (fa_n, fb_n)]
            eb = [e for e in events[lb] if e["date"] == dt and _norm(e["field"]) in (fa_n, fb_n)]
            if not ea and not eb:
                continue
            considered.append(dt)

            def wrong(assign_a: str, assign_b: str) -> List[str]:
                out = []
                for lg, evs, expected in ((la, ea, assign_a), (lb, eb, assign_b)):
                    bad = [e for e in evs if _norm(e["field"]) != _norm(expected)]
                    if bad:
                        n = len(bad)
                        out.append(
                            f"{names[lg]} had {n} event{'s' if n != 1 else ''} at {bad[0]['field']} instead of {expected}"
                        )
                return out

            first = wrong(fa, fb)
            if match is None:
                second = wrong(fb, fa)
                chosen = first if len(first) <= len(second) else second
            else:
                chosen = first
            if chosen:
                spills[dt].extend(chosen)
        if considered:
            clean = len(considered) - len(spills)
            s = f"Saturday fields for {names.get(a, a)} and {names.get(b, b)} were cleanly split on {clean} of {len(considered)} Saturdays"
            if spills:
                s += ", with spillover on " + "; ".join(
                    f"{_day(dt)} ({' and '.join(v)})" for dt, v in sorted(spills.items())
                )
            finish_parts.append(s + ".")

    last = verification.get("last_event_practice_teams")
    if last is None:
        last_list = []
        for d in divisions:
            po = period_end[d.code]
            for t in d.teams:
                evs = [e for e in events[d.code] if t in e["teams"] and (po is None or e["date"] > po)]
                if evs:
                    final = max(evs, key=lambda e: (e["date"], e["minutes"]))
                    if final["type"] == "Practice":
                        last_list.append(t)
    else:
        last_list = [str(x).split(": ", 1)[-1] for x in last] if isinstance(last, (list, tuple)) else []
        if isinstance(last, int):
            last_list = []
            if last:
                finish_parts.append(f"{last} teams end the season on a practice.")
    if last_list:
        n = len(last_list)
        finish_parts.append(
            f"{n} team{'s end' if n != 1 else ' ends'} the season on a practice ({_short_list(last_list, limit=8)})."
        )
    elif not isinstance(last, int):
        finish_parts.append("No teams end the season on a practice.")

    coach = verification.get("coach_conflicts") or 0
    if isinstance(coach, (int, float)) and coach > 0:
        finish_parts.append(
            f"There {'are' if coach != 1 else 'is'} {int(coach)} remaining conflict{'s' if coach != 1 else ''} for coaches of multiple teams."
        )
    if finish_parts:
        bullets.append("**Saturdays and season finish:** " + " ".join(finish_parts))

    return RunNarrative(headline=head, bullets=bullets[:5])


def _minimum_phrase(league: str, below: List[Tuple[str, int]], total: int, minimum: int, noun: str) -> str:
    suffix = f" {noun}" if noun else ""
    if len(below) == total and total > 0:
        return f"all {total} {league} teams have {_range([v for _, v in below])}{suffix}, minimum {minimum}"
    listed = _short_list([f"{t} ({v})" for t, v in below])
    return f"{league} minimum {minimum}{suffix} — {listed}"
