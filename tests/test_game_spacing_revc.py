"""
Tests for the Fall 2026 intra-league & inter-league same-field game spacing matrix:
  - DEFAULT_GAME_SPACING_MINUTES completeness (25 ordered pairs) & TB-MW / TB-TTh normalization
  - Storage seeding & persistence of the spacing matrix (game_spacing_rules.json)
  - Validator catching spacing violations and passing valid spacings
  - Guidelines v001 -> v002 -> v003 (RevC) seeding and safe live-disk upgrades
  - Ask the Scheduler answering game spacing / turnaround questions from RevC
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

import pandas as pd

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from bll_scheduler import (
    answer_local,
    get_current_guidelines,
    get_guideline_version,
    list_guideline_versions,
    load_bll_fall_2026_template,
    save_new_guideline_version,
    storage,
)
from bll_scheduler.config import (
    DEFAULT_GAME_SPACING_MINUTES,
    SeasonConfig,
    get_min_game_spacing_minutes,
    normalize_spacing_division_code,
)
from bll_scheduler.guidelines import REVC_DRIVE_DOC_URL, guidelines_dir
from bll_scheduler.validator import build_rules_report, find_game_spacing_violations, verify_schedule_independent

LEAGUES = ["AL", "NL", "TX", "RL", "TB"]


class _TempEnv:
    def __enter__(self) -> Path:
        self._saved = os.environ.get("BLL_DATA_DIR")
        self._tmp = tempfile.TemporaryDirectory(prefix="bll_spacing_test_")
        os.environ["BLL_DATA_DIR"] = self._tmp.name
        return Path(self._tmp.name)

    def __exit__(self, *_exc) -> None:
        self._tmp.cleanup()
        if self._saved is None:
            os.environ.pop("BLL_DATA_DIR", None)
        else:
            os.environ["BLL_DATA_DIR"] = self._saved


def test_default_matrix_complete_and_values():
    assert set(DEFAULT_GAME_SPACING_MINUTES) == set(LEAGUES)
    pairs = 0
    for a in LEAGUES:
        assert set(DEFAULT_GAME_SPACING_MINUTES[a]) == set(LEAGUES)
        for b in LEAGUES:
            assert isinstance(DEFAULT_GAME_SPACING_MINUTES[a][b], int)
            pairs += 1
    assert pairs == 25

    expected = {
        "AL": {"AL": 120, "NL": 120, "TX": 90, "RL": 120, "TB": 120},
        "NL": {"AL": 120, "NL": 120, "TX": 120, "RL": 120, "TB": 120},
        "TX": {"AL": 120, "NL": 90, "TX": 90, "RL": 90, "TB": 90},
        "RL": {"AL": 80, "NL": 80, "TX": 80, "RL": 80, "TB": 80},
        "TB": {"AL": 75, "NL": 75, "TX": 75, "RL": 75, "TB": 75},
    }
    assert DEFAULT_GAME_SPACING_MINUTES == expected

    for tb in ("TB", "TB-MW", "TB-TTh", "tb-tth", "TB_MW"):
        assert normalize_spacing_division_code(tb) == "TB"
        assert get_min_game_spacing_minutes(tb, "TB-TTh") == 75
        assert get_min_game_spacing_minutes("TX", tb) == 90
    assert get_min_game_spacing_minutes("AL", "TX") == 90
    assert get_min_game_spacing_minutes("TX", "AL") == 120

    # Custom / unknown divisions fall back safely.
    assert get_min_game_spacing_minutes("MAJORS", "AL") == 0
    assert get_min_game_spacing_minutes("MAJORS", "AL", game_length_minutes=105) == 105
    assert get_min_game_spacing_minutes("AL", "MAJORS") == 120

    # Custom matrix override is honored.
    custom = {k: dict(v) for k, v in DEFAULT_GAME_SPACING_MINUTES.items()}
    custom["TX"]["AL"] = 150
    assert get_min_game_spacing_minutes("TX", "AL", custom) == 150


def test_season_config_carries_spacing_matrix_and_roundtrips():
    cfg = load_bll_fall_2026_template()
    assert cfg.game_spacing_minutes == DEFAULT_GAME_SPACING_MINUTES
    cfg.game_spacing_minutes["AL"]["AL"] = 125
    assert DEFAULT_GAME_SPACING_MINUTES["AL"]["AL"] == 120  # default not mutated
    again = SeasonConfig.from_json(cfg.to_json())
    assert again.game_spacing_minutes["AL"]["AL"] == 125

    legacy = cfg.to_dict()
    legacy.pop("game_spacing_minutes")
    assert SeasonConfig.from_dict(legacy).game_spacing_minutes == DEFAULT_GAME_SPACING_MINUTES


def test_storage_seeds_and_persists_spacing_matrix():
    with _TempEnv() as data_dir:
        path = storage.game_spacing_rules_path()
        assert not path.exists()
        rec = storage.ensure_game_spacing_rules()
        assert path.exists()
        assert path.parent == data_dir
        assert rec["game_spacing_minutes"] == DEFAULT_GAME_SPACING_MINUTES
        assert len(rec["observed_fall_2026_game_pairs"]) == 7
        assert storage.load_game_spacing_rules()["TX"]["AL"] == 120

        matrix = storage.load_game_spacing_rules()
        matrix["AL"]["NL"] = 130
        storage.save_game_spacing_rules(matrix, updated_by="Cody")
        on_disk = json.loads(path.read_text(encoding="utf-8"))
        assert on_disk["game_spacing_minutes"]["AL"]["NL"] == 130
        assert on_disk["updated_by"] == "Cody"
        # Re-seeding never overwrites a saved edit.
        assert storage.ensure_game_spacing_rules()["game_spacing_minutes"]["AL"]["NL"] == 130


def _games(rows):
    return pd.DataFrame(
        [
            {"Date": d, "Day": "Mon", "Time": t, "Field": f, "League": lg, "Type": "Game", "Home": h, "Away": a}
            for (d, t, f, lg, h, a) in rows
        ]
    )


def test_validator_spacing_passes_valid_and_catches_violations():
    cfg = load_bll_fall_2026_template()
    valid = _games([
        ("2026-09-14", "5:30 PM", "Weston", "AL", "AL-1", "AL-2"),
        ("2026-09-14", "7:30 PM", "Weston", "AL", "AL-3", "AL-4"),
        ("2026-09-15", "5:30 PM", "Tiras", "TX", "TX-1", "TX-2"),
        ("2026-09-15", "7:30 PM", "Tiras", "AL", "AL-1", "AL-3"),
        ("2026-09-16", "5:30 PM", "Tiras", "AL", "AL-2", "AL-4"),
        ("2026-09-16", "7:00 PM", "Tiras", "TX", "TX-3", "TX-4"),
        ("2026-09-17", "5:00 PM", "Gee", "TB-MW", "TB-1", "TB-2"),
        ("2026-09-17", "6:15 PM", "Gee", "TB-TTh", "TB-3", "TB-4"),
        ("2026-09-18", "5:00 PM", "Fox", "RL", "RL-1", "RL-2"),
        ("2026-09-18", "6:20 PM", "Fox", "RL", "RL-3", "RL-4"),
    ])
    assert find_game_spacing_violations(valid, cfg) == []
    res = verify_schedule_independent(valid, cfg)
    assert res["game_spacing_violations"] == 0
    report = build_rules_report(valid, cfg)
    row = report[report["Rule"] == "Same-Field Game Spacing (Start-to-Start)"]
    assert len(row) == 1 and row.iloc[0]["Status"] == "Pass"

    bad = _games([
        # TX -> AL at 90 min is below the 120 min minimum.
        ("2026-09-15", "5:30 PM", "Tiras", "TX", "TX-1", "TX-2"),
        ("2026-09-15", "7:00 PM", "Tiras", "AL", "AL-1", "AL-3"),
        # AL -> AL at 105 min is below 120.
        ("2026-09-21", "5:30 PM", "Weston", "AL", "AL-1", "AL-2"),
        ("2026-09-21", "7:15 PM", "Weston", "AL", "AL-3", "AL-4"),
        # Different fields: not a same-field pair.
        ("2026-09-22", "5:30 PM", "Weston", "AL", "AL-1", "AL-2"),
        ("2026-09-22", "6:00 PM", "Tiras", "AL", "AL-3", "AL-4"),
    ])
    viols = find_game_spacing_violations(bad, cfg)
    assert len(viols) == 2
    pairs = {(v["first_league"], v["second_league"], v["gap_minutes"], v["required_minutes"]) for v in viols}
    assert ("TX", "AL", 90, 120) in pairs
    assert ("AL", "AL", 105, 120) in pairs
    res_bad = verify_schedule_independent(bad, cfg)
    assert res_bad["game_spacing_violations"] == 2
    assert any("Game spacing" in f for f in res_bad["hard_failures"])
    report_bad = build_rules_report(bad, cfg)
    assert report_bad[report_bad["Rule"] == "Same-Field Game Spacing (Start-to-Start)"].iloc[0]["Status"] == "Fail"

    # Exact duplicate rows of the same game are not treated as a 0-minute gap.
    dup = pd.concat([valid, valid.iloc[[0]]], ignore_index=True)
    assert find_game_spacing_violations(dup, cfg) == []


def _write_revb_live_disk(data_dir: Path) -> dict:
    """Simulate Cody's live Render disk after RevB: v001 + v002 RevB."""
    gdir = guidelines_dir()
    gdir.mkdir(parents=True, exist_ok=True)
    v1 = (REPO_ROOT / "MASTER_RULES.md").read_text(encoding="utf-8")
    v2 = (REPO_ROOT / "docs" / "Master_Scheduling_Rules_RevB_28Dec2026.md").read_text(encoding="utf-8")
    (gdir / "v001_fall-2026-reva.md").write_text(v1, encoding="utf-8")
    (gdir / "v002_revb-dec-28-2026.md").write_text(v2, encoding="utf-8")
    history = [
        {
            "version_id": "v001_fall-2026-reva",
            "version_label": "Fall 2026 RevA",
            "version_number": 1,
            "created_at": "2026-09-04T12:00:00+00:00",
            "updated_by": "System (Baseline)",
            "changelog": "Initial baseline.",
            "drive_doc_url": "https://docs.google.com/document/d/1oJASCRHK2VSZ45MLQIFoaEzb6lsReTHgRvbnKZ16PrE/edit",
            "drive_docx_url": "https://drive.google.com/file/d/1GvSQPXxiEumS7IPOZWqfGqf-2tCOH_o5/view",
            "filename": "v001_fall-2026-reva.md",
        },
        {
            "version_id": "v002_revb-dec-28-2026",
            "version_label": "RevB — Dec 28, 2026",
            "version_number": 2,
            "created_at": "2026-12-28T19:29:00+00:00",
            "updated_by": "System (Revision B)",
            "changelog": "Revision B.",
            "drive_doc_url": "https://docs.google.com/document/d/1L_zvBvEvKQRt-Vk7ef7fDhgQ3QRB8MMAwsKDzW3xJV8/edit",
            "drive_docx_url": "https://docs.google.com/document/d/1L_zvBvEvKQRt-Vk7ef7fDhgQ3QRB8MMAwsKDzW3xJV8/edit",
            "filename": "v002_revb-dec-28-2026.md",
        },
    ]
    (gdir / "history.json").write_text(json.dumps(history, indent=2), encoding="utf-8")
    return {"v1": v1, "v2": v2, "history": history}


def test_live_revb_disk_upgrades_to_revc_without_touching_prior_versions():
    with _TempEnv() as data_dir:
        saved = _write_revb_live_disk(data_dir)
        versions = list(reversed(list_guideline_versions()))
        assert [v["version_label"] for v in versions] == [
            "Fall 2026 RevA",
            "RevB — Dec 28, 2026",
            "RevC — Dec 28, 2026",
        ]
        assert versions[2]["version_id"] == "v003_revc-dec-28-2026"
        assert versions[0] == saved["history"][0]
        assert versions[1] == saved["history"][1]
        assert get_guideline_version("v001_fall-2026-reva")["content_md"] == saved["v1"]
        assert get_guideline_version("v002_revb-dec-28-2026")["content_md"] == saved["v2"]

        current = get_current_guidelines()
        assert current["version_label"] == "RevC — Dec 28, 2026"
        assert current["drive_doc_url"] == REVC_DRIVE_DOC_URL
        assert "docs.google.com/document" in current["drive_doc_url"]
        assert "Revision C Addendum — Intra-League & Inter-League Game Spacing Matrix" in current["content_md"]
        assert "Revision B Addendum (December 28, 2026)" in current["content_md"]
        assert len(list_guideline_versions()) == 3


def test_existing_revc_or_later_user_version_is_not_overwritten():
    with _TempEnv() as data_dir:
        _write_revb_live_disk(data_dir)
        list_guideline_versions()
        user = save_new_guideline_version(
            version_label="Spring 2027 Board",
            content_md="# Spring 2027 Board Guidelines\n",
            changelog="Board edit after RevC.",
            updated_by="Cody",
        )
        assert user["version_number"] == 4
        versions = list_guideline_versions()
        assert len(versions) == 4
        assert get_current_guidelines()["version_label"] == "Spring 2027 Board"

    with _TempEnv() as data_dir:
        # RevB followed by a user revision (no RevC): leave untouched.
        saved = _write_revb_live_disk(data_dir)
        gdir = guidelines_dir()
        history = saved["history"]
        (gdir / "v003_board.md").write_text("# Board\n", encoding="utf-8")
        history.append({**history[1], "version_id": "v003_board", "version_label": "Board Revision", "version_number": 3, "filename": "v003_board.md"})
        (gdir / "history.json").write_text(json.dumps(history, indent=2), encoding="utf-8")
        versions = list_guideline_versions()
        assert len(versions) == 3
        assert get_current_guidelines()["version_label"] == "Board Revision"


def test_assistant_answers_game_spacing_from_revc():
    with _TempEnv():
        cfg = load_bll_fall_2026_template()
        current = get_current_guidelines()
        assert current["version_label"] == "RevC — Dec 28, 2026"
        for q in (
            "What is the game spacing between leagues on the same field?",
            "What are the turnaround gaps between games of different leagues?",
            "How many minutes between back-to-back TX and AL games?",
        ):
            ans = answer_local(q, cfg)
            assert ans["mode"] == "local_guidelines", q
            assert ans["found"] is True, q
            assert ans["guidelines_version"] == "RevC — Dec 28, 2026", q
            text = ans["answer"]
            assert "Spacing" in text or "spacing" in text, q
            assert "120" in text and "90" in text, (q, text[:500])
