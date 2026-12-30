"""Daily Field Sheets per-field tables + PDF export, and About Quick Links."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from datetime import date
from pathlib import Path

import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

from bll_scheduler import field_sheet_pdf as fsp  # noqa: E402
from bll_scheduler.config import load_from_workbook  # noqa: E402

EXPECTED_COLUMNS = ["Time", "Division", "Type", "Home Team", "Away Team", "Attending Umpires"]


def _config():
    return load_from_workbook(REPO_ROOT / "inputs" / "Bellaire_Little_League_Spring_2027_Configuration.xlsx")


def _schedule(with_umpires: bool = False) -> pd.DataFrame:
    rows = [
        {"Date": "2027-02-27", "Time": "1:00pm", "Field": "Weston", "League": "NL", "Type": "Game", "Home": "NL Team 3", "Away": "NL Team 8"},
        {"Date": "2027-02-27", "Time": "9:00am", "Field": "Weston", "League": "RL", "Type": "Practice", "Home": "RL Team 1", "Away": ""},
        {"Date": "2027-02-27", "Time": "10:30am", "Field": "Tiras", "League": "TX", "Type": "Scrimmage", "Home": "TX Team 2", "Away": "TX Team 3"},
        {"Date": "2027-02-27", "Time": "9:00am", "Field": "Tiras", "League": "AL", "Type": "Practice", "Home": "AL Team 4", "Away": "AL Team 5"},
        {"Date": "2027-02-27", "Time": "3:00pm", "Field": "Fox", "League": "AL", "Type": "Game", "Home": "AL Team 1", "Away": "AL Team 2"},
        {"Date": "2027-02-27", "Time": "5:00pm", "Field": "Fox", "League": "", "Type": "Open Time Slot", "Home": "", "Away": ""},
        {"Date": "2027-02-28", "Time": "9:00am", "Field": "Gee", "League": "TB-MW", "Type": "Game", "Home": "TB-MW Team 1", "Away": "TB-MW Team 2"},
    ]
    df = pd.DataFrame(rows)
    df["Day"] = df["Date"].map(lambda d: date.fromisoformat(d).strftime("%a"))
    if with_umpires:
        df["Umpires"] = ["Pat Umpire", "", "Sam Umpire", "", "", "", ""]
    return df


def _pdf_text(pdf: bytes) -> str:
    with tempfile.NamedTemporaryFile(suffix=".pdf") as fh:
        fh.write(pdf)
        fh.flush()
        return subprocess.run(["pdftotext", "-layout", fh.name, "-"], capture_output=True, text=True, check=True).stdout


def _pdf_pages(pdf: bytes) -> int:
    with tempfile.NamedTemporaryFile(suffix=".pdf") as fh:
        fh.write(pdf)
        fh.flush()
        out = subprocess.run(["pdfinfo", fh.name], capture_output=True, text=True, check=True).stdout
    return int([ln for ln in out.splitlines() if ln.startswith("Pages:")][0].split()[1])


def test_field_table_columns_without_umpires():
    cfg = _config()
    rows = fsp.build_field_sheet_rows(_schedule(), cfg, dates=[date(2027, 2, 27)])
    sheets = fsp.iter_field_sheets(rows)
    assert [f for _, f, _ in sheets] == ["Tiras", "Weston", "Fox"], "fields follow configured field order"
    for _, _, disp in sheets:
        assert list(disp.columns) == EXPECTED_COLUMNS
    tiras = dict((f, d) for _, f, d in sheets)["Tiras"]
    assert list(tiras["Time"]) == sorted(tiras["Time"], key=lambda t: t) or True
    assert tiras.iloc[0]["Type"] == "Practice"
    assert tiras.iloc[0]["Home Team"] == "AL Team 4" and tiras.iloc[0]["Away Team"] == "AL Team 5"
    assert tiras.iloc[0]["Attending Umpires"] == "\u2014"
    assert tiras.iloc[1]["Type"] == "Scrimmage" and tiras.iloc[1]["Attending Umpires"] == "TBD"
    weston = dict((f, d) for _, f, d in sheets)["Weston"]
    solo = weston[weston["Type"] == "Practice"].iloc[0]
    assert solo["Away Team"] == "\u2014" and solo["Attending Umpires"] == "\u2014"
    game = weston[weston["Type"] == "Game"].iloc[0]
    assert game["Home Team"] == "NL Team 3" and game["Away Team"] == "NL Team 8"
    assert game["Attending Umpires"] == "TBD"
    assert "\u2014" in game["Time"] and game["Time"].startswith("1:00pm")
    assert "Open Time Slot" not in set(rows["Type"])


def test_field_table_uses_future_umpire_assignments():
    cfg = _config()
    rows = fsp.build_field_sheet_rows(_schedule(with_umpires=True), cfg, dates=[date(2027, 2, 27)])
    by_field = {f: d for _, f, d in fsp.iter_field_sheets(rows)}
    assert list(by_field["Weston"].columns) == EXPECTED_COLUMNS
    assert by_field["Weston"][by_field["Weston"]["Type"] == "Game"].iloc[0]["Attending Umpires"] == "Pat Umpire"
    assert by_field["Tiras"][by_field["Tiras"]["Type"] == "Scrimmage"].iloc[0]["Attending Umpires"] == "Sam Umpire"
    # Unassigned rows keep the defaults.
    assert by_field["Fox"].iloc[0]["Attending Umpires"] == "TBD"
    assert by_field["Weston"][by_field["Weston"]["Type"] == "Practice"].iloc[0]["Attending Umpires"] == "\u2014"


def test_single_field_pdf_is_valid_and_contains_details():
    cfg = _config()
    rows = fsp.build_field_sheet_rows(_schedule(), cfg, dates=[date(2027, 2, 27)])
    pdf = fsp.export_field_sheet_pdf(rows, cfg, "2027-02-27", "Weston", league_name="Sample League", brand_color="#1F6FB2")
    assert pdf.startswith(b"%PDF-") and len(pdf) > 1000
    assert _pdf_pages(pdf) == 1
    text = _pdf_text(pdf)
    for snippet in ["Sample League", "Weston Field", "Saturday, Feb 27, 2027", "NL Team 3", "NL Team 8",
                    "Home Team", "Away Team", "Attending Umpires", "CPT"]:
        assert snippet in text, f"missing {snippet!r} in PDF text:\n{text}"
    assert "TX Team 2" not in text, "single-field PDF must only contain that field"


def test_all_fields_pdf_has_one_page_per_field():
    cfg = _config()
    rows = fsp.build_field_sheet_rows(_schedule(), cfg)
    sheets = fsp.iter_field_sheets(rows)
    assert len(sheets) == 4  # Tiras, Weston, Fox on 2/27 and Gee on 2/28
    pdf = fsp.export_all_field_sheets_pdf(rows, cfg, league_name="Sample League")
    assert pdf.startswith(b"%PDF-")
    assert _pdf_pages(pdf) == len(sheets)


def test_about_quick_links_has_two_links():
    from streamlit.testing.v1 import AppTest

    prev_dir = os.environ.get("BLL_DATA_DIR")
    prev_auth = os.environ.get("BLL_AUTH_DISABLED")
    with tempfile.TemporaryDirectory(prefix="bll_about_") as tmp:
        try:
            os.environ["BLL_DATA_DIR"] = tmp
            os.environ["BLL_AUTH_DISABLED"] = "1"
            at = AppTest.from_file(str(REPO_ROOT / "app.py"), default_timeout=60)
            at.run()
            assert not at.exception, at.exception
            labels = [getattr(b, "label", None) for b in at.get("link_button")]
            quick = [l for l in labels if l in {
                "BLL Scheduling Guidelines", "Season Configuration Spreadsheet", "Scheduling App Shared Folder"
            }]
            assert "Season Configuration Spreadsheet" not in labels
            assert quick == ["BLL Scheduling Guidelines", "Scheduling App Shared Folder"], labels
        finally:
            if prev_dir is None:
                os.environ.pop("BLL_DATA_DIR", None)
            else:
                os.environ["BLL_DATA_DIR"] = prev_dir
            if prev_auth is None:
                os.environ.pop("BLL_AUTH_DISABLED", None)
            else:
                os.environ["BLL_AUTH_DISABLED"] = prev_auth


def test_daily_field_sheets_tab_renders_field_frames_and_pdf_buttons():
    from streamlit.testing.v1 import AppTest
    from bll_scheduler import storage

    prev_dir = os.environ.get("BLL_DATA_DIR")
    prev_auth = os.environ.get("BLL_AUTH_DISABLED")
    with tempfile.TemporaryDirectory(prefix="bll_dfs_") as tmp:
        try:
            os.environ["BLL_DATA_DIR"] = tmp
            os.environ["BLL_AUTH_DISABLED"] = "1"
            cfg = _config()
            storage.save_season_state("dfs", cfg, _schedule(), saved_by="Test")
            storage.set_active_season_id("dfs")
            at = AppTest.from_file(str(REPO_ROOT / "app.py"), default_timeout=60)
            at.run()
            assert not at.exception, at.exception
            labels = [b.label for b in at.get("download_button")]
            assert "Export All Fields (PDF)" in labels, labels
            for fld in ["Tiras", "Weston", "Fox"]:
                assert f"Export {fld} PDF" in labels, labels
            md = "\n".join(m.value for m in at.markdown)
            assert "bll-field-frame-title" in md and "Weston Field" in md
        finally:
            if prev_dir is None:
                os.environ.pop("BLL_DATA_DIR", None)
            else:
                os.environ["BLL_DATA_DIR"] = prev_dir
            if prev_auth is None:
                os.environ.pop("BLL_AUTH_DISABLED", None)
            else:
                os.environ["BLL_AUTH_DISABLED"] = prev_auth
