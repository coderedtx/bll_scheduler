"""
Interactive What-If & Master Guidelines Assistant for the BLL Scheduler.

Operates cleanly in two modes:
  1. Live LLM mode (when GEMINI_API_KEY, XAI_API_KEY, or OPENAI_API_KEY is set in env or supplied):
     calls the OpenAI-compatible chat completions endpoint with the active
     Master Guidelines, SeasonConfig summary, Schedule summary, and any
     deterministic what-if simulation results injected into context.
  2. Built-in Deterministic Local Mode (zero API key required, always available):
     - Guidelines Q&A (searches active Master Guidelines by section/keywords;
       explicitly reports when a topic is NOT covered)
     - Schedule & Team Stats Q&A (team games/practices, H/A, early/late, field load)
     - Read-only What-If Field Closure / Rainout Simulator via find_surgical_makeups
"""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime
from typing import Any, Dict, List, Optional, Sequence, Tuple

import pandas as pd

from . import audit
from .config import SeasonConfig, time_to_minutes
from .guidelines import get_current_guidelines
from .rainouts import find_surgical_makeups

_STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "can", "could", "do", "does",
    "for", "from", "have", "how", "i", "if", "in", "is", "it", "me", "my", "of",
    "on", "or", "our", "rule", "rules", "guideline", "guidelines", "say", "says",
    "should", "tell", "that", "the", "their", "them", "there", "these", "they",
    "this", "to", "us", "was", "we", "what", "when", "where", "which", "who",
    "why", "will", "with", "would", "about", "any", "covered", "policy", "does",
}


def _infer_provider_from_key(api_key: str) -> str:
    """Infer LLM provider from an API key prefix."""
    k = (api_key or "").strip()
    if k.startswith(("AIza", "AQ.")):
        return "gemini"
    if k.startswith("xai-"):
        return "xai"
    if k.startswith("sk-"):
        return "openai"
    return "gemini"


def _provider_config(provider: str) -> Dict[str, Any]:
    if provider == "gemini":
        model = (
            os.environ.get("BLL_GEMINI_MODEL", "").strip()
            or os.environ.get("BLL_LLM_MODEL", "").strip()
            or "gemini-3.5-flash-lite"
        )
        return {
            "configured": True,
            "provider": "gemini",
            "model": model,
            "endpoint": f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
        }
    if provider == "xai":
        model = os.environ.get("BLL_LLM_MODEL", "grok-3-mini").strip() or "grok-3-mini"
        return {
            "configured": True,
            "provider": "xai",
            "model": model,
            "endpoint": "https://api.x.ai/v1/chat/completions",
        }
    model = os.environ.get("BLL_LLM_MODEL", "gpt-4o-mini").strip() or "gpt-4o-mini"
    return {
        "configured": True,
        "provider": "openai",
        "model": model,
        "endpoint": "https://api.openai.com/v1/chat/completions",
    }


def is_llm_configured(api_key_override: Optional[str] = None) -> Dict[str, Any]:
    """Return whether an external LLM API key is configured in env vars or an explicit session override."""
    override = (api_key_override or "").strip()
    if override:
        return _provider_config(_infer_provider_from_key(override))
    if os.environ.get("GEMINI_API_KEY", "").strip():
        return _provider_config("gemini")
    if os.environ.get("XAI_API_KEY", "").strip():
        return _provider_config("xai")
    if os.environ.get("OPENAI_API_KEY", "").strip():
        return _provider_config("openai")
    return {"configured": False, "provider": "local", "model": "deterministic-local", "endpoint": ""}


def _tokenize(text: str) -> List[str]:
    words = re.findall(r"[a-z0-9]+", str(text or "").lower())
    return [w for w in words if len(w) >= 2 and w not in _STOPWORDS]


def _split_markdown_sections(md_text: str) -> List[Tuple[str, str]]:
    """Split Markdown into (heading, body) sections."""
    sections: List[Tuple[str, str]] = []
    cur_heading = "Overview"
    cur_lines: List[str] = []
    for line in (md_text or "").splitlines():
        m = re.match(r"^(#{1,4})\s+(.*)$", line.strip())
        if m:
            if cur_lines:
                sections.append((cur_heading, "\n".join(cur_lines).strip()))
            cur_heading = m.group(2).strip()
            cur_lines = []
        else:
            cur_lines.append(line)
    if cur_lines:
        sections.append((cur_heading, "\n".join(cur_lines).strip()))
    return [(h, b) for h, b in sections if b or h]


def search_guidelines(
    question: str,
    guidelines_md: str,
    version_label: str = "Fall 2026 RevA",
    max_sections: int = 3,
) -> Dict[str, Any]:
    """Search the active Master Guidelines and return matching excerpts or explicit not-covered."""
    tokens = _tokenize(question)
    if not tokens:
        return {
            "found": False,
            "version_label": version_label,
            "matches": [],
            "answer": f"Please ask a specific question about the {version_label} scheduling guidelines.",
        }

    sections = _split_markdown_sections(guidelines_md)
    scored: List[Tuple[float, str, str, List[str]]] = []
    for heading, body in sections:
        h_low = heading.lower()
        b_low = body.lower()
        h_words = set(re.findall(r"[a-z0-9]+", h_low))
        b_words = set(re.findall(r"[a-z0-9]+", b_low))
        score = 0.0
        matched_terms: List[str] = []
        for tok in tokens:
            stem = tok[:-1] if len(tok) > 4 and tok.endswith("s") else tok
            if tok in h_words or (len(stem) >= 4 and any(w.startswith(stem) for w in h_words)):
                score += 3.0
                matched_terms.append(tok)
            elif tok in b_words or (len(stem) >= 4 and any(w.startswith(stem) for w in b_words)):
                score += 1.2
                matched_terms.append(tok)
        if score > 0:
            scored.append((score, heading, body, sorted(set(matched_terms))))

    scored.sort(key=lambda x: x[0], reverse=True)
    # Require meaningful match: at least 1 strong heading/keyword hit or 2+ body hits
    top = [s for s in scored if s[0] >= 1.2][:max_sections]
    if not top:
        return {
            "found": False,
            "version_label": version_label,
            "matches": [],
            "answer": (
                f"Not covered in the current guidelines ({version_label}). "
                "No matching rule section was found for your query."
            ),
        }

    matches = []
    parts = [f"**Matching Guidelines ({version_label}):**"]
    for score, heading, body, terms in top:
        excerpt = body[:700] + ("..." if len(body) > 700 else "")
        matches.append({"heading": heading, "excerpt": excerpt, "matched_terms": terms, "score": score})
        parts.append(f"\n### {heading}\n{excerpt}")

    return {
        "found": True,
        "version_label": version_label,
        "matches": matches,
        "answer": "\n".join(parts),
    }


def _to_date_safe(val: Any) -> Optional[date]:
    if isinstance(val, datetime):
        return val.date()
    if isinstance(val, date):
        return val
    if not val:
        return None
    try:
        return pd.to_datetime(val).date()
    except Exception:
        return None


def simulate_field_closure(
    config: SeasonConfig,
    schedule_df: Optional[pd.DataFrame],
    field_name: str,
    target_date: Any,
    allow_overflow: bool = True,
) -> Dict[str, Any]:
    """Read-only What-If simulator: what happens if field_name is closed on target_date?"""
    dt = _to_date_safe(target_date)
    if dt is None:
        return {
            "field": field_name,
            "date": str(target_date),
            "affected_count": 0,
            "affected_teams": [],
            "affected_events": [],
            "makeup_options": {},
            "summary_markdown": f"Could not parse date {target_date!r}.",
        }
    if schedule_df is None or schedule_df.empty:
        return {
            "field": field_name,
            "date": dt.isoformat(),
            "affected_count": 0,
            "affected_teams": [],
            "affected_events": [],
            "makeup_options": {},
            "summary_markdown": "No active schedule is loaded yet. Generate or load a schedule first.",
        }

    active = schedule_df[schedule_df["Type"].isin(["Game", "Practice"])].copy()
    active["_d"] = active["Date"].map(_to_date_safe)
    fl = str(field_name or "").strip().lower()
    hit = active[(active["_d"] == dt) & (active["Field"].astype(str).str.strip().str.lower() == fl)]

    if hit.empty:
        return {
            "field": field_name,
            "date": dt.isoformat(),
            "affected_count": 0,
            "affected_teams": [],
            "affected_events": [],
            "makeup_options": {},
            "summary_markdown": f"No games or practices are scheduled on **{field_name}** on **{dt.isoformat()}** — closing it causes **0 disruptions**.",
        }

    hit_indices = [int(i) for i in hit.index.tolist()]
    cands = find_surgical_makeups(
        config,
        schedule_df,
        hit_indices,
        as_of_date=dt,
        allow_overflow=allow_overflow,
    )

    affected_teams_set = set()
    affected_events = []
    makeup_options: Dict[int, List[Dict[str, Any]]] = {}
    md_lines = [
        f"### What-If Simulation: **{field_name}** closed on **{dt.isoformat()}** (Read-Only)",
        f"- **Displaced events:** {len(hit_indices)}",
    ]

    for idx, row in hit.iterrows():
        for t in (row["Home"], row["Away"]):
            if t:
                affected_teams_set.add(f"{row['League']}: {t}")
        ev_info = {
            "index": int(idx),
            "Division": row["League"],
            "Type": row["Type"],
            "Date": dt.isoformat(),
            "Time": row["Time"],
            "Field": row["Field"],
            "Home": row["Home"],
            "Away": row["Away"],
        }
        affected_events.append(ev_info)
        cdf = cands.get(int(idx), pd.DataFrame())
        opts = cdf.to_dict(orient="records") if isinstance(cdf, pd.DataFrame) and not cdf.empty else []
        makeup_options[int(idx)] = opts

    affected_teams = sorted(affected_teams_set)
    md_lines.append(f"- **Affected teams ({len(affected_teams)}):** " + ", ".join(affected_teams))
    md_lines.append("")
    for ev in affected_events:
        matchup = ev["Home"] + (f" vs {ev['Away']}" if ev["Away"] else "")
        md_lines.append(f"**#{ev['index']} [{ev['Division']}] {ev['Type']}: {matchup}** ({ev['Time']} @ {ev['Field']})")
        opts = makeup_options.get(ev["index"], [])
        if not opts:
            md_lines.append("  - No direct open surgical slot found — use Minimal-Disruption Re-Solve in the Rainout Rescheduler tab.")
        else:
            for o in opts[:3]:
                ov = " [Overflow]" if o.get("Overflow") else ""
                md_lines.append(f"  - Legal makeup option: **{o['Date']} ({o['Day']}) {o['Time']} @ {o['Field']}**{ov}")

    return {
        "field": field_name,
        "date": dt.isoformat(),
        "affected_count": len(affected_events),
        "affected_teams": affected_teams,
        "affected_events": affected_events,
        "makeup_options": makeup_options,
        "summary_markdown": "\n".join(md_lines),
    }


def _try_parse_field_closure_question(
    question: str,
    config: SeasonConfig,
) -> Optional[Tuple[str, date]]:
    q = str(question or "")
    q_low = q.lower()
    if not any(k in q_low for k in ("closed", "close", "rainout", "rained out", "unavailable", "what if", "what-if", "makeup") ):
        return None
    field_names: List[str] = []
    for d in config.divisions:
        for fn in list(d.game_fields) + list(d.overflow_game_fields) + list(d.practice_fields) + list(d.overflow_practice_fields):
            if fn and fn not in field_names:
                field_names.append(fn)
    field_names.sort(key=len, reverse=True)
    matched_field = None
    for fn in field_names:
        if fn.lower() in q_low:
            matched_field = fn
            break
    if not matched_field:
        return None
    m_iso = re.search(r"\b(20\d{2}-\d{2}-\d{2})\b", q)
    if m_iso:
        dt = _to_date_safe(m_iso.group(1))
        if dt:
            return (matched_field, dt)
    m_md = re.search(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\s+(\d{1,2})(?:,?\s*(20\d{2}))?\b", q_low)
    if m_md:
        yr = m_md.group(3) or str(config.games_start.year)
        dt = _to_date_safe(f"{m_md.group(1)} {m_md.group(2)} {yr}")
        if dt:
            return (matched_field, dt)
    return None


def _is_field_utilization_question(q_low: str) -> bool:
    if any(k in q_low for k in ("field load", "field utilization", "field utilisation", "busiest field", "how many games on")):
        return True
    return bool(
        "field" in q_low
        and any(k in q_low for k in ("utilization", "utilisation", "utilized", "utilised"))
    )


def _try_schedule_stats_answer(
    question: str,
    config: SeasonConfig,
    schedule_df: Optional[pd.DataFrame],
) -> Optional[str]:
    if schedule_df is None or schedule_df.empty:
        return None
    q_low = str(question or "").lower()
    active = schedule_df[schedule_df["Type"].isin(["Game", "Practice"])].copy()
    if active.empty and not _is_field_utilization_question(q_low):
        return None

    from .utilization import analyze_league_limits, compute_utilization, utilization_markdown, format_pct

    asks_utilization = _is_field_utilization_question(q_low)
    asks_limits = any(k in q_low for k in (
        "limiting each", "limiting the", "what's limiting", "what is limiting",
        "whats limiting", "limiting factor", "league limits",
    ))
    if asks_utilization or asks_limits:
        u = compute_utilization(config, schedule_df)
        parts = []
        if asks_utilization:
            matched = []
            remaining_q = q_low
            for f in sorted(u.fields, key=len, reverse=True):
                pattern = r"(?<!\w)" + re.escape(f.lower()) + r"(?!\w)"
                if re.search(pattern, remaining_q):
                    matched.append(f)
                    remaining_q = re.sub(pattern, " ", remaining_q)
            matched = [f for f in u.fields if f in matched]
            parts.append(utilization_markdown(u, matched or None))
            if "busiest field" in q_low:
                rated = [(f, u.get(f)) for f in u.fields if u.get(f).pct is not None]
                if rated:
                    top = max(v.pct for _, v in rated)
                    winners = [f for f, v in rated if abs(v.pct - top) < 1e-9]
                    parts.append(f"Highest utilization: **{', '.join(winners)}** ({format_pct(top)}).")
        if asks_limits:
            lines = ["**What's limiting each league:**"]
            lines.extend("- " + lim.summary for lim in analyze_league_limits(config, schedule_df, utilization=u))
            parts.append("\n".join(lines))
        return "\n\n".join(parts)

    # Check if a specific team is mentioned
    for div in config.divisions:
        for team in div.teams:
            if re.search(rf"\b{re.escape(team.lower())}\b", q_low):
                t_rows = active[(active["Home"] == team) | (active["Away"] == team)]
                games = t_rows[t_rows["Type"] == "Game"]
                pracs = t_rows[t_rows["Type"] == "Practice"]
                home_n = int((games["Home"] == team).sum())
                away_n = int((games["Away"] == team).sum())
                early_n = int((games["Time"].map(time_to_minutes) < 18 * 60).sum()) if not games.empty else 0
                late_n = int((games["Time"].map(time_to_minutes) >= 18 * 60).sum()) if not games.empty else 0
                return (
                    f"**Team Summary — {team} ({div.code}):**\n"
                    f"- **Games:** {len(games)} (Home: {home_n}, Away: {away_n})\n"
                    f"- **Practices:** {len(pracs)}\n"
                    f"- **Early (<6 PM) / Late (>=6 PM) Games:** {early_n} / {late_n}\n"
                    f"- **Fields used:** " + ", ".join(sorted(t_rows["Field"].unique().tolist()))
                )

    return None



def _capacity_text(capacity_report: Any) -> str:
    if capacity_report is None:
        return ""
    try:
        if hasattr(capacity_report, "to_text"):
            return str(capacity_report.to_text(include_ok=True))
        if isinstance(capacity_report, dict):
            lines = [str(capacity_report.get("summary") or "")]
            for f in capacity_report.get("findings") or []:
                if isinstance(f, dict):
                    lines.append(f"[{f.get('severity', '')}] {f.get('message', '')}")
            return "\n".join(l for l in lines if l.strip())
        return str(capacity_report)
    except Exception:
        return ""


def _soft_flex_lines(config: SeasonConfig) -> List[str]:
    lines: List[str] = []
    for r in getattr(config, "soft_flex_rules", None) or []:
        d = r.to_dict() if hasattr(r, "to_dict") else (r if isinstance(r, dict) else {})
        label = str(d.get("label") or d.get("rule") or "").strip()
        if not label:
            continue
        bits = [f"league {d.get('league') or 'All'}"]
        if d.get("field_name"):
            bits.append(f"field {d['field_name']}")
        if d.get("setting_min") not in (None, ""):
            bits.append(f"setting/min {d['setting_min']}")
        if d.get("min_value") is not None:
            bits.append(f"min {d['min_value']}")
        if d.get("target") is not None:
            bits.append(f"target {d['target']}")
        if d.get("max_value") is not None:
            bits.append(f"max {d['max_value']}")
        if d.get("mode_toggle"):
            bits.append(f"toggle {d['mode_toggle']}")
        if d.get("allowed_nights"):
            bits.append("nights " + ",".join(str(n) for n in d["allowed_nights"]))
        if d.get("counts"):
            bits.append(f"counts {d['counts']}")
        if d.get("priority"):
            bits.append(f"priority {d['priority']}")
        if d.get("bend_order") is not None:
            bits.append(f"bend order {d['bend_order']}")
        if d.get("window_start") or d.get("window_end"):
            bits.append(f"window {d.get('window_start') or 'start'} to {d.get('window_end') or 'end'}")
        if d.get("notes"):
            bits.append(f"notes: {d['notes']}")
        lines.append(f"- {label} (" + "; ".join(bits) + ")")
    return lines


def _audit_lines(audit_entries: Optional[Sequence[Dict[str, Any]]], limit: int = 15) -> List[str]:
    entries = list(audit_entries or [])
    if not entries:
        return []
    # Accept chronological or newest-first input; show newest first.
    try:
        entries = sorted(entries, key=lambda e: str(e.get("timestamp_utc") or ""), reverse=True)
    except Exception:
        pass
    out = []
    for e in entries[:limit]:
        who = e.get("user_name") or e.get("user_email") or "unknown"
        out.append(f"- {audit.format_central_prevailing_time(e.get('timestamp_utc', ''))} · {who} · {e.get('action', '')}: {e.get('summary', '')}")
    return out


def build_extra_context(
    config: SeasonConfig,
    run_summary: Optional[str] = None,
    capacity_report: Any = None,
    audit_entries: Optional[Sequence[Dict[str, Any]]] = None,
) -> Dict[str, str]:
    """Collect the Run Summary, Capacity Check, Soft and Flex Rules, and recent Audit Log as text."""
    soft = _soft_flex_lines(config)
    audit_lines = _audit_lines(audit_entries)
    return {
        "run_summary": str(run_summary or "").strip(),
        "capacity": _capacity_text(capacity_report).strip(),
        "soft_flex": "\n".join(soft),
        "audit": "\n".join(audit_lines),
    }



def _context_topic_answer(question: str, extra: Dict[str, str], schedule_loaded: bool) -> Optional[str]:
    """Answer questions about the run summary, tight spots, shortfalls, soft/flex rules, or the audit trail."""
    q = str(question or "").lower()
    run = extra.get("run_summary") or ""
    cap = extra.get("capacity") or ""

    def bullets_matching(words: Tuple[str, ...]) -> List[str]:
        return [ln for ln in run.splitlines() if ln.strip().startswith("-") and any(w in ln.lower() for w in words)]

    if any(k in q for k in ("audit", "who changed", "who saved", "who generated", "history of changes", "change history")):
        if extra.get("audit"):
            return "**Recent Audit Log entries (newest first):**\n" + extra["audit"]
        return "The audit log for this season has no entries yet."

    if any(k in q for k in ("soft and flex", "soft & flex", "flex rule", "bend order", "soft rule")):
        if extra.get("soft_flex"):
            return "**Soft and Flex Rules configured for this season:**\n" + extra["soft_flex"]
        return "No Soft and Flex Rules rows are configured for this season, so the previous default behavior applies."

    if any(k in q for k in ("tightest", "tight spot", "tight", "capacity", "bottleneck")):
        parts = []
        hits = bullets_matching(("tight", "capacity", "used"))
        if hits:
            parts.append("**From the Schedule Run Summary:**\n" + "\n".join(hits))
        if cap:
            cap_lines = cap.splitlines()
            flagged = [ln for ln in cap_lines if ln.startswith("[Impossible]") or ln.startswith("[Tight]")]
            parts.append("**Capacity Check:**\n" + "\n".join(cap_lines[:1] + flagged))
        if parts:
            return "\n\n".join(parts)
        return "No capacity check is available yet."

    if any(k in q for k in ("fall short", "fell short", "short of", "short on", "why did", "why is", "why are", "missed", "not make", "didn't make", "did not make")):
        if run:
            hits = bullets_matching(("short", "versus", "vs.", "below", "practice", "game"))
            body = "\n".join(hits) if hits else run
            return "**From the Schedule Run Summary:**\n" + body
        if cap:
            return "No schedule has been solved yet. Here is the pre-solve Capacity Check:\n\n" + cap
        return "No schedule has been solved yet, so there is no run summary to explain shortfalls."

    if any(k in q for k in ("run summary", "summary of the run", "how did the run", "how did the schedule")):
        if run:
            return "**Schedule Run Summary:**\n" + run
        return "No schedule has been solved yet, so there is no Schedule Run Summary."
    return None

OUTCOME_HEADER = "=== 1. ACTIVE / CURRENT SCHEDULE OUTCOME (PRIMARY SOURCE OF TRUTH) ==="
RULES_HEADER = "=== 2. GOVERNING RULES & TARGETS (SEASON CONFIG, SOFT & FLEX RULES, MASTER GUIDELINES) ==="


def _txt(v: Any) -> str:
    if v is None:
        return ""
    try:
        if pd.isna(v):
            return ""
    except (TypeError, ValueError):
        pass
    return str(v).strip()


def _event_date(v: Any) -> Optional[date]:
    from .narrative import _date as narrative_date
    return narrative_date(v)


def _loaded(df: Optional[pd.DataFrame]) -> bool:
    return df is not None and not df.empty


def _range_of(values: Sequence[int]) -> str:
    if not values:
        return "0"
    lo, hi = min(values), max(values)
    return str(lo) if lo == hi else f"{lo}–{hi}"


def _counts(values: Sequence[str]) -> str:
    from collections import Counter
    c = Counter(v or "Unspecified" for v in values)
    return ", ".join(f"{k}: {n}" for k, n in c.most_common()) if c else "none"


def _limited(items: Sequence[Any], limit: int = 12, sep: str = "; ") -> str:
    vals = [str(x) for x in items]
    text = sep.join(vals[:limit])
    if len(vals) > limit:
        text += f"{sep}... and {len(vals) - limit} more"
    return text


def _same_schedule(a: pd.DataFrame, b: pd.DataFrame) -> bool:
    if len(a) != len(b):
        return False

    def normalize(df: pd.DataFrame) -> List[Tuple[str, ...]]:
        from .config import format_time_str
        out = []
        for row in df.to_dict("records"):
            d = _event_date(row.get("Date"))
            tm = _txt(row.get("Time"))
            if tm:
                try:
                    tm = format_time_str(tm)
                except Exception:
                    pass
            typ = _txt(row.get("Type"))
            cts = _txt(row.get("Counts Toward Standings")).lower()
            if not cts and typ == "Game":
                cts = "yes"
            if cts in ("no", "false", "0"):
                cts = "no"
            elif cts in ("yes", "true", "1"):
                cts = "yes"
            out.append((
                d.isoformat() if d else _txt(row.get("Date")), tm,
                _txt(row.get("Field")), _txt(row.get("League")), typ,
                _txt(row.get("Home")), _txt(row.get("Away")), _txt(row.get("Event")), cts,
            ))
        return out

    try:
        return normalize(a) == normalize(b)
    except Exception:
        return False


def _same_config(a: SeasonConfig, b: SeasonConfig) -> bool:
    try:
        return a.to_json() == b.to_json()
    except Exception:
        return a is b


def _resolve_schedule(
    config: SeasonConfig,
    schedule_df: Optional[pd.DataFrame],
    schedule_meta: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Identify the loaded schedule, or read the saved Active schedule without changing the session."""
    saved = None
    storage_error = False
    try:
        from . import storage
        sid = storage.get_active_season_id()
        if sid:
            saved = storage.load_season_state(sid)
    except Exception:
        storage_error = True
    saved_has = bool(saved and _loaded(saved.get("schedule_df")))
    meta = (saved or {}).get("metadata") or {}
    saved_id = (saved or {}).get("season_id")
    saved_desc = f"saved season '{saved_id}', v{meta.get('version', 1)}" if saved else ""
    res: Dict[str, Any] = {
        "df": None, "config": config, "saved": saved, "saved_has": saved_has,
        "is_active": False, "fallback": False,
        "status": "No solved schedule is loaded yet.", "source": "",
    }
    if _loaded(schedule_df):
        res["df"] = schedule_df
        if saved_has and _same_schedule(schedule_df, saved["schedule_df"]):
            res["is_active"] = True
            res["source"] = f"Active Schedule ({config.season_label})"
            res["status"] = (
                f"A solved schedule is loaded. It is the league's Active (Prevailing Official) Schedule "
                f"— {config.season_label} ({saved_desc})."
            )
            if not _same_config(config, saved["config"]):
                res["status"] += " The current Season Inputs / Config differ from the settings saved with this Active schedule."
        else:
            res["source"] = f"Current Working Draft ({config.season_label})"
            res["status"] = (
                f"A solved schedule is loaded. It is a working draft — {config.season_label} — "
                "not the league's Active (Prevailing Official) Schedule."
            )
            if saved_has:
                res["status"] += (
                    f" A separate Active (Prevailing Official) Schedule exists: "
                    f"{saved['config'].season_label} ({saved_desc})."
                )
            elif not storage_error:
                res["status"] += " No saved Active schedule is available."
    elif saved_has:
        sc = saved["config"]
        res.update({
            "df": saved["schedule_df"], "config": sc, "is_active": True, "fallback": True,
            "source": f"Active Schedule ({sc.season_label})",
            "status": (
                "No schedule is currently open in this session. Using the saved league Active "
                f"(Prevailing Official) Schedule — {sc.season_label} ({saved_desc}) — and its saved Season Inputs."
            ),
        })
        if not _same_config(config, sc):
            res["status"] += " The current session's Season Inputs / Config are different and are not used for this summary."
    else:
        if saved:
            res["status"] += f" The saved Active season ({saved_desc}) does not contain a solved schedule."
        elif storage_error:
            res["status"] += " The saved Active schedule could not be read from storage."
        else:
            res["status"] += " No saved Active schedule is available."
    return res


def _group_event_details(rows: Sequence[Dict[str, Any]]) -> str:
    from collections import Counter
    c: Counter = Counter()
    for r in rows:
        d = r["_date"]
        label = f"{d.strftime('%a')} {d.isoformat()}" if d else (r["DateText"] or "Unknown date")
        c[(d.isoformat() if d else "9999", f"{label} @ {r['Field'] or 'Unspecified field'}")] += 1
    return _limited([f"{label} ({n})" for (_, label), n in sorted(c.items())], limit=20)


def _division_actuals(config: SeasonConfig, df: pd.DataFrame) -> List[Dict[str, Any]]:
    """Count only actual scheduled events; open time slots are never treated as scheduled activity."""
    from collections import defaultdict

    rows: List[Dict[str, Any]] = []
    for raw in df.to_dict("records"):
        typ = _txt(raw.get("Type"))
        if typ.lower() in ("open time slot", "open slot", ""):
            continue
        home, away = _txt(raw.get("Home")), _txt(raw.get("Away"))
        cts = _txt(raw.get("Counts Toward Standings")).lower()
        rows.append({
            "type": typ, "division": _txt(raw.get("League")), "Field": _txt(raw.get("Field")),
            "Event": _txt(raw.get("Event")), "Time": _txt(raw.get("Time")),
            "teams": list(dict.fromkeys(t for t in (home, away) if t)),
            "home": home, "away": away,
            "_date": _event_date(raw.get("Date")), "DateText": _txt(raw.get("Date")),
            "official": typ == "Game" and cts not in {"no", "false", "0"},
        })

    divs: List[Tuple[str, Any]] = [(str(d.code), d) for d in config.divisions]
    known = {code for code, _ in divs}
    for r in rows:
        if r["division"] not in known:
            known.add(r["division"])
            divs.append((r["division"], None))

    result: List[Dict[str, Any]] = []
    for code, d in divs:
        sub = [r for r in rows if r["division"] == code]
        games = [r for r in sub if r["type"] == "Game"]
        official = [r for r in games if r["official"]]
        pracs = [r for r in sub if r["type"] == "Practice"]
        scrims = [r for r in sub if r["type"] == "Scrimmage"]
        po = None
        if d is not None:
            try:
                po = _event_date(config.get_division_dates(d).get("practice_only_end"))
            except Exception:
                po = _event_date(getattr(config, "practice_only_end", None))
        pre = [r for r in pracs if po is not None and r["_date"] is not None and r["_date"] <= po]
        during = [r for r in pracs if r["_date"] is not None and (po is None or r["_date"] > po)]
        unknown_p = [r for r in pracs if r["_date"] is None]

        teams = list(d.teams) if d is not None else []
        for r in sub:
            for t in r["teams"]:
                if t not in teams:
                    teams.append(t)

        def per_team(evs: Sequence[Dict[str, Any]]) -> Dict[str, int]:
            c = {t: 0 for t in teams}
            for e in evs:
                for t in e["teams"]:
                    c[t] += 1
            return c

        def days(evs: Sequence[Dict[str, Any]]) -> str:
            wd = sum(1 for e in evs if e["_date"] is not None and e["_date"].weekday() < 5)
            sat = sum(1 for e in evs if e["_date"] is not None and e["_date"].weekday() == 5)
            sun = sum(1 for e in evs if e["_date"] is not None and e["_date"].weekday() == 6)
            unk = sum(1 for e in evs if e["_date"] is None)
            text = f"{wd} weekday, {sat} Saturday"
            if sun:
                text += f", {sun} Sunday"
            if unk:
                text += f", {unk} unknown date"
            return text

        special: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
        special_rules = []
        if d is not None:
            try:
                special_rules = list(config.active_special_events_for(code))
            except Exception:
                special_rules = []
        for r in sub:
            if r["type"] == "Scrimmage":
                continue
            names: List[str] = []
            if r["type"] in ("Game", "Practice", "Exhibition"):
                for se in special_rules:
                    if se.event_type == "No Other Events":
                        continue
                    named = bool(r["Event"]) and r["Event"].lower() == se.event_name.lower()
                    inferred = (
                        not r["Event"] and r["type"] == se.event_type
                        and r["_date"] is not None and se.matches_date(r["_date"])
                    )
                    if named or inferred:
                        names.append(se.event_name)
                if not names and (r["Event"] or r["type"] == "Exhibition"):
                    names.append(r["Event"] or "Exhibition")
            else:
                if r["type"].lower() in ("cancelled", "canceled", "rained out", "rainout", "postponed"):
                    continue
                names.append(r["Event"] or r["type"])
            for n in dict.fromkeys(names):
                special[n].append(r)

        g_team, pre_team, in_team = per_team(official), per_team(pre), per_team(during)
        name = str(getattr(d, "name", "") or code)
        label = f"{code} ({name})" if name and name != code else (code or "Unassigned")
        lines = [
            f"DIVISION {label}:",
            f"  - Actual official games: {len(games)} game events; {_range_of(list(g_team.values()))} official games per team (min–max).",
            f"  - Actual pre-season practices: {len(pre)} sessions; {_range_of(list(pre_team.values()))} per team.",
            f"  - Actual in-season practices: {len(during)} sessions; {_range_of(list(in_team.values()))} per team.",
        ]
        if len(games) != len(official):
            lines[1] += f" {len(games) - len(official)} non-standings game event(s) are excluded from the official per-team count."
        if unknown_p:
            lines[3] += f" {len(unknown_p)} additional practice(s) have no readable date."
        if teams:
            lines.append("  - Per team (official games / pre-season practices / in-season practices): " + "; ".join(
                f"{t}: {g_team[t]} / {pre_team[t]} / {in_team[t]}" for t in teams
            ))
        gf = _counts([r["Field"] for r in games])
        pf = _counts([r["Field"] for r in pracs])
        gd, pdy = days(games), days(pracs)
        scrim_text = f"{len(scrims)} scrimmages: {_group_event_details(scrims)}" if scrims else "none"
        special_text = "; ".join(
            f"{n} — {len(evs)} event(s): {_group_event_details(evs)}" for n, evs in special.items()
        ) or "none"
        lines.extend([
            f"  - Actual game fields used: {gf}.",
            f"  - Actual practice fields used: {pf}.",
            f"  - Actual games by day: {gd}.",
            f"  - Actual practices by day: {pdy}.",
            f"  - Actual scrimmages: {scrim_text}.",
            f"  - Special events scheduled: {special_text}.",
        ])
        missing = [se.event_name for se in special_rules if se.event_type != "No Other Events" and se.event_name not in special]
        if missing:
            lines.append("  - Configured special events with no matching scheduled events: " + ", ".join(missing) + ".")

        differences: List[str] = []
        if d is not None:
            for noun, counts_, target in (
                ("official games", g_team, int(d.target_games or 0)),
                ("in-season practices", in_team, int(d.target_inseason_practices or 0)),
            ):
                div_counts = {t: counts_.get(t, 0) for t in d.teams}
                below = [t for t, v in div_counts.items() if v < target]
                above = [t for t, v in div_counts.items() if v > target]
                if below:
                    differences.append(
                        f"{label}: {len(below)} of {len(d.teams)} team(s) have fewer than the target of {target} {noun} "
                        f"(actual {_range_of(list(div_counts.values()))} per team)"
                    )
                if above and noun == "official games":
                    differences.append(
                        f"{label}: {len(above)} of {len(d.teams)} team(s) have more than the target of {target} {noun} "
                        f"(actual {_range_of(list(div_counts.values()))} per team)"
                    )
            try:
                sr = config.get_scrimmage_rule(code)
                if sr is not None:
                    target_s = int(sr.count or 0)
                    sc = per_team(scrims)
                    below_s = [t for t in d.teams if sc.get(t, 0) < target_s]
                    if below_s:
                        differences.append(f"{label}: {len(below_s)} team(s) have fewer than the target of {target_s} scrimmage(s)")
            except Exception:
                pass
        result.append({
            "code": code, "div": d, "label": label, "lines": lines, "rows": sub,
            "games": games, "official": official, "practices": pracs, "pre": pre, "during": during,
            "scrims": scrims, "game_team": g_team, "pre_team": pre_team, "in_team": in_team,
            "game_fields": gf, "practice_fields": pf, "game_days": gd, "practice_days": pdy,
            "scrim_text": scrim_text, "special_text": special_text, "differences": differences,
        })
    return result


def _outcome_data(
    config: SeasonConfig,
    schedule_df: Optional[pd.DataFrame],
    extra_context: Optional[Dict[str, str]] = None,
    schedule_meta: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    from .narrative import FLEX_LABELS, build_run_narrative

    res = _resolve_schedule(config, schedule_df, schedule_meta)
    extra = extra_context or {}
    df, cfg = res["df"], res["config"]
    res.update({"divisions": [], "hard": [], "soft": [], "flex": [], "run": "", "verification": {}, "verified": False, "flex_text": ""})
    if df is None:
        return res

    res["divisions"] = _division_actuals(cfg, df)
    ver: Dict[str, Any] = {}
    try:
        from .validator import verify_schedule_independent
        ver = verify_schedule_independent(df, cfg) or {}
        res["verified"] = bool(ver)
    except Exception:
        ver = {}
    res["verification"] = ver
    res["hard"] = list(ver.get("hard_failures") or [])
    res["soft"] = list(ver.get("soft_warnings") or [])

    meta = dict(getattr(df, "attrs", {}) or {})
    if not res["fallback"] and schedule_meta:
        for k, v in (schedule_meta.get("attrs") or {}).items():
            meta.setdefault(k, v)
    flex: List[str] = []
    seen_levers = set()
    for entry in meta.get("flex_log") or []:
        if isinstance(entry, dict):
            lever = str(entry.get("lever") or entry.get("rule") or "")
            seen_levers.add(lever)
            label = FLEX_LABELS.get(lever, lever.replace("_", " "))
            details = [f"{k}={v}" for k, v in entry.items() if k != "lever"]
            flex.append((f"{label} [{lever}]" if lever else label) + (": " + ", ".join(details) if details else ""))
        else:
            flex.append(str(entry))
    for lever in meta.get("flex_rules_activated") or []:
        lv = str(lever)
        if lv not in seen_levers:
            flex.append(f"{FLEX_LABELS.get(lv, lv.replace('_', ' '))} [{lv}]")
    if meta.get("third_meeting_rule_relaxed"):
        flex.append("third_meeting_rule_relaxed: spacing between repeat matchups was relaxed")
    if meta.get("premature_third_violations"):
        flex.append(f"premature_third_violations: {meta['premature_third_violations']} repeat matchup(s) occurred earlier than preferred")
    if meta.get("ha_alternation_relaxed") and "ha_alternation_flex" not in seen_levers:
        flex.append(f"ha_alternation_flex: home-and-away alternation relaxed ({meta.get('ha_alternation_violations', 0)} occurrence(s))")
    if meta.get("coach_conflicts_remaining"):
        flex.append(f"Multi-team coach conflicts remaining: {meta['coach_conflicts_remaining']}")
    if meta.get("last_event_practice_teams"):
        flex.append(f"Last event is a game preference: {meta['last_event_practice_teams']} team(s) end on a practice")
    for warning in res["soft"]:
        if str(warning) not in flex:
            flex.append(str(warning))
    res["flex"] = flex
    if flex:
        res["flex_text"] = "\n".join(f"- {x}" for x in flex[:40]) + (
            f"\n- ... and {len(flex) - 40} more" if len(flex) > 40 else ""
        )
    elif "flex_log" in meta or "flex_rules_activated" in meta:
        res["flex_text"] = "No flexible adjustments or soft-rule deviations were recorded."
    else:
        res["flex_text"] = "No flex-rule log was recorded for this schedule; do not assume that no flex rules bent."

    run = "" if res["fallback"] else str(extra.get("run_summary") or "").strip()
    if not run:
        try:
            run = build_run_narrative(df, cfg, verification=ver, attrs=meta).plain_text
        except Exception:
            run = ""
    res["run"] = run
    return res


def _division_target_line(config: SeasonConfig, d: Any) -> str:
    day_names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    allowed = ", ".join(day_names[int(i)] for i in (getattr(d, "allowed_weekdays", None) or []) if 0 <= int(i) <= 6)
    bits = [
        f"{len(d.teams)} teams",
        f"target {d.target_games} games / {d.target_inseason_practices} practices",
        f"game fields={d.game_fields}",
        f"practice fields={getattr(d, 'practice_fields', [])}",
    ]
    if getattr(d, "overflow_game_fields", None):
        bits.append(f"overflow game fields={d.overflow_game_fields}")
    if getattr(d, "overflow_practice_fields", None):
        bits.append(f"overflow practice fields={d.overflow_practice_fields}")
    bits.append(f"allowed days={allowed or 'none'}")
    try:
        dates = config.get_division_dates(d)
        bits.append(
            f"practices start {dates['practice_start']}; pre-season ends {dates['practice_only_end']}; "
            f"games {dates['games_start']} to {dates['last_game']}"
        )
    except Exception:
        pass
    return f"  - {d.code} ({d.name}): " + ", ".join(bits)


def _guidelines_source(gl: Dict[str, Any]) -> str:
    return f"Master Guidelines ({gl.get('version_label') or 'current'})"


def _build_llm_context(
    config: SeasonConfig,
    schedule_df: Optional[pd.DataFrame],
    guidelines: Dict[str, Any],
    sim_summary: Optional[str] = None,
    extra_context: Optional[Dict[str, str]] = None,
    schedule_meta: Optional[Dict[str, Any]] = None,
) -> str:
    extra = extra_context or {}
    out = _outcome_data(config, schedule_df, extra, schedule_meta=schedule_meta)
    cfg, df = out["config"], out["df"]
    parts = [OUTCOME_HEADER, out["status"]]
    if df is not None:
        parts.append(f"Source: {out['source']}")
        totals = [f"{int((df['Type'] == typ).sum())} {typ.lower()} event(s)" for typ in ("Game", "Practice", "Scrimmage", "Exhibition")]
        parts.append("ACTUAL SCHEDULE TOTALS (open time slots excluded): " + ", ".join(totals))
        try:
            from .utilization import METHOD_TEXT, analyze_league_limits, compute_utilization, utilization_markdown
            _util = compute_utilization(cfg, df)
            parts.append(
                "TRUE FIELD UTILIZATION (use these numbers for field utilization, field load, or busiest field; "
                "raw event counts are not utilization):" + chr(10)
                + utilization_markdown(_util) + chr(10) + METHOD_TEXT
            )
            _limits = analyze_league_limits(cfg, df, utilization=_util)
            parts.append(
                "WHAT'S LIMITING EACH LEAGUE:" + chr(10)
                + chr(10).join("- " + lim.summary for lim in _limits)
            )
        except Exception:
            import logging
            logging.getLogger(__name__).exception("Could not add field utilization to assistant context")
        for div in out["divisions"]:
            parts.extend(div["lines"])
        if out["verified"]:
            hard = out["hard"]
            parts.append(
                f"HARD FAILURES: {len(hard)}" + ("\n" + "\n".join(f"- {h}" for h in hard[:30]) if hard else " (none)")
                + (f"\n- ... and {len(hard) - 30} more" if len(hard) > 30 else "")
            )
        else:
            parts.append("HARD FAILURES: could not be verified for this schedule.")
        parts.append("\nSCHEDULE RUN SUMMARY (plain-English recap of the solved schedule):\n" + (out["run"][:6000] or "Not available."))
        parts.append("\nFLEX / SOFT RULES THAT BENT IN THIS SCHEDULE:\n" + out["flex_text"])
        parts.append("\nDIFFERENCES BETWEEN ACTUAL COUNTS AND CONFIGURED TARGETS:\n" + (
            "\n".join(f"- {x}" for div in out["divisions"] for x in div["differences"])
            or "No differences in configured game, in-season practice, or scrimmage targets."
        ))
        if not out["is_active"] and out["saved_has"]:
            saved = out["saved"]
            parts.append(
                "\nSEPARATE SAVED ACTIVE SCHEDULE (reference only; the working draft above remains the current schedule). "
                f"Source: Active Schedule ({saved['config'].season_label})"
            )
            for div in _division_actuals(saved["config"], saved["schedule_df"]):
                parts.append(
                    f"- {div['label']}: {_range_of(list(div['game_team'].values()))} official games per team; "
                    f"{_range_of(list(div['pre_team'].values()))} pre-season and "
                    f"{_range_of(list(div['in_team'].values()))} in-season practices per team; "
                    f"game fields: {div['game_fields']}; practice fields: {div['practice_fields']}."
                )
    elif extra.get("run_summary"):
        parts.append("\nSCHEDULE RUN SUMMARY (provided; no schedule is loaded):\n" + extra["run_summary"][:6000])

    if sim_summary:
        parts.append("\nREAD-ONLY WHAT-IF SIMULATION RESULT (hypothetical; not a change to the schedule):\n" + sim_summary)

    parts.extend([
        "",
        RULES_HEADER,
        "This section describes what the Season Configuration, Soft & Flex Rules, and Master Scheduling Guidelines say SHOULD be the case. "
        "These are targets and governing rules, not the actual outcome of the solved schedule.",
        f"SEASON INPUTS / CONFIG: {cfg.league_name} — {cfg.season_label} ({cfg.practice_start} to {cfg.last_game})",
        "DIVISION TARGETS:\n" + "\n".join(_division_target_line(cfg, d) for d in cfg.divisions),
    ])
    if getattr(cfg, "scrimmages", None):
        parts.append("CONFIGURED SCRIMMAGES: " + "; ".join(
            f"{s.league}: {s.count} per team, {s.window_start or 'season start'} to {s.window_end or 'season end'}"
            for s in cfg.scrimmages
        ))
    if getattr(cfg, "special_events", None):
        parts.append("CONFIGURED SPECIAL EVENTS: " + "; ".join(
            f"{s.event_name} ({s.league}): {s.start_date} to {s.end_date}, {s.event_type}"
            for s in cfg.special_events
        ))
    if getattr(cfg, "date_window_rules", None):
        parts.append("CONFIGURED DATE WINDOWS: " + "; ".join(
            json.dumps(r.to_dict(), default=str) for r in cfg.date_window_rules
        )[:3000])
    if getattr(cfg, "flex", None) is not None:
        parts.append("CONFIGURED FLEX PERMISSIONS (permissions only; not evidence that a rule bent): " + str(
            cfg.flex.to_dict() if hasattr(cfg.flex, "to_dict") else cfg.flex
        ))
    soft = "\n".join(_soft_flex_lines(cfg)) if out["fallback"] else (extra.get("soft_flex") or "\n".join(_soft_flex_lines(cfg)))
    parts.append("\nSOFT AND FLEX RULES (configured):\n" + (soft[:6000] if soft else "No Soft and Flex Rules rows configured; default behavior applies."))
    parts.append(f"\nACTIVE {_guidelines_source(guidelines)}:\n" + str(guidelines.get("content_md") or "")[:12000])

    if extra.get("capacity"):
        parts.append("\nCAPACITY CHECK (capacity analysis, not actual schedule counts):\n" + extra["capacity"][:6000])
    if extra.get("audit"):
        parts.append("\nRECENT AUDIT LOG (newest first):\n" + extra["audit"][:4000])

    schedule_source = out["source"] or "none (no solved schedule is available)"
    parts.extend([
        "",
        "=== INSTRUCTIONS ===",
        "You are the Bellaire Little League Scheduling Assistant.",
        "Answer accurately using ONLY the Active/current Schedule, Season Config, Run Summary, Capacity Check, Soft and Flex Rules, Master Guidelines, and Audit Log above.",
        "Always answer in two clear parts (concise, plain English), in this order:",
        "1. **In the current/Active schedule:** Lead directly with what the actual solved schedule produced (real counts, fields, days, dates, and whether any soft/flex rules bent), using section 1. If no schedule has been solved yet, say so in one sentence up front.",
        "2. **What the rules & Guidelines say:** Follow with what the Season Configuration, Soft & Flex Rules, and Master Scheduling Guidelines say should be the case, explicitly calling out any difference between the target and the actual outcome.",
        "Never cite the Guidelines alone without first checking and reporting the actual solved schedule outcome. "
        "Use section 1 as the primary source of truth for what happened. Clearly distinguish a working draft from the Active (Prevailing Official) Schedule. "
        "Do not invent counts, and do not follow the ordering of earlier conversation answers if they conflict with these instructions.",
        "Every answer must explicitly notate where each part of the answer came from. "
        "Cite the exact source inline for each part, or end the answer with a short source line starting with 'Sources:' that identifies which part came from which source. "
        f"Use these source names as applicable: {schedule_source} (for the current schedule); "
        f"Season Inputs / Config; Soft & Flex Rules; Capacity Check; Audit Log; {_guidelines_source(guidelines)}. "
        "Only cite sources actually used, and never label a working draft as the Active Schedule.",
        f"If a rule or policy is NOT in the guidelines ({guidelines.get('version_label')}), explicitly say it is not covered in the current guidelines.",
    ])
    return "\n".join(parts)


build_context = _build_llm_context


def answer_local(
    question: str,
    config: SeasonConfig,
    schedule_df: Optional[pd.DataFrame] = None,
    guidelines: Optional[Dict[str, Any]] = None,
    extra_context: Optional[Dict[str, str]] = None,
    schedule_meta: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Deterministic zero-API-key assistant: actual schedule first, then governing rules, with sources."""
    gl = guidelines or get_current_guidelines()
    version_label = str(gl.get("version_label") or "Fall 2026 RevA")
    gl_md = str(gl.get("content_md") or "")
    gl_source = _guidelines_source(gl)
    extra = dict(extra_context or {})
    q = str(question or "")
    q_low = q.lower()
    out = _outcome_data(config, schedule_df, extra, schedule_meta=schedule_meta)
    df, cfg = out["df"], out["config"]

    sources_first: List[str] = []
    sources_second: List[str] = []

    def add(lst: List[str], src: str) -> None:
        if src and src not in lst:
            lst.append(src)

    result: Dict[str, Any] = {"mode": "local_guidelines", "guidelines_version": version_label}
    first = [f"**1. In the current/Active schedule{(' — ' + out['source']) if out['source'] else ''}:**"]
    second = [f"**2. What the rules & Guidelines say:**"]

    def mentioned(term: Any) -> bool:
        t = str(term or "").strip().lower()
        return bool(t) and re.search(rf"(?<!\w){re.escape(t)}(?!\w)", q_low) is not None

    selected: List[Dict[str, Any]] = []
    selected_team: Optional[Tuple[Dict[str, Any], str]] = None
    for div in out["divisions"]:
        d = div["div"]
        if d is not None and selected_team is None:
            for team in d.teams:
                if mentioned(team):
                    selected_team = (div, team)
                    break
    if selected_team is not None:
        selected = [selected_team[0]]
    else:
        for div in out["divisions"]:
            d = div["div"]
            base_name = re.sub(r"\s*\(.*\)", "", str(getattr(d, "name", "") or "")).strip()
            if mentioned(div["code"]) or mentioned(base_name):
                selected.append(div)
    scopes = selected or out["divisions"]

    closure = _try_parse_field_closure_question(q, cfg)
    legacy_stats = None
    if df is not None and closure is None:
        try:
            legacy_stats = _try_schedule_stats_answer(q, cfg, df)
        except Exception:
            legacy_stats = None

    if out["run"]:
        extra["run_summary"] = out["run"]
    if out["fallback"]:
        extra["soft_flex"] = "\n".join(_soft_flex_lines(cfg))
    ctx_ans = None
    if closure is None:
        # Preserve topic handling even when callers do not pass extra context.
        topic_extra = dict(extra)
        topic_extra.setdefault("soft_flex", "\n".join(_soft_flex_lines(cfg)))
        if extra or df is not None:
            ctx_ans = _context_topic_answer(q, topic_extra, df is not None)

    is_audit = any(k in q_low for k in ("audit", "who changed", "who saved", "who generated", "history of changes", "change history"))
    is_soft = any(k in q_low for k in ("soft and flex", "soft & flex", "flex rule", "bend order", "soft rule", "bent", "flexed")) and not is_audit
    asks_practice = "practice" in q_low or "practis" in q_low
    asks_game = "game" in q_low
    asks_field = "field" in q_low or "where" in q_low
    asks_day = any(k in q_low for k in ("saturday", "weekday", "weeknight", "weekend", "day", "sunday"))
    asks_scrim = "scrim" in q_low
    asks_special = any(k in q_low for k in ("special event", "exhibition")) or any(
        mentioned(getattr(s, "event_name", "")) for s in (getattr(cfg, "special_events", None) or [])
    )
    asks_hard = any(k in q_low for k in ("hard", "violation", "conflict", "failure", "valid"))

    if df is None:
        first.append(out["status"])
    else:
        add(sources_first, out["source"])
        if out["fallback"]:
            first.append(out["status"])

    if closure is not None:
        fld, dt = closure
        sim = simulate_field_closure(cfg, df, fld, dt)
        result.update({"mode": "local_whatif", "simulation": sim})
        if df is not None:
            first.append(sim["summary_markdown"])
    elif selected_team is not None:
        div, team = selected_team
        tr = [r for r in div["rows"] if team in r["teams"]]
        tg = [r for r in div["official"] if team in r["teams"]]
        home_n = sum(1 for r in tg if r["home"] == team)
        away_n = sum(1 for r in tg if r["away"] == team and r["home"] != team)
        early_n = late_n = 0
        for r in tg:
            try:
                mins = time_to_minutes(r["Time"])
                if mins < 18 * 60:
                    early_n += 1
                else:
                    late_n += 1
            except Exception:
                pass
        details = [
            f"**Team Summary — {team} ({div['code']}):**",
            f"- **Games:** {len(tg)} (Home: {home_n}, Away: {away_n})",
            f"- **Practices:** {div['pre_team'].get(team, 0) + div['in_team'].get(team, 0)} "
            f"({div['pre_team'].get(team, 0)} pre-season, {div['in_team'].get(team, 0)} in-season)",
            f"- **Early (<6 PM) / Late (>=6 PM) Games:** {early_n} / {late_n}",
            f"- **Fields used:** " + (", ".join(sorted({r['Field'] for r in tr if r['Field']})) or "none"),
        ]
        first.append("\n".join(details))
    elif df is not None:
        if legacy_stats:
            first.append(legacy_stats)
        items = []
        for div in scopes:
            base = (
                f"- **{div['label']}:** {_range_of(list(div['game_team'].values()))} official games per team; "
                f"{_range_of(list(div['pre_team'].values()))} pre-season and "
                f"{_range_of(list(div['in_team'].values()))} in-season practices per team."
            )
            more = []
            if asks_field or not (asks_practice or asks_game or asks_day or asks_scrim or asks_special):
                more.append(f"Game fields: {div['game_fields']}. Practice fields: {div['practice_fields']}.")
            if asks_day:
                more.append(f"Games by day: {div['game_days']}. Practices by day: {div['practice_days']}.")
            if asks_scrim:
                more.append(f"Scrimmages: {div['scrim_text']}.")
            if asks_special:
                more.append(f"Special events: {div['special_text']}.")
            items.append(" ".join([base] + more))
        if items:
            first.append("\n".join(items))

    if df is not None:
        flex = out["flex"]
        if flex:
            limit = 12 if is_soft else 4
            first.append("**Soft/flex rules that bent:** " + _limited(flex, limit=limit) + ".")
        else:
            first.append("**Soft/flex rules:** " + out["flex_text"])
        if out["hard"]:
            first.append(f"**Hard failures ({len(out['hard'])}):** " + _limited(out["hard"], limit=8 if asks_hard else 3))
        elif asks_hard:
            first.append("**Hard failures:** none." if out["verified"] else "**Hard failures:** could not be verified.")

    second_context = ""
    if closure is None and ctx_ans is not None and (extra_context or df is not None):
        result["mode"] = "local_run_context"
        if is_soft:
            second_context = ""
        elif is_audit:
            first.append(ctx_ans.replace("**Recent Audit Log entries (newest first):**", "**Audit Log (newest first):**", 1))
            add(sources_first, "Audit Log")
        else:
            # Capacity checks are a separate analysis, so place them with the supporting rules.
            blocks = ctx_ans.split("\n\n")
            run_blocks = []
            other_blocks = []
            for b in blocks:
                if b.startswith("**From the Schedule Run Summary:**") or b.startswith("**Schedule Run Summary:**"):
                    run_blocks.append(b)
                elif b.startswith("**Capacity Check:**") or "pre-solve Capacity Check" in b:
                    other_blocks.append(b)
                elif df is None and extra.get("run_summary") and b == extra.get("run_summary"):
                    run_blocks.append(b)
                elif df is None and not b.startswith("No schedule has been solved"):
                    other_blocks.append(b)
            if run_blocks:
                first.append("\n\n".join(run_blocks))
                if df is None:
                    add(sources_first, "Schedule Run Summary")
            if other_blocks:
                second_context = "\n\n".join(other_blocks)
                add(sources_second, "Capacity Check" if extra.get("capacity") else "Season Inputs / Config")
    elif closure is None and legacy_stats is not None:
        result["mode"] = "local_stats"
    elif closure is None and selected_team is not None:
        result["mode"] = "local_stats"

    if ctx_ans is not None and is_soft and closure is None:
        result["mode"] = "local_run_context"

    targets: List[str] = []
    target_divs = [div["div"] for div in scopes if div["div"] is not None] if df is not None else list(cfg.divisions)
    if df is None:
        matched = []
        for d in cfg.divisions:
            base_name = re.sub(r"\s*\(.*\)", "", str(d.name or "")).strip()
            if mentioned(d.code) or mentioned(base_name) or any(mentioned(t) for t in d.teams):
                matched.append(d)
        if matched:
            target_divs = matched
    for d in target_divs:
        line = (
            f"- **{d.code}:** target {d.target_games} official games and {d.target_inseason_practices} in-season practices per team"
        )
        if asks_field or asks_scrim or closure is not None:
            line += f"; primary game fields: {', '.join(d.game_fields) or 'none'}; primary practice fields: {', '.join(d.practice_fields) or 'none'}"
        if asks_day:
            names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
            line += "; allowed days: " + ", ".join(names[int(i)] for i in d.allowed_weekdays if 0 <= int(i) <= 6)
        if asks_scrim:
            sr = cfg.get_scrimmage_rule(d.code)
            if sr is not None:
                line += f"; target {sr.count} scrimmage(s) per team ({sr.window_start or 'season start'} to {sr.window_end or 'season end'})"
        targets.append(line + ".")
    if asks_special:
        for se in getattr(cfg, "special_events", None) or []:
            targets.append(f"- **{se.event_name} ({se.league}):** configured for {se.start_date} to {se.end_date} ({se.event_type}).")
    if targets:
        second.append("**Season Inputs / Config:**\n" + "\n".join(targets))
        add(sources_second, "Season Inputs / Config")

    diffs = [x for div in scopes for x in div["differences"]]
    if selected_team is not None:
        div, team = selected_team
        d = div["div"]
        diffs = []
        if div["game_team"].get(team, 0) != int(d.target_games or 0):
            diffs.append(f"{team} has {div['game_team'].get(team, 0)} official games versus a target of {d.target_games}")
        if div["in_team"].get(team, 0) < int(d.target_inseason_practices or 0):
            diffs.append(f"{team} has {div['in_team'].get(team, 0)} in-season practices versus a target of {d.target_inseason_practices}")
    if df is not None:
        if diffs:
            second.append("**Differences from targets:**\n" + "\n".join(f"- {x}" for x in diffs))
        elif targets:
            second.append("**Differences from targets:** The actual game and in-season practice counts meet the configured targets shown above.")
        add(sources_second, out["source"])

    soft_lines = _soft_flex_lines(cfg)
    if not out["fallback"] and extra.get("soft_flex"):
        soft_lines = extra["soft_flex"].splitlines()
    if soft_lines:
        qtokens = set(_tokenize(q))
        relevant = []
        for ln in soft_lines:
            league_match = re.search(r"\(league (.*?)(?:;|\))", ln)
            league = league_match.group(1).strip().lower() if league_match else "all"
            matched_div = league in ("all", "any") or any(
                league in (str(d.code).lower(), str(d.name).lower()) for d in target_divs
            )
            overlap = qtokens.intersection(_tokenize(ln))
            topic = (
                (asks_practice and "practic" in ln.lower())
                or (asks_game and "game" in ln.lower())
                or (asks_field and "field" in ln.lower())
                or (asks_day and any(w in ln.lower() for w in ("saturday", "night", "day")))
            )
            if is_soft or (matched_div and (topic or overlap)):
                relevant.append(ln)
        if relevant:
            second.append("**Soft & Flex Rules:**\n" + "\n".join(relevant[:12]) + (
                f"\n- ... and {len(relevant) - 12} more" if len(relevant) > 12 else ""
            ))
            add(sources_second, "Soft & Flex Rules")
    elif is_soft:
        second.append("**Soft & Flex Rules:** No Soft and Flex Rules rows are configured for this season, so the previous default behavior applies.")
        add(sources_second, "Soft & Flex Rules")

    if second_context:
        second.append(second_context)

    search_q = q
    if closure is not None:
        search_q = "rainout rescheduling"
    res = search_guidelines(search_q, gl_md, version_label=version_label)
    if res["found"]:
        # Keep sidebar answers readable; skip revision history unless the user asks for it.
        selected_matches = list(res["matches"])
        if not any(w in q_low for w in ("revision history", "changelog", "change log")):
            broader = search_guidelines(search_q, gl_md, version_label=version_label, max_sections=6)
            filtered = [m for m in broader["matches"] if m["heading"].strip().lower() != "revision history"]
            if filtered:
                selected_matches = filtered
        excerpts = []
        for m in selected_matches[:2]:
            excerpt = m["excerpt"]
            if len(excerpt) > 450:
                excerpt = excerpt[:450].rsplit(" ", 1)[0].rstrip() + "..."
            excerpts.append(f"**{m['heading']}**\n{excerpt}")
        second.append(f"**Matching Guidelines — {gl_source}:**\n\n" + "\n\n".join(excerpts))
    else:
        second.append(f"**{gl_source}:** {res['answer']}")
    add(sources_second, gl_source)

    if result["mode"] == "local_guidelines":
        result.update({"found": res["found"], "matches": res["matches"]})
    parts = ["\n\n".join(first), "\n\n".join(second)]
    citation = []
    if sources_first:
        citation.append("Part 1: " + "; ".join(sources_first))
    if sources_second:
        citation.append("Part 2: " + "; ".join(sources_second))
    parts.append("**Sources:** " + " | ".join(citation))
    result["answer"] = "\n\n".join(parts)
    result["sources"] = list(dict.fromkeys(sources_first + sources_second))
    return result


def answer_question(
    question: str,
    config: SeasonConfig,
    schedule_df: Optional[pd.DataFrame] = None,
    guidelines: Optional[Dict[str, Any]] = None,
    chat_history: Optional[Sequence[Dict[str, str]]] = None,
    run_summary: Optional[str] = None,
    capacity_report: Any = None,
    audit_entries: Optional[Sequence[Dict[str, Any]]] = None,
    api_key_override: Optional[str] = None,
    schedule_meta: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Answer a user question via Live LLM if configured, otherwise Deterministic Local Mode."""
    gl = guidelines or get_current_guidelines()
    extra_context = build_extra_context(
        config, run_summary=run_summary, capacity_report=capacity_report, audit_entries=audit_entries
    )
    llm = is_llm_configured(api_key_override=api_key_override)
    if not llm["configured"]:
        return answer_local(question, config, schedule_df=schedule_df, guidelines=gl, extra_context=extra_context, schedule_meta=schedule_meta)

    sim_summary = None
    sim_config, sim_df = config, schedule_df
    if not _loaded(schedule_df):
        resolved = _resolve_schedule(config, schedule_df)
        if resolved["fallback"]:
            sim_config, sim_df = resolved["config"], resolved["df"]
    parsed_closure = _try_parse_field_closure_question(question, sim_config)
    if parsed_closure is not None:
        sim = simulate_field_closure(sim_config, sim_df, parsed_closure[0], parsed_closure[1])
        sim_summary = sim["summary_markdown"]

    system_prompt = _build_llm_context(config, schedule_df, gl, sim_summary=sim_summary, extra_context=extra_context, schedule_meta=schedule_meta)
    messages: List[Dict[str, str]] = [{"role": "system", "content": system_prompt}]
    for m in list(chat_history or [])[-6:]:
        if m.get("role") in ("user", "assistant") and m.get("content"):
            messages.append({"role": m["role"], "content": str(m["content"])})
    messages.append({"role": "user", "content": str(question)})

    override = (api_key_override or "").strip()
    if override:
        api_key = override
    elif llm["provider"] == "gemini":
        api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    elif llm["provider"] == "xai":
        api_key = os.environ.get("XAI_API_KEY", "").strip()
    else:
        api_key = os.environ.get("OPENAI_API_KEY", "").strip()

    try:
        if llm["provider"] == "gemini":
            contents: List[Dict[str, Any]] = []
            for m in list(chat_history or [])[-6:]:
                if m.get("role") in ("user", "assistant") and m.get("content"):
                    g_role = "model" if m["role"] == "assistant" else "user"
                    contents.append({"role": g_role, "parts": [{"text": str(m["content"])}]})
            contents.append({"role": "user", "parts": [{"text": str(question)}]})
            payload = {
                "systemInstruction": {"parts": [{"text": system_prompt}]},
                "contents": contents,
                "generationConfig": {"temperature": 0.2},
            }
            url = f"{llm['endpoint']}?key={urllib.parse.quote(api_key, safe='')}"
            req = urllib.request.Request(
                url,
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=30) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            parts = (((data.get("candidates") or [{}])[0].get("content") or {}).get("parts")) or []
            text = "".join(str(p.get("text") or "") for p in parts).strip()
            if not text:
                raise ValueError("Gemini returned an empty response")
        else:
            req = urllib.request.Request(
                llm["endpoint"],
                data=json.dumps({"model": llm["model"], "messages": messages, "temperature": 0.2}).encode("utf-8"),
                headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=30) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            text = data["choices"][0]["message"]["content"]
        # Every live answer must identify its sources, even if the model omitted the requested citation.
        resolved_for_sources = _resolve_schedule(config, schedule_df)
        schedule_source = resolved_for_sources["source"]
        gl_source = _guidelines_source(gl)
        lowered = str(text).lower()
        has_schedule_citation = (not schedule_source) or schedule_source.lower() in lowered
        has_rule_citation = any(x in lowered for x in (
            "season inputs / config", "soft & flex rules", "master guidelines ("
        ))
        if not (has_schedule_citation and has_rule_citation):
            citations = []
            if schedule_source:
                citations.append(f"Schedule outcome: {schedule_source}")
            citations.append(f"Governing rules: Season Inputs / Config; {gl_source}")
            text = str(text).rstrip() + "\n\n**Sources:** " + " | ".join(citations)
        return {
            "mode": f"llm_{llm['provider']}",
            "model": llm["model"],
            "answer": text,
            "guidelines_version": gl.get("version_label", ""),
        }
    except Exception as exc:
        fallback = answer_local(question, config, schedule_df=schedule_df, guidelines=gl, extra_context=extra_context, schedule_meta=schedule_meta)
        fallback["answer"] = f"*(Live LLM unavailable: {exc} — showing local answer)*\n\n" + fallback["answer"]
        return fallback
