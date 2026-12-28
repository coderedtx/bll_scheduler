"""
Interactive What-If & Master Guidelines Assistant for the BLL Scheduler.

Operates cleanly in two modes:
  1. Live LLM mode (when XAI_API_KEY or OPENAI_API_KEY is set in env):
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


def is_llm_configured() -> Dict[str, Any]:
    """Return whether an external LLM API key is configured in environment variables."""
    if os.environ.get("XAI_API_KEY", "").strip():
        return {
            "configured": True,
            "provider": "xai",
            "model": os.environ.get("BLL_LLM_MODEL", "grok-3-mini").strip() or "grok-3-mini",
            "endpoint": "https://api.x.ai/v1/chat/completions",
        }
    if os.environ.get("OPENAI_API_KEY", "").strip():
        return {
            "configured": True,
            "provider": "openai",
            "model": os.environ.get("BLL_LLM_MODEL", "gpt-4o-mini").strip() or "gpt-4o-mini",
            "endpoint": "https://api.openai.com/v1/chat/completions",
        }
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


def answer_local(
    question: str,
    config: SeasonConfig,
    schedule_df: Optional[pd.DataFrame] = None,
    guidelines: Optional[Dict[str, Any]] = None,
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

    # 2. Schedule & team stats check
    stats_ans = _try_schedule_stats_answer(question, config, schedule_df)
    if stats_ans is not None:
        return {
            "mode": "local_stats",
            "answer": stats_ans,
            "guidelines_version": version_label,
        }

    # 3. Guidelines Q&A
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
        "Answer accurately using ONLY the active Master Guidelines, Season Config, and Schedule below.",
        f"If a rule or policy is NOT in the guidelines ({guidelines.get('version_label')}), explicitly say it is not covered in the current guidelines.",
        "",
        f"ACTIVE SEASON: {config.league_name} — {config.season_label} ({config.practice_start} to {config.last_game})",
        "DIVISIONS:\n" + "\n".join(div_lines),
        f"SCHEDULE SUMMARY: {sched_summary}",
    ]
    if sim_summary:
        parts.append("\nREAD-ONLY WHAT-IF SIMULATION RESULT:\n" + sim_summary)
    parts.append(f"\nACTIVE MASTER GUIDELINES ({guidelines.get('version_label')}):\n" + str(guidelines.get("content_md") or "")[:12000])
    return "\n".join(parts)


def answer_question(
    question: str,
    config: SeasonConfig,
    schedule_df: Optional[pd.DataFrame] = None,
    guidelines: Optional[Dict[str, Any]] = None,
    chat_history: Optional[Sequence[Dict[str, str]]] = None,
) -> Dict[str, Any]:
    """Answer a user question via Live LLM if configured, otherwise Deterministic Local Mode."""
    gl = guidelines or get_current_guidelines()
    llm = is_llm_configured()
    if not llm["configured"]:
        return answer_local(question, config, schedule_df=schedule_df, guidelines=gl)

    sim_summary = None
    parsed_closure = _try_parse_field_closure_question(question, config)
    if parsed_closure is not None:
        sim = simulate_field_closure(config, schedule_df, parsed_closure[0], parsed_closure[1])
        sim_summary = sim["summary_markdown"]

    system_prompt = _build_llm_context(config, schedule_df, gl, sim_summary=sim_summary)
    messages: List[Dict[str, str]] = [{"role": "system", "content": system_prompt}]
    for m in list(chat_history or [])[-6:]:
        if m.get("role") in ("user", "assistant") and m.get("content"):
            messages.append({"role": m["role"], "content": str(m["content"])})
    messages.append({"role": "user", "content": str(question)})

    api_key = (
        os.environ.get("XAI_API_KEY", "").strip()
        if llm["provider"] == "xai"
        else os.environ.get("OPENAI_API_KEY", "").strip()
    )
    req = urllib.request.Request(
        llm["endpoint"],
        data=json.dumps({"model": llm["model"], "messages": messages, "temperature": 0.2}).encode("utf-8"),
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        method="POST",
    )
    try:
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
        fallback = answer_local(question, config, schedule_df=schedule_df, guidelines=gl)
        fallback["answer"] = f"*(Live LLM unavailable: {exc} — showing local answer)*\n\n" + fallback["answer"]
        return fallback
