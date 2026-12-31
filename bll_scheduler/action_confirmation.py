"""Shared confirmations for every process-starting control.

Call confirm_action after an action finishes, and render_action_confirmation
where its persistent line should appear. Toasts are queued so they survive reruns.
"""
from __future__ import annotations

import html
import re
from datetime import datetime, timezone
from typing import Any

import streamlit as st

from . import audit

_RECORDS = "_action_confirmations"
_PENDING = "_action_confirmation_toasts"


def confirm_action(
    key: str,
    title: str,
    summary: str,
    *,
    level: str = "success",
    prefix: str = "Completed",
    immediate: bool = False,
    toast_summary: str | None = None,
) -> None:
    """Record an action and notify the user. Use the same key when rendering its result."""
    records = dict(st.session_state.get(_RECORDS) or {})
    previous = records.get(key) or {}
    records.pop(key, None)  # Move to the end so groups can show the latest action.
    now = datetime.now(timezone.utc)
    records[key] = {
        "title": str(title),
        "summary": str(summary),
        "time": audit.format_central_prevailing_time(now, "time_seconds"),
        "level": level,
        "prefix": prefix,
        "count": int(previous.get("count", 0)) + 1,
    }
    st.session_state[_RECORDS] = records
    toast = {"level": level, "text": f"{'✓ ' if level == 'success' else ''}{title}: {toast_summary if toast_summary is not None else summary}"}
    if immediate:
        _toast(toast)
    else:
        st.session_state[_PENDING] = [*st.session_state.get(_PENDING, []), toast]


def _toast(item: dict) -> None:
    icon = {"warning": "⚠️", "error": "❌"}.get(item["level"])
    st.toast(item["text"], icon=icon)


def flush_action_toasts() -> None:
    """Show queued notifications once, at the end of a completed script run."""
    for item in st.session_state.pop(_PENDING, []):
        _toast(item)


def clear_action_confirmation(*keys: str) -> None:
    records = dict(st.session_state.get(_RECORDS) or {})
    for key in keys:
        records.pop(key, None)
    st.session_state[_RECORDS] = records


def render_action_confirmation(*keys: str, latest_only: bool = False, show_title: bool = True) -> None:
    """Render the persistent confirmation lines, if these actions have run."""
    records = st.session_state.get(_RECORDS) or {}
    keys_in_order = [k for k in records if k in keys]
    if not keys_in_order:
        return
    if latest_only:
        keys_in_order = keys_in_order[-1:]
    color = str(st.session_state.get("_action_confirmation_color") or "#ED2D3A")
    if not re.fullmatch(r"#[0-9A-Fa-f]{3}(?:[0-9A-Fa-f]{3})?", color):
        color = "#ED2D3A"
    e = lambda v: html.escape(str(v), quote=True)
    lines = []
    for key in keys_in_order:
        info = records[key]
        css = "bll-action-confirm"
        if key.startswith("capacity_"):
            css += " bll-capacity-confirm"
        title = f"<b>{e(info['title'])}</b> · " if show_title else ""
        run = f" (run {info['count']})" if info["count"] > 1 else ""
        lines.append(
            f'<div class="{css}" data-action="{e(key)}" role="status">'
            f'{e(info["prefix"])} {e(info["time"])}{run} · {title}{e(info["summary"])}</div>'
        )
    st.markdown(
        f"""<style>
html body .bll-action-confirm {{
 border: 1px solid {color}; border-left: 4px solid {color}; border-radius: 8px;
 background: #FFF5F5; color: #1f1f1f; padding: 9px 12px; margin: 4px 0 10px;
 font-size: .84rem; line-height: 1.5; overflow-wrap: anywhere;
}}
</style>
<div style="padding-bottom: 16px;">{''.join(lines)}</div>""",
        unsafe_allow_html=True,
    )


def _download_confirmed(key: str, title: str, filename: str) -> None:
    # The browser starts the download; the server cannot verify that the file was saved.
    confirm_action(key, title, f"Download started: {filename}")


def confirmed_download_button(container: Any, confirm_key: str, *args: Any, **kwargs: Any) -> Any:
    """A download button that records the same confirmation as other actions."""
    filename = kwargs.get("file_name")
    if filename is None and len(args) > 2:
        filename = args[2]
    title = str(args[0] if args else kwargs.get("label", "Download"))
    kwargs["on_click"] = _download_confirmed
    kwargs["args"] = (confirm_key, title, str(filename or "file"))
    return container.download_button(*args, **kwargs)
