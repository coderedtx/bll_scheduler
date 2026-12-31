"""
Streamlit UI tab renderers for v2 features:
  - Rainout Email & Copy-Paste RainedOut Notifications panel
  - Versioned & Historized Guidelines tab
  - Interactive What-If & Guidelines Assistant (Ask the Scheduler wiki card, rendered in the left sidebar)
  - About the Scheduler tab (Quick Links first, then overview and constraints as two-column tables)
  - Season-Scoped Audit Log tab
"""

from __future__ import annotations

import html
import json
from functools import lru_cache
import math
import re
import uuid
from datetime import date, timedelta
from typing import Any, Callable, Dict, List, Optional

import pandas as pd
import streamlit as st

from . import assistant, audit, auth, guidelines, notifications
from .config import SeasonConfig
from .action_confirmation import confirm_action, confirmed_download_button, render_action_confirmation

AuditFn = Callable[[str, str, Optional[Dict[str, Any]]], None]


def render_rainout_notifications_panel(
    season_id: str,
    cfg: SeasonConfig,
    disruption_report: Optional[Dict[str, Any]],
    as_of_date: Any,
    log_audit: AuditFn,
) -> None:
    """Render the free Email Notification + Copy-Paste RainedOut blurb panel."""
    st.divider()
    st.markdown("### Notify Affected Coaches, Families & Board (Free Email + RainedOut Blurb)")

    contacts = notifications.load_contacts(season_id)
    with st.expander(f"Manage Season Contacts ({len(contacts)} saved)", expanded=(len(contacts) == 0)):
        st.caption(
            "Maintain coaches, families, commissioners, and board members for targeted rainout emails. "
            "You can edit rows directly below or import/export CSV."
        )
        c_imp, c_exp = st.columns([2, 1])
        csv_up = c_imp.file_uploader("Import Contacts CSV (name, email, role, division, team)", type=["csv"], key="contacts_csv_upload", disabled=auth.is_read_only(st.session_state.get("auth_user")), help=("Read-only accounts cannot change shared league data" if auth.is_read_only(st.session_state.get("auth_user")) else None))
        if csv_up is not None and not auth.is_read_only(st.session_state.get("auth_user")):
            up_key = f"{csv_up.name}:{csv_up.size}"
            if st.session_state.get("_last_contacts_csv") != up_key:
                imported = notifications.contacts_from_csv(csv_up.getvalue())
                merged = notifications.save_contacts(season_id, list(contacts) + imported)
                st.session_state["_last_contacts_csv"] = up_key
                st.success(f"Imported {len(imported)} contact(s). Total saved: {len(merged)}.")
                st.rerun()
        confirmed_download_button(c_exp, 'contacts_export',
            "Export Contacts CSV",
            data=notifications.contacts_to_csv(contacts),
            file_name=f"{season_id}_contacts.csv",
            mime="text/csv",
            width="stretch",
        )

        render_action_confirmation("contacts_export", show_title=False)
        base_df = (
            pd.DataFrame(contacts)
            if contacts
            else pd.DataFrame(columns=["name", "email", "role", "division", "team"])
        )
        edited_contacts = st.data_editor(
            base_df,
            num_rows="dynamic",
            width="stretch",
            column_config={
                "role": st.column_config.SelectboxColumn("role", options=list(notifications.VALID_ROLES)),
            },
            key="season_contacts_editor",
            disabled=auth.is_read_only(st.session_state.get("auth_user")),
        )
        if (st.button("Save Season Contacts", key="save_contacts_btn", disabled=auth.is_read_only(st.session_state.get("auth_user")), help=("Read-only accounts cannot change shared league data" if auth.is_read_only(st.session_state.get("auth_user")) else None)) and not auth.is_read_only(st.session_state.get("auth_user"))):
            saved = notifications.save_contacts(season_id, edited_contacts.to_dict(orient="records"))
            confirm_action("save_contacts", "Season contacts saved", f"{len(saved)} contact(s).")
            st.success(f"Saved {len(saved)} contact(s) for this season.")
            st.rerun()

    render_action_confirmation("save_contacts")
    if not disruption_report:
        st.info("Run a Rainout Re-Solve preview (or apply a reschedule) above to auto-populate affected recipients, email draft, and RainedOut text blurb.")
        return

    affected_teams = disruption_report.get("teams_affected_list") or []
    o1, o2 = st.columns(2)
    inc_board = o1.checkbox("Include Board Members", value=True, key="notif_inc_board")
    inc_comm = o2.checkbox("Include Division Commissioners", value=True, key="notif_inc_comm")

    matched = notifications.select_affected_recipients(
        contacts,
        affected_teams,
        include_board=inc_board,
        include_commissioners=inc_comm,
    )
    matched_emails = [c["email"] for c in matched]
    extra_raw = st.text_input(
        "Additional recipient emails (comma-separated, optional)",
        value="",
        key="notif_extra_emails",
    )
    extra_emails = [e.strip() for e in extra_raw.split(",") if e.strip() and "@" in e]
    all_recipients = list(dict.fromkeys(matched_emails + extra_emails))

    st.caption(f"Matched **{len(matched_emails)}** contact(s) for affected teams ({len(affected_teams)} team(s)) + **{len(extra_emails)}** manual email(s) = **{len(all_recipients)}** recipient(s).")
    if matched:
        with st.expander("Preview Targeted Recipients"):
            st.dataframe(pd.DataFrame(matched), width="stretch", hide_index=True)

    draft = notifications.build_rainout_email_draft(cfg.season_label, disruption_report, as_of_date=as_of_date)
    blurb = notifications.build_rainedout_sms_blurb(cfg.season_label, disruption_report)

    st.markdown("#### Copy-Paste RainedOut SMS Blurb ($0)")
    st.text_area("Ready to paste into RainedOut", value=blurb, height=90, key="rainedout_blurb_box")

    st.markdown("#### Email Draft Preview & Send")
    subj = st.text_input("Email Subject", value=draft["subject"], key="notif_email_subject")
    body = st.text_area("Email Body", value=draft["text_body"], height=220, key="notif_email_body")

    email_cfg = notifications.is_email_configured()
    if email_cfg["configured"]:
        st.caption(f"Email delivery provider ready: **{email_cfg['provider'].upper()}**.")
    else:
        st.info(
            "Direct email sending is not configured on this server yet (set BLL_SMTP_HOST / BLL_SMTP_USER / BLL_SMTP_PASSWORD or RESEND_API_KEY). "
            "You can preview and download a ready-to-send .eml draft right now."
        )

    eml_bytes = notifications.build_eml_bytes(subj, body, all_recipients, html_body=draft.get("html_body"))
    confirm_send = st.checkbox(
        f"I have reviewed the draft and confirm sending to {len(all_recipients)} recipient(s).",
        value=False,
        key="notif_confirm_send",
        disabled=auth.is_read_only(st.session_state.get("auth_user")),
    )
    b1, b2 = st.columns(2)
    if (b1.button("Send Email Notification", type="primary", width="stretch", disabled=(not confirm_send) or auth.is_read_only(st.session_state.get("auth_user")), key="notif_send_btn") and not auth.is_read_only(st.session_state.get("auth_user"))):
        try:
            res = notifications.send_email_notification(
                all_recipients,
                subj,
                body,
                html_body=draft.get("html_body"),
                dry_run=(not email_cfg["configured"]),
            )
            if res["sent"]:
                st.success(res["message"])
                log_audit(
                    "email_sent",
                    f"Sent rainout email '{subj}' to {res['recipient_count']} recipient(s) via {res['provider']}.",
                    {"subject": subj, "recipient_count": res["recipient_count"], "provider": res["provider"]},
                )
                confirm_action("send_email", "Email notification sent", f"{res['recipient_count']} recipient(s) via {res['provider']}.")
            else:
                confirm_action("send_email", "Email notification", str(res["message"]), level="warning")
                st.warning(res["message"])
        except Exception as exc:
            st.error(f"Email error: {exc}")
            confirm_action("send_email", "Email notification failed", str(exc), level="error")

    confirmed_download_button(b2, 'email_draft',
        "Download .eml Draft",
        data=eml_bytes,
        file_name=f"{season_id}_rainout_notice.eml",
        mime="message/rfc822",
        width="stretch",
    )
    render_action_confirmation("send_email", "email_draft")


def render_guidelines_tab(user: Dict[str, Any], log_audit: AuditFn, embedded: bool = False) -> None:
    """Render the Versioned & Historized Master Guidelines section."""
    if embedded:
        _about_heading("Master Scheduling Guidelines (Versioned & Historized)")
    else:
        st.subheader("Master Scheduling Guidelines (Versioned & Historized)")
    versions = guidelines.list_guideline_versions()
    current = guidelines.get_current_guidelines()

    top1, top2, top3 = st.columns([2, 1, 1])
    top1.markdown(
        f"**Active Version:** `{current['version_label']}` · Updated `{audit.format_central_prevailing_time(current['created_at'], 'short')}` by **{current['updated_by']}**"
    )
    top2.link_button("Open Google Doc (Drive)", current["drive_doc_url"], width="stretch")
    top3.link_button("Open Master .docx (Drive)", current["drive_docx_url"], width="stretch")

    st.divider()
    labels = [f"{v['version_label']} ({v['version_id']}) — {audit.format_central_prevailing_time(v['created_at'], 'date')}" for v in versions]
    pick_idx = st.selectbox(
        "Select Guidelines Version to View",
        options=list(range(len(versions))),
        format_func=lambda i: labels[i],
        key="guidelines_version_picker",
    )
    chosen_meta = versions[pick_idx]
    chosen = guidelines.get_guideline_version(chosen_meta["version_id"])

    st.caption(f"**Changelog:** {chosen.get('changelog', '')} · **Author:** {chosen.get('updated_by', '')}")
    confirmed_download_button(st, 'guidelines_download',
        f"Download {chosen['version_label']} (.md)",
        data=chosen["content_md"].encode("utf-8"),
        file_name=f"{chosen['version_id']}.md",
        mime="text/markdown",
    )
    render_action_confirmation("guidelines_download", show_title=False)
    with st.expander("Read Full Guidelines Document", expanded=not embedded):
        st.markdown(chosen["content_md"])

    if user.get("role") == "admin":
        st.divider()
        st.markdown("#### Publish New Guidelines Revision (Admin)")
        st.caption("Every previous version is automatically archived and stays readable above. Newly saved seasons will be stamped with the new version.")
        with st.form("publish_guidelines_form"):
            new_label = st.text_input("New Version Label (e.g. Spring 2027 v1.0)", value="")
            new_changelog = st.text_input("Changelog Summary", value="")
            new_md = st.text_area("Guidelines Markdown Content", value=current["content_md"], height=260)
            if st.form_submit_button("Publish New Revision", type="primary"):
                try:
                    who = f"{user.get('name', '')} <{user.get('email', '')}>".strip()
                    rec = guidelines.save_new_guideline_version(
                        version_label=new_label,
                        content_md=new_md,
                        changelog=new_changelog,
                        updated_by=who,
                    )
                    log_audit(
                        "guidelines_updated",
                        f"Published guidelines revision '{rec['version_label']}' ({rec['version_id']}).",
                        {"version_id": rec["version_id"], "version_label": rec["version_label"], "changelog": rec["changelog"]},
                    )
                    st.success(f"Published {rec['version_label']}! Prior revision archived.")
                    confirm_action("publish_guidelines", "Guidelines published", str(rec["version_label"]))
                    st.rerun()
                except Exception as exc:
                    st.error(str(exc))
        render_action_confirmation("publish_guidelines")


def _display_assistant_message(msg: Dict[str, Any]) -> str:
    """Present capacity findings as a readable list without changing the underlying answer."""
    content = str(msg["content"])
    if msg["role"] != "assistant" or not re.search(r"(?m)^\[(Tight|Impossible)\]", content):
        return content
    blocks: List[str] = []
    bullets: List[str] = []

    def flush() -> None:
        if bullets:
            blocks.append("\n".join(bullets))
            bullets.clear()

    for line in content.splitlines():
        match = re.match(r"^\[(Tight|Impossible)\]\s*(.*)", line)
        if match:
            bullets.append(f"- **{match.group(1)}:** {match.group(2)}")
        else:
            flush()
            if line.strip():
                if line.startswith("Capacity Check: ") and blocks and blocks[-1] == "**Capacity Check:**":
                    blocks[-1] = "**Capacity Check**"
                    line = line[len("Capacity Check: "):]
                    line = line[:1].upper() + line[1:]
                blocks.append(line)
    flush()
    return "\n\n".join(blocks)


def render_assistant_tab(
    cfg: SeasonConfig,
    sched_df: Optional[pd.DataFrame],
    run_summary: Optional[str] = None,
    capacity_report: Any = None,
    audit_entries: Optional[List[Dict[str, Any]]] = None,
    compact: bool = False,
) -> None:
    """Render the Ask the Scheduler chat window with optional session AI setup."""
    session_api_key = str(st.session_state.get("ask_scheduler_api_key", "") or "").strip()
    llm_status = assistant.is_llm_configured(api_key_override=session_api_key)
    cur_gl = guidelines.get_current_guidelines()

    if "whatif_chat_history" not in st.session_state:
        st.session_state["whatif_chat_history"] = []

    def _answer(prompt: str) -> None:
        prompt = str(prompt or "").strip()
        if not prompt:
            return
        history = st.session_state["whatif_chat_history"]
        history.append({"role": "user", "content": prompt})
        schedule_meta = {"loaded_shared_season": st.session_state.get("loaded_shared_season"), "attrs": {}}
        solve_res = st.session_state.get("solve_result")
        session_df = st.session_state.get("schedule_df")
        if solve_res is not None and sched_df is not None and session_df is not None:
            result_attrs = dict(getattr(solve_res, "attrs", None) or {})
            flex_log = getattr(solve_res, "flex_log", None)
            if flex_log and "flex_log" not in result_attrs:
                result_attrs["flex_log"] = list(flex_log)
            schedule_meta["attrs"] = result_attrs
        ans = assistant.answer_question(
            prompt,
            cfg,
            schedule_df=sched_df,
            guidelines=cur_gl,
            api_key_override=session_api_key,
            chat_history=history[:-1],
            run_summary=run_summary,
            capacity_report=capacity_report,
            audit_entries=audit_entries,
            schedule_meta=schedule_meta,
        )
        history.append({
            "role": "assistant",
            "content": ans["answer"],
            "mode": ans.get("mode", ""),
            "provider": llm_status.get("provider", "local"),
            "id": uuid.uuid4().hex,
        })

    def _submit() -> None:
        _answer(st.session_state.get("whatif_prompt_input", ""))

    def _clear() -> None:
        st.session_state["whatif_chat_history"] = []

    from bll_scheduler.assistant import is_llm_configured as _server_llm_check
    server_llm_configured = bool(_server_llm_check().get("configured"))
    with st.container(border=True, key="ask_the_scheduler_card"):
        with st.container(key="ask_scheduler_header", horizontal=True, vertical_alignment="center", gap="small"):
            st.markdown('<div class="ask-scheduler-title">Ask the Scheduler</div>', unsafe_allow_html=True)
            if not server_llm_configured:
                with st.container(key="ask_scheduler_key", width="content"):
                    with st.popover("AI Key", type="tertiary", help="Optional AI key for this session", width="content"):
                        st.markdown(
                            "<div class='bll-sidebar-note'>Ask the Scheduler works out of the box with no key. "
                            "For full conversational AI, an admin can set <b>GEMINI_API_KEY</b> (free via Google AI Studio), "
                            "<b>XAI_API_KEY</b>, or <b>OPENAI_API_KEY</b> on the server — or paste a key below for this session.</div>",
                            unsafe_allow_html=True,
                        )
                        pasted_key = st.text_input(
                            "Session API key",
                            value=session_api_key,
                            type="password",
                            placeholder="AIza... / AQ.... (Gemini), xai-... (Grok), or sk-... (OpenAI)",
                            key="ask_scheduler_api_key_input",
                        )
                        kc1, kc2 = st.columns(2)
                        if kc1.button("Apply Key", key="ask_scheduler_apply_key", width="stretch"):
                            st.session_state["ask_scheduler_api_key"] = pasted_key.strip()
                            st.rerun()
                        if kc2.button("Clear Key", key="ask_scheduler_clear_key", width="stretch"):
                            st.session_state["ask_scheduler_api_key"] = ""
                            st.rerun()
            st.button(
                "New chat",
                key="ask_scheduler_clear",
                icon=":material/edit_square:",
                help="Clear conversation and start a new chat",
                type="tertiary",
                on_click=_clear,
                disabled=not st.session_state["whatif_chat_history"],
                width="content",
            )

        history = st.session_state["whatif_chat_history"]
        with st.container(key="ask_scheduler_conversation", height=455 if compact else 490, border=False, autoscroll=False):
            if not history:
                st.markdown('<div class="ask-scheduler-welcome">How can I help with your schedule?</div>', unsafe_allow_html=True)
                division = next((d for d in cfg.divisions if str(getattr(d, "code", "")) == "TX"), None)
                if division is not None or not cfg.divisions:
                    division_question = "Summarize TX's schedule rules" if division is not None else "Summarize the schedule rules"
                else:
                    division_question = f"Summarize schedule rules for {cfg.divisions[0].code}"
                starters = [
                    "Why are any divisions tight?",
                    "Which flex rules bent in this schedule?",
                    division_question,
                ]
                for i, q in enumerate(starters):
                    st.button(q, key=f"ask_starter_{i}", width="stretch", on_click=_answer, args=(q,))
            else:
                for i, msg in enumerate(history):
                    role = "user" if msg["role"] == "user" else "assistant"
                    with st.container(key=f"ask_scheduler_msg_{role}_{i}", border=False):
                        st.markdown(_display_assistant_message(msg))

        if history:
            # Show the latest question and the beginning of its answer.
            token = str(history[-1].get("id", len(history)))
            script = """
            <script>
            (() => {
              const doc = window.parent && window.parent.document ? window.parent.document : document;
              const targetDoc = document.querySelector('.st-key-ask_scheduler_conversation') ? document : doc;
              const token = "TOKEN";
              const scroll = () => {
                const pane = targetDoc.querySelector('.st-key-ask_scheduler_conversation');
                if (!pane || pane.dataset.askScrollToken === token) return;
                const users = pane.querySelectorAll('[class*="st-key-ask_scheduler_msg_user_"]');
                const latest = users[users.length - 1];
                if (!latest) return;
                pane.scrollTop += latest.getBoundingClientRect().top - pane.getBoundingClientRect().top - 6;
                pane.dataset.askScrollToken = token;
              };
              [0, 80, 250, 600].forEach(delay => setTimeout(scroll, delay));
            })();
            </script>
            """.replace("TOKEN", token)
            with st.container(key="ask_scheduler_scroll"):
                import inspect
                if "unsafe_allow_javascript" in inspect.signature(st.html).parameters:
                    st.html(script, unsafe_allow_javascript=True)
                else:
                    import streamlit.components.v1 as components
                    components.html(script, height=0)

        provider_names = {"gemini": "Gemini", "xai": "Grok", "openai": "OpenAI"}
        mode = provider_names.get(llm_status.get("provider"), "Local mode") if llm_status["configured"] else "Local mode"
        if history:
            last = history[-1]
            if str(last.get("mode", "")).startswith("local") and last.get("provider") == llm_status.get("provider"):
                mode = "Local mode"
        st.markdown(f'<div class="ask-scheduler-mode">{mode}</div>', unsafe_allow_html=True)

        with st.form("whatif_chat_form", clear_on_submit=True, border=False):
            with st.container(key="ask_scheduler_composer", horizontal=True, vertical_alignment="center", gap="small"):
                st.text_input(
                    "Ask a question",
                    placeholder="Ask about schedules, rules, or rainouts…",
                    key="whatif_prompt_input",
                    label_visibility="collapsed",
                )
                st.form_submit_button(
                    "Send",
                    key="ask_scheduler_send",
                    icon=":material/arrow_upward:",
                    help="Send",
                    type="tertiary",
                    on_click=_submit,
                    width="content",
                )


# Backward-compatible alias for the former standalone "What-If & Q&A" tab renderer.
render_whatif_tab = render_assistant_tab


AUDIT_TABLE_ROW_HEIGHT = 24


@lru_cache(maxsize=1)
def _audit_font():
    from pathlib import Path
    try:
        from PIL import ImageFont
        for candidate in (
            "/usr/share/fonts/truetype/sand-box/custom/Source Sans Pro/SourceSansPro-Regular.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        ):
            if Path(candidate).exists():
                return ImageFont.truetype(candidate, 14)
    except Exception:
        pass
    return None


def _audit_text_width(value: Any) -> float:
    """Estimate rendered text width at the Audit Log's 14px font size."""
    font = _audit_font()
    if font is not None:
        return float(font.getlength(str(value)))
    width = 0.0
    for ch in str(value):
        if ch in "ilI.,:;!|' ":
            width += 3.8
        elif ch in "mwMW@":
            width += 11.0
        elif ch.isupper():
            width += 9.0
        else:
            width += 7.0
    return width


def _audit_diff_value(value: Any) -> str:
    if isinstance(value, str):
        return " ".join(value.splitlines()) if value else '""'
    if value is None or isinstance(value, (dict, list, tuple, bool)):
        return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)
    return str(value)


def _audit_diff_rows(entries: List[Dict[str, Any]]) -> List[Dict[str, str]]:
    """Flatten structured audit payloads into individual before/after changes."""
    rows: List[Dict[str, str]] = []

    for e in entries:
        diff = e.get("diff")
        if not diff:
            continue
        changes: List[tuple] = []

        def walk(value: Any, path: str = "") -> None:
            if isinstance(value, dict):
                keys = set(value)
                if ("before" in value or "after" in value) and keys <= {"before", "after", "status"}:
                    changes.append((
                        path or "Details",
                        _audit_diff_value(value["before"]) if "before" in value else "—",
                        _audit_diff_value(value["after"]) if "after" in value else "—",
                    ))
                    return
                if keys == {"status", "changes"} and value.get("status") == "modified":
                    walk(value["changes"], path)
                    return
                if value:
                    for key, child in value.items():
                        walk(child, f"{path}.{key}" if path else str(key))
                    return
                if not path:
                    return
            changes.append((path or "Details", "—", _audit_diff_value(value)))

        if isinstance(diff, dict) and "changed" in diff and set(diff) <= {"changed", "top_level", "fields", "divisions"}:
            walk(diff.get("top_level") or {})
            for group in ("fields", "divisions"):
                if diff.get(group):
                    walk(diff[group], group)
        else:
            walk(diff)

        for field, before, after in changes:
            rows.append({
                "Timestamp (CPT)": audit.format_audit_timestamp(e.get("timestamp_utc", "")),
                "User": str(e.get("user_name") or e.get("user_email") or "Unknown"),
                "Field": field,
                "Before": before,
                "After": after,
            })
    return rows


def _audit_column_width(column: str, rows: List[Dict[str, Any]]) -> int:
    limits = {
        "Timestamp (CPT)": 220,
        "User": 160,
        "Action": 190,
        "Summary": 400,
        "Field": 220,
        "Before": 180,
        "After": 200,
    }
    # Streamlit headers include a column-type icon and horizontal cell padding.
    header = _audit_text_width(column) + 32
    content = max((_audit_text_width(row.get(column, "")) + 20 for row in rows), default=0)
    return max(64, min(limits.get(column, 240), math.ceil(max(header, content))))


def _render_audit_table(
    rows: List[Dict[str, Any]],
    columns: List[str],
    key: str,
    shared_rows: List[Dict[str, Any]],
) -> None:
    """Use identical compact formatting for both Audit Log tables."""
    widths = {
        column: _audit_column_width(
            column,
            shared_rows if column in ("Timestamp (CPT)", "User") else rows,
        )
        for column in columns
    }
    st.dataframe(
        pd.DataFrame(rows, columns=columns).fillna("").astype(str),
        width="content",
        hide_index=True,
        row_height=AUDIT_TABLE_ROW_HEIGHT,
        column_config={
            column: st.column_config.TextColumn(column, width=widths[column])
            for column in columns
        },
        placeholder="",
        key=key,
    )


def _render_audit_rollover_card(season_id: str, user: Dict[str, Any]) -> None:
    """Compact admin card: archive the current audit log and reset it for the next season."""
    if user.get("role") != "admin":
        return
    with st.container(border=True, key="audit_rollover_card"):
        st.markdown("#### Roll Over for Next Season (Admin)")
        st.caption("Archives the current audit entries safely to disk and resets the active log for a fresh season.")
        confirm_roll = st.checkbox("Confirm archive & reset of current season audit log", key="audit_rollover_confirm")
        if st.button("Archive & Reset for Next Season", disabled=not confirm_roll, key="audit_rollover_btn"):
            who = f"{user.get('name', '')} <{user.get('email', '')}>".strip()
            res = audit.archive_and_reset_audit_log(season_id, archived_by=who)
            st.success(f"Archived {res['archived_count']} entry(ies) and reset audit log for next season.")
            confirm_action("audit_rollover", "Audit log rolled over", f"Archived {res['archived_count']} entry(ies).")
            st.rerun()
        render_action_confirmation("audit_rollover")


def render_audit_tab(season_id: str, user: Dict[str, Any]) -> None:
    """Render the Season-Scoped Audit Log tab."""
    entries = audit.load_audit_entries(season_id, newest_first=True)
    with st.container(border=True, key="audit_log_card"):
        if entries:
            audit_heading, f3 = st.columns([5, 1], gap="small", vertical_alignment="center")
        else:
            audit_heading = st.container(border=False, gap=None)
        with audit_heading:
            st.subheader("Season Audit Log — " + str(season_id))
            st.caption("Tracks who changed the configuration, solved schedules, ran rainouts, published guidelines, or sent emails for this season.")

    if not entries:
        st.info("No audit entries recorded for this season yet. Actions you take (saving Season Inputs, generating schedules, applying rainouts, etc.) will appear here automatically.")
        if user.get("role") == "admin":
            _, empty_right = st.columns([75, 25], gap="small")
            with empty_right:
                _render_audit_rollover_card(season_id, user)
    else:
        users_avail = sorted({(e.get("user_name") or e.get("user_email") or "Unknown") for e in entries})
        actions_avail = sorted({str(e.get("action") or "") for e in entries})
        f1, f2 = st.columns([75, 25], gap="small", vertical_alignment="bottom")
        # Remove selections for users/actions that no longer exist (for example after a rollover).
        for filter_key, available in (("audit_filter_users", users_avail), ("audit_filter_actions", actions_avail)):
            if filter_key in st.session_state:
                current = list(st.session_state[filter_key] or [])
                valid = [v for v in current if v in available]
                if valid != current:
                    st.session_state[filter_key] = valid
        sel_users = f1.multiselect(
            "Filter by User", users_avail, default=[], placeholder="All users", key="audit_filter_users",
        )
        sel_actions = f2.multiselect(
            "Filter by Action", actions_avail, default=[], placeholder="All actions", key="audit_filter_actions",
        )

        shown = audit.filter_audit_entries(entries, users=sel_users, actions=sel_actions)
        confirmed_download_button(f3, 'audit_download',
            "Download CSV",
            data=audit.audit_log_to_csv(shown),
            file_name=f"{season_id}_audit_log.csv",
            mime="text/csv",
            width="stretch",
            key="audit_download_csv",
        )

        render_action_confirmation("audit_download", show_title=False)
        main_rows = [
            {
                "Timestamp (CPT)": audit.format_audit_timestamp(e.get("timestamp_utc", "")),
                "User": str(e.get("user_name") or e.get("user_email") or "Unknown"),
                "Action": str(e.get("action", "") or ""),
                "Summary": str(e.get("summary", "") or ""),
            }
            for e in shown
        ]
        detail_rows = _audit_diff_rows(shown[:25])
        shared_rows = main_rows + detail_rows

        if user.get("role") == "admin":
            body_left, body_right = st.columns([75, 25], gap="small", vertical_alignment="top")
            with body_right:
                _render_audit_rollover_card(season_id, user)
        else:
            body_left = st.container(key="audit_log_nonadmin")
        with body_left:
            with st.container(key="audit_log_tables"):
                st.html(
                    """<style>
                    .st-key-audit_log_tables .bll-audit-diffs-heading {
                        font-family: "Source Sans", sans-serif !important;
                        font-size: 14px !important;
                        font-weight: 400 !important;
                        color: rgba(47, 45, 43, 0.7) !important;
                        line-height: 1.25 !important;
                        letter-spacing: normal !important;
                        margin: 0 !important;
                        padding: 0 !important;
                    }
                    </style>"""
                )
                _render_audit_table(
                    main_rows,
                    ["Timestamp (CPT)", "User", "Action", "Summary"],
                    "audit_main_table",
                    shared_rows,
                )
                st.html('<div class="bll-audit-diffs-heading" role="heading" aria-level="4">Detailed Change Diffs</div>')
                if detail_rows:
                    _render_audit_table(
                        detail_rows,
                        ["Timestamp (CPT)", "User", "Field", "Before", "After"],
                        "audit_details_table",
                        shared_rows,
                    )
                else:
                    st.caption("No structured changes recorded for the selected audit entries.")

    archives = audit.list_audit_archives(season_id)
    if archives:
        with st.expander(f"Archived Prior-Season Audit Logs ({len(archives)})"):
            for a in archives:
                st.write(f"- `{a}`")



# ---------------------------------------------------------------------------
# Tab: Daily Field Sheets (Umpires, Field Crews & Park Coordinators)
# ---------------------------------------------------------------------------


def render_daily_field_sheets_tab(
    cfg: SeasonConfig,
    sched_df: Optional[pd.DataFrame],
) -> None:
    from .exports import (
        build_daily_field_sheet_df,
        export_daily_sheets_html,
        export_schedule_csv,
    )
    from .config import parse_optional_date

    with st.container(border=True, key="daily_sheets_card"):
        st.subheader("Daily Field Sheets")
        st.caption(
            "Chronological field-by-field daily sheets for umpires, field crews, and park coordinators, "
            "with turnaround gaps and print-ready page breaks per field."
        )

    if sched_df is None or sched_df.empty:
        st.info("Generate a schedule first to view and print Daily Field Sheets.")
        return

    from .field_sheet_pdf import SHEET_EVENT_TYPES

    active = sched_df[sched_df["Type"].isin(list(SHEET_EVENT_TYPES))].copy()
    if active.empty:
        st.info("No scheduled games or practices found.")
        return

    active["_date"] = active["Date"].map(parse_optional_date)
    avail_dates = sorted([d for d in active["_date"].dropna().unique().tolist()])
    if not avail_dates:
        st.info("No valid scheduled dates found.")
        return

    today_d = date.today()
    upcoming = [d for d in avail_dates if d >= today_d]
    default_date = upcoming[0] if upcoming else avail_dates[0]

    f1, f2, f3 = st.columns([1.2, 1.5, 1.0])
    date_mode = f1.radio(
        "Date Selection",
        ["Single Date", "Date Range"],
        horizontal=True,
        key="daily_sheet_date_mode",
    )
    all_fields = sorted(active["Field"].dropna().unique().tolist())
    sel_fields = f2.multiselect(
        "Field(s)",
        all_fields,
        default=all_fields,
        key="daily_sheet_fields",
    )
    type_choice = f3.selectbox(
        "Event Type",
        ["All", "Games Only", "Practices Only", "Scrimmages Only"],
        index=0,
        key="daily_sheet_event_type",
    )

    if date_mode == "Single Date":
        picked = st.date_input(
            "Select Date",
            value=default_date,
            min_value=avail_dates[0],
            max_value=avail_dates[-1],
            key="daily_sheet_single_date",
        )
        sel_dates = [picked]
        date_slug = picked.isoformat()
    else:
        d1, d2 = st.columns(2)
        start_d = d1.date_input(
            "From Date",
            value=default_date,
            min_value=avail_dates[0],
            max_value=avail_dates[-1],
            key="daily_sheet_start_date",
        )
        end_default = min(avail_dates[-1], start_d + timedelta(days=6))
        end_d = d2.date_input(
            "To Date",
            value=end_default,
            min_value=avail_dates[0],
            max_value=avail_dates[-1],
            key="daily_sheet_end_date",
        )
        sel_dates = [d for d in avail_dates if start_d <= d <= end_d]
        date_slug = f"{start_d.isoformat()}_to_{end_d.isoformat()}"

    ev_types = {
        "Games Only": ["Game"],
        "Practices Only": ["Practice"],
        "Scrimmages Only": ["Scrimmage"],
    }.get(type_choice, list(SHEET_EVENT_TYPES))

    sheet_df = build_daily_field_sheet_df(
        sched_df,
        cfg,
        dates=sel_dates,
        fields=sel_fields,
        event_types=ev_types,
    )

    if sheet_df.empty:
        st.info("No events match the selected date(s), field(s), and event type.")
        return

    from . import field_sheet_pdf as fsp
    from . import storage

    rows = fsp.build_field_sheet_rows(
        sched_df,
        cfg,
        dates=sel_dates,
        fields=sel_fields,
        event_types=ev_types,
    )
    if rows.empty:
        st.info("No events match the selected date(s), field(s), and event type.")
        return

    try:
        branding = storage.get_league_branding(fallback_league_name=str(getattr(cfg, "league_name", "") or ""))
    except Exception:
        branding = {}
    league_name = str(branding.get("league_name") or getattr(cfg, "league_name", "") or "")
    brand_color = str(branding.get("brand_color") or getattr(cfg, "primary_color", "") or "")

    tight_count = int(rows["Tight Turnaround"].sum())
    sheets = fsp.iter_field_sheets(rows)
    m1, m2, m3, m4 = st.columns([1, 1, 1.3, 1.3])
    m1.metric("Scheduled Events", len(rows))
    m2.metric("Active Fields", int(rows["Field"].nunique()))
    m3.metric("Tight Turnarounds (< 15 min)", tight_count)
    with m4:
        st.markdown('<div class="bll-daily-all-pdf-spacer"></div>', unsafe_allow_html=True)
        confirmed_download_button(st, 'daily_exports',
            "Export All Fields (PDF)",
            data=fsp.export_all_field_sheets_pdf(
                rows, cfg, league_name=league_name, brand_color=brand_color
            ),
            file_name=f"Daily_Field_Sheets_{date_slug}.pdf",
            mime="application/pdf",
            width="stretch",
            key="daily_sheet_dl_all_pdf",
        )

    render_action_confirmation("daily_exports", show_title=False)
    if tight_count > 0:
        st.caption(
            f"{tight_count} turnaround(s) have less than 15 minutes between consecutive events on the same field."
        )

    for idx, (iso_date, fld, disp) in enumerate(sheets):
        slug = f"{fsp.safe_filename_part(fld)}_{iso_date}"
        with st.container(border=True, key=f"daily_field_frame_{idx}_{slug}"):
            h_left, h_right = st.columns([3.2, 1.1], vertical_alignment="center")
            date_lbl = fsp.format_sheet_date(iso_date)
            title = fld if fld.lower().endswith("field") else f"{fld} Field"
            h_left.markdown(
                f'<div class="bll-field-frame-head">'
                f'<span class="bll-field-frame-title">{html.escape(title)}</span>'
                f'<span class="bll-field-frame-date">{html.escape(date_lbl)}</span>'
                f"</div>",
                unsafe_allow_html=True,
            )
            confirmed_download_button(h_right, 'daily_exports',
                f"Export {fld} PDF",
                data=fsp.export_field_sheet_pdf(
                    rows, cfg, iso_date, fld, league_name=league_name, brand_color=brand_color
                ),
                file_name=f"Daily_Field_Sheet_{slug}.pdf",
                mime="application/pdf",
                width="stretch",
                key=f"daily_field_pdf_{idx}_{slug}",
            )
            st.dataframe(
                disp,
                width="stretch",
                hide_index=True,
                row_height=26,
                column_config={
                    "Time": st.column_config.TextColumn("Time", width="medium"),
                    "Division": st.column_config.TextColumn("Division", width="small"),
                    "Type": st.column_config.TextColumn("Type", width="small"),
                    "Home Team": st.column_config.TextColumn("Home Team", width="medium"),
                    "Away Team": st.column_config.TextColumn("Away Team", width="medium"),
                    "Attending Umpires": st.column_config.TextColumn("Attending Umpires", width="medium"),
                },
            )
            grp = rows[(rows["Date"] == iso_date) & (rows["Field"] == fld)]
            notes = fsp.tight_turnaround_notes(grp)
            if notes:
                st.caption("Tight turnaround: " + "; ".join(notes))

    st.divider()
    csv_export_df = sheet_df.drop(columns=["Tight Turnaround"], errors="ignore")
    html_bytes = export_daily_sheets_html(sheet_df, cfg)
    d_col1, d_col2 = st.columns(2)
    confirmed_download_button(d_col1, 'daily_exports',
        "Download Daily Sheet (.csv)",
        data=export_schedule_csv(csv_export_df),
        file_name=f"BLL_Daily_Field_Sheet_{date_slug}.csv",
        mime="text/csv",
        width="stretch",
        key="daily_sheet_dl_csv",
    )
    confirmed_download_button(d_col2, 'daily_exports',
        "Download Printable Sheet (.html)",
        data=html_bytes,
        file_name=f"BLL_Daily_Field_Sheet_{date_slug}.html",
        mime="text/html",
        width="stretch",
        key="daily_sheet_dl_html",
    )


# ---------------------------------------------------------------------------
# About the Scheduler
# ---------------------------------------------------------------------------

ABOUT_GUIDELINES_URL = "https://docs.google.com/document/d/1oJASCRHK2VSZ45MLQIFoaEzb6lsReTHgRvbnKZ16PrE/edit"
ABOUT_SPREADSHEET_URL = "https://drive.google.com/file/d/1s2XlLDbc1cFmu73IiSWVYKxUyk8jej1F/view"
ABOUT_SHARED_FOLDER_URL = "https://drive.google.com/drive/folders/1FDvoEgRqakg4_vjFgo-WZ4wfWIiWH02i"

# Cody's approved tab text (Dec 28, 2026). The draft subtitle line is intentionally omitted.
ABOUT_INTRO = (
    "The BLL Scheduler builds, validates, and updates complete season schedules for Bellaire Little League "
    "\u2014 across Fall, Spring, or any custom season \u2014 balancing games, practices, batting cages, field availability, "
    "home/away matchups, and all of the other desired constraints in one place."
)

ABOUT_FEATURES: List[tuple] = [
    ("Capacity Check:", "Before solving, the app counts each league's open days, game slots, and practice slots against its targets and reports impossible, tight, or OK in plain English, so you can spot targets that cannot fit before the solver runs."),
    ("Create a Season Schedule:", "Use the Season Configuration Spreadsheet or the native interface in the app to populate the season parameters, then watch the app work."),
    ("Cloud Solve Engine:", "When the cloud engine is connected, clicking Generate Schedule solves the season on a larger cloud computer and loads the finished schedule back into the Dashboard automatically, so the web server never runs out of memory. Solve Details shows which engine is active and can reload a recent cloud solve if the browser was closed mid-solve."),
    ("Dashboard Run Summary:", "At the top of the Dashboard, read a plain-English summary of the current schedule, including tight spots, missed targets, and any flexible rules used, and copy or download it to share."),
    ("Dashboard & Rules Report:", "Review the active season at a glance and verify how the schedule performs against every hard rule and soft preference, including any flex rules used to make a tight season fit."),
    ("Schedule Builder & Exports:", "Filter the schedule by division, team, field, week, date range, or event type, browse the interactive Monthly/Weekly Schedule Calendar, and export that exact filtered view to calendar files (.ics for Google, Outlook, and Apple Calendar) or .csv / Excel."),
    ("Daily Field Sheets:", "Pull clean, chronological field-by-field sheets for umpires and field crews with start/end times, durations, and turnaround gaps between events, ready to print or download."),
    ("Rainout Rescheduler:", "Mark rained-out dates or fields and automatically reschedule the rest of the season while keeping completed games locked and changing as few teams' plans as possible."),
    ("Notifications:", "Preview and send email updates to affected coaches, board members, and families, and copy a ready-to-paste RainedOut text alert."),
    ("Guidelines & History:", "Read the current BLL Scheduling Guidelines, track version history across seasons, and see which rules version governed each published schedule."),
    ("Audit Log & Admin:", "Review a season-long audit log of schedule changes and manage access for authorized BLL leaders."),
    ("Utilize \u201cAsk the Scheduler\u201d interactive chat window:", "Use the Ask the Scheduler card in the left sidebar to ask what is (or isn't) in the current BLL Scheduling Guidelines, or run read-only \"what-if\" checks \u2014 like seeing which teams and fields would be affected if a field closes on a given day \u2014 without changing the live schedule."),
]

ABOUT_HARD_CONSTRAINTS: List[tuple] = [
    ("No field overlaps:", "No two games or practices share the same physical field at the same time."),
    ("One event per team per day:", "No team is scheduled for more than one game or practice on the same day."),
    ("Weekly event caps:", "Every team stays within its division's weekly limits for total events, games, and practices."),
    ("Season game & practice targets:", "Every team hits its configured game count and practice count, including pre-season practices before games begin."),
    ("No back-to-back games or practices:", "Teams do not play games on consecutive days or practice on consecutive days (unless a flex rule is activated)."),
    ("Division field & time windows:", "Each division uses only its assigned fields, allowed days of the week, and configured start times."),
    ("Blackout dates:", "League-wide and division-specific blackouts (holidays, school breaks, special events) stay completely clear."),
    ("Balanced opponent matchups:", "Every team plays each opponent in its division evenly before repeating matchups."),
    ("Home/away balance:", "Total home and away games stay balanced across every team over the season."),
    ("Third-meeting sequencing:", "No two teams play a third time until every pair in the division has met at least twice (unless flexed)."),
    ("Home/away alternation:", "Repeat matchups between the same two teams alternate home and away (unless flexed)."),
    ("Rainout history lock:", "Completed games and practices on or before a rainout date remain locked and untouched."),
    ("Date-window cadence rules:", "Optional date-range overrides restrict a league's allowed game days and weekly game/practice caps during specified windows while keeping normal defaults everywhere else."),
    ("Special events & Rice Day:", "Per-league Special Events (standing or non-standing Games, Exhibitions, or No Other Events) and Rice Day exhibitions block conflicting games and tag events cleanly across all exports."),
]

ABOUT_SOFT_PREFERENCES: List[tuple] = [
    ("End on a game:", "Prefers finishing each team's season with a game rather than a practice."),
    ("Multi-team coach avoidance:", "Minimizes overlapping games or practices for coaches managing two or more teams, including across divisions."),
    ("Minimal-disruption rainouts (practices over games):", "Disturbs the fewest possible teams when re-solving rainouts and strongly prefers shifting practices rather than moving games."),
    ("Standard slots before overflow:", "Fills regular weekly slots first and uses overflow slots only when needed."),
    ("Prefer solo practices:", "On any field marked Prefer Solo Practices (for example Bayland 1 and Bayland 2), prefers practices with just one team on that field and still allows shared practices when needed to fit the season."),
    ("Pre-season scrimmages:", "Schedules optional per-league pre-season scrimmages within each league's configured start/end date window, excluded from official standings and regular-season opponent counts, reporting any shortfalls."),
]

ABOUT_FLEX_RULES: List[tuple] = [
    ("Step-by-step relaxation:", "Only if a strict schedule cannot mathematically fit, the solver unlocks configured flex levers in priority order (overflow slots, shorter practices, home/away alternation, third-meeting sequencing, or back-to-back limits) and clearly reports every flex rule used."),
]


ABOUT_SOFT_FLEX_TAB: List[tuple] = [
    ("Soft and Flex Rules tab:", "An optional workbook tab, also editable in Season Inputs, listing general soft and flex rules one per row with Yes/No toggles, min/target/max ranges, a Priority (Must / Strongly prefer / Nice to have), and a Bend Order; a missing or blank tab keeps the previous behavior."),
    ("Games and in-season practices per team:", "Min / Target / Max per league; the Target is what the solver aims for, and the capacity check treats falling short of the Min as Impossible and falling short of the Target as Tight."),
    ("Scrimmages per team:", "Min / Target / Max scrimmages per league, plus 'Place scrimmages before practices' (enforced: places scrimmages ahead of Stage 3 practices when Yes)."),
    ("Max touches per week?:", "Required for each division in Season Inputs, section 2. Limits games plus practices per team in one Monday–Sunday week to a whole number from 1 to 7 (enforced)."),
    ("Weeknight assignment:", "Fixed one weeknight per team all season or Rotate N of listed nights per team per week (both enforced, with Counts = Games only or All activities, hard when Must and soft penalty otherwise), plus an option that the league uses all listed nights every week."),
    ("Game-field overflow order:", "Ordered list of game fields per league; fields beyond primary act as overflow game fields used only when earlier fields are full that night, and are counted in the capacity check and validator."),
    ("Minimum games per team at a named field:", "Enforced in the solver using the ordered fallback (weeknights at that field without costing home leagues games, then Saturdays at that field, then overflow fallback field) and checked by the capacity check."),
    ("Saturday field/time arrangement:", "Toggleable dedicated-field split when two leagues share two fields on Saturdays (hard when Must, soft penalty otherwise). Optional Window Start / Window End columns give each row an inclusive date window: the first league listed uses the first field and the second league uses the second field, including scrimmages and special games. Add one row per window to swap fields mid-season. Without a window, the solver chooses either orientation for each Saturday."),
    ("Per-league times & lengths:", "Weekday game start times, weekday practice start times, practice/event lengths in minutes, and Saturday start times per league, plus per-league Override tab start dates (all enforced)."),
    ("Last event of season must be a game:", "Soft rule; Yes/No turns the existing soft preference on or off."),
    ("Bye-team practice after last Saturday game:", "Default No; read but not yet enforced."),
    ("Multi-team coach overlap avoidance:", "Soft rule; No turns the avoidance off."),
    ("Overflow practice fields allowed:", "Per league; No stops that league from using its overflow practice fields."),
    ("Practice-only nights still allow other leagues' games:", "Yes matches current behavior; No is read but not yet enforced."),
    ("Opening Day blocks practices too:", "Per league; No lets that league practice during its 'No Other Events' dates such as Opening Day."),
    ("Rainouts move practices before games:", "Yes keeps the practice-first rainout preference; No weighs moved games and practices equally."),
    ("Prefer solo practices:", "Reference only; the per-field toggle stays on Fields & Rules. Nice to have, first in the bend order."),
    ("Strict opponent rotation / balance:", "Nice to have, second in the bend order; read but not yet enforced as a setting."),
    ("Bend order:", "Exact order for Stage 3a practice flex levers and weighted approximation for Stage 4 soft preferences (solo practices and strict opponent rotation bend first by default)."),
]


ABOUT_RED = "#D4202E"


def _about_heading(text: str) -> None:
    """Section heading in the standard league red, all at the same smaller size."""
    import html

    st.markdown(
        f'<h3 class="about-heading" style="color:{ABOUT_RED}; font-size:1.25rem; font-weight:700; '
        f'margin:0.9rem 0 0.35rem 0; padding:0;">{html.escape(text)}</h3>',
        unsafe_allow_html=True,
    )


def _about_group_label(text: str) -> None:
    import html

    st.markdown(
        f'<p class="bll-about-group" style="margin:0.55rem 0 0.2rem 0;">{html.escape(text)}</p>',
        unsafe_allow_html=True,
    )


def _about_table(items: List[tuple]) -> None:
    """Two-column table: the bold item name, then its description (wraps fully)."""
    import html

    rows = "".join(
        "<tr>"
        f'<td class="about-item">{html.escape(str(label).rstrip(":").strip())}</td>'
        f'<td class="about-desc">{html.escape(str(text).strip())}</td>'
        "</tr>"
        for label, text in items
    )
    st.markdown(
        '<table class="about-table"><thead><tr><th>Item</th><th>Description</th></tr></thead>'
        f"<tbody>{rows}</tbody></table>",
        unsafe_allow_html=True,
    )


def render_about_tab(
    cfg: SeasonConfig,
    sched_df: Optional[pd.DataFrame],
    user: Optional[Dict[str, Any]] = None,
    log_audit: Optional[AuditFn] = None,
) -> None:
    """Render the About the Scheduler tab: Quick Links first, then overview and constraints as tables."""
    with st.container(border=True, key="about_quick_links_card"):
        st.markdown(
            '<p class="bll-quick-links-title" style="margin:0;">Quick Links</p>',
            unsafe_allow_html=True,
        )
        with st.container(key="about_quick_links_row"):
            q1, q2 = st.columns(2, gap=None)
            q1.link_button("BLL Scheduling Guidelines", ABOUT_GUIDELINES_URL, width="stretch")
            q2.link_button("Scheduling App Shared Folder", ABOUT_SHARED_FOLDER_URL, width="stretch")

    _about_heading("About the Bellaire Little League Scheduler")
    st.markdown(ABOUT_INTRO)

    _about_heading("What You Can Do Here")
    _about_table(ABOUT_FEATURES)

    _about_heading("Constraints & Rules We Handle")
    _about_group_label("Hard Constraints (Always Enforced)")
    _about_table(ABOUT_HARD_CONSTRAINTS)
    _about_group_label("Soft Preferences (Optimized, Never Block a Schedule)")
    _about_table(ABOUT_SOFT_PREFERENCES)
    _about_group_label("Ordered Flex Rules (Fallback Only)")
    _about_table(ABOUT_FLEX_RULES)
    _about_group_label("Soft and Flex Rules Tab (Optional)")
    _about_table(ABOUT_SOFT_FLEX_TAB)

    if user is not None and log_audit is not None:
        st.divider()
        render_guidelines_tab(user, log_audit, embedded=True)

    st.caption(
        "Questions about the schedule, rules, constraints, or audit trail? Use **Ask the Scheduler** in the left sidebar."
    )
