"""
CSV, formatted multi-sheet Excel, and RFC 5545 iCalendar (.ics) exports for generated schedules.
"""

from __future__ import annotations

import hashlib
import io
import re
from datetime import date, datetime, timedelta, timezone
from typing import Any, Optional, Sequence

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
import pandas as pd

from .config import SeasonConfig, time_to_minutes
from .validator import build_rules_report


def export_schedule_csv(schedule_df: pd.DataFrame) -> bytes:
    """Export schedule DataFrame to UTF-8 CSV bytes."""
    return schedule_df.to_csv(index=False).encode("utf-8")


def _ics_escape(text: Any) -> str:
    s = str(text or "")
    return (
        s.replace("\\", "\\\\")
        .replace(";", "\\;")
        .replace(",", "\\,")
        .replace("\r\n", "\\n")
        .replace("\n", "\\n")
    )


def _ics_fold(line: str) -> str:
    """Fold a single RFC 5545 content line at 75 octets."""
    encoded = line.encode("utf-8")
    if len(encoded) <= 75:
        return line
    out: list[str] = []
    cur = ""
    limit = 75
    for ch in line:
        if len((cur + ch).encode("utf-8")) > limit:
            out.append(cur)
            cur = " " + ch
            limit = 75
        else:
            cur += ch
    if cur:
        out.append(cur)
    return "\r\n".join(out)


def _to_date_val(v: Any) -> Optional[date]:
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    if not v or (isinstance(v, float) and pd.isna(v)):
        return None
    try:
        return pd.to_datetime(v).date()
    except Exception:
        return None


def _vtimezone_block(tz_name: str) -> list[str]:
    if tz_name == "America/Chicago":
        return [
            "BEGIN:VTIMEZONE",
            "TZID:America/Chicago",
            "X-LIC-LOCATION:America/Chicago",
            "BEGIN:DAYLIGHT",
            "TZOFFSETFROM:-0600",
            "TZOFFSETTO:-0500",
            "TZNAME:CDT",
            "DTSTART:19700308T020000",
            "RRULE:FREQ=YEARLY;BYMONTH=3;BYDAY=2SU",
            "END:DAYLIGHT",
            "BEGIN:STANDARD",
            "TZOFFSETFROM:-0500",
            "TZOFFSETTO:-0600",
            "TZNAME:CST",
            "DTSTART:19701101T020000",
            "RRULE:FREQ=YEARLY;BYMONTH=11;BYDAY=1SU",
            "END:STANDARD",
            "END:VTIMEZONE",
        ]
    return [
        "BEGIN:VTIMEZONE",
        f"TZID:{tz_name}",
        "BEGIN:STANDARD",
        "TZOFFSETFROM:-0600",
        "TZOFFSETTO:-0600",
        "DTSTART:19700101T000000",
        "END:STANDARD",
        "END:VTIMEZONE",
    ]


def export_ics_bytes(
    schedule_df: pd.DataFrame,
    calendar_name: str = "Bellaire Little League Schedule",
    tz_name: str = "America/Chicago",
    config: Optional[SeasonConfig] = None,
) -> bytes:
    """
    Export a schedule DataFrame (full or filtered) to RFC 5545 iCalendar (.ics) bytes.
    Compatible with Google Calendar, Microsoft Outlook, and Apple Calendar (iCal).
    """
    div_map = {d.code: d for d in config.divisions} if config else {}
    active_prac_durs = (getattr(schedule_df, "attrs", {}) or {}).get("active_practice_durations") or {}
    dtstamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")

    lines: list[str] = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//Bellaire Little League//BLL Scheduler//EN",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        f"X-WR-CALNAME:{_ics_escape(calendar_name)}",
        f"X-WR-TIMEZONE:{_ics_escape(tz_name)}",
    ]
    lines.extend(_vtimezone_block(tz_name))

    if schedule_df is not None and not schedule_df.empty:
        for _, row in schedule_df.iterrows():
            ev_type = str(row.get("Type") or "").strip()
            if ev_type not in ("Game", "Practice"):
                continue
            dt = _to_date_val(row.get("Date"))
            if dt is None:
                continue
            time_str = str(row.get("Time") or "").strip()
            try:
                start_min = time_to_minutes(time_str)
            except Exception:
                start_min = 17 * 60

            league = str(row.get("League") or "").strip()
            field = str(row.get("Field") or "").strip()
            home = str(row.get("Home") or "").strip()
            away = str(row.get("Away") or "").strip()

            div = div_map.get(league)
            if ev_type == "Game":
                dur_min = int(div.game_duration_min) if div else 90
                summary = f"[{league}] {home} vs {away} (Game)" if away else f"[{league}] {home} (Game)"
                desc = f"Division: {league}\nType: Game\nHome: {home}\nAway: {away}\nField: {field}"
            else:
                dur_min = int(active_prac_durs.get(league, div.practice_duration_min if div else 90))
                summary = f"[{league}] {home} & {away} Practice" if away else f"[{league}] {home} Practice"
                desc = f"Division: {league}\nType: Practice\nTeams: {home}" + (f", {away}" if away else "") + f"\nField: {field}"

            start_dt = datetime(dt.year, dt.month, dt.day) + timedelta(minutes=start_min)
            end_dt = start_dt + timedelta(minutes=dur_min)
            uid_seed = f"{dt.isoformat()}|{time_str}|{field}|{league}|{ev_type}|{home}|{away}"
            uid = hashlib.sha1(uid_seed.encode("utf-8")).hexdigest()[:20] + "@bll-scheduler.bellairell.org"

            lines.extend(
                [
                    "BEGIN:VEVENT",
                    f"UID:{uid}",
                    f"DTSTAMP:{dtstamp}",
                    f"DTSTART;TZID={tz_name}:{start_dt.strftime('%Y%m%dT%H%M%S')}",
                    f"DTEND;TZID={tz_name}:{end_dt.strftime('%Y%m%dT%H%M%S')}",
                    f"SUMMARY:{_ics_escape(summary)}",
                    f"LOCATION:{_ics_escape(field)}",
                    f"DESCRIPTION:{_ics_escape(desc)}",
                    "END:VEVENT",
                ]
            )

    lines.append("END:VCALENDAR")
    folded = [_ics_fold(l) for l in lines]
    return ("\r\n".join(folded) + "\r\n").encode("utf-8")


def build_ics_filename(
    season_label: str,
    sel_divs: Sequence[str],
    all_divs: Sequence[str],
    sel_team: str = "All Teams",
    sel_types: Sequence[str] = (),
    sel_weeks: Sequence[str] = (),
    all_weeks: Sequence[str] = (),
) -> str:
    """Build a descriptive .ics filename reflecting the active Schedule Explorer filters."""
    def _clean(s: str) -> str:
        return re.sub(r"[^A-Za-z0-9_-]+", "_", str(s or "").strip()).strip("_")

    parts = ["BLL"]
    if sel_team and sel_team != "All Teams":
        parts.append(_clean(sel_team))
    elif sel_divs and len(sel_divs) < len(all_divs):
        parts.append("_".join(_clean(d) for d in sel_divs[:2]))
    else:
        parts.append(_clean(season_label or "Schedule"))

    if sel_weeks and len(sel_weeks) < len(all_weeks):
        if len(sel_weeks) == 1:
            parts.append(_clean(sel_weeks[0].split(" ")[0] + sel_weeks[0].split(" ")[1] if len(sel_weeks[0].split(" ")) >= 2 else sel_weeks[0]))
        else:
            parts.append(f"{len(sel_weeks)}Weeks")

    types_set = set(sel_types or [])
    if types_set == {"Game"}:
        parts.append("Games")
    elif types_set == {"Practice"}:
        parts.append("Practices")

    return "_".join(p for p in parts if p) + ".ics"


def export_schedule_excel(
    schedule_df: pd.DataFrame,
    config: SeasonConfig,
    rules_report: Optional[pd.DataFrame] = None,
) -> bytes:
    """
    Export a formatted multi-sheet Excel workbook:
      - Master Schedule
      - Rules Report
      - By Team
      - One tab per Division
    """
    if rules_report is None:
        rules_report = build_rules_report(schedule_df, config)

    wb = openpyxl.Workbook()
    hex_color = (config.primary_color or "#ED2D3A").lstrip("#")
    if len(hex_color) != 6:
        hex_color = "ED2D3A"
    header_fill = PatternFill(start_color=hex_color, end_color=hex_color, fill_type="solid")
    header_font = Font(bold=True, color="FFFFFF")

    def _write_df(ws, df: pd.DataFrame):
        ws.append(list(df.columns))
        for cell in ws[1]:
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = Alignment(horizontal="left", vertical="center")
        for _, row in df.iterrows():
            vals = []
            for v in row:
                if hasattr(v, "isoformat"):
                    vals.append(v.isoformat())
                elif pd.isna(v):
                    vals.append("")
                else:
                    vals.append(v)
            ws.append(vals)
        ws.freeze_panes = "A2"
        for col in ws.columns:
            max_len = 0
            col_letter = col[0].column_letter
            for cell in col:
                max_len = max(max_len, len(str(cell.value or "")))
            ws.column_dimensions[col_letter].width = min(max(max_len + 3, 11), 42)

    ws_master = wb.active
    ws_master.title = "Master Schedule"
    _write_df(ws_master, schedule_df)

    ws_rules = wb.create_sheet("Rules Report")
    _write_df(ws_rules, rules_report)

    active = schedule_df[schedule_df["Type"].isin(["Game", "Practice"])].copy()
    team_rows = []
    for _, r in active.iterrows():
        if r["Home"]:
            team_rows.append({
                "Division": r["League"],
                "Team": r["Home"],
                "Date": r["Date"],
                "Day": r["Day"],
                "Time": r["Time"],
                "Field": r["Field"],
                "Type": r["Type"],
                "Role": "Home" if r["Type"] == "Game" else "Practice",
                "Opponent / Partner": r["Away"],
            })
        if r["Away"]:
            team_rows.append({
                "Division": r["League"],
                "Team": r["Away"],
                "Date": r["Date"],
                "Day": r["Day"],
                "Time": r["Time"],
                "Field": r["Field"],
                "Type": r["Type"],
                "Role": "Away" if r["Type"] == "Game" else "Practice",
                "Opponent / Partner": r["Home"],
            })
    by_team_df = pd.DataFrame(team_rows)
    if not by_team_df.empty:
        by_team_df = by_team_df.sort_values(["Division", "Team", "Date", "Time"]).reset_index(drop=True)
    ws_team = wb.create_sheet("By Team")
    _write_df(ws_team, by_team_df)

    for div in config.divisions:
        sub = active[active["League"] == div.code].reset_index(drop=True)
        tab_name = f"Div {div.code}"[:31]
        ws_div = wb.create_sheet(tab_name)
        _write_df(ws_div, sub)

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
