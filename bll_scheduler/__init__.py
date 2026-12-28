"""
bll_scheduler — Generic, configuration-driven Little League scheduling engine.

Decoupled from any UI framework so it can power Streamlit, a CLI, or a
standalone web frontend for any Little League season (Fall, Spring, or custom).
"""

from .config import (
    BlackoutRule,
    DivisionConfig,
    FlexConfig,
    SeasonConfig,
    export_to_workbook,
    load_bll_fall_2026_template,
    load_bll_sept11_benchmark,
    load_from_workbook,
    load_generic_spring_sample,
)
from .exports import export_schedule_csv, export_schedule_excel
from .rainouts import (
    apply_surgical_makeups,
    find_surgical_makeups,
    reoptimize_minimal_disruption,
)
from .solver import SolveResult, generate_schedule
from .validator import build_rules_report, verify_schedule_independent

__all__ = [
    "BlackoutRule",
    "DivisionConfig",
    "FlexConfig",
    "SeasonConfig",
    "SolveResult",
    "apply_surgical_makeups",
    "build_rules_report",
    "export_schedule_csv",
    "export_schedule_excel",
    "export_to_workbook",
    "find_surgical_makeups",
    "generate_schedule",
    "load_bll_fall_2026_template",
    "load_bll_sept11_benchmark",
    "load_from_workbook",
    "load_generic_spring_sample",
    "reoptimize_minimal_disruption",
    "verify_schedule_independent",
]
