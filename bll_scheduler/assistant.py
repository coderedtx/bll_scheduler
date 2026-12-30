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


def _try_schedule_stats_answer(
    question: str,
    config: SeasonConfig,
    schedule_df: Optional[pd.DataFrame],
) -> Optional[str]:
    if schedule_df is None or schedule_df.empty:
        return None
    q_low = str(question or "").lower()
    active = schedule_df[schedule_df["Type"].isin(["Game", "Practice"])].copy()
    if active.empty:
        return None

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

    # Check if asking for field load / utilization
    if any(k in q_low for k in ("field load", "field utilization", "busiest field", "how many games on")):
        counts = active.groupby(["Field", "Type"]).size().unstack(fill_value=0)
        lines = ["**Active Schedule Field Utilization:**"]
        for fld, r in counts.iterrows():
            g = int(r.get("Game", 0))
            p = int(r.get("Practice", 0))
            lines.append(f"- **{fld}:** {g} games, {p} practices ({g + p} total)")
        return "\n".join(lines)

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
        out.append(f"- {e.get('timestamp_utc', '')} UTC · {who} · {e.get('action', '')}: {e.get('summary', '')}")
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

def answer_local(
    question: str,
    config: SeasonConfig,
    schedule_df: Optional[pd.DataFrame] = None,
    guidelines: Optional[Dict[str, Any]] = None,
    extra_context: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    """Deterministic zero-API-key assistant covering What-If, Schedule Stats, and Guidelines Q&A."""
    gl = guidelines or get_current_guidelines()
    version_label = str(gl.get("version_label") or "Fall 2026 RevA")
    gl_md = str(gl.get("content_md") or "")

    # 1. Field closure what-if check
    parsed_closure = _try_parse_field_closure_question(question, config)
    if parsed_closure is not None:
        fld, dt = parsed_closure
        sim = simulate_field_closure(config, schedule_df, fld, dt)
        return {
            "mode": "local_whatif",
            "answer": sim["summary_markdown"],
            "simulation": sim,
            "guidelines_version": version_label,
        }

    # 2. Run Summary / Capacity Check / Soft and Flex Rules / Audit Log questions
    if extra_context:
        ctx_ans = _context_topic_answer(
            question, extra_context, schedule_df is not None and not schedule_df.empty
        )
        if ctx_ans is not None:
            return {
                "mode": "local_run_context",
                "answer": ctx_ans,
                "guidelines_version": version_label,
            }

    # 3. Schedule & team stats check
    stats_ans = _try_schedule_stats_answer(question, config, schedule_df)
    if stats_ans is not None:
        return {
            "mode": "local_stats",
            "answer": stats_ans,
            "guidelines_version": version_label,
        }

    # 4. Guidelines Q&A
    res = search_guidelines(question, gl_md, version_label=version_label)
    return {
        "mode": "local_guidelines",
        "answer": res["answer"],
        "found": res["found"],
        "matches": res["matches"],
        "guidelines_version": version_label,
    }


def _build_llm_context(
    config: SeasonConfig,
    schedule_df: Optional[pd.DataFrame],
    guidelines: Dict[str, Any],
    sim_summary: Optional[str] = None,
    extra_context: Optional[Dict[str, str]] = None,
) -> str:
    div_lines = [
        f"  - {d.code} ({d.name}): {len(d.teams)} teams, target {d.target_games} games / {d.target_inseason_practices} practices, fields={d.game_fields}"
        for d in config.divisions
    ]
    sched_summary = "No schedule generated yet."
    if schedule_df is not None and not schedule_df.empty:
        active = schedule_df[schedule_df["Type"].isin(["Game", "Practice"])]
        g_n = int((active["Type"] == "Game").sum())
        p_n = int((active["Type"] == "Practice").sum())
        sched_summary = f"{g_n} games and {p_n} practices scheduled across {active['Date'].nunique()} dates."
    parts = [
        "You are the Bellaire Little League Scheduling Assistant.",
        "Answer accurately using ONLY the active Master Guidelines, Season Config, Schedule, Run Summary, Capacity Check, Soft and Flex Rules, and Audit Log below.",
        f"If a rule or policy is NOT in the guidelines ({guidelines.get('version_label')}), explicitly say it is not covered in the current guidelines.",
        "",
        f"ACTIVE SEASON: {config.league_name} — {config.season_label} ({config.practice_start} to {config.last_game})",
        "DIVISIONS:\n" + "\n".join(div_lines),
        f"SCHEDULE SUMMARY: {sched_summary}",
    ]
    if sim_summary:
        parts.append("\nREAD-ONLY WHAT-IF SIMULATION RESULT:\n" + sim_summary)
    extra = extra_context or {}
    if extra.get("run_summary"):
        parts.append("\nSCHEDULE RUN SUMMARY (plain-English recap of the solved schedule):\n" + extra["run_summary"][:6000])
    if extra.get("capacity"):
        parts.append("\nCAPACITY CHECK:\n" + extra["capacity"][:6000])
    if extra.get("soft_flex"):
        parts.append("\nSOFT AND FLEX RULES (configured):\n" + extra["soft_flex"][:6000])
    if extra.get("audit"):
        parts.append("\nRECENT AUDIT LOG (newest first):\n" + extra["audit"][:4000])
    parts.append(f"\nACTIVE MASTER GUIDELINES ({guidelines.get('version_label')}):\n" + str(guidelines.get("content_md") or "")[:12000])
    return "\n".join(parts)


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
) -> Dict[str, Any]:
    """Answer a user question via Live LLM if configured, otherwise Deterministic Local Mode."""
    gl = guidelines or get_current_guidelines()
    extra_context = build_extra_context(
        config, run_summary=run_summary, capacity_report=capacity_report, audit_entries=audit_entries
    )
    llm = is_llm_configured(api_key_override=api_key_override)
    if not llm["configured"]:
        return answer_local(question, config, schedule_df=schedule_df, guidelines=gl, extra_context=extra_context)

    sim_summary = None
    parsed_closure = _try_parse_field_closure_question(question, config)
    if parsed_closure is not None:
        sim = simulate_field_closure(config, schedule_df, parsed_closure[0], parsed_closure[1])
        sim_summary = sim["summary_markdown"]

    system_prompt = _build_llm_context(config, schedule_df, gl, sim_summary=sim_summary, extra_context=extra_context)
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
        return {
            "mode": f"llm_{llm['provider']}",
            "model": llm["model"],
            "answer": text,
            "guidelines_version": gl.get("version_label", ""),
        }
    except Exception as exc:
        fallback = answer_local(question, config, schedule_df=schedule_df, guidelines=gl, extra_context=extra_context)
        fallback["answer"] = f"*(Live LLM unavailable: {exc} — showing local answer)*\n\n" + fallback["answer"]
        return fallback
