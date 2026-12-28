"""
Versioned & historized Master Scheduling Guidelines store.

Stores versioned Markdown files and metadata under BLL_DATA_DIR/guidelines/:
    history.json               Ordered list of version records (oldest -> newest)
    v001_fall-2026-reva.md     Archived Markdown text for each revision

Automatically bootstraps from the repository MASTER_RULES.md as Fall 2026 RevA.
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


def ensure_guidelines_initialized(repo_root: Optional[Path] = None) -> List[Dict[str, Any]]:
    """Bootstrap v001 from MASTER_RULES.md if no guideline history exists yet."""
    history = _read_history_raw()
    if history:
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
    version_id = f"v001_{_slug(DEFAULT_VERSION_LABEL)}"
    filename = f"{version_id}.md"
    _atomic_write_text(gdir / filename, content_md)

    rec: Dict[str, Any] = {
        "version_id": version_id,
        "version_label": DEFAULT_VERSION_LABEL,
        "version_number": 1,
        "created_at": _now_iso(),
        "updated_by": "System (Baseline)",
        "changelog": "Initial baseline imported from Bellaire Little League Master Scheduling Reference (04 September 2026, RevA).",
        "drive_doc_url": DEFAULT_DRIVE_DOC_URL,
        "drive_docx_url": DEFAULT_DRIVE_DOCX_URL,
        "filename": filename,
    }
    _atomic_write_text(_history_path(), json.dumps([rec], indent=2))
    return [rec]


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
