"""
bll_scheduler — Generic, configuration-driven Little League scheduling engine.

Decoupled from any UI framework so it can power Streamlit, a CLI, or a
standalone web frontend for any Little League season (Fall, Spring, or custom).
"""

from .config import (
    BlackoutRule,
    HolidayBlackout,
    HOLIDAY_CATEGORIES,
    HOLIDAY_SCOPES,
    blackout_rules_to_holidays,
    expand_holidays_to_blackout_rules,
    suggest_holidays_for_season,
    CoachAssignment,
    DateWindowRule,
    FieldRule,
    RiceDayConfig,
    ScrimmageRule,
    SpecialEventRule,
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
from .validator import build_rules_report, find_coach_conflicts, verify_schedule_independent

__all__ = [
    "BlackoutRule",
    "HolidayBlackout",
    "HOLIDAY_CATEGORIES",
    "HOLIDAY_SCOPES",
    "blackout_rules_to_holidays",
    "expand_holidays_to_blackout_rules",
    "suggest_holidays_for_season",
    "CoachAssignment",
    "DateWindowRule",
    "FieldRule",
    "RiceDayConfig",
    "ScrimmageRule",
    "SpecialEventRule",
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

from .assistant import (
    answer_local,
    answer_question,
    is_llm_configured,
    search_guidelines,
    simulate_field_closure,
)
from .audit import (
    archive_and_reset_audit_log,
    audit_log_to_csv,
    diff_configs,
    load_audit_log,
    record_audit_event,
)
from .exports import (
    build_bll_website_records,
    build_csv_filename,
    build_daily_field_sheet_df,
    build_ics_filename,
    build_json_filename,
    export_bll_website_json,
    export_daily_sheets_html,
    export_ics_bytes,
)
from .guidelines import (
    get_current_guidelines,
    get_guideline_version,
    list_guideline_versions,
    save_new_guideline_version,
)
from .notifications import (
    build_eml_bytes,
    build_rainedout_sms_blurb,
    build_rainout_email_draft,
    contacts_from_csv,
    contacts_to_csv,
    is_email_configured,
    load_contacts,
    save_contacts,
    select_affected_recipients,
    send_email_notification,
)
