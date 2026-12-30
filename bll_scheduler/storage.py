"""
Shared persistent season & schedule storage for the Bellaire Little League scheduler.

Named seasons live under ``BLL_DATA_DIR/seasons/<season_id>/``:

    config.json      SeasonConfig (via SeasonConfig.to_dict)
    schedule.csv     the generated / rescheduled schedule (may be empty)
    metadata.json    saved_by, saved_at, note, version, schedule attrs
    backups/vNNN/    previous versions (kept on every overwrite, e.g. rainout updates)

All 5-8 authorized users therefore see the same live schedule, Season Inputs
edits, and rainout history. Writes are atomic (temp file + os.replace).
"""

from __future__ import annotations

import io
import json
import os
import re
import shutil
import tempfile
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

import pandas as pd

from .auth import get_data_dir
from .config import SeasonConfig

SCHEDULE_COLUMNS = ["Date", "Day", "Time", "Field", "League", "Type", "Home", "Away"]
ACTIVE_FILENAME = "active_season.json"
_SEASON_ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,79}$")


class StorageError(ValueError):
    """Raised for invalid season ids or missing saved seasons."""


def seasons_dir() -> Path:
    return get_data_dir() / "seasons"


def slugify_season_id(name: str) -> str:
    """Turn a human season name (e.g. 'Fall 2026') into a safe folder id ('fall-2026')."""
    s = re.sub(r"[^a-z0-9._-]+", "-", str(name or "").strip().lower()).strip("-._")
    if not s:
        raise StorageError("Season name must contain at least one letter or number.")
    return s[:80]


def _validate_season_id(season_id: str) -> str:
    sid = str(season_id or "").strip().lower()
    if not _SEASON_ID_RE.match(sid) or ".." in sid:
        raise StorageError(
            f"Invalid season id {season_id!r}: use letters, numbers, '-', '_' or '.' only."
        )
    return sid


def _season_path(season_id: str) -> Path:
    return seasons_dir() / _validate_season_id(season_id)


def _now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _json_safe(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_json_safe(v) for v in value]
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if hasattr(value, "item") and not isinstance(value, (str, bytes)):
        try:
            return value.item()
        except Exception:
            pass
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


def _to_config(config: Union[SeasonConfig, Dict[str, Any], str]) -> SeasonConfig:
    if isinstance(config, SeasonConfig):
        return config
    if isinstance(config, str):
        return SeasonConfig.from_json(config)
    if isinstance(config, dict):
        return SeasonConfig.from_dict(config)
    raise StorageError(f"Unsupported config type: {type(config).__name__}")


def _normalize_schedule(df: Optional[pd.DataFrame]) -> pd.DataFrame:
    if df is None:
        return pd.DataFrame(columns=SCHEDULE_COLUMNS)
    out = df.copy()
    if "Date" in out.columns:
        def _d(v: Any) -> Any:
            if isinstance(v, datetime):
                return v.date()
            if isinstance(v, date):
                return v
            if v is None or (isinstance(v, float) and pd.isna(v)):
                return ""
            try:
                return pd.to_datetime(v).date()
            except Exception:
                return v
        out["Date"] = out["Date"].map(_d)
    for col in out.columns:
        if col != "Date":
            out[col] = out[col].astype(object).where(out[col].notna(), "")
    return out


def _read_metadata(season_path: Path) -> Dict[str, Any]:
    p = season_path / "metadata.json"
    if not p.exists():
        return {}
    with open(p, "r", encoding="utf-8") as f:
        return json.load(f)


def _backup_existing(season_path: Path) -> Optional[str]:
    """Copy the current snapshot into backups/vNNN before it is overwritten."""
    if not (season_path / "config.json").exists():
        return None
    backups = season_path / "backups"
    backups.mkdir(parents=True, exist_ok=True)
    existing = [d.name for d in backups.iterdir() if d.is_dir() and re.match(r"^v\d+$", d.name)]
    next_n = max([int(n[1:]) for n in existing], default=0) + 1
    dest = backups / f"v{next_n:03d}"
    dest.mkdir(parents=True, exist_ok=True)
    for fname in ("config.json", "schedule.csv", "metadata.json"):
        src = season_path / fname
        if src.exists():
            shutil.copy2(src, dest / fname)
    return dest.name


def list_season_backups(season_id: str) -> List[str]:
    """Version folder names (e.g. ['v001', 'v002']) kept for a season, oldest first."""
    backups = _season_path(season_id) / "backups"
    if not backups.exists():
        return []
    return sorted(d.name for d in backups.iterdir() if d.is_dir() and re.match(r"^v\d+$", d.name))


def save_season_state(
    season_id: str,
    config: Union[SeasonConfig, Dict[str, Any], str],
    schedule_df: Optional[pd.DataFrame],
    saved_by: str,
    note: str = "",
    guidelines_version: Optional[str] = None,
) -> Dict[str, Any]:
    """Save (or overwrite) a named shared season. Overwrites keep a versioned backup.

    Returns the metadata written.
    """
    from .auth import require_edit_permission
    require_edit_permission()
    sid = _validate_season_id(season_id)
    cfg = _to_config(config)
    spath = seasons_dir() / sid
    spath.mkdir(parents=True, exist_ok=True)

    prev_meta = _read_metadata(spath)
    backup_name = _backup_existing(spath)
    version = int(prev_meta.get("version", 0) or 0) + 1 if prev_meta else 1

    df = schedule_df if schedule_df is not None else pd.DataFrame(columns=SCHEDULE_COLUMNS)
    attrs = _json_safe(dict(getattr(df, "attrs", {}) or {}))

    if not guidelines_version:
        try:
            from .guidelines import get_current_guidelines
            guidelines_version = str(get_current_guidelines().get("version_label") or "Fall 2026 RevA")
        except Exception:
            guidelines_version = "Fall 2026 RevA"

    metadata = {
        "season_id": sid,
        "guidelines_version": str(guidelines_version),
        "season_label": cfg.season_label,
        "league_name": cfg.league_name,
        "saved_by": str(saved_by or ""),
        "saved_at": _now_iso(),
        "note": str(note or ""),
        "version": version,
        "previous_backup": backup_name,
        "schedule_rows": int(len(df)),
        "schedule_attrs": attrs,
    }

    _atomic_write_text(spath / "config.json", cfg.to_json())
    _atomic_write_text(spath / "schedule.csv", df.to_csv(index=False))
    _atomic_write_text(spath / "metadata.json", json.dumps(metadata, indent=2))
    return metadata


def load_season_state(season_id: str, version: Optional[str] = None) -> Dict[str, Any]:
    """Load a saved season. Returns {'season_id', 'config': SeasonConfig, 'schedule_df', 'metadata'}.

    Pass ``version`` (e.g. 'v001') to load a historical backup instead of the current snapshot.
    """
    sid = _validate_season_id(season_id)
    spath = seasons_dir() / sid
    if version:
        if not re.match(r"^v\d+$", str(version)):
            raise StorageError(f"Invalid backup version {version!r}.")
        spath = spath / "backups" / str(version)
    if not (spath / "config.json").exists():
        raise StorageError(f"No saved season {season_id!r}" + (f" version {version}" if version else "") + ".")

    cfg = SeasonConfig.from_json((spath / "config.json").read_text(encoding="utf-8"))
    metadata = _read_metadata(spath)

    csv_path = spath / "schedule.csv"
    schedule_df: pd.DataFrame
    if csv_path.exists() and csv_path.stat().st_size > 0:
        raw = csv_path.read_text(encoding="utf-8")
        try:
            schedule_df = pd.read_csv(io.StringIO(raw), dtype=str, keep_default_na=False)
        except pd.errors.EmptyDataError:
            schedule_df = pd.DataFrame(columns=SCHEDULE_COLUMNS)
    else:
        schedule_df = pd.DataFrame(columns=SCHEDULE_COLUMNS)
    schedule_df = _normalize_schedule(schedule_df)
    attrs = metadata.get("schedule_attrs") or {}
    if isinstance(attrs, dict):
        schedule_df.attrs.update(attrs)

    return {"season_id": sid, "config": cfg, "schedule_df": schedule_df, "metadata": metadata}


def list_saved_seasons() -> List[Dict[str, Any]]:
    """Metadata for every saved season (most recently saved first), with 'season_id'."""
    root = seasons_dir()
    if not root.exists():
        return []
    out: List[Dict[str, Any]] = []
    for d in root.iterdir():
        if not d.is_dir() or not (d / "config.json").exists():
            continue
        meta = _read_metadata(d)
        meta = dict(meta)
        meta["season_id"] = d.name
        meta["backups"] = len(list_season_backups(d.name))
        meta.pop("schedule_attrs", None)
        out.append(meta)
    out.sort(key=lambda m: str(m.get("saved_at") or ""), reverse=True)
    return out


def get_active_season_id() -> Optional[str]:
    p = get_data_dir() / ACTIVE_FILENAME
    if not p.exists():
        return None
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None
    sid = data.get("active_season_id") if isinstance(data, dict) else None
    if not sid:
        return None
    if not (seasons_dir() / str(sid) / "config.json").exists():
        return None
    return str(sid)


def set_active_season_id(season_id: Optional[str]) -> None:
    """Mark a saved season as the league's live season (None clears it)."""
    from .auth import require_edit_permission
    require_edit_permission()
    p = get_data_dir() / ACTIVE_FILENAME
    if season_id is None:
        _atomic_write_text(p, json.dumps({"active_season_id": None}, indent=2))
        return
    sid = _validate_season_id(season_id)
    if not (seasons_dir() / sid / "config.json").exists():
        raise StorageError(f"No saved season {season_id!r}.")
    _atomic_write_text(p, json.dumps({"active_season_id": sid, "updated_at": _now_iso()}, indent=2))
    # Marking a season Active finalizes its configuration: keep it as a reusable template.
    _archive_saved_season(sid)


# ---------------------------------------------------------------------------
# Durable same-field game spacing rules (Fall 2026 intra/inter-league matrix)
# ---------------------------------------------------------------------------

GAME_SPACING_FILENAME = "game_spacing_rules.json"


def game_spacing_rules_path() -> Path:
    return get_data_dir() / GAME_SPACING_FILENAME


def _default_game_spacing_payload() -> Dict[str, Any]:
    from .config import (
        DEFAULT_GAME_SPACING_MINUTES,
        OBSERVED_FALL_2026_GAME_SPACING,
        OBSERVED_FALL_2026_MIXED_HANDOFFS,
        default_game_spacing_minutes,
    )

    return {
        "rules_id": "fall-2026-game-spacing",
        "description": (
            "Minimum start-to-start minutes between consecutive games on the same field and date, "
            "keyed by (first league, second league). Derived from the published Fall 2026 schedule."
        ),
        "source": "Published Fall 2026 schedule (bellairell.org/schedule/)",
        "guidelines_revision": "RevC — Dec 28, 2026",
        "seeded_at": _now_iso(),
        "updated_at": _now_iso(),
        "updated_by": "System (Seed)",
        "game_spacing_minutes": default_game_spacing_minutes(),
        "observed_fall_2026_game_pairs": [
            {"first": a, "second": b, "minutes": int(v["minutes"]), "note": v["note"]}
            for (a, b), v in OBSERVED_FALL_2026_GAME_SPACING.items()
        ],
        "observed_fall_2026_mixed_handoffs": [dict(h) for h in OBSERVED_FALL_2026_MIXED_HANDOFFS],
        "default_game_spacing_minutes": {k: dict(v) for k, v in DEFAULT_GAME_SPACING_MINUTES.items()},
    }


def ensure_game_spacing_rules() -> Dict[str, Any]:
    """Seed ``game_spacing_rules.json`` on the persistent data disk if missing, then return it.

    An existing file (including one edited by an admin) is never overwritten.
    """
    from .config import coerce_game_spacing_minutes

    p = game_spacing_rules_path()
    data: Optional[Dict[str, Any]] = None
    if p.exists():
        try:
            raw = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                data = raw
        except (json.JSONDecodeError, OSError):
            data = None
    if data is None:
        data = _default_game_spacing_payload()
        _atomic_write_text(p, json.dumps(_json_safe(data), indent=2))
    data["game_spacing_minutes"] = coerce_game_spacing_minutes(data.get("game_spacing_minutes"))
    return data


def load_game_spacing_rules() -> Dict[str, Dict[str, int]]:
    """Return the persisted spacing matrix (seeding defaults on first use)."""
    return ensure_game_spacing_rules()["game_spacing_minutes"]


def save_game_spacing_rules(
    matrix: Dict[str, Dict[str, int]],
    updated_by: str = "",
) -> Dict[str, Any]:
    """Persist an updated spacing matrix (merged over the defaults) and return the stored record."""
    from .auth import require_edit_permission
    require_edit_permission()
    from .config import coerce_game_spacing_minutes

    data = ensure_game_spacing_rules()
    data["game_spacing_minutes"] = coerce_game_spacing_minutes(matrix)
    data["updated_at"] = _now_iso()
    data["updated_by"] = str(updated_by or "")
    _atomic_write_text(game_spacing_rules_path(), json.dumps(_json_safe(data), indent=2))
    return data


# ---------------------------------------------------------------------------
# Season configuration template archive (SQLite on the persistent data disk)
# ---------------------------------------------------------------------------

TEMPLATE_DB_FILENAME = "bll_scheduler.db"


def template_db_path() -> Path:
    """SQLite database holding archived season configuration templates."""
    return get_data_dir() / TEMPLATE_DB_FILENAME


def _template_connect():
    import sqlite3

    path = template_db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS template_archive (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            season_label TEXT NOT NULL,
            archived_at TEXT NOT NULL,
            archived_by TEXT NOT NULL DEFAULT '',
            is_official INTEGER NOT NULL DEFAULT 1,
            config_json TEXT NOT NULL,
            xlsx_bytes BLOB,
            csv_text TEXT
        )
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_template_archive_label ON template_archive(season_label)")
    return conn


def _template_row_to_dict(row: Any, include_payload: bool = True) -> Dict[str, Any]:
    out = {
        "id": int(row["id"]),
        "season_label": str(row["season_label"]),
        "archived_at": str(row["archived_at"]),
        "archived_by": str(row["archived_by"] or ""),
        "is_official": bool(row["is_official"]),
    }
    if include_payload:
        out["config_json"] = row["config_json"]
        out["xlsx_bytes"] = bytes(row["xlsx_bytes"]) if row["xlsx_bytes"] is not None else None
        out["csv_text"] = row["csv_text"]
    return out


def archive_season_template(
    cfg: Union[SeasonConfig, Dict[str, Any], str],
    archived_by: str = "",
    is_official: bool = True,
) -> Dict[str, Any]:
    """Store a finalized season configuration snapshot (JSON + .xlsx + .csv) in the template archive.

    If the newest archived snapshot for the same season label has identical configuration,
    nothing new is written and that existing record is returned.
    """
    from .auth import require_edit_permission
    require_edit_permission()
    from .config import export_config_to_csv_bytes, export_to_workbook

    season_cfg = _to_config(cfg)
    label = str(season_cfg.season_label or "Season").strip() or "Season"
    config_json = json.dumps(_json_safe(season_cfg.to_dict()), sort_keys=True)
    try:
        xlsx_bytes: Optional[bytes] = export_to_workbook(season_cfg)
    except Exception:
        xlsx_bytes = None
    try:
        csv_text: Optional[str] = export_config_to_csv_bytes(season_cfg).decode("utf-8-sig")
    except Exception:
        csv_text = None
    conn = _template_connect()
    try:
        latest = conn.execute(
            "SELECT * FROM template_archive WHERE season_label = ? ORDER BY archived_at DESC, id DESC LIMIT 1",
            (label,),
        ).fetchone()
        if latest is not None and latest["config_json"] == config_json:
            if is_official and not latest["is_official"]:
                conn.execute("UPDATE template_archive SET is_official = 1 WHERE id = ?", (latest["id"],))
                conn.commit()
                latest = conn.execute("SELECT * FROM template_archive WHERE id = ?", (latest["id"],)).fetchone()
            return _template_row_to_dict(latest)
        cur = conn.execute(
            "INSERT INTO template_archive (season_label, archived_at, archived_by, is_official, config_json, xlsx_bytes, csv_text) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (label, _now_iso(), str(archived_by or ""), 1 if is_official else 0, config_json, xlsx_bytes, csv_text),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM template_archive WHERE id = ?", (cur.lastrowid,)).fetchone()
        return _template_row_to_dict(row)
    finally:
        conn.close()


def list_archived_templates(limit: int = 6) -> List[Dict[str, Any]]:
    """Newest archived template per season label, newest first (metadata only), at most ``limit``."""
    limit = max(0, int(limit))
    conn = _template_connect()
    try:
        rows = conn.execute(
            "SELECT id, season_label, archived_at, archived_by, is_official FROM template_archive "
            "ORDER BY archived_at DESC, id DESC"
        ).fetchall()
    finally:
        conn.close()
    seen = set()
    out: List[Dict[str, Any]] = []
    for row in rows:
        key = str(row["season_label"]).strip().lower()
        if key in seen:
            continue
        seen.add(key)
        out.append(_template_row_to_dict(row, include_payload=False))
        if len(out) >= limit:
            break
    return out


def get_archived_template(template_id: int) -> Optional[Dict[str, Any]]:
    """Full archived template record (config_json, xlsx_bytes, csv_text) or None."""
    conn = _template_connect()
    try:
        row = conn.execute("SELECT * FROM template_archive WHERE id = ?", (int(template_id),)).fetchone()
    finally:
        conn.close()
    if row is None:
        return None
    rec = _template_row_to_dict(row)
    if rec["xlsx_bytes"] is None or rec["csv_text"] is None:
        try:
            from .config import export_config_to_csv_bytes, export_to_workbook
            cfg = SeasonConfig.from_json(rec["config_json"])
            if rec["xlsx_bytes"] is None:
                rec["xlsx_bytes"] = export_to_workbook(cfg)
            if rec["csv_text"] is None:
                rec["csv_text"] = export_config_to_csv_bytes(cfg).decode("utf-8-sig")
        except Exception:
            pass
    return rec


def count_archived_templates() -> int:
    conn = _template_connect()
    try:
        return int(conn.execute("SELECT COUNT(*) FROM template_archive").fetchone()[0])
    finally:
        conn.close()


def seed_default_archived_templates(
    template_paths: Optional[List[Union[str, Path]]] = None,
    archived_by: str = "built-in",
    min_entries: int = 2,
) -> List[Dict[str, Any]]:
    """Idempotently archive historical configuration workbooks supplied by the caller.

    Only runs while the archive holds fewer than ``min_entries`` rows. Paths are passed in
    by the app so this module stays league-agnostic. Returns the records added.
    """
    from .config import load_from_workbook

    if not template_paths or count_archived_templates() >= int(min_entries):
        return []
    added: List[Dict[str, Any]] = []
    for p in template_paths:
        path = Path(p)
        if not path.is_file():
            continue
        try:
            cfg = load_from_workbook(path)
            added.append(archive_season_template(cfg, archived_by=archived_by, is_official=True))
        except Exception:
            continue
    return added


def _archive_saved_season(season_id: str, archived_by: str = "") -> None:
    """Best-effort: archive the saved season's configuration as a finalized template."""
    try:
        state = load_season_state(season_id)
        meta = state.get("metadata") or {}
        archive_season_template(
            state["config"],
            archived_by=archived_by or str(meta.get("saved_by") or ""),
            is_official=True,
        )
    except Exception:
        pass


# ---------------------------------------------------------------------------
# League branding (SQLite on the persistent data disk)
# ---------------------------------------------------------------------------

DEFAULT_BRAND_COLOR = "#D4202E"
BRANDING_LOGO_MODES = ("default", "custom", "none")


def _branding_connect():
    import sqlite3

    path = template_db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS league_branding (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            league_name TEXT,
            baseline_league_name TEXT,
            brand_color TEXT,
            league_logo_mode TEXT NOT NULL DEFAULT 'default',
            league_logo_bytes BLOB,
            league_logo_mime TEXT,
            corner_icon_mode TEXT NOT NULL DEFAULT 'default',
            corner_icon_bytes BLOB,
            corner_icon_mime TEXT,
            updated_at TEXT,
            updated_by TEXT NOT NULL DEFAULT ''
        )
        """
    )
    return conn


def _active_config_league_name() -> str:
    """League name of the active shared season, or '' when none is saved."""
    try:
        sid = get_active_season_id()
        if sid:
            name = str(load_season_state(sid)["config"].league_name or "").strip()
            if name:
                return name
    except Exception:
        pass
    return ""


def _normalize_brand_color(value: Any) -> str:
    text = str(value or "").strip()
    if re.fullmatch(r"#[0-9a-fA-F]{6}", text):
        return text.upper()
    if re.fullmatch(r"#[0-9a-fA-F]{3}", text):
        return ("#" + "".join(ch * 2 for ch in text[1:])).upper()
    return DEFAULT_BRAND_COLOR


def _normalize_logo_mime(data: bytes, mime: Optional[str]) -> str:
    if data[:4] == b"\x89PNG":
        return "image/png"
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    m = str(mime or "").strip().lower()
    if m == "image/jpg":
        m = "image/jpeg"
    if m in {"image/png", "image/jpeg", "image/webp"}:
        return m
    raise StorageError("Logo uploads must be PNG, JPG, or WEBP images.")


def _branding_row() -> Optional[Dict[str, Any]]:
    conn = _branding_connect()
    try:
        row = conn.execute("SELECT * FROM league_branding WHERE id = 1").fetchone()
    finally:
        conn.close()
    return dict(row) if row is not None else None


def get_league_branding(fallback_league_name: str = "") -> Dict[str, Any]:
    """Return the persisted league branding with defaults filled in.

    Modes: ``default`` (built-in league artwork, resolved by the app), ``custom``
    (uploaded bytes), ``none`` (show nothing). ``league_name`` falls back to the
    active shared season's league name, then ``fallback_league_name``, then ''.
    """
    row = _branding_row() or {}
    stored_name = str(row.get("league_name") or "").strip()
    league_name = stored_name or _active_config_league_name() or str(fallback_league_name or "").strip()
    logo_mode = str(row.get("league_logo_mode") or "default")
    corner_mode = str(row.get("corner_icon_mode") or "default")
    if logo_mode not in BRANDING_LOGO_MODES:
        logo_mode = "default"
    if corner_mode not in BRANDING_LOGO_MODES:
        corner_mode = "default"
    logo_bytes = bytes(row["league_logo_bytes"]) if logo_mode == "custom" and row.get("league_logo_bytes") else None
    corner_bytes = bytes(row["corner_icon_bytes"]) if corner_mode == "custom" and row.get("corner_icon_bytes") else None
    if logo_mode == "custom" and not logo_bytes:
        logo_mode = "none"
    if corner_mode == "custom" and not corner_bytes:
        corner_mode = "none"
    return {
        "configured": bool(row),
        "league_name": league_name,
        "league_name_stored": stored_name,
        "baseline_league_name": str(row.get("baseline_league_name") or ""),
        "brand_color": _normalize_brand_color(row.get("brand_color") or DEFAULT_BRAND_COLOR),
        "league_logo_mode": logo_mode,
        "league_logo_bytes": logo_bytes,
        "league_logo_mime": (row.get("league_logo_mime") or "image/png") if logo_bytes else None,
        "corner_icon_mode": corner_mode,
        "corner_icon_bytes": corner_bytes,
        "corner_icon_mime": (row.get("corner_icon_mime") or "image/png") if corner_bytes else None,
        "updated_at": row.get("updated_at"),
        "updated_by": row.get("updated_by") or "",
    }


def _write_branding_row(values: Dict[str, Any]) -> None:
    conn = _branding_connect()
    try:
        conn.execute(
            """
            INSERT INTO league_branding (
                id, league_name, baseline_league_name, brand_color,
                league_logo_mode, league_logo_bytes, league_logo_mime,
                corner_icon_mode, corner_icon_bytes, corner_icon_mime,
                updated_at, updated_by
            ) VALUES (1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                league_name = excluded.league_name,
                baseline_league_name = excluded.baseline_league_name,
                brand_color = excluded.brand_color,
                league_logo_mode = excluded.league_logo_mode,
                league_logo_bytes = excluded.league_logo_bytes,
                league_logo_mime = excluded.league_logo_mime,
                corner_icon_mode = excluded.corner_icon_mode,
                corner_icon_bytes = excluded.corner_icon_bytes,
                corner_icon_mime = excluded.corner_icon_mime,
                updated_at = excluded.updated_at,
                updated_by = excluded.updated_by
            """,
            (
                values.get("league_name"),
                values.get("baseline_league_name"),
                values.get("brand_color"),
                values.get("league_logo_mode") or "default",
                values.get("league_logo_bytes"),
                values.get("league_logo_mime"),
                values.get("corner_icon_mode") or "default",
                values.get("corner_icon_bytes"),
                values.get("corner_icon_mime"),
                _now_iso(),
                str(values.get("updated_by") or ""),
            ),
        )
        conn.commit()
    finally:
        conn.close()


def _branding_state_for_update() -> Dict[str, Any]:
    row = _branding_row()
    if row is None:
        return {
            "league_name": None,
            "baseline_league_name": None,
            "brand_color": None,
            "league_logo_mode": "default",
            "league_logo_bytes": None,
            "league_logo_mime": None,
            "corner_icon_mode": "default",
            "corner_icon_bytes": None,
            "corner_icon_mime": None,
        }
    return row


def save_league_branding(
    league_name: Optional[str] = None,
    brand_color: Optional[str] = None,
    league_logo_bytes: Optional[bytes] = None,
    league_logo_mime: Optional[str] = None,
    corner_icon_bytes: Optional[bytes] = None,
    corner_icon_mime: Optional[str] = None,
    clear_league_logo: bool = False,
    clear_corner_icon: bool = False,
    current_league_name: str = "",
    updated_by: str = "",
) -> Dict[str, Any]:
    """Persist league branding edits.

    ``None`` arguments leave that field unchanged. Corner icon rule: while the
    corner icon is still the built-in default, changing the league name, uploading
    or clearing the league logo, or clearing the corner icon switches the corner
    icon to ``none`` (no upper-left logo) unless a corner icon is uploaded in the
    same save. Uploading a corner icon always makes it ``custom``.
    """
    from .auth import require_edit_permission
    require_edit_permission(admin_only=True)
    state = _branding_state_for_update()
    before = get_league_branding(fallback_league_name=current_league_name)
    effective_before = before["league_name"] or str(current_league_name or "").strip()
    if not state.get("baseline_league_name"):
        state["baseline_league_name"] = effective_before or None

    name_changed = False
    if league_name is not None:
        new_name = str(league_name).strip()
        if new_name:
            name_changed = bool(effective_before) and new_name != effective_before
            state["league_name"] = new_name
    if brand_color is not None:
        state["brand_color"] = _normalize_brand_color(brand_color)

    logo_changed = False
    if league_logo_bytes:
        data = bytes(league_logo_bytes)
        state["league_logo_mode"] = "custom"
        state["league_logo_bytes"] = data
        state["league_logo_mime"] = _normalize_logo_mime(data, league_logo_mime)
        logo_changed = True
    elif clear_league_logo:
        state["league_logo_mode"] = "none"
        state["league_logo_bytes"] = None
        state["league_logo_mime"] = None
        logo_changed = True

    if corner_icon_bytes:
        data = bytes(corner_icon_bytes)
        state["corner_icon_mode"] = "custom"
        state["corner_icon_bytes"] = data
        state["corner_icon_mime"] = _normalize_logo_mime(data, corner_icon_mime)
    elif clear_corner_icon:
        state["corner_icon_mode"] = "none"
        state["corner_icon_bytes"] = None
        state["corner_icon_mime"] = None
    elif (name_changed or logo_changed) and str(state.get("corner_icon_mode") or "default") == "default":
        state["corner_icon_mode"] = "none"
        state["corner_icon_bytes"] = None
        state["corner_icon_mime"] = None

    state["updated_by"] = updated_by
    _write_branding_row(state)
    return get_league_branding(fallback_league_name=current_league_name)


def sync_branding_league_name(league_name: str, previous_league_name: str = "", updated_by: str = "") -> Dict[str, Any]:
    """Keep branding in step when the league name changes from a loaded workbook or Season Inputs.

    A changed name counts as a branding change (see ``save_league_branding``).
    """
    from .auth import require_edit_permission
    require_edit_permission()
    new_name = str(league_name or "").strip()
    prev = str(previous_league_name or "").strip()
    current = get_league_branding(fallback_league_name=prev)
    if not new_name:
        return current
    if current["league_name_stored"] == new_name:
        return current
    if prev and new_name == prev and not current["league_name_stored"]:
        return current
    if not prev and not current["league_name_stored"] and new_name == current["league_name"]:
        return current
    return save_league_branding(
        league_name=new_name,
        current_league_name=prev or current["league_name"],
        updated_by=updated_by,
    )


def reset_league_branding() -> Dict[str, Any]:
    """Remove all saved branding so the built-in default league artwork and name apply again.

    Returns the branding as it was before the reset (so callers can restore a baseline league name).
    """
    from .auth import require_edit_permission
    require_edit_permission(admin_only=True)
    previous = get_league_branding()
    conn = _branding_connect()
    try:
        conn.execute("DELETE FROM league_branding WHERE id = 1")
        conn.commit()
    finally:
        conn.close()
    return previous
