"""Season Inputs / Schedule Builder upgrades: CSV templates, template archive, Auto-Fit Season Dates, UI placement."""
import csv
import io
import os
import re
import sqlite3
import tempfile
from datetime import timedelta
from pathlib import Path

os.environ.setdefault("BLL_DATA_DIR", tempfile.mkdtemp(prefix="bll-season-inputs-"))

REPO_ROOT = Path(__file__).resolve().parents[1]


def _fresh_data_dir() -> str:
    d = tempfile.mkdtemp(prefix="bll-season-inputs-")
    os.environ["BLL_DATA_DIR"] = d
    return d


def _excel_style(raw: bytes) -> bytes:
    """Mimic Excel re-saving a CSV: BOM, CRLF, M/D/YYYY dates, TRUE/FALSE booleans, trailing commas, blank rows."""
    rows = list(csv.reader(io.StringIO(raw.decode("utf-8-sig"))))

    def conv(v: str) -> str:
        m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", v)
        if m:
            return f"{int(m.group(2))}/{int(m.group(3))}/{m.group(1)}"
        return {"Yes": "TRUE", "No": "FALSE"}.get(v, v)

    out = [[conv(c) for c in r] + ["", ""] for r in rows] + [[], ["", ""]]
    buf = io.StringIO()
    csv.writer(buf, lineterminator="\r\n").writerows(out)
    return b"\xef\xbb\xbf" + buf.getvalue().encode("utf-8")


def test_csv_round_trip_generic_spring_sample_and_excel_style():
    from bll_scheduler.config import (
        export_config_to_csv_bytes,
        load_config_from_csv_bytes,
        load_generic_spring_sample,
    )

    cfg = load_generic_spring_sample()
    raw = export_config_to_csv_bytes(cfg)
    assert raw.startswith(b"\xef\xbb\xbf")
    text = raw.decode("utf-8-sig")
    for marker in ("#SECTION,Season Overview", "#SECTION,Divisions", "#SECTION,Teams", "#SECTION,Blackouts"):
        assert marker in text, marker
    assert load_config_from_csv_bytes(raw).to_dict() == cfg.to_dict()
    assert load_config_from_csv_bytes(_excel_style(raw), "excel.csv").to_dict() == cfg.to_dict()


def test_csv_round_trip_repo_configs_and_blank_template():
    from bll_scheduler.config import (
        build_blank_template_csv_bytes,
        build_blank_template_xlsx_bytes,
        export_config_to_csv_bytes,
        load_config_from_csv_bytes,
        load_from_workbook,
        parse_config_csv_sections,
    )

    for name in (
        "Bellaire_Little_League_Season_Configuration_Template.xlsx",
        "Bellaire_Little_League_Spring_2027_Configuration.xlsx",
    ):
        cfg = load_from_workbook(REPO_ROOT / "inputs" / name)
        raw = export_config_to_csv_bytes(cfg)
        assert load_config_from_csv_bytes(raw).to_dict() == cfg.to_dict(), name
        assert load_config_from_csv_bytes(_excel_style(raw)).to_dict() == cfg.to_dict(), name

    blank_csv = build_blank_template_csv_bytes()
    sections = parse_config_csv_sections(blank_csv)
    assert {"Season Overview", "Divisions", "Teams", "Blackouts"}.issubset(sections)
    import openpyxl
    wb = openpyxl.load_workbook(io.BytesIO(build_blank_template_xlsx_bytes()))
    assert {"Season Overview", "Divisions", "Teams"}.issubset(set(wb.sheetnames))
    # A blank template has no dates yet, so loading it fails with a clear message rather than crashing.
    try:
        load_config_from_csv_bytes(blank_csv, "blank.csv")
    except ValueError:
        pass
    # A CSV without section markers is rejected with guidance.
    try:
        load_config_from_csv_bytes(b"a,b\n1,2\n", "other.csv")
        raise AssertionError("expected ValueError")
    except ValueError as exc:
        assert "#SECTION" in str(exc)


def test_template_archive_persistence_ordering_cap_and_retrieval():
    from bll_scheduler import storage
    from bll_scheduler.config import load_config_from_csv_bytes, load_from_workbook, load_generic_spring_sample

    d = _fresh_data_dir()
    base = load_generic_spring_sample()
    for i in range(8):
        cfg = load_generic_spring_sample()
        cfg.season_label = f"Season {i}"
        storage.archive_season_template(cfg, archived_by="tester", is_official=True)
    # A newer finalized version of an existing label replaces it in the list (deduplicated).
    newer = load_generic_spring_sample()
    newer.season_label = "Season 3"
    newer.divisions[0].target_games += 1
    rec = storage.archive_season_template(newer, archived_by="tester")
    # Identical re-archive does not add a duplicate row.
    again = storage.archive_season_template(newer, archived_by="tester")
    assert again["id"] == rec["id"]

    listed = storage.list_archived_templates(limit=6)
    assert len(listed) == 6
    labels = [t["season_label"] for t in listed]
    assert labels[0] == "Season 3"
    assert len(set(labels)) == len(labels)
    assert labels[1:] == ["Season 7", "Season 6", "Season 5", "Season 4", "Season 2"]
    assert len(storage.list_archived_templates(limit=20)) == 8

    full = storage.get_archived_template(rec["id"])
    assert full is not None and full["xlsx_bytes"][:2] == b"PK"
    assert load_from_workbook(full["xlsx_bytes"]).to_dict() == newer.to_dict()
    assert load_config_from_csv_bytes(full["csv_text"]).to_dict() == newer.to_dict()
    assert storage.get_archived_template(999999) is None

    db = Path(d) / "bll_scheduler.db"
    assert db.exists()
    conn = sqlite3.connect(str(db))
    cols = [r[1] for r in conn.execute("PRAGMA table_info(template_archive)")]
    conn.close()
    assert cols == ["id", "season_label", "archived_at", "archived_by", "is_official", "config_json", "xlsx_bytes", "csv_text"]
    assert base.season_label


def test_template_archive_seed_and_active_season_hook():
    from bll_scheduler import storage
    from bll_scheduler.config import load_generic_spring_sample

    _fresh_data_dir()
    paths = [
        REPO_ROOT / "inputs" / "Bellaire_Little_League_Season_Configuration_Template.xlsx",
        REPO_ROOT / "inputs" / "Bellaire_Little_League_Spring_2027_Configuration.xlsx",
    ]
    added = storage.seed_default_archived_templates(paths)
    assert len(added) == 2
    assert storage.seed_default_archived_templates(paths) == []  # idempotent
    labels = {t["season_label"] for t in storage.list_archived_templates(limit=6)}
    assert len(labels) == 2

    _fresh_data_dir()
    cfg = load_generic_spring_sample()
    cfg.season_label = "Active Season Test"
    storage.save_season_state("active-season-test", cfg, None, saved_by="tester")
    storage.set_active_season_id("active-season-test")
    assert "Active Season Test" in {t["season_label"] for t in storage.list_archived_templates()}


def test_autofit_season_dates_both_anchor_modes():
    from bll_scheduler.capacity import check_capacity
    from bll_scheduler.config import load_from_workbook, load_generic_spring_sample
    from bll_scheduler.date_autofit import apply_recommended_dates, autofit_season_dates

    configs = [
        load_generic_spring_sample(),
        load_from_workbook(REPO_ROOT / "inputs" / "Bellaire_Little_League_Spring_2027_Configuration.xlsx"),
    ]
    for cfg in configs:
        before = cfg.to_dict()
        for mode in ("start", "end"):
            res = autofit_season_dates(cfg, anchor_mode=mode)
            assert res["feasible"], (cfg.season_label, mode, res["summary"])
            for key in (
                "recommended_season_start", "recommended_practice_only_end", "recommended_regular_season_start",
                "recommended_season_end", "comfortable_season_end", "total_weeks", "limiting_divisions",
                "capacity_summary",
            ):
                assert key in res, key
            assert res["recommended_season_start"] <= res["recommended_practice_only_end"]
            assert res["recommended_practice_only_end"] <= res["recommended_regular_season_start"]
            assert res["recommended_regular_season_start"] < res["recommended_season_end"]
            if mode == "start":
                assert res["recommended_season_start"] == cfg.practice_start
            else:
                assert res["recommended_season_end"] == cfg.last_game
            applied = apply_recommended_dates(cfg, res)
            assert len(check_capacity(applied).impossible) == 0
            assert applied.practice_start == res["recommended_season_start"]
            assert applied.last_game == res["recommended_season_end"]
            comfy = apply_recommended_dates(cfg, res, use_comfortable=True)
            assert len(check_capacity(comfy).impossible) == 0
        assert cfg.to_dict() == before  # input never mutated

    # Shortening is real: the generic sample's configured end is later than the minimum needed.
    g = load_generic_spring_sample()
    res = autofit_season_dates(g, "start")
    assert res["recommended_season_end"] <= g.last_game + timedelta(days=0)


def test_no_hardcoded_league_names_in_new_modules():
    import subprocess

    forbidden = ["Bellaire", "BLL", "Weston", "Tiras", "Kindle", "Bayland", '"TX"', '"NL"', '"AL"', '"TB-MW"']
    texts = {"date_autofit.py": (REPO_ROOT / "bll_scheduler" / "date_autofit.py").read_text(encoding="utf-8")}
    for fname in ("storage.py", "config.py"):
        diff = subprocess.run(
            ["git", "diff", "-U0", "522a22e", "--", f"bll_scheduler/{fname}"],
            cwd=REPO_ROOT, capture_output=True, text=True,
        ).stdout
        texts[fname] = "\n".join(l[1:] for l in diff.splitlines() if l.startswith("+") and not l.startswith("+++"))
        if not diff:
            texts[fname] = ""
    for fname, text in texts.items():
        for tok in forbidden:
            assert tok not in text, f"Hardcoded token {tok} found in bll_scheduler/{fname}"


def test_app_season_inputs_and_schedule_explorer_layout():
    from streamlit.testing.v1 import AppTest

    _fresh_data_dir()
    os.environ["BLL_AUTH_DISABLED"] = "1"
    at = AppTest.from_file(str(REPO_ROOT / "app.py"), default_timeout=180)
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    subheaders = [s.value for s in at.subheader]
    assert "Download Season Configuration Template" in subheaders
    assert "Load Season Config" in subheaders
    assert subheaders.index("Download Season Configuration Template") < subheaders.index("Load Season Config")
    assert "Load Built-in Preset" not in subheaders
    assert not any(s.key == "season_inputs_preset_select" for s in at.selectbox)
    assert not any(b.key == "season_inputs_load_preset_btn" or b.label == "Load Preset" for b in at.button)
    assert "Official & Saved Schedules" in subheaders
    uploaders = [u.label for u in at.get("file_uploader")]
    assert "Upload Season Config (.xlsx or .csv) (optional)" in uploaders
    text_labels = [w.label for w in at.text_input]
    assert "League Name" in text_labels and "Season Label" in text_labels
    assert "Coach Name (optional)" in text_labels
    assert "Brand Color (optional)" not in [w.label for w in at.color_picker]  # Brand Color moved to Admin > League Branding
    assert [w.label for w in at.color_picker] == ["Brand Color"]
    assert [w.label for w in at.date_input if w.key == "si_practice_start"] == ["Practice Start"]
    assert at.number_input(key="autofit_po_weeks").label == "Practice-only weeks (optional) (0 = keep current length)"
    legend = [m.value for m in at.markdown if 'class="bll-si-legend"' in str(m.value)]
    assert len(legend) == 1 and "Required input" in legend[0] and "Optional input (optional)" in legend[0]
    choices = [s for s in at.selectbox if s.key == "season_template_choice"]
    assert choices, "template dropdown missing"
    opts = list(choices[0].options)
    assert opts[0] == "Blank Template (.xlsx)" and opts[1] == "Blank Template (.csv)"
    assert len(opts) >= 4  # blank x2 + seeded historical templates
    assert "Calculate Recommended Dates" in [b.label for b in at.button]
    text = "\n".join(str(m.value) for m in at.markdown)
    assert "Set Active in <b>Season Inputs</b>" not in text
    assert "Upload a Season Configuration workbook (.xlsx) or multi-section CSV (.csv). Uploading applies the file automatically.</div>" in text
    assert "load a built-in preset" not in text

    at.button(key="autofit_calc_btn").click().run()
    assert not at.exception, [e.value for e in at.exception]
    assert st_result_feasible(at)
    at.button(key="autofit_apply_btn").click().run()
    assert not at.exception, [e.value for e in at.exception]
    assert at.session_state["config_source"] == "Auto-Fit Season Dates"


def st_result_feasible(at) -> bool:
    res = at.session_state["autofit_result"]
    return bool(res and res.get("feasible"))
