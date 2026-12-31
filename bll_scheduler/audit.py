"""
Season-scoped Audit Log for the Bellaire Little League scheduling app.

Stores chronological entries in BLL_DATA_DIR/seasons/<season_id>/audit_log.json
using atomic writes, with clean season rollover via archive_and_reset_audit_log.
"""

from __future__ import annotations

import csv
import io
import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo
from typing import Any, Dict, List, Optional

from .config import SeasonConfig
from .storage import (
    _atomic_write_text,
    _json_safe,
    _now_iso,
    _validate_season_id,
    seasons_dir,
    slugify_season_id,
)

AUDIT_FILENAME = "audit_log.json"
AUDIT_ARCHIVES_DIR = "audit_archives"


def _resolve_season_id(season_id: str) -> str:
    try:
        return _validate_season_id(season_id)
    except Exception:
        return slugify_season_id(season_id or "default-season")


def audit_log_path(season_id: str) -> Path:
    sid = _resolve_season_id(season_id)
    return seasons_dir() / sid / AUDIT_FILENAME


def audit_archives_dir(season_id: str) -> Path:
    sid = _resolve_season_id(season_id)
    return seasons_dir() / sid / AUDIT_ARCHIVES_DIR


def load_audit_log(season_id: str, newest_first: bool = False) -> List[Dict[str, Any]]:
    """Return audit entries for a season (chronological by default)."""
    p = audit_log_path(season_id)
    if not p.exists():
        return []
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return []
    entries = data if isinstance(data, list) else []
    if newest_first:
        return list(reversed(entries))
    return entries


def load_audit_entries(season_id: str, newest_first: bool = True) -> List[Dict[str, Any]]:
    """Return every user's audit entries for the season, regardless of who is viewing."""
    return load_audit_log(season_id, newest_first=newest_first)


def filter_audit_entries(
    entries: List[Dict[str, Any]],
    users: Optional[List[str]] = None,
    actions: Optional[List[str]] = None,
) -> List[Dict[str, Any]]:
    """Apply optional audit filters. An empty selection means no filtering (show all)."""
    return [
        e for e in entries
        if (not users or (e.get("user_name") or e.get("user_email") or "Unknown") in users)
        and (not actions or str(e.get("action") or "") in actions)
    ]


def record_audit_event(
    season_id: str,
    action: str,
    summary: str,
    user_email: str = "",
    user_name: str = "",
    diff: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Append one audit event to seasons/<season_id>/audit_log.json atomically."""
    from .auth import require_edit_permission
    require_edit_permission()
    p = audit_log_path(season_id)
    entries = load_audit_log(season_id, newest_first=False)
    entry: Dict[str, Any] = {
        "id": uuid.uuid4().hex[:12],
        "timestamp_utc": _now_iso(),
        "user_email": str(user_email or ""),
        "user_name": str(user_name or ""),
        "action": str(action or "unknown"),
        "summary": str(summary or ""),
        "diff": _json_safe(diff) if diff is not None else {},
    }
    entries.append(entry)
    _atomic_write_text(p, json.dumps(entries, indent=2))
    return entry


def list_audit_archives(season_id: str) -> List[str]:
    """List archived audit log filenames for a season, newest first."""
    adir = audit_archives_dir(season_id)
    if not adir.exists():
        return []
    return sorted(
        [f.name for f in adir.iterdir() if f.is_file() and f.suffix == ".json"],
        reverse=True,
    )


def archive_and_reset_audit_log(season_id: str, archived_by: str) -> Dict[str, Any]:
    """Archive the current season audit log and reset it for the next season."""
    from .auth import require_edit_permission
    require_edit_permission(admin_only=True)
    sid = _resolve_season_id(season_id)
    entries = load_audit_log(sid, newest_first=False)
    now_iso = _now_iso()
    ts_slug = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")

    archive_path: Optional[Path] = None
    if entries:
        adir = audit_archives_dir(sid)
        adir.mkdir(parents=True, exist_ok=True)
        archive_path = adir / f"audit_{ts_slug}_{uuid.uuid4().hex[:6]}.json"
        payload = {
            "season_id": sid,
            "archived_by": str(archived_by or ""),
            "archived_at": now_iso,
            "entry_count": len(entries),
            "entries": entries,
        }
        _atomic_write_text(archive_path, json.dumps(payload, indent=2))

    _atomic_write_text(audit_log_path(sid), json.dumps([], indent=2))
    return {
        "season_id": sid,
        "archived_count": len(entries),
        "archive_path": str(archive_path) if archive_path else None,
        "archived_by": str(archived_by or ""),
        "archived_at": now_iso,
    }


def diff_configs(old_cfg: SeasonConfig, new_cfg: SeasonConfig) -> Dict[str, Any]:
    """Compute a structured before/after diff between two SeasonConfig instances."""
    old_d = _json_safe(old_cfg.to_dict())
    new_d = _json_safe(new_cfg.to_dict())

    top_level: Dict[str, Dict[str, Any]] = {}
    all_keys = sorted(set(old_d.keys()) | set(new_d.keys()))
    for key in all_keys:
        if key in ("divisions", "fields"):
            continue
        if old_d.get(key) != new_d.get(key):
            top_level[key] = {"before": old_d.get(key), "after": new_d.get(key)}

    old_fields = {f.get("name", str(i)): f for i, f in enumerate(old_d.get("fields") or [])}
    new_fields = {f.get("name", str(i)): f for i, f in enumerate(new_d.get("fields") or [])}
    fields_diff: Dict[str, Any] = {}
    for fname in sorted(set(old_fields.keys()) | set(new_fields.keys())):
        if fname not in old_fields:
            fields_diff[fname] = {"status": "added", "after": new_fields[fname]}
        elif fname not in new_fields:
            fields_diff[fname] = {"status": "removed", "before": old_fields[fname]}
        elif old_fields[fname] != new_fields[fname]:
            sub = {}
            for fk in sorted(set(old_fields[fname].keys()) | set(new_fields[fname].keys())):
                if old_fields[fname].get(fk) != new_fields[fname].get(fk):
                    sub[fk] = {"before": old_fields[fname].get(fk), "after": new_fields[fname].get(fk)}
            fields_diff[fname] = {"status": "modified", "changes": sub}

    old_divs = {d.get("code", str(i)): d for i, d in enumerate(old_d.get("divisions") or [])}
    new_divs = {d.get("code", str(i)): d for i, d in enumerate(new_d.get("divisions") or [])}
    divisions_diff: Dict[str, Any] = {}
    for code in sorted(set(old_divs.keys()) | set(new_divs.keys())):
        if code not in old_divs:
            divisions_diff[code] = {"status": "added", "after": new_divs[code]}
        elif code not in new_divs:
            divisions_diff[code] = {"status": "removed", "before": old_divs[code]}
        elif old_divs[code] != new_divs[code]:
            sub = {}
            for dk in sorted(set(old_divs[code].keys()) | set(new_divs[code].keys())):
                if old_divs[code].get(dk) != new_divs[code].get(dk):
                    sub[dk] = {"before": old_divs[code].get(dk), "after": new_divs[code].get(dk)}
            divisions_diff[code] = {"status": "modified", "changes": sub}

    changed = bool(top_level or fields_diff or divisions_diff)
    return {
        "changed": changed,
        "top_level": top_level,
        "fields": fields_diff,
        "divisions": divisions_diff,
    }


def format_central_prevailing_time(value: Any, style: str = "iso") -> str:
    """Display a stored UTC timestamp in Central Prevailing Time (America/Chicago, CST/CDT).

    ``style="iso"`` -> ``2026-12-30 04:15 PM CPT``; ``style="short"`` -> ``Dec 30, 2026 · 4:15 PM CPT``;
    ``style="date"`` -> ``Dec 30, 2026`` (Central calendar date). Naive timestamps are treated as UTC.
    Stored values are never modified.
    """
    if value is None or value == "":
        return ""
    try:
        dt = value if isinstance(value, datetime) else datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        local = dt.astimezone(ZoneInfo("America/Chicago"))
    except (TypeError, ValueError, OverflowError):
        return str(value)
    if style == "date":
        return f"{local.strftime('%b')} {local.day}, {local.year}"
    if style == "time_seconds":
        hour = local.strftime("%I").lstrip("0") or "12"
        return f"{hour}:{local.strftime('%M:%S %p')} CPT"
    if style == "short":
        hour = local.strftime("%I").lstrip("0") or "12"
        return f"{local.strftime('%b')} {local.day}, {local.year} · {hour}:{local.strftime('%M %p')} CPT"
    return local.strftime("%Y-%m-%d %I:%M %p CPT")


def format_audit_timestamp(value: Any) -> str:
    """Display a stored UTC audit timestamp in Central Prevailing Time, including DST."""
    return format_central_prevailing_time(value)


def audit_log_to_csv(entries: List[Dict[str, Any]]) -> bytes:
    """Export audit log entries to UTF-8 CSV bytes."""
    buf = io.StringIO()
    writer = csv.DictWriter(
        buf,
        fieldnames=["id", "Timestamp (CPT)", "user_name", "user_email", "action", "summary", "diff_json"],
    )
    writer.writeheader()
    for e in entries:
        writer.writerow(
            {
                "id": e.get("id", ""),
                "Timestamp (CPT)": format_audit_timestamp(e.get("timestamp_utc", "")),
                "user_name": e.get("user_name", ""),
                "user_email": e.get("user_email", ""),
                "action": e.get("action", ""),
                "summary": e.get("summary", ""),
                "diff_json": json.dumps(e.get("diff") or {}, sort_keys=True),
            }
        )
    return buf.getvalue().encode("utf-8")
