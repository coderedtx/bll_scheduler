"""
Command-line interface for bll_scheduler.

Usage:
  python -m bll_scheduler --workbook inputs/Bellaire_Little_League_Season_Configuration_Template.xlsx --out schedule.xlsx
  python -m bll_scheduler --preset sept11 --out sept11_schedule.xlsx
"""

from __future__ import annotations

import argparse
from pathlib import Path

from .config import (
    load_bll_fall_2026_template,
    load_bll_sept11_benchmark,
    load_from_workbook,
    load_generic_spring_sample,
)
from .exports import export_schedule_csv, export_schedule_excel
from .solver import generate_schedule
from .validator import build_rules_report


def main() -> None:
    parser = argparse.ArgumentParser(description="Generic Little League Scheduling Engine (CP-SAT)")
    src = parser.add_mutually_exclusive_group(required=True)
    src.add_argument("--workbook", type=str, help="Path to Excel season configuration workbook (.xlsx)")
    src.add_argument(
        "--preset",
        choices=["fall2026", "sept11", "spring_sample"],
        help="Built-in season preset",
    )
    parser.add_argument("--out", type=str, default="schedule_output.xlsx", help="Output path (.xlsx or .csv)")
    parser.add_argument("--flex", action="store_true", help="Enable ordered flex rules (overrides workbook setting)")
    args = parser.parse_args()

    if args.workbook:
        cfg = load_from_workbook(args.workbook)
    elif args.preset == "fall2026":
        cfg = load_bll_fall_2026_template()
    elif args.preset == "sept11":
        cfg = load_bll_sept11_benchmark()
    else:
        cfg = load_generic_spring_sample()

    if args.flex:
        cfg.flex.enabled = True

    print(f"Solving {cfg.league_name} — {cfg.season_label} ({len(cfg.divisions)} divisions)...")
    res = generate_schedule(cfg)
    report = build_rules_report(res.schedule_df, cfg)
    print(f"Solved in {res.solve_seconds:.2f}s | Stage timings: {res.stage_timings}")
    print(report.to_string(index=False))

    out_path = Path(args.out)
    if out_path.suffix.lower() == ".csv":
        out_path.write_bytes(export_schedule_csv(res.schedule_df))
    else:
        out_path.write_bytes(export_schedule_excel(res.schedule_df, cfg, report))
    print(f"Saved output to {out_path.resolve()}")


if __name__ == "__main__":
    main()
