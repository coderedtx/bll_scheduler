"""
Bellaire Little League (Generic) Scheduling Solver — Streamlit Dashboard UI.

Run with:
  streamlit run app.py
"""

from __future__ import annotations

import html
import logging
import os
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional

import pandas as pd
import streamlit as st

from bll_scheduler import (
    BlackoutRule,
    HOLIDAY_CATEGORIES,
    HOLIDAY_SCOPES,
    HolidayBlackout,
    expand_holidays_to_blackout_rules,
    suggest_holidays_for_season,
    CoachAssignment,
    DivisionConfig,
    FlexConfig,
    SeasonConfig,
    apply_surgical_makeups,
    build_rules_report,
    export_schedule_csv,
    export_schedule_excel,
    export_to_workbook,
    find_surgical_makeups,
    generate_schedule,
    load_bll_fall_2026_template,
    load_from_workbook,
    load_generic_spring_sample,
    reoptimize_minimal_disruption,
    verify_schedule_independent,
)
from bll_scheduler.config import (DateWindowRule, FieldRule, RiceDayConfig, SPECIAL_EVENT_TYPES, ScrimmageRule, SpecialEventRule, format_weekdays_list, parse_optional_date, parse_weekdays_list)
from bll_scheduler import (
    audit,
    auth,
    build_csv_filename,
    build_ics_filename,
    build_json_filename,
    export_bll_website_json,
    export_ics_bytes,
    guidelines,
    storage,
    ui_tabs,
)
from bll_scheduler.auth import AuthError
from bll_scheduler.action_confirmation import confirm_action, confirmed_download_button, render_action_confirmation, flush_action_toasts, clear_action_confirmation
from bll_scheduler.storage import StorageError

REPO_ROOT = Path(__file__).resolve().parent


def _read_only() -> bool:
    return auth.is_read_only(st.session_state.get("auth_user") or {})


def _write_options(
    disabled: bool = False,
    message: Optional[str] = None,
    help: Optional[str] = None,
    preserve_help: bool = False,
) -> Dict[str, Any]:
    """Widget options that disable editing controls for Read Only accounts."""
    options: Dict[str, Any] = {"disabled": bool(disabled) or _read_only()}
    if _read_only() and message:
        options["help"] = message
    elif preserve_help:
        options["help"] = help
    return options


def _init_state() -> None:
    if "season_config" not in st.session_state:
        try:
            st.session_state["season_config"] = load_bll_fall_2026_template(repo_root=REPO_ROOT)
            st.session_state["config_source"] = "BLL Fall 2026 Template"
        except Exception:
            st.session_state["season_config"] = load_generic_spring_sample()
            st.session_state["config_source"] = "Generic Spring League Sample"
    if "solve_result" not in st.session_state:
        st.session_state["solve_result"] = None
    if "schedule_df" not in st.session_state:
        st.session_state["schedule_df"] = None
    if "rainout_preview" not in st.session_state:
        st.session_state["rainout_preview"] = None
    if "last_rainout_report" not in st.session_state:
        st.session_state["last_rainout_report"] = None
    if "last_rainout_as_of" not in st.session_state:
        st.session_state["last_rainout_as_of"] = None


def _active_season_id() -> str:
    loaded = st.session_state.get("loaded_shared_season")
    if loaded:
        return str(loaded)
    cfg = st.session_state.get("season_config")
    label = getattr(cfg, "season_label", "") if cfg else ""
    try:
        return storage.slugify_season_id(label or "default-season")
    except Exception:
        return "default-season"


def _log_audit(action: str, summary: str, diff: Dict[str, Any] | None = None) -> None:
    u = _current_user()
    if _read_only():
        return
    try:
        audit.record_audit_event(
            _active_season_id(),
            action=action,
            summary=summary,
            user_email=str(u.get("email", "")),
            user_name=str(u.get("name", "")),
            diff=diff,
        )
    except Exception:
        pass


def _inject_brand_css(primary_color: str) -> None:
    color = primary_color or "#D4202E"
    st.session_state["_action_confirmation_color"] = color
    try:
        _hex = color.lstrip("#")
        if len(_hex) == 3:
            _hex = "".join(ch * 2 for ch in _hex)
        _r, _g, _b = int(_hex[0:2], 16), int(_hex[2:4], 16), int(_hex[4:6], 16)
    except ValueError:
        _r, _g, _b = 212, 32, 46
    fade = f"rgba({_r}, {_g}, {_b}, 0.07)"
    st.markdown(
        f"""
        <style>
        @import url('https://fonts.googleapis.com/css2?family=Oswald:wght@400;500;600;700&display=swap');
        .bll-sidebar-brand-title {{
            font-family: 'Oswald', 'Arial Narrow', sans-serif !important;
            font-weight: 500 !important;
            font-size: 1.42rem !important;
            line-height: 1.3 !important;
            letter-spacing: 0.02em !important;
            text-align: center !important;
            color: #1f1f1f !important;
            margin: 6px 0 6px 0 !important;
            padding: 0 !important;
        }}
        .bll-sidebar-brand-sub {{
            text-align: center !important;
        }}
        html body [data-testid="stSidebar"] .bll-sidebar-brand-sub {{
            line-height: 1.4 !important;
        }}
        html body [data-testid="stSidebar"] [data-testid="stMarkdownContainer"]:has(> .bll-sidebar-brand-title) {{
            margin-bottom: 0 !important;
        }}
        /* Global override: NO heavy solid-red filled buttons anywhere — use soft ATS blush fill */
        .stButton > button[kind="primary"],
        .stDownloadButton > button[kind="primary"],
        button[data-testid="stBaseButton-primary"],
        button[data-testid="stBaseButton-primaryFormSubmit"] {{
            background: #FFF5F5 !important;
            background-color: #FFF5F5 !important;
            border: 1px solid #E8B8BC !important;
            border-left: 4px solid {color} !important;
            border-radius: 8px !important;
            color: #B81D29 !important;
            font-weight: 700 !important;
            box-shadow: 0 1px 2px rgba(0, 0, 0, 0.03) !important;
        }}
        .stButton > button[kind="primary"] p,
        .stDownloadButton > button[kind="primary"] p,
        button[data-testid="stBaseButton-primary"] p,
        button[data-testid="stBaseButton-primaryFormSubmit"] p {{
            color: #B81D29 !important;
            font-weight: 700 !important;
        }}
        .stButton > button[kind="primary"]:hover,
        .stDownloadButton > button[kind="primary"]:hover,
        button[data-testid="stBaseButton-primary"]:hover,
        button[data-testid="stBaseButton-primaryFormSubmit"]:hover {{
            background: #F9DFDF !important;
            background-color: #F9DFDF !important;
            border-color: {color} !important;
            border-left: 4px solid {color} !important;
            color: #991B1B !important;
            filter: none !important;
        }}
        /* Replace heavy solid-red multiselect chips with soft ATS light-red fill.
           Newer Streamlit uses [data-tag]; older versions use [data-baseweb="tag"]. */
        html body [data-testid="stAppViewContainer"] [data-testid="stMultiSelect"] [data-baseweb="tag"],
        html body [data-testid="stAppViewContainer"] [data-baseweb="select"] [data-baseweb="tag"],
        html body [data-testid="stAppViewContainer"] span[data-baseweb="tag"],
        html body [data-testid="stAppViewContainer"] .stMultiSelect span[data-baseweb="tag"],
        html body [data-testid="stAppViewContainer"] [data-testid="stMultiSelect"] [data-tag],
        html body [data-testid="stAppViewContainer"] [data-testid="stMultiSelectTagsContainer"] [data-tag] {{
            background: #FFF5F5 !important;
            background-color: #FFF5F5 !important;
            color: #B81D29 !important;
            border: 1px solid #E8B8BC !important;
            border-radius: 6px !important;
            font-weight: 500 !important;
            box-sizing: border-box !important;
        }}
        html body [data-testid="stAppViewContainer"] [data-testid="stMultiSelect"] [data-baseweb="tag"] *,
        html body [data-testid="stAppViewContainer"] span[data-baseweb="tag"] *,
        html body [data-testid="stAppViewContainer"] [data-testid="stMultiSelect"] [data-tag] *,
        html body [data-testid="stAppViewContainer"] [data-testid="stMultiSelectTagsContainer"] [data-tag] * {{
            color: #B81D29 !important;
            fill: #B81D29 !important;
            background: transparent !important;
        }}
        html body [data-testid="stAppViewContainer"] [data-testid="stMultiSelect"] [data-tag]:hover {{
            border-color: {color} !important;
        }}
        html body .bll-logo-row {{
            display: flex;
            width: 100%;
            line-height: 0;
        }}
        html body .bll-logo-row.bll-logo-right {{
            justify-content: flex-end;
        }}
        html body .bll-logo-row.bll-logo-center {{
            justify-content: center;
            padding-top: 8px;
        }}
        html body .bll-logo-row img {{
            display: block;
            width: 124px;
            max-width: 100%;
            height: auto;
            object-fit: contain;
        }}
        html body .bll-logo-row img.bll-app-icon {{
            aspect-ratio: 1 / 1;
            border-radius: 22.37%;
            box-shadow: 0 2px 8px rgba(0, 0, 0, 0.12);
        }}
        html body .bll-logo-center img {{
            width: 80px;
            box-shadow: 0 1px 4px rgba(0, 0, 0, 0.12);
        }}
        html body [data-testid="stMarkdownContainer"]:has(> .bll-logo-row) {{
            margin-bottom: 0 !important;
        }}
        html body .bll-logo-center {{
            margin-bottom: 6px;
        }}
        .bll-header {{
            border-left: 5px solid {color};
            padding-left: 14px;
            margin-bottom: 4px;
        }}
        /* Compact top margin on every tab (pulled up ~3/4 inch to reclaim vertical space). */
        [data-testid="stHeader"] {{
            background: transparent !important;
            height: 1.75rem !important;
            min-height: 1.75rem !important;
        }}
        [data-testid="stMainBlockContainer"], .main .block-container, .block-container {{
            padding-top: 0.75rem !important;
            padding-bottom: 1.5rem !important;
        }}
        .bll-header h2 {{
            padding-top: 0 !important;
            margin-bottom: 6px !important;
            font-size: 1.6rem !important;
            line-height: 1.4 !important;
        }}
        /* Keep logos at natural proportions. */
        [data-testid="stImage"] img {{
            height: auto !important;
            object-fit: contain;
        }}
        /* Tighter left sidebar pulled up cleanly. */
        [data-testid="stSidebarHeader"] {{
            height: 1.5rem !important;
            min-height: 1.5rem !important;
            padding: 0.15rem 0.5rem 0 0.5rem !important;
        }}
        [data-testid="stSidebarContent"] {{
            padding-top: 0 !important;
        }}
        [data-testid="stSidebarUserContent"], [data-testid="stSidebar"] .block-container {{
            padding-top: 0.1rem !important;
        }}
        [data-testid="stSidebar"] [data-testid="stVerticalBlock"] {{
            gap: 0.45rem !important;
        }}
        [data-testid="stSidebar"] hr {{
            margin: 0.25rem 0 !important;
        }}
        [data-testid="stSidebar"] h1, [data-testid="stSidebar"] h2, [data-testid="stSidebar"] h3 {{
            padding: 0.1rem 0 0.2rem 0 !important;
            margin: 0 0 6px 0 !important;
            line-height: 1.4 !important;
        }}
        [data-testid="stSidebar"] [data-testid="stImage"] {{
            margin-bottom: 0 !important;
        }}
        /* Compact, evenly spaced sidebar descriptions. */
        .bll-sidebar-note, .ask-scheduler-sub, .ask-scheduler-mode {{
            font-size: 0.78rem !important;
            line-height: 1.38 !important;
            color: #5f6368;
            margin: 0.15rem 0 0.35rem 0 !important;
            padding: 0 !important;
        }}
        .bll-sidebar-note b {{ color: #3c4043; }}
        [data-testid="stSidebar"] [data-testid="stMarkdownContainer"]:has(> .bll-sidebar-note),
        [data-testid="stSidebar"] [data-testid="stMarkdownContainer"]:has(.ask-scheduler-sub) {{
            margin: 0 !important;
            padding: 0 !important;
        }}
        .ask-scheduler-sub p, .bll-sidebar-note p {{ margin: 0 !important; line-height: 1.35 !important; }}
        /* Ask the Scheduler: minimal chat window. */
        .st-key-ask_the_scheduler_card {{
            border-top: 5px solid {color} !important;
            background: linear-gradient(180deg, {fade} 0%, rgba(255, 255, 255, 0) 70%);
            border-radius: 12px;
            margin-top: 0.15rem;
        }}
        /* Ask the Scheduler card spacing. */
        [data-testid="stSidebar"] .st-key-ask_the_scheduler_card {{
            padding: 10px 9px 10px 9px !important;
            gap: 6px !important;
        }}
        [data-testid="stSidebar"] .st-key-ask_the_scheduler_card .st-key-ask_scheduler_header {{
            display: flex !important;
            flex-direction: row !important;
            flex-wrap: nowrap !important;
            align-items: center !important;
            gap: 2px !important;
            padding: 0 0 7px 2px !important;
            border-bottom: 1px solid #eeeeee;
            min-height: 34px;
        }}
        .st-key-ask_scheduler_header > :first-child {{
            flex: 1 1 auto !important;
            width: auto !important;
            min-width: 0 !important;
        }}
        .ask-scheduler-title {{
            font-size: 0.98rem;
            font-weight: 600;
            color: #303030;
            line-height: 1.2;
            white-space: nowrap;
        }}
        .st-key-ask_scheduler_key {{
            flex: 0 0 auto !important;
            width: auto !important;
            margin-left: auto;
        }}
        [data-testid="stSidebar"] .st-key-ask_scheduler_header .st-key-ask_scheduler_key button,
        [data-testid="stSidebar"] .st-key-ask_scheduler_header .st-key-ask_scheduler_clear button {{
            background: transparent !important;
            border: 0 !important;
            box-shadow: none !important;
            color: #777777 !important;
            min-height: 26px !important;
            height: 26px !important;
            padding: 0 3px !important;
            border-radius: 6px !important;
            gap: 0 !important;
        }}
        [data-testid="stSidebar"] .st-key-ask_scheduler_header .st-key-ask_scheduler_key button:hover,
        [data-testid="stSidebar"] .st-key-ask_scheduler_header .st-key-ask_scheduler_clear button:hover:not(:disabled) {{
            background: #f3f3f3 !important;
            color: #333333 !important;
        }}
        [data-testid="stSidebar"] .st-key-ask_scheduler_header .st-key-ask_scheduler_key button p {{
            font-size: 0.68rem !important;
            color: inherit !important;
            margin: 0 !important;
            white-space: nowrap;
        }}
        [data-testid="stSidebar"] .st-key-ask_scheduler_header .st-key-ask_scheduler_key button svg {{
            display: none !important;
        }}
        .st-key-ask_the_scheduler_card .st-key-ask_scheduler_clear,
        .st-key-ask_the_scheduler_card .st-key-ask_scheduler_send {{
            flex: 0 0 28px !important;
            width: 28px !important;
            min-width: 28px !important;
        }}
        .st-key-ask_scheduler_clear button,
        .st-key-ask_scheduler_send button {{
            width: 28px !important;
            min-width: 28px !important;
            padding: 0 !important;
            justify-content: center !important;
            gap: 0 !important;
        }}
        .st-key-ask_scheduler_clear button [data-testid="stMarkdownContainer"],
        .st-key-ask_scheduler_send button [data-testid="stMarkdownContainer"] {{
            position: absolute !important;
            width: 1px !important;
            height: 1px !important;
            padding: 0 !important;
            overflow: hidden !important;
            clip-path: inset(50%) !important;
            white-space: nowrap !important;
        }}
        .st-key-ask_scheduler_clear button [data-testid="stIconMaterial"],
        .st-key-ask_scheduler_send button [data-testid="stIconMaterial"] {{
            font-size: 18px !important;
            margin: 0 !important;
        }}
        [data-testid="stSidebar"] .st-key-ask_scheduler_header .st-key-ask_scheduler_clear button:disabled {{
            opacity: 0.4;
        }}
        [data-testid="stSidebar"] .st-key-ask_the_scheduler_card .st-key-ask_scheduler_conversation {{
            flex: 1 1 0px !important;
            height: 0px !important;
            min-height: 120px !important;
            max-height: none !important;
            overflow-x: hidden !important;
            overflow-y: auto !important;
            padding: 4px 3px 4px 2px !important;
            gap: 12px !important;
            border: 0 !important;
            scrollbar-width: thin;
            scrollbar-color: #d5d5d5 transparent;
            overscroll-behavior: contain;
        }}
        .st-key-ask_scheduler_conversation > * {{
            flex-shrink: 0 !important;
        }}
        .ask-scheduler-welcome {{
            font-size: 0.88rem;
            line-height: 1.5;
            color: #444444;
            margin: 6px 0 0 0;
        }}
        [data-testid="stSidebar"] .st-key-ask_scheduler_conversation [class*="st-key-ask_starter_"] button {{
            background: #ffffff !important;
            border: 1px solid #e6e6e6 !important;
            border-radius: 10px !important;
            color: #4a4a4a !important;
            min-height: 40px !important;
            height: auto !important;
            padding: 8px 10px !important;
            justify-content: flex-start !important;
            text-align: left !important;
            box-shadow: none !important;
        }}
        [data-testid="stSidebar"] .st-key-ask_scheduler_conversation [class*="st-key-ask_starter_"] button:hover {{
            background: #f6f6f5 !important;
            border-color: #cccccc !important;
            color: #222222 !important;
        }}
        .st-key-ask_scheduler_conversation [class*="st-key-ask_starter_"] button > div,
        .st-key-ask_scheduler_conversation [class*="st-key-ask_starter_"] button [data-testid="stMarkdownContainer"] {{
            width: 100%;
            justify-content: flex-start;
            text-align: left;
        }}
        .st-key-ask_scheduler_conversation [class*="st-key-ask_starter_"] button p {{
            font-size: 0.82rem !important;
            line-height: 1.4 !important;
            text-align: left !important;
            white-space: normal !important;
            margin: 0 !important;
        }}
        [class*="st-key-ask_scheduler_msg_user_"] {{
            width: fit-content !important;
            max-width: 90% !important;
            align-self: flex-end !important;
            margin-left: auto !important;
            background: #f3f2f0;
            border-radius: 14px 14px 4px 14px;
            padding: 8px 11px !important;
        }}
        [class*="st-key-ask_scheduler_msg_assistant_"] {{
            width: 100% !important;
            padding: 0 2px !important;
            background: transparent;
        }}
        .st-key-ask_scheduler_conversation [class*="st-key-ask_scheduler_msg_"] {{
            gap: 0 !important;
            overflow-wrap: anywhere;
        }}
        .st-key-ask_scheduler_conversation [class*="st-key-ask_scheduler_msg_"] p,
        .st-key-ask_scheduler_conversation [class*="st-key-ask_scheduler_msg_"] li,
        .st-key-ask_scheduler_conversation [class*="st-key-ask_scheduler_msg_"] td,
        .st-key-ask_scheduler_conversation [class*="st-key-ask_scheduler_msg_"] th {{
            font-size: 0.85rem !important;
            line-height: 1.5 !important;
            color: #333333;
        }}
        .st-key-ask_scheduler_conversation [data-testid="stMarkdownContainer"] {{
            margin: 0 !important;
        }}
        .st-key-ask_scheduler_conversation [class*="st-key-ask_scheduler_msg_"] p {{
            margin: 0 0 0.65rem 0 !important;
        }}
        .st-key-ask_scheduler_conversation [class*="st-key-ask_scheduler_msg_"] p:last-child {{
            margin-bottom: 0 !important;
        }}
        .st-key-ask_scheduler_conversation ul,
        .st-key-ask_scheduler_conversation ol {{
            padding-left: 1.1rem !important;
            margin: 0.15rem 0 0.5rem 0 !important;
        }}
        .st-key-ask_scheduler_conversation li {{
            margin-bottom: 0.3rem;
        }}
        .st-key-ask_scheduler_conversation :is(h1, h2, h3, h4) {{
            font-size: 0.9rem !important;
            margin: 0.3rem 0 !important;
        }}
        .st-key-ask_scheduler_conversation table {{
            display: block;
            max-width: 100%;
            overflow-x: auto;
        }}
        .st-key-ask_the_scheduler_card .ask-scheduler-mode {{
            font-size: 0.68rem !important;
            line-height: 1.2 !important;
            color: #858585;
            margin: 0 !important;
            padding: 0 2px !important;
        }}
        [data-testid="stSidebar"] .st-key-ask_the_scheduler_card [data-testid="stForm"],
        [data-testid="stSidebar"] .st-key-ask_the_scheduler_card.st-key-ask_the_scheduler_card form {{
            margin: 0 !important;
        }}
        .st-key-ask_the_scheduler_card [data-testid="stForm"] {{
            margin: 0 !important;
            padding: 0 !important;
        }}
        .st-key-ask_the_scheduler_card [data-testid="stForm"] [data-testid="stVerticalBlock"]:not(.st-key-ask_scheduler_composer) {{
            gap: 0 !important;
        }}
        [data-testid="stSidebar"] .st-key-ask_the_scheduler_card .st-key-ask_scheduler_composer {{
            display: flex !important;
            flex-direction: row !important;
            flex-wrap: nowrap !important;
            align-items: center !important;
            gap: 2px !important;
            padding: 3px 3px 3px 6px !important;
            border: 1px solid #dedede;
            border-radius: 18px;
            background: #ffffff;
            box-shadow: 0 1px 3px rgba(0, 0, 0, 0.04);
        }}
        .st-key-ask_scheduler_composer:focus-within {{
            border-color: #b5b5b5;
        }}
        .st-key-ask_scheduler_composer > .st-key-whatif_prompt_input {{
            flex: 1 1 0 !important;
            width: auto !important;
            min-width: 0 !important;
        }}
        .st-key-ask_scheduler_composer [data-testid="stTextInputRootElement"],
        .st-key-ask_scheduler_composer [data-baseweb="input"],
        .st-key-ask_scheduler_composer [data-baseweb="base-input"] {{
            background: transparent !important;
            border: 0 !important;
            box-shadow: none !important;
            min-height: 30px !important;
        }}
        .st-key-ask_scheduler_composer input {{
            padding: 0 !important;
            height: 30px !important;
            min-height: 30px !important;
            font-size: 0.80rem !important;
            background: transparent !important;
            text-overflow: ellipsis;
        }}
        [data-testid="stSidebar"] .st-key-ask_the_scheduler_card .st-key-ask_scheduler_send button {{
            height: 28px !important;
            min-height: 28px !important;
            border-radius: 50% !important;
            background: #f3f2f0 !important;
            border: 0 !important;
            color: #444444 !important;
            box-shadow: none !important;
        }}
        [data-testid="stSidebar"] .st-key-ask_the_scheduler_card .st-key-ask_scheduler_send button:hover {{
            background: #e8e7e4 !important;
            color: {color} !important;
        }}

        /* Keep Streamlit's default negative Markdown margins from collapsing chat labels. */
        [data-testid="stSidebar"] .st-key-ask_the_scheduler_card [data-testid="stMarkdownContainer"]:has(.ask-scheduler-title),
        [data-testid="stSidebar"] .st-key-ask_the_scheduler_card [data-testid="stMarkdownContainer"]:has(.ask-scheduler-mode),
        [data-testid="stSidebar"] .st-key-ask_the_scheduler_card [data-testid="stMarkdownContainer"]:has(.ask-scheduler-welcome),
        [data-testid="stSidebar"] .st-key-ask_scheduler_conversation [data-testid="stMarkdownContainer"] {{
            margin-bottom: 0 !important;
        }}
        [data-testid="stSidebar"] .st-key-ask_scheduler_header [data-testid="stLayoutWrapper"]:has(.st-key-ask_scheduler_key),
        [data-testid="stSidebar"] .st-key-ask_scheduler_header:not(:has(.st-key-ask_scheduler_key)) [data-testid="stLayoutWrapper"]:has(.st-key-ask_scheduler_clear) {{
            margin-left: auto;
            flex: 0 0 auto !important;
            width: auto !important;
        }}
        .st-key-ask_scheduler_conversation [class*="st-key-ask_scheduler_msg_"] {{
            overflow-wrap: anywhere;
            word-break: normal;
        }}
        .st-key-ask_scheduler_conversation table {{
            display: table;
            table-layout: fixed;
            width: 100%;
            border-collapse: collapse;
        }}
        .st-key-ask_scheduler_conversation [class*="st-key-ask_scheduler_msg_"] td,
        .st-key-ask_scheduler_conversation [class*="st-key-ask_scheduler_msg_"] th {{
            font-size: 0.73rem !important;
            line-height: 1.35 !important;
            padding: 3px !important;
            overflow-wrap: anywhere;
        }}
        .st-key-ask_scheduler_composer input::placeholder {{
            font-size: 0.70rem;
            letter-spacing: -0.15px;
            color: #777777;
            opacity: 1;
        }}
        [data-testid="stSidebar"] [data-testid="stLayoutWrapper"]:has(> .st-key-ask_scheduler_scroll),
        [data-testid="stSidebar"] .st-key-ask_scheduler_scroll {{
            display: none !important;
        }}

        [data-testid="stSidebar"] .st-key-ask_the_scheduler_card .ask-scheduler-mode {{
            border-top: 1px solid #eeeeee;
            padding-top: 6px !important;
        }}
        .st-key-ask_scheduler_composer input::placeholder {{
            font-size: 0.71rem !important;
            letter-spacing: -0.1px !important;
        }}


        [data-testid="stSidebar"] div:has(> .st-key-ask_the_scheduler_card) {{
            width: calc(100% + 20px) !important;
            max-width: none !important;
            margin-left: -10px !important;
            margin-right: -10px !important;
            flex-shrink: 0 !important;
        }}
        [data-testid="stSidebar"] .st-key-ask_the_scheduler_card {{
            width: 100% !important;
        }}
        /* Give the conversation only the space left after branding, controls, and the account footer. */
        [data-testid="stSidebarContent"]:has(.st-key-ask_scheduler_conversation) {{
            display: flex !important;
            flex-direction: column !important;
        }}
        [data-testid="stSidebarContent"]:has(.st-key-ask_scheduler_conversation) > [data-testid="stSidebarHeader"] {{
            flex-shrink: 0 !important;
        }}
        [data-testid="stSidebarUserContent"]:has(.st-key-ask_scheduler_conversation) {{
            padding-bottom: 20px !important;
            box-sizing: border-box !important;
        }}
        [data-testid="stSidebarUserContent"]:has(.st-key-ask_scheduler_conversation),
        [data-testid="stSidebarUserContent"]:has(.st-key-ask_scheduler_conversation) > div:has(> [data-testid="stVerticalBlock"] > div > .st-key-ask_the_scheduler_card),
        [data-testid="stSidebarUserContent"]:has(.st-key-ask_scheduler_conversation) > div > [data-testid="stVerticalBlock"]:has(> div > .st-key-ask_the_scheduler_card),
        [data-testid="stSidebar"] div:has(> .st-key-ask_the_scheduler_card),
        [data-testid="stSidebar"] .st-key-ask_the_scheduler_card,
        [data-testid="stSidebar"] .st-key-ask_the_scheduler_card > div:has(> .st-key-ask_scheduler_conversation) {{
            display: flex !important;
            flex-direction: column !important;
            flex: 1 1 0px !important;
            height: 0px !important;
            min-height: auto !important;
        }}
        [data-testid="stSidebar"] .st-key-ask_the_scheduler_card > :not(:has(> .st-key-ask_scheduler_conversation)),
        [data-testid="stSidebarUserContent"]:has(.st-key-ask_scheduler_conversation) > div > [data-testid="stVerticalBlock"]:has(> div > .st-key-ask_the_scheduler_card) > :not(:has(> .st-key-ask_the_scheduler_card)) {{
            flex-shrink: 0 !important;
        }}
        [data-testid="stSidebar"] .st-key-ask_the_scheduler_card > div:has(> .st-key-ask_scheduler_conversation) {{
            min-height: 120px !important;
        }}

        /* Standardized Dashboard top row. */
        .st-key-dash_top_row {{
            container-type: inline-size;
            gap: 8px !important;
        }}
        .st-key-dash_top_row [data-testid="stHorizontalBlock"] {{
            display: flex !important;
            flex-wrap: nowrap !important;
            justify-content: flex-start !important;
            align-items: center !important;
            gap: 0.5cm !important;
        }}
        .st-key-dash_top_row [data-testid="stColumn"] {{
            --dash-tile-width: min(max(185px, calc((100cqw - 64px) * 0.950 / 6.300)), calc((100cqw - 2cm) / 5));
            flex: 0 0 var(--dash-tile-width) !important;
            width: var(--dash-tile-width) !important;
            min-width: 0 !important;
            max-width: var(--dash-tile-width) !important;
            margin: 0 !important;
            padding: 0 !important;
        }}
        .st-key-dash_top_row [data-testid="stColumn"] [data-testid="stVerticalBlock"],
        .st-key-dash_top_row [data-testid="stColumn"] [data-testid="stElementContainer"],
        .st-key-dash_top_row [data-testid="stMarkdown"],
        .st-key-dash_top_row [data-testid="stMarkdownContainer"],
        .st-key-dash_top_row .stButton,
        .st-key-dash_top_row [data-testid="stPopover"] {{
            width: 100% !important;
            margin: 0 !important;
        }}
        .st-key-dash_top_row [data-testid="stColumn"] .stButton > button,
        .st-key-dash_top_row [data-testid="stPopover"] > div > button,
        .st-key-dash_top_row .status-card-compact {{
            box-sizing: border-box !important;
            display: flex !important;
            flex-direction: column !important;
            align-items: center !important;
            justify-content: center !important;
            width: var(--dash-tile-width) !important;
            min-width: 0 !important;
            max-width: 100% !important;
            height: 64px !important;
            min-height: 64px !important;
            max-height: 64px !important;
            margin: 0 !important;
            padding: 5px 7px !important;
            background: #ffffff !important;
            border: 1px solid #e6c6c9 !important;
            border-left: 4px solid {color} !important;
            border-radius: 8px !important;
            box-shadow: none !important;
            color: #1f1f1f !important;
            font-family: inherit;
            font-size: 0.88rem !important;
            font-weight: 400 !important;
            line-height: 1.2 !important;
            text-align: center !important;
        }}
        .status-card-compact .status-label,
        .status-card-compact .status-main,
        .status-card-compact .status-sub {{
            display: block;
            width: 100%;
            white-space: nowrap;
            overflow: hidden;
            text-overflow: ellipsis;
            line-height: 1.35;
            font-family: inherit;
        }}
        .status-card-compact .status-label {{
            font-size: 0.70rem;
            text-transform: none;
            letter-spacing: 0;
            color: #555555;
            font-weight: 600;
        }}
        .status-card-compact .status-main {{
            font-size: 0.88rem;
            font-weight: 400;
            color: #1f1f1f;
        }}
        .status-card-compact .status-sub {{
            display: flex;
            justify-content: center;
            gap: 3px;
            font-size: 0.70rem;
            color: #555555;
        }}
        .status-card-compact .status-sub-text {{
            min-width: 0;
            overflow: hidden;
            text-overflow: ellipsis;
            white-space: nowrap;
        }}
        .status-card-compact .status-sub b {{ font-weight: inherit; }}
        .status-card-compact .status-master-link {{ flex: 0 0 auto; white-space: nowrap; }}
        .st-key-dash_top_row [data-testid="stColumn"] .stButton > button p,
        .st-key-dash_top_row [data-testid="stPopover"] > div > button p {{
            font-family: inherit !important;
            font-size: 0.88rem !important;
            font-weight: 400 !important;
            color: #1f1f1f !important;
            line-height: 1.2 !important;
            margin: 0 !important;
            white-space: nowrap !important;
        }}
        .st-key-dash_top_row [data-testid="stColumn"] .stButton > button:hover,
        .st-key-dash_top_row [data-testid="stColumn"] .stButton > button:active,
        .st-key-dash_top_row [data-testid="stColumn"] .stButton > button:focus,
        .st-key-dash_top_row [data-testid="stPopover"] > div > button:hover,
        .st-key-dash_top_row [data-testid="stPopover"] > div > button:focus {{
            background: #ffffff !important;
            border-color: {color} !important;
            border-left: 4px solid {color} !important;
            color: #1f1f1f !important;
        }}
        .st-key-dash_top_row [data-testid="stColumn"] .st-key-dash_generate_btn.stButton > button,
        .st-key-dash_top_row [data-testid="stColumn"] .st-key-dash_generate_btn.stButton > button:hover,
        .st-key-dash_top_row [data-testid="stColumn"] .st-key-dash_generate_btn.stButton > button:focus,
        .st-key-dash_top_row [data-testid="stColumn"] .st-key-dash_generate_btn.stButton > button p,
        .st-key-dash_top_row [data-testid="stColumn"] .st-key-dash_generate_btn .stButton > button p,
        .st-key-dash_top_row [data-testid="stColumn"] .st-key-dash_generate_btn .stButton > button:hover p,
        .st-key-dash_top_row [data-testid="stColumn"] .st-key-dash_generate_btn .stButton > button:focus p,
        .st-key-dash_top_row [data-testid="stColumn"] .st-key-dash_generate_btn .stButton > button:active p {{
            color: {color} !important;
            font-weight: 700 !important;
        }}
        .st-key-dash_top_row .st-key-dash_generate_btn button {{
            background: #ffffff !important;
            filter: none !important;
        }}
        .st-key-dash_load_official_btn button {{
            min-height: 1.8rem;
            padding: 2px 10px;
            font-size: 0.78rem;
        }}
        @container (max-width: 720px) {{
            .st-key-dash_top_row [data-testid="stHorizontalBlock"] {{
                flex-wrap: wrap !important;
            }}
            .st-key-dash_top_row [data-testid="stColumn"] {{
                --dash-tile-width: min(185px, 100cqw);
            }}
        }}
        /* Scrollable compact Capacity & Run Notes box so Configured Divisions Overview stays visible above the fold. */
        .st-key-capacity_plain_english {{
            border-left: 5px solid {color} !important;
            background: rgba(212, 32, 46, 0.04);
            border-radius: 10px;
            height: 296px !important;
            min-height: 296px !important;
            max-height: 296px !important;
            flex-shrink: 0 !important;
            overflow-y: auto !important;
            padding: 12px 16px !important;
            scrollbar-width: thin;
            scrollbar-color: {color} rgba(0, 0, 0, 0.08);
        }}
        .st-key-capacity_plain_english::-webkit-scrollbar {{
            width: 8px;
        }}
        .st-key-capacity_plain_english::-webkit-scrollbar-thumb {{
            background: rgba(212, 32, 46, 0.45);
            border-radius: 6px;
        }}
        .st-key-capacity_plain_english::-webkit-scrollbar-track {{
            background: rgba(0, 0, 0, 0.05);
            border-radius: 6px;
        }}
        html body [data-testid="stMainBlockContainer"] .st-key-capacity_plain_english {{
            display: flex !important;
            flex-direction: column !important;
            gap: 6px !important;
        }}
        html body [data-testid="stMainBlockContainer"] .st-key-capacity_plain_english > * {{
            flex: 0 0 auto !important;
            height: auto !important;
            min-height: max-content !important;
            margin: 0 !important;
        }}
        html body [data-testid="stMainBlockContainer"] .st-key-capacity_plain_english :is([data-testid="stMarkdownContainer"], [data-testid="stCaptionContainer"], [data-testid="stMarkdown"], [data-testid="stMarkdown"] > div) {{
            height: auto !important;
            margin-top: 0 !important;
            margin-bottom: 0 !important;
            padding-top: 0 !important;
            padding-bottom: 0 !important;
        }}
        html body [data-testid="stMainBlockContainer"] .st-key-capacity_plain_english p,
        html body [data-testid="stMainBlockContainer"] .st-key-capacity_plain_english li {{
            font-size: 0.85rem !important;
            line-height: 1.45 !important;
            margin: 0 !important;
        }}
        html body [data-testid="stMainBlockContainer"] .st-key-capacity_plain_english li + li {{
            margin-top: 6px !important;
        }}
        html body [data-testid="stMainBlockContainer"] .st-key-capacity_plain_english ul {{
            margin: 0 !important;
            padding-left: 1.2rem !important;
        }}
        /* Configured Divisions Overview: align labels with its table and leave a 3mm gap. */
        html body [data-testid="stMainBlockContainer"] [data-testid="stHeading"]:has(h3#configured-divisions-overview),
        html body [data-testid="stMainBlockContainer"] [data-testid="stHeading"]:has(h3#configured-divisions-overview) [data-testid="stMarkdownContainer"],
        html body [data-testid="stMainBlockContainer"] [data-testid="stHeading"]:has(h3#configured-divisions-overview) [data-testid="stHeadingWithActionElements"],
        html body [data-testid="stMainBlockContainer"] h3#configured-divisions-overview,
        html body [data-testid="stMainBlockContainer"] [data-testid="stElementContainer"]:has(> [data-testid="stHeading"] h3#configured-divisions-overview) + [data-testid="stElementContainer"] [data-testid="stCaptionContainer"],
        html body [data-testid="stMainBlockContainer"] [data-testid="stElementContainer"]:has(> [data-testid="stHeading"] h3#configured-divisions-overview) + [data-testid="stElementContainer"] [data-testid="stCaptionContainer"] p {{
            text-align: left !important;
            margin-left: 0 !important;
            padding-left: 0 !important;
            align-self: flex-start;
            width: 100%;
        }}
        html body [data-testid="stMainBlockContainer"] [data-testid="stElementContainer"]:has(> [data-testid="stHeading"] h3#configured-divisions-overview) + [data-testid="stElementContainer"] {{
            margin-bottom: -15.35px !important;
            flex-shrink: 0;
        }}
        html body [data-testid="stMainBlockContainer"] h3#configured-divisions-overview,
        html body [data-testid="stMainBlockContainer"] .bll-header h2 {{
            font-family: "Oswald", "Arial Narrow", sans-serif !important;
            font-weight: 500 !important;
            letter-spacing: 0.02em !important;
        }}
        .about-table {{
            border-collapse: collapse;
            width: 100%;
            margin: 0.2rem 0 0.6rem 0;
            font-size: 0.9rem;
        }}
        .about-table th, .about-table td {{
            border: 1px solid rgba(128,128,128,0.25);
            padding: 6px 10px;
            vertical-align: top;
            text-align: left;
            white-space: normal;
        }}
        .about-table th {{
            background: rgba(128,128,128,0.10);
            font-weight: 600;
        }}
        .about-table td.about-item {{
            font-weight: 700;
            width: 26%;
            min-width: 180px;
        }}

        /* ── Cohesive Dashboard-matched cards, compact vertical density & soft-blush fills across all main tabs ── */
        [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:first-of-type) [data-testid="stVerticalBlock"] {{
            gap: 0.42rem !important;
        }}
        [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:first-of-type) hr {{
            margin: 0.35rem 0 !important;
        }}
        [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:first-of-type) h2,
        [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:first-of-type) h3 {{
            margin-top: 0.1rem !important;
            margin-bottom: 6px !important;
            padding-top: 0 !important;
            padding-bottom: 0 !important;
            line-height: 1.4 !important;
        }}
        [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:first-of-type) [data-testid="stCaptionContainer"] {{
            margin-top: 0 !important;
            margin-bottom: 0.1rem !important;
        }}
        [data-testid="stMainBlockContainer"] .st-key-season_template_download_card,
        [data-testid="stMainBlockContainer"] .st-key-season_config_load_card,
        [data-testid="stMainBlockContainer"] .st-key-builder_official_saved_card,
        [data-testid="stMainBlockContainer"] .st-key-builder_saved_select_card,
        [data-testid="stMainBlockContainer"] .st-key-builder_saved_actions_card,
        [data-testid="stMainBlockContainer"] .st-key-builder_saved_save_card,
        [data-testid="stMainBlockContainer"] .st-key-builder_calendar_card,
        [data-testid="stMainBlockContainer"] .st-key-daily_sheets_card,
        [data-testid="stMainBlockContainer"] .st-key-audit_log_card,
        [data-testid="stMainBlockContainer"] .st-key-admin_users_card,
        [data-testid="stMainBlockContainer"] .st-key-admin_branding_card,
        [data-testid="stMainBlockContainer"] .st-key-about_quick_links_card {{
            background: #ffffff !important;
            border: 1px solid #e5e7eb !important;
            border-left: 4px solid {color} !important;
            border-radius: 10px !important;
            box-shadow: 0 1px 3px rgba(0, 0, 0, 0.04) !important;
            padding: 10px 12px !important;
        }}
        [data-testid="stMainBlockContainer"] .st-key-season_template_download_card h3,
        [data-testid="stMainBlockContainer"] .st-key-season_config_load_card h3,
        [data-testid="stMainBlockContainer"] .st-key-builder_official_saved_card h3,
        [data-testid="stMainBlockContainer"] .st-key-builder_saved_select_card h3,
        [data-testid="stMainBlockContainer"] .st-key-builder_saved_actions_card h3,
        [data-testid="stMainBlockContainer"] .st-key-builder_saved_save_card h3,
        [data-testid="stMainBlockContainer"] .st-key-builder_calendar_card h3,
        [data-testid="stMainBlockContainer"] .st-key-daily_sheets_card h3,
        [data-testid="stMainBlockContainer"] .st-key-audit_log_card h3,
        [data-testid="stMainBlockContainer"] .st-key-admin_users_card h3,
        [data-testid="stMainBlockContainer"] .st-key-admin_branding_card h3 {{
            margin: 0 0 6px 0 !important;
            padding: 0 !important;
            font-size: 0.96rem !important;
            font-weight: 700 !important;
            color: #1f1f1f !important;
        }}
        /* Audit Log tables stay inside their left column beside the rollover card. */
        [data-testid="stMainBlockContainer"] .st-key-audit_log_tables [data-testid="stDataFrame"],
        [data-testid="stMainBlockContainer"] .st-key-audit_log_tables [data-testid="stDataFrame"] > div {{
            max-width: 100% !important;
        }}
        /* Audit Log: Download CSV top edge flush with the filter input boxes. */
        [data-testid="stMainBlockContainer"] .st-key-audit_download_csv button {{
            min-height: 40px !important;
            height: 40px !important;
        }}
        /* 3-up 1/3-width side-by-side top card rows — matched heights */
        .st-key-season_inputs_top_cards [data-testid="stHorizontalBlock"],
        .st-key-builder_top_cards [data-testid="stHorizontalBlock"] {{
            align-items: stretch !important;
            gap: 0.35cm !important;
        }}
        .st-key-season_inputs_top_cards [data-testid="stColumn"],
        .st-key-builder_top_cards [data-testid="stColumn"] {{
            display: flex !important;
            flex-direction: column !important;
        }}
        .st-key-season_inputs_top_cards [data-testid="stColumn"] > [data-testid="stVerticalBlock"],
        .st-key-builder_top_cards [data-testid="stColumn"] > [data-testid="stVerticalBlock"] {{
            flex: 1 1 auto !important;
            height: 100% !important;
        }}
        .st-key-season_template_download_card,
        .st-key-season_config_load_card {{
            height: 100% !important;
        }}
        .st-key-builder_saved_select_card,
        .st-key-builder_saved_actions_card,
        .st-key-builder_saved_save_card {{
            min-height: 152px !important;
            height: 100% !important;
        }}
        .st-key-season_template_download_btn button {{
            font-size: 0.78rem !important;
            padding: 4px 6px !important;
            white-space: nowrap !important;
        }}
        .st-key-season_template_download_btn button p {{
            font-size: 0.78rem !important;
            white-space: nowrap !important;
        }}
        /* Compact file uploader inside 1/3 card */
        .st-key-season_config_load_card [data-testid="stFileUploaderDropzone"] {{
            padding: 0.35rem 0.65rem !important;
            min-height: 0 !important;
            background: #FFF9F9 !important;
            border: 1px dashed #E8B8BC !important;
            border-radius: 8px !important;
        }}
        .st-key-season_config_load_card [data-testid="stFileUploaderDropzoneInstructions"] {{
            margin: 0 !important;
            font-size: 0.78rem !important;
        }}
        /* Compact Season Inputs download and upload cards */
        [data-testid="stMainBlockContainer"] :is(.st-key-season_template_download_card, .st-key-season_config_load_card) {{
            padding: 0.45rem 0.75rem !important;
            min-height: 0 !important;
            gap: 0.25rem !important;
        }}
        [data-testid="stMainBlockContainer"] :is(.st-key-season_template_download_card, .st-key-season_config_load_card) [data-testid="stVerticalBlock"] {{
            gap: 0.25rem !important;
        }}
        [data-testid="stMainBlockContainer"] :is(.st-key-season_template_download_card, .st-key-season_config_load_card) h3 {{
            margin: 0 0 6px 0 !important;
            padding: 0 !important;
            line-height: 1.4 !important;
        }}
        [data-testid="stMainBlockContainer"] :is(.st-key-season_template_download_card, .st-key-season_config_load_card) .bll-sidebar-note {{
            margin: 0 !important;
            padding: 0 !important;
            line-height: 1.3 !important;
        }}
        [data-testid="stMainBlockContainer"] :is(.st-key-season_template_download_card, .st-key-season_config_load_card) :is(h3, [data-testid="stMarkdownContainer"]) {{
            margin-top: 0 !important;
            margin-bottom: 0 !important;
        }}
        [data-testid="stMainBlockContainer"] :is(.st-key-season_template_download_card, .st-key-season_config_load_card) [data-testid="stWidgetLabel"],
        [data-testid="stMainBlockContainer"] :is(.st-key-season_template_download_card, .st-key-season_config_load_card) [data-testid="stCaptionContainer"] {{
            margin: 0 !important;
            padding: 0 !important;
            min-height: 0 !important;
        }}
        [data-testid="stMainBlockContainer"] :is(.st-key-season_template_download_card, .st-key-season_config_load_card) [data-testid="stSelectbox"] {{
            margin: 0 !important;
            gap: 0.15rem !important;
        }}
        [data-testid="stMainBlockContainer"] :is(.st-key-season_template_download_card, .st-key-season_config_load_card) [data-testid="stSelectbox"] [data-baseweb="select"] > div {{
            min-height: 32px !important;
        }}
        [data-testid="stMainBlockContainer"] :is(.st-key-season_template_download_card, .st-key-season_config_load_card) [data-testid="stExpander"] {{
            margin: 0 !important;
        }}
        [data-testid="stMainBlockContainer"] :is(.st-key-season_template_download_card, .st-key-season_config_load_card) [data-testid="stExpander"] summary {{
            padding: 3px 8px !important;
            min-height: 0 !important;
        }}
        .st-key-season_config_load_card [data-testid="stFileUploaderDropzone"] {{
            flex-direction: row !important;
            align-items: center !important;
            flex-wrap: wrap !important;
            gap: 0.5rem !important;
        }}
        .st-key-season_config_load_card [data-testid="stFileUploaderDropzoneInstructions"] > div {{
            display: flex !important;
            flex-direction: row !important;
            flex-wrap: wrap !important;
            align-items: center !important;
            gap: 0.4rem !important;
        }}
        .st-key-season_config_load_card [data-testid="stFileUploaderDropzoneInstructions"] * {{
            margin: 0 !important;
            line-height: 1.3 !important;
        }}
        @media (min-width: 641px) {{
            .st-key-season_inputs_top_cards [data-testid="stColumn"] > [data-testid="stVerticalBlock"] > :is([data-testid="stLayoutWrapper"], [data-testid="stElementContainer"]):has(.st-key-season_template_download_card, .st-key-season_config_load_card) {{
                display: flex !important;
                flex-direction: column !important;
                flex: 1 1 auto !important;
                height: 100% !important;
            }}
            [data-testid="stMainBlockContainer"] :is(.st-key-season_template_download_card, .st-key-season_config_load_card) {{
                flex: 1 1 auto !important;
                height: 100% !important;
            }}
        }}
        /* Tidy Dashboard-matched buttons in main content */
        [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:first-of-type) .stButton > button,
        [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:first-of-type) .stDownloadButton > button,
        [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:first-of-type) [data-testid="stLinkButton"] > a {{
            background: #ffffff !important;
            border: 1px solid #e5e7eb !important;
            border-left: 4px solid {color} !important;
            border-radius: 8px !important;
            box-shadow: 0 1px 2px rgba(0, 0, 0, 0.03) !important;
            color: #1f1f1f !important;
            font-weight: 500 !important;
            min-height: 36px !important;
            padding: 4px 10px !important;
            transition: border-color 0.15s ease, background-color 0.15s ease !important;
        }}
        [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:first-of-type) .stButton > button:hover,
        [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:first-of-type) .stDownloadButton > button:hover,
        [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:first-of-type) [data-testid="stLinkButton"] > a:hover {{
            background: #FFF5F5 !important;
            border-color: {color} !important;
            border-left: 4px solid {color} !important;
            color: #1f1f1f !important;
            filter: none !important;
        }}
        /* Primary action buttons: soft ATS blush fill + crisp red left border + bold red text */
        [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:first-of-type) .stButton > button[kind="primary"],
        [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:first-of-type) .stDownloadButton > button[kind="primary"] {{
            background: #FFF5F5 !important;
            border: 1px solid #E8B8BC !important;
            border-left: 4px solid {color} !important;
            color: #B81D29 !important;
            font-weight: 700 !important;
        }}
        [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:first-of-type) .stButton > button[kind="primary"] p,
        [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:first-of-type) .stDownloadButton > button[kind="primary"] p {{
            color: #B81D29 !important;
            font-weight: 700 !important;
        }}
        [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:first-of-type) .stButton > button[kind="primary"]:hover,
        [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:first-of-type) .stDownloadButton > button[kind="primary"]:hover {{
            background: #F9DFDF !important;
            border-color: {color} !important;
            border-left: 4px solid {color} !important;
            color: #991B1B !important;
            filter: none !important;
        }}
        /* Consistent spacing on grouped action button rows */
        .st-key-season_inputs_actions_row [data-testid="stHorizontalBlock"],
        .st-key-about_quick_links_card [data-testid="stHorizontalBlock"] {{
            gap: 0.5cm !important;
        }}
        .st-key-shared_season_actions [data-testid="stHorizontalBlock"] {{
            gap: 8px !important;
            flex-wrap: nowrap !important;
        }}
        .st-key-builder_exports_row [data-testid="stHorizontalBlock"] {{
            gap: 10px !important;
            flex-wrap: nowrap !important;
        }}
        .st-key-builder_exports_row .stDownloadButton > button,
        .st-key-builder_exports_row .stDownloadButton > button p {{
            font-size: 0.77rem !important;
            padding: 4px 6px !important;
            white-space: nowrap !important;
        }}
        /* Cohesive, compact expander cards in main content */
        [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:first-of-type) [data-testid="stExpander"] {{
            background: #ffffff;
            border: 1px solid #e5e7eb !important;
            border-left: 4px solid {color} !important;
            border-radius: 10px !important;
            box-shadow: 0 1px 2px rgba(0, 0, 0, 0.03);
            overflow: hidden;
            margin-bottom: 0.1rem !important;
        }}
        [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:first-of-type) [data-testid="stExpander"] details {{
            border: 0 !important;
        }}
        [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:first-of-type) [data-testid="stExpander"] summary {{
            font-weight: 600 !important;
            color: #1f1f1f !important;
            padding: 6px 10px !important;
        }}
        /* Keep nested expanders inside top 1/3 cards clean without double red border */
        .st-key-season_template_download_card [data-testid="stExpander"],
        .st-key-builder_saved_save_card [data-testid="stExpander"] {{
            border-left: 1px solid #e5e7eb !important;
            border-radius: 8px !important;
            box-shadow: none !important;
        }}

        /* ── Schedule Builder: Google Calendar-style Monthly & Weekly Grid ── */
        .st-key-builder_cal_toolbar [data-testid="stHorizontalBlock"] {{
            align-items: center !important;
            gap: 0.35cm !important;
        }}
        .st-key-cal_prev_btn button,
        .st-key-cal_next_btn button {{
            min-height: 36px !important;
            padding: 2px 8px !important;
            font-size: 1rem !important;
            font-weight: 700 !important;
            color: {color} !important;
            border-left: 1px solid #e5e7eb !important;
        }}
        .st-key-cal_prev_btn button:hover,
        .st-key-cal_next_btn button:hover {{
            border-color: {color} !important;
            border-left: 1px solid {color} !important;
        }}
        .st-key-cal_season_start_btn button {{
            min-height: 36px !important;
            padding: 2px 10px !important;
            font-size: 0.82rem !important;
            white-space: nowrap !important;
        }}
        .sched-cal-period-hdr {{
            text-align: center;
            font-size: 1.18rem;
            font-weight: 700;
            color: #1f1f1f;
            line-height: 1.25;
            margin: 0;
        }}
        .sched-cal-period-sub {{
            text-align: center;
            font-size: 0.78rem;
            color: #64748b;
            margin-top: 2px;
        }}
        .sched-cal-legend {{
            display: flex;
            flex-wrap: wrap;
            align-items: center;
            gap: 14px;
            font-size: 0.78rem;
            color: #475569;
            margin: 4px 0 8px 0;
        }}
        .sched-cal-legend-item {{
            display: inline-flex;
            align-items: center;
            gap: 5px;
        }}
        .sched-cal-dot {{
            display: inline-block;
            width: 10px;
            height: 10px;
            border-radius: 3px;
        }}
        .sched-cal-dot-game {{ background: {color}; }}
        .sched-cal-dot-practice {{ background: #1E3A5F; }}
        .sched-cal-dot-special {{ background: #B45309; }}
        .sched-cal-filter-note {{
            margin-left: auto;
            font-size: 0.76rem;
            color: #64748b;
        }}
        .sched-cal-wrap {{
            width: 100%;
            overflow-x: auto;
            margin-top: 4px;
        }}
        .sched-cal-grid {{
            display: grid;
            grid-template-columns: repeat(7, minmax(0, 1fr));
            border: 1px solid #e5e7eb;
            border-radius: 10px;
            overflow: hidden;
            background: #ffffff;
            min-width: 760px;
        }}
        .sched-cal-dow {{
            background: #f8fafc;
            border-bottom: 1px solid #e5e7eb;
            border-right: 1px solid #e5e7eb;
            padding: 8px 6px;
            text-align: center;
            font-size: 0.72rem;
            font-weight: 700;
            letter-spacing: 0.05em;
            color: #64748b;
        }}
        .sched-cal-dow:nth-child(7) {{ border-right: none; }}
        .sched-cal-day {{
            min-height: 122px;
            padding: 6px;
            border-right: 1px solid #eef0f3;
            border-bottom: 1px solid #eef0f3;
            background: #ffffff;
            display: flex;
            flex-direction: column;
            gap: 4px;
            min-width: 0;
        }}
        .sched-cal-month-grid .sched-cal-day:nth-child(7n) {{ border-right: none; }}
        .sched-cal-outside {{
            background: #f8fafc;
            color: #94a3b8;
        }}
        .sched-cal-outside .sched-cal-day-num {{
            color: #94a3b8;
        }}
        .sched-cal-today {{
            background: #fffafb;
        }}
        .sched-cal-today .sched-cal-day-num {{
            background: {color};
            color: #ffffff !important;
            border-radius: 999px;
            padding: 1px 6px;
        }}
        .sched-cal-day-hdr {{
            display: flex;
            align-items: center;
            justify-content: space-between;
            margin-bottom: 2px;
        }}
        .sched-cal-day-num {{
            font-size: 0.80rem;
            font-weight: 700;
            color: #334155;
            line-height: 1.3;
        }}
        .sched-cal-day-count {{
            font-size: 0.67rem;
            font-weight: 600;
            color: #64748b;
            background: #f1f5f9;
            border-radius: 999px;
            padding: 1px 6px;
        }}
        .sched-cal-day-events {{
            display: flex;
            flex-direction: column;
            gap: 3px;
            min-width: 0;
        }}
        .sched-cal-pill {{
            border-radius: 5px;
            padding: 3px 5px;
            font-size: 0.71rem;
            line-height: 1.25;
            border: 1px solid #e5e7eb;
            border-left-width: 3px;
            overflow: hidden;
        }}
        .sched-cal-pill-top {{
            font-weight: 700;
            white-space: nowrap;
            overflow: hidden;
            text-overflow: ellipsis;
        }}
        .sched-cal-pill-body {{
            color: #1f2937;
            white-space: nowrap;
            overflow: hidden;
            text-overflow: ellipsis;
        }}
        .sched-cal-game {{
            background: #fef2f2;
            border-color: #fecaca;
            border-left-color: {color} !important;
        }}
        .sched-cal-game .sched-cal-pill-top,
        .sched-cal-game .sched-cal-time {{ color: #991b1b; }}
        .sched-cal-practice {{
            background: #f1f5f9;
            border-color: #cbd5e1;
            border-left-color: #1E3A5F !important;
        }}
        .sched-cal-practice .sched-cal-pill-top,
        .sched-cal-practice .sched-cal-time {{ color: #1e3a5f; }}
        .sched-cal-special {{
            background: #fffbeb;
            border-color: #fde68a;
            border-left-color: #B45309 !important;
        }}
        .sched-cal-special .sched-cal-pill-top,
        .sched-cal-special .sched-cal-time {{ color: #92400e; }}
        .sched-cal-more {{
            margin-top: 2px;
        }}
        .sched-cal-more summary {{
            cursor: pointer;
            font-size: 0.70rem;
            font-weight: 700;
            color: {color};
            list-style: none;
            padding: 2px 4px;
            border-radius: 4px;
        }}
        .sched-cal-more summary:hover {{
            background: #fef2f2;
        }}
        .sched-cal-more-list {{
            display: flex;
            flex-direction: column;
            gap: 3px;
            margin-top: 3px;
        }}
        /* Weekly column layout */
        .sched-cal-week-hdr {{
            background: #f8fafc;
            border-bottom: 1px solid #e5e7eb;
            border-right: 1px solid #e5e7eb;
            padding: 8px 6px;
            text-align: center;
        }}
        .sched-cal-week-hdr:nth-child(7) {{ border-right: none; }}
        .sched-cal-week-dow {{
            font-size: 0.70rem;
            font-weight: 700;
            letter-spacing: 0.05em;
            color: #64748b;
        }}
        .sched-cal-week-date {{
            font-size: 0.92rem;
            font-weight: 700;
            color: #1f2937;
            margin-top: 2px;
        }}
        .sched-cal-week-cnt {{
            font-size: 0.70rem;
            color: #64748b;
            margin-top: 1px;
        }}
        .sched-cal-week-col {{
            min-height: 240px;
            padding: 7px 6px;
            border-right: 1px solid #eef0f3;
            background: #ffffff;
            display: flex;
            flex-direction: column;
            gap: 6px;
            min-width: 0;
        }}
        .sched-cal-week-col:nth-child(14) {{ border-right: none; }}
        .sched-cal-empty {{
            font-size: 0.75rem;
            color: #94a3b8;
            text-align: center;
            padding: 18px 4px;
        }}
        .sched-cal-card {{
            border-radius: 7px;
            padding: 6px 7px;
            border: 1px solid #e5e7eb;
            border-left-width: 4px;
            font-size: 0.76rem;
            line-height: 1.3;
        }}
        .sched-cal-card-top {{
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 4px;
            margin-bottom: 2px;
        }}
        .sched-cal-time {{
            font-weight: 700;
            font-size: 0.72rem;
        }}
        .sched-cal-badge {{
            font-size: 0.65rem;
            font-weight: 700;
            padding: 1px 5px;
            border-radius: 4px;
            white-space: nowrap;
        }}
        .sched-cal-badge-game {{ background: #fee2e2; color: #991b1b; }}
        .sched-cal-badge-practice {{ background: #e2e8f0; color: #1e3a5f; }}
        .sched-cal-badge-special {{ background: #fef3c7; color: #92400e; }}
        .sched-cal-card-title {{
            font-weight: 600;
            color: #111827;
            word-break: break-word;
        }}
        .sched-cal-card-sub {{
            font-size: 0.69rem;
            color: #64748b;
            margin-top: 2px;
        }}
        /* Season Inputs: required = light yellow; optional = light green.
           Only fills change; existing borders, focus outlines and sizes remain. */
        html body .st-key-season_inputs_scope :is([data-testid="stTextInputRootElement"],[data-testid="stDateInputField"],[data-testid="stNumberInputContainer"],[data-testid="stSelectbox"] [role="group"],[data-testid="stMultiSelect"] [role="group"]:has(> [data-testid="stMultiSelectTagsContainer"]),[data-testid="stTextArea"] [data-testid="stTextAreaRootElement"],[data-baseweb="select"] > div,[data-baseweb="input"],[data-baseweb="base-input"],[data-testid="stFileUploaderDropzone"],[data-testid="stCheckbox"] [data-testid="stWidgetLabel"],[data-testid="stRadio"] [data-testid="stWidgetLabel"],[data-testid="stRadioOption"]) {{
            background-color: #FEF9E7 !important;
        }}
        html body .st-key-season_inputs_scope :is(.st-key-season_template_choice,.st-key-season_inputs_xlsx_uploader,.st-key-si_optional_brand_color,.st-key-si_optional_include_spring_break_blackout,:is(.st-key-si_optional_enable_ordered_flex_rules,[class*="st-key-si_optional_enable_ordered_flex_rules__cfg"]),:is(.st-key-si_optional_1_overflow_game_fields,[class*="st-key-si_optional_1_overflow_game_fields__cfg"]),:is(.st-key-si_optional_2_practice_window_alignment,[class*="st-key-si_optional_2_practice_window_alignment__cfg"]),:is(.st-key-si_optional_3_solo_practices_for_odd_team_divisions,[class*="st-key-si_optional_3_solo_practices_for_odd_team_divisions__cfg"]),:is(.st-key-si_optional_4_overflow_practice_fields,[class*="st-key-si_optional_4_overflow_practice_fields__cfg"]),:is(.st-key-si_optional_5_home_away_alternation_flex,[class*="st-key-si_optional_5_home_away_alternation_flex__cfg"]),:is(.st-key-si_optional_soft_rule_last_event_must_be_a_game,[class*="st-key-si_optional_soft_rule_last_event_must_be_a_game__cfg"]),:is(.st-key-rice_day_enabled,[class*="st-key-rice_day_enabled__cfg"]),:is(.st-key-rice_day_block_others,[class*="st-key-rice_day_block_others__cfg"]),:is(.st-key-rice_day_start_time,[class*="st-key-rice_day_start_time__cfg"]),:is(.st-key-rice_day_start_date,[class*="st-key-rice_day_start_date__cfg"]),:is(.st-key-rice_day_end_date,[class*="st-key-rice_day_end_date__cfg"]),:is(.st-key-rice_day_min_between,[class*="st-key-rice_day_min_between__cfg"]),:is(.st-key-new_coach_name_input,[class*="st-key-new_coach_name_input__cfg"]),:is(.st-key-new_coach_teams_input,[class*="st-key-new_coach_teams_input__cfg"]),.st-key-si_optional_spring_break_start,.st-key-si_optional_spring_break_end,:is(.st-key-autofit_po_weeks,[class*="st-key-autofit_po_weeks__cfg"]),:is(.st-key-autofit_use_comfort,[class*="st-key-autofit_use_comfort__cfg"])) :is([data-testid="stTextInputRootElement"],[data-testid="stDateInputField"],[data-testid="stNumberInputContainer"],[data-testid="stSelectbox"] [role="group"],[data-testid="stMultiSelect"] [role="group"]:has(> [data-testid="stMultiSelectTagsContainer"]),[data-testid="stTextArea"] [data-testid="stTextAreaRootElement"],[data-baseweb="select"] > div,[data-baseweb="input"],[data-baseweb="base-input"],[data-testid="stFileUploaderDropzone"],[data-testid="stCheckbox"] [data-testid="stWidgetLabel"],[data-testid="stRadio"] [data-testid="stWidgetLabel"],[data-testid="stRadioOption"]) {{
            background-color: #EAF7EE !important;
        }}
        html body .st-key-season_inputs_scope [data-testid="stCheckbox"] [data-testid="stWidgetLabel"],
        html body .st-key-season_inputs_scope [data-testid="stRadioOption"],
        html body .st-key-season_inputs_scope [data-testid="stColorPicker"] [data-testid="stWidgetLabel"] {{
            display: fit-content;
            width: fit-content;
            max-width: 100%;
            padding: 0 5px;
            border-radius: 5px;
        }}
        html body .st-key-season_inputs_scope [data-testid="stColorPicker"] [data-testid="stWidgetLabel"] {{
            background-color: #EAF7EE !important;
        }}
        html body .st-key-season_inputs_scope [data-testid="stNumberInputContainer"] button {{
            background-color: transparent !important;
        }}
        .bll-si-legend {{
            display: flex;
            align-items: center;
            flex-wrap: wrap;
            gap: 6px 16px;
            font-size: 0.82rem;
            line-height: 1.25;
            color: #374151;
        }}
        .bll-si-legend-item, .bll-si-table-badge {{
            display: inline-flex;
            align-items: center;
            gap: 6px;
        }}
        .bll-si-swatch {{
            display: inline-block;
            width: 14px;
            height: 14px;
            border: 1px solid #DCD8D4;
            border-radius: 3px;
            box-sizing: border-box;
        }}
        .bll-si-swatch.required {{ background-color: #FEF9E7; }}
        .bll-si-swatch.optional {{ background-color: #EAF7EE; }}
        html body .st-key-season_inputs_scope [data-testid="stExpander"]:has(:is(:is(.st-key-season_inputs_divs_editor,[class*="st-key-season_inputs_divs_editor__cfg"]),:is(.st-key-season_inputs_teams_editor,[class*="st-key-season_inputs_teams_editor__cfg"]),:is(.st-key-season_inputs_fields_editor,[class*="st-key-season_inputs_fields_editor__cfg"]))) > details > summary {{
            background-color: #FFFBE6;
            border-radius: 8px 8px 0 0;
        }}
        html body .st-key-season_inputs_scope [data-testid="stExpander"]:has(:is(.st-key-season_inputs_bo_editor,:is(.st-key-season_inputs_scrimmages_editor,[class*="st-key-season_inputs_scrimmages_editor__cfg"]),:is(.st-key-season_inputs_special_events_editor,[class*="st-key-season_inputs_special_events_editor__cfg"]),:is(.st-key-season_inputs_date_window_rules_editor,[class*="st-key-season_inputs_date_window_rules_editor__cfg"]),:is(.st-key-season_inputs_soft_flex_editor,[class*="st-key-season_inputs_soft_flex_editor__cfg"]),:is(.st-key-si_optional_enable_ordered_flex_rules,[class*="st-key-si_optional_enable_ordered_flex_rules__cfg"]),:is(.st-key-new_coach_name_input,[class*="st-key-new_coach_name_input__cfg"]))) > details > summary,
        html body .st-key-season_inputs_scope .st-key-season_template_download_card [data-testid="stExpander"] > details > summary {{
            background-color: #EFFAF2;
            border-radius: 8px 8px 0 0;
        }}
        html body .st-key-season_inputs_scope .bll-si-coaches-heading {{
            background-color: #EFFAF2;
            border-radius: 6px;
            padding: 3px 8px;
        }}
        html body [data-testid="stMainBlockContainer"] .st-key-season_inputs_scope [data-testid="stHeading"]:has(h3#season-inputs-direct-configuration-editor) [data-testid="stMarkdownContainer"],
        html body [data-testid="stMainBlockContainer"] .st-key-season_inputs_scope [data-testid="stMarkdownContainer"]:has(> .bll-si-legend),
        html body [data-testid="stMainBlockContainer"] .st-key-season_inputs_scope [data-testid="stMarkdownContainer"]:has(> .bll-si-coaches-heading) {{
            margin-bottom: 0 !important;
        }}
        html body [data-testid="stMainBlockContainer"] .st-key-season_inputs_scope [data-testid="stElementContainer"]:has(> [data-testid="stHeading"]):has(+ [data-testid="stElementContainer"] .bll-si-legend) [data-testid="stMarkdownContainer"] {{
            margin-bottom: 0 !important;
        }}
        html body [data-testid="stMainBlockContainer"] .st-key-season_inputs_scope .st-key-season_inputs_coaches [data-testid="stMarkdownContainer"] {{
            margin-bottom: 0 !important;
        }}
        /* Audit Log & Admin card titles/subtitles: normal document single spacing, no crowding. */
        html body [data-testid="stMainBlockContainer"] :is(.st-key-audit_log_card, .st-key-admin_users_card, .st-key-admin_branding_card) h3,
        html body [data-testid="stMainBlockContainer"] .st-key-audit_rollover_card h4 {{
            line-height: 1.4 !important;
            margin: 0 0 6px 0 !important;
            padding: 0 !important;
        }}
        [data-testid="stMainBlockContainer"] :is(.st-key-audit_log_card, .st-key-admin_users_card, .st-key-admin_branding_card, .st-key-audit_rollover_card) [data-testid="stCaptionContainer"],
        [data-testid="stMainBlockContainer"] :is(.st-key-audit_log_card, .st-key-admin_users_card, .st-key-admin_branding_card, .st-key-audit_rollover_card) [data-testid="stCaptionContainer"] p {{
            line-height: 1.4 !important;
        }}
        [data-testid="stMainBlockContainer"] :is(.st-key-audit_log_card, .st-key-admin_users_card, .st-key-admin_branding_card, .st-key-audit_rollover_card) [data-testid="stCaptionContainer"] {{
            margin-top: 0 !important;
            margin-bottom: 0.25rem !important;
        }}
        [data-testid="stMainBlockContainer"] .st-key-audit_rollover_card {{
            background: #ffffff !important;
            border: 1px solid #e5e7eb !important;
            border-left: 4px solid {color} !important;
            border-radius: 10px !important;
            box-shadow: 0 1px 3px rgba(0, 0, 0, 0.04) !important;
            padding: 10px 12px !important;
        }}
        [data-testid="stMainBlockContainer"] .st-key-audit_rollover_card h4 {{
            font-size: 0.96rem !important;
            font-weight: 700 !important;
            line-height: 1.4 !important;
            margin: 0 0 6px 0 !important;
            padding: 0 !important;
            color: #1f1f1f !important;
        }}
        /* Audit Log & Admin titles: keep normal single spacing after later heading rules. */
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"] :is(.st-key-audit_log_card, .st-key-admin_users_card, .st-key-admin_branding_card) h3,
        html body [data-testid="stMainBlockContainer"] .st-key-audit_rollover_card h4 {{
            line-height: 1.4 !important;
            margin-top: 0 !important;
            margin-bottom: 6px !important;
            padding-top: 0 !important;
            padding-bottom: 0 !important;
        }}
        /* App-wide: boxes with a thicker brand-color edge use the same brand color on their thin sides,
           plus the ATS top-to-bottom brand fade. Dashboard spacing and heights are unchanged. */
        .stButton > button[kind="primary"],
        .stDownloadButton > button[kind="primary"],
        button[data-testid="stBaseButton-primary"],
        button[data-testid="stBaseButton-primaryFormSubmit"],
        .st-key-dash_top_row [data-testid="stColumn"] .stButton > button,
        .st-key-dash_top_row [data-testid="stPopover"] > div > button,
        .st-key-dash_top_row .status-card-compact,
        [data-testid="stMainBlockContainer"] :is(.st-key-season_template_download_card, .st-key-season_config_load_card, .st-key-builder_official_saved_card, .st-key-builder_saved_select_card, .st-key-builder_saved_actions_card, .st-key-builder_saved_save_card, .st-key-builder_calendar_card, .st-key-daily_sheets_card, .st-key-audit_log_card, .st-key-admin_users_card, .st-key-admin_branding_card, .st-key-about_quick_links_card, .st-key-audit_rollover_card),
        [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:first-of-type) :is(.stButton > button, .stDownloadButton > button, [data-testid="stLinkButton"] > a, [data-testid="stExpander"]),
        .st-key-capacity_plain_english,
        .st-key-schedule_run_summary {{
            border-top-color: {color} !important;
            border-right-color: {color} !important;
            border-bottom-color: {color} !important;
        }}
        .st-key-capacity_plain_english,
        .st-key-schedule_run_summary {{
            border-top-width: 1px !important;
            border-right-width: 1px !important;
            border-bottom-width: 1px !important;
            border-top-style: solid !important;
            border-right-style: solid !important;
            border-bottom-style: solid !important;
            box-sizing: border-box !important;
        }}
        .st-key-ask_the_scheduler_card {{
            border-left: 1px solid {color} !important;
            border-right: 1px solid {color} !important;
            border-bottom: 1px solid {color} !important;
        }}
        .stButton > button[kind="primary"],
        .stDownloadButton > button[kind="primary"],
        button[data-testid="stBaseButton-primary"],
        button[data-testid="stBaseButton-primaryFormSubmit"],
        [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:first-of-type) :is(.stButton > button, .stDownloadButton > button, [data-testid="stLinkButton"] > a),
        .st-key-dash_top_row [data-testid="stColumn"] .stButton > button,
        .st-key-dash_top_row [data-testid="stPopover"] > div > button,
        .st-key-dash_top_row .status-card-compact,
        [data-testid="stMainBlockContainer"] :is(.st-key-season_template_download_card, .st-key-season_config_load_card, .st-key-builder_official_saved_card, .st-key-builder_saved_select_card, .st-key-builder_saved_actions_card, .st-key-builder_saved_save_card, .st-key-builder_calendar_card, .st-key-daily_sheets_card, .st-key-audit_log_card, .st-key-admin_users_card, .st-key-admin_branding_card, .st-key-about_quick_links_card, .st-key-audit_rollover_card),
        [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:first-of-type) [data-testid="stExpander"],
        .st-key-capacity_plain_english,
        .st-key-schedule_run_summary {{
            background: linear-gradient(90deg, {fade} 0%, #FFFFFF 100%), #ffffff !important;
            background-color: #ffffff !important;
        }}
        /* Admin tab only: compact layout that fits on one screen. */
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"] .st-key-admin_tab_scope,
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"] .st-key-admin_tab_scope [data-testid="stVerticalBlock"] {{
            gap: 6px !important;
        }}
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"] .st-key-admin_tab_scope {{
            gap: 10px !important;
        }}
        html body [data-testid="stMainBlockContainer"] .st-key-admin_tab_scope :is(.st-key-admin_branding_card, .st-key-admin_users_card, .st-key-admin_add_user_card, .st-key-admin_reset_pw_card, .st-key-admin_active_card, .st-key-admin_delete_card) {{
            background: linear-gradient(90deg, {fade} 0%, #FFFFFF 100%), #ffffff !important;
            background-color: #ffffff !important;
            border: 1px solid {color} !important;
            border-left: 4px solid {color} !important;
            border-radius: 10px !important;
            box-shadow: 0 1px 3px rgba(0, 0, 0, 0.04) !important;
            padding: 8px 12px !important;
            box-sizing: border-box !important;
        }}
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"] .st-key-admin_tab_scope :is(h3, h4) {{
            margin: 0 0 6px 0 !important;
            padding: 0 !important;
            font-size: 0.96rem !important;
            font-weight: 700 !important;
            line-height: 1.4 !important;
            color: #1f1f1f !important;
            text-align: left !important;
        }}
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"] .st-key-admin_tab_scope [data-testid="stMarkdownContainer"],
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"] .st-key-admin_tab_scope [data-testid="stCaptionContainer"] {{
            margin: 0 !important;
            padding: 0 !important;
            line-height: 1.4 !important;
        }}
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"] .st-key-admin_tab_scope [data-testid="stMarkdownContainer"] p {{
            margin: 0 !important;
            line-height: 1.4 !important;
        }}
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"] .st-key-admin_tab_scope :is(.st-key-admin_branding_card, .st-key-admin_users_card) > [data-testid="stLayoutWrapper"]:has(.st-key-admin_users_table),
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"] .st-key-admin_users_card .st-key-admin_users_table {{
            margin-top: 2px !important;
        }}
        html body [data-testid="stMainBlockContainer"] .st-key-admin_users_card [data-testid="stDataFrame"] {{
            border: 1px solid {color} !important;
            border-radius: 6px !important;
            overflow: hidden !important;
        }}
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"] .st-key-admin_tab_scope [data-testid="stWidgetLabel"] {{
            margin: 0 0 2px 0 !important;
            padding: 0 !important;
            min-height: 0 !important;
        }}
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"] .st-key-admin_tab_scope [data-testid="stWidgetLabel"] p {{
            font-size: 0.8rem !important;
            line-height: 1.35 !important;
            margin: 0 !important;
        }}
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"] .st-key-admin_tab_scope :is([data-testid="stTextInputRootElement"], [data-testid="stTextInputRootElement"] input, [data-baseweb="select"] > div) {{
            min-height: 30px !important;
            height: 30px !important;
            box-sizing: border-box !important;
        }}
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"] .st-key-admin_tab_scope [data-testid="stTextInputRootElement"] input {{
            padding-top: 2px !important;
            padding-bottom: 2px !important;
        }}
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"] .st-key-admin_tab_scope [data-testid="stForm"] {{
            padding: 0 !important;
            border: 0 !important;
            background: transparent !important;
            box-shadow: none !important;
        }}
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"] .st-key-admin_tab_scope :is(.stButton > button, [data-testid="stFormSubmitButton"] > button) {{
            min-height: 30px !important;
            height: 30px !important;
            padding: 2px 10px !important;
            white-space: nowrap !important;
            border: 1px solid {color} !important;
            border-left: 4px solid {color} !important;
            border-radius: 7px !important;
        }}
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"] .st-key-admin_tab_scope :is(.stButton > button, [data-testid="stFormSubmitButton"] > button):not([kind="primary"]):not([kind="primaryFormSubmit"]) {{
            background: linear-gradient(90deg, {fade} 0%, #FFFFFF 100%), #ffffff !important;
        }}
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"] .st-key-admin_tab_scope button p {{
            font-size: 0.8rem !important;
            line-height: 1.2 !important;
            white-space: nowrap !important;
        }}
        html body [data-testid="stMainBlockContainer"] .st-key-admin_brand_identity > [data-testid="stElementContainer"]:has(.st-key-admin_brand_league_name),
        html body [data-testid="stMainBlockContainer"] .st-key-admin_brand_identity > .st-key-admin_brand_league_name {{
            flex: 1 1 auto !important;
            width: auto !important;
            min-width: 0 !important;
        }}
        html body [data-testid="stMainBlockContainer"] .st-key-admin_brand_identity > [data-testid="stElementContainer"]:has(.st-key-admin_brand_color),
        html body [data-testid="stMainBlockContainer"] .st-key-admin_brand_identity > .st-key-admin_brand_color {{
            flex: 0 0 auto !important;
            width: auto !important;
        }}
        html body [data-testid="stMainBlockContainer"] .st-key-admin_branding_card [data-testid="stColorPicker"] button {{
            width: 48px !important;
            min-height: 30px !important;
            height: 30px !important;
        }}
        html body [data-testid="stMainBlockContainer"] .st-key-admin_brand_actions > * {{
            flex: 1 1 0 !important;
            min-width: 0 !important;
        }}
        html body [data-testid="stMainBlockContainer"] .st-key-admin_branding_card :is(.st-key-admin_league_logo_controls, .st-key-admin_corner_icon_controls) > * {{
            flex: 0 0 auto !important;
            width: auto !important;
        }}
        html body [data-testid="stMainBlockContainer"] .st-key-admin_branding_card :is(.st-key-admin_league_logo_controls, .st-key-admin_corner_icon_controls) > :is([data-testid="stElementContainer"]:has([data-testid="stFileUploader"]), [class*="st-key-admin_league_logo_upload_"], [class*="st-key-admin_corner_icon_upload_"]) {{
            flex: 1 1 0 !important;
            min-width: 0 !important;
            width: auto !important;
        }}
        html body [data-testid="stMainBlockContainer"] .st-key-admin_branding_card [data-testid="stFileUploader"] {{
            width: 100% !important;
        }}
        html body [data-testid="stMainBlockContainer"] .st-key-admin_branding_card [data-testid="stFileUploaderDropzone"] {{
            display: flex !important;
            flex-direction: row !important;
            flex-wrap: nowrap !important;
            align-items: center !important;
            gap: 6px !important;
            min-height: 40px !important;
            padding: 3px 6px !important;
            box-sizing: border-box !important;
            border: 1px dashed {color} !important;
            background: rgba(255,255,255,0.65) !important;
        }}
        html body [data-testid="stMainBlockContainer"] .st-key-admin_branding_card [data-testid="stFileUploaderDropzone"] button {{
            min-height: 28px !important;
            height: 28px !important;
            padding: 2px 8px !important;
            border: 1px solid {color} !important;
            background: #ffffff !important;
        }}
        html body [data-testid="stMainBlockContainer"] .st-key-admin_branding_card [data-testid="stFileUploaderDropzoneInstructions"] {{
            display: none !important;
        }}
        html body [data-testid="stMainBlockContainer"] .st-key-admin_branding_card :is(.st-key-admin_clear_league_logo, .st-key-admin_clear_corner_icon) button {{
            padding-left: 7px !important;
            padding-right: 7px !important;
        }}
        .st-key-admin_tab_scope .bll-admin-thumb {{
            width: 40px;
            height: 40px;
            display: flex;
            align-items: center;
            justify-content: center;
        }}
        .st-key-admin_tab_scope .bll-admin-thumb img {{
            width: 40px;
            height: 40px;
            object-fit: contain;
            display: block;
        }}
        .st-key-admin_tab_scope .bll-admin-thumb-empty {{
            font-size: 0.75rem;
            color: #64748b;
            border: 1px dashed {color};
            border-radius: 6px;
            box-sizing: border-box;
        }}
        html body [data-testid="stMainBlockContainer"] .st-key-admin_tab_scope [data-testid="stCheckbox"] {{
            min-height: 0 !important;
        }}
        @media (min-width: 641px) {{
            html body [data-testid="stMainBlockContainer"] .st-key-admin_tab_scope [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"] .st-key-admin_add_user_card) {{
                align-items: stretch !important;
            }}
            html body [data-testid="stMainBlockContainer"] .st-key-admin_tab_scope [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"] .st-key-admin_add_user_card) > [data-testid="stColumn"],
            html body [data-testid="stMainBlockContainer"] .st-key-admin_tab_scope [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"] .st-key-admin_add_user_card) > [data-testid="stColumn"] > [data-testid="stVerticalBlock"],
            html body [data-testid="stMainBlockContainer"] .st-key-admin_tab_scope [data-testid="stLayoutWrapper"]:has(> :is(.st-key-admin_add_user_card, .st-key-admin_reset_pw_card, .st-key-admin_active_card, .st-key-admin_delete_card)) {{
                display: flex !important;
                flex-direction: column !important;
                flex: 1 1 auto !important;
            }}
            html body [data-testid="stMainBlockContainer"] .st-key-admin_tab_scope :is(.st-key-admin_add_user_card, .st-key-admin_reset_pw_card, .st-key-admin_active_card, .st-key-admin_delete_card) {{
                flex: 1 1 auto !important;
            }}
        }}

        /* Admin finishing adjustments. */
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"] .st-key-admin_tab_scope {{
            gap: 10px !important;
        }}
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"] .st-key-admin_tab_scope [data-testid="stCaptionContainer"],
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"] .st-key-admin_tab_scope [data-testid="stCaptionContainer"] *,
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"] .st-key-admin_tab_scope [data-testid="stMarkdownContainer"] p {{
            margin-top: 0 !important;
            margin-bottom: 0 !important;
        }}
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"] .st-key-admin_tab_scope :is(.stButton, [data-testid='stFormSubmitButton']) button {{
            min-height: 30px !important;
            height: 30px !important;
            padding: 2px 10px !important;
            white-space: nowrap !important;
            border: 1px solid {color} !important;
            border-left: 4px solid {color} !important;
            border-radius: 7px !important;
            box-sizing: border-box !important;
        }}
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"] .st-key-admin_tab_scope :is(.stButton, [data-testid='stFormSubmitButton']) button:not([kind="primary"]):not([kind="primaryFormSubmit"]) {{
            background: linear-gradient(90deg, {fade} 0%, #FFFFFF 100%), #ffffff !important;
            color: {color} !important;
        }}
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"] .st-key-admin_tab_scope :is(.st-key-admin_clear_league_logo, .st-key-admin_clear_corner_icon) button {{
            padding-left: 7px !important;
            padding-right: 7px !important;
        }}
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"] .st-key-admin_tab_scope :is(.st-key-admin_brand_identity, .st-key-admin_brand_actions, .st-key-admin_league_logo_controls, .st-key-admin_corner_icon_controls) {{
            gap: 8px !important;
            padding: 0 !important;
            margin: 0 !important;
            min-height: 0 !important;
        }}
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"] .st-key-admin_tab_scope [data-testid='stHorizontalBlock'] {{
            gap: 8px !important;
        }}
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"] .st-key-admin_tab_scope [data-testid="stColorPicker"] [data-testid="stColorPickerBlock"] {{
            width: 46px !important;
            height: 30px !important;
        }}
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"] .st-key-admin_tab_scope [data-testid="stSelectbox"] > div,
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"] .st-key-admin_tab_scope [data-testid="stSelectbox"] > div > div,
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"] .st-key-admin_tab_scope [data-testid="stSelectbox"] > div > div > div {{
            min-height: 30px !important;
            height: 30px !important;
            box-sizing: border-box !important;
        }}
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"] .st-key-admin_tab_scope [data-testid="stSelectbox"] input,
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"] .st-key-admin_tab_scope [data-testid="stSelectbox"] button {{
            height: 28px !important;
            min-height: 0 !important;
            padding-top: 0 !important;
            padding-bottom: 0 !important;
            box-sizing: border-box !important;
        }}
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"] .st-key-admin_tab_scope [data-testid='stDataFrame'] {{
            width: 100% !important;
            max-width: 100% !important;
            box-sizing: border-box !important;
        }}
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"] .st-key-admin_tab_scope :is(.st-key-admin_add_user_card, .st-key-admin_reset_pw_card, .st-key-admin_active_card, .st-key-admin_delete_card),
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"] .st-key-admin_tab_scope :is(.st-key-admin_add_user_card, .st-key-admin_reset_pw_card, .st-key-admin_active_card, .st-key-admin_delete_card) [data-testid="stVerticalBlock"] {{
            gap: 5px !important;
        }}
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"] .st-key-admin_tab_scope .st-key-admin_branding_card > [data-testid="stLayoutWrapper"] > [data-testid="stHorizontalBlock"] {{
            align-items: stretch !important;
        }}
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"] .st-key-admin_tab_scope .st-key-admin_branding_card [data-testid="stColumn"] > [data-testid="stVerticalBlock"] {{
            height: 100% !important;
            justify-content: center !important;
        }}
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"] .st-key-admin_tab_scope .st-key-admin_branding_card {{
            padding-top: 7px !important;
            padding-bottom: 7px !important;
        }}

        /* About the Scheduler: Quick Links match Dashboard top-row tiles. */
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:has(.st-key-dash_top_row, #configured-divisions-overview, .st-key-capacity_plain_english)) .st-key-about_quick_links_row.st-key-about_quick_links_row.st-key-about_quick_links_row {{
            container-type: inline-size;
        }}
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:has(.st-key-dash_top_row, #configured-divisions-overview, .st-key-capacity_plain_english)) .st-key-about_quick_links_row.st-key-about_quick_links_row.st-key-about_quick_links_row [data-testid="stHorizontalBlock"] {{
            display: flex !important;
            flex-wrap: nowrap !important;
            justify-content: flex-start !important;
            align-items: center !important;
            gap: 0.5cm !important;
        }}
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:has(.st-key-dash_top_row, #configured-divisions-overview, .st-key-capacity_plain_english)) .st-key-about_quick_links_row.st-key-about_quick_links_row.st-key-about_quick_links_row [data-testid="stColumn"] {{
            --dash-tile-width: min(max(185px, calc((100cqw + 29px - 64px) * 0.950 / 6.300)), calc((100cqw + 29px - 2cm) / 5));
            flex: 0 0 var(--dash-tile-width) !important;
            width: var(--dash-tile-width) !important;
            min-width: 0 !important;
            max-width: var(--dash-tile-width) !important;
            margin: 0 !important;
            padding: 0 !important;
        }}
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:has(.st-key-dash_top_row, #configured-divisions-overview, .st-key-capacity_plain_english)) .st-key-about_quick_links_row.st-key-about_quick_links_row.st-key-about_quick_links_row [data-testid="stElementContainer"],
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:has(.st-key-dash_top_row, #configured-divisions-overview, .st-key-capacity_plain_english)) .st-key-about_quick_links_row.st-key-about_quick_links_row.st-key-about_quick_links_row [data-testid="stLinkButton"] {{
            width: 100% !important;
            margin: 0 !important;
        }}
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:has(.st-key-dash_top_row, #configured-divisions-overview, .st-key-capacity_plain_english)) .st-key-about_quick_links_row.st-key-about_quick_links_row.st-key-about_quick_links_row [data-testid="stLinkButton"] a,
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:has(.st-key-dash_top_row, #configured-divisions-overview, .st-key-capacity_plain_english)) .st-key-about_quick_links_row.st-key-about_quick_links_row.st-key-about_quick_links_row [data-testid="stLinkButton"] a:hover,
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:has(.st-key-dash_top_row, #configured-divisions-overview, .st-key-capacity_plain_english)) .st-key-about_quick_links_row.st-key-about_quick_links_row.st-key-about_quick_links_row [data-testid="stLinkButton"] a:active,
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:has(.st-key-dash_top_row, #configured-divisions-overview, .st-key-capacity_plain_english)) .st-key-about_quick_links_row.st-key-about_quick_links_row.st-key-about_quick_links_row [data-testid="stLinkButton"] a:focus {{
            box-sizing: border-box !important;
            display: flex !important;
            flex-direction: column !important;
            align-items: center !important;
            justify-content: center !important;
            width: var(--dash-tile-width) !important;
            min-width: 0 !important;
            max-width: 100% !important;
            height: 64px !important;
            min-height: 64px !important;
            max-height: 64px !important;
            margin: 0 !important;
            padding: 5px 7px !important;
            background: linear-gradient(90deg, {fade} 0%, #FFFFFF 100%), #ffffff !important;
            border: 1px solid {color} !important;
            border-left: 4px solid {color} !important;
            border-radius: 8px !important;
            box-shadow: none !important;
            color: #1f1f1f !important;
            font-family: inherit;
            font-size: 0.88rem !important;
            font-weight: 400 !important;
            line-height: 1.2 !important;
            text-align: center !important;
            text-decoration: none !important;
            filter: none !important;
        }}
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:has(.st-key-dash_top_row, #configured-divisions-overview, .st-key-capacity_plain_english)) .st-key-about_quick_links_row.st-key-about_quick_links_row.st-key-about_quick_links_row [data-testid="stLinkButton"] a :is(div, span, p) {{
            width: 100% !important;
            margin: 0 !important;
            padding: 0 !important;
            font-family: inherit !important;
            font-size: 0.88rem !important;
            font-weight: 400 !important;
            color: #1f1f1f !important;
            line-height: 1.2 !important;
            text-align: center !important;
            white-space: normal !important;
            overflow: visible !important;
            text-overflow: clip !important;
            text-decoration: none !important;
        }}

        /* Shared design system, based on the Dashboard. */
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:has(.st-key-dash_top_row, #configured-divisions-overview, .st-key-capacity_plain_english)):not(:first-of-type):not(:first-of-type) h1,
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:has(.st-key-dash_top_row, #configured-divisions-overview, .st-key-capacity_plain_english)):not(:first-of-type):not(:first-of-type) h2,
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:has(.st-key-dash_top_row, #configured-divisions-overview, .st-key-capacity_plain_english)):not(:first-of-type):not(:first-of-type) h3,
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:has(.st-key-dash_top_row, #configured-divisions-overview, .st-key-capacity_plain_english)):not(:first-of-type):not(:first-of-type) h4,
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:has(.st-key-dash_top_row, #configured-divisions-overview, .st-key-capacity_plain_english)):not(:first-of-type):not(:first-of-type) h5,
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:has(.st-key-dash_top_row, #configured-divisions-overview, .st-key-capacity_plain_english)):not(:first-of-type):not(:first-of-type) .bll-subsection-title,
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:has(.st-key-dash_top_row, #configured-divisions-overview, .st-key-capacity_plain_english)):not(:first-of-type):not(:first-of-type) .bll-about-group,
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:has(.st-key-dash_top_row, #configured-divisions-overview, .st-key-capacity_plain_english)):not(:first-of-type):not(:first-of-type) .bll-minor-title,
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:has(.st-key-dash_top_row, #configured-divisions-overview, .st-key-capacity_plain_english)):not(:first-of-type):not(:first-of-type) .bll-audit-diffs-heading,
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:has(.st-key-dash_top_row, #configured-divisions-overview, .st-key-capacity_plain_english)):not(:first-of-type):not(:first-of-type) .bll-quick-links-title {{
            font-family: "Oswald", sans-serif !important;
            font-weight: 500 !important;
            letter-spacing: 0.01em !important;
            line-height: 1.4 !important;
            margin-top: 0 !important;
            margin-bottom: 6px !important;
            padding: 0 !important;
            color: #1f1f1f !important;
            text-align: left !important;
        }}
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:has(.st-key-dash_top_row, #configured-divisions-overview, .st-key-capacity_plain_english)):not(:first-of-type):not(:first-of-type) h1,
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:has(.st-key-dash_top_row, #configured-divisions-overview, .st-key-capacity_plain_english)):not(:first-of-type):not(:first-of-type) h2,
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:has(.st-key-dash_top_row, #configured-divisions-overview, .st-key-capacity_plain_english)):not(:first-of-type):not(:first-of-type) h3 {{
            font-size: 1.75rem !important;
        }}
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:has(.st-key-dash_top_row, #configured-divisions-overview, .st-key-capacity_plain_english)):not(:first-of-type):not(:first-of-type) .about-heading {{
            font-size: 1.75rem !important;
            margin-top: 0.9rem !important;
        }}
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:has(.st-key-dash_top_row, #configured-divisions-overview, .st-key-capacity_plain_english)):not(:first-of-type):not(:first-of-type) h4 {{
            font-size: 1.5rem !important;
        }}
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:has(.st-key-dash_top_row, #configured-divisions-overview, .st-key-capacity_plain_english)):not(:first-of-type):not(:first-of-type) .bll-minor-title,
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:has(.st-key-dash_top_row, #configured-divisions-overview, .st-key-capacity_plain_english)):not(:first-of-type):not(:first-of-type) .bll-about-group,
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:has(.st-key-dash_top_row, #configured-divisions-overview, .st-key-capacity_plain_english)):not(:first-of-type):not(:first-of-type) .bll-subsection-title {{
            font-size: 1.25rem !important;
        }}
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:has(.st-key-dash_top_row, #configured-divisions-overview, .st-key-capacity_plain_english)):not(:first-of-type):not(:first-of-type) [data-testid='stExpander'] summary p,
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:has(.st-key-dash_top_row, #configured-divisions-overview, .st-key-capacity_plain_english)):not(:first-of-type):not(:first-of-type) [data-testid='stExpander'] summary [data-testid='stMarkdownContainer'] {{
            font-family: "Oswald", sans-serif !important;
            font-weight: 500 !important;
            letter-spacing: 0.01em !important;
            font-size: 1.5rem !important;
            line-height: 1.3 !important;
            color: #1f1f1f !important;
        }}
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:has(.st-key-dash_top_row, #configured-divisions-overview, .st-key-capacity_plain_english)):not(:first-of-type):not(:first-of-type) .bll-quick-links-title,
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:has(.st-key-dash_top_row, #configured-divisions-overview, .st-key-capacity_plain_english)):not(:first-of-type):not(:first-of-type) [data-testid='stElementContainer'] .bll-audit-diffs-heading {{
            font-family: "Oswald", sans-serif !important;
            font-size: 1.5rem !important;
            font-weight: 500 !important;
            letter-spacing: 0.01em !important;
            line-height: 1.4 !important;
            color: #1f1f1f !important;
            margin: 0 0 6px 0 !important;
        }}
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:has(.st-key-dash_top_row, #configured-divisions-overview, .st-key-capacity_plain_english)):not(:first-of-type):not(:first-of-type) h1 code,
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:has(.st-key-dash_top_row, #configured-divisions-overview, .st-key-capacity_plain_english)):not(:first-of-type):not(:first-of-type) h2 code,
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:has(.st-key-dash_top_row, #configured-divisions-overview, .st-key-capacity_plain_english)):not(:first-of-type):not(:first-of-type) h3 code,
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:has(.st-key-dash_top_row, #configured-divisions-overview, .st-key-capacity_plain_english)):not(:first-of-type):not(:first-of-type) h4 code {{
            font-family: inherit !important;
            font-size: inherit !important;
            font-weight: inherit !important;
            color: inherit !important;
            background: transparent !important;
        }}
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:has(.st-key-dash_top_row, #configured-divisions-overview, .st-key-capacity_plain_english)):not(:first-of-type):not(:first-of-type) [data-testid='stElementContainer']:has(+ [data-testid='stElementContainer'] [data-testid='stCaptionContainer']) > [data-testid='stHeading'] :is(h1,h2,h3,h4) {{
            margin-bottom: 6px !important;
        }}
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:has(.st-key-dash_top_row, #configured-divisions-overview, .st-key-capacity_plain_english)):not(:first-of-type):not(:first-of-type) :is(.st-key-season_template_download_card, .st-key-season_config_load_card, .st-key-builder_official_saved_card, .st-key-builder_saved_select_card, .st-key-builder_saved_actions_card, .st-key-builder_saved_save_card, .st-key-builder_calendar_card, .st-key-daily_sheets_card, .st-key-audit_log_card, .st-key-admin_users_card, .st-key-admin_branding_card, .st-key-about_quick_links_card, .st-key-audit_rollover_card, .st-key-admin_add_user_card, .st-key-admin_reset_pw_card, .st-key-admin_active_card, .st-key-admin_delete_card, .st-key-capacity_plain_english, .st-key-schedule_run_summary, [data-testid='stExpander'], [data-testid='stForm']:not(.st-key-admin_tab_scope [data-testid='stForm'])) {{
            border: 1px solid {color} !important;
            border-left: 4px solid {color} !important;
            border-radius: 8px !important;
            background: linear-gradient(90deg, {fade} 0%, #FFFFFF 100%), #ffffff !important;
            background-color: #ffffff !important;
            box-shadow: none !important;

            box-sizing: border-box !important;
        }}
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:has(.st-key-dash_top_row, #configured-divisions-overview, .st-key-capacity_plain_english)):not(:first-of-type):not(:first-of-type) :is(.stButton button, .stDownloadButton button, [data-testid='stDownloadButton'] button, [data-testid='stFormSubmitButton'] button, [data-testid='stLinkButton'] > a, [data-testid='stPopover'] button, [data-testid='stFileUploaderDropzone'] button) {{
            border: 1px solid {color} !important;
            border-left: 4px solid {color} !important;
            border-radius: 8px !important;
            background: linear-gradient(90deg, {fade} 0%, #FFFFFF 100%), #ffffff !important;
            background-color: #ffffff !important;
            box-shadow: none !important;
        }}
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:has(.st-key-dash_top_row, #configured-divisions-overview, .st-key-capacity_plain_english)):not(:first-of-type):not(:first-of-type) :is([data-testid='stTextInputRootElement'], [data-testid='stDateInputField'], [data-testid='stNumberInputContainer'], [data-testid='stTextAreaRootElement'], [data-testid='stSelectbox'] [role='group'], [data-testid='stMultiSelect'] [role='group']:has(> [data-testid='stMultiSelectTagsContainer']), [data-testid='stTimeInput'] [data-testid='stTimeInputField'], [data-testid='stFileUploaderDropzone']) {{
            border: 1px solid {color} !important;
            border-left: 4px solid {color} !important;
            border-radius: 8px !important;
            background: linear-gradient(90deg, {fade} 0%, #FFFFFF 100%), #ffffff !important;
            background-color: #ffffff !important;
            box-shadow: none !important;
        }}
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:has(.st-key-dash_top_row, #configured-divisions-overview, .st-key-capacity_plain_english)):not(:first-of-type):not(:first-of-type) [data-testid='stTextInputRootElement'] input,
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:has(.st-key-dash_top_row, #configured-divisions-overview, .st-key-capacity_plain_english)):not(:first-of-type):not(:first-of-type) [data-testid='stNumberInputContainer'] input,
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:has(.st-key-dash_top_row, #configured-divisions-overview, .st-key-capacity_plain_english)):not(:first-of-type):not(:first-of-type) [data-testid='stTextAreaRootElement'] textarea {{
            background: transparent !important;
            background-color: transparent !important;
        }}
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:has(.st-key-dash_top_row, #configured-divisions-overview, .st-key-capacity_plain_english)):not(:first-of-type):not(:first-of-type) [data-testid='stExpander'] details,
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:has(.st-key-dash_top_row, #configured-divisions-overview, .st-key-capacity_plain_english)):not(:first-of-type):not(:first-of-type) [data-testid='stExpander'] summary {{
            border-color: {color} !important;
            background: transparent !important;
        }}
        html body [data-testid='stMainBlockContainer'] .st-key-season_inputs_scope.st-key-season_inputs_scope :is(.st-key-season_template_choice,.st-key-season_inputs_xlsx_uploader,.st-key-si_optional_brand_color,.st-key-si_optional_include_spring_break_blackout,:is(.st-key-si_optional_enable_ordered_flex_rules,[class*="st-key-si_optional_enable_ordered_flex_rules__cfg"]),:is(.st-key-si_optional_1_overflow_game_fields,[class*="st-key-si_optional_1_overflow_game_fields__cfg"]),:is(.st-key-si_optional_2_practice_window_alignment,[class*="st-key-si_optional_2_practice_window_alignment__cfg"]),:is(.st-key-si_optional_3_solo_practices_for_odd_team_divisions,[class*="st-key-si_optional_3_solo_practices_for_odd_team_divisions__cfg"]),:is(.st-key-si_optional_4_overflow_practice_fields,[class*="st-key-si_optional_4_overflow_practice_fields__cfg"]),:is(.st-key-si_optional_5_home_away_alternation_flex,[class*="st-key-si_optional_5_home_away_alternation_flex__cfg"]),:is(.st-key-si_optional_soft_rule_last_event_must_be_a_game,[class*="st-key-si_optional_soft_rule_last_event_must_be_a_game__cfg"]),:is(.st-key-rice_day_enabled,[class*="st-key-rice_day_enabled__cfg"]),:is(.st-key-rice_day_block_others,[class*="st-key-rice_day_block_others__cfg"]),:is(.st-key-rice_day_start_time,[class*="st-key-rice_day_start_time__cfg"]),:is(.st-key-rice_day_start_date,[class*="st-key-rice_day_start_date__cfg"]),:is(.st-key-rice_day_end_date,[class*="st-key-rice_day_end_date__cfg"]),:is(.st-key-rice_day_min_between,[class*="st-key-rice_day_min_between__cfg"]),:is(.st-key-new_coach_name_input,[class*="st-key-new_coach_name_input__cfg"]),:is(.st-key-new_coach_teams_input,[class*="st-key-new_coach_teams_input__cfg"]),.st-key-si_optional_spring_break_start,.st-key-si_optional_spring_break_end,:is(.st-key-autofit_po_weeks,[class*="st-key-autofit_po_weeks__cfg"]),:is(.st-key-autofit_use_comfort,[class*="st-key-autofit_use_comfort__cfg"])) :is([data-testid="stTextInputRootElement"],[data-testid="stDateInputField"],[data-testid="stNumberInputContainer"],[data-testid="stSelectbox"] [role="group"],[data-testid="stMultiSelect"] [role="group"]:has(> [data-testid="stMultiSelectTagsContainer"]),[data-testid="stTextArea"] [data-testid="stTextAreaRootElement"],[data-baseweb="select"] > div,[data-baseweb="input"],[data-baseweb="base-input"],[data-testid="stFileUploaderDropzone"],[data-testid="stCheckbox"] [data-testid="stWidgetLabel"],[data-testid="stRadio"] [data-testid="stWidgetLabel"],[data-testid="stRadioOption"]) {{
            background: linear-gradient(90deg, #EAF7EE 0%, #EAF7EE 100%) !important;
            background-color: #EAF7EE !important;
        }}
        html body [data-testid="stMainBlockContainer"] .st-key-season_inputs_scope [class*="st-key-si_required_max_touches_"] [data-testid="stNumberInputContainer"]:not(#si-required-unused):not(#si-required-unused-2),
        html body .st-key-season_inputs_scope.st-key-season_inputs_scope [class*="st-key-si_required_max_touches_"] [data-testid="stNumberInputContainer"] {{
            background: #FEF9E7 !important;
            background-color: #FEF9E7 !important;
        }}
        html body [data-testid='stMainBlockContainer'] .st-key-season_inputs_scope.st-key-season_inputs_scope [data-testid="stColorPicker"] [data-testid="stWidgetLabel"] {{
            background: linear-gradient(90deg, #EAF7EE 0%, #EAF7EE 100%) !important;
            background-color: #EAF7EE !important;
        }}
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:has(.st-key-dash_top_row, #configured-divisions-overview, .st-key-capacity_plain_english)):not(:first-of-type):not(:first-of-type) button:is([kind='primary'],[kind='primaryFormSubmit']) p,
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:has(.st-key-dash_top_row, #configured-divisions-overview, .st-key-capacity_plain_english)):not(:first-of-type):not(:first-of-type) button[data-testid='stBaseButton-primary'] p,
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:has(.st-key-dash_top_row, #configured-divisions-overview, .st-key-capacity_plain_english)):not(:first-of-type):not(:first-of-type) button[data-testid='stBaseButton-primaryFormSubmit'] p {{
            color: #B81D29 !important;
            font-weight: 700 !important;
        }}
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:has(.st-key-dash_top_row, #configured-divisions-overview, .st-key-capacity_plain_english)):not(:first-of-type):not(:first-of-type) button:is([kind='secondary'],[kind='secondaryFormSubmit']),
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:has(.st-key-dash_top_row, #configured-divisions-overview, .st-key-capacity_plain_english)):not(:first-of-type):not(:first-of-type) button:is([kind='secondary'],[kind='secondaryFormSubmit']) p {{
            color: #1f1f1f !important;
        }}
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:has(.st-key-dash_top_row, #configured-divisions-overview, .st-key-capacity_plain_english)):not(:first-of-type):not(:first-of-type) button:disabled {{
            opacity: 0.55 !important;
        }}
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:has(.st-key-dash_top_row, #configured-divisions-overview, .st-key-capacity_plain_english)):not(:first-of-type):not(:first-of-type) .st-key-admin_tab_scope.st-key-admin_tab_scope :is(h3,h4) {{
            font-size: 1.5rem !important;
            line-height: 1.4 !important;
            margin: 0 0 6px 0 !important;
        }}
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:has(.st-key-dash_top_row, #configured-divisions-overview, .st-key-capacity_plain_english)):not(:first-of-type):not(:first-of-type) .st-key-admin_tab_scope.st-key-admin_tab_scope .bll-minor-title {{
            font-size: 1rem !important;
            line-height: 1.4 !important;
            margin: 0 0 6px 0 !important;
        }}
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:has(.st-key-dash_top_row, #configured-divisions-overview, .st-key-capacity_plain_english)):not(:first-of-type):not(:first-of-type) .st-key-admin_tab_scope.st-key-admin_tab_scope :is(.st-key-admin_clear_league_logo,.st-key-admin_clear_corner_icon) button {{
            padding-left: 7px !important;
            padding-right: 7px !important;
        }}
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:has(.st-key-dash_top_row, #configured-divisions-overview, .st-key-capacity_plain_english)):not(:first-of-type):not(:first-of-type) .st-key-admin_tab_scope.st-key-admin_tab_scope form [data-testid='stHorizontalBlock'] {{
            align-items: flex-start !important;
        }}
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:has(.st-key-dash_top_row, #configured-divisions-overview, .st-key-capacity_plain_english)):not(:first-of-type):not(:first-of-type) .st-key-admin_branding_card .st-key-admin_brand_identity [data-testid='stColorPicker'] button {{
            padding: 0 !important;
        }}
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:has(.st-key-dash_top_row, #configured-divisions-overview, .st-key-capacity_plain_english)):not(:first-of-type):not(:first-of-type) .st-key-about_quick_links_card {{
            gap: 8px !important;
        }}
        html body [data-testid='stSidebar'] .ask-scheduler-title {{
            font-family: "Oswald", sans-serif !important;
            font-weight: 500 !important;
            letter-spacing: 0.01em !important;
        }}
        html body [data-testid='stMainBlockContainer'] h3#configured-divisions-overview {{
            line-height: 1.4 !important;
            margin-bottom: 6px !important;
        }}

        /* Final shared typography and compact Admin adjustments. */
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:has(.st-key-dash_top_row, #configured-divisions-overview, .st-key-capacity_plain_english)):not(:first-of-type):not(:first-of-type):not(:first-of-type) :is(.st-key-season_template_download_card,.st-key-season_config_load_card,.st-key-builder_official_saved_card,.st-key-builder_saved_select_card,.st-key-builder_saved_actions_card,.st-key-builder_saved_save_card,.st-key-builder_calendar_card,.st-key-daily_sheets_card,.st-key-audit_log_card,.st-key-audit_rollover_card,.st-key-about_quick_links_card,.st-key-admin_tab_scope,.st-key-schedule_run_summary,.st-key-capacity_plain_english,[data-testid='stExpander']) :is(h2,h3,h4):not(.bll-minor-title),
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:has(.st-key-dash_top_row, #configured-divisions-overview, .st-key-capacity_plain_english)):not(:first-of-type):not(:first-of-type):not(:first-of-type) :is(h4),
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:has(.st-key-dash_top_row, #configured-divisions-overview, .st-key-capacity_plain_english)):not(:first-of-type):not(:first-of-type):not(:first-of-type) [data-testid='stExpander'] summary p,
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:has(.st-key-dash_top_row, #configured-divisions-overview, .st-key-capacity_plain_english)):not(:first-of-type):not(:first-of-type):not(:first-of-type) [data-testid='stExpander'] summary [data-testid='stMarkdownContainer'],
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:has(.st-key-dash_top_row, #configured-divisions-overview, .st-key-capacity_plain_english)):not(:first-of-type):not(:first-of-type):not(:first-of-type) .bll-quick-links-title,
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:has(.st-key-dash_top_row, #configured-divisions-overview, .st-key-capacity_plain_english)):not(:first-of-type):not(:first-of-type):not(:first-of-type) [data-testid='stElementContainer'] .bll-audit-diffs-heading.bll-audit-diffs-heading,
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:has(.st-key-dash_top_row, #configured-divisions-overview, .st-key-capacity_plain_english)):not(:first-of-type):not(:first-of-type):not(:first-of-type) .bll-subsection-title,
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:has(.st-key-dash_top_row, #configured-divisions-overview, .st-key-capacity_plain_english)):not(:first-of-type):not(:first-of-type):not(:first-of-type) .bll-about-group {{
            font-size: 1.25rem !important;
        }}
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:has(.st-key-dash_top_row, #configured-divisions-overview, .st-key-capacity_plain_english)):not(:first-of-type):not(:first-of-type):not(:first-of-type) :is(h1,h2,h3,h4,h5),
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:has(.st-key-dash_top_row, #configured-divisions-overview, .st-key-capacity_plain_english)):not(:first-of-type):not(:first-of-type):not(:first-of-type) .bll-quick-links-title,
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:has(.st-key-dash_top_row, #configured-divisions-overview, .st-key-capacity_plain_english)):not(:first-of-type):not(:first-of-type):not(:first-of-type) .bll-about-group,
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:has(.st-key-dash_top_row, #configured-divisions-overview, .st-key-capacity_plain_english)):not(:first-of-type):not(:first-of-type):not(:first-of-type) .bll-audit-diffs-heading {{
            line-height: 1.4 !important;
            padding-top: 1px !important;
            padding-bottom: 1px !important;
        }}
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:has(.st-key-dash_top_row, #configured-divisions-overview, .st-key-capacity_plain_english)):not(:first-of-type):not(:first-of-type):not(:first-of-type) [data-testid='stMarkdownContainer']:has(> :is(h1,h2,h3,h4,h5)),
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:has(.st-key-dash_top_row, #configured-divisions-overview, .st-key-capacity_plain_english)):not(:first-of-type):not(:first-of-type):not(:first-of-type) [data-testid='stMarkdownContainer']:has(> div > :is(h1,h2,h3,h4,h5)) {{
            margin-bottom: 0 !important;
        }}
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:has(.st-key-dash_top_row, #configured-divisions-overview, .st-key-capacity_plain_english)):not(:first-of-type):not(:first-of-type):not(:first-of-type) :is(h1,h2,h3,h4):not(.bll-minor-title) {{
            margin-bottom: 6px !important;
        }}
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:has(.st-key-dash_top_row, #configured-divisions-overview, .st-key-capacity_plain_english)):not(:first-of-type):not(:first-of-type):not(:first-of-type) .about-heading {{
            margin-top: 0.75rem !important;
        }}
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:has(.st-key-dash_top_row, #configured-divisions-overview, .st-key-capacity_plain_english)):not(:first-of-type):not(:first-of-type):not(:first-of-type) .st-key-admin_tab_scope.st-key-admin_tab_scope.st-key-admin_tab_scope :is(h3,h4) {{
            font-size: 1.25rem !important;
            line-height: 1.4 !important;
            margin: 0 0 6px 0 !important;
            padding: 0 !important;
        }}
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:has(.st-key-dash_top_row, #configured-divisions-overview, .st-key-capacity_plain_english)):not(:first-of-type):not(:first-of-type):not(:first-of-type) .st-key-admin_tab_scope.st-key-admin_tab_scope.st-key-admin_tab_scope .bll-minor-title {{
            font-size: 1rem !important;
            line-height: 1.4 !important;
        }}
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:has(.st-key-dash_top_row, #configured-divisions-overview, .st-key-capacity_plain_english)):not(:first-of-type):not(:first-of-type):not(:first-of-type) .st-key-admin_tab_scope.st-key-admin_tab_scope.st-key-admin_tab_scope :is(.st-key-admin_branding_card,.st-key-admin_users_card) {{
            gap: 4px !important;
        }}
        html body [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]:not(:has(.st-key-dash_top_row, #configured-divisions-overview, .st-key-capacity_plain_english)):not(:first-of-type):not(:first-of-type):not(:first-of-type) .st-key-audit_rollover_card .st-key-audit_rollover_btn button {{
            padding-left: 6px !important;
            padding-right: 6px !important;
            width: 100% !important;
        }}


        html body [data-testid='stMainBlockContainer'] [data-testid='stTabs'] [role='tabpanel']:not(:has(.st-key-dash_top_row, #configured-divisions-overview, .st-key-capacity_plain_english)):not(:first-of-type):not(:first-of-type):not(:first-of-type):not(:first-of-type) .st-key-admin_tab_scope.st-key-admin_tab_scope.st-key-admin_tab_scope.st-key-admin_tab_scope .st-key-admin_branding_card {{
            display: grid !important;
            grid-template-columns: max-content minmax(0, 1fr) !important;
            align-items: center !important;
            column-gap: 12px !important;
            row-gap: 8px !important;
            padding-top: 10px !important;
            padding-bottom: 10px !important;
        }}
        html body [data-testid='stMainBlockContainer'] [data-testid='stTabs'] [role='tabpanel']:not(:has(.st-key-dash_top_row, #configured-divisions-overview, .st-key-capacity_plain_english)):not(:first-of-type):not(:first-of-type):not(:first-of-type):not(:first-of-type) .st-key-admin_tab_scope.st-key-admin_tab_scope.st-key-admin_tab_scope.st-key-admin_tab_scope .st-key-admin_branding_card > :nth-child(3) {{
            grid-column: 1 / -1 !important;
            width: 100% !important;
        }}
        html body [data-testid='stMainBlockContainer'] [data-testid='stTabs'] [role='tabpanel']:not(:has(.st-key-dash_top_row, #configured-divisions-overview, .st-key-capacity_plain_english)):not(:first-of-type):not(:first-of-type):not(:first-of-type):not(:first-of-type) .st-key-admin_tab_scope.st-key-admin_tab_scope.st-key-admin_tab_scope.st-key-admin_tab_scope .st-key-admin_branding_card [data-testid="stColumn"] > [data-testid="stVerticalBlock"] {{
            justify-content: flex-start !important;
        }}
        html body [data-testid='stMainBlockContainer'] [data-testid='stTabs'] [role='tabpanel']:not(:has(.st-key-dash_top_row, #configured-divisions-overview, .st-key-capacity_plain_english)):not(:first-of-type):not(:first-of-type):not(:first-of-type):not(:first-of-type) .st-key-admin_tab_scope.st-key-admin_tab_scope.st-key-admin_tab_scope.st-key-admin_tab_scope .st-key-admin_users_card {{
            gap: 6px !important;
        }}
        html body [data-testid='stMainBlockContainer'] [data-testid='stTabs'] [role='tabpanel']:not(:has(.st-key-dash_top_row, #configured-divisions-overview, .st-key-capacity_plain_english)):not(:first-of-type):not(:first-of-type):not(:first-of-type):not(:first-of-type) .st-key-about_quick_links_card [data-testid="stMarkdown"],
        html body [data-testid='stMainBlockContainer'] [data-testid='stTabs'] [role='tabpanel']:not(:has(.st-key-dash_top_row, #configured-divisions-overview, .st-key-capacity_plain_english)):not(:first-of-type):not(:first-of-type):not(:first-of-type):not(:first-of-type) .st-key-about_quick_links_card [data-testid="stMarkdownContainer"]:has(.bll-quick-links-title) {{
            margin: 0 !important;
            padding: 0 !important;
            height: auto !important;
            min-height: 0 !important;
        }}
        html body [data-testid='stMainBlockContainer'] [data-testid='stTabs'] [role='tabpanel']:not(:has(.st-key-dash_top_row, #configured-divisions-overview, .st-key-capacity_plain_english)):not(:first-of-type):not(:first-of-type):not(:first-of-type):not(:first-of-type) .st-key-about_quick_links_card .bll-quick-links-title {{
            display: block !important;
            margin: 0 0 6px 0 !important;
            padding: 0 0 2px 0 !important;
        }}
        html body [data-testid='stMainBlockContainer'] [data-testid='stTabs'] [role='tabpanel']:not(:has(.st-key-dash_top_row, #configured-divisions-overview, .st-key-capacity_plain_english)):not(:first-of-type):not(:first-of-type):not(:first-of-type):not(:first-of-type) .st-key-about_quick_links_card .st-key-about_quick_links_row {{
            margin-top: 2px !important;
        }}
        html body [data-testid='stMainBlockContainer'] [data-testid='stTabs'] [role='tabpanel']:not(:has(.st-key-dash_top_row, #configured-divisions-overview, .st-key-capacity_plain_english)):not(:first-of-type):not(:first-of-type):not(:first-of-type):not(:first-of-type) .st-key-audit_rollover_card {{
            padding-left: 10px !important;
            padding-right: 10px !important;
        }}

        html body [data-testid='stMainBlockContainer'] [data-testid='stTabs'] [role='tabpanel'] .st-key-admin_tab_scope.st-key-admin_tab_scope.st-key-admin_tab_scope.st-key-admin_tab_scope.st-key-admin_tab_scope {{
            gap: 5px !important;
        }}
        html body [data-testid='stMainBlockContainer'] [data-testid='stTabs'] [role='tabpanel'] .st-key-admin_tab_scope.st-key-admin_tab_scope.st-key-admin_tab_scope.st-key-admin_tab_scope.st-key-admin_tab_scope .st-key-admin_branding_card {{
            row-gap: 5px !important;
            padding-top: 8px !important;
            padding-bottom: 8px !important;
        }}
        html body [data-testid='stMainBlockContainer'] [data-testid='stTabs'] [role='tabpanel'] .st-key-admin_tab_scope.st-key-admin_tab_scope.st-key-admin_tab_scope.st-key-admin_tab_scope.st-key-admin_tab_scope :is(.st-key-admin_add_user_card,.st-key-admin_reset_pw_card,.st-key-admin_active_card,.st-key-admin_delete_card) {{
            padding-top: 6px !important;
            padding-bottom: 6px !important;
        }}

        /* Global normal document spacing between titles and following text. */
        html body #stMain#stMain [data-testid='stMainBlockContainer'] :is(h1,h2,h3,h4,h5,h6,.bll-card-title,.bll-quick-links-title,.bll-about-group,.bll-audit-diffs-heading,.bll-subsection-title,.bll-minor-title):not(.st-key-capacity_plain_english, .st-key-capacity_plain_english *),
        html body #stMain#stMain [data-testid='stMainBlockContainer'] [data-testid='stElementContainer']:has(+ [data-testid='stElementContainer'] [data-testid='stCaptionContainer']) [data-testid='stMarkdownContainer'] > p:has(> strong:only-child):not(.st-key-capacity_plain_english, .st-key-capacity_plain_english *),
        html body #stMain#stMain [data-testid='stMainBlockContainer'] [data-testid='stMarkdownContainer'] > p:has(> strong:only-child):has(+ p):not(.st-key-capacity_plain_english, .st-key-capacity_plain_english *),
        html body [data-testid='stSidebar'] .bll-sidebar-brand-title {{
            line-height: 1.4 !important;
            margin-bottom: 6px !important;
        }}
        html body #stMain#stMain [data-testid='stMainBlockContainer'] [data-testid='stMarkdownContainer']:has(:is(h1,h2,h3,h4,h5,h6,.bll-card-title,.bll-quick-links-title,.bll-about-group,.bll-audit-diffs-heading,.bll-subsection-title,.bll-minor-title)):not(:has(.bll-header)):not(.st-key-capacity_plain_english, .st-key-capacity_plain_english *),
        html body #stMain#stMain [data-testid='stMainBlockContainer'] [data-testid='stElementContainer']:has(+ [data-testid='stElementContainer'] [data-testid='stCaptionContainer']) [data-testid='stMarkdownContainer']:has(> p > strong:only-child):not(.st-key-capacity_plain_english, .st-key-capacity_plain_english *) {{
            margin-bottom: 0 !important;
            height: auto !important;
        }}
        html body #stMain#stMain [data-testid='stMainBlockContainer'] [data-testid='stTabs'] [role='tabpanel']:not(:has(.st-key-dash_top_row, #configured-divisions-overview, .st-key-capacity_plain_english)) [data-testid='stCaptionContainer'],
        html body #stMain#stMain [data-testid='stMainBlockContainer'] [data-testid='stTabs'] [role='tabpanel']:not(:has(.st-key-dash_top_row, #configured-divisions-overview, .st-key-capacity_plain_english)) [data-testid='stCaptionContainer'] p,
        html body #stMain#stMain [data-testid='stMainBlockContainer'] [data-testid='stTabs'] [role='tabpanel']:not(:has(.st-key-dash_top_row, #configured-divisions-overview, .st-key-capacity_plain_english)) [data-testid='stExpander'] summary p,
        html body #stMain#stMain [data-testid='stMainBlockContainer'] .st-key-admin_tab_scope [data-testid='stWidgetLabel'] p,
        html body #stMain#stMain [data-testid='stMainBlockContainer'] [data-testid='stElementContainer']:has(h3#configured-divisions-overview) + [data-testid='stElementContainer'] [data-testid='stCaptionContainer'] p,
        html body #stMain#stMain [data-testid='stMainBlockContainer'] .bll-header p,
        html body [data-testid='stSidebar'] .bll-sidebar-note {{
            line-height: 1.4 !important;
        }}
        /* Keep Admin within one screen by reducing outer padding and card gaps. */
        html body #stMain#stMain [data-testid='stMainBlockContainer'] [role='tabpanel']:has(.st-key-admin_tab_scope) {{
            padding-top: 10px !important;
        }}
        html body #stMain#stMain [data-testid='stMainBlockContainer'] .st-key-admin_tab_scope {{
            gap: 5px !important;
        }}
        html body #stMain#stMain [data-testid='stMainBlockContainer'] .st-key-admin_tab_scope .st-key-admin_branding_card {{
            padding-top: 6px !important;
            padding-bottom: 5px !important;
            row-gap: 3px !important;
        }}
        html body #stMain#stMain [data-testid='stMainBlockContainer'] .st-key-admin_tab_scope .st-key-admin_users_card {{
            gap: 4px !important;
            padding-top: 6px !important;
            padding-bottom: 6px !important;
        }}
        html body #stMain#stMain [data-testid='stMainBlockContainer'] .st-key-admin_tab_scope .st-key-admin_users_card > [data-testid='stElementContainer']:has([data-testid='stCaptionContainer']) {{
            margin-bottom: 2px !important;
        }}
        html body #stMain#stMain [data-testid='stMainBlockContainer'] .st-key-admin_tab_scope .st-key-admin_users_card [data-testid='stCaptionContainer'] {{
            margin-bottom: 0 !important;
        }}
        html body #stMain#stMain [data-testid='stMainBlockContainer'] .st-key-admin_tab_scope :is(.st-key-admin_add_user_card,.st-key-admin_reset_pw_card,.st-key-admin_active_card,.st-key-admin_delete_card) {{
            gap: 3px !important;
            padding-top: 6px !important;
            padding-bottom: 5px !important;
        }}
        html body #stMain#stMain [data-testid='stMainBlockContainer'] .st-key-admin_tab_scope :is(.st-key-admin_add_user_card,.st-key-admin_reset_pw_card,.st-key-admin_active_card,.st-key-admin_delete_card) [data-testid='stForm'] [data-testid='stVerticalBlock'] {{
            gap: 4px !important;
        }}
        /* Daily Field Sheets: one framed card per field, Dashboard ribbon styling. */
        html body [data-testid="stMainBlockContainer"] [class*="st-key-daily_field_frame_"] {{
            background: linear-gradient(90deg, {fade} 0%, #FFFFFF 100%), #ffffff !important;
            border: 1px solid {color} !important;
            border-left: 4px solid {color} !important;
            border-radius: 10px !important;
            box-shadow: 0 1px 3px rgba(0, 0, 0, 0.04) !important;
            padding: 10px 14px 12px 14px !important;
            margin-bottom: 6px !important;
        }}
        html body [data-testid="stMainBlockContainer"] [class*="st-key-daily_field_frame_"] [data-testid="stVerticalBlock"] {{
            gap: 8px !important;
        }}
        .bll-field-frame-head {{
            display: flex;
            align-items: baseline;
            gap: 14px;
            flex-wrap: wrap;
            line-height: 1.4;
        }}
        .bll-field-frame-title {{
            font-family: "Oswald", "Arial Narrow", sans-serif;
            font-weight: 500;
            font-size: 1.35rem;
            letter-spacing: 0.02em;
            color: #1f1f1f;
        }}
        .bll-field-frame-date {{
            font-size: 0.95rem;
            color: #4b5563;
        }}
        /* Match only the archive expander title to the Template selectbox text. */
        html body #stMain#stMain [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]
            .st-key-season_template_download_card > [data-testid="stLayoutWrapper"] > [data-testid="stExpander"] > details > summary [data-testid="stMarkdownContainer"],
        html body #stMain#stMain [data-testid="stMainBlockContainer"] [data-testid="stTabs"] [role="tabpanel"]
            .st-key-season_template_download_card > [data-testid="stLayoutWrapper"] > [data-testid="stExpander"] > details > summary [data-testid="stMarkdownContainer"] p {{
            font-size: 0.875rem !important;
            font-family: "Source Sans", sans-serif !important;
            font-weight: 400 !important;
            line-height: 1.4 !important;
            letter-spacing: normal !important;
        }}

        .bll-daily-all-pdf-spacer {{ height: 6px; }}
        </style>
        """,
        unsafe_allow_html=True,
    )

def _render_capacity_panel(report, show_ok: bool = False, confirmation_key: Optional[str] = None) -> None:
    """Color-coded Capacity Check lines (Impossible / Tight / OK)."""
    if report is None:
        return
    st.markdown("#### Capacity Check")
    if confirmation_key:
        render_action_confirmation(confirmation_key, show_title=False)
    overall = report.overall
    if overall == "Impossible":
        st.error(report.summary_line())
    elif overall == "Tight":
        st.warning(report.summary_line())
    else:
        st.success(report.summary_line())
    shown = 0
    for f in sorted(report.findings, key=lambda f: {"Impossible": 0, "Tight": 1, "OK": 2}.get(f.severity, 3)):
        if f.severity == "OK" and not show_ok:
            continue
        text = f.line()
        if f.severity == "Impossible":
            st.error(text)
        elif f.severity == "Tight":
            st.warning(text)
        else:
            st.success(text)
        shown += 1
    if not show_ok:
        ok_lines = [f.line() for f in report.findings if f.severity == "OK"]
        if ok_lines:
            with st.expander(f"Show {len(ok_lines)} OK item(s)"):
                for line in ok_lines:
                    st.success(line)
    st.caption(f"Counting-only pre-check, finished in {report.runtime_seconds:.2f}s. It does not block solving.")


def _run_confirmed_capacity_check(cfg: SeasonConfig, location: str):
    report = _capacity_for(cfg)
    key = f"capacity_{location}"
    if report is None:
        confirm_action(key, "Capacity Check", "The capacity check could not be calculated.", level="error")
        return None
    impossible, tight = len(report.impossible), len(report.tight)
    counts = f"{impossible} impossible · {tight} tight"
    source = str(st.session_state.get("config_source") or "")
    config = str(cfg.season_label)
    if source.startswith("Uploaded: "):
        config += " / " + source[len("Uploaded: "):]
    confirm_action(
        key,
        "Capacity Check complete",
        f"{counts} · config: {config}" if (impossible or tight) else f"no issues · config: {config}",
        prefix="Last run",
        toast_summary=(f"{impossible} impossible, {tight} tight" if (impossible or tight) else "no issues"),
    )
    return report


def _capacity_for(cfg):
    from bll_scheduler.capacity import check_capacity
    try:
        return check_capacity(cfg)
    except Exception:
        return None

def _display_logo_path(logo_path: Optional[str]) -> Optional[Path]:
    """Use the BLL app icon for default league branding, preserving custom league logos."""
    if not logo_path:
        return None
    path = REPO_ROOT / logo_path
    if path.name in {"bellaire_logo.png", "bellaire_script_b.png"}:
        for candidate in (
            REPO_ROOT / "static" / "bll-app-icon.png",
            REPO_ROOT / "assets" / "bellaire_script_b.png",
        ):
            if candidate.exists():
                return candidate
    return path if path.exists() else None


HISTORICAL_TEMPLATE_PATHS = [
    REPO_ROOT / "inputs" / "Bellaire_Little_League_Season_Configuration_Template.xlsx",
    REPO_ROOT / "inputs" / "Bellaire_Little_League_Spring_2027_Configuration.xlsx",
]


def _seed_template_archive() -> None:
    try:
        storage.seed_default_archived_templates(HISTORICAL_TEMPLATE_PATHS)
    except Exception:
        pass


def _template_date_label(iso_text: str) -> str:
    """Archived template date in Central Prevailing Time, e.g. 'Dec 30, 2026 · 4:15 PM CPT'."""
    return audit.format_central_prevailing_time(iso_text, "short") or str(iso_text or "")[:10]


def _render_download_template_panel() -> None:
    """Download Season Configuration Template: blank .xlsx/.csv plus archived final season templates."""
    from bll_scheduler.config import build_blank_template_csv_bytes, build_blank_template_xlsx_bytes

    st.subheader("Download Season Configuration Template")
    st.markdown(
        "<div class='bll-sidebar-note'>Download a blank template or one of the last 6 archived season templates.</div>",
        unsafe_allow_html=True,
    )
    _seed_template_archive()
    try:
        archived = storage.list_archived_templates(limit=6)
    except Exception as exc:
        archived = []
        st.caption(f"Template archive unavailable: {exc}")

    options: List[str] = ["blank_xlsx", "blank_csv"] + [f"arch_{a['id']}" for a in archived]
    labels: Dict[str, str] = {
        "blank_xlsx": "Blank Template (.xlsx)",
        "blank_csv": "Blank Template (.csv)",
    }
    for a in archived:
        kind = "Final" if a.get("is_official") else "Saved"
        labels[f"arch_{a['id']}"] = f"{a['season_label']} ({kind} · {_template_date_label(a['archived_at'])})"

    tc1, tc2 = st.columns([0.85, 1.15], vertical_alignment="bottom")
    choice = tc1.selectbox(
        "Template (optional)",
        options,
        format_func=lambda k: labels.get(k, k),
        key="season_template_choice",
    )
    xlsx_mime = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    if choice == "blank_xlsx":
        confirmed_download_button(tc2, 'template_download',
            "Download Template",
            data=build_blank_template_xlsx_bytes(),
            file_name="Season_Configuration_Blank_Template.xlsx",
            mime=xlsx_mime,
            type="primary",
            width="stretch",
            key="season_template_download_btn",
        )
    elif choice == "blank_csv":
        confirmed_download_button(tc2, 'template_download',
            "Download Template",
            data=build_blank_template_csv_bytes(),
            file_name="Season_Configuration_Blank_Template.csv",
            mime="text/csv",
            type="primary",
            width="stretch",
            key="season_template_download_btn",
        )
    else:
        rec = storage.get_archived_template(int(choice.split("_", 1)[1]))
        if rec is None:
            st.warning("That archived template is no longer available.")
        else:
            safe = "".join(ch if ch.isalnum() else "_" for ch in rec["season_label"]).strip("_") or "Season"
            dx, dc = st.columns(2)
            confirmed_download_button(dx, 'template_download',
                "Download Template (.xlsx)",
                data=rec.get("xlsx_bytes") or b"",
                file_name=f"{safe}_Final_Template.xlsx",
                mime=xlsx_mime,
                type="primary",
                width="stretch",
                key="season_template_download_xlsx_btn",
                disabled=not rec.get("xlsx_bytes"),
            )
            csv_text = rec.get("csv_text") or ""
            confirmed_download_button(dc, 'template_download',
                "Download Template (.csv)",
                data=("\ufeff" + csv_text).encode("utf-8"),
                file_name=f"{safe}_Final_Template.csv",
                mime="text/csv",
                width="stretch",
                key="season_template_download_csv_btn",
                disabled=not csv_text,
            )
            st.caption(
                f"Archived {_template_date_label(rec['archived_at'])}"
                + (f" by {rec['archived_by']}" if rec.get("archived_by") else "")
            )
    render_action_confirmation("template_download", show_title=False)
    if not archived:
        st.caption("No previous season final templates archived yet. Mark a saved schedule Active, or archive the current config below.")
    with st.expander("Archive Current Config as Template (optional)"):
        st.caption("Saves the configuration currently loaded in this session to the template archive.")
        if (st.button("Archive Current Config", key="season_template_archive_current_btn", width="stretch", **_write_options(message="Read-only accounts cannot change the season configuration")) and not _read_only()):
            try:
                cur: SeasonConfig = st.session_state["season_config"]
                rec = storage.archive_season_template(cur, archived_by=_user_label(_current_user()), is_official=False)
                _log_audit(
                    "template_archived",
                    f"Archived season configuration template '{rec['season_label']}' (#{rec['id']}).",
                    {"template_id": rec["id"], "season_label": rec["season_label"]},
                )
                st.success(f"Archived '{rec['season_label']}' as a template.")
                confirm_action("template_archive", "Template archived", str(rec["season_label"]))
                st.rerun()
            except Exception as exc:
                st.error(f"Archive failed: {exc}")
                confirm_action("template_archive", "Archive failed", str(exc), level="error")
        render_action_confirmation("template_archive")


_SEASON_INPUT_RESET_PREFIXES = ("si_", "season_inputs_", "rice_day_", "autofit_", "rm_coach_")
_SEASON_INPUT_RESET_KEYS = (
    "new_coach_name_input",
    "new_coach_teams_input",
    "save_coach_btn",
    "suggest_holidays_btn",
    "inputs_capacity_btn",
    "capacity_report_inputs",
)
_SEASON_INPUT_KEEP_KEYS = {"season_inputs_xlsx_uploader"}


def _season_input_discovered_keys() -> tuple:
    """Find widget keys declared by the Season Inputs renderers, including future fields."""
    import ast
    import inspect
    import textwrap

    exact, prefixes = set(), set()
    editable = {
        "text_input", "number_input", "date_input", "time_input", "checkbox", "toggle",
        "radio", "selectbox", "multiselect", "slider", "select_slider", "text_area",
        "color_picker", "data_editor", "_season_input_editor", "pills", "segmented_control",
        "button", "file_uploader",
    }
    for name in ("_render_season_inputs_tab", "_render_autofit_panel"):
        fn = globals().get(name)
        if fn is None:
            continue
        try:
            fn = inspect.unwrap(fn)
            tree = ast.parse(textwrap.dedent(inspect.getsource(fn)))
        except (OSError, TypeError, SyntaxError):
            continue
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            call = node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", "")
            if call not in editable:
                continue
            for kw in node.keywords:
                if kw.arg != "key":
                    continue
                if (
                    isinstance(kw.value, ast.Call)
                    and isinstance(kw.value.func, ast.Name)
                    and kw.value.func.id == "_si_key"
                    and len(kw.value.args) == 1
                ):
                    kw.value = kw.value.args[0]
                if isinstance(kw.value, ast.Constant) and isinstance(kw.value.value, str):
                    exact.add(kw.value.value)
                elif isinstance(kw.value, ast.JoinedStr) and kw.value.values:
                    first = kw.value.values[0]
                    if isinstance(first, ast.Constant) and isinstance(first.value, str) and first.value:
                        prefixes.add(first.value)
    return tuple(sorted(exact)), tuple(sorted(prefixes))


def _reset_season_input_widgets() -> List[str]:
    """Discard Season Inputs widget state so every field reloads from the active config."""
    discovered, discovered_prefixes = _season_input_discovered_keys()
    exact = set(_SEASON_INPUT_RESET_KEYS) | set(discovered)
    prefixes = _SEASON_INPUT_RESET_PREFIXES + discovered_prefixes
    removed = []
    for key in list(st.session_state.keys()):
        if not isinstance(key, str) or key in _SEASON_INPUT_KEEP_KEYS:
            continue
        if key in exact or key.startswith(prefixes):
            del st.session_state[key]
            removed.append(key)
    return removed


def _activate_season_config(
    config: SeasonConfig,
    *,
    source: str,
    action: str,
    summary: str,
    extra_audit: Optional[Dict[str, Any]] = None,
) -> None:
    """Make a configuration active and record its changes, for both uploads and manual edits."""
    previous = st.session_state.get("season_config")
    diff = audit.diff_configs(previous, config) if previous is not None else {}
    if action == "config_updated":
        _sync_branding_league_name(config.league_name, _current_branding()["league_name"])
    else:
        _sync_branding_league_name(config.league_name, str(getattr(previous, "league_name", "") or ""))
    st.session_state["season_config"] = config
    st.session_state["config_source"] = source
    if action == "config_updated":
        _log_audit(action, summary, diff)
    else:
        _log_audit(action, summary, extra_audit or {})
        _log_audit("config_updated", f"Applied uploaded Season Inputs for {config.season_label}.", diff)


def _upload_date(value: Any) -> str:
    if isinstance(value, date):
        return f"{value.month}/{value.day}/{value.year}"
    return "—"


def _render_upload_confirmation() -> None:
    info = st.session_state.get("_season_upload_confirmation")
    if not info:
        return
    if st.session_state.pop("_season_upload_toast", False):
        st.toast(f"Config uploaded and applied: {info['season_label']}", icon="✅")

    e = lambda v: html.escape(str(v), quote=True)
    color = str(_current_branding().get("brand_color") or "#ED2D3A")
    import re
    if not re.fullmatch(r"#[0-9A-Fa-f]{3}(?:[0-9A-Fa-f]{3})?", color):
        color = "#ED2D3A"
    warning_html = ""
    if info.get("warnings"):
        items = "".join(f"<li>{e(w)}</li>" for w in info["warnings"])
        warning_html = f'<div class="bll-upload-confirm-warning"><b>Warning:</b> some fields were not mapped.<ul>{items}</ul></div>'
    st.markdown(
        f"""<style>
html body .st-key-season_inputs_scope .bll-upload-confirm {{
 border: 1px solid {color}; border-left: 4px solid {color}; border-radius: 8px;
 background: #FFF5F5; color: #1f1f1f; padding: 9px 12px; margin: 6px 0 0;
 font-size: .84rem; line-height: 1.4; overflow-wrap: anywhere;
}}
html body .st-key-season_inputs_scope .bll-upload-confirm * {{ line-height: 1.4; }}
html body .st-key-season_inputs_scope .bll-upload-confirm .bll-upload-confirm-title {{
 font-family: 'Oswald', 'Arial Narrow', sans-serif; font-size: 1.02rem; font-weight: 500;
 letter-spacing: .02em; color: #1f1f1f; margin: 0 0 4px;
}}
html body .st-key-season_inputs_scope .bll-upload-confirm div {{ margin: 0; }}
html body .st-key-season_inputs_scope .bll-upload-confirm .bll-upload-confirm-meta {{ color: #555; font-size: .78rem; margin-top: 2px; }}
html body .st-key-season_inputs_scope .bll-upload-confirm-warning {{
 border-top: 1px solid #E8B8BC; margin-top: 6px !important; padding-top: 5px; color: #7a4b00; font-size: .79rem;
}}
html body .st-key-season_inputs_scope .bll-upload-confirm-warning ul {{ margin: 0; padding-left: 18px; }}
html body .st-key-season_inputs_scope .bll-upload-confirm-warning li {{ margin: 0; padding: 0; }}
</style>
<div class="bll-upload-confirm" role="status">
<div class="bll-upload-confirm-title">✓ Config uploaded and applied</div>
<div><b>{e(info['filename'])}</b></div>
<div><b>{e(info['season_label'])}</b> · {e(info['divisions'])} divisions · {e(info['teams'])} teams · {e(info['soft_flex'])} Soft &amp; Flex rules on</div>
<div>Practice start <b>{e(info['practice_start'])}</b> · Games start <b>{e(info['games_start'])}</b> · Last game <b>{e(info['last_game'])}</b></div>
<div class="bll-upload-confirm-meta">Uploaded {e(info['uploaded_at'])}. Values are now shown in the fields below.</div>
{warning_html}
</div>""",
        unsafe_allow_html=True,
    )


def _render_load_season_config_panel() -> None:
    """Season configuration uploader (.xlsx or .csv) (lives on Season Inputs tab)."""
    from bll_scheduler.config import load_config_from_csv_bytes

    st.subheader("Load Season Config")
    st.markdown(
        "<div class='bll-sidebar-note'>Upload a Season Configuration workbook (.xlsx) or multi-section CSV (.csv). Uploading applies the file automatically.</div>",
        unsafe_allow_html=True,
    )
    uploaded = st.file_uploader(
        "Upload Season Config (.xlsx or .csv) (optional)",
        type=["xlsx", "csv"],
        key="season_inputs_xlsx_uploader",
        **_write_options(message="Read-only accounts cannot change the season configuration", help="Accepts exported generic workbooks, legacy BLL Season Configuration Templates (.xlsx), and multi-section .csv templates (including files edited and re-saved by Excel).", preserve_help=True),
    )
    if uploaded is not None and not _read_only():
        import hashlib
        # Distinguish a newly selected file from the same file still present on reruns,
        # including a replacement with the same name and size but different contents.
        digest = hashlib.sha256(uploaded.getvalue()).hexdigest()
        file_key = f"{uploaded.name}:{uploaded.size}:{getattr(uploaded, 'file_id', '')}:{digest}"
        if st.session_state.get("_last_upload_key") != file_key:
            try:
                from datetime import timezone
                from bll_scheduler.config_upload_report import enabled_soft_flex_count, upload_warnings

                if str(uploaded.name).lower().endswith(".csv"):
                    loaded = load_config_from_csv_bytes(uploaded.getvalue(), source_name=uploaded.name)
                else:
                    loaded = load_from_workbook(uploaded)
                loaded.validate_or_raise()
                try:
                    warnings = upload_warnings(uploaded.getvalue(), str(uploaded.name))
                except Exception:
                    logging.getLogger(__name__).exception("Could not check uploaded configuration for ignored fields")
                    warnings = ["Could not check the file for ignored or unmapped fields."]

                _activate_season_config(
                    loaded,
                    source=f"Uploaded: {uploaded.name}",
                    action="workbook_uploaded",
                    summary=f"Uploaded and applied workbook '{uploaded.name}' ({loaded.season_label}, {len(loaded.divisions)} divisions).",
                    extra_audit={"filename": uploaded.name, "season_label": loaded.season_label, "divisions": len(loaded.divisions)},
                )
                st.session_state["_last_upload_key"] = file_key
                st.session_state["schedule_df"] = None
                st.session_state["solve_result"] = None
                st.session_state["rainout_preview"] = None
                st.session_state["surgical_cands"] = None
                st.session_state.pop("capacity_report_manual", None)
                _reset_season_input_widgets()
                clear_action_confirmation("capacity_dashboard", "capacity_inputs", "apply_season_inputs", "autofit_calculate", "autofit_apply", "suggest_holidays", "coaches")
                st.session_state["_season_config_generation"] = int(
                    st.session_state.get("_season_config_generation", 0) or 0
                ) + 1
                st.session_state["_season_upload_confirmation"] = {
                    "filename": str(uploaded.name),
                    "season_label": loaded.season_label,
                    "divisions": len(loaded.divisions),
                    "teams": sum(len(d.teams) for d in loaded.divisions),
                    "practice_start": _upload_date(loaded.practice_start),
                    "games_start": _upload_date(loaded.games_start),
                    "last_game": _upload_date(loaded.last_game),
                    "soft_flex": enabled_soft_flex_count(loaded),
                    "uploaded_at": audit.format_central_prevailing_time(datetime.now(timezone.utc)),
                    "warnings": warnings,
                }
                st.session_state["_season_upload_toast"] = True
                st.rerun()
            except Exception as exc:
                st.error(f"Workbook load failed: {exc}")
    _render_upload_confirmation()


@st.cache_data(show_spinner=False)
def _logo_data_uri(path_string: str, modified_ns: int) -> str:
    """Serve a high-density logo without Streamlit's display-size downscaling."""
    import base64
    import io
    from PIL import Image

    path = Path(path_string)
    data = path.read_bytes()
    with Image.open(io.BytesIO(data)) as im:
        if max(im.size) > 512:
            im = im.convert("RGBA")
            im.thumbnail((512, 512), Image.Resampling.LANCZOS)
            buf = io.BytesIO()
            im.save(buf, format="PNG", optimize=True)
            data = buf.getvalue()
    return "data:image/png;base64," + base64.b64encode(data).decode("ascii")


def _image_bytes_data_uri(data: bytes, mime: Optional[str]) -> str:
    """Encode uploaded branding image bytes (downscaled to 512px) as a data URI."""
    import base64
    import io
    from PIL import Image

    out = bytes(data)
    out_mime = mime or "image/png"
    try:
        with Image.open(io.BytesIO(out)) as im:
            if max(im.size) > 512 or out_mime != "image/png":
                im = im.convert("RGBA")
                im.thumbnail((512, 512), Image.Resampling.LANCZOS)
                buf = io.BytesIO()
                im.save(buf, format="PNG", optimize=True)
                out = buf.getvalue()
                out_mime = "image/png"
    except Exception:
        pass
    return f"data:{out_mime};base64," + base64.b64encode(out).decode("ascii")


def _render_brand_image(path: Path, alt: str, position: str) -> None:
    import html

    src = _logo_data_uri(str(path), path.stat().st_mtime_ns)
    icon_class = "bll-app-icon" if path == REPO_ROOT / "static" / "bll-app-icon.png" else "bll-seal"
    _render_brand_src(src, icon_class, alt, position)


def _render_brand_src(src: str, icon_class: str, alt: str, position: str) -> None:
    import html

    st.markdown(
        f'<div class="bll-logo-row bll-logo-{position}">'
        f'<img class="{icon_class}" src="{src}" alt="{html.escape(alt, quote=True)}" /></div>',
        unsafe_allow_html=True,
    )


DEFAULT_LEAGUE_NAME = "Bellaire Little League"
DEFAULT_LEAGUE_LOGO = REPO_ROOT / "assets" / "bellaire_seal_logo.png"
DEFAULT_CORNER_ICON = REPO_ROOT / "static" / "bll-app-icon.png"


def _current_branding() -> Dict[str, Any]:
    """Persisted league branding, falling back to the loaded config's league name."""
    cfg = st.session_state.get("season_config")
    fallback = str(getattr(cfg, "league_name", "") or "") if cfg is not None else ""
    try:
        b = storage.get_league_branding(fallback_league_name=fallback)
    except Exception:
        b = {
            "league_name": fallback, "brand_color": storage.DEFAULT_BRAND_COLOR,
            "league_logo_mode": "default", "league_logo_bytes": None, "league_logo_mime": None,
            "corner_icon_mode": "default", "corner_icon_bytes": None, "corner_icon_mime": None,
            "baseline_league_name": "", "configured": False,
        }
    if not b.get("league_name"):
        b["league_name"] = fallback or DEFAULT_LEAGUE_NAME
    return b


def _branding_league_logo(b: Dict[str, Any]):
    """(data URI, alt) for the far-right login League Logo, or None when hidden."""
    mode = b.get("league_logo_mode", "default")
    if mode == "custom" and b.get("league_logo_bytes"):
        return _image_bytes_data_uri(b["league_logo_bytes"], b.get("league_logo_mime")), f"{b['league_name']} logo"
    if mode == "default" and DEFAULT_LEAGUE_LOGO.exists():
        return _logo_data_uri(str(DEFAULT_LEAGUE_LOGO), DEFAULT_LEAGUE_LOGO.stat().st_mtime_ns), "Bellaire Little League, Est. 1953"
    return None


def _branding_corner_icon(b: Dict[str, Any]):
    """(data URI, alt) for the upper-left corner icon, or None when no icon should render.

    Only the untouched default deployment shows the built-in calendar app icon; once branding
    clears Slot 2 nothing is rendered (never a fallback to the built-in icon).
    """
    mode = b.get("corner_icon_mode", "default")
    if mode == "custom" and b.get("corner_icon_bytes"):
        return _image_bytes_data_uri(b["corner_icon_bytes"], b.get("corner_icon_mime")), f"{b['league_name']} app icon"
    if mode == "default" and DEFAULT_CORNER_ICON.exists():
        return _logo_data_uri(str(DEFAULT_CORNER_ICON), DEFAULT_CORNER_ICON.stat().st_mtime_ns), "BLL Scheduler app icon"
    return None


def _sync_branding_league_name(new_name: str, previous_name: str) -> None:
    auth.require_edit_permission()
    try:
        storage.sync_branding_league_name(new_name, previous_league_name=previous_name, updated_by=_user_label(_current_user()))
    except Exception:
        logging.getLogger(__name__).exception("Could not sync league branding name")


def _render_sidebar() -> None:
    import html

    cfg: SeasonConfig = st.session_state["season_config"]
    branding = _current_branding()
    with st.sidebar:
        corner = _branding_corner_icon(branding)
        if corner is not None:
            _render_brand_src(corner[0], "bll-app-icon", corner[1], "center")

        st.markdown(
            f"<div class='bll-sidebar-brand-title'>{html.escape(str(branding['league_name']))}</div>",
            unsafe_allow_html=True,
        )
        src = html.escape(str(st.session_state.get("config_source", "Custom")))
        lbl = html.escape(str(cfg.season_label))
        st.markdown(
            f"<div class='bll-sidebar-note bll-sidebar-brand-sub'>Active Config: <b>{lbl}</b> ({src})</div>",
            unsafe_allow_html=True,
        )
        st.divider()
        _render_sidebar_ask_scheduler(cfg)
        st.divider()
        _render_sidebar_account()

def _render_run_summary(cfg: SeasonConfig, sched_df: pd.DataFrame, ver: Dict[str, Any]) -> None:
    """Highlight at the top of the Dashboard: a plain-English recap of the active schedule."""
    from bll_scheduler.narrative import build_run_narrative

    res = st.session_state.get("solve_result")
    attrs = dict(getattr(sched_df, "attrs", {}) or {})
    capacity = attrs.get("capacity_report")
    if capacity is None and res is not None:
        capacity = getattr(res, "capacity_report", None)
    if capacity is None:
        capacity = _capacity_for(cfg)
    runtime = attrs.get("total_solve_seconds")
    if runtime is None and res is not None:
        runtime = getattr(res, "solve_seconds", None)
    try:
        summary = build_run_narrative(
            sched_df,
            cfg,
            capacity_report=capacity,
            verification=ver,
            result=res,
            runtime_sec=runtime,
        )
    except Exception:
        # A summary problem should never prevent the rest of the Dashboard from loading.
        logging.getLogger(__name__).exception("Could not build schedule run summary")
        st.warning("The schedule run summary could not be created. The schedule details are still available below.")
        return

    hard = len(ver.get("hard_failures") or [])
    accent = "#D9534F" if hard else "#2E7D32"
    st.markdown(
        f"""
        <style>
        .st-key-schedule_run_summary {{
            border-left: 5px solid {accent};
            background: rgba(128, 128, 128, 0.08);
            border-radius: 10px;
            margin-bottom: 0.75rem;
        }}
        </style>
        """,
        unsafe_allow_html=True,
    )
    with st.container(border=True, key="schedule_run_summary"):
        st.markdown("### Schedule Run Summary")
        st.markdown(f"**{summary.headline}**")
        st.markdown("\n".join(f"- {b}" for b in summary.bullets))
        with st.expander("Copy or download this summary", expanded=False):
            st.code(summary.plain_text, language=None, wrap_lines=True)
            confirmed_download_button(st, 'dashboard_download_summary',
                "Download summary (.txt)",
                data=summary.plain_text,
                file_name="schedule_run_summary.txt",
                mime="text/plain",
                key="download_run_summary",
            )


def _fmt_local_time(value: Any) -> str:
    """Format an ISO timestamp (UTC) in Central Prevailing Time for display."""
    if not value:
        return ""
    return audit.format_central_prevailing_time(value, "short")


def _range_text(values: List[int]) -> str:
    if not values:
        return "—"
    lo, hi = min(values), max(values)
    return str(lo) if lo == hi else f"{lo}–{hi}"


def _scheduled_counts_by_division(cfg: SeasonConfig, sched_df: Optional[pd.DataFrame]) -> Dict[str, Dict[str, str]]:
    """Per-division per-team scheduled official games and in-season practices (range when teams differ)."""
    out: Dict[str, Dict[str, str]] = {}
    if sched_df is None or sched_df.empty:
        return out
    from bll_scheduler.validator import _active_events, _is_standing_game_series
    from bll_scheduler.config import parse_optional_date

    df = _active_events(sched_df).copy()
    if df.empty or "League" not in df.columns:
        return out
    df["_d"] = df["Date"].map(parse_optional_date)
    standing = _is_standing_game_series(df)
    for div in cfg.divisions:
        sub = df[df["League"] == div.code]
        try:
            po_end = cfg.get_division_dates(div)["practice_only_end"]
        except Exception:
            po_end = None
        games = {t: 0 for t in div.teams}
        pracs = {t: 0 for t in div.teams}
        g_sub = sub[standing.loc[sub.index]] if not sub.empty else sub
        for _, r in g_sub.iterrows():
            for t in (r["Home"], r["Away"]):
                if t in games:
                    games[t] += 1
        p_sub = sub[sub["Type"] == "Practice"]
        for _, r in p_sub.iterrows():
            if po_end is not None and r["_d"] is not None and r["_d"] <= po_end:
                continue
            for t in (r["Home"], r["Away"]):
                if t in pracs:
                    pracs[t] += 1
        out[div.code] = {
            "games": _range_text(list(games.values())),
            "practices": _range_text(list(pracs.values())),
        }
    return out


def _current_run_summary_text(cfg: SeasonConfig) -> Optional[str]:
    sched_df = st.session_state.get("schedule_df")
    if sched_df is None or sched_df.empty:
        return None
    try:
        from bll_scheduler.narrative import build_run_narrative

        res = st.session_state.get("solve_result")
        attrs = dict(getattr(sched_df, "attrs", {}) or {})
        capacity = attrs.get("capacity_report")
        if capacity is None and res is not None:
            capacity = getattr(res, "capacity_report", None)
        runtime = attrs.get("total_solve_seconds")
        if runtime is None and res is not None:
            runtime = getattr(res, "solve_seconds", None)
        ver = verify_schedule_independent(sched_df, cfg)
        return build_run_narrative(
            sched_df, cfg, capacity_report=capacity, verification=ver, result=res, runtime_sec=runtime
        ).plain_text
    except Exception:
        logging.getLogger(__name__).exception("Could not build run summary for Ask the Scheduler")
        return None


def _current_capacity_report(cfg: SeasonConfig):
    manual = st.session_state.get("capacity_report_manual")
    if manual is not None:
        return manual
    res = st.session_state.get("solve_result")
    if res is not None and getattr(res, "capacity_report", None) is not None:
        return res.capacity_report
    # A loaded schedule stores the capacity report as a dict; recompute the counting-only check instead.
    return _capacity_for(cfg)


def _render_sidebar_ask_scheduler(cfg: SeasonConfig) -> None:
    try:
        entries = audit.load_audit_entries(_active_season_id(), newest_first=True)
    except Exception:
        entries = []
    ui_tabs.render_assistant_tab(
        cfg,
        st.session_state.get("schedule_df"),
        run_summary=_current_run_summary_text(cfg),
        capacity_report=_current_capacity_report(cfg),
        audit_entries=entries,
        compact=True,
    )


def _remote_engine_info() -> Dict[str, Any]:
    try:
        from bll_scheduler import remote_solver

        return remote_solver.is_remote_solver_configured()
    except Exception:
        return {"configured": False, "reason": ""}


def _store_solved_result(cfg_now: SeasonConfig, res: Any, engine: str) -> None:
    from datetime import datetime, timezone

    st.session_state["solve_result"] = res
    st.session_state["schedule_df"] = res.schedule_df
    st.session_state["rainout_preview"] = None
    st.session_state["last_solve_info"] = {
        "season_label": cfg_now.season_label,
        "solved_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "solve_seconds": float(res.solve_seconds),
        "engine": engine,
    }
    st.session_state.pop("capacity_report_manual", None)
    _log_audit(
        "schedule_generated",
        f"Generated schedule for {cfg_now.season_label} in {res.solve_seconds:.1f}s ({len(res.schedule_df)} rows) on the {engine}.",
        {"solve_seconds": round(res.solve_seconds, 2), "rows": len(res.schedule_df), "engine": engine},
    )
    st.session_state["_solve_flash"] = f"Solved in {res.solve_seconds:.1f}s!"
    label = "Cloud solve complete" if engine == "Cloud Engine" else "Generate Schedule complete"
    confirm_action(
        "generate_schedule", label,
        f"{cfg_now.season_label} · {len(res.schedule_df)} scheduled events · {res.solve_seconds:.1f}s · {engine}",
    )


def _run_remote_generate_schedule(polish_sec: float) -> None:
    """Send the solve to the cloud engine, wait for it, and load the result."""
    if _read_only():
        st.error(auth.READ_ONLY_MESSAGE)
        return
    import time

    from bll_scheduler import remote_solver

    clear_action_confirmation("cloud_solve_start")
    cfg_now: SeasonConfig = st.session_state["season_config"]
    from bll_scheduler.config import max_touches_errors, migrate_weekly_touches
    migrate_weekly_touches(cfg_now)
    errs = cfg_now.validate() + max_touches_errors(cfg_now)
    if errs:
        st.error("Fix config errors in Season Inputs first:\n- " + "\n- ".join(errs))
        confirm_action("generate_schedule", "Generate Schedule", "Fix config errors in Season Inputs first.", level="error")
        return

    max_wait_sec = float(os.environ.get("BLL_REMOTE_SOLVE_TIMEOUT_SEC", "1800") or 1800)
    with st.status("Submitting job\u2026", expanded=True) as status:
        try:
            status.write("Submitting job\u2026")
            sub = remote_solver.submit_remote_solve(
                cfg_now,
                stage_time_limit_sec=120.0,
                polish_time_limit_sec=float(polish_sec),
                submitted_by=_user_label(_current_user()),
            )
            st.session_state["remote_pending_job"] = sub
            confirm_action("cloud_solve_start", "Cloud solve started", str(cfg_now.season_label), prefix="Started", immediate=True)
            status.update(label="Solving schedule on cloud engine\u2026")
            status.write("Solving schedule on cloud engine\u2026 This usually takes a few minutes.")
            run_id = sub.get("run_id")
            started = time.time()
            final: Dict[str, Any] = {}
            while True:
                if not run_id:
                    found = remote_solver.find_workflow_run(sub["job_id"], sub.get("dispatched_at"))
                    if found:
                        run_id = found["run_id"]
                if run_id:
                    final = remote_solver.get_workflow_run_status(run_id)
                    if final.get("status") == "completed":
                        break
                if time.time() - started > max_wait_sec:
                    status.update(label="The cloud solve is taking longer than expected.", state="error")
                    st.warning(
                        "The solve is still running. Use **Load Recent Cloud Solve** in Solve Details "
                        "to load it once it finishes."
                    )
                    confirm_action("generate_schedule", "Cloud solve", "Still running; load it later from Load Recent Cloud Solve.", level="warning")
                    return
                time.sleep(5)

            status.update(label="Loading results\u2026")
            status.write("Loading results\u2026")
            try:
                loaded = remote_solver.download_remote_solve_result(run_id, sub["job_id"], cfg_now)
            except Exception as exc:
                status.update(label="Cloud solve did not finish successfully.", state="error")
                st.error(f"Cloud solve did not finish successfully: {exc}")
                confirm_action("generate_schedule", "Cloud solve failed", str(exc), level="error")
                return
            res = loaded["solve_result"]
            _store_solved_result(cfg_now, res, "Cloud Engine")
            st.session_state.pop("remote_pending_job", None)
            status.update(label="Schedule loaded.", state="complete", expanded=False)
        except Exception as exc:
            status.update(label="Cloud solve failed.", state="error")
            st.error(f"Cloud solve failed: {exc}")
            confirm_action("generate_schedule", "Cloud solve failed", str(exc), level="error")
            return
    st.rerun()


def _render_recent_cloud_solves() -> None:
    from bll_scheduler import remote_solver

    if st.button("Load Recent Cloud Solve", key="recent_cloud_btn", width="stretch"):
        st.session_state["show_recent_cloud"] = not st.session_state.get("show_recent_cloud", False)
    if not st.session_state.get("show_recent_cloud"):
        return
    try:
        runs = remote_solver.list_recent_remote_runs(limit=5)
    except Exception as exc:
        st.caption(f"Could not list recent cloud solves: {exc}")
        return
    if not runs:
        st.caption("No recent cloud solves found.")
        return
    for run in runs:
        when = audit.format_central_prevailing_time(run.get("created_at", ""), "short")
        state = run.get("conclusion") or run.get("status") or ""
        label = (run.get("job_id") or "")[-8:]
        c1, c2 = st.columns([2.2, 1])
        c1.caption(f"{when} \u00b7 {state} \u00b7 {label}")
        if run.get("status") == "completed" and run.get("conclusion") == "success":
            if c2.button("Load", key=f"load_cloud_{run['run_id']}"):
                try:
                    loaded = remote_solver.download_remote_solve_result(run["run_id"], run["job_id"])
                    snap = loaded.get("config")
                    if snap is not None:
                        st.session_state["season_config"] = snap
                        st.session_state["config_source"] = f"Cloud solve ({snap.season_label})"
                    cfg_loaded = st.session_state["season_config"]
                    _store_solved_result(cfg_loaded, loaded["solve_result"], "Cloud Engine")
                    st.session_state["show_recent_cloud"] = False
                    st.rerun()
                except Exception as exc:
                    st.error(f"Could not load that cloud solve: {exc}")


def _run_generate_schedule(polish_sec: float) -> None:
    if _read_only():
        st.error(auth.READ_ONLY_MESSAGE)
        return
    clear_action_confirmation("cloud_solve_start")
    cfg_now: SeasonConfig = st.session_state["season_config"]
    from bll_scheduler.config import max_touches_errors, migrate_weekly_touches
    migrate_weekly_touches(cfg_now)
    errs = cfg_now.validate() + max_touches_errors(cfg_now)
    if errs:
        st.error("Fix config errors in Season Inputs first:\n- " + "\n- ".join(errs))
        confirm_action("generate_schedule", "Generate Schedule", "Fix config errors in Season Inputs first.", level="error")
        return
    with st.spinner("Running CP-SAT scheduling engine (Stages 1-4)..."):
        try:
            from datetime import datetime, timezone

            res = generate_schedule(
                cfg_now,
                stage_time_limit_sec=120.0,
                polish_time_limit_sec=float(polish_sec),
            )
            _store_solved_result(cfg_now, res, "Local Server")
            st.rerun()
        except Exception as exc:
            st.error(f"Solver error: {exc}")
            confirm_action("generate_schedule", "Generate Schedule failed", str(exc), level="error")


def _saved_season_meta(season_id: Optional[str]) -> Dict[str, Any]:
    if not season_id:
        return {}
    try:
        for m in storage.list_saved_seasons():
            if m.get("season_id") == season_id:
                return m
    except Exception:
        pass
    return {}


def _status_cards_content(cfg: SeasonConfig, ver: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    import html

    sched_df = st.session_state.get("schedule_df")
    has_schedule = sched_df is not None and not sched_df.empty
    if has_schedule:
        info = st.session_state.get("last_solve_info") or {}
        loaded = st.session_state.get("loaded_shared_season")
        attrs = getattr(sched_df, "attrs", {}) or {}
        runtime = info.get("solve_seconds")
        if runtime is None:
            res = st.session_state.get("solve_result")
            runtime = getattr(res, "solve_seconds", None) if res is not None else attrs.get("total_solve_seconds")
        when = info.get("solved_at")
        source = ""
        if not when and loaded:
            meta = _saved_season_meta(loaded)
            when = meta.get("saved_at")
            source = f"loaded '{loaded}'"
        bits = []
        if when:
            bits.append(("solved " if not source else "saved ") + _fmt_local_time(when))
        if source:
            bits.append(source)
        if runtime is not None:
            try:
                bits.append(f"{float(runtime):.1f}s")
            except Exception:
                pass
        hard = len((ver or {}).get("hard_failures") or [])
        bits.append("0 hard-rule violations" if hard == 0 else f"{hard} violation(s)")
        last_main = html.escape(str(info.get("season_label") or cfg.season_label))
        last_sub = html.escape(" · ".join(bits))
        compact_last = []
        if runtime is not None:
            try:
                compact_last.append(f"{float(runtime):.1f}s")
            except Exception:
                pass
        compact_last.append(bits[-1])
        if hard == 0 and compact_last and len(compact_last) > 1:
            compact_last[-1] = "0 violations"
        last_compact = html.escape(" · ".join(compact_last))
    else:
        last_main = "Not solved yet"
        last_sub = "Click <b>Generate Schedule</b>"
        last_compact = last_sub

    try:
        active = storage.get_active_season_id()
    except Exception:
        active = None
    official_action = None
    if active:
        meta = _saved_season_meta(active)
        official_compact_loaded = st.session_state.get("loaded_shared_season") == active
        official_main = html.escape(str(meta.get("season_label") or active))
        bits = [f"saved as '{active}'", f"v{meta.get('version', 1)}"]
        if meta.get("saved_by"):
            bits.append(f"by {meta.get('saved_by')}")
        if meta.get("saved_at"):
            bits.append(_fmt_local_time(meta.get("saved_at")))
        official_sub = html.escape(" · ".join(bits))
        url = ""
        for key in ("master_schedule_url", "official_schedule_url", "drive_url", "schedule_url"):
            if meta.get(key):
                url = str(meta[key])
                break
        if not url:
            import re as _re
            m = _re.search(r"https?://\S+", str(meta.get("note") or ""))
            if m:
                url = m.group(0)
        if url:
            official_sub += f' · <a href="{html.escape(url)}" target="_blank">Master link</a>'
        if st.session_state.get("loaded_shared_season") == active:
            official_sub += " · loaded"
        else:
            official_action = active
    else:
        official_main = "None marked Active"
        official_sub = "Set Active in <b>Schedule Builder</b>"

    if active:
        official_compact = html.escape(
            f"Version {meta.get('version', 1)} · " + ("Loaded" if official_compact_loaded else "Not loaded")
        )
        if url:
            official_compact = html.escape(
                f"v{meta.get('version', 1)} · " + ("Loaded" if official_compact_loaded else "Not loaded")
            ) + f' · <a href="{html.escape(url)}" target="_blank">Master link</a>'
    else:
        official_compact = official_sub

    return {
        "last_main": last_main,
        "last_sub": last_sub,
        "last_compact": last_compact,
        "official_compact": official_compact,
        "official_main": official_main,
        "official_sub": official_sub,
        "official_action": official_action,
    }


def _render_dashboard_actions(cfg: SeasonConfig, ver: Optional[Dict[str, Any]] = None) -> None:
    """Single compact top row: Prevailing Official, Last Solved, Run Capacity Check, Generate Schedule, Solve Details;
    followed by a compact scrollable Capacity & Run Notes box."""
    import html
    import re

    status = _status_cards_content(cfg, ver)

    def _card(label: str, main: str, sub: str, compact: str) -> str:
        def plain(value: str) -> str:
            return html.unescape(re.sub(r"<[^>]+>", "", value))

        tooltip = html.escape(f"{label}: {plain(main)} — {plain(sub)}", quote=True)
        link = ""
        sub = compact
        match = re.search(r" · (<a [^>]*>Master link</a>)", sub)
        if match:
            link = match.group(1)
            sub = sub[:match.start()] + sub[match.end():]
        link_html = f'<span class="status-master-link">· {link}</span>' if link else ""
        return (
            f'<div class="status-card-compact" title="{tooltip}">'
            f'<div class="status-label">{label}</div>'
            f'<div class="status-main">{main}</div>'
            f'<div class="status-sub"><span class="status-sub-text">{sub}</span>{link_html}</div></div>'
        )

    with st.container(key="dash_top_row"):
        c_off, c_last, c_cap, c_gen, c_opt = st.columns(5, vertical_alignment="center", gap=None)
        c_off.markdown(_card("Prevailing Official Schedule", status["official_main"], status["official_sub"], status["official_compact"]), unsafe_allow_html=True)
        c_last.markdown(_card("Last Solved Schedule", status["last_main"], status["last_sub"], status["last_compact"]), unsafe_allow_html=True)
        run_cap = c_cap.button("Run Capacity Check", key="dash_capacity_btn", width="stretch", **_write_options(message=auth.READ_ONLY_MESSAGE))
        gen = c_gen.button("Generate Schedule", type="secondary", key="dash_generate_btn", width="stretch", **_write_options(message=auth.READ_ONLY_MESSAGE))
        remote_info = _remote_engine_info()
        remote_ready = bool(remote_info.get("configured"))
        with c_opt.popover("Solve Details", width="stretch"):
            polish_sec = st.slider(
                "Fairness Tuning Time (sec)",
                min_value=5,
                max_value=60,
                value=int(st.session_state.get("polish_seconds", 20)),
                step=5,
                key="polish_seconds",
                help="Core Stages 1-3 prove exact optima automatically; Stage 4 polishes H/A and early/late balance.",
                disabled=_read_only(),
            )
            run_locally = False
            if remote_ready:
                run_locally = st.checkbox(
                    "Run locally on web server",
                    value=bool(st.session_state.get("solve_run_locally", False)),
                    key="solve_run_locally",
                    help="By default, Generate Schedule uses the cloud engine. Check this to solve on this web server instead.",
                    disabled=_read_only(),
                )
                st.caption("Active engine: **Local Server**" if run_locally else "Active engine: **Cloud Engine**")
                _render_recent_cloud_solves()
            else:
                st.caption("Active engine: **Local Server**")
            render_action_confirmation("cloud_solve_start", "generate_schedule", "dashboard_load_official", "dashboard_download_summary")

        if status["official_action"]:
            if st.button(f"Load Prevailing Official Schedule ({status['official_action']})", key="dash_load_official_btn"):
                try:
                    state = _apply_shared_season(status["official_action"])
                    confirm_action("dashboard_load_official", "Official schedule loaded", str(state["config"].season_label))
                    st.rerun()
                except Exception as exc:
                    st.error(f"Load failed: {exc}")

    if run_cap and not _read_only():
        st.session_state["capacity_report_manual"] = _run_confirmed_capacity_check(cfg, "dashboard")
    if gen and not _read_only():
        polish_now = float(st.session_state.get("polish_seconds", polish_sec))
        if remote_ready and not run_locally:
            _run_remote_generate_schedule(polish_now)
        else:
            _run_generate_schedule(polish_now)

    report = _current_capacity_report(cfg)
    manual = st.session_state.get("capacity_report_manual")
    with st.container(border=True, key="capacity_plain_english"):
        st.markdown("**Capacity & Run Notes**")
        if report is None:
            st.markdown("The capacity check could not be calculated for the current inputs.")
        else:
            st.markdown(report.summary_line())
            flagged = [f for f in report.findings if f.severity in ("Impossible", "Tight")]
            if flagged:
                order = {"Impossible": 0, "Tight": 1}
                lines = []
                for f in sorted(flagged, key=lambda f: order.get(f.severity, 2)):
                    lines.append(f"- **{f.severity}:** {f.message}" + (f" *Suggested fix:* {f.suggestion}" if f.suggestion else ""))
                st.markdown("\n".join(lines))
        if manual is None:
            st.caption("Click **Run Capacity Check** to list every item, including the OK checks.")
    if manual is not None:
        _render_capacity_panel(manual, show_ok=True, confirmation_key="capacity_dashboard")

def _render_divisions_overview(cfg: SeasonConfig, sched_df: Optional[pd.DataFrame]) -> None:
    solved = _scheduled_counts_by_division(cfg, sched_df)
    rows = []
    for d in cfg.divisions:
        got = solved.get(d.code, {})
        rows.append({
            "Code": d.code,
            "Division": d.name,
            "Teams": len(d.teams),
            "Target Games": d.target_games,
            "Scheduled Games": got.get("games", "—"),
            "Target In-Season Practices": d.target_inseason_practices,
            "Scheduled In-Season Practices": got.get("practices", "—"),
            "Allowed Days": format_weekdays_list(d.allowed_weekdays),
            "Primary Game Fields": ", ".join(d.game_fields),
        })
    st.subheader("Configured Divisions Overview")
    st.caption("Scheduled columns show the solved per-team count (a range when teams differ); — means not solved yet.")
    st.dataframe(
        pd.DataFrame(rows),
        hide_index=True,
        width="content",
        column_config={
            "Code": st.column_config.TextColumn(width=70),
            "Division": st.column_config.TextColumn(width=150),
            "Teams": st.column_config.NumberColumn(width=65),
            "Target Games": st.column_config.NumberColumn(width=105),
            "Scheduled Games": st.column_config.TextColumn(width=130),
            "Target In-Season Practices": st.column_config.NumberColumn(width=190, help="Target in-season practices per team"),
            "Scheduled In-Season Practices": st.column_config.TextColumn(width=210),
            "Allowed Days": st.column_config.TextColumn(width=150),
            "Primary Game Fields": st.column_config.TextColumn(width=190),
        },
    )


def _render_dashboard_tab() -> None:
    cfg: SeasonConfig = st.session_state["season_config"]
    sched_df: pd.DataFrame | None = st.session_state.get("schedule_df")

    has_schedule = sched_df is not None and not sched_df.empty
    ver = None
    if has_schedule:
        ver = verify_schedule_independent(sched_df, cfg)

    _render_dashboard_actions(cfg, ver)
    flash = st.session_state.pop("_solve_flash", None)
    if flash:
        st.success(flash)

    if has_schedule:
        _render_run_summary(cfg, sched_df, ver)

    _render_divisions_overview(cfg, sched_df if has_schedule else None)

    if not has_schedule:
        st.info(
            "No schedule generated yet. Review or edit parameters in **Season Inputs**, "
            "or click **Generate Schedule** above."
        )
        return

    if ver is None:
        ver = verify_schedule_independent(sched_df, cfg)
    rules_df = build_rules_report(sched_df, cfg)
    attrs = getattr(sched_df, "attrs", {}) or {}
    flex_used = attrs.get("flex_rules_activated") or []

    total_teams = sum(len(d.teams) for d in cfg.divisions)
    k1, k2, k3, k4, k5, k6 = st.columns(6)
    k1.metric("Teams", total_teams)
    k2.metric("Games", ver["total_games"])
    k3.metric("Practices", ver["total_practices"])
    k4.metric("Open Slots", ver["total_open_slots"])
    k5.metric("Hard-Rule Failures", len(ver["hard_failures"]))
    k6.metric("Flex Levers Used", len(flex_used))

    if ver["hard_failures"]:
        st.error("Hard-rule failures detected:\n- " + "\n- ".join(ver["hard_failures"][:10]))
    else:
        st.success("All hard scheduling rules passed independently (0 violations).")

    if flex_used:
        st.warning(
            "**Ordered Flex Levers Activated** (unlocked only where strict rules could not reach targets): "
            + ", ".join(f"**{x}**" for x in flex_used)
        )

    col_left, col_right = st.columns([3, 2])
    with col_left:
        st.subheader("Division Game & Practice Parity")
        parity_df = pd.DataFrame(ver["division_summary"])
        st.dataframe(parity_df, width="stretch", hide_index=True)

    with col_right:
        st.subheader("Field Utilization")
        active = sched_df[sched_df["Type"].isin(["Game", "Practice", "Scrimmage", "Exhibition"])]
        if not active.empty:
            fu = active.groupby(["Field", "Type"]).size().unstack(fill_value=0)
            st.bar_chart(fu)

    cur_gl = guidelines.get_current_guidelines()
    _solved_cap = getattr(st.session_state.get("solve_result"), "capacity_report", None)
    if _solved_cap is not None and st.session_state.get("capacity_report_manual") is None:
        _render_capacity_panel(_solved_cap)

    st.subheader("Full Rules Compliance Report")
    st.caption(f"Evaluated against Master Guidelines **{cur_gl['version_label']}** — [Open in Google Drive]({cur_gl['drive_doc_url']})")
    st.dataframe(rules_df, width="stretch", hide_index=True)



_SI_DIV_OPTIONAL = (
    "Overflow Game Fields", "Overflow Practice Fields", "Early Times", "Late Times", "Solo Practices",
)
_SI_FIELD_OPTIONAL = ("Prefer Solo Practices", "Notes")


def _season_input_editor(df, *, optional_columns=(), column_config=None, **kwargs):
    """Label optional editable columns without changing the underlying data or saved configuration."""
    config = dict(column_config or {})
    for col in df.columns:
        if col in optional_columns:
            current = config.get(col)
            entry = dict(current) if isinstance(current, dict) else dict(st.column_config.Column())
            label = entry.get("label") or str(col)
            if "(optional)" not in label.lower():
                entry["label"] = f"{label} (optional)"
            if entry.get("width") is None:
                entry["width"] = max(150, min(320, len(entry["label"]) * 8 + 45))
            config[col] = entry
    if _read_only():
        kwargs = {**kwargs, "disabled": True, "num_rows": "fixed"}
    return st.data_editor(df, column_config=config, **kwargs)


def _si_key(key: str) -> str:
    """Give Season Inputs fields a new identity whenever an uploaded config replaces the old one.

    Streamlit and the browser retain values for a keyed widget even when its default
    changes. A new key creates a fresh widget initialized from the active configuration.
    The upload control itself is not versioned, so it keeps the uploaded file.
    """
    generation = int(st.session_state.get("_season_config_generation", 0) or 0)
    return f"{key}__cfg{generation}" if generation else key


def _season_inputs_scope(fn):
    from functools import wraps

    @wraps(fn)
    def wrapped():
        with st.container(key="season_inputs_scope"):
            result = fn()
            flush_action_toasts()
            return result
    return wrapped


@_season_inputs_scope
def _render_season_inputs_tab() -> None:
    cfg: SeasonConfig = st.session_state["season_config"]
    if _read_only():
        st.info("Read-only access: viewing active configuration")
    with st.container(key="season_inputs_top_cards"):
        c_tpl, c_upl = st.columns(2, gap="small")
        with c_tpl:
            with st.container(border=True, key="season_template_download_card"):
                _render_download_template_panel()
        with c_upl:
            with st.container(border=True, key="season_config_load_card"):
                _render_load_season_config_panel()

    hdr_l, hdr_r = st.columns([3.5, 1.1], vertical_alignment="center")
    hdr_l.subheader("Season Inputs — Direct Configuration Editor")
    hdr_l.markdown(
        '<div class="bll-si-legend" aria-label="Season input color legend">'
        '<span class="bll-si-legend-item"><span class="bll-si-swatch required"></span>Required input</span>'
        '<span class="bll-si-legend-item"><span class="bll-si-swatch optional"></span>Optional input (optional)</span>'
        '</div>',
        unsafe_allow_html=True,
    )
    hdr_l.caption(
        "Edit any season parameter directly here, apply it to the live solver, "
        "and optionally download the updated configuration as a reusable Excel workbook (.xlsx)."
    )
    if (hdr_r.button("Run Capacity Check", key="inputs_capacity_btn", width="stretch", **_write_options(message="Read-only accounts cannot change the season configuration")) and not _read_only()):
        st.session_state["capacity_report_inputs"] = _run_confirmed_capacity_check(cfg, "inputs")
    if st.session_state.get("capacity_report_inputs") is not None:
        _render_capacity_panel(st.session_state["capacity_report_inputs"], show_ok=True, confirmation_key="capacity_inputs")
    else:
        render_action_confirmation("capacity_inputs", show_title=False)

    with st.expander("1. Season Name & Dates", expanded=True):
        c1, c2 = st.columns([1, 1])
        _branding_name = _current_branding()["league_name"]
        league_name = c1.text_input("League Name", value=_branding_name or cfg.league_name, key=_si_key("si_league_name"), disabled=_read_only())
        season_label = c2.text_input("Season Label", value=cfg.season_label, key=_si_key("si_season_label"), disabled=_read_only())
        primary_color = cfg.primary_color

        d1, d2, d3, d4, d5 = st.columns([1, 1, 1, 1.35, 1.45], vertical_alignment="bottom")
        practice_start = d1.date_input("Practice Start", value=cfg.practice_start, key=_si_key("si_practice_start"), disabled=_read_only())
        practice_only_end = d2.date_input("Practice-Only End", value=cfg.practice_only_end, key=_si_key("si_practice_only_end"), disabled=_read_only())
        games_start = d3.date_input("Games Start", value=cfg.games_start, key=_si_key("si_games_start"), disabled=_read_only())
        last_game = d4.date_input("Last Regular Season Game", value=cfg.last_game, key=_si_key("si_last_game"), disabled=_read_only())
        last_practice = d5.date_input("Last Regular Season Practice", value=cfg.last_practice, key=_si_key("si_last_practice"), disabled=_read_only())

        sb_start, sb_end = None, None

    _render_autofit_panel(cfg)

    with st.expander("2. Divisions, Targets, Allowed Days, Fields & Time Windows", expanded=True):
        div_rows = []
        for d in cfg.divisions:
            div_rows.append({
                "Code": d.code,
                "Name": d.name,
                "Target Games": d.target_games,
                "Target In-Season Practices": d.target_inseason_practices,
                "Allowed Days": format_weekdays_list(d.allowed_weekdays),
                "Game Fields": ", ".join(d.game_fields),
                "Overflow Game Fields": ", ".join(d.overflow_game_fields),
                "Practice Fields": ", ".join(d.practice_fields),
                "Overflow Practice Fields": ", ".join(d.overflow_practice_fields),
                "Weekday Game Times": ", ".join(d.weekday_game_times),
                "Weekend Game Times": ", ".join(d.weekend_game_times),
                "Game Dur (min)": d.game_duration_min,
                "Practice Dur (min)": d.practice_duration_min,
                "Early Times": ", ".join(d.early_times),
                "Late Times": ", ".join(d.late_times),
                "Solo Practices": d.allow_solo_practices,
                "Max Consec Practices": d.max_consecutive_practices,
            })
        from bll_scheduler.config import max_touches_errors, parse_max_touches, valid_max_touches
        touch_container = st.container()
        div_df_ui = pd.DataFrame(div_rows)
        edited_divs_df = _season_input_editor(
            div_df_ui,
            num_rows="dynamic",
            width="stretch",
            key=_si_key("season_inputs_divs_editor"),
         optional_columns=_SI_DIV_OPTIONAL )
        touch_inputs = {}
        touch_prev = cfg.division_map()
        touch_codes = []
        for _, touch_row in edited_divs_df.iterrows():
            touch_code = str(touch_row.get("Code", "") or "").strip()
            if touch_code and touch_code.lower() != "nan" and touch_code not in touch_codes:
                touch_codes.append(touch_code)
        with touch_container:
            st.caption(
                '**Max touches per week?** is required for every division: enter a whole number from 1 to 7. '
                "A touch is a game or a practice; the limit applies to each team in a Monday–Sunday week."
            )
            for start in range(0, len(touch_codes), 6):
                touch_cols = st.columns(6)
                for col_ui, touch_code in zip(touch_cols, touch_codes[start:start + 6]):
                    old_div = touch_prev.get(touch_code)
                    initial = old_div.max_touches_per_week if old_div is not None else None
                    with col_ui:
                        st.markdown(f"**{touch_code}**")
                        touch_inputs[touch_code] = st.number_input(
                            "Max touches per week?",
                            min_value=1, max_value=7, step=1,
                            value=int(initial) if valid_max_touches(initial) else None,
                            key=_si_key(f"si_required_max_touches_{touch_code}_{initial}"),
                            disabled=_read_only(),
                        )
            _touch_ui_errors = max_touches_errors(cfg)
            if _touch_ui_errors:
                st.warning("\n\n".join(_touch_ui_errors))

    # ── Lower Season Inputs: compact 1/3-width (3-column) side-by-side grid ──
    row_a_left, row_a_right = st.columns([1, 2], gap="small")

    with row_a_left:
        with st.expander("3. Team Rosters", expanded=True):
            roster_rows = []
            for d in cfg.divisions:
                for t in d.teams:
                    roster_rows.append({"Division": d.code, "Team Name": t})
            edited_teams_df = _season_input_editor(
                pd.DataFrame(roster_rows),
                num_rows="dynamic",
                width="stretch",
                height=265,
                key=_si_key("season_inputs_teams_editor"),
                optional_columns=(),
            )

    with row_a_right:
        with st.expander("4. Holidays & Blackout Dates (optional)", expanded=True):
            hol_hdr_l, hol_hdr_r = st.columns([2.2, 1.3], vertical_alignment="center")
            hol_hdr_l.caption(
                "Toggle any school break, Jewish holiday, civic holiday, or custom blackout on/off without deleting it."
            )
            current_holidays = cfg.effective_holidays()
            if (hol_hdr_r.button(
                "Suggest Holidays for Season",
                type="primary",
                key="suggest_holidays_btn",
                width="stretch",
                **_write_options(message="Read-only accounts cannot change the season configuration"),
            ) and not _read_only()):
                win_start = min(practice_start, games_start)
                win_end = max(last_game, last_practice)
                suggested = suggest_holidays_for_season(win_start, win_end, existing=current_holidays)
                if suggested:
                    merged_hols = list(current_holidays) + list(suggested)
                    merged_hols.sort(key=lambda h: (h.start_date, h.end_date or h.start_date, h.name.lower()))
                    new_cfg = SeasonConfig.from_dict({
                        **cfg.to_dict(),
                        "spring_break_start": None,
                        "spring_break_end": None,
                        "holidays": [h.to_dict() for h in merged_hols],
                        "blackouts": [b.to_dict() for b in expand_holidays_to_blackout_rules(merged_hols)],
                    })
                    cfg_diff = audit.diff_configs(cfg, new_cfg)
                    st.session_state["season_config"] = new_cfg
                    _log_audit(
                        "config_updated",
                        f"Added {len(suggested)} suggested seasonal holiday(s) for {cfg.season_label}.",
                        cfg_diff,
                    )
                    confirm_action("suggest_holidays", "Suggest Holidays complete", f"Added {len(suggested)} holiday(s) for {cfg.season_label}.")
                    st.rerun()
                else:
                    st.info("All standard seasonal holidays for this date window are already listed.")
                    confirm_action("suggest_holidays", "Suggest Holidays complete", "No new holidays to add.")

            render_action_confirmation("suggest_holidays")
            hol_rows = [
                {
                    "Active": bool(h.active),
                    "Holiday / Event": h.name,
                    "Category": h.category,
                    "Start Date": h.start_date,
                    "End Date": h.end_date or h.start_date,
                    "Scope": h.scope,
                    "Divisions": ", ".join(h.leagues) if h.leagues else "All",
                }
                for h in current_holidays
            ]
            hol_cols = ["Active", "Holiday / Event", "Category", "Start Date", "End Date", "Scope", "Divisions"]
            hol_df = pd.DataFrame(hol_rows, columns=hol_cols) if hol_rows else pd.DataFrame(columns=hol_cols)
            edited_hol_df = _season_input_editor(
                hol_df,
                num_rows="dynamic",
                width="stretch",
                height=225,
                column_config={
                    "Active": st.column_config.CheckboxColumn("Active", default=True, width="small"),
                    "Holiday / Event": st.column_config.TextColumn("Holiday / Event", width="medium"),
                    "Category": st.column_config.SelectboxColumn("Category", options=list(HOLIDAY_CATEGORIES), default="League / Custom"),
                    "Start Date": st.column_config.DateColumn("Start Date"),
                    "End Date": st.column_config.DateColumn("End Date"),
                    "Scope": st.column_config.SelectboxColumn("Scope", options=list(HOLIDAY_SCOPES), default="All Events"),
                    "Divisions": st.column_config.TextColumn("Divisions", default="All", width="small"),
                },
                key=_si_key("season_inputs_holidays_editor"),
                optional_columns=hol_cols,
            )

    row_b_c1, row_b_c2, row_b_c3 = st.columns(3, gap="small")

    with row_b_c1:
        with st.expander("5. Ordered Flex Rules (optional)", expanded=True):
            f_enabled = st.checkbox("Enable Ordered Flex Rules (optional)", value=cfg.flex.enabled, key=_si_key("si_optional_enable_ordered_flex_rules"), disabled=_read_only())
            f_ov_g = st.checkbox("1. Overflow Game Fields (optional)", value=cfg.flex.allow_overflow_game_fields, disabled=(not f_enabled) or _read_only(), key=_si_key("si_optional_1_overflow_game_fields"))
            f_align = st.checkbox("2. Practice Window Alignment (optional)", value=cfg.flex.allow_practice_window_alignment, disabled=(not f_enabled) or _read_only(), key=_si_key("si_optional_2_practice_window_alignment"))
            f_solo = st.checkbox("3. Solo Practices for Odd-Team Divisions (optional)", value=cfg.flex.allow_solo_practices_odd_leagues, disabled=(not f_enabled) or _read_only(), key=_si_key("si_optional_3_solo_practices_for_odd_team_divisions"))
            f_ov_p = st.checkbox("4. Overflow Practice Fields (optional)", value=cfg.flex.allow_overflow_practice_fields, disabled=(not f_enabled) or _read_only(), key=_si_key("si_optional_4_overflow_practice_fields"))
            f_ha = st.checkbox("5. Home/Away Alternation Flex (optional)", value=cfg.flex.allow_ha_alternation_flex, disabled=(not f_enabled) or _read_only(), key=_si_key("si_optional_5_home_away_alternation_flex"))
            f_last = st.checkbox("Soft Rule: Last Event Must Be a Game (optional)", value=cfg.flex.soft_last_event_is_game, key=_si_key("si_optional_soft_rule_last_event_must_be_a_game"), disabled=_read_only())

    with row_b_c2:
        with st.expander("6. Fields & Rules — Prefer Solo Practices", expanded=False):
            st.caption(
                "Per-field soft preference. When **Prefer Solo Practices** is on for a field, the solver prefers "
                "practices with just one team on that field (for example Bayland 1 and Bayland 2) and still allows "
                "shared two-team practices there when needed to fit the season. Add a row to register a new field."
            )
            field_rows = [
                {
                    "Field": fr.name,
                    "Prefer Solo Practices": bool(fr.prefer_solo_practices),
                    "Notes": fr.notes,
                }
                for fr in (cfg.field_rules or [])
            ]
            fields_df = (
                pd.DataFrame(field_rows)
                if field_rows
                else pd.DataFrame(columns=["Field", "Prefer Solo Practices", "Notes"])
            )
            edited_fields_df = _season_input_editor(
                fields_df,
                num_rows="dynamic",
                width="stretch",
                column_config={
                    "Prefer Solo Practices": st.column_config.CheckboxColumn("Prefer Solo Practices"),
                },
                key=_si_key("season_inputs_fields_editor"),
             optional_columns=_SI_FIELD_OPTIONAL )

    with row_b_c3:
        with st.expander("7. Scrimmage & Special Games (optional)", expanded=False):
            st.caption(
                "Configure pre-season scrimmages (explicit start/end dates per league, excluded from standings), "
                "per-league Special Events (e.g. Moms Weekend — one row per league with its own standings toggle), "
                "and Rice Day."
            )
            st.markdown('<h4 class="bll-subsection-title">Pre-Season Scrimmages (optional) (0–3 per team)</h4>', unsafe_allow_html=True)
            div_codes_list = [d.code for d in cfg.divisions]
            scrim_by_code = {sr.league.upper(): sr for sr in (cfg.scrimmages or [])}
            scrim_rows = []
            for dc in div_codes_list:
                sr = scrim_by_code.get(dc.upper())
                scrim_rows.append({
                    "League": dc,
                    "Count (0-3)": int(sr.count) if sr else 0,
                    "Window Start": sr.window_start if sr else None,
                    "Window End": sr.window_end if sr else None,
                })
            scrim_df = pd.DataFrame(scrim_rows) if scrim_rows else pd.DataFrame(columns=["League", "Count (0-3)", "Window Start", "Window End"])
            edited_scrim_df = _season_input_editor(
                scrim_df,
                num_rows="dynamic",
                width="stretch",
                column_config={
                    "Count (0-3)": st.column_config.NumberColumn("Count (0-3)", min_value=0, max_value=3, step=1),
                    "Window Start": st.column_config.DateColumn("Window Start"),
                    "Window End": st.column_config.DateColumn("Window End"),
                },
                key=_si_key("season_inputs_scrimmages_editor"),
             optional_columns=list(scrim_df.columns) )

            st.markdown('<h4 class="bll-subsection-title">Special Events (optional) (one row per league per event)</h4>', unsafe_allow_html=True)
            se_rows = [
                {
                    "Event Name": se.event_name,
                    "League": se.league,
                    "Start Date": se.start_date,
                    "End Date": se.end_date,
                    "Event Type": se.event_type,
                    "Counts Toward Standings": bool(se.counts_toward_standings),
                }
                for se in (cfg.special_events or [])
            ]
            se_df = (
                pd.DataFrame(se_rows)
                if se_rows
                else pd.DataFrame(columns=["Event Name", "League", "Start Date", "End Date", "Event Type", "Counts Toward Standings"])
            )
            edited_se_df = _season_input_editor(
                se_df,
                num_rows="dynamic",
                width="stretch",
                column_config={
                    "Start Date": st.column_config.DateColumn("Start Date"),
                    "End Date": st.column_config.DateColumn("End Date"),
                    "Event Type": st.column_config.SelectboxColumn("Event Type", options=list(SPECIAL_EVENT_TYPES)),
                    "Counts Toward Standings": st.column_config.CheckboxColumn("Counts Toward Standings"),
                },
                key=_si_key("season_inputs_special_events_editor"),
             optional_columns=list(se_df.columns) )

            st.markdown('<h4 class="bll-subsection-title">Rice Day (optional)</h4>', unsafe_allow_html=True)
            rd = cfg.rice_day or RiceDayConfig()
            rc1, rc2, rc3 = st.columns(3)
            rice_enabled = rc1.checkbox("Enable Rice Day? (optional)", value=bool(rd.enabled), key=_si_key("rice_day_enabled"), disabled=_read_only())
            rice_block_others = rc2.checkbox(
                "No Games at Other Fields (optional)",
                value=bool(rd.no_games_at_other_fields),
                disabled=(not rice_enabled) or _read_only(),
                key=_si_key("rice_day_block_others"),
            )
            rice_start_time = rc3.text_input(
                "Start Time of First Game (optional)",
                value=rd.start_time or "10:00am",
                disabled=(not rice_enabled) or _read_only(),
                key=_si_key("rice_day_start_time"),
            )
            rd1, rd2, rd3 = st.columns(3)
            rice_start_date = rd1.date_input(
                "Rice Day Start Date (optional)",
                value=rd.start_date or cfg.games_start,
                disabled=(not rice_enabled) or _read_only(),
                key=_si_key("rice_day_start_date"),
            )
            rice_end_date = rd2.date_input(
                "Rice Day End Date (optional)",
                value=rd.end_date or rd.start_date or cfg.games_start,
                disabled=(not rice_enabled) or _read_only(),
                key=_si_key("rice_day_end_date"),
            )
            rice_min_between = rd3.number_input(
                "Minutes Between Games (optional)",
                min_value=0,
                max_value=240,
                value=int(rd.minutes_between_games),
                step=15,
                disabled=(not rice_enabled) or _read_only(),
                key=_si_key("rice_day_min_between"),
            )

    row_c_c1, row_c_c2, _row_c_c3 = st.columns(3, gap="small")

    with row_c_c1:
        with st.expander("8. Date-Window Rules (optional) (Cadence Overrides)", expanded=False):
            st.caption(
                "Optional mid-season date-range overrides for a league's Allowed Game Days, Max Games / Week, "
                "and Max Practices / Week. Leave empty to use each league's normal defaults all season."
            )
            dwr_rows = [
                {
                    "League": r.league,
                    "Window Start": r.window_start,
                    "Window End": r.window_end,
                    "Allowed Game Days": format_weekdays_list(r.allowed_game_days) if r.allowed_game_days else "",
                    "Max Games / Week": r.max_games_per_week,
                    "Max Practices / Week": r.max_practices_per_week,
                    "Notes": r.notes,
                }
                for r in (cfg.date_window_rules or [])
            ]
            dwr_df = (
                pd.DataFrame(dwr_rows)
                if dwr_rows
                else pd.DataFrame(columns=["League", "Window Start", "Window End", "Allowed Game Days", "Max Games / Week", "Max Practices / Week", "Notes"])
            )
            edited_dwr_df = _season_input_editor(
                dwr_df,
                num_rows="dynamic",
                width="stretch",
                column_config={
                    "Window Start": st.column_config.DateColumn("Window Start"),
                    "Window End": st.column_config.DateColumn("Window End"),
                    "Max Games / Week": st.column_config.NumberColumn("Max Games / Week", min_value=0, step=1),
                    "Max Practices / Week": st.column_config.NumberColumn("Max Practices / Week", min_value=0, step=1),
                },
                key=_si_key("season_inputs_date_window_rules_editor"),
             optional_columns=list(dwr_df.columns) )

    with row_c_c2:
        with st.expander("9. Soft and Flex Rules (optional)", expanded=False):
            st.caption(
                "General soft and flex rules, one per row, matching the **Soft and Flex Rules** tab of the configuration workbook. "
                "Leave a row's input cells blank to keep the scheduler's current behavior. Priority: Must / Strongly prefer / Nice to have. "
                "Bend Order 1 = the first thing to bend. The Notes column says whether each rule is enforced or only stored for now."
            )
            from bll_scheduler.soft_flex import (
                SOFT_FLEX_HEADERS,
                SoftFlexRule,
                classify_rule,
                parse_soft_flex_rows,
                rule_to_row,
            )
            _sf_cols = list(SOFT_FLEX_HEADERS)
            _sf_rows = []
            _sf_bend_added = False
            for _r in (cfg.soft_flex_rules or []):
                if _r.rule == "max_activities_per_week":
                    continue  # Edited in section 2 as "Max touches per week?"
                if _r.rule == "bend_order" and not _sf_bend_added:
                    _sf_bend_added = True
                    _sf_rows.append(dict(zip(_sf_cols, ["BEND ORDER (1 = first to bend)"] + [""] * (len(_sf_cols) - 1))))
                _sf_rows.append(dict(zip(_sf_cols, rule_to_row(_r))))
            _sf_df = pd.DataFrame(_sf_rows, columns=_sf_cols) if _sf_rows else pd.DataFrame(columns=_sf_cols)
            for _c in ("Setting / Min", "Mode / Toggle", "Allowed Nights", "Counts", "League (or All)", "Field (if any)", "Notes / Plain-English description", "Rule", "Window Start", "Window End"):
                _sf_df[_c] = _sf_df[_c].map(lambda v: "" if v is None else str(v))
            for _c in ("Target", "Max", "Nights per Week (N)", "Bend Order"):
                _sf_df[_c] = pd.to_numeric(_sf_df[_c], errors="coerce")
            edited_sf_df = _season_input_editor(
                _sf_df,
                num_rows="dynamic",
                width="stretch",
                column_config={
                    "Counts": st.column_config.SelectboxColumn("Counts", options=["", "Games only", "All activities", "Practices only"]),
                    "Window Start": st.column_config.TextColumn("Window Start", help="Saturday split only. Inclusive YYYY-MM-DD; blank = season start. With a window, the first league uses the first field and the second league uses the second field."),
                    "Window End": st.column_config.TextColumn("Window End", help="Saturday split only. Inclusive YYYY-MM-DD; blank = season end."),
                    "Priority": st.column_config.SelectboxColumn("Priority", options=["", "Must", "Strongly prefer", "Nice to have"]),
                    "Mode / Toggle": st.column_config.SelectboxColumn(
                        "Mode / Toggle",
                        options=["", "Yes", "No", "Fixed one weeknight per team all season", "Rotate N of listed nights per team per week"],
                    ),
                },
                key=_si_key("season_inputs_soft_flex_editor"),
             optional_columns=list(_sf_df.columns) )
            st.divider()
            with st.container(key="season_inputs_coaches"):
                st.markdown(
                    '<h4 class="bll-si-coaches-heading" style="margin:0;padding:3px 8px;">Multi-Team Coaches (optional) (Soft Constraint)</h4>',
                    unsafe_allow_html=True,
                )
                render_action_confirmation("coaches")
            st.caption(
                "Link any coach who manages 2+ teams (even across different divisions). "
                "The solver minimizes overlapping times as a strictly soft, relaxable preference — it will never make a season infeasible."
            )
            all_roster_teams = sorted({t for d in cfg.divisions for t in d.teams})
            existing_coaches = list(cfg.coach_assignments or [])
            if existing_coaches:
                for idx, ca in enumerate(existing_coaches):
                    c_col1, c_col2, c_col3 = st.columns([2, 3, 1.3])
                    c_col1.markdown(f"**{ca.coach_name}**")
                    c_col2.markdown(", ".join(ca.teams) if ca.teams else "_No teams_")
                    if (c_col3.button("Remove", key=f"rm_coach_{idx}", width="stretch", **_write_options(message="Read-only accounts cannot change the season configuration")) and not _read_only()):
                        updated_coaches = [c for i, c in enumerate(existing_coaches) if i != idx]
                        new_cfg = SeasonConfig.from_dict({
                            **cfg.to_dict(),
                            "coach_assignments": [c.to_dict() for c in updated_coaches],
                        })
                        cfg_diff = audit.diff_configs(cfg, new_cfg)
                        st.session_state["season_config"] = new_cfg
                        _log_audit("config_updated", f"Removed multi-team coach '{ca.coach_name}'.", cfg_diff)
                        confirm_action("coaches", "Coach assignment removed", str(ca.coach_name))
                        st.rerun()
            else:
                st.caption("No multi-team coaches configured yet.")

            st.markdown('<h4 class="bll-subsection-title">Add / Update Multi-Team Coach (optional)</h4>', unsafe_allow_html=True)
            new_coach_name = st.text_input("Coach Name (optional)", placeholder="e.g. Coach Smith", key=_si_key("new_coach_name_input"), disabled=_read_only())
            new_coach_teams = st.multiselect(
                "Assigned Teams (optional) (pick 2+)",
                all_roster_teams,
                default=[],
                key=_si_key("new_coach_teams_input"),
                disabled=_read_only(),
            )
            if (st.button("Save Coach Assignment", key="save_coach_btn", **_write_options(message="Read-only accounts cannot change the season configuration")) and not _read_only()):
                cname = new_coach_name.strip()
                if not cname:
                    st.warning("Enter a coach name.")
                elif len(new_coach_teams) < 2:
                    st.warning("Select at least 2 teams for a multi-team coach.")
                else:
                    updated_coaches = [c for c in existing_coaches if c.coach_name.lower() != cname.lower()]
                    updated_coaches.append(CoachAssignment(coach_name=cname, teams=list(new_coach_teams)))
                    new_cfg = SeasonConfig.from_dict({
                        **cfg.to_dict(),
                        "coach_assignments": [c.to_dict() for c in updated_coaches],
                    })
                    cfg_diff = audit.diff_configs(cfg, new_cfg)
                    st.session_state["season_config"] = new_cfg
                    _log_audit(
                        "config_updated",
                        f"Saved multi-team coach '{cname}' ({', '.join(new_coach_teams)}).",
                        cfg_diff,
                    )
                    st.success(f"Saved multi-team coach {cname}: {', '.join(new_coach_teams)}")
                    confirm_action("coaches", "Coach assignment saved", f"{cname}: {', '.join(new_coach_teams)}")
                    st.rerun()

    def _build_edited_config() -> SeasonConfig:
        teams_map: Dict[str, List[str]] = {}
        for _, r in edited_teams_df.iterrows():
            dc = str(r.get("Division", "") or "").strip()
            tn = str(r.get("Team Name", "") or "").strip()
            if dc and tn and dc.lower() != "nan" and tn.lower() != "nan":
                teams_map.setdefault(dc, []).append(tn)

        def _split_csv(val: Any) -> List[str]:
            s = str(val or "").strip()
            if not s or s.lower() == "nan":
                return []
            return [x.strip() for x in s.split(",") if x.strip()]

        new_divs: List[DivisionConfig] = []
        _preserved_division_settings = {}
        for _d in cfg.divisions:
            _preserved_division_settings[_d.code] = {
                "practice_times": list(_d.practice_times),
                "flex_practice_duration_min": _d.flex_practice_duration_min,
                "practice_start": _d.practice_start,
                "practice_only_end": _d.practice_only_end,
                "games_start": _d.games_start,
                "last_game": _d.last_game,
                "last_practice": _d.last_practice,
            }
        for _, r in edited_divs_df.iterrows():
            code = str(r.get("Code", "") or "").strip()
            if not code or code.lower() == "nan":
                continue
            new_divs.append(DivisionConfig(
                code=code,
                name=str(r.get("Name") or code).strip(),
                teams=teams_map.get(code, []),
                target_games=int(r.get("Target Games", 10)),
                target_inseason_practices=int(r.get("Target In-Season Practices", 4)),
                allowed_weekdays=parse_weekdays_list(r.get("Allowed Days")),
                game_fields=_split_csv(r.get("Game Fields")),
                overflow_game_fields=_split_csv(r.get("Overflow Game Fields")),
                practice_fields=_split_csv(r.get("Practice Fields")),
                overflow_practice_fields=_split_csv(r.get("Overflow Practice Fields")),
                weekday_game_times=_split_csv(r.get("Weekday Game Times")),
                weekend_game_times=_split_csv(r.get("Weekend Game Times")),
                game_duration_min=int(r.get("Game Dur (min)", 90)),
                practice_duration_min=int(r.get("Practice Dur (min)", 90)),
                early_times=_split_csv(r.get("Early Times")),
                late_times=_split_csv(r.get("Late Times")),
                allow_solo_practices=bool(r.get("Solo Practices", False)),
                max_consecutive_practices=int(r.get("Max Consec Practices", 3)),
                max_touches_per_week=parse_max_touches(touch_inputs.get(code)),
                **_preserved_division_settings.get(code, {}),
            ))

        new_field_rules: List[FieldRule] = []
        for _, r in edited_fields_df.iterrows():
            fname = str(r.get("Field", "") or "").strip()
            if not fname or fname.lower() == "nan":
                continue
            notes = str(r.get("Notes", "") or "").strip()
            if notes.lower() == "nan":
                notes = ""
            pref = r.get("Prefer Solo Practices", False)
            pref = bool(pref) if pref is not None and not (isinstance(pref, float) and pd.isna(pref)) else False
            new_field_rules.append(FieldRule(name=fname, prefer_solo_practices=pref, notes=notes))

        new_holidays: List[HolidayBlackout] = []
        for _, r in edited_hol_df.iterrows():
            sd_val = parse_optional_date(r.get("Start Date"))
            if sd_val is None:
                continue
            ed_val = parse_optional_date(r.get("End Date")) or sd_val
            hname = str(r.get("Holiday / Event", "") or "").strip()
            if not hname or hname.lower() == "nan":
                hname = "Blackout"
            hcat = str(r.get("Category", "") or "").strip()
            if hcat.lower() == "nan":
                hcat = ""
            hscope = str(r.get("Scope", "All Events") or "All Events").strip()
            if hscope.lower() == "nan":
                hscope = "All Events"
            act_raw = r.get("Active", True)
            hactive = True if (act_raw is None or (isinstance(act_raw, float) and pd.isna(act_raw))) else bool(act_raw)
            divs_raw = str(r.get("Divisions", "All") or "All").strip()
            lgs = [] if divs_raw.lower() in {"", "all", "nan", "none"} else _split_csv(divs_raw)
            new_holidays.append(HolidayBlackout(
                name=hname,
                start_date=sd_val,
                end_date=ed_val,
                category=hcat or "League / Custom",
                scope=hscope,
                active=hactive,
                leagues=lgs,
            ))
        new_bos: List[BlackoutRule] = expand_holidays_to_blackout_rules(new_holidays)

        new_scrimmages: List[ScrimmageRule] = []
        for _, r in edited_scrim_df.iterrows():
            lg = str(r.get("League", "") or "").strip()
            if not lg or lg.lower() == "nan":
                continue
            cnt_raw = r.get("Count (0-3)", 0)
            cnt = 0 if (cnt_raw is None or (isinstance(cnt_raw, float) and pd.isna(cnt_raw))) else int(float(cnt_raw))
            ws = parse_optional_date(r.get("Window Start"))
            we = parse_optional_date(r.get("Window End"))
            new_scrimmages.append(ScrimmageRule(league=lg, count=max(0, min(3, cnt)), window_start=ws, window_end=we))

        new_special_events: List[SpecialEventRule] = []
        for _, r in edited_se_df.iterrows():
            ename = str(r.get("Event Name", "") or "").strip()
            lg = str(r.get("League", "") or "").strip()
            sd = parse_optional_date(r.get("Start Date"))
            if not ename or ename.lower() == "nan" or not lg or lg.lower() == "nan" or sd is None:
                continue
            ed = parse_optional_date(r.get("End Date")) or sd
            etype = str(r.get("Event Type", "Game") or "Game").strip()
            cts = r.get("Counts Toward Standings", True)
            cts = bool(cts) if cts is not None and not (isinstance(cts, float) and pd.isna(cts)) else True
            new_special_events.append(SpecialEventRule(
                event_name=ename,
                league=lg,
                start_date=sd,
                end_date=ed,
                event_type=etype,
                counts_toward_standings=cts,
            ))

        new_rice_day = RiceDayConfig(
            enabled=bool(rice_enabled),
            start_date=rice_start_date if rice_enabled else (cfg.rice_day.start_date if cfg.rice_day else None),
            end_date=rice_end_date if rice_enabled else (cfg.rice_day.end_date if cfg.rice_day else None),
            no_games_at_other_fields=bool(rice_block_others),
            start_time=str(rice_start_time or "10:00am").strip(),
            minutes_between_games=int(rice_min_between),
            league=(cfg.rice_day.league if cfg.rice_day else "AL"),
            field_name=(cfg.rice_day.field_name if cfg.rice_day else "Rice University"),
        )

        new_dwrs: List[DateWindowRule] = []
        for _, r in edited_dwr_df.iterrows():
            lg = str(r.get("League", "") or "").strip()
            ws = parse_optional_date(r.get("Window Start"))
            we = parse_optional_date(r.get("Window End"))
            if not lg or lg.lower() == "nan" or ws is None or we is None:
                continue
            raw_days = r.get("Allowed Game Days", "")
            agd = parse_weekdays_list(raw_days) if raw_days is not None and str(raw_days).strip() not in ("", "nan", "None") else []
            mg_raw = r.get("Max Games / Week")
            mp_raw = r.get("Max Practices / Week")
            mg = None if (mg_raw is None or (isinstance(mg_raw, float) and pd.isna(mg_raw)) or str(mg_raw).strip() in ("", "nan", "None")) else int(float(mg_raw))
            mp = None if (mp_raw is None or (isinstance(mp_raw, float) and pd.isna(mp_raw)) or str(mp_raw).strip() in ("", "nan", "None")) else int(float(mp_raw))
            notes = str(r.get("Notes", "") or "").strip()
            if notes.lower() == "nan":
                notes = ""
            new_dwrs.append(DateWindowRule(
                league=lg,
                window_start=ws,
                window_end=we,
                allowed_game_days=agd,
                max_games_per_week=mg,
                max_practices_per_week=mp,
                notes=notes,
            ))

        edited_cfg = SeasonConfig(
            league_name=league_name.strip(),
            season_label=season_label.strip(),
            practice_start=practice_start,
            practice_only_end=practice_only_end,
            games_start=games_start,
            last_game=last_game,
            last_practice=last_practice,
            spring_break_start=sb_start,
            spring_break_end=sb_end,
            primary_color=primary_color,
            logo_path=cfg.logo_path,
            divisions=new_divs,
            blackouts=new_bos,
            holidays=new_holidays,
            flex=FlexConfig(
                enabled=f_enabled,
                allow_overflow_game_fields=f_ov_g,
                allow_practice_window_alignment=f_align,
                allow_solo_practices_odd_leagues=f_solo,
                allow_overflow_practice_fields=f_ov_p,
                allow_ha_alternation_flex=f_ha,
                soft_last_event_is_game=f_last,
            ),
            coach_assignments=list(cfg.coach_assignments or []),
            field_rules=new_field_rules,
            game_spacing_minutes=cfg.game_spacing_minutes,
            scrimmages=new_scrimmages,
            special_events=new_special_events,
            rice_day=new_rice_day,
            date_window_rules=new_dwrs,
            soft_flex_rules=_soft_flex_from_editor(edited_sf_df, cfg),
        )
        from bll_scheduler.config import sync_legacy_touch_rules
        from bll_scheduler.soft_flex import MAX_ACTIVITIES, max_activities_for

        # Section 2 is the main control. Honor any legacy-named row added directly below
        # only when the corresponding section 2 value was not also changed.
        prev_divs = cfg.division_map()
        submitted_legacy = [r for r in edited_cfg.soft_flex_rules if r.rule == MAX_ACTIVITIES]
        merged = list(edited_cfg.soft_flex_rules)
        if submitted_legacy:
            for d in edited_cfg.divisions:
                v = max_activities_for(edited_cfg, d.code)
                if v is not None:
                    old = prev_divs.get(d.code)
                    if old is not None and old.max_touches_per_week != d.max_touches_per_week and d.max_touches_per_week != v:
                        raise ValueError(f'Division {d.code!r}: conflicting values for "Max touches per week?".')
                    d.max_touches_per_week = v
        else:
            for idx, old_rule in enumerate(cfg.soft_flex_rules or []):
                if old_rule.rule == MAX_ACTIVITIES:
                    bend = next((i for i, r in enumerate(merged) if r.rule == "bend_order"), len(merged))
                    merged.insert(min(idx, bend), old_rule)
            edited_cfg.soft_flex_rules = merged

        changed_codes = {
            d.code for d in edited_cfg.divisions
            if d.code not in prev_divs or d.max_touches_per_week != prev_divs[d.code].max_touches_per_week
        }
        if changed_codes or submitted_legacy:
            sync_legacy_touch_rules(edited_cfg)
        return _apply_edited_soft_flex(cfg, edited_cfg)

    def _normalize_input(value: Any) -> Any:
        import math
        if value is None:
            return ""
        if isinstance(value, (list, tuple)):
            return tuple(_normalize_input(v) for v in value)
        try:
            missing = pd.isna(value)
            if isinstance(missing, bool) or getattr(missing, "shape", None) == ():
                if bool(missing):
                    return ""
        except (TypeError, ValueError):
            pass
        if isinstance(value, (date, datetime)):
            return value.strftime("%Y-%m-%d")
        if isinstance(value, float):
            if math.isfinite(value) and value.is_integer():
                return str(int(value))
        return str(value)

    def _same_frame(a, b) -> bool:
        if a is None or b is None:
            return a is b
        if list(a.columns) != list(b.columns) or len(a) != len(b):
            return False
        return all(
            [_normalize_input(v) for v in a[col].tolist()] == [_normalize_input(v) for v in b[col].tolist()]
            for col in a.columns
        )

    def _build_submitted_config() -> SeasonConfig:
        import copy

        frames = {
            "divisions": (div_df_ui, edited_divs_df),
            "teams": (pd.DataFrame(roster_rows), edited_teams_df),
            "holidays": (hol_df, edited_hol_df),
            "fields": (fields_df, edited_fields_df),
            "scrimmages": (scrim_df, edited_scrim_df),
            "special_events": (se_df, edited_se_df),
            "date_windows": (dwr_df, edited_dwr_df),
            "soft_flex": (_sf_df, edited_sf_df),
        }
        same = {name: _same_frame(a, b) for name, (a, b) in frames.items()}
        rd0 = cfg.rice_day or RiceDayConfig()
        scalar_pairs = {
            "league_name": (_branding_name or cfg.league_name, league_name),
            "season_label": (cfg.season_label, season_label),
            "practice_start": (cfg.practice_start, practice_start),
            "practice_only_end": (cfg.practice_only_end, practice_only_end),
            "games_start": (cfg.games_start, games_start),
            "last_game": (cfg.last_game, last_game),
            "last_practice": (cfg.last_practice, last_practice),
        }
        flex_pairs = [
            (cfg.flex.enabled, f_enabled),
            (cfg.flex.allow_overflow_game_fields, f_ov_g),
            (cfg.flex.allow_practice_window_alignment, f_align),
            (cfg.flex.allow_solo_practices_odd_leagues, f_solo),
            (cfg.flex.allow_overflow_practice_fields, f_ov_p),
            (cfg.flex.allow_ha_alternation_flex, f_ha),
            (cfg.flex.soft_last_event_is_game, f_last),
        ]
        rice_pairs = [
            (bool(rd0.enabled), bool(rice_enabled)),
            (bool(rd0.no_games_at_other_fields), bool(rice_block_others)),
            (rd0.start_time or "10:00am", rice_start_time),
            (rd0.start_date or cfg.games_start, rice_start_date),
            (rd0.end_date or rd0.start_date or cfg.games_start, rice_end_date),
            (int(rd0.minutes_between_games), rice_min_between),
        ]
        div_map = cfg.division_map()
        touches_same = all(
            code in div_map and _normalize_input(parse_max_touches(value)) == _normalize_input(parse_max_touches(div_map[code].max_touches_per_week))
            for code, value in touch_inputs.items()
        )
        scalar_same = {k: _normalize_input(a) == _normalize_input(b) for k, (a, b) in scalar_pairs.items()}
        flex_same = all(bool(a) == bool(b) for a, b in flex_pairs)
        rice_same = all(_normalize_input(a) == _normalize_input(b) for a, b in rice_pairs)

        if all(same.values()) and all(scalar_same.values()) and flex_same and rice_same and touches_same:
            return copy.deepcopy(cfg)

        edited = _build_edited_config()
        # Preserve untouched sections exactly; Apply only changes what the user edited.
        for k, unchanged in scalar_same.items():
            if unchanged:
                setattr(edited, k, getattr(cfg, k))
        if same["divisions"] and same["teams"] and touches_same and same["soft_flex"]:
            edited.divisions = copy.deepcopy(cfg.divisions)
        if same["holidays"]:
            edited.holidays = copy.deepcopy(cfg.holidays)
            edited.blackouts = copy.deepcopy(cfg.blackouts)
            edited.spring_break_start = cfg.spring_break_start
            edited.spring_break_end = cfg.spring_break_end
        if same["fields"] and same["divisions"]:
            edited.field_rules = copy.deepcopy(cfg.field_rules)
        if same["scrimmages"]:
            edited.scrimmages = copy.deepcopy(cfg.scrimmages)
        if same["special_events"]:
            edited.special_events = copy.deepcopy(cfg.special_events)
        if same["date_windows"]:
            edited.date_window_rules = copy.deepcopy(cfg.date_window_rules)
        if same["soft_flex"] and touches_same:
            edited.soft_flex_rules = copy.deepcopy(cfg.soft_flex_rules)
        if flex_same:
            edited.flex = copy.deepcopy(cfg.flex)
        if rice_same:
            edited.rice_day = copy.deepcopy(cfg.rice_day)
        return edited

    st.caption("Apply Season Inputs is only for manual edits on this tab; uploaded configuration files are applied automatically.")
    with st.container(key="season_inputs_actions_row"):
        b1, b2 = st.columns([1, 1], gap=None)
    if (b1.button("Apply Season Inputs", type="primary", width="stretch", **_write_options(message="Read-only accounts cannot change the season configuration")) and not _read_only()):
        try:
            updated = _build_submitted_config()
            updated.validate_or_raise()
            unchanged = updated.to_dict() == cfg.to_dict()
            _activate_season_config(
                updated,
                source=st.session_state.get("config_source", "Edited in UI") if unchanged else "Edited in UI",
                action="config_updated",
                summary=f"Updated Season Inputs for {updated.season_label}.",
            )
            st.success("Season Inputs saved! Click **Generate Schedule** on the Dashboard to solve.")
            confirm_action("apply_season_inputs", "Season Inputs applied", f"{updated.season_label} · {len(updated.divisions)} divisions")
        except Exception as exc:
            st.error(f"Validation error: {exc}")
            confirm_action("apply_season_inputs", "Season Inputs not applied", str(exc), level="error")

    try:
        wb_bytes = export_to_workbook(cfg)
        confirmed_download_button(b2, 'season_config_download',
            "Download Season Config (.xlsx)",
            data=wb_bytes,
            file_name=f"{cfg.season_label.replace(' ', '_')}_Config.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            width="stretch",
        )
    except Exception as exc:
        b2.warning(f"Fix validation errors to export config: {exc}")
    render_action_confirmation("apply_season_inputs", "season_config_download")


def _apply_edited_soft_flex(prev, edited):
    """Apply Soft and Flex settings that map onto config fields when the user changed them here."""
    import copy
    from bll_scheduler.soft_flex import (
        GAMES, PRACTICES, WEEKDAY_TIMES, PRACTICE_TIMES, PRACTICE_DURATION,
        SATURDAY_TIMES, GAME_FIELD_ORDER, LAST_EVENT, apply_soft_flex_rules,
    )

    def sig(r):
        return (r.rule, r.league, r.field_name, r.setting_min, r.min_value, r.target, r.max_value, r.mode_toggle, r.counts)

    keys = {GAMES, PRACTICES, WEEKDAY_TIMES, PRACTICE_TIMES, PRACTICE_DURATION, SATURDAY_TIMES, GAME_FIELD_ORDER, LAST_EVENT}
    before = [sig(r) for r in (prev.soft_flex_rules or []) if r.rule in keys]
    changed = []
    for r in edited.soft_flex_rules or []:
        if r.rule in keys and sig(r) in before:
            before.remove(sig(r))
        elif r.rule in keys:
            changed.append(r)
    if changed:
        tmp = copy.copy(edited)
        tmp.soft_flex_rules = changed
        apply_soft_flex_rules(tmp)
    return edited


def _soft_flex_from_editor(df, cfg):
    """Rebuild Soft and Flex Rules rows from the Season Inputs editor."""
    from bll_scheduler.soft_flex import SOFT_FLEX_HEADERS, parse_soft_flex_rows
    if df is None:
        return list(cfg.soft_flex_rules or [])
    cols = list(SOFT_FLEX_HEADERS)
    rows = [cols]
    bend_seen = False
    for _, r in df.iterrows():
        vals = [("" if (v is None or (isinstance(v, float) and pd.isna(v))) else v) for v in (r.get(c) for c in cols)]
        label = str(vals[0]).strip()
        if not label:
            continue
        rows.append(vals)
    if len(rows) == 1:
        return []
    # The "BEND ORDER" title row (kept in the editor) tells the parser which rows are bend-order rows.
    out_rows = rows
    return parse_soft_flex_rows(out_rows)



def _fmt_reco_date(d) -> str:
    return f"{d.strftime('%a %b')} {d.day}, {d.year}" if isinstance(d, date) else "—"


def _render_autofit_panel(cfg: SeasonConfig) -> None:
    """Auto-Fit Season Dates: recommend the shortest date window that makes every target achievable."""
    from bll_scheduler.date_autofit import apply_recommended_dates, autofit_season_dates

    with st.expander("Auto-Fit Season Dates", expanded=False):
        st.markdown(
            "<div class='bll-sidebar-note'>Uses every parameter currently loaded (divisions, teams, fields, allowed days, "
            "game and practice targets, blackouts, Soft &amp; Flex Rules, and time slots) to find the <b>shortest season "
            "window</b> with no impossible capacity findings, plus a comfortable window with a rainout cushion.</div>",
            unsafe_allow_html=True,
        )
        mode_label = st.radio(
            "Anchor",
            ["Anchor Start Date (solve for End Date)", "Anchor End Date (solve for Start Date)"],
            horizontal=True,
            key=_si_key("autofit_anchor_mode"),
            disabled=_read_only(),
        )
        mode = "start" if mode_label.startswith("Anchor Start") else "end"
        a1, a2 = st.columns([1, 1])
        anchor_default = cfg.practice_start if mode == "start" else cfg.last_game
        anchor = a1.date_input(
            "Season Start Date" if mode == "start" else "Season End Date",
            value=anchor_default,
            key=_si_key(f"autofit_anchor_date_{mode}"),
            disabled=_read_only(),
        )
        po_weeks = a2.number_input(
            "Practice-only weeks (optional) (0 = keep current length)",
            min_value=0, max_value=12, value=0, step=1,
            key=_si_key("autofit_po_weeks"),
            disabled=_read_only(),
        )
        if (st.button("Calculate Recommended Dates", type="primary", key="autofit_calc_btn", **_write_options(message="Read-only accounts cannot change the season configuration")) and not _read_only()):
            try:
                st.session_state["autofit_result"] = autofit_season_dates(
                    cfg,
                    anchor_mode=mode,
                    anchor_date=anchor if isinstance(anchor, date) else None,
                    keep_practice_only_weeks=int(po_weeks) or None,
                )
                auto = st.session_state["autofit_result"]
                if auto and auto.get("feasible"):
                    confirm_action("autofit_calculate", "Auto-Fit complete",
                                   f"{auto['recommended_season_start']} to {auto['recommended_season_end']}", prefix="Last run")
                else:
                    confirm_action("autofit_calculate", "Auto-Fit complete", "No feasible date window found.", level="warning", prefix="Last run")
            except Exception as exc:
                st.session_state["autofit_result"] = None
                st.error(f"Auto-Fit could not finish: {exc}")
                confirm_action("autofit_calculate", "Auto-Fit failed", str(exc), level="error", prefix="Last run")
        res = st.session_state.get("autofit_result")
        render_action_confirmation("autofit_calculate")
        if not res:
            return
        if not res.get("feasible"):
            st.warning(res.get("summary") or "No feasible date window found.")
            for line in res.get("capacity_summary", {}).get("impossible_messages", [])[:5]:
                st.caption(f"• {line}")
            return
        rows = [
            ("Season Start (Practice Start)", res["recommended_season_start"]),
            ("Practice-Only End", res["recommended_practice_only_end"]),
            ("Regular Season Start (Games Start)", res["recommended_regular_season_start"]),
            ("Minimum Achievable Season End", res["recommended_season_end"]),
        ]
        if res.get("anchor_mode") == "end":
            rows.append(("Comfortable Season Start (rainout cushion)", res.get("comfortable_season_start")))
        else:
            rows.append(("Comfortable Season End (rainout cushion)", res.get("comfortable_season_end")))
        st.success(res.get("summary", ""))
        st.dataframe(
            pd.DataFrame([{"Date": k, "Recommended": _fmt_reco_date(v)} for k, v in rows]),
            hide_index=True,
            width="stretch",
        )
        st.markdown(f"**Pacing constraint:** {res.get('pacing_constraint', '')}")
        cap = res.get("capacity_summary", {})
        st.caption(
            f"Capacity at the recommended dates: {cap.get('impossible', 0)} impossible · {cap.get('tight', 0)} tight · "
            f"{res.get('total_weeks')} weeks · {res.get('candidates_evaluated', 0)} candidate windows checked."
        )
        use_comfort = st.checkbox("Apply the comfortable dates (optional) instead of the minimum", key=_si_key("autofit_use_comfort"), disabled=_read_only())
        if (st.button("Apply Recommended Dates", key="autofit_apply_btn", **_write_options(message="Read-only accounts cannot change the season configuration")) and not _read_only()):
            try:
                updated = apply_recommended_dates(cfg, res, use_comfortable=bool(use_comfort))
                st.session_state["season_config"] = updated
                st.session_state["config_source"] = "Auto-Fit Season Dates"
                for k in ("si_practice_start", "si_practice_only_end", "si_games_start", "si_last_game", "si_last_practice"):
                    st.session_state.pop(_si_key(k), None)
                confirm_action("autofit_apply", "Recommended dates applied", f"{updated.practice_start} to {updated.last_game}")
                _log_audit(
                    "config_updated",
                    f"Auto-Fit Season Dates applied to {updated.season_label}: "
                    f"{updated.practice_start} to {updated.last_game}.",
                    {"practice_start": updated.practice_start.isoformat(), "practice_only_end": updated.practice_only_end.isoformat(),
                     "games_start": updated.games_start.isoformat(), "last_game": updated.last_game.isoformat()},
                )
                st.rerun()
            except Exception as exc:
                st.error(f"Could not apply recommended dates: {exc}")
                confirm_action("autofit_apply", "Recommended dates not applied", str(exc), level="error")
        render_action_confirmation("autofit_apply")


def _render_schedule_builder_tab() -> None:
    _render_sidebar_shared_seasons(show_divider=False)
    render_action_confirmation("cloud_solve_start", "generate_schedule", "dashboard_load_official", "dashboard_download_summary")
    exp_view, exp_rainout = st.tabs(["Schedule View & Exports", "Rainout Rescheduler"])
    with exp_view:
        _render_schedule_builder_view()
    with exp_rainout:
        _render_rainout_tab()
    _render_schedule_calendar_section()


def _render_schedule_calendar_section() -> None:
    """Interactive Google Calendar-style Monthly / Weekly schedule calendar below Schedule Builder controls."""
    from bll_scheduler.calendar_view import (
        count_events_in_period,
        default_anchor_date,
        group_events_by_date,
        period_header_label,
        render_monthly_calendar_html,
        render_weekly_calendar_html,
        step_month,
        step_week,
    )

    cfg: SeasonConfig = st.session_state["season_config"]
    sched_df: pd.DataFrame | None = st.session_state.get("schedule_df")
    with st.container(border=True, key="builder_calendar_card"):
        st.subheader("Schedule Calendar")
        if sched_df is None or sched_df.empty:
            st.info("Generate or load a schedule above to view it on the Monthly / Weekly calendar.")
            return

        cal_df: pd.DataFrame = st.session_state.get("builder_filtered_df")
        if cal_df is None:
            cal_df = sched_df
        filter_summary = st.session_state.get("builder_filter_summary") or "All events"

        season_anchor = default_anchor_date(
            cal_df if not cal_df.empty else sched_df,
            fallback=cfg.practice_start if isinstance(cfg.practice_start, date) else None,
        )
        cal_sig = (
            cfg.season_label,
            len(sched_df),
            str(sched_df["Date"].iloc[0]) if not sched_df.empty and "Date" in sched_df.columns else "",
        )
        if st.session_state.get("_builder_cal_sig") != cal_sig or "builder_cal_anchor" not in st.session_state:
            st.session_state["builder_cal_anchor"] = season_anchor
            st.session_state["_builder_cal_sig"] = cal_sig

        anchor: date = st.session_state["builder_cal_anchor"]
        if not isinstance(anchor, date):
            anchor = season_anchor
            st.session_state["builder_cal_anchor"] = anchor

        mode = st.session_state.get("builder_cal_view_mode", "Monthly")
        with st.container(key="builder_cal_toolbar"):
            t_prev, t_next, t_jump, t_hdr, t_mode = st.columns(
                [0.45, 0.45, 1.15, 3.3, 1.65],
                vertical_alignment="center",
            )
            if t_prev.button("<", key="cal_prev_btn", width="stretch", help="Previous month / week"):
                st.session_state["builder_cal_anchor"] = (
                    step_week(anchor, -1) if mode == "Weekly" else step_month(anchor, -1)
                )
                st.rerun()
            if t_next.button(">", key="cal_next_btn", width="stretch", help="Next month / week"):
                st.session_state["builder_cal_anchor"] = (
                    step_week(anchor, 1) if mode == "Weekly" else step_month(anchor, 1)
                )
                st.rerun()
            if t_jump.button("Season Start", key="cal_season_start_btn", width="stretch", help="Jump back to the first scheduled event"):
                st.session_state["builder_cal_anchor"] = season_anchor
                st.rerun()

            mode = t_mode.radio(
                "Calendar View",
                ["Monthly", "Weekly"],
                horizontal=True,
                label_visibility="collapsed",
                key="builder_cal_view_mode",
            )
            events_by_date = group_events_by_date(cal_df)
            period_label = period_header_label(anchor, mode)
            period_count = count_events_in_period(events_by_date, anchor, mode)
            t_hdr.markdown(
                f'<div class="sched-cal-period-hdr">{period_label}</div>'
                f'<div class="sched-cal-period-sub">{period_count} scheduled event{"s" if period_count != 1 else ""} in view</div>',
                unsafe_allow_html=True,
            )

        import html as _html
        st.markdown(
            '<div class="sched-cal-legend">'
            '<span class="sched-cal-legend-item"><span class="sched-cal-dot sched-cal-dot-game"></span>Game</span>'
            '<span class="sched-cal-legend-item"><span class="sched-cal-dot sched-cal-dot-practice"></span>Practice</span>'
            '<span class="sched-cal-legend-item"><span class="sched-cal-dot sched-cal-dot-special"></span>Scrimmage / Special Event</span>'
            f'<span class="sched-cal-filter-note">Filter: {_html.escape(str(filter_summary))}</span>'
            '</div>',
            unsafe_allow_html=True,
        )

        if mode == "Weekly":
            cal_html = render_weekly_calendar_html(events_by_date, anchor)
        else:
            cal_html = render_monthly_calendar_html(events_by_date, anchor, max_visible_per_day=3)
        st.markdown(cal_html, unsafe_allow_html=True)


def _render_schedule_builder_view() -> None:
    cfg: SeasonConfig = st.session_state["season_config"]
    sched_df: pd.DataFrame | None = st.session_state.get("schedule_df")
    if sched_df is None or sched_df.empty:
        st.session_state["builder_filtered_df"] = None
        st.session_state["builder_filter_summary"] = ""
        st.info("Generate a schedule first to explore and export it.")
        return

    st.subheader("Schedule Builder")
    work_df = sched_df.copy()
    work_df["_date"] = pd.to_datetime(work_df["Date"], errors="coerce").dt.date
    valid_dates = sorted([d for d in work_df["_date"].dropna().unique().tolist()])
    season_origin = cfg.practice_start if isinstance(cfg.practice_start, date) else (valid_dates[0] if valid_dates else date.today())
    work_df["Week"] = work_df["_date"].map(
        lambda d: f"Week {max(1, ((d - season_origin).days // 7) + 1)}" if isinstance(d, date) else "Week 1"
    )

    preset = st.radio(
        "Quick View Preset",
        ["All Events", "Games Only", "Practices Only", "Upcoming 7 Days"],
        horizontal=True,
        key="explorer_quick_preset",
    )

    f1, f2, f3, f4 = st.columns(4)
    all_divs = sorted(work_df["League"].dropna().unique().tolist())
    sel_divs = f1.multiselect("Division / League", all_divs, default=all_divs)
    all_types = ["Game", "Practice", "Open Time Slot"]
    default_types = ["Game"] if preset == "Games Only" else (["Practice"] if preset == "Practices Only" else ["Game", "Practice"])
    sel_types = f2.multiselect("Event Type", all_types, default=default_types)
    all_fields = sorted(work_df["Field"].dropna().unique().tolist())
    sel_fields = f3.multiselect("Field", all_fields, default=all_fields)
    teams_avail = sorted({t for d in cfg.divisions if d.code in sel_divs for t in d.teams})
    sel_team = f4.selectbox("Filter by Team (optional)", ["All Teams"] + teams_avail)

    g1, g2, g3, g4 = st.columns(4)
    day_order = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    avail_days = [d for d in day_order if d in set(work_df["Day"].dropna().tolist())] or day_order
    sel_days = g1.multiselect("Day of Week", avail_days, default=avail_days)
    all_weeks = sorted(work_df["Week"].dropna().unique().tolist(), key=lambda w: int(w.split()[-1]) if w.split()[-1].isdigit() else 999)
    sel_weeks = g2.multiselect("Week of Season", all_weeks, default=all_weeks)
    min_d = valid_dates[0] if valid_dates else date.today()
    max_d = valid_dates[-1] if valid_dates else date.today()
    if preset == "Upcoming 7 Days":
        today_d = date.today()
        start_default = max(min_d, min(today_d, max_d))
        end_default = min(max_d, start_default + timedelta(days=7))
    else:
        start_default, end_default = min_d, max_d
    sel_start = g3.date_input("From Date", value=start_default, min_value=min_d, max_value=max_d)
    sel_end = g4.date_input("To Date", value=end_default, min_value=min_d, max_value=max_d)

    filtered = work_df[
        work_df["League"].isin(sel_divs)
        & work_df["Type"].isin(sel_types)
        & work_df["Field"].isin(sel_fields)
        & work_df["Day"].isin(sel_days)
        & work_df["Week"].isin(sel_weeks)
        & (work_df["_date"] >= sel_start)
        & (work_df["_date"] <= sel_end)
    ].copy()
    if sel_team != "All Teams":
        filtered = filtered[(filtered["Home"] == sel_team) | (filtered["Away"] == sel_team)]
    display_df = filtered.drop(columns=["_date"], errors="ignore")
    st.session_state["builder_filtered_df"] = display_df
    summary_parts = []
    summary_parts.append("All Divisions" if len(sel_divs) == len(all_divs) else ", ".join(sel_divs) or "No Divisions")
    if sel_team != "All Teams":
        summary_parts.append(sel_team)
    if len(sel_fields) < len(all_fields):
        summary_parts.append(f"{len(sel_fields)} field(s)")
    summary_parts.append(", ".join(sel_types) if sel_types else "No Types")
    st.session_state["builder_filter_summary"] = " · ".join(summary_parts) + f" ({len(display_df)} total)"

    sub_master, sub_today, sub_team = st.tabs(["Master Schedule", "Upcoming / Date View", "Team Summary"])
    with sub_master:
        st.caption(f"Showing {len(display_df)} event(s)")
        st.dataframe(display_df, width="stretch", hide_index=True)

    with sub_today:
        avail_dates = sorted(sched_df["Date"].unique().tolist())
        pick_d = st.selectbox("Select Game Day", avail_dates, index=0)
        day_df = sched_df[(sched_df["Date"] == pick_d) & (sched_df["Type"].isin(["Game", "Practice", "Scrimmage", "Exhibition"]))]
        st.dataframe(day_df, width="stretch", hide_index=True)

    with sub_team:
        if sel_team == "All Teams":
            st.info("Pick a specific team in the filter above to inspect its full season timeline.")
        else:
            st.markdown(f"#### {sel_team} — {len(display_df)} event(s)")
            st.dataframe(display_df, width="stretch", hide_index=True)

    st.divider()
    ics_fname = build_ics_filename(
        cfg.season_label,
        sel_divs=sel_divs,
        all_divs=all_divs,
        sel_team=sel_team,
        sel_types=sel_types,
        sel_weeks=sel_weeks,
        all_weeks=all_weeks,
    )
    cal_title = f"{cfg.league_name} {cfg.season_label}" + (f" — {sel_team}" if sel_team != "All Teams" else "")
    ics_bytes = export_ics_bytes(display_df, calendar_name=cal_title, tz_name="America/Chicago", config=cfg)

    csv_fname = build_csv_filename({
        "season_label": cfg.season_label,
        "sel_divs": sel_divs,
        "all_divs": all_divs,
        "sel_team": sel_team,
        "sel_types": sel_types,
        "sel_weeks": sel_weeks,
        "all_weeks": all_weeks,
        "sel_fields": sel_fields,
        "all_fields": all_fields,
    })

    json_filters = {
        "season_label": cfg.season_label,
        "sel_divs": sel_divs,
        "all_divs": all_divs,
        "sel_team": sel_team,
        "sel_types": sel_types,
        "sel_weeks": sel_weeks,
        "all_weeks": all_weeks,
        "sel_fields": sel_fields,
        "all_fields": all_fields,
    }
    json_fname = build_json_filename(json_filters)
    website_json = export_bll_website_json(display_df, config=cfg)

    with st.container(key="builder_exports_row"):
        e1, e2, e3, e4, e5 = st.columns(5, gap="small")
    confirmed_download_button(e1, 'schedule_export',
        "Export Filtered View to Calendar (.ics)",
        data=ics_bytes,
        file_name=ics_fname,
        mime="text/calendar",
        type="primary",
        width="stretch",
    )
    confirmed_download_button(e2, 'schedule_export',
        "Download Filtered CSV (.csv)",
        data=export_schedule_csv(display_df),
        file_name=csv_fname,
        mime="text/csv",
        type="primary",
        width="stretch",
    )
    confirmed_download_button(e3, 'schedule_export',
        "Download Full Season CSV",
        data=export_schedule_csv(sched_df),
        file_name=f"{cfg.season_label.replace(' ', '_')}_Schedule.csv",
        mime="text/csv",
        width="stretch",
    )
    confirmed_download_button(e4, 'schedule_export',
        "Download Multi-Sheet Excel (.xlsx)",
        data=export_schedule_excel(sched_df, cfg),
        file_name=f"{cfg.season_label.replace(' ', '_')}_Schedule.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        width="stretch",
    )
    confirmed_download_button(e5, 'schedule_export',
        "Download BLL Website JSON (.json)",
        data=website_json.encode("utf-8"),
        file_name=json_fname,
        mime="application/json",
        width="stretch",
    )
    render_action_confirmation("schedule_export", show_title=False)
    st.caption(
        "The BLL Website JSON matches the `bellairell.org/schedule/` WordPress JSON format "
        "(`const data=[...]`) for the current filtered view, or the full season when no filters are set. "
        "Paste it into the schedule page block to publish."
    )
    with st.expander("How to import .ics into Google Calendar, Outlook & Apple iCal"):
        st.markdown(
            "- **Google Calendar:** Open Settings → *Import & export* → select the `.ics` file → choose a calendar → *Import*.\n"
            "- **Microsoft Outlook:** Open Calendar → *Add calendar* → *Upload from file* → select the `.ics` file.\n"
            "- **Apple Calendar (iCal / iPhone / Mac):** Double-click (or tap) the `.ics` file to add all filtered events directly."
        )


def _render_rainout_tab() -> None:
    cfg: SeasonConfig = st.session_state["season_config"]
    sched_df: pd.DataFrame | None = st.session_state.get("schedule_df")
    if sched_df is None or sched_df.empty:
        st.info("Generate a schedule first to use the Rainout Rescheduler.")
        return

    st.subheader("Rainout Rescheduler — Minimal-Disruption Engine")
    st.caption(
        "All completed events on or before the As-Of Date are locked 100% into the solver math. "
        "Minimal-Disruption Re-Solve restores full-season parity while affecting the fewest teams and moving the fewest future events possible."
    )

    active = sched_df[sched_df["Type"].isin(["Game", "Practice", "Scrimmage", "Exhibition"])].copy()
    all_dates = sorted(active["Date"].unique().tolist())
    default_idx = min(len(all_dates) // 2, len(all_dates) - 1) if all_dates else 0

    c1, c2 = st.columns(2)
    as_of_d = c1.selectbox("Rainout / As-Of Date", all_dates, index=default_idx)
    mode = c2.radio(
        "Rescheduling Mode",
        ["Minimal-Disruption Re-Solve (Recommended)", "Surgical Makeup (Open Slots Only)"],
        horizontal=True,
    )

    same_day_idxs = active[active["Date"] == as_of_d].index.tolist()
    label_map = {
        idx: f"#{idx} | {r['Date']} {r['Time']} | {r['Field']} | {r['League']} {r['Type']}: {r['Home']}"
        + (f" vs {r['Away']}" if r["Away"] else "")
        for idx, r in active.iterrows()
    }
    rained_out_idxs = st.multiselect(
        "Select Rained-Out Events",
        options=list(label_map.keys()),
        default=same_day_idxs,
        format_func=lambda i: label_map[i],
    )
    allow_flex = st.checkbox("Allow ordered soft/flex constraints if needed to solve", value=True)

    if mode.startswith("Minimal-Disruption"):
        if (st.button("Preview Minimal-Disruption Re-Solve", type="primary", **_write_options(message=auth.READ_ONLY_MESSAGE)) and not _read_only()):
            if not rained_out_idxs:
                st.warning("Select at least one rained-out event.")
            else:
                with st.spinner("Solving minimal-disruption remaining season..."):
                    try:
                        new_df, rep = reoptimize_minimal_disruption(
                            cfg,
                            sched_df,
                            rained_out_idxs,
                            as_of_date=as_of_d,
                            allow_flex=allow_flex,
                            time_limit_sec=45.0,
                        )
                        st.session_state["rainout_preview"] = (new_df, rep)
                        confirm_action("rainout_preview", "Rainout preview complete",
                                       f"{rep['status']} · {rep['events_moved_count']} future event(s) moved · {rep['teams_affected_count']} team(s) affected", prefix="Last run")
                    except Exception as exc:
                        st.error(f"Rainout re-solve failed: {exc}")
                        confirm_action("rainout_preview", "Rainout preview failed", str(exc), level="error", prefix="Last run")

        render_action_confirmation("rainout_preview", "rainout_apply")
        if st.session_state.get("rainout_preview") is not None:
            new_df, rep = st.session_state["rainout_preview"]
            st.success(f"Solved ({rep['status']}) in {rep['solve_seconds']:.2f}s")
            m1, m2, m3, m4, m5, m6 = st.columns(6)
            m1.metric("Completed Locked", rep["completed_locked"])
            m2.metric("Rained Out", rep["rained_out_count"])
            m3.metric("Total Teams Affected", rep["teams_affected_count"])
            m4.metric("Bystander Teams Affected", rep["bystander_teams_affected_count"])
            m5.metric("Future Events Unchanged", rep["events_unchanged_count"])
            m6.metric("Future Events Moved", rep["events_moved_count"])
            # Games vs practices breakdown (rainouts prefer moving practices over games)
            b1, b2, _b3 = st.columns([1, 1, 4])
            b1.metric("Games Moved", rep.get("games_moved_count", 0))
            b2.metric("Practices Moved", rep.get("practices_moved_count", 0))
            st.caption(
                "Rainout re-solves prefer to move and change practices rather than games, "
                "so games stay put whenever a practice can absorb the change."
            )

            if rep["flex_levers_used"]:
                st.warning("Flex levers used: " + ", ".join(rep["flex_levers_used"]))

            st.markdown("#### Exact Before / After Change Diff")
            st.dataframe(rep["moved_events_df"], width="stretch", hide_index=True)

            if (st.button("Apply Rescheduled Plan to Active Schedule", type="primary", **_write_options(message=auth.READ_ONLY_MESSAGE)) and not _read_only()):
                st.session_state["schedule_df"] = new_df
                st.session_state["last_rainout_report"] = rep
                st.session_state["last_rainout_as_of"] = as_of_d
                st.session_state["rainout_preview"] = None
                _log_audit(
                    "rainout_rescheduled",
                    f"Applied minimal-disruption rainout re-solve (as of {as_of_d}): {rep['rained_out_count']} rained out, {rep['teams_affected_count']} team(s) affected, {rep['events_moved_count']} future event(s) moved.",
                    {
                        "as_of_date": str(as_of_d),
                        "rained_out_count": rep["rained_out_count"],
                        "teams_affected": rep["teams_affected_list"],
                        "events_moved_count": rep["events_moved_count"],
                        "flex_levers_used": rep["flex_levers_used"],
                    },
                )
                st.success("Applied rescheduled plan!")
                confirm_action("rainout_apply", "Rescheduled plan applied", f"{rep['events_moved_count']} future event(s) moved.")
                st.rerun()
    else:
        if (st.button("Find Surgical Makeup Slots", type="primary", **_write_options(message=auth.READ_ONLY_MESSAGE)) and not _read_only()):
            if not rained_out_idxs:
                st.warning("Select at least one rained-out event.")
            else:
                cands = find_surgical_makeups(cfg, sched_df, rained_out_idxs, as_of_date=as_of_d, allow_overflow=allow_flex)
                st.session_state["surgical_cands"] = cands
                found_count = sum(1 for candidates in cands.values() if not candidates.empty)
                confirm_action("rainout_surgical", "Makeup slot search complete", f"Found slots for {found_count} of {len(cands)} event(s).", prefix="Last run")

        render_action_confirmation("rainout_surgical", "rainout_apply")
        if st.session_state.get("surgical_cands"):
            cands = st.session_state["surgical_cands"]
            chosen_moves: Dict[int, Dict[str, Any]] = {}
            for idx, cdf in cands.items():
                st.markdown(f"**{label_map.get(idx, idx)}**")
                if cdf.empty:
                    st.warning("No legal open slot found — switch to Minimal-Disruption Re-Solve.")
                else:
                    opts = [
                        f"{r['Date']} ({r['Day']}) {r['Time']} @ {r['Field']}" + (" [Overflow]" if r["Overflow"] else "")
                        for _, r in cdf.iterrows()
                    ]
                    sel = st.selectbox(f"Makeup slot for #{idx}", opts, key=f"surg_sel_{idx}")
                    sel_row = cdf.iloc[opts.index(sel)]
                    chosen_moves[idx] = sel_row.to_dict()
            if chosen_moves and (st.button("Apply Selected Surgical Makeups", type="primary", **_write_options(message=auth.READ_ONLY_MESSAGE)) and not _read_only()):
                st.session_state["schedule_df"] = apply_surgical_makeups(sched_df, cfg, chosen_moves)
                st.session_state["surgical_cands"] = None
                _log_audit(
                    "rainout_rescheduled",
                    f"Applied {len(chosen_moves)} surgical makeup(s) (as of {as_of_d}).",
                    {"as_of_date": str(as_of_d), "surgical_moves": len(chosen_moves)},
                )
                st.success("Surgical makeups applied!")
                confirm_action("rainout_apply", "Surgical makeups applied", f"{len(chosen_moves)} makeup(s) applied.")
                st.rerun()

    active_rep = (
        st.session_state["rainout_preview"][1]
        if st.session_state.get("rainout_preview") is not None
        else st.session_state.get("last_rainout_report")
    )
    ui_tabs.render_rainout_notifications_panel(
        season_id=_active_season_id(),
        cfg=cfg,
        disruption_report=active_rep,
        as_of_date=st.session_state.get("last_rainout_as_of") or as_of_d,
        log_audit=_log_audit,
    )



# ---------------------------------------------------------------------------
# Authentication, shared seasons, and admin panel
# ---------------------------------------------------------------------------

BELLAIRE_RED = "#ED2D3A"



def _cookie_script(token: str, max_age: int) -> str:
    safe = "".join(ch for ch in token if ch.isalnum() or ch in "-_.")
    return (
        "<script>(function(){try{var d=window.parent&&window.parent!==window?window.parent.document:document;"
        "var secure=(window.parent&&window.parent.location?window.parent.location.protocol:location.protocol)==='https:'?'; Secure':'';"
        "d.cookie='bll_session=" + safe + "; Path=/; Max-Age=" + str(int(max_age)) + "; SameSite=Lax'+secure;"
        "}catch(e){}})();</script>"
    )


def _write_session_cookie(token: str, max_age: int) -> None:
    script = _cookie_script(token, max_age)
    try:
        import inspect
        if "unsafe_allow_javascript" in inspect.signature(st.html).parameters:
            st.html(script, unsafe_allow_javascript=True)
        else:
            import streamlit.components.v1 as components
            components.html(script, height=0)
    except Exception:
        logging.getLogger(__name__).exception("Could not update the login cookie")


def _read_session_cookie() -> str:
    try:
        cookies = getattr(st.context, "cookies", None)
        if cookies is None:
            return ""
        return str(cookies.get("bll_session") or "")
    except Exception:
        return ""


def _remember_login(user: Dict[str, Any]) -> None:
    st.session_state["auth_user"] = user
    st.session_state.pop("_logged_out", None)
    try:
        st.session_state["_pending_session_token"] = auth.create_session_token(user)
    except Exception:
        logging.getLogger(__name__).exception("Could not create login cookie")


def _current_user() -> Dict[str, Any]:
    return st.session_state.get("auth_user") or {}


def _user_label(user: Dict[str, Any]) -> str:
    return user.get("email") or user.get("name") or "unknown"


def _login_card_header(subtitle: str) -> None:
    import html

    branding = _current_branding()
    brand_color = branding.get("brand_color") or storage.DEFAULT_BRAND_COLOR
    corner = _branding_corner_icon(branding)
    league_logo = _branding_league_logo(branding)
    left, center, right = st.columns([1, 1.4, 1], vertical_alignment="top")
    with left:
        if corner is not None:
            _render_brand_src(corner[0], "bll-app-icon", corner[1], "left")
    with center:
        st.markdown(
            f"""
            <div style="text-align:center; margin-top: 8px; margin-bottom: 10px;">
              <div style="height:5px; background:{brand_color}; border-radius:3px; margin: 0 0 12px 0;"></div>
              <h2 style="margin:0; color:#1f1f1f; font-family:'Oswald', 'Arial Narrow', sans-serif; font-weight:500; letter-spacing:0.02em;">{html.escape(str(branding['league_name']))}</h2>
              <p style="margin:2px 0 0 0; color:{brand_color}; font-weight:600;">Scheduling Engine</p>
              <p style="margin:6px 0 0 0; color:#666;">{subtitle}</p>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with right:
        if league_logo is not None:
            _render_brand_src(league_logo[0], "bll-seal", league_logo[1], "right")


def _render_first_run_setup() -> None:
    _login_card_header("First-time setup: create the initial Admin account")
    c1, c2, c3 = st.columns([1, 1.4, 1])
    with c2:
        st.info(
            "No user accounts exist yet. Create the initial **Admin** account below. "
            "The admin can then add the other authorized BLL users from the **Admin** tab."
        )
        with st.form("bll_first_run_form"):
            name = st.text_input("Your Name")
            email = st.text_input("Admin Email")
            pw1 = st.text_input("Password", type="password", help=f"At least {auth.MIN_PASSWORD_LENGTH} characters.")
            pw2 = st.text_input("Confirm Password", type="password")
            submitted = st.form_submit_button("Create Initial Admin Account", type="primary", width="stretch")
        if submitted:
            if pw1 != pw2:
                st.error("Passwords do not match.")
                return
            try:
                auth.create_initial_admin(email, name, pw1)
                user = auth.authenticate(email, pw1)
            except AuthError as exc:
                st.error(str(exc))
                return
            if user:
                _remember_login(user)
                st.rerun()


def _render_login() -> None:
    _login_card_header("Authorized users only — please sign in")
    c1, c2, c3 = st.columns([1, 1.4, 1])
    with c2:
        with st.form("bll_login_form"):
            email = st.text_input("Email")
            password = st.text_input("Password", type="password")
            submitted = st.form_submit_button("Sign In", type="primary", width="stretch")
        if submitted:
            user = auth.authenticate(email, password)
            if user is None:
                st.error("Invalid email or password, or this account is inactive.")
            else:
                _remember_login(user)
                st.rerun()
        st.caption("Forgot your password? Ask a BLL scheduler admin to reset it.")


def _require_login() -> bool:
    """Gate the app. Returns True if the main dashboard may render."""
    if auth.auth_disabled():
        if "auth_user" not in st.session_state:
            st.session_state["auth_user"] = {
                "email": "local-dev",
                "name": "Local Developer",
                "role": "admin",
                "active": True,
                "auth_disabled": True,
            }
        return True

    try:
        auth.ensure_bootstrap_admin()
    except AuthError as exc:
        st.error(f"Initial admin could not be created from BLL_ADMIN_EMAIL / BLL_ADMIN_PASSWORD: {exc}")

    if "auth_user" not in st.session_state and not st.session_state.get("_logged_out"):
        restored = auth.verify_session_token(_read_session_cookie())
        if restored:
            st.session_state["auth_user"] = restored

    user = st.session_state.get("auth_user")
    if user:
        fresh = auth.get_user(user.get("email", ""))
        if fresh is None or not fresh.get("active", False):
            st.session_state.pop("auth_user", None)
            st.warning("Your session ended because this account was removed or deactivated.")
        else:
            st.session_state["auth_user"] = fresh
            pending = st.session_state.pop("_pending_session_token", None)
            if pending:
                _write_session_cookie(str(pending), auth.SESSION_MAX_AGE_SECONDS)
            elif not _read_session_cookie():
                try:
                    _write_session_cookie(auth.create_session_token(fresh), auth.SESSION_MAX_AGE_SECONDS)
                except Exception:
                    pass
            return True

    if st.session_state.pop("_clear_session_cookie", False):
        _write_session_cookie("", 0)
    if not auth.users_exist():
        _render_first_run_setup()
    else:
        _render_login()
    return False


def _apply_shared_season(season_id: str) -> Dict[str, Any]:
    state = storage.load_season_state(season_id)
    meta = state["metadata"]
    st.session_state["season_config"] = state["config"]
    df = state["schedule_df"]
    st.session_state["schedule_df"] = df if df is not None and not df.empty else None
    st.session_state["solve_result"] = None
    st.session_state["rainout_preview"] = None
    st.session_state["surgical_cands"] = None
    st.session_state["loaded_shared_season"] = season_id
    st.session_state["config_source"] = (
        f"Shared season '{season_id}' (saved by {meta.get('saved_by') or 'unknown'}, v{meta.get('version', 1)})"
    )
    return state


def _autoload_active_shared_season() -> None:
    """On a new session, open the league's active shared season so everyone sees the same live schedule."""
    if st.session_state.get("_shared_autoload_done"):
        return
    st.session_state["_shared_autoload_done"] = True
    try:
        active = storage.get_active_season_id()
        if active:
            _apply_shared_season(active)
    except Exception as exc:  # never block the app on a bad saved file
        st.session_state["_shared_autoload_error"] = str(exc)


def _render_sidebar_account() -> None:
    user = _current_user()
    role = str(user.get("role", "scheduler"))
    st.markdown(f"Signed in as **{user.get('name') or user.get('email')}**  \nRole: **{"Read Only" if role == "read_only" else role.capitalize()}**")
    if user.get("auth_disabled"):
        st.caption("Authentication disabled (BLL_AUTH_DISABLED=1) — local development mode.")
    elif st.button("Sign Out", width="stretch"):
        for k in ("auth_user", "_shared_autoload_done", "loaded_shared_season", "_pending_session_token"):
            st.session_state.pop(k, None)
        st.session_state["_logged_out"] = True
        st.session_state["_clear_session_cookie"] = True
        st.rerun()


def _render_sidebar_shared_seasons(show_divider: bool = True) -> None:
    if st.session_state.get("_shared_autoload_error"):
        st.warning(f"Could not auto-load the active shared season: {st.session_state['_shared_autoload_error']}")
    try:
        saved = storage.list_saved_seasons()
        active = storage.get_active_season_id()
    except Exception as exc:
        st.error(f"Shared storage unavailable: {exc}")
        return

    with st.container(key="builder_top_cards"):
        c_sel, c_act, c_sav = st.columns(3, gap="small")
        sel = None
        with c_sel:
            with st.container(border=True, key="builder_saved_select_card"):
                st.subheader("Official & Saved Schedules")
                if saved:
                    ids = [s["season_id"] for s in saved]
                    labels = {
                        s["season_id"]: f"{s['season_id']}" + (" (active)" if s["season_id"] == active else "")
                        for s in saved
                    }
                    default_idx = ids.index(active) if active in ids else 0
                    sel = st.selectbox("Official & saved schedules", ids, index=default_idx, format_func=lambda i: labels[i])
                    chosen = next(s for s in saved if s["season_id"] == sel)
                    st.caption(
                        f"v{chosen.get('version', 1)} · {chosen.get('saved_by') or 'unknown'} · "
                        + (f"saved {audit.format_central_prevailing_time(chosen.get('saved_at'), 'short')} · " if chosen.get("saved_at") else "")
                        + f"{chosen.get('backups', 0)} backup(s)"
                        + (f" · {chosen.get('note')}" if chosen.get("note") else "")
                    )
                else:
                    st.caption("No shared seasons saved yet.")

        with c_act:
            with st.container(border=True, key="builder_saved_actions_card"):
                st.subheader("Schedule Status & Load")
                st.markdown(
                    "<div class='bll-sidebar-note'>The <b>Active</b> schedule is the Prevailing Official Schedule "
                    "and opens automatically for everyone.</div>",
                    unsafe_allow_html=True,
                )
                if saved and sel is not None:
                    with st.container(key="shared_season_actions"):
                        b1, b2 = st.columns(2, gap="small")
                    if b1.button("Load", width="stretch", key="shared_load_btn"):
                        try:
                            _apply_shared_season(sel)
                            confirm_action("shared_load", "Schedule loaded", str(sel))
                            st.rerun()
                        except (StorageError, Exception) as exc:
                            st.error(f"Load failed: {exc}")
                            confirm_action("shared_load", "Load failed", str(exc), level="error")
                    if (b2.button(
                        "Make Active",
                        type="primary",
                        width="stretch",
                        key="shared_active_btn",
                        **_write_options(message=auth.READ_ONLY_MESSAGE, help="New sessions open the Prevailing Official Schedule automatically.", preserve_help=True),
                    ) and not _read_only()):
                        try:
                            storage.set_active_season_id(sel)
                            confirm_action("shared_load", "Official schedule set", f"{sel} is now the Prevailing Official Schedule.")
                            st.rerun()
                        except Exception as exc:
                            st.error(f"Could not set active season: {exc}")
                            confirm_action("shared_load", "Could not set official schedule", str(exc), level="error")
                else:
                    st.caption("Save a schedule to load or mark it Active.")
                render_action_confirmation("shared_load")

        with c_sav:
            with st.container(border=True, key="builder_saved_save_card"):
                st.subheader("Save Current Schedule")
                with st.expander("Save Current Schedule", expanded=False):
                    cfg_now: SeasonConfig = st.session_state["season_config"]
                    default_name = st.session_state.get("loaded_shared_season") or cfg_now.season_label
                    name = st.text_input("Season name", value=str(default_name), key="shared_save_name", disabled=_read_only())
                    note = st.text_input(
                        "Note (optional)",
                        value="",
                        key="shared_save_note",
                        placeholder="e.g. Rainout reschedule for Oct 10",
                        disabled=_read_only(),
                    )
                    make_active = st.checkbox(
                        "Make this the Prevailing Official Schedule (Active)",
                        value=True,
                        key="shared_save_active",
                        disabled=_read_only(),
                    )
                    st.caption("Saving over an existing season keeps the previous version as a backup.")
                    if (st.button("Save Schedule", type="primary", width="stretch", key="shared_save_btn", **_write_options(message=auth.READ_ONLY_MESSAGE)) and not _read_only()):
                        try:
                            sid = storage.slugify_season_id(name)
                            meta = storage.save_season_state(
                                sid,
                                cfg_now,
                                st.session_state.get("schedule_df"),
                                saved_by=_user_label(_current_user()),
                                note=note,
                            )
                            if make_active:
                                storage.set_active_season_id(sid)
                            else:
                                try:
                                    storage.archive_season_template(
                                        cfg_now,
                                        archived_by=_user_label(_current_user()),
                                        is_official=False,
                                    )
                                except Exception:
                                    pass
                            st.session_state["loaded_shared_season"] = sid
                            _log_audit(
                                "season_saved",
                                f"Saved shared season '{sid}' v{meta['version']} (guidelines: {meta.get('guidelines_version', '')}).",
                                {
                                    "season_id": sid,
                                    "version": meta["version"],
                                    "guidelines_version": meta.get("guidelines_version", ""),
                                    "note": note,
                                },
                            )
                            st.success(f"Saved shared season '{sid}' (v{meta['version']}).")
                            confirm_action("shared_save", "Schedule saved",
                                           f"{sid} · v{meta['version']}" + (" · Prevailing Official Schedule" if make_active else ""))
                        except Exception as exc:
                            st.error(f"Save failed: {exc}")
                            confirm_action("shared_save", "Save failed", str(exc), level="error")
                render_action_confirmation("shared_save")
    if show_divider:
        st.divider()


def _branding_preview(slot, caption_none: str) -> None:
    if slot is None:
        st.markdown(
            f'<div class="bll-admin-thumb bll-admin-thumb-empty" title="{html.escape(caption_none, quote=True)}">'
            f'{html.escape("None")}</div>',
            unsafe_allow_html=True,
        )
        return
    st.markdown(
        f'<div class="bll-admin-thumb"><img src="{slot[0]}" alt="{html.escape(slot[1], quote=True)}" /></div>',
        unsafe_allow_html=True,
    )


def _set_session_league_name(name: str) -> None:
    cfg = st.session_state.get("season_config")
    name = str(name or "").strip()
    if cfg is None or not name or str(cfg.league_name) == name:
        return
    st.session_state["season_config"] = SeasonConfig.from_dict({**cfg.to_dict(), "league_name": name})


def _bump_branding_uploaders() -> None:
    st.session_state["_branding_upload_nonce"] = int(st.session_state.get("_branding_upload_nonce", 0)) + 1
    for k in ("admin_brand_league_name", "admin_brand_color"):
        st.session_state.pop(k, None)


def _render_admin_branding_card() -> None:
    b = _current_branding()
    nonce = int(st.session_state.get("_branding_upload_nonce", 0))
    with st.container(border=True, key="admin_branding_card"):
        st.subheader("League Branding")
        st.caption("Applies to the login page and every tab once saved.")
        c1, c2, c3 = st.columns([1.1, 1, 1], gap="small")
        with c1:
            with st.container(horizontal=True, wrap=False, gap="small", key="admin_brand_identity"):
                name = st.text_input(
                    "League Name", value=b["league_name"], key="admin_brand_league_name",
                    help="Appears on the login page, the upper-left sidebar, and the page header.",
                )
                color = st.color_picker("Brand Color", value=b["brand_color"], key="admin_brand_color")
            with st.container(horizontal=True, wrap=False, gap="small", key="admin_brand_actions"):
                save = st.button("Save Branding", type="primary", key="admin_save_branding", width="stretch")
                reset = st.button("Reset", key="admin_reset_branding", width="stretch")

        def logo_controls(slot, key, preview, none_text, label, help_text):
            with st.container(horizontal=True, wrap=False, vertical_alignment="center", gap="small",
                              key=f"admin_{key}_controls"):
                _branding_preview(preview, none_text)
                uploaded = st.file_uploader(
                    label, type=["png", "jpg", "jpeg", "webp"],
                    key=f"{slot}_{nonce}", label_visibility="collapsed", help=help_text,
                )
                clear = st.button("Clear", key=f"admin_clear_{key}")
            return uploaded, clear

        with c2:
            st.markdown('<h5 class="bll-minor-title">League Logo</h5>', unsafe_allow_html=True)
            logo_file, clear_logo = logo_controls(
                "admin_league_logo_upload", "league_logo", _branding_league_logo(b),
                "No league logo (hidden).", "League Logo", "PNG, JPG, or WEBP.",
            )
        with c3:
            st.markdown('<h5 class="bll-minor-title">Upper-Left Corner Icon (optional)</h5>', unsafe_allow_html=True)
            icon_file, clear_icon = logo_controls(
                "admin_corner_icon_upload", "corner_icon", _branding_corner_icon(b),
                "No upper-left icon.", "Corner / App Icon",
                "PNG, JPG, or WEBP. Replaces the upper-left icon on the login page and every tab. "
                "Leave cleared to show no upper-left icon.",
            )

    who = _user_label(_current_user())
    try:
        if clear_logo:
            storage.save_league_branding(clear_league_logo=True, current_league_name=b["league_name"], updated_by=who)
            _log_audit("branding_updated", "Cleared the League Logo.", {"slot": "league_logo", "mode": "none"})
            confirm_action("branding", "League Branding", "League Logo cleared.")
            _bump_branding_uploaders()
            st.rerun()
        if clear_icon:
            storage.save_league_branding(clear_corner_icon=True, current_league_name=b["league_name"], updated_by=who)
            _log_audit("branding_updated", "Cleared the upper-left Corner / App Icon.", {"slot": "corner_icon", "mode": "none"})
            confirm_action("branding", "League Branding", "Upper-left Corner / App Icon cleared.")
            _bump_branding_uploaders()
            st.rerun()
        if save:
            new_name = str(name or "").strip() or b["league_name"]
            saved = storage.save_league_branding(
                league_name=new_name,
                brand_color=color,
                league_logo_bytes=logo_file.getvalue() if logo_file is not None else None,
                league_logo_mime=getattr(logo_file, "type", None) if logo_file is not None else None,
                corner_icon_bytes=icon_file.getvalue() if icon_file is not None else None,
                corner_icon_mime=getattr(icon_file, "type", None) if icon_file is not None else None,
                current_league_name=b["league_name"],
                updated_by=who,
            )
            _set_session_league_name(saved["league_name"])
            _log_audit(
                "branding_updated",
                f"Saved League Branding for {saved['league_name']}.",
                {
                    "league_name": saved["league_name"],
                    "brand_color": saved["brand_color"],
                    "league_logo_mode": saved["league_logo_mode"],
                    "corner_icon_mode": saved["corner_icon_mode"],
                },
            )
            _bump_branding_uploaders()
            st.session_state["_branding_flash"] = "League Branding saved."
            confirm_action("branding", "League Branding saved", str(saved["league_name"]))
            st.rerun()
        if reset:
            previous = storage.reset_league_branding()
            baseline = previous.get("baseline_league_name") or ""
            if baseline:
                _set_session_league_name(baseline)
            _log_audit("branding_updated", "Reset League Branding to the default BLL branding.", {"reset": True})
            _bump_branding_uploaders()
            st.session_state["_branding_flash"] = "League Branding reset to the default BLL branding."
            confirm_action("branding", "League Branding reset", "Default BLL branding restored.")
            st.rerun()
    except StorageError as exc:
        st.error(str(exc))
    flash = st.session_state.pop("_branding_flash", None)
    if flash:
        st.success(flash)
    render_action_confirmation("branding")


def _render_admin_tab() -> None:
    me = _current_user()
    if me.get("role") != "admin":
        st.error("Admin access required.")
        return
    with st.container(key="admin_tab_scope"):
        _render_admin_tab_content(me)


def _render_admin_tab_content(me: Dict[str, Any]) -> None:
    if me.get("role") != "admin":
        st.error("Admin access required.")
        return
    _render_admin_branding_card()
    with st.container(border=True, key="admin_users_card"):
        st.subheader("Admin — Authorized BLL Users")
        st.caption("Users allowed to sign in. Passwords are stored only as salted PBKDF2-SHA256 hashes.")
        if me.get("auth_disabled"):
            st.info("Authentication is disabled in this local session (BLL_AUTH_DISABLED=1). "
                    "Accounts managed here apply when the app runs with authentication enabled.")

        users = auth.list_users()
        if users:
            st.dataframe(
                pd.DataFrame([
                    {
                        "Email": u["email"],
                        "Name": u["name"],
                        "Role": auth.role_label(u["role"]),
                        "Active": u["active"],
                        "Created (CPT)": audit.format_central_prevailing_time(u["created_at"]),
                        "Last Login (CPT)": audit.format_central_prevailing_time(u["last_login_at"]) or "—",
                    }
                    for u in users
                ]),
                width="stretch",
                hide_index=True,
                row_height=26,
                key="admin_users_table",
            )
        else:
            st.info("No user accounts yet.")

    emails = [u["email"] for u in users]
    col_add, col_reset, col_toggle, col_delete = st.columns(4, gap="small")
    with col_add:
        with st.container(border=True, key="admin_add_user_card"):
            st.markdown("#### Add Authorized User")
            with st.form("admin_add_user", clear_on_submit=True, border=False):
                new_email = st.text_input("Email")
                new_name = st.text_input("Name")
                new_pw = st.text_input("Temporary Password", type="password",
                                       help=f"Temporary password: at least {auth.MIN_PASSWORD_LENGTH} characters.")
                new_role = st.selectbox("Role", ["scheduler", "read_only", "admin"], format_func=auth.role_label)
                if st.form_submit_button("Add User", type="primary", width="stretch"):
                    try:
                        auth.create_user(new_email, new_name, new_pw, new_role)
                        _log_audit("user_managed", f"Added user {auth.normalize_email(new_email)} ({new_role}).", {"op": "add", "target": auth.normalize_email(new_email), "role": new_role})
                        st.success(f"Added {auth.normalize_email(new_email)} as {auth.role_label(new_role)}.")
                        confirm_action("admin_add_user", "User added", f"{auth.normalize_email(new_email)} · {auth.role_label(new_role)}")
                        st.rerun()
                    except AuthError as exc:
                        st.error(str(exc))
            render_action_confirmation("admin_add_user")

    if not users:
        return

    with col_reset:
        with st.container(border=True, key="admin_reset_pw_card"):
            st.markdown("#### Reset a Password")
            with st.form("admin_reset_pw", clear_on_submit=True, border=False):
                target = st.selectbox("User", emails, key="admin_reset_target")
                pw = st.text_input("New Password", type="password")
                if st.form_submit_button("Reset Password", width="stretch"):
                    try:
                        auth.reset_password(target, pw)
                        _log_audit("user_managed", f"Reset password for {target}.", {"op": "reset_password", "target": target})
                        st.success(f"Password reset for {target}.")
                        confirm_action("admin_reset_password", "Password reset", str(target))
                    except AuthError as exc:
                        st.error(str(exc))
            render_action_confirmation("admin_reset_password")

    with col_toggle:
        with st.container(border=True, key="admin_active_card"):
            st.markdown("#### Activate / Deactivate")
            target2 = st.selectbox("User", emails, key="admin_active_target")
            rec = next(u for u in users if u["email"] == target2)
            st.caption(f"Currently **{'active' if rec['active'] else 'inactive'}** · role **{auth.role_label(rec['role'])}**")
            label = "Deactivate User" if rec["active"] else "Activate User"
            if st.button(label, key="admin_active_btn", width="stretch"):
                try:
                    auth.set_user_active(target2, not rec["active"])
                    _log_audit("user_managed", f"Set user {target2} active={not rec['active']}.", {"op": "toggle_active", "target": target2, "active": not rec["active"]})
                    confirm_action("admin_active_user", "User deactivated" if rec["active"] else "User activated", str(target2))
                    st.rerun()
                except AuthError as exc:
                    st.error(str(exc))
            render_action_confirmation("admin_active_user")

    with col_delete:
        with st.container(border=True, key="admin_delete_card"):
            st.markdown("#### Remove a User")
            target3 = st.selectbox("User", emails, key="admin_delete_target")
            confirm = st.checkbox("Confirm removal", key="admin_delete_confirm")
            if st.button("Remove User", key="admin_delete_btn", disabled=not confirm, width="stretch"):
                try:
                    auth.delete_user(target3)
                    _log_audit("user_managed", f"Removed user {target3}.", {"op": "delete", "target": target3})
                    st.success(f"Removed {target3}.")
                    confirm_action("admin_remove_user", "User removed", str(target3))
                    st.rerun()
                except AuthError as exc:
                    st.error(str(exc))
            render_action_confirmation("admin_remove_user")


def _page_icon():
    """Load the app icon independently of the current working directory."""
    for filename in ("favicon.png", "bll-app-icon.png"):
        path = REPO_ROOT / "static" / filename
        try:
            if path.is_file():
                from PIL import Image
                with Image.open(path) as im:
                    return im.copy()
        except (OSError, ValueError, ImportError):
            continue
    return "⚾"


def _inject_home_screen_icon() -> None:
    """Add Home Screen icon and title metadata to the main page, including before sign-in."""
    if not (REPO_ROOT / "static" / "apple-touch-icon.png").is_file():
        return
    script = """
<script>
(function () {
  try {
    var doc = document;
    try {
      if (window.parent && window.parent !== window) doc = window.parent.document;
    } catch (e) {
      doc = document;
    }
    var head = doc.head || doc.getElementsByTagName("head")[0];
    var icon = doc.querySelector('link[rel="apple-touch-icon"]');
    if (!icon) {
      icon = doc.createElement("link");
      icon.setAttribute("rel", "apple-touch-icon");
      head.appendChild(icon);
    }
    icon.setAttribute("sizes", "180x180");
    icon.setAttribute("href", "/app/static/apple-touch-icon.png");

    var title = doc.querySelector('meta[name="apple-mobile-web-app-title"]');
    if (!title) {
      title = doc.createElement("meta");
      title.setAttribute("name", "apple-mobile-web-app-title");
      head.appendChild(title);
    }
    title.setAttribute("content", "BLL Scheduler");
  } catch (e) {
    // Keep the app usable if the browser prevents access to the parent page.
  }
})();
</script>
"""
    try:
        import inspect
        if "unsafe_allow_javascript" in inspect.signature(st.html).parameters:
            st.html(script, unsafe_allow_javascript=True)
        else:
            import streamlit.components.v1 as components
            components.html(script, height=0)
    except Exception:
        logging.getLogger(__name__).exception("Could not add Home Screen icon metadata")


def _flush_confirmations_after(fn):
    from functools import wraps

    @wraps(fn)
    def wrapped(*args, **kwargs):
        result = fn(*args, **kwargs)
        # A rerun interrupts the function before this point, preserving queued toasts.
        flush_action_toasts()
        return result
    return wrapped


@_flush_confirmations_after
def main() -> None:
    st.set_page_config(
        page_title="Little League Scheduling Engine",
        page_icon=_page_icon(),
        layout="wide",
    )
    _inject_home_screen_icon()
    _inject_brand_css(_current_branding()["brand_color"])
    try:
        storage.ensure_game_spacing_rules()  # seed Fall 2026 game spacing matrix on the persistent disk if missing
    except OSError:
        pass
    if not _require_login():
        return
    _init_state()
    _autoload_active_shared_season()
    cfg: SeasonConfig = st.session_state["season_config"]
    _branding = _current_branding()
    _inject_brand_css(_branding["brand_color"])
    _render_sidebar()

    st.markdown(
        f'<div class="bll-header"><h2 style="margin:0;">{html.escape(str(_branding["league_name"]))} — Scheduling Dashboard</h2>'
        f'<p style="margin:0;color:#666;">Season: <b>{cfg.season_label}</b> · Generic Config-Driven CP-SAT Engine</p></div>',
        unsafe_allow_html=True,
    )

    is_admin = _current_user().get("role") == "admin"
    labels = [
        "Dashboard",
        "Season Inputs",
        "Schedule Builder",
        "Daily Field Sheets",
        "About the Scheduler",
        "Audit Log",
    ]
    if is_admin:
        labels.append("Admin")
    tabs = st.tabs(labels)
    with tabs[0]:
        _render_dashboard_tab()
    with tabs[1]:
        _render_season_inputs_tab()
    with tabs[2]:
        _render_schedule_builder_tab()
    with tabs[3]:
        ui_tabs.render_daily_field_sheets_tab(cfg, st.session_state.get("schedule_df"))
    with tabs[4]:
        ui_tabs.render_about_tab(
            cfg,
            st.session_state.get("schedule_df"),
            user=_current_user(),
            log_audit=_log_audit,
        )
    with tabs[5]:
        ui_tabs.render_audit_tab(_active_season_id(), _current_user())
    if is_admin:
        with tabs[6]:
            _render_admin_tab()


if __name__ == "__main__":
    main()
