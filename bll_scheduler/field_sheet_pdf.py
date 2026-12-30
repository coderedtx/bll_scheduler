"""Daily Field Sheets: per-field display tables and print-ready PDF exports.

League-agnostic. Field names, divisions, and teams all come from the schedule
and season configuration; the league name and brand color come from the saved
League Branding (falling back to the season configuration).

Each field/date sheet shows:
    Time | Division | Type | Home Team | Away Team | Attending Umpires

``Attending Umpires`` reads an optional ``Umpires`` / ``Attending Umpires``
column from the schedule when a future umpire-scheduling feature fills it in.
Until then games and scrimmages show ``TBD`` and practices show ``—``.
"""
from __future__ import annotations

import io
import re
from datetime import date, datetime, timezone
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

import pandas as pd

from .config import SeasonConfig, format_time_str, parse_optional_date, time_to_minutes

FIELD_SHEET_COLUMNS: List[str] = [
    "Time",
    "Division",
    "Type",
    "Home Team",
    "Away Team",
    "Attending Umpires",
]

# Event types that appear on a field's daily sheet (open slots are skipped).
SHEET_EVENT_TYPES: Tuple[str, ...] = ("Game", "Practice", "Scrimmage", "Exhibition", "Special Event")
_TYPE_LABELS = {"Exhibition": "Special Event"}
_UMPIRE_TYPES = {"Game", "Scrimmage", "Exhibition", "Special Event"}
_UMPIRE_COLUMNS = ("Attending Umpires", "Umpires", "Umpire")
DASH = "—"
DEFAULT_BRAND = "#D4202E"


def _clean(value: Any) -> str:
    if value is None:
        return ""
    try:
        if pd.isna(value):
            return ""
    except (TypeError, ValueError):
        pass
    text = str(value).strip()
    return "" if text.lower() in ("nan", "none", "nat") else text


def _minutes_to_label(total_min: int) -> str:
    h24 = (int(total_min) // 60) % 24
    m = int(total_min) % 60
    suffix = "am" if h24 < 12 else "pm"
    h12 = h24 % 12 or 12
    return f"{h12}:{m:02d}{suffix}"


def _start_minutes(value: Any) -> Optional[int]:
    text = _clean(value)
    if not text:
        return None
    try:
        return int(time_to_minutes(format_time_str(text)))
    except Exception:
        return None


def _duration_minutes(row: Dict[str, Any], config: SeasonConfig, active_prac_durs: Dict[str, int]) -> int:
    code = _clean(row.get("League"))
    ev_type = _clean(row.get("Type"))
    div = config.division_map().get(code) if config is not None else None
    if ev_type == "Practice":
        return int(active_prac_durs.get(code, div.practice_duration_min if div else 90))
    return int(div.game_duration_min) if div else 90


def _umpire_column(df: pd.DataFrame) -> Optional[str]:
    lowered = {str(c).strip().lower(): c for c in df.columns}
    for name in _UMPIRE_COLUMNS:
        if name.lower() in lowered:
            return lowered[name.lower()]
    return None


def format_sheet_date(value: Any) -> str:
    """``Saturday, Feb 28, 2027``."""
    d = parse_optional_date(value)
    if d is None:
        return _clean(value)
    return f"{d.strftime('%A, %b')} {d.day}, {d.year}"


def field_sort_key(config: Optional[SeasonConfig]) -> Any:
    """Sort fields in the season's configured field order, then alphabetically."""
    order: Dict[str, int] = {}
    for idx, fr in enumerate(getattr(config, "field_rules", None) or []):
        name = _clean(getattr(fr, "name", fr if isinstance(fr, str) else ""))
        if name and name.lower() not in order:
            order[name.lower()] = idx

    def key(name: Any) -> Tuple[int, str]:
        text = _clean(name)
        return (order.get(text.lower(), len(order) + 1), text.lower())

    return key


def build_field_sheet_rows(
    schedule_df: Optional[pd.DataFrame],
    config: SeasonConfig,
    dates: Optional[Sequence[Any]] = None,
    fields: Optional[Sequence[str]] = None,
    event_types: Optional[Sequence[str]] = None,
) -> pd.DataFrame:
    """One row per scheduled event with the display columns plus Date/Field/gap metadata.

    Returned columns: ``Date`` (ISO), ``Field``, ``_start_min``, ``Gap to Next (min)``,
    ``Tight Turnaround`` and the six ``FIELD_SHEET_COLUMNS``.
    """
    meta_cols = ["Date", "Field", "_start_min", "Gap to Next (min)", "Tight Turnaround"]
    empty = pd.DataFrame(columns=meta_cols + FIELD_SHEET_COLUMNS)
    if schedule_df is None or schedule_df.empty or "Type" not in schedule_df.columns:
        return empty

    allowed = [t for t in (event_types or SHEET_EVENT_TYPES) if t in SHEET_EVENT_TYPES]
    work = schedule_df[schedule_df["Type"].map(_clean).isin(allowed)].copy()
    if work.empty:
        return empty
    work["_date"] = work["Date"].map(parse_optional_date)
    work = work[work["_date"].notna()]
    if dates is not None:
        wanted = {parse_optional_date(d) for d in dates}
        wanted.discard(None)
        work = work[work["_date"].isin(wanted)]
    if fields is not None:
        work = work[work["Field"].map(_clean).isin({_clean(f) for f in fields})]
    work = work[work["Field"].map(_clean) != ""]
    if work.empty:
        return empty

    attrs = getattr(schedule_df, "attrs", {}) or {}
    active_prac_durs: Dict[str, int] = attrs.get("active_practice_durations") or {}
    ump_col = _umpire_column(schedule_df)

    records: List[Dict[str, Any]] = []
    for rec in work.to_dict("records"):
        start = _start_minutes(rec.get("Time"))
        if start is None:
            continue
        ev_type = _clean(rec.get("Type"))
        end = start + _duration_minutes(rec, config, active_prac_durs)
        home = _clean(rec.get("Home"))
        away = _clean(rec.get("Away"))
        assigned = _clean(rec.get(ump_col)) if ump_col else ""
        if assigned:
            umpires = assigned
        elif ev_type in _UMPIRE_TYPES:
            umpires = "TBD"
        else:
            umpires = DASH
        records.append({
            "Date": rec["_date"].isoformat(),
            "Field": _clean(rec.get("Field")),
            "_start_min": start,
            "Time": f"{_minutes_to_label(start)} {DASH} {_minutes_to_label(end)}",
            "Division": _clean(rec.get("League")) or DASH,
            "Type": _TYPE_LABELS.get(ev_type, ev_type),
            "Home Team": home or DASH,
            "Away Team": away or DASH,
            "Attending Umpires": umpires,
        })
    if not records:
        return empty

    out = pd.DataFrame(records)
    fkey = field_sort_key(config)
    out["_frank"] = out["Field"].map(lambda f: fkey(f))
    out = out.sort_values(["Date", "_frank", "_start_min", "Division"], kind="stable").drop(columns=["_frank"])
    out = out.reset_index(drop=True)

    gaps: List[Optional[int]] = []
    for i in range(len(out)):
        if i + 1 < len(out) and out.at[i + 1, "Date"] == out.at[i, "Date"] and out.at[i + 1, "Field"] == out.at[i, "Field"]:
            nxt = out.iloc[i + 1]
            cur_end = _end_minutes(out.at[i, "Time"])
            gaps.append(int(nxt["_start_min"]) - cur_end if cur_end is not None else None)
        else:
            gaps.append(None)
    out["Gap to Next (min)"] = pd.Series(gaps, dtype="object")
    out["Tight Turnaround"] = [bool(g is not None and g < 15) for g in gaps]
    return out[meta_cols + FIELD_SHEET_COLUMNS]


def _end_minutes(time_label: str) -> Optional[int]:
    parts = str(time_label).split(DASH)
    if len(parts) != 2:
        return None
    end = _start_minutes(parts[1].strip())
    start = _start_minutes(parts[0].strip())
    if end is None:
        return None
    if start is not None and end < start:
        end += 24 * 60
    return end


def iter_field_sheets(rows: pd.DataFrame) -> List[Tuple[str, str, pd.DataFrame]]:
    """``[(iso_date, field, display_df)]`` in date then configured-field order."""
    sheets: List[Tuple[str, str, pd.DataFrame]] = []
    if rows is None or rows.empty:
        return sheets
    for (dt, fld), grp in rows.groupby(["Date", "Field"], sort=False):
        sheets.append((str(dt), str(fld), grp[FIELD_SHEET_COLUMNS].reset_index(drop=True)))
    return sheets


def tight_turnaround_notes(grp: pd.DataFrame) -> List[str]:
    notes: List[str] = []
    recs = grp.to_dict("records")
    for i, r in enumerate(recs):
        if bool(r.get("Tight Turnaround")) and i + 1 < len(recs):
            gap = r.get("Gap to Next (min)")
            notes.append(
                f"{int(gap)} min between {r['Time']} and {recs[i + 1]['Time']}"
            )
    return notes


def safe_filename_part(text: Any) -> str:
    slug = re.sub(r"[^A-Za-z0-9]+", "_", _clean(text)).strip("_")
    return slug or "Field"


# ---------------------------------------------------------------------------
# PDF rendering
# ---------------------------------------------------------------------------

def _brand_hex(value: Any) -> str:
    text = _clean(value)
    return text if re.match(r"^#[0-9A-Fa-f]{6}$", text) else DEFAULT_BRAND


def _generated_stamp(generated_at: Optional[datetime] = None) -> str:
    from .audit import format_central_prevailing_time

    when = generated_at or datetime.now(timezone.utc)
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    return format_central_prevailing_time(when.astimezone(timezone.utc).isoformat(), style="short")


def _tint(hex_color: str, amount: float) -> Any:
    from reportlab.lib import colors

    base = colors.HexColor(hex_color)
    return colors.Color(
        base.red + (1 - base.red) * amount,
        base.green + (1 - base.green) * amount,
        base.blue + (1 - base.blue) * amount,
    )


def _draw_field_page(
    c: Any,
    league_name: str,
    season_label: str,
    field_name: str,
    iso_date: str,
    table_df: pd.DataFrame,
    brand: str,
    stamp: str,
    notes: Optional[List[str]] = None,
) -> None:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import letter
    from reportlab.platypus import Table, TableStyle

    page_w, page_h = letter
    margin = 40
    usable = page_w - 2 * margin

    # Brand accent bar across the top.
    c.setFillColor(colors.HexColor(brand))
    c.rect(0, page_h - 16, page_w, 16, stroke=0, fill=1)

    y = page_h - 48
    c.setFillColor(colors.HexColor(brand))
    c.setFont("Helvetica-Bold", 13)
    c.drawString(margin, y, league_name or "")
    if season_label:
        c.setFillColor(colors.HexColor("#555555"))
        c.setFont("Helvetica", 10)
        c.drawRightString(page_w - margin, y, f"{season_label} Daily Field Sheet")
    else:
        c.setFillColor(colors.HexColor("#555555"))
        c.setFont("Helvetica", 10)
        c.drawRightString(page_w - margin, y, "Daily Field Sheet")

    y -= 38
    c.setFillColor(colors.HexColor("#1f1f1f"))
    c.setFont("Helvetica-Bold", 26)
    title = field_name if field_name.lower().endswith("field") else f"{field_name} Field"
    c.drawString(margin, y, title)
    y -= 24
    c.setFont("Helvetica-Bold", 15)
    c.drawString(margin, y, format_sheet_date(iso_date))
    c.setFillColor(colors.HexColor("#555555"))
    c.setFont("Helvetica", 10)
    count = len(table_df)
    c.drawRightString(page_w - margin, y + 2, f"{count} scheduled event{'s' if count != 1 else ''}")

    y -= 12
    c.setStrokeColor(colors.HexColor(brand))
    c.setLineWidth(2)
    c.line(margin, y, page_w - margin, y)

    header = list(FIELD_SHEET_COLUMNS)
    data = [header] + [[_clean(v) for v in row] for row in table_df[header].itertuples(index=False, name=None)]
    if len(data) == 1:
        data.append(["No scheduled events", "", "", "", "", ""])

    # Column widths: Time, Division, Type, Home, Away, Umpires (wide for handwriting).
    fractions = [0.215, 0.105, 0.12, 0.18, 0.18, 0.20]
    col_widths = [usable * f for f in fractions]
    n_rows = len(data) - 1
    avail_h = y - 70
    row_h = max(22, min(34, avail_h / (n_rows + 1)))
    font_size = 11 if row_h >= 26 else 9.5

    tbl = Table(data, colWidths=col_widths, rowHeights=[row_h + 4] + [row_h] * n_rows, repeatRows=1)
    style = [
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(brand)),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, 0), 11),
        ("FONTNAME", (0, 1), (-1, -1), "Helvetica"),
        ("FONTSIZE", (0, 1), (-1, -1), font_size),
        ("TEXTCOLOR", (0, 1), (-1, -1), colors.HexColor("#1f1f1f")),
        ("ALIGN", (0, 0), (-1, -1), "LEFT"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 7),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("GRID", (0, 0), (-1, -1), 0.6, colors.HexColor("#9ca3af")),
        ("BOX", (0, 0), (-1, -1), 1.0, colors.HexColor(brand)),
        ("FONTNAME", (3, 1), (3, -1), "Helvetica-Bold"),
    ]
    for r in range(1, len(data)):
        if r % 2 == 0:
            style.append(("BACKGROUND", (0, r), (-1, r), _tint(brand, 0.93)))
        else:
            style.append(("BACKGROUND", (0, r), (-1, r), colors.white))
    tbl.setStyle(TableStyle(style))

    _, tbl_h = tbl.wrap(usable, avail_h)
    top = y - 14
    # Split across pages if a field has an unusually long day.
    if tbl_h <= top - 56:
        tbl.drawOn(c, margin, top - tbl_h)
        bottom = top - tbl_h
    else:
        pieces = tbl.split(usable, top - 56)
        if not pieces:
            pieces = [tbl]
        first = pieces[0]
        _, h0 = first.wrap(usable, top - 56)
        first.drawOn(c, margin, top - h0)
        bottom = top - h0
        for piece in pieces[1:]:
            _draw_footer(c, league_name, field_name, iso_date, stamp, brand)
            c.showPage()
            c.setFillColor(colors.HexColor(brand))
            c.rect(0, page_h - 16, page_w, 16, stroke=0, fill=1)
            c.setFillColor(colors.HexColor("#1f1f1f"))
            c.setFont("Helvetica-Bold", 14)
            c.drawString(margin, page_h - 46, f"{title} {DASH} {format_sheet_date(iso_date)} (continued)")
            _, hp = piece.wrap(usable, page_h - 120)
            piece.drawOn(c, margin, page_h - 60 - hp)
            bottom = page_h - 60 - hp

    if notes:
        c.setFillColor(colors.HexColor("#6b7280"))
        c.setFont("Helvetica-Oblique", 8.5)
        from reportlab.pdfbase.pdfmetrics import stringWidth
        kept = []
        for n in notes:
            cand = "Tight turnaround: " + "; ".join(kept + [n])
            if stringWidth(cand, "Helvetica-Oblique", 8.5) > usable - 40:
                break
            kept.append(n)
        text = "Tight turnaround: " + "; ".join(kept)
        if len(kept) < len(notes):
            text += f"; +{len(notes) - len(kept)} more"
        c.drawString(margin, bottom - 14, text)

    c.setFillColor(colors.HexColor("#374151"))
    c.setFont("Helvetica", 9)
    c.drawString(margin, 50, "Umpire check-in / notes:")
    c.setStrokeColor(colors.HexColor("#9ca3af"))
    c.setLineWidth(0.6)
    c.line(margin + 112, 49, page_w - margin, 49)

    _draw_footer(c, league_name, field_name, iso_date, stamp, brand)


def _draw_footer(c: Any, league_name: str, field_name: str, iso_date: str, stamp: str, brand: str) -> None:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import letter

    page_w, _ = letter
    margin = 40
    c.setStrokeColor(colors.HexColor(brand))
    c.setLineWidth(1)
    c.line(margin, 36, page_w - margin, 36)
    c.setFillColor(colors.HexColor("#555555"))
    c.setFont("Helvetica", 8.5)
    c.drawString(margin, 24, f"{league_name} {DASH} {field_name} {DASH} {format_sheet_date(iso_date)}")
    c.drawRightString(page_w - margin, 24, f"Generated {stamp}")


def export_field_sheet_pdf(
    rows: pd.DataFrame,
    config: SeasonConfig,
    iso_date: str,
    field_name: str,
    league_name: Optional[str] = None,
    brand_color: Optional[str] = None,
    generated_at: Optional[datetime] = None,
) -> bytes:
    """Print-ready US Letter PDF for one field on one date."""
    return export_all_field_sheets_pdf(
        rows[(rows["Date"] == iso_date) & (rows["Field"] == field_name)] if rows is not None and not rows.empty else rows,
        config,
        league_name=league_name,
        brand_color=brand_color,
        generated_at=generated_at,
        fallback_sheet=(iso_date, field_name),
    )


def export_all_field_sheets_pdf(
    rows: pd.DataFrame,
    config: SeasonConfig,
    league_name: Optional[str] = None,
    brand_color: Optional[str] = None,
    generated_at: Optional[datetime] = None,
    fallback_sheet: Optional[Tuple[str, str]] = None,
) -> bytes:
    """Combined PDF with one page per field per date (in date, then field order)."""
    from reportlab.lib.pagesizes import letter
    from reportlab.pdfgen import canvas

    name = _clean(league_name) or _clean(getattr(config, "league_name", "")) or "League"
    brand = _brand_hex(brand_color or getattr(config, "primary_color", ""))
    season_label = _clean(getattr(config, "season_label", ""))
    stamp = _generated_stamp(generated_at)

    sheets = iter_field_sheets(rows)
    if not sheets and fallback_sheet is not None:
        sheets = [(fallback_sheet[0], fallback_sheet[1], pd.DataFrame(columns=FIELD_SHEET_COLUMNS))]

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=letter)
    c.setTitle(f"{name} Daily Field Sheets")
    c.setAuthor(name)
    if not sheets:
        sheets = [(date.today().isoformat(), "", pd.DataFrame(columns=FIELD_SHEET_COLUMNS))]
    for iso_date, fld, disp in sheets:
        grp = rows[(rows["Date"] == iso_date) & (rows["Field"] == fld)] if rows is not None and not rows.empty else disp
        notes = tight_turnaround_notes(grp) if "Tight Turnaround" in getattr(grp, "columns", []) else []
        _draw_field_page(c, name, season_label, fld, iso_date, disp, brand, stamp, notes)
        c.showPage()
    c.save()
    return buf.getvalue()


def count_pdf_pages(pdf_bytes: bytes) -> int:
    return len(re.findall(rb"/Type\s*/Page[^s]", pdf_bytes))
