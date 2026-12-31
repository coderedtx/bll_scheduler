"""Streamlit presentation for true field utilization."""

from __future__ import annotations

import hashlib
import html
import pickle
import re
from datetime import date
from typing import Any

import pandas as pd
import streamlit as st

from .utilization import (
    METHOD_TEXT,
    analyze_league_limits,
    compute_utilization, format_pct,
    period_key,
)


def _digest(*values: Any) -> str:
    h = hashlib.sha256()
    for v in values:
        h.update(pickle.dumps(v, protocol=pickle.HIGHEST_PROTOCOL))
        if isinstance(v, pd.DataFrame):
            h.update(pickle.dumps(v.attrs, protocol=pickle.HIGHEST_PROTOCOL))
    return h.hexdigest()


def _matching_solve(cfg: Any, sched: pd.DataFrame, result: Any) -> Any:
    if result is None:
        return None
    solved = getattr(result, "schedule_df", None)
    if solved is sched:
        return result
    if not isinstance(solved, pd.DataFrame):
        return None
    cols = [c for c in ("Date", "Time", "Field", "League", "Type", "Home", "Away") if c in sched and c in solved]
    if len(solved) != len(sched) or not cols:
        return None
    try:
        from .assistant import _same_schedule
        return result if _same_schedule(solved, sched) else None
    except Exception:
        return None


def _table(u: Any, group: str = "All", value: str = "All") -> None:
    groups = ["Weeknights", "Saturdays"]
    if any(d.weekday() == 6 for _, d in u.daily):
        groups.append("Sundays")
    entries = [(f, f) for f in u.fields]
    if len(u.fields) > 1:
        entries.append(("All fields", None))

    def cell(v: Any) -> str:
        if not v.available and not v.used:
            return '<td><span class="fu-none">—</span></td>'
        width = max(0.0, min(100.0, v.pct or 0.0))
        pct = format_pct(v.pct)
        return (
            '<td>'
            f'<div class="fu-count">{v.used} / {v.available}</div>'
            '<div class="fu-meter">'
            f'<span class="fu-track"><span style="width:{width:.2f}%"></span></span>'
            f'<span class="fu-pct">{pct}</span>'
            '</div></td>'
        )

    rows = []
    kwargs = {"group": group, "group_value": value} if group != "All" else {}
    for label, f in entries:
        total = u.get(f, **kwargs)
        if group != "All" and not total.available and not total.used:
            continue
        cells = "".join(cell(u.get(f, g, **kwargs)) for g in groups) + cell(total)
        cls = ' class="fu-total"' if f is None else ""
        rows.append(f'<tr{cls}><th scope="row">{html.escape(str(label))}</th>{cells}</tr>')
    headers = "".join(f"<th scope=\"col\">{g}</th>" for g in [*groups, "Overall"])
    st.markdown(
        '<div class="fu-table-wrap"><table class="fu-table"><thead><tr>'
        f'<th scope="col">Field</th>{headers}</tr></thead><tbody>'
        + "".join(rows) + "</tbody></table></div>",
        unsafe_allow_html=True,
    )


def render_field_utilization(cfg: Any, sched: pd.DataFrame) -> None:
    """Render cached analysis; the caller places this in the existing result area."""
    color = str(getattr(cfg, "primary_color", "") or "#ED2D3A")
    if not re.fullmatch(r"#[0-9a-fA-F]{6}|#[0-9a-fA-F]{3}", color):
        color = "#ED2D3A"

    result = _matching_solve(cfg, sched, st.session_state.get("solve_result"))
    manual = st.session_state.get("capacity_report_manual")
    try:
        key = _digest(cfg, sched, getattr(result, "attrs", None), manual)
    except Exception:
        key = None
    cached = st.session_state.get("_field_utilization_cache")
    if key is not None and cached and cached[0] == key:
        _, u, limits = cached
    else:
        u = compute_utilization(cfg, sched, solve_result=result)
        limits = analyze_league_limits(
            cfg, sched, utilization=u, solve_result=result, capacity_report=manual
        )
        if key is not None:
            st.session_state["_field_utilization_cache"] = (key, u, limits)

    st.markdown(
        f"""<style>
        .st-key-field_utilization_card .fu-title,
        .st-key-league_limits_section .fu-title,
        .st-key-league_limits_section .fu-league {{
            font-family: 'Oswald', 'Arial Narrow', sans-serif !important;
            font-weight: 500;
            color: #1f1f1f;
            letter-spacing: .01em;
            line-height: 1.3;
        }}
        .fu-title {{ font-size: 1.5rem; margin: 0 0 .2rem 0; }}
        .st-key-field_utilization_card,
        .st-key-league_limits_section .fu-card {{
            border: 1px solid {color};
            border-radius: 8px;
            background: #fff;
        }}
        .st-key-field_utilization_card {{ padding: 16px 18px; margin-bottom: 8px; }}
        .st-key-league_limits_section {{ margin: 12px 0 16px 0; }}
        .fu-grid {{
            display: grid;
            grid-template-columns: repeat(3, minmax(0, 1fr));
            gap: 16px;
            margin-top: 10px; padding-bottom: 20px;
        }}
        .st-key-league_limits_section .fu-card {{
            padding: 14px 16px;
            min-width: 0;
        }}
        .fu-card-head {{
            display: flex;
            justify-content: space-between;
            align-items: baseline;
            flex-wrap: wrap;
            gap: 6px;
            margin-bottom: 8px;
        }}
        .fu-league {{ font-size: 1.12rem; }}
        .fu-badge {{
            border: 1px solid {color};
            border-radius: 999px;
            padding: 2px 9px;
            font-size: .76rem;
            line-height: 1.4;
            color: #333;
            white-space: nowrap;
        }}
        .fu-card p {{ margin: 0; font-size: .9rem; line-height: 1.5; color: #333; }}
        .st-key-field_utilization_card .fu-table-wrap {{ overflow-x: auto; padding-bottom: 20px; }}
        .st-key-field_utilization_card table.fu-table {{
            width: 100%; border-collapse: collapse; border: 0;
            table-layout: fixed; margin: 0; font-size: .82rem; color: #222;
        }}
        .st-key-field_utilization_card table.fu-table th,
        .st-key-field_utilization_card table.fu-table td {{
            border: 0; border-bottom: 1px solid #eee;
            padding: 8px 4px; text-align: left; vertical-align: middle;
            background: transparent; overflow-wrap: anywhere;
        }}
        .st-key-field_utilization_card table.fu-table thead th {{
            font-size: .76rem; font-weight: 600; color: #555; padding-top: 3px;
        }}
        .st-key-field_utilization_card table.fu-table tbody th {{ font-weight: 500; }}
        .st-key-field_utilization_card table.fu-table tr.fu-total th,
        .st-key-field_utilization_card table.fu-table tr.fu-total td {{
            font-weight: 600; border-top: 1px solid #ddd; border-bottom: 0;
        }}
        .fu-count {{ white-space: nowrap; line-height: 1.3; font-variant-numeric: tabular-nums; }}
        .fu-meter {{ display: flex; align-items: center; gap: 5px; margin-top: 4px; }}
        .fu-track {{ display: block; flex: 1; height: 5px; min-width: 12px; background: #eee; border-radius: 4px; overflow: hidden; }}
        .fu-track > span {{ display: block; height: 100%; background: {color}; border-radius: 4px; }}
        .fu-pct {{ font-size: .74rem; line-height: 1; min-width: 26px; text-align: right; color: #444; }}
        @media (max-width: 1000px) {{
            .fu-grid {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }}
        }}
        @media (max-width: 640px) {{
            .fu-grid {{ grid-template-columns: minmax(0, 1fr); }}
        }}
        </style>""",
        unsafe_allow_html=True,
    )

    with st.container(key="field_utilization_card"):
        st.subheader("Field Utilization", help=METHOD_TEXT)
        periods = ["Full season", "Month", "Week"]
        group = st.session_state.get("field_utilization_period", "Full season")
        selection = "All"
        if group in ("Month", "Week"):
            options = sorted({period_key(d, group) for _, d in u.daily})
            if options:
                chosen = st.session_state.get(f"field_utilization_{group.lower()}", options[0])
                selection = chosen if chosen in options else options[0]
        st.caption("Used / available slots. Closed dates are excluded.")
        _table(u, group if group in ("Month", "Week") else "All", selection)
        notices = []
        if u.outside_events:
            notices.append(f"{u.outside_events} scheduled event(s) fall outside this league's configured slots.")
        if u.overlap_events:
            notices.append(f"{u.overlap_events} scheduled event(s) overlap another event on the same field.")
        if u.skipped_events:
            notices.append(f"{u.skipped_events} event(s) were skipped because the date, time, or field is missing.")
        for n in notices:
            st.caption(n)
        with st.expander("Period and calculation details", expanded=False):
            chosen_group = st.selectbox("Show period", periods, key="field_utilization_period")
            if chosen_group in ("Month", "Week"):
                options = sorted({period_key(d, chosen_group) for _, d in u.daily})

                def label(v: str) -> str:
                    if chosen_group == "Month":
                        y, m = map(int, v.split("-"))
                        return date(y, m, 1).strftime("%B %Y")
                    d = date.fromisoformat(v)
                    return f"Week of {d.strftime('%b')} {d.day}, {d.year}"

                if options:
                    st.selectbox(
                        chosen_group, options, key=f"field_utilization_{chosen_group.lower()}",
                        format_func=label,
                    )
            st.markdown(METHOD_TEXT)
    st.session_state["_league_limits_render"] = limits


def render_league_limits() -> None:
    limits = st.session_state.pop("_league_limits_render", None)
    if limits is None:
        return
    with st.container(key="league_limits_section"):
        st.markdown('<div class="fu-title">What&#39;s limiting each league</div>', unsafe_allow_html=True)
        cards = []
        for lim in limits:
            body = lim.summary
            prefix = f"{lim.league}: "
            if body.startswith(prefix):
                body = body[len(prefix):]
            body = body.replace(f" ({lim.classification})", "", 1)
            body = body[0].upper() + body[1:] if body else body
            cards.append(
                '<div class="fu-card"><div class="fu-card-head">'
                f'<span class="fu-league">{html.escape(lim.league)}</span>'
                f'<span class="fu-badge">{html.escape(lim.classification.capitalize())}</span>'
                f'</div><p>{html.escape(body)}</p></div>'
            )
        st.markdown('<div class="fu-grid">' + "".join(cards) + "</div>", unsafe_allow_html=True)
        with st.expander("Details for each league", expanded=False):
            for lim in limits:
                st.markdown(f"**{lim.league}**")
                st.markdown("\n".join(f"- {d}" for d in lim.details))
