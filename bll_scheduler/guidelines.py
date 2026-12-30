"""
Versioned & historized Master Scheduling Guidelines store.

Stores versioned Markdown files and metadata under BLL_DATA_DIR/guidelines/:
    history.json               Ordered list of version records (oldest -> newest)
    v001_fall-2026-reva.md     Archived Markdown text for each revision

Automatically bootstraps from the repository MASTER_RULES.md as Fall 2026 RevA
(v001), then registers docs/Master_Scheduling_Rules_RevB_28Dec2026.md as
RevB — Dec 28, 2026 (v002), then docs/Master_Scheduling_Rules_RevC_28Dec2026.md
as RevC — Dec 28, 2026 (v003, active).

Already-initialized disks are upgraded in place without touching existing
versions:
- only v001: append RevB (v002), then RevC (v003, active);
- v001 + v002 RevB (e.g. the live Render /data disk): append RevC (v003, active).
If RevC is already present, or the newest version is a user-authored revision
(anything other than the untouched v001 baseline or RevB), history is left
exactly as it is.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

from .auth import get_data_dir
from .storage import _atomic_write_text, _now_iso

DEFAULT_DRIVE_DOC_URL = (
    "https://docs.google.com/document/d/1oJASCRHK2VSZ45MLQIFoaEzb6lsReTHgRvbnKZ16PrE/edit"
)
DEFAULT_DRIVE_DOCX_URL = (
    "https://drive.google.com/file/d/1GvSQPXxiEumS7IPOZWqfGqf-2tCOH_o5/view"
)
DEFAULT_VERSION_LABEL = "Fall 2026 RevA"
HISTORY_FILENAME = "history.json"

REVB_VERSION_LABEL = "RevB — Dec 28, 2026"
REVB_SOURCE_RELPATH = Path("docs") / "Master_Scheduling_Rules_RevB_28Dec2026.md"
REVB_CHANGELOG = (
    "Revision B (December 28, 2026). Retains every September 4, 2026 Revision A rule and adds five refinements: "
    "(1) ending the season on a game is a soft, relaxable preference; "
    "(2) ordered flex rules activate one by one, in priority order, only when strict rules cannot produce a feasible schedule, and every activated flex rule is reported; "
    "(3) multi-team coach conflict avoidance, including across divisions, is a soft, relaxable preference; "
    "(4) minimal-disruption rainout rescheduling locks completed events and prefers shifting practices over moving games; "
    "(5) generic multi-season support for Fall, Spring, or any custom BLL season, with filtered exports, Daily Field Sheets, and BLL Website JSON export."
)
REVB_DRIVE_DOC_URL = (
    "https://docs.google.com/document/d/1L_zvBvEvKQRt-Vk7ef7fDhgQ3QRB8MMAwsKDzW3xJV8/edit"
)
# RevB was published as a native Google Doc; there is no separate RevB .docx.
REVB_DRIVE_DOCX_URL = REVB_DRIVE_DOC_URL



REVC_VERSION_LABEL = "RevC — Dec 28, 2026"
REVC_SOURCE_RELPATH = Path("docs") / "Master_Scheduling_Rules_RevC_28Dec2026.md"
REVC_CHANGELOG = (
    "Revision C (December 28, 2026). Retains every Revision A and Revision B rule and adds the "
    "Revision C Addendum — Intra-League & Inter-League Game Spacing Matrix: the Fall 2026 same-field, "
    "start-to-start minimum minutes between consecutive games for every ordered pair of AL, NL, TX, RL, and TB "
    "(observed pairs AL->AL 120, NL->NL 120, TX->TX 90, RL->RL 80, TB->TB 75, TX->AL 120, AL->TX 90; "
    "unobserved inter-league pairs derived from the first league's slot spacing), stored as a configurable "
    "matrix and enforced by the solver and validator."
)
# Set after the RevC Google Doc is created in Bellaire Little League/Scheduling App.
REVC_DRIVE_DOC_URL = "https://docs.google.com/document/d/1Ul7HzPgLhuduvjEt49SbnqV17cMNz1NtY2QOLtV4SWQ/edit"
REVC_DRIVE_DOCX_URL = REVC_DRIVE_DOC_URL

def _repo_root() -> Path:
    return Path(__file__).resolve().parent.parent


def guidelines_dir() -> Path:
    return get_data_dir() / "guidelines"


def _slug(label: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", str(label or "").strip().lower()).strip("-")
    return (s or "revision")[:50]


def _history_path() -> Path:
    return guidelines_dir() / HISTORY_FILENAME


def _read_history_raw() -> List[Dict[str, Any]]:
    p = _history_path()
    if not p.exists():
        return []
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except (json.JSONDecodeError, OSError):
        return []


def _baseline_record(content_md: str) -> Dict[str, Any]:
    version_id = f"v001_{_slug(DEFAULT_VERSION_LABEL)}"
    return {
        "version_id": version_id,
        "version_label": DEFAULT_VERSION_LABEL,
        "version_number": 1,
        "created_at": _now_iso(),
        "updated_by": "System (Baseline)",
        "changelog": "Initial baseline imported from Bellaire Little League Master Scheduling Reference (04 September 2026, RevA).",
        "drive_doc_url": DEFAULT_DRIVE_DOC_URL,
        "drive_docx_url": DEFAULT_DRIVE_DOCX_URL,
        "filename": f"{version_id}.md",
    }


def _load_markdown(relpath: Path, repo_root: Optional[Path] = None) -> Optional[str]:
    root = Path(repo_root) if repo_root else _repo_root()
    path = root / relpath
    if not path.exists():
        return None
    text = path.read_text(encoding="utf-8").strip()
    return text or None


def _load_revb_markdown(repo_root: Optional[Path] = None) -> Optional[str]:
    return _load_markdown(REVB_SOURCE_RELPATH, repo_root)


def _load_revc_markdown(repo_root: Optional[Path] = None) -> Optional[str]:
    return _load_markdown(REVC_SOURCE_RELPATH, repo_root)


def _history_has_revb(history: List[Dict[str, Any]]) -> bool:
    for rec in history:
        label = str(rec.get("version_label") or "").strip().lower()
        vid = str(rec.get("version_id") or "").strip().lower()
        if label == REVB_VERSION_LABEL.lower() or "revb" in vid or label.startswith("revb"):
            return True
    return False


def _is_baseline_only(history: List[Dict[str, Any]]) -> bool:
    """True when history is exactly the untouched v001 Fall 2026 RevA baseline."""
    if len(history) != 1:
        return False
    rec = history[0]
    vid = str(rec.get("version_id") or "")
    label = str(rec.get("version_label") or "").strip()
    try:
        number = int(rec.get("version_number", 1))
    except (TypeError, ValueError):
        number = 1
    return number == 1 and (vid.startswith("v001") or label == DEFAULT_VERSION_LABEL)


def _history_has_revc(history: List[Dict[str, Any]]) -> bool:
    for rec in history:
        label = str(rec.get("version_label") or "").strip().lower()
        vid = str(rec.get("version_id") or "").strip().lower()
        if label == REVC_VERSION_LABEL.lower() or "revc" in vid:
            return True
    return False


def _latest_is_revb(history: List[Dict[str, Any]]) -> bool:
    """True when the newest stored version is the system RevB revision."""
    if not history:
        return False
    rec = history[-1]
    label = str(rec.get("version_label") or "").strip().lower()
    vid = str(rec.get("version_id") or "").strip().lower()
    return label == REVB_VERSION_LABEL.lower() or "revb" in vid


def _append_revision(
    history: List[Dict[str, Any]],
    *,
    label: str,
    content_md: str,
    changelog: str,
    updated_by: str,
    drive_doc_url: str,
    drive_docx_url: str,
) -> List[Dict[str, Any]]:
    prev = history[-1]
    next_num = int(prev.get("version_number", len(history))) + 1
    version_id = f"v{next_num:03d}_{_slug(label)}"
    filename = f"{version_id}.md"
    gdir = guidelines_dir()
    gdir.mkdir(parents=True, exist_ok=True)
    _atomic_write_text(gdir / filename, content_md + "\n")
    rec: Dict[str, Any] = {
        "version_id": version_id,
        "version_label": label,
        "version_number": next_num,
        "created_at": _now_iso(),
        "updated_by": updated_by,
        "changelog": changelog,
        "drive_doc_url": drive_doc_url,
        "drive_docx_url": drive_docx_url,
        "filename": filename,
    }
    updated = list(history) + [rec]
    _atomic_write_text(_history_path(), json.dumps(updated, indent=2))
    return updated


def _append_revc(history: List[Dict[str, Any]], repo_root: Optional[Path] = None) -> List[Dict[str, Any]]:
    """Append RevC as the next version and make it active. Existing versions are untouched."""
    content_md = _load_revc_markdown(repo_root)
    if content_md is None or not history:
        return history
    return _append_revision(
        history,
        label=REVC_VERSION_LABEL,
        content_md=content_md,
        changelog=REVC_CHANGELOG,
        updated_by="System (Revision C)",
        drive_doc_url=REVC_DRIVE_DOC_URL,
        drive_docx_url=REVC_DRIVE_DOCX_URL,
    )


def _append_revb(history: List[Dict[str, Any]], repo_root: Optional[Path] = None) -> List[Dict[str, Any]]:
    """Append RevB as the next version (v002 on a baseline-only store) and make it active."""
    content_md = _load_revb_markdown(repo_root)
    if content_md is None:
        return history

    prev = history[-1]
    next_num = int(prev.get("version_number", len(history))) + 1
    version_id = f"v{next_num:03d}_{_slug(REVB_VERSION_LABEL)}"
    filename = f"{version_id}.md"
    gdir = guidelines_dir()
    gdir.mkdir(parents=True, exist_ok=True)
    _atomic_write_text(gdir / filename, content_md + "\n")

    rec: Dict[str, Any] = {
        "version_id": version_id,
        "version_label": REVB_VERSION_LABEL,
        "version_number": next_num,
        "created_at": _now_iso(),
        "updated_by": "System (Revision B)",
        "changelog": REVB_CHANGELOG,
        "drive_doc_url": REVB_DRIVE_DOC_URL,
        "drive_docx_url": REVB_DRIVE_DOCX_URL,
        "filename": filename,
    }
    updated = list(history) + [rec]
    _atomic_write_text(_history_path(), json.dumps(updated, indent=2))
    return updated


def ensure_guidelines_initialized(repo_root: Optional[Path] = None) -> List[Dict[str, Any]]:
    """Bootstrap guidelines through RevC without disturbing later user revisions.

    - Brand-new disk: seed v001 (Fall 2026 RevA), v002 (RevB — Dec 28, 2026), v003 (RevC — Dec 28, 2026, active).
    - Existing disk with only v001: append RevB as v002, then RevC as v003 (active); v001 kept.
    - Existing disk whose newest version is RevB (v001 + v002): append RevC as v003 (active); v001 and v002 kept.
    - Any store that already has RevC, or whose newest version is a user-authored revision: unchanged.
    """
    history = _read_history_raw()
    if history:
        if _history_has_revc(history):
            return history
        if _is_baseline_only(history):
            history = _append_revb(history, repo_root)
            if _latest_is_revb(history):
                history = _append_revc(history, repo_root)
            return history
        if _latest_is_revb(history):
            return _append_revc(history, repo_root)
        return history

    root = Path(repo_root) if repo_root else _repo_root()
    master_md_path = root / "MASTER_RULES.md"
    if master_md_path.exists():
        content_md = master_md_path.read_text(encoding="utf-8")
    else:
        content_md = (
            "# Bellaire Little League Master Scheduling Rules\n\n"
            "Baseline guidelines document.\n"
        )

    gdir = guidelines_dir()
    gdir.mkdir(parents=True, exist_ok=True)
    rec = _baseline_record(content_md)
    _atomic_write_text(gdir / rec["filename"], content_md)
    _atomic_write_text(_history_path(), json.dumps([rec], indent=2))
    history = _append_revb([rec], repo_root)
    if _latest_is_revb(history) and not _history_has_revc(history):
        history = _append_revc(history, repo_root)
    return history


def list_guideline_versions() -> List[Dict[str, Any]]:
    """Return all guideline versions, newest first."""
    history = ensure_guidelines_initialized()
    return list(reversed(history))


def get_guideline_version(version_id: str) -> Dict[str, Any]:
    """Return metadata + content_md for a specific version_id."""
    history = ensure_guidelines_initialized()
    for rec in history:
        if rec.get("version_id") == version_id:
            fpath = guidelines_dir() / rec["filename"]
            content = fpath.read_text(encoding="utf-8") if fpath.exists() else ""
            out = dict(rec)
            out["content_md"] = content
            return out
    raise ValueError(f"Unknown guideline version_id: {version_id!r}")


def get_current_guidelines() -> Dict[str, Any]:
    """Return the active (latest) guideline version with content_md."""
    history = ensure_guidelines_initialized()
    latest = history[-1]
    return get_guideline_version(latest["version_id"])


def save_new_guideline_version(
    version_label: str,
    content_md: str,
    changelog: str,
    updated_by: str,
    drive_doc_url: Optional[str] = None,
    drive_docx_url: Optional[str] = None,
) -> Dict[str, Any]:
    """Publish a new guideline revision while preserving every prior archived version."""
    from .auth import require_edit_permission
    require_edit_permission(admin_only=True)
    label = str(version_label or "").strip()
    if not label:
        raise ValueError("Version label cannot be empty.")
    text = str(content_md or "").strip()
    if not text:
        raise ValueError("Guidelines content cannot be empty.")

    history = ensure_guidelines_initialized()
    prev = history[-1]
    next_num = int(prev.get("version_number", len(history))) + 1
    version_id = f"v{next_num:03d}_{_slug(label)}"
    filename = f"{version_id}.md"

    gdir = guidelines_dir()
    gdir.mkdir(parents=True, exist_ok=True)
    _atomic_write_text(gdir / filename, text + "\n")

    rec: Dict[str, Any] = {
        "version_id": version_id,
        "version_label": label,
        "version_number": next_num,
        "created_at": _now_iso(),
        "updated_by": str(updated_by or ""),
        "changelog": str(changelog or "").strip() or f"Updated guidelines to {label}.",
        "drive_doc_url": str(drive_doc_url or prev.get("drive_doc_url") or DEFAULT_DRIVE_DOC_URL),
        "drive_docx_url": str(drive_docx_url or prev.get("drive_docx_url") or DEFAULT_DRIVE_DOCX_URL),
        "filename": filename,
    }
    history.append(rec)
    _atomic_write_text(_history_path(), json.dumps(history, indent=2))

    out = dict(rec)
    out["content_md"] = text + "\n"
    return out
