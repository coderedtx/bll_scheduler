"""
Command-line entry point for a remote (cloud) schedule solve.

GitHub Actions runs this on a large Linux runner so the small web server never
has to hold the solver in memory:

    python -m bll_scheduler.remote_runner --config jobs/<job_id>/config.json \
        --out-dir out --job-id <job_id> --stage-time-limit 120 --polish-time-limit 30

The config file is the lossless SeasonConfig.to_json() serialization used by
shared season storage, so Soft & Flex Rules, Date-Window Rules, Scrimmages,
Special Events, Coach Assignments, and every other setting survive the trip.

Outputs written to --out-dir:
    result.json     job status, schedule rows/columns, attrs, stage timings,
                    capacity report, flex log, and the config snapshot
    schedule.xlsx   formatted workbook (same export as the app)
    schedule.csv    plain schedule CSV
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import traceback
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional

RESULT_FORMAT_VERSION = 1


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
    if isinstance(value, float) and value != value:  # NaN
        return None
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


def load_config_file(path: Path):
    """Load a serialized SeasonConfig (plain config JSON, or a wrapper with a 'config' key)."""
    from .config import SeasonConfig

    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if isinstance(data, dict) and isinstance(data.get("config"), dict) and "divisions" not in data:
        data = data["config"]
    return SeasonConfig.from_dict(data)


def schedule_to_payload(df) -> Dict[str, Any]:
    columns = [str(c) for c in df.columns]
    rows = []
    for rec in df.to_dict(orient="records"):
        rows.append([_json_safe(rec.get(c)) for c in df.columns])
    return {"schedule_columns": columns, "schedule_rows": rows}


def run_remote_solve(
    config_path: Path,
    out_dir: Path,
    job_id: str = "",
    stage_time_limit_sec: float = 120.0,
    polish_time_limit_sec: float = 30.0,
) -> Dict[str, Any]:
    """Solve the serialized config and write result.json / schedule.xlsx / schedule.csv."""
    from .capacity import check_capacity
    from .exports import export_schedule_csv, export_schedule_excel
    from .solver import generate_schedule

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    started = time.perf_counter()
    payload: Dict[str, Any] = {
        "format_version": RESULT_FORMAT_VERSION,
        "job_id": str(job_id or ""),
        "status": "error",
        "error": "",
        "runtime_sec": 0.0,
        "solved_at_iso": "",
        "schedule_columns": [],
        "schedule_rows": [],
        "attrs": {},
        "stage_timings": {},
        "flex_log": [],
        "capacity_report": None,
        "config": None,
    }
    cfg = None
    try:
        cfg = load_config_file(Path(config_path))
        payload["config"] = cfg.to_dict()
        capacity_report = check_capacity(cfg)
        payload["capacity_report"] = _json_safe(capacity_report.to_dict())
        res = generate_schedule(
            cfg,
            stage_time_limit_sec=float(stage_time_limit_sec),
            polish_time_limit_sec=float(polish_time_limit_sec),
        )
        df = res.schedule_df
        payload.update(schedule_to_payload(df))
        payload["attrs"] = _json_safe(dict(res.attrs or {}))
        payload["stage_timings"] = _json_safe(dict(res.stage_timings or {}))
        payload["flex_log"] = _json_safe(list(res.flex_log or []))
        if res.capacity_report is not None and hasattr(res.capacity_report, "to_dict"):
            payload["capacity_report"] = _json_safe(res.capacity_report.to_dict())
        payload["solve_seconds"] = float(res.solve_seconds)
        payload["status"] = "ok"
        payload["solved_at_iso"] = datetime.now(timezone.utc).replace(microsecond=0).isoformat()

        (out_dir / "schedule.csv").write_bytes(export_schedule_csv(df))
        try:
            from .validator import build_rules_report

            rules = build_rules_report(df, cfg)
        except Exception:
            rules = None
        (out_dir / "schedule.xlsx").write_bytes(export_schedule_excel(df, cfg, rules))
    except Exception as exc:  # report the failure back to the app instead of dying silently
        payload["status"] = "error"
        payload["error"] = f"{type(exc).__name__}: {exc}"
        payload["traceback"] = traceback.format_exc()[-4000:]
    payload["runtime_sec"] = round(time.perf_counter() - started, 3)
    (out_dir / "result.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return payload


def main(argv: Optional[list] = None) -> int:
    parser = argparse.ArgumentParser(description="Remote schedule solve runner")
    parser.add_argument("--config", required=True, help="Path to serialized SeasonConfig JSON")
    parser.add_argument("--out-dir", required=True, help="Directory for result.json and exports")
    parser.add_argument("--job-id", default="", help="Job id echoed into result.json")
    parser.add_argument("--stage-time-limit", type=float, default=120.0)
    parser.add_argument("--polish-time-limit", type=float, default=30.0)
    args = parser.parse_args(argv)

    payload = run_remote_solve(
        Path(args.config),
        Path(args.out_dir),
        job_id=args.job_id,
        stage_time_limit_sec=args.stage_time_limit,
        polish_time_limit_sec=args.polish_time_limit,
    )
    if payload["status"] == "ok":
        print(
            f"Remote solve {payload['job_id'] or ''} ok: {len(payload['schedule_rows'])} rows "
            f"in {payload.get('solve_seconds', payload['runtime_sec'])}s"
        )
        return 0
    print(f"Remote solve {payload['job_id'] or ''} failed: {payload['error']}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
