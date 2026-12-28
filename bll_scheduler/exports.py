"""
CSV and formatted multi-sheet Excel exports for generated schedules.
"""

from __future__ import annotations

import io
from typing import Optional

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
import pandas as pd

from .config import SeasonConfig
from .validator import build_rules_report


def export_schedule_csv(schedule_df: pd.DataFrame) -> bytes:
    """Export schedule DataFrame to UTF-8 CSV bytes."""
    return schedule_df.to_csv(index=False).encode("utf-8")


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
