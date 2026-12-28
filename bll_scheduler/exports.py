"""
CSV, formatted multi-sheet Excel, and RFC 5545 iCalendar (.ics) exports for generated schedules.
"""

from __future__ import annotations

import hashlib
import json
import io
import re
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Sequence

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
import pandas as pd

from .config import SeasonConfig, format_time_str, parse_optional_date, time_to_minutes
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
            if ev_type not in ("Game", "Practice", "Scrimmage", "Exhibition"):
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
            event_name = str(row.get("Event") or "").strip()
            if event_name.lower() == "nan":
                event_name = ""
            cts_raw = str(row.get("Counts Toward Standings") or "").strip()
            if cts_raw.lower() == "nan":
                cts_raw = ""
            is_non_standing = (ev_type in ("Scrimmage", "Exhibition")) or (ev_type == "Game" and cts_raw.lower() in ("no", "false", "0"))

            div = div_map.get(league)
            if ev_type in ("Game", "Scrimmage", "Exhibition"):
                dur_min = int(div.game_duration_min) if div else 90
                lbl = f"{event_name} - {ev_type}" if event_name and event_name.lower() != ev_type.lower() else ev_type
                if is_non_standing:
                    lbl += " [Non-Standing]"
                summary = f"[{league}] {home} vs {away} ({lbl})" if away else f"[{league}] {home} ({lbl})"
                desc_parts = [f"Division: {league}", f"Type: {ev_type}"]
                if event_name:
                    desc_parts.append(f"Event: {event_name}")
                if is_non_standing:
                    desc_parts.append("Standings: Non-Standing (does not count toward official standings)")
                desc_parts.extend([f"Home: {home}", f"Away: {away}", f"Field: {field}"])
                desc = "\n".join(desc_parts)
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

    active = schedule_df[schedule_df["Type"].isin(["Game", "Practice", "Scrimmage", "Exhibition"])].copy()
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
                "Role": "Home" if r["Type"] in ("Game", "Scrimmage", "Exhibition") else "Practice",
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
                "Role": "Away" if r["Type"] in ("Game", "Scrimmage", "Exhibition") else "Practice",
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

def _minutes_to_time_str(total_min: int) -> str:
    """Format minutes since midnight as '5:30pm' / '9:00am' / '12:00pm'."""
    h24 = (int(total_min) // 60) % 24
    m = int(total_min) % 60
    suffix = "am" if h24 < 12 else "pm"
    h12 = h24 % 12
    if h12 == 0:
        h12 = 12
    return f"{h12}:{m:02d}{suffix}"


def build_csv_filename(
    filters_or_season: Any = "Schedule",
    sel_divs: Sequence[str] = (),
    all_divs: Sequence[str] = (),
    sel_team: str = "All Teams",
    sel_types: Sequence[str] = (),
    sel_weeks: Sequence[str] = (),
    all_weeks: Sequence[str] = (),
    sel_fields: Sequence[str] = (),
    all_fields: Sequence[str] = (),
) -> str:
    """
    Build a descriptive .csv filename mirroring build_ics_filename.

    Accepts either a single filters_dict (e.g. {"season_label": ..., "sel_team": ...,
    "sel_divs": ..., "all_divs": ..., "sel_types": ..., "sel_weeks": ..., "all_weeks": ...,
    "sel_fields": ..., "all_fields": ...}) or keyword arguments matching build_ics_filename.
    """
    if isinstance(filters_or_season, dict):
        f = filters_or_season
        season_label = str(f.get("season_label") or "Schedule")
        sel_divs = f.get("sel_divs", f.get("divisions", ())) or ()
        all_divs = f.get("all_divs", ()) or ()
        sel_team = str(f.get("sel_team", f.get("team", "All Teams")) or "All Teams")
        sel_types = f.get("sel_types", f.get("types", ())) or ()
        sel_weeks = f.get("sel_weeks", f.get("weeks", ())) or ()
        all_weeks = f.get("all_weeks", ()) or ()
        sel_fields = f.get("sel_fields", f.get("fields", ())) or ()
        all_fields = f.get("all_fields", ()) or ()
    else:
        season_label = str(filters_or_season or "Schedule")

    def _clean(s: str) -> str:
        return re.sub(r"[^A-Za-z0-9_-]+", "_", str(s or "").strip()).strip("_")

    parts = ["BLL"]
    is_filtered = False
    if sel_team and sel_team != "All Teams":
        parts.append(_clean(sel_team))
        is_filtered = True
    elif sel_divs and all_divs and len(sel_divs) < len(all_divs):
        parts.append("_".join(_clean(d) for d in sel_divs[:2]))
        is_filtered = True
    elif sel_divs and not all_divs:
        parts.append("_".join(_clean(d) for d in sel_divs[:2]))
        is_filtered = True
    else:
        parts.append(_clean(season_label or "Schedule"))

    if sel_fields and all_fields and len(sel_fields) < len(all_fields):
        if len(sel_fields) <= 2:
            parts.append("_".join(_clean(fl) for fl in sel_fields))
        else:
            parts.append(f"{len(sel_fields)}Fields")
        is_filtered = True

    if sel_weeks and ((all_weeks and len(sel_weeks) < len(all_weeks)) or (not all_weeks and len(sel_weeks) >= 1)):
        if len(sel_weeks) == 1:
            wparts = str(sel_weeks[0]).split()
            parts.append(_clean(wparts[0] + wparts[1] if len(wparts) >= 2 else sel_weeks[0]))
        else:
            parts.append(f"{len(sel_weeks)}Weeks")
        is_filtered = True

    types_set = set(sel_types or [])
    if types_set == {"Game"}:
        parts.append("Games")
        is_filtered = True
    elif types_set == {"Practice"}:
        parts.append("Practices")
        is_filtered = True

    if not is_filtered and parts == ["BLL", "Schedule"]:
        parts.append("Filtered")

    return "_".join(p for p in parts if p) + ".csv"


def build_daily_field_sheet_df(
    schedule_df: pd.DataFrame,
    config: SeasonConfig,
    dates: Optional[Sequence[date]] = None,
    fields: Optional[Sequence[str]] = None,
    event_types: Optional[Sequence[str]] = None,
) -> pd.DataFrame:
    """
    Build a chronological Daily Field Sheet DataFrame for umpires, field crews,
    and park coordinators, including exact End time and Gap to Next (min).
    """
    cols = [
        "Date",
        "Day",
        "Field",
        "Start",
        "End",
        "Duration (min)",
        "Gap to Next (min)",
        "Tight Turnaround",
        "Event Type",
        "Division",
        "Home / Away (or Teams)",
        "Notes / Umpire",
    ]
    if schedule_df is None or schedule_df.empty:
        return pd.DataFrame(columns=cols)

    allowed_types = list(event_types) if event_types else ["Game", "Practice"]
    work = schedule_df[schedule_df["Type"].isin(allowed_types)].copy()
    if work.empty:
        return pd.DataFrame(columns=cols)

    work["_date"] = work["Date"].map(parse_optional_date)
    work = work[work["_date"].notna()].copy()
    if dates is not None:
        date_set = {parse_optional_date(d) for d in dates}
        date_set.discard(None)
        work = work[work["_date"].isin(date_set)]
    if fields is not None:
        field_set = set(fields)
        work = work[work["Field"].isin(field_set)]
    if work.empty:
        return pd.DataFrame(columns=cols)

    div_map = config.division_map()
    attrs = getattr(schedule_df, "attrs", {}) or {}
    active_prac_durs: Dict[str, int] = attrs.get("active_practice_durations") or {}

    work["_start_min"] = work["Time"].map(lambda t: time_to_minutes(format_time_str(t)))
    work = work.sort_values(["_date", "Field", "_start_min", "League"]).reset_index(drop=True)

    rows: List[Dict[str, Any]] = []
    for (dt, fld), grp in work.groupby(["_date", "Field"], sort=True):
        grp_list = grp.to_dict("records")
        enriched = []
        for r in grp_list:
            code = str(r.get("League", "") or "").strip()
            ev_type = str(r.get("Type", "") or "").strip()
            div = div_map.get(code)
            if ev_type == "Game":
                dur = int(div.game_duration_min) if div else 90
            else:
                dur = int(active_prac_durs.get(code, div.practice_duration_min if div else 90))
            st_m = int(r["_start_min"])
            end_m = st_m + dur
            home = str(r.get("Home", "") or "").strip()
            away = str(r.get("Away", "") or "").strip()
            if ev_type == "Game":
                matchup = f"{home} (H) vs {away} (A)" if away else home
            else:
                matchup = f"{home} & {away}" if away else home
            enriched.append({
                "date": dt,
                "day": dt.strftime("%a"),
                "field": str(fld),
                "start_min": st_m,
                "end_min": end_m,
                "start_str": _minutes_to_time_str(st_m),
                "end_str": _minutes_to_time_str(end_m),
                "duration": dur,
                "event_type": ev_type,
                "division": code,
                "teams": matchup,
            })

        for idx, item in enumerate(enriched):
            if idx + 1 < len(enriched):
                gap: Optional[int] = int(enriched[idx + 1]["start_min"] - item["end_min"])
            else:
                gap = None
            tight = bool(gap is not None and gap < 15)
            rows.append({
                "Date": item["date"].isoformat(),
                "Day": item["day"],
                "Field": item["field"],
                "Start": item["start_str"],
                "End": item["end_str"],
                "Duration (min)": item["duration"],
                "Gap to Next (min)": gap,
                "Tight Turnaround": tight,
                "Event Type": item["event_type"],
                "Division": item["division"],
                "Home / Away (or Teams)": item["teams"],
                "Notes / Umpire": "",
            })

    return pd.DataFrame(rows, columns=cols)


def export_daily_sheets_html(
    sheet_df: pd.DataFrame,
    config: SeasonConfig,
    title: Optional[str] = None,
) -> bytes:
    """
    Generate a clean, Bellaire-branded print-ready HTML document for Daily Field
    Sheets with @media print page breaks per field.
    """
    import html as _html

    brand = (config.primary_color or "#ED2D3A").strip()
    if not re.match(r"^#[0-9A-Fa-f]{6}$", brand):
        brand = "#ED2D3A"
    doc_title = title or f"{config.league_name} — {config.season_label} Daily Field Sheets"

    sections: List[str] = []
    if sheet_df is None or sheet_df.empty:
        sections.append("<p>No scheduled events match the selected filters.</p>")
    else:
        for (dt_str, fld), grp in sheet_df.groupby(["Date", "Field"], sort=True):
            day_label = str(grp["Day"].iloc[0]) if "Day" in grp.columns and len(grp) > 0 else ""
            tr_rows: List[str] = []
            for _, r in grp.iterrows():
                gap_val = r.get("Gap to Next (min)")
                tight = bool(r.get("Tight Turnaround", False))
                if gap_val is None or pd.isna(gap_val):
                    gap_html = '<span class="muted">—</span>'
                else:
                    gap_int = int(gap_val)
                    if tight:
                        gap_html = f'<span class="tight-badge">{gap_int} min (Tight)</span>'
                    else:
                        gap_html = f"{gap_int} min"
                tr_cls = ' class="tight-row"' if tight else ""
                tr_rows.append(
                    f"<tr{tr_cls}>"
                    f"<td>{_html.escape(str(r.get('Start', '')))}</td>"
                    f"<td>{_html.escape(str(r.get('End', '')))}</td>"
                    f"<td class='num'>{int(r.get('Duration (min)', 0))}</td>"
                    f"<td>{gap_html}</td>"
                    f"<td>{_html.escape(str(r.get('Event Type', '')))}</td>"
                    f"<td><b>{_html.escape(str(r.get('Division', '')))}</b></td>"
                    f"<td>{_html.escape(str(r.get('Home / Away (or Teams)', '')))}</td>"
                    f"<td class='notes-cell'>{_html.escape(str(r.get('Notes / Umpire', '') or ''))}</td>"
                    f"</tr>"
                )
            sections.append(
                f"""
<section class="field-sheet">
  <div class="sheet-header">
    <div>
      <h1>{_html.escape(str(fld))} Field — Daily Sheet</h1>
      <div class="sub">{_html.escape(config.league_name)} · {_html.escape(config.season_label)}</div>
    </div>
    <div class="date-box">
      <div class="date-val">{_html.escape(day_label)}, {_html.escape(str(dt_str))}</div>
      <div class="count-val">{len(grp)} scheduled event(s)</div>
    </div>
  </div>
  <table>
    <thead>
      <tr>
        <th>Start</th>
        <th>End</th>
        <th>Dur (m)</th>
        <th>Gap to Next</th>
        <th>Event Type</th>
        <th>Division</th>
        <th>Home / Away (or Teams)</th>
        <th>Notes / Umpire</th>
      </tr>
    </thead>
    <tbody>
      {"".join(tr_rows)}
    </tbody>
  </table>
</section>"""
            )

    html_doc = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<title>{_html.escape(doc_title)}</title>
<style>
  body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Arial, sans-serif; color: #1f2937; margin: 20px; }}
  .field-sheet {{ margin-bottom: 32px; }}
  .sheet-header {{ display: flex; justify-content: space-between; align-items: flex-end; border-bottom: 3px solid {brand}; padding-bottom: 8px; margin-bottom: 12px; }}
  .sheet-header h1 {{ margin: 0; font-size: 20px; color: {brand}; }}
  .sheet-header .sub {{ font-size: 12px; color: #6b7280; margin-top: 2px; }}
  .date-box {{ text-align: right; }}
  .date-val {{ font-size: 15px; font-weight: 700; }}
  .count-val {{ font-size: 12px; color: #6b7280; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 13px; }}
  th {{ background: {brand}; color: #ffffff; text-align: left; padding: 7px 8px; border: 1px solid {brand}; }}
  td {{ padding: 7px 8px; border: 1px solid #d1d5db; vertical-align: middle; }}
  td.num {{ text-align: center; }}
  td.notes-cell {{ min-width: 150px; }}
  tr.tight-row td {{ background: #fffbeb; }}
  .tight-badge {{ display: inline-block; background: #fef3c7; color: #b45309; border: 1px solid #f59e0b; border-radius: 4px; padding: 1px 6px; font-weight: 600; font-size: 11px; }}
  .muted {{ color: #9ca3af; }}
  @media print {{
    body {{ margin: 0.4in; }}
    .field-sheet {{ page-break-after: always; break-after: page; margin-bottom: 0; }}
    .field-sheet:last-child {{ page-break-after: auto; break-after: auto; }}
  }}
</style>
</head>
<body>
{"".join(sections)}
</body>
</html>
"""
    return html_doc.encode("utf-8")


# ---------------------------------------------------------------------------
# BLL Website JSON export (bellairell.org/schedule/ WordPress `const data=[...]`)
# ---------------------------------------------------------------------------

BLL_WEBSITE_JSON_KEYS = ("type", "division", "home", "away", "team", "date", "time", "venue")


def _cell_str(v: Any) -> str:
    if v is None:
        return ""
    try:
        if pd.isna(v):
            return ""
    except (TypeError, ValueError):
        pass
    return str(v).strip()


def _norm_div_key(s: Any) -> str:
    return re.sub(r"[^a-z0-9]", "", str(s or "").lower())


def bll_website_division_name(league: Any, config: Optional[SeasonConfig] = None) -> str:
    """
    Map a schedule `League` value (division code or name) to the division label used on
    bellairell.org/schedule/. Known BLL divisions use the website's standard names
    (TX League, National League, American League, Rookie Ball, Tee Ball); any other
    division falls back to its configured display name, then the raw League string.
    """
    raw = _cell_str(league)
    div = None
    if config is not None:
        for d in getattr(config, "divisions", []) or []:
            if raw in (_cell_str(d.code), _cell_str(d.name)):
                div = d
                break
    code_key = _norm_div_key(div.code if div is not None else raw)
    name_key = _norm_div_key(div.name if div is not None else raw)
    raw_key = _norm_div_key(raw)
    keys = {code_key, name_key, raw_key}

    if keys & {"tx", "txleague", "texasleague", "texas"}:
        return "TX League"
    if keys & {"nl", "nationalleague", "national"}:
        return "National League"
    if keys & {"al", "americanleague", "american"}:
        return "American League"
    if keys & {"rl", "rookie", "rookieball", "rookieleague"} or code_key.startswith("rl") and code_key[2:].isdigit():
        return "Rookie Ball"
    if (
        keys & {"tb", "tball", "teeball"}
        or code_key.startswith("tb")
        or name_key.startswith("teeball")
        or raw_key.startswith("teeball")
    ):
        return "Tee Ball"
    if div is not None and _cell_str(div.name):
        return _cell_str(div.name)
    return raw


def _website_time_str(t: Any) -> tuple[str, int]:
    """Return ('5:30 PM', minutes) for a schedule time; fall back to the raw string."""
    raw = _cell_str(t)
    try:
        mins = time_to_minutes(raw)
    except Exception:
        return raw, 24 * 60 + 1
    hh, mm = divmod(mins, 60)
    suffix = "AM" if hh < 12 else "PM"
    h12 = hh % 12 or 12
    return f"{h12}:{mm:02d} {suffix}", mins


def _website_date_str(v: Any) -> str:
    d = _to_date_val(v)
    return d.isoformat() if d is not None else _cell_str(v)


def build_bll_website_records(
    schedule_df: Optional[pd.DataFrame],
    config: Optional[SeasonConfig] = None,
) -> List[Dict[str, str]]:
    """
    Build the list of 8-key records matching the `const data=[...]` array embedded in
    bellairell.org/schedule/:
      {"type": "G"|"P", "division", "home", "away", "team", "date": "YYYY-MM-DD",
       "time": "5:30 PM", "venue"}

    - Only Game (-> "G") and Practice (-> "P") rows are exported; Open Time Slots are skipped.
    - Games: home/away populated, team = home.
    - Practices: one "P" record per practicing team (shared practices with both Home and
      Away emit two records), each with home = "" and away = "".
    - Sorted by (date, time, venue, division, team).
    """
    records: List[tuple] = []
    if schedule_df is None or schedule_df.empty:
        return []

    for _, row in schedule_df.iterrows():
        ev_type = _cell_str(row.get("Type"))
        if ev_type not in ("Game", "Practice", "Scrimmage", "Exhibition"):
            continue
        division = bll_website_division_name(row.get("League"), config)
        date_str = _website_date_str(row.get("Date"))
        time_str, mins = _website_time_str(row.get("Time"))
        venue = _cell_str(row.get("Field"))
        home = _cell_str(row.get("Home"))
        away = _cell_str(row.get("Away"))
        event_name = _cell_str(row.get("Event"))
        cts_raw = _cell_str(row.get("Counts Toward Standings")).lower()
        is_non_standing = (ev_type in ("Scrimmage", "Exhibition")) or (ev_type == "Game" and cts_raw in ("no", "false", "0"))

        if ev_type in ("Game", "Scrimmage", "Exhibition"):
            type_code = "G" if ev_type == "Game" else ("S" if ev_type == "Scrimmage" else "E")
            rec = {
                "type": type_code,
                "division": division,
                "home": home,
                "away": away,
                "team": home,
                "date": date_str,
                "time": time_str,
                "venue": venue,
            }
            if event_name:
                rec["event"] = event_name
            if is_non_standing:
                rec["standings"] = "No"
            records.append(((date_str, mins, venue, division, home), rec))
        else:
            teams: List[str] = []
            for t in (home, away):
                if t and t not in teams:
                    teams.append(t)
            for t in teams:
                rec = {
                    "type": "P",
                    "division": division,
                    "home": "",
                    "away": "",
                    "team": t,
                    "date": date_str,
                    "time": time_str,
                    "venue": venue,
                }
                records.append(((date_str, mins, venue, division, t), rec))

    records.sort(key=lambda x: x[0])
    return [rec for _, rec in records]


def export_bll_website_json(
    schedule_df: Optional[pd.DataFrame],
    config: Optional[SeasonConfig] = None,
    indent: int = 2,
) -> str:
    """Return a UTF-8 JSON array string in the bellairell.org/schedule/ website format."""
    return json.dumps(build_bll_website_records(schedule_df, config), indent=indent, ensure_ascii=False)


def build_json_filename(
    filters_dict: Any = None,
    sel_divs: Sequence[str] = (),
    all_divs: Sequence[str] = (),
    sel_team: str = "All Teams",
    sel_types: Sequence[str] = (),
    sel_weeks: Sequence[str] = (),
    all_weeks: Sequence[str] = (),
    sel_fields: Sequence[str] = (),
    all_fields: Sequence[str] = (),
) -> str:
    """
    Build a descriptive BLL Website .json filename mirroring build_csv_filename's filter
    granularity, e.g. "BLL_Website_Schedule.json" (unfiltered) or
    "BLL_Website_AL-3_Games.json" (team AL-3, games only).

    Accepts a filters dict (same keys as build_csv_filename) or keyword arguments.
    """
    if isinstance(filters_dict, dict):
        f = dict(filters_dict)
    else:
        f = {
            "sel_divs": sel_divs,
            "all_divs": all_divs,
            "sel_team": sel_team,
            "sel_types": sel_types,
            "sel_weeks": sel_weeks,
            "all_weeks": all_weeks,
            "sel_fields": sel_fields,
            "all_fields": all_fields,
        }
    # Use a neutral season label so the unfiltered name is always BLL_Website_Schedule.json.
    f["season_label"] = "Schedule"
    stem = build_csv_filename(f)
    if stem.endswith(".csv"):
        stem = stem[: -len(".csv")]
    if stem.endswith("_Filtered"):
        stem = stem[: -len("_Filtered")]
    suffix = stem[len("BLL_"):] if stem.startswith("BLL_") else stem
    return f"BLL_Website_{suffix or 'Schedule'}.json"
