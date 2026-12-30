"""Unit tests for Google Gemini API key support in bll_scheduler.assistant."""
import io
import json
import urllib.error
from unittest.mock import patch

from bll_scheduler import assistant, load_generic_spring_sample


class _FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()
        return False


def test_gemini_detection_and_model_override(monkeypatch):
    for k in ("GEMINI_API_KEY", "XAI_API_KEY", "OPENAI_API_KEY", "BLL_LLM_MODEL", "BLL_GEMINI_MODEL"):
        monkeypatch.delenv(k, raising=False)

    assert assistant.is_llm_configured()["configured"] is False

    monkeypatch.setenv("GEMINI_API_KEY", "AIza-test-key")
    cfg = assistant.is_llm_configured()
    assert cfg["configured"] is True
    assert cfg["provider"] == "gemini"
    assert cfg["model"] == "gemini-3.5-flash-lite"
    assert "generativelanguage.googleapis.com/v1beta/models/gemini-3.5-flash-lite:generateContent" in cfg["endpoint"]

    monkeypatch.setenv("BLL_GEMINI_MODEL", "gemini-2.5-pro")
    cfg2 = assistant.is_llm_configured()
    assert cfg2["model"] == "gemini-2.5-pro"
    assert "gemini-2.5-pro:generateContent" in cfg2["endpoint"]


def test_session_key_override_infers_provider(monkeypatch):
    for k in ("GEMINI_API_KEY", "XAI_API_KEY", "OPENAI_API_KEY", "BLL_LLM_MODEL", "BLL_GEMINI_MODEL"):
        monkeypatch.delenv(k, raising=False)

    assert assistant.is_llm_configured(api_key_override="AIza12345")["provider"] == "gemini"
    assert assistant.is_llm_configured(api_key_override="AQ.Ab8test")["provider"] == "gemini"
    assert assistant.is_llm_configured(api_key_override="xai-12345")["provider"] == "xai"
    assert assistant.is_llm_configured(api_key_override="sk-12345")["provider"] == "openai"


def test_gemini_request_payload_and_response_parsing(monkeypatch):
    for k in ("GEMINI_API_KEY", "XAI_API_KEY", "OPENAI_API_KEY", "BLL_LLM_MODEL", "BLL_GEMINI_MODEL"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("GEMINI_API_KEY", "AIza-secret-123")

    captured = {}

    def fake_urlopen(req, timeout=30):
        captured["url"] = req.full_url
        captured["headers"] = dict(req.header_items())
        captured["body"] = json.loads(req.data.decode("utf-8"))
        resp_body = json.dumps({
            "candidates": [
                {"content": {"role": "model", "parts": [{"text": "Field 1 has 4 open slots."}]}}
            ]
        }).encode("utf-8")
        return _FakeResponse(resp_body)

    cfg = load_generic_spring_sample()
    with patch("urllib.request.urlopen", side_effect=fake_urlopen):
        ans = assistant.answer_question(
            "Which field has open slots?",
            cfg,
            chat_history=[
                {"role": "user", "content": "Hi"},
                {"role": "assistant", "content": "Hello!"},
            ],
        )

    assert ans["mode"] == "llm_gemini"
    assert ans["model"] == "gemini-3.5-flash-lite"
    assert ans["answer"].startswith("Field 1 has 4 open slots.")
    # The model omitted citations, so the assistant appends the source notation.
    assert "**Sources:**" in ans["answer"]
    assert "key=AIza-secret-123" in captured["url"]
    assert "systemInstruction" in captured["body"]
    assert captured["body"]["contents"][0]["role"] == "user"
    assert captured["body"]["contents"][1]["role"] == "model"
    assert captured["body"]["contents"][2] == {"role": "user", "parts": [{"text": "Which field has open slots?"}]}
    assert captured["body"]["generationConfig"]["temperature"] == 0.2


def test_gemini_http_error_falls_back_to_local(monkeypatch):
    for k in ("GEMINI_API_KEY", "XAI_API_KEY", "OPENAI_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("GEMINI_API_KEY", "AIza-bad-key")

    cfg = load_generic_spring_sample()
    with patch("urllib.request.urlopen", side_effect=urllib.error.URLError("offline")):
        ans = assistant.answer_question("Which fields are tightest?", cfg)

    assert ans["mode"].startswith("local_")
    assert "Live LLM unavailable" in ans["answer"]


def _priority_fixture(monkeypatch, tmp_path):
    import pandas as pd
    from bll_scheduler.config import SpecialEventRule

    for k in ("GEMINI_API_KEY", "XAI_API_KEY", "OPENAI_API_KEY", "BLL_LLM_MODEL", "BLL_GEMINI_MODEL"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("BLL_DATA_DIR", str(tmp_path))
    cfg = load_generic_spring_sample()
    d = cfg.divisions[0]
    a, b = d.teams[0], d.teams[1]
    cfg.special_events.append(SpecialEventRule(
        event_name="Family Showcase", league=d.code,
        start_date=cfg.last_game, end_date=cfg.last_game,
        event_type="Exhibition",
    ))

    def row(dt, field, typ, event=""):
        return {
            "Date": dt, "Day": dt.strftime("%a"), "Time": "6:00pm", "Field": field,
            "League": d.code, "Type": typ, "Home": a, "Away": b, "Event": event,
            "Counts Toward Standings": "Yes" if typ == "Game" else "No",
        }

    from datetime import timedelta
    start = cfg.games_start  # Monday March 15, 2027
    df = pd.DataFrame([
        row(cfg.practice_start, "Pre Practice Field", "Practice"),
        row(start, "Game Field A", "Game"),
        row(start + timedelta(days=1), "Game Field A", "Game"),
        row(start + timedelta(days=5), "Game Field B", "Game"),
        row(start + timedelta(days=2), "In Practice Field", "Practice"),
        row(cfg.practice_start + timedelta(days=1), "Scrimmage Field", "Scrimmage"),
        row(cfg.last_game, "Showcase Field", "Exhibition", "Family Showcase"),
        row(start + timedelta(days=3), "Unused Open Field", "Open Time Slot"),
    ])
    df.attrs["flex_log"] = [{"lever": "overflow_game_fields", "division": d.code, "fields": ["Game Field B"]}]
    df.attrs["flex_rules_activated"] = ["overflow_game_fields"]
    gl = {"version_label": "RevC", "content_md": "# Games and practices\nEvery team should receive its target games and practices."}
    return cfg, df, gl


def _capture_gemini(monkeypatch, reply):
    monkeypatch.setenv("GEMINI_API_KEY", "AIza-test-key")
    captured = {}

    def fake_urlopen(req, timeout=30):
        captured["prompt"] = json.loads(req.data.decode("utf-8"))["systemInstruction"]["parts"][0]["text"]
        body = {"candidates": [{"content": {"role": "model", "parts": [{"text": reply}]}}]}
        return _FakeResponse(json.dumps(body).encode("utf-8"))

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    return captured


def test_gemini_prioritizes_active_schedule_and_requires_sources(monkeypatch, tmp_path):
    from bll_scheduler import storage

    cfg, df, gl = _priority_fixture(monkeypatch, tmp_path)
    storage.save_season_state("official", cfg, df, saved_by="Tester")
    storage.set_active_season_id("official")
    reply = (
        f"1. In the Active schedule [Active Schedule ({cfg.season_label})]: three games.\n"
        "2. What the rules & Guidelines say [Master Guidelines (RevC)]: more games are targeted."
    )
    captured = _capture_gemini(monkeypatch, reply)
    ans = assistant.answer_question("How many games and practices are there?", cfg, schedule_df=df, guidelines=gl)
    prompt = captured["prompt"]

    assert prompt.startswith(assistant.OUTCOME_HEADER)
    assert prompt.index(assistant.OUTCOME_HEADER) < prompt.index(assistant.RULES_HEADER)
    actual, rules = prompt.split(assistant.RULES_HEADER, 1)
    assert "Active (Prevailing Official) Schedule" in actual
    assert f"Source: Active Schedule ({cfg.season_label})" in actual
    assert "Every team should receive its target games" in rules
    assert "SHOULD be the case" in rules
    first = prompt.index("1. **In the current/Active schedule:**")
    second = prompt.index("2. **What the rules & Guidelines say:**")
    assert first < second
    assert "Never cite the Guidelines alone" in prompt
    assert "Every answer must explicitly notate where each part" in prompt
    for source in ("Season Inputs / Config", "Soft & Flex Rules", "Capacity Check", "Audit Log", "Master Guidelines (RevC)"):
        assert source in prompt
    assert ans["answer"] == reply


def test_context_includes_per_division_schedule_actuals(monkeypatch, tmp_path):
    cfg, df, gl = _priority_fixture(monkeypatch, tmp_path)
    captured = _capture_gemini(monkeypatch, "Answer.")
    assistant.answer_question(
        "Tell me about the schedule", cfg, schedule_df=df, guidelines=gl,
        run_summary="Plain-English test run summary.",
    )
    prompt = captured["prompt"]
    actual = prompt.split(assistant.RULES_HEADER, 1)[0]
    assert "working draft" in actual
    assert f"Current Working Draft ({cfg.season_label})" in actual
    for d in cfg.divisions:
        assert f"DIVISION {d.code} ({d.name}):" in actual
    d = cfg.divisions[0]
    block = actual.split(f"DIVISION {d.code} (", 1)[1].split("DIVISION ", 1)[0]
    assert "0–3 official games per team (min–max)" in block
    assert "Actual pre-season practices: 1 sessions; 0–1 per team." in block
    assert "Actual in-season practices: 1 sessions; 0–1 per team." in block
    assert "Actual game fields used: Game Field A: 2, Game Field B: 1." in block
    assert "Actual practice fields used: Pre Practice Field: 1, In Practice Field: 1." in block
    assert "Actual games by day: 2 weekday, 1 Saturday." in block
    assert "Actual practices by day: 2 weekday, 0 Saturday." in block
    assert "Scrimmage Field" in block
    assert "Family Showcase — 1 event(s)" in block
    assert "Unused Open Field" not in prompt
    assert "HARD FAILURES:" in actual
    assert "Plain-English test run summary." in actual
    assert "overflow_game_fields" in actual


def test_assistant_uses_saved_active_schedule_when_none_loaded(monkeypatch, tmp_path):
    from bll_scheduler import storage

    cfg, df, gl = _priority_fixture(monkeypatch, tmp_path)
    empty = assistant.build_context(cfg, None, gl)
    assert "No solved schedule is loaded yet." in empty

    storage.save_season_state("official", cfg, df, saved_by="Tester")
    storage.set_active_season_id("official")
    ctx = assistant.build_context(cfg, None, gl)
    assert "Using the saved league Active" in ctx
    assert "Game Field A: 2" in ctx

    local = assistant.answer_local("How many games are there?", cfg, guidelines=gl)
    assert f"Active Schedule ({cfg.season_label})" in local["answer"]

    draft = df.iloc[:2].copy()
    draft_ctx = assistant.build_context(cfg, draft, gl)
    assert f"Current Working Draft ({cfg.season_label})" in draft_ctx
    assert "SEPARATE SAVED ACTIVE SCHEDULE" in draft_ctx


def test_local_answers_lead_with_schedule_and_cite_sources(monkeypatch, tmp_path):
    from bll_scheduler import storage

    cfg, df, gl = _priority_fixture(monkeypatch, tmp_path)
    draft = assistant.answer_local("How many games and practices are there?", cfg, schedule_df=df, guidelines=gl)
    assert f"Sources:** Part 1: Current Working Draft ({cfg.season_label})" in draft["answer"]

    storage.save_season_state("official", cfg, df, saved_by="Tester")
    storage.set_active_season_id("official")
    for question in (
        "What do the guidelines say about games and practices?",
        f"How many games does {cfg.divisions[0].teams[0]} have?",
        "What are the soft and flex rules?",
        "Who changed the schedule? Show the audit log.",
        f"What if Game Field A is closed on {cfg.games_start.isoformat()}?",
        f"What if {cfg.divisions[0].game_fields[0]} is closed on {cfg.games_start.isoformat()}?",
    ):
        local = assistant.answer_local(question, cfg, schedule_df=df, guidelines=gl)
        text = local["answer"]
        assert text.startswith("**1. In the current/Active schedule")
        assert text.index("**1. In the current/Active schedule") < text.index("**2. What the rules & Guidelines say")
        sources = text.splitlines()[-1]
        assert sources.startswith("**Sources:**")
        assert f"Active Schedule ({cfg.season_label})" in sources
        assert "Season Inputs / Config" in sources
        assert "Master Guidelines (RevC)" in sources
        if "audit" in question.lower():
            assert "Audit Log" in sources

    storage.set_active_season_id(None)
    none_answer = assistant.answer_local("What about games?", cfg, guidelines=gl)
    assert "No solved schedule is loaded yet." in none_answer["answer"].split("**2.")[0]
