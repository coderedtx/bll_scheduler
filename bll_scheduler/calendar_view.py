"""Interactive Monthly & Weekly calendar grid rendering for solved schedules.

Pure, league-agnostic helpers that build a Sunday-first Monthly or Weekly
calendar view from a schedule DataFrame (with Date, Time, Field, League, Type,
Home, Away columns) and render crisp HTML suitable for Streamlit markdown.
"""
from __future__ import annotations

import calendar
from datetime import date, datetime, timedelta
import html
import re
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd

WEEKDAY_HEADERS = ["SUN", "MON", "TUE", "WED", "THU", "FRI", "SAT"]
WEEKDAY_SHORT = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]
MONTH_NAMES = [
    "",
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
]


def parse_date_safe(val: Any) -> Optional[date]:
    """Parse a date/datetime/ISO string into a datetime.date, or None."""
    if val is None or (isinstance(val, float) and pd.isna(val)):
        return None
    if isinstance(val, datetime):
        return val.date()
    if isinstance(val, date):
        return val
    s = str(val).strip()
    if not s:
        return None
    try:
        return pd.to_datetime(s, errors="raise").date()
    except Exception:
        return None


def parse_time_minutes(time_str: Any) -> int:
    """Return minutes since midnight for chronological sorting (unknown -> 9999)."""
    s = str(time_str or "").strip()
    if not s:
        return 9999
    m = re.match(r"^(\d{1,2}):(\d{2})(?::\d{2})?\s*([AaPp][Mm])?$", s)
    if not m:
        return 9999
    hh = int(m.group(1))
    mm = int(m.group(2))
    ampm = (m.group(3) or "").upper()
    if ampm == "PM" and hh < 12:
        hh += 12
    elif ampm == "AM" and hh == 12:
        hh = 0
    return hh * 60 + mm


def format_time_compact(time_str: Any) -> str:
    """Format a time string compactly (e.g. '17:30' -> '5:30 PM', '5:30 PM' -> '5:30 PM')."""
    s = str(time_str or "").strip()
    if not s:
        return ""
    m = re.match(r"^(\d{1,2}):(\d{2})(?::\d{2})?\s*([AaPp][Mm])?$", s)
    if not m:
        return s
    hh = int(m.group(1))
    mm = int(m.group(2))
    ampm = (m.group(3) or "").upper()
    if ampm:
        return f"{hh}:{mm:02d} {ampm}"
    suffix = "AM" if hh < 12 else "PM"
    h12 = hh % 12
    if h12 == 0:
        h12 = 12
    return f"{h12}:{mm:02d} {suffix}"


def event_category(ev_type: Any) -> str:
    """Classify an event type into 'game', 'practice', or 'special'."""
    t = str(ev_type or "").strip().lower()
    if "game" in t:
        return "game"
    if "practice" in t:
        return "practice"
    return "special"


def default_anchor_date(df: Optional[pd.DataFrame], fallback: Optional[date] = None) -> date:
    """Pick the first scheduled event date in df, falling back to fallback or today."""
    if df is not None and not df.empty and "Date" in df.columns:
        dates = sorted({d for d in (parse_date_safe(v) for v in df["Date"]) if d is not None})
        if dates:
            return dates[0]
    if isinstance(fallback, date):
        return fallback
    return date.today()


def step_month(anchor: date, delta_months: int) -> date:
    """Move anchor by delta_months, clamping to the 1st of the target month."""
    total = anchor.year * 12 + (anchor.month - 1) + delta_months
    year, month0 = divmod(total, 12)
    return date(year, month0 + 1, 1)


def week_start_sunday(anchor: date) -> date:
    """Return the Sunday on or before anchor."""
    # Python weekday(): Mon=0..Sat=5, Sun=6 -> days since Sunday = (weekday + 1) % 7
    return anchor - timedelta(days=(anchor.weekday() + 1) % 7)


def step_week(anchor: date, delta_weeks: int) -> date:
    """Move anchor by delta_weeks (aligned to Sunday start)."""
    return week_start_sunday(anchor) + timedelta(days=7 * delta_weeks)


def period_header_label(anchor: date, mode: str) -> str:
    """Return a clean human header like 'March 2027' or 'Mar 7 – Mar 13, 2027'."""
    if mode == "Weekly":
        sun = week_start_sunday(anchor)
        sat = sun + timedelta(days=6)
        if sun.year == sat.year:
            if sun.month == sat.month:
                return f"{MONTH_NAMES[sun.month][:3]} {sun.day} – {sat.day}, {sun.year}"
            return f"{MONTH_NAMES[sun.month][:3]} {sun.day} – {MONTH_NAMES[sat.month][:3]} {sat.day}, {sun.year}"
        return f"{MONTH_NAMES[sun.month][:3]} {sun.day}, {sun.year} – {MONTH_NAMES[sat.month][:3]} {sat.day}, {sat.year}"
    return f"{MONTH_NAMES[anchor.month]} {anchor.year}"


def group_events_by_date(df: Optional[pd.DataFrame]) -> Dict[date, List[Dict[str, str]]]:
    """Group schedule DataFrame rows by date, sorted chronologically within each day."""
    grouped: Dict[date, List[Tuple[int, str, Dict[str, str]]]] = {}
    if df is None or df.empty or "Date" not in df.columns:
        return {}
    for _, row in df.iterrows():
        ev_type = str(row.get("Type") or "").strip()
        if ev_type.lower() == "open time slot":
            continue
        dt = parse_date_safe(row.get("Date"))
        if dt is None:
            continue
        raw_time = str(row.get("Time") or "").strip()
        sort_min = parse_time_minutes(raw_time)
        field = str(row.get("Field") or "").strip()
        league = str(row.get("League") or "").strip()
        home = str(row.get("Home") or "").strip()
        away = str(row.get("Away") or "").strip()
        cat = event_category(ev_type)

        if cat == "game":
            if away and home:
                matchup = f"{away} @ {home}"
            else:
                matchup = home or away or ev_type
        elif cat == "practice":
            if home and away and away != home:
                matchup = f"{home} & {away}"
            else:
                matchup = home or away or "Practice"
        else:
            if home and away:
                matchup = f"{away} @ {home}"
            else:
                matchup = home or away or ev_type or "Event"

        item = {
            "time": format_time_compact(raw_time),
            "field": field,
            "league": league,
            "type": ev_type or "Event",
            "category": cat,
            "matchup": matchup,
            "home": home,
            "away": away,
        }
        grouped.setdefault(dt, []).append((sort_min, field, item))

    result: Dict[date, List[Dict[str, str]]] = {}
    for dt, items in grouped.items():
        items.sort(key=lambda t: (t[0], t[1], t[2]["league"], t[2]["matchup"]))
        result[dt] = [t[2] for t in items]
    return result


def count_events_in_period(
    events_by_date: Dict[date, List[Dict[str, str]]],
    anchor: date,
    mode: str,
) -> int:
    """Count events visible in the current month or week."""
    if mode == "Weekly":
        sun = week_start_sunday(anchor)
        return sum(len(events_by_date.get(sun + timedelta(days=i), [])) for i in range(7))
    return sum(
        len(evts)
        for dt, evts in events_by_date.items()
        if dt.year == anchor.year and dt.month == anchor.month
    )


def _render_pill_html(ev: Dict[str, str], detailed: bool = False) -> str:
    cat = ev["category"]
    time_h = html.escape(ev["time"])
    field_h = html.escape(ev["field"])
    league_h = html.escape(ev["league"])
    matchup_h = html.escape(ev["matchup"])
    type_h = html.escape(ev["type"])
    tooltip = html.escape(
        f"{ev['time']} · {ev['field']} · {ev['league']} ({ev['type']}) — {ev['matchup']}",
        quote=True,
    )
    if detailed:
        meta_parts = [p for p in [time_h, field_h] if p]
        meta_line = " · ".join(meta_parts)
        badge = f'<span class="sched-cal-badge sched-cal-badge-{cat}">{league_h or type_h}</span>'
        type_tag = f'<span class="sched-cal-type-tag">{type_h}</span>'
        return (
            f'<div class="sched-cal-card sched-cal-{cat}" title="{tooltip}">'
            f'<div class="sched-cal-card-top"><span class="sched-cal-time">{meta_line}</span>{badge}</div>'
            f'<div class="sched-cal-card-title">{matchup_h}</div>'
            f'<div class="sched-cal-card-sub">{type_tag}</div>'
            f'</div>'
        )
    top_parts = [p for p in [time_h, field_h] if p]
    top_str = " · ".join(top_parts)
    league_prefix = f"[{league_h}] " if league_h else ""
    return (
        f'<div class="sched-cal-pill sched-cal-{cat}" title="{tooltip}">'
        f'<div class="sched-cal-pill-top">{top_str}</div>'
        f'<div class="sched-cal-pill-body">{league_prefix}{matchup_h}</div>'
        f'</div>'
    )


def render_monthly_calendar_html(
    events_by_date: Dict[date, List[Dict[str, str]]],
    anchor: date,
    max_visible_per_day: int = 3,
    today: Optional[date] = None,
) -> str:
    """Render a crisp 7-column Sun–Sat monthly calendar grid as HTML."""
    today_d = today or date.today()
    cal = calendar.Calendar(firstweekday=6)  # Sunday first
    weeks = cal.monthdatescalendar(anchor.year, anchor.month)

    parts: List[str] = ['<div class="sched-cal-wrap">']
    parts.append('<div class="sched-cal-grid sched-cal-month-grid">')
    for hdr in WEEKDAY_HEADERS:
        parts.append(f'<div class="sched-cal-dow">{hdr}</div>')

    for week in weeks:
        for d in week:
            in_month = d.month == anchor.month
            is_today = d == today_d
            cell_cls = "sched-cal-day"
            if not in_month:
                cell_cls += " sched-cal-outside"
            if is_today:
                cell_cls += " sched-cal-today"

            day_events = events_by_date.get(d, [])
            day_label = (
                f"{MONTH_NAMES[d.month][:3]} {d.day}"
                if (d.day == 1 and not in_month)
                else str(d.day)
            )
            count_badge = (
                f'<span class="sched-cal-day-count">{len(day_events)}</span>'
                if day_events
                else ""
            )
            parts.append(f'<div class="{cell_cls}">')
            parts.append(
                f'<div class="sched-cal-day-hdr">'
                f'<span class="sched-cal-day-num">{day_label}</span>'
                f'{count_badge}'
                f'</div>'
            )
            parts.append('<div class="sched-cal-day-events">')
            visible = day_events[:max_visible_per_day]
            overflow = day_events[max_visible_per_day:]
            for ev in visible:
                parts.append(_render_pill_html(ev, detailed=False))
            if overflow:
                parts.append(
                    f'<details class="sched-cal-more">'
                    f'<summary>+{len(overflow)} more</summary>'
                    f'<div class="sched-cal-more-list">'
                )
                for ev in overflow:
                    parts.append(_render_pill_html(ev, detailed=False))
                parts.append('</div></details>')
            parts.append('</div></div>')

    parts.append('</div></div>')
    return "".join(parts)


def render_weekly_calendar_html(
    events_by_date: Dict[date, List[Dict[str, str]]],
    anchor: date,
    today: Optional[date] = None,
) -> str:
    """Render a crisp 7-day Sun–Sat weekly schedule column grid as HTML."""
    today_d = today or date.today()
    sun = week_start_sunday(anchor)
    days = [sun + timedelta(days=i) for i in range(7)]

    parts: List[str] = ['<div class="sched-cal-wrap">']
    parts.append('<div class="sched-cal-grid sched-cal-week-grid">')

    for i, d in enumerate(days):
        day_events = events_by_date.get(d, [])
        is_today = d == today_d
        hdr_cls = "sched-cal-week-hdr" + (" sched-cal-today" if is_today else "")
        count_txt = f"{len(day_events)} event{'s' if len(day_events) != 1 else ''}" if day_events else "Open"
        parts.append(
            f'<div class="{hdr_cls}">'
            f'<div class="sched-cal-week-dow">{WEEKDAY_SHORT[i].upper()}</div>'
            f'<div class="sched-cal-week-date">{MONTH_NAMES[d.month][:3]} {d.day}</div>'
            f'<div class="sched-cal-week-cnt">{count_txt}</div>'
            f'</div>'
        )

    for d in days:
        day_events = events_by_date.get(d, [])
        col_cls = "sched-cal-week-col" + (" sched-cal-today" if d == today_d else "")
        parts.append(f'<div class="{col_cls}">')
        if not day_events:
            parts.append('<div class="sched-cal-empty">No events</div>')
        else:
            for ev in day_events:
                parts.append(_render_pill_html(ev, detailed=True))
        parts.append('</div>')

    parts.append('</div></div>')
    return "".join(parts)
