"""
Free Email Notifications & Copy-Paste RainedOut Alert Generator.

Supports:
  - Per-season contact list (board, commissioner, coach, family) with CSV import/export
  - Targeted recipient selection from a rainout disruption_report
  - Plain-text & HTML email draft + RFC 5322 .eml download
  - Copy-paste RainedOut SMS blurb ($0 cost)
  - Free SMTP (e.g. Gmail / Google Workspace App Password) OR Resend API (free tier)
"""

from __future__ import annotations

import csv
import html
import io
import json
import os
import smtplib
import urllib.error
import urllib.request
from email.message import EmailMessage
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple, Union

import pandas as pd

from .storage import (
    _atomic_write_text,
    _validate_season_id,
    seasons_dir,
    slugify_season_id,
)

CONTACTS_FILENAME = "contacts.json"
VALID_ROLES = ("board", "commissioner", "coach", "family")


def _resolve_season_id(season_id: str) -> str:
    try:
        return _validate_season_id(season_id)
    except Exception:
        return slugify_season_id(season_id or "default-season")


def contacts_path(season_id: str) -> Path:
    return seasons_dir() / _resolve_season_id(season_id) / CONTACTS_FILENAME


def _normalize_contact(row: Dict[str, Any]) -> Optional[Dict[str, str]]:
    email = str(row.get("email") or "").strip().lower()
    if not email or "@" not in email:
        return None
    role = str(row.get("role") or "family").strip().lower()
    if role not in VALID_ROLES:
        role = "family"
    return {
        "name": str(row.get("name") or "").strip() or email.split("@")[0],
        "email": email,
        "role": role,
        "division": str(row.get("division") or "").strip(),
        "team": str(row.get("team") or "").strip(),
    }


def load_contacts(season_id: str) -> List[Dict[str, str]]:
    """Load season contacts from seasons/<season_id>/contacts.json."""
    p = contacts_path(season_id)
    if not p.exists():
        return []
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return []
    out: List[Dict[str, str]] = []
    for item in data if isinstance(data, list) else []:
        norm = _normalize_contact(item) if isinstance(item, dict) else None
        if norm:
            out.append(norm)
    return out


def save_contacts(season_id: str, contacts: Sequence[Dict[str, Any]]) -> List[Dict[str, str]]:
    """Validate, normalize, and atomically save season contacts."""
    from .auth import require_edit_permission
    require_edit_permission()
    cleaned: List[Dict[str, str]] = []
    seen: Set[Tuple[str, str, str]] = set()
    for row in contacts:
        norm = _normalize_contact(row)
        if not norm:
            continue
        key = (norm["email"], norm["role"], norm["team"].lower())
        if key in seen:
            continue
        seen.add(key)
        cleaned.append(norm)
    _atomic_write_text(contacts_path(season_id), json.dumps(cleaned, indent=2))
    return cleaned


def contacts_from_csv(csv_data: Union[bytes, str]) -> List[Dict[str, str]]:
    """Parse contacts from CSV (columns: name, email, role, division, team)."""
    text = csv_data.decode("utf-8-sig") if isinstance(csv_data, bytes) else csv_data
    reader = csv.DictReader(io.StringIO(text))
    out: List[Dict[str, str]] = []
    for raw in reader:
        lowered = {str(k or "").strip().lower(): (v or "").strip() for k, v in raw.items()}
        norm = _normalize_contact(
            {
                "name": lowered.get("name", ""),
                "email": lowered.get("email", ""),
                "role": lowered.get("role", "family"),
                "division": lowered.get("division", lowered.get("league", "")),
                "team": lowered.get("team", ""),
            }
        )
        if norm:
            out.append(norm)
    return out


def contacts_to_csv(contacts: Sequence[Dict[str, Any]]) -> bytes:
    """Export contacts list to UTF-8 CSV bytes."""
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=["name", "email", "role", "division", "team"])
    writer.writeheader()
    for c in contacts:
        writer.writerow(
            {
                "name": c.get("name", ""),
                "email": c.get("email", ""),
                "role": c.get("role", ""),
                "division": c.get("division", ""),
                "team": c.get("team", ""),
            }
        )
    return buf.getvalue().encode("utf-8")


def _parse_affected_teams(affected_teams: Sequence[str]) -> Tuple[Set[Tuple[str, str]], Set[str], Set[str]]:
    """Parse ['AL: AL-3', 'NL-1'] into exact (div, team) pairs, team names, and divisions."""
    div_team_pairs: Set[Tuple[str, str]] = set()
    team_names: Set[str] = set()
    divisions: Set[str] = set()
    for item in affected_teams:
        s = str(item or "").strip()
        if not s:
            continue
        if ":" in s:
            div_part, team_part = s.split(":", 1)
            d = div_part.strip().lower()
            t = team_part.strip().lower()
            if d and t:
                div_team_pairs.add((d, t))
            if d:
                divisions.add(d)
            if t:
                team_names.add(t)
        else:
            team_names.add(s.lower())
    return div_team_pairs, team_names, divisions


def select_affected_recipients(
    contacts: Sequence[Dict[str, str]],
    affected_teams: Sequence[str],
    include_board: bool = True,
    include_commissioners: bool = True,
) -> List[Dict[str, str]]:
    """Pick exact coaches/families of affected teams plus board members & relevant commissioners."""
    div_team_pairs, team_names, affected_divs = _parse_affected_teams(affected_teams)
    selected: List[Dict[str, str]] = []
    seen_emails: Set[str] = set()

    for c in contacts:
        email = str(c.get("email") or "").strip().lower()
        if not email or email in seen_emails:
            continue
        role = str(c.get("role") or "").strip().lower()
        c_div = str(c.get("division") or "").strip().lower()
        c_team = str(c.get("team") or "").strip().lower()

        match = False
        if role == "board" and include_board:
            match = True
        elif role == "commissioner" and include_commissioners:
            if not c_div or not affected_divs or c_div in affected_divs:
                match = True
        elif role in ("coach", "family"):
            if c_div and c_team and (c_div, c_team) in div_team_pairs:
                match = True
            elif c_team and c_team in team_names:
                match = True

        if match:
            seen_emails.add(email)
            selected.append(dict(c))

    return selected


def _extract_diff_rows(disruption_report: Dict[str, Any]) -> List[Dict[str, Any]]:
    df = disruption_report.get("moved_events_df")
    if isinstance(df, pd.DataFrame):
        return df.to_dict(orient="records")
    if isinstance(df, list):
        return [dict(r) for r in df]
    return []


def _format_event_line(r: Dict[str, Any]) -> str:
    matchup = str(r.get("Home", ""))
    away = str(r.get("Away", "") or "")
    if away:
        sep = " vs " if r.get("Type") == "Game" else " & "
        matchup = f"{matchup}{sep}{away}"
    return (
        f"[{r.get('Division', '')}] {r.get('Type', '')}: {matchup} — "
        f"{r.get('Date', '')} {r.get('Time', '')} @ {r.get('Field', '')}"
    )


def build_rainout_email_draft(
    season_name: str,
    disruption_report: Dict[str, Any],
    as_of_date: Any = None,
) -> Dict[str, str]:
    """Generate a clear subject, plain-text body, and HTML body for a rainout update."""
    rows = _extract_diff_rows(disruption_report)
    rained_out = [r for r in rows if "Rained Out" in str(r.get("Change", ""))]
    moved_old = [r for r in rows if "Moved" in str(r.get("Change", ""))]
    scheduled_new = [r for r in rows if "New Slot" in str(r.get("Change", ""))]
    affected = disruption_report.get("teams_affected_list") or []

    date_suffix = f" ({as_of_date})" if as_of_date else ""
    subject = f"Bellaire Little League — {season_name} Schedule Update{date_suffix}"

    lines = [
        "Hello Bellaire Little League Coaches, Families, and Board Members,",
        "",
        f"Due to weather/rainouts{date_suffix}, the {season_name} schedule has been updated "
        "using our minimal-disruption rescheduler so that only the teams listed below are affected.",
        "",
        f"Affected Teams ({len(affected)}): " + (", ".join(affected) if affected else "See details below"),
        "",
    ]
    if rained_out:
        lines.append("RAINED OUT / CANCELLED:")
        for r in rained_out:
            lines.append(f"  - {_format_event_line(r)}")
        lines.append("")
    if moved_old:
        lines.append("PREVIOUSLY SCHEDULED (MOVED):")
        for r in moved_old:
            lines.append(f"  - {_format_event_line(r)}")
        lines.append("")
    if scheduled_new:
        lines.append("NEW / RESCHEDULED SLOTS:")
        for r in scheduled_new:
            lines.append(f"  - {_format_event_line(r)}")
        lines.append("")

    lines.extend(
        [
            "All other teams, games, and practices remain UNCHANGED.",
            "",
            "Thank you for your flexibility,",
            "Bellaire Little League Scheduling",
        ]
    )
    text_body = "\n".join(lines)

    def _html_list(items: List[Dict[str, Any]]) -> str:
        if not items:
            return ""
        lis = "".join(f"<li>{html.escape(_format_event_line(r))}</li>" for r in items)
        return f"<ul>{lis}</ul>"

    html_parts = [
        "<div style='font-family:Arial,sans-serif;color:#222;line-height:1.5;'>",
        f"<h3 style='color:#ED2D3A;margin-bottom:4px;'>Bellaire Little League — {html.escape(season_name)} Schedule Update</h3>",
        f"<p>Due to weather/rainouts{html.escape(date_suffix)}, the schedule has been updated with minimal disruption.</p>",
        f"<p><strong>Affected Teams ({len(affected)}):</strong> {html.escape(', '.join(affected) if affected else 'See details below')}</p>",
    ]
    if rained_out:
        html_parts.append("<h4>Rained Out / Cancelled</h4>" + _html_list(rained_out))
    if moved_old:
        html_parts.append("<h4>Previously Scheduled (Moved)</h4>" + _html_list(moved_old))
    if scheduled_new:
        html_parts.append("<h4>New / Rescheduled Slots</h4>" + _html_list(scheduled_new))
    html_parts.append(
        "<p><strong>All other teams, games, and practices remain unchanged.</strong></p>"
        "<p>Thank you,<br/>Bellaire Little League Scheduling</p></div>"
    )
    html_body = "".join(html_parts)

    return {"subject": subject, "text_body": text_body, "html_body": html_body}


def build_rainedout_sms_blurb(season_name: str, disruption_report: Dict[str, Any]) -> str:
    """Produce a concise copy-paste blurb for BLL existing RainedOut text alert service."""
    rows = _extract_diff_rows(disruption_report)
    scheduled_new = [r for r in rows if "New Slot" in str(r.get("Change", ""))]
    affected = disruption_report.get("teams_affected_list") or []
    rained_n = int(disruption_report.get("rained_out_count", 0))

    header = f"BLL {season_name} Rainout Update: {rained_n} event(s) rescheduled."
    if affected:
        team_str = ", ".join(t.split(": ", 1)[-1] for t in affected[:6])
        if len(affected) > 6:
            team_str += f" (+{len(affected) - 6} more)"
        header += f" Affected: {team_str}."

    slot_bits = []
    for r in scheduled_new[:4]:
        matchup = str(r.get("Home", "")) + (f" v {r['Away']}" if r.get("Away") else "")
        slot_bits.append(f"{matchup} -> {r.get('Date')} {r.get('Time')} @ {r.get('Field')}")
    if len(scheduled_new) > 4:
        slot_bits.append(f"+{len(scheduled_new) - 4} more (check email/calendar)")

    parts = [header]
    if slot_bits:
        parts.append("New slots: " + "; ".join(slot_bits) + ".")
    parts.append("All other teams unchanged.")
    return " ".join(parts)


def build_eml_bytes(
    subject: str,
    text_body: str,
    recipients: Sequence[str],
    sender: str = "scheduler@bellairell.org",
    html_body: Optional[str] = None,
) -> bytes:
    """Build a downloadable RFC 5322 .eml message."""
    msg = EmailMessage()
    msg["From"] = sender
    msg["To"] = ", ".join(recipients) if recipients else sender
    msg["Subject"] = subject
    msg.set_content(text_body)
    if html_body:
        msg.add_alternative(html_body, subtype="html")
    return msg.as_bytes()


def is_email_configured() -> Dict[str, Any]:
    """Check whether free SMTP or Resend is configured in environment variables."""
    if os.environ.get("RESEND_API_KEY", "").strip():
        return {"configured": True, "provider": "resend"}
    if os.environ.get("BLL_SMTP_HOST", "").strip() and os.environ.get("BLL_SMTP_USER", "").strip():
        return {"configured": True, "provider": "smtp"}
    return {"configured": False, "provider": "none"}


def send_email_notification(
    recipients: Sequence[str],
    subject: str,
    text_body: str,
    html_body: Optional[str] = None,
    dry_run: bool = False,
) -> Dict[str, Any]:
    """Send an email via Resend or SMTP, or return a dry-run preview with .eml bytes."""
    from .auth import require_edit_permission
    require_edit_permission()
    clean_recips = [str(r).strip() for r in recipients if str(r or "").strip() and "@" in str(r)]
    sender = (
        os.environ.get("BLL_SMTP_FROM", "").strip()
        or os.environ.get("BLL_SMTP_USER", "").strip()
        or "scheduler@bellairell.org"
    )
    eml_bytes = build_eml_bytes(subject, text_body, clean_recips, sender=sender, html_body=html_body)

    cfg = is_email_configured()
    if dry_run or not cfg["configured"]:
        reason = (
            "Dry-run preview generated."
            if dry_run
            else "Email delivery is not configured yet (set BLL_SMTP_HOST/USER/PASSWORD or RESEND_API_KEY). Download the .eml file to send from your mail client."
        )
        return {
            "sent": False,
            "dry_run": True,
            "provider": cfg["provider"],
            "recipient_count": len(clean_recips),
            "recipients": clean_recips,
            "eml_bytes": eml_bytes,
            "message": reason,
        }

    if not clean_recips:
        return {
            "sent": False,
            "dry_run": False,
            "provider": cfg["provider"],
            "recipient_count": 0,
            "recipients": [],
            "eml_bytes": eml_bytes,
            "message": "No valid recipients selected.",
        }

    if cfg["provider"] == "resend":
        api_key = os.environ["RESEND_API_KEY"].strip()
        payload = {
            "from": sender,
            "to": clean_recips,
            "subject": subject,
            "text": text_body,
        }
        if html_body:
            payload["html"] = html_body
        req = urllib.request.Request(
            "https://api.resend.com/emails",
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                body = resp.read().decode("utf-8", errors="replace")
            return {
                "sent": True,
                "dry_run": False,
                "provider": "resend",
                "recipient_count": len(clean_recips),
                "recipients": clean_recips,
                "eml_bytes": eml_bytes,
                "message": f"Sent via Resend to {len(clean_recips)} recipient(s). ({body[:120]})",
            }
        except urllib.error.URLError as exc:
            raise RuntimeError(f"Resend email delivery failed: {exc}") from exc

    host = os.environ["BLL_SMTP_HOST"].strip()
    port = int(os.environ.get("BLL_SMTP_PORT", "587").strip() or "587")
    user = os.environ["BLL_SMTP_USER"].strip()
    password = os.environ.get("BLL_SMTP_PASSWORD", "").strip()

    msg = EmailMessage()
    msg["From"] = sender
    msg["To"] = sender
    msg["Bcc"] = ", ".join(clean_recips)
    msg["Subject"] = subject
    msg.set_content(text_body)
    if html_body:
        msg.add_alternative(html_body, subtype="html")

    if port == 465:
        with smtplib.SMTP_SSL(host, port, timeout=20) as server:
            if password:
                server.login(user, password)
            server.send_message(msg)
    else:
        with smtplib.SMTP(host, port, timeout=20) as server:
            server.ehlo()
            server.starttls()
            if password:
                server.login(user, password)
            server.send_message(msg)

    return {
        "sent": True,
        "dry_run": False,
        "provider": "smtp",
        "recipient_count": len(clean_recips),
        "recipients": clean_recips,
        "eml_bytes": eml_bytes,
        "message": f"Sent via SMTP ({host}) to {len(clean_recips)} recipient(s).",
    }
