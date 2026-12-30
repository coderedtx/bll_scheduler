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
    assert ans["answer"] == "Field 1 has 4 open slots."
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
