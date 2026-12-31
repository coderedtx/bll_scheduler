"""Report uploaded configuration fields that the loader does not map. Read-only."""
from __future__ import annotations

import io
from datetime import date, datetime
from typing import Any, Dict, List

from . import config as c
from .soft_flex import SOFT_FLEX_SHEET, classify_rule


def _blank(v: Any) -> bool:
    return v is None or str(v).strip().lower() in {"", "nan", "none"}


def _fmt(v: Any) -> str:
    if isinstance(v, datetime):
        v = v.date()
    if isinstance(v, date):
        return f"{v.month}/{v.day}/{v.year}"
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v).strip()


# Informational fields in the overview templates that no loader maps into SeasonConfig.
_IGNORED = (
    ("season type", "Season Type"),
    ("playoffs start", "Playoffs Start"),
    ("playoff start", "Playoffs Start"),
    ("calendar year", "Calendar Year"),
    ("practice-only period start", "Practice-Only Period Start"),
    ("season end date", "Season End Date"),
    ("11th wheel", "11th Wheel practice"),
    ("11th-wheel", "11th Wheel practice"),
)

_STRUCTURED_OVERVIEW = {
    "league name", "season label", "practice start", "practice-only end", "games start",
    "last game", "last practice", "spring break start", "spring break end",
    "primary color", "logo path", "max events per week", "max_events_per_team_per_week",
}

_TABLES = {
    "Divisions": (
        "Code", "Name", "Target Games", "Target In-Season Practices", "Allowed Days",
        "Game Fields", "Overflow Game Fields", "Practice Fields", "Overflow Practice Fields",
        "Weekday Game Times", "Weekend Game Times", "Practice Times", "Game Duration (min)",
        "Practice Duration (min)", "Flex Practice Duration (min)", "Early Times", "Late Times",
        "Allow Solo Practices", "Max Consecutive Practices", "Practice Start Override",
        "Practice-Only End Override", "Games Start Override", "Last Game Override",
        "Last Practice Override", c.MAX_TOUCHES_COLUMN, "max_touches_per_week",
    ),
    "Teams": ("Division", "Team Name"),
    "Blackouts": ("Date", "Description", "Kind", "Divisions"),
    "Holidays": ("Active", "Holiday / Event", "Category", "Start Date", "End Date", "Scope", "Divisions"),
    "Coach Conflicts": ("Coach Name", "Teams"),
}


def _ignored_name(label: str):
    low = label.strip().lower()
    for pattern, name in _IGNORED:
        if low.startswith(pattern) or (pattern.startswith("11th") and pattern in low):
            return name
    return None


def _legacy_mapped(label: str) -> bool:
    low = label.strip().lower()
    patterns = (
        "season label", "practice start", "first practice", "start of practice",
        "practice-only period end", "practice-only end", "practice only end", "preseason end",
        "end of practice-only", "regular games start", "games start", "first game", "opening day",
        "regular season start", "last regular-season game", "last regular season game", "last game",
        "regular season end", "end of games", "last practice", "practice end", "end of practices",
        "spring break start", "spring break end",
    )
    return low in {"season", "max events per week", "max_events_per_team_per_week"} or any(p in low for p in patterns)


def upload_warnings(data: bytes, filename: str) -> List[str]:
    """Return human-readable warnings for fields in an uploaded file that were not mapped."""
    import openpyxl

    if filename.lower().endswith(".csv"):
        sheets: Dict[str, list] = {
            str(name): [tuple(r) for r in rows]
            for name, rows in c.parse_config_csv_sections(data).items()
        }
    else:
        wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        try:
            sheets = {ws.title: list(ws.iter_rows(values_only=True)) for ws in wb.worksheets}
        finally:
            wb.close()

    warnings: List[str] = []
    ignored: Dict[str, List[tuple]] = {}

    def add(msg: str):
        if msg not in warnings:
            warnings.append(msg)

    def note_ignored(sheet: str, label: str, value: Any) -> bool:
        name = _ignored_name(label)
        if not name:
            return False
        if not _blank(value):
            ignored.setdefault(name, []).append((sheet, _fmt(value)))
        return True

    structured = {"Season Overview", "Divisions", "Teams"}.issubset(sheets)
    common = {
        c.FIELDS_RULES_SHEET, c.SCRIMMAGE_SHEET, *c.LEGACY_SCRIMMAGE_SHEET_NAMES,
        c.DATE_WINDOW_RULES_SHEET, "Instructions",
    }

    def nonempty(rows):
        return any(not _blank(v) for r in rows for v in r)

    overview = None
    if structured:
        overview = "Season Overview"
        for row in sheets[overview][1:]:
            if not row or _blank(row[0]):
                continue
            label = str(row[0]).strip()
            value = row[1] if len(row) > 1 else None
            if note_ignored(overview, label, value):
                continue
            if label.lower() not in _STRUCTURED_OVERVIEW and not _blank(value):
                add(f"{overview}: unrecognized field '{label}' ({_fmt(value)}).")

        for sheet, headers in _TABLES.items():
            rows = sheets.get(sheet) or []
            if not rows:
                continue
            known = {h.strip().lower() for h in headers}
            for idx, h in enumerate(rows[0]):
                if sheet == "Teams" and idx < 2:
                    continue
                if not _blank(h) and str(h).strip().lower() not in known:
                    if any(idx < len(r) and not _blank(r[idx]) for r in rows[1:]):
                        add(f"{sheet}: unrecognized column '{str(h).strip()}'.")

        from .config import FlexConfig
        flex_keys = set(FlexConfig.__dataclass_fields__)
        for row in (sheets.get("Flex Rules") or [])[1:]:
            if row and not _blank(row[0]) and str(row[0]).strip() not in flex_keys:
                add(f"Flex Rules: unrecognized rule '{str(row[0]).strip()}'.")

        if sheets.get("Holidays") and any(
            r and any(not _blank(v) for v in r) for r in sheets["Holidays"][1:]
        ):
            # Spring-break overview fields are superseded by the Holidays sheet.
            for row in sheets[overview][1:]:
                if row and len(row) > 1 and str(row[0]).strip().lower() in {"spring break start", "spring break end"} and not _blank(row[1]):
                    if not any(
                        "spring break" in " ".join(str(v or "") for v in h).lower()
                        for h in sheets["Holidays"][1:]
                    ):
                        add(f"{overview}: '{str(row[0]).strip()}' was not mapped because the Holidays sheet takes precedence.")

        known_sheets = common | set(_TABLES) | {"Season Overview", "Flex Rules"}
        for sheet, rows in sheets.items():
            if sheet not in known_sheets and sheet.strip().lower() != SOFT_FLEX_SHEET.lower() and nonempty(rows):
                add(f"Unrecognized sheet '{sheet}' was ignored.")
    else:
        overview = next((s for s in sheets if "overview" in s.lower() and "master" in s.lower()), None)
        if overview is None:
            overview = next((s for s in sheets if "overview" in s.lower()), None)

        def scan_overview(sheet: str, rows: list):
            collected: Dict[str, Any] = {}
            for row in rows:
                if not row:
                    continue
                low = ["" if _blank(v) else str(v).strip().lower() for v in row]
                # Remaining overview sections are tables; handle the 11th-wheel setting separately.
                if "code" in low or any("blackout" in v and "date" in v for v in low):
                    break
                if _blank(row[0]) or len(row) < 2:
                    continue
                label = str(row[0]).strip()
                value = row[1]
                collected[label.lower()] = value
                if _ignored_name(label):
                    note_ignored(sheet, label, value)
                    continue
                if _blank(value):
                    continue
                if not _legacy_mapped(label):
                    add(f"{sheet}: unrecognized field '{label}' ({_fmt(value)}).")
            for row in rows:
                if row and not _blank(row[0]) and ("11th wheel" in str(row[0]).lower() or "11th-wheel" in str(row[0]).lower()):
                    values = [v for v in row[1:] if not _blank(v)]
                    if values:
                        note_ignored(sheet, str(row[0]), values[0])
            return collected

        master: Dict[str, Any] = {}
        if overview:
            master = scan_overview(overview, sheets[overview])

        known_sheets = common | {overview}
        for sheet, rows in sheets.items():
            if sheet in known_sheets or "instruction" in sheet.lower() or "team" in sheet.lower():
                continue
            if sheet.strip().lower() == SOFT_FLEX_SHEET.lower():
                continue
            code = c._normalize_legacy_league_code(sheet)
            if code and code in c._BLL_LEGACY_DIVISION_DEFAULTS:
                # Override layouts separate target and touch fields with blank sections;
                # only compare labeled values, skipping explanatory rows.
                for row in rows:
                    if not row or len(row) < 2 or _blank(row[0]):
                        continue
                    label = str(row[0]).strip()
                    low = label.lower()
                    value = row[1]
                    if _ignored_name(label):
                        if not _blank(value) and not (low in master and _fmt(master[low]) == _fmt(value)):
                            note_ignored(sheet, label, value)
                        elif not _blank(value) and low in master and _ignored_name(label) not in ignored:
                            note_ignored(sheet, label, value)
                        continue
                    if _blank(value):
                        continue
                    if low in {c.MAX_TOUCHES_COLUMN.lower(), "max_touches_per_week"}:
                        continue
                    if "regular season games" in low or ("games" in low and "per team" in low) or "practices after" in low or ("in-season" in low and "practice" in low):
                        continue
                    inherited_only = "season label" in low or low.startswith("spring break")
                    if _legacy_mapped(label) and not inherited_only:
                        continue
                    if low in master and _fmt(master[low]) == _fmt(value):
                        continue
                    add(f"{sheet}: field '{label}' ({_fmt(value)}) was not mapped.")
                continue
            if nonempty(rows):
                add(f"Unrecognized sheet '{sheet}' was ignored.")

    # Soft and Flex Rules: unknown rule labels are skipped by the parser.
    for sheet, rows in sheets.items():
        if sheet.strip().lower() != SOFT_FLEX_SHEET.lower():
            continue
        header = next((
            i for i, r in enumerate(rows)
            if "rule" in [str(v or "").strip().lower() for v in r]
            and any(str(v or "").strip().lower().startswith("priority") for v in r)
        ), None)
        if header is None:
            if nonempty(rows):
                add(f"{sheet}: no rule header was found, so this sheet was ignored.")
            continue
        hs = [str(v or "").strip().lower() for v in rows[header]]
        ri = hs.index("rule")
        bend = next((i for i, h in enumerate(hs) if h.startswith("bend")), None)
        input_cols = [
            i for i, h in enumerate(hs)
            if h and i != ri and not h.startswith(("priority", "notes"))
        ]
        in_bend = False
        for r in rows[header + 1:]:
            if ri >= len(r) or _blank(r[ri]):
                continue
            label = str(r[ri]).strip()
            if label.startswith("*"):
                continue
            if label.lower().startswith("bend order"):
                in_bend = True
                continue
            if in_bend:
                continue
            if classify_rule(label) is None and any(i < len(r) and not _blank(r[i]) for i in input_cols):
                add(f"{sheet}: unrecognized rule '{label}'.")

    out: List[str] = []
    for name, entries in ignored.items():
        first = entries[0][1]
        extras = []
        for sheet, value in entries[1:]:
            if value != first:
                item = f"{sheet}: {value}"
                if item not in extras:
                    extras.append(item)
        text = f"{name} ({first}" + ("; " + "; ".join(extras) if extras else "") + ")"
        out.append(text)
    result = ["Ignored informational fields: " + ", ".join(out) + "."] if out else []
    return result + warnings


def enabled_soft_flex_count(cfg: Any) -> int:
    """Count configured Soft & Flex rows, excluding blank rows, explicit No toggles, and bend-order metadata."""
    count = 0
    for r in cfg.soft_flex_rules or []:
        if r.rule == "bend_order":
            continue
        if r.is_set and r.toggle is not False:
            count += 1
    return count
