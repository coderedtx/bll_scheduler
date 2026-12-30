"""Dashboard redesign: action bar, status strip, divisions overview columns, sidebar wiki, About tables."""
import os
import tempfile
from pathlib import Path

os.environ.setdefault("BLL_DATA_DIR", tempfile.mkdtemp(prefix="bll-dashboard-ui-"))

REPO_ROOT = Path(__file__).resolve().parents[1]


def _text(at) -> str:
    parts = [m.value for m in at.markdown] + [c.value for c in at.caption]
    for d in at.dataframe:
        parts.append(d.value.to_string())
    return "\n".join(str(x) for x in parts)


def test_dashboard_layout_before_and_after_solve():
    from streamlit.testing.v1 import AppTest
    from bll_scheduler import storage

    prev = os.environ.get("BLL_DATA_DIR")
    os.environ["BLL_DATA_DIR"] = tempfile.mkdtemp(prefix="bll-dashboard-ui-")
    os.environ["BLL_AUTH_DISABLED"] = "1"
    try:
        at = AppTest.from_file(str(REPO_ROOT / "app.py"), default_timeout=120)
        at.run()
        assert not at.exception, [e.value for e in at.exception]
        labels = [b.label for b in at.button]
        assert "Run Capacity Check" in labels and "Generate Schedule" in labels
        text = _text(at)
        assert "Divisions Configured" not in text
        assert "Last Solved Schedule" in text and "Not solved yet" in text
        assert "Prevailing Official Schedule" in text
        assert "Official &amp; Saved Schedules" in [s.value for s in at.subheader] or "Official & Saved Schedules" in [s.value for s in at.subheader]
        def find_row(node):
            if getattr(node, "key", None) == "dash_top_row":
                return node
            for child in getattr(node, "children", {}).values():
                found = find_row(child)
                if found is not None:
                    return found
            return None

        row = find_row(at.main)
        assert row is not None
        columns = list(list(row.children.values())[0].children.values())
        assert len(columns) == 5
        assert "Prevailing Official Schedule" in columns[0].markdown[0].value
        assert "Last Solved Schedule" in columns[1].markdown[0].value
        assert columns[2].button[0].label == "Run Capacity Check"
        assert columns[3].button[0].label == "Generate Schedule"
        assert columns[3].button[0].proto.type != "primary"
        popovers = columns[4].get("popover")
        assert len(popovers) == 1
        assert popovers[0].proto.popover.label == "Solve Details"
        overview = at.dataframe[0].value
        cols = list(overview.columns)
        assert cols.index("Scheduled Games") == cols.index("Target Games") + 1, cols
        assert cols.index("Scheduled In-Season Practices") == cols.index("Target In-Season Practices") + 1, cols
        assert set(overview["Scheduled Games"]) == {"—"}

        at.button(key="dash_generate_btn").click().run()
        assert not at.exception, [e.value for e in at.exception]
        text = _text(at)
        assert "Schedule Run Summary" in text
        assert "Not solved yet" not in text
        overview = at.dataframe[0].value
        assert "—" not in set(overview["Scheduled Games"]), overview
        assert "0 hard-rule violations" in text

        # Saving and activating a shared season shows it as the Prevailing Official Schedule.
        cfg = at.session_state["season_config"]
        storage.save_season_state("official-test", cfg, at.session_state["schedule_df"], saved_by="Tester")
        storage.set_active_season_id("official-test")
        at.run()
        assert not at.exception, [e.value for e in at.exception]
        assert "saved as &#x27;official-test&#x27;" in _text(at) or "saved as 'official-test'" in _text(at)
    finally:
        if prev is None:
            os.environ.pop("BLL_DATA_DIR", None)
        else:
            os.environ["BLL_DATA_DIR"] = prev


def test_assistant_uses_run_summary_capacity_rules_and_audit():
    from bll_scheduler import assistant, load_generic_spring_sample
    from bll_scheduler.capacity import check_capacity

    cfg = load_generic_spring_sample()
    cap = check_capacity(cfg)
    audit_entries = [{
        "timestamp_utc": "2026-12-30T17:00:00+00:00",
        "user_name": "Scheduler One",
        "action": "schedule_generated",
        "summary": "Generated schedule in 12.0s.",
    }]
    run = "The schedule solved with 0 hard rule violations.\n- Practices: Minors short of the in-season practice target: 2 per team (target 3)."
    ans = assistant.answer_question(
        "Why did practices fall short?", cfg, run_summary=run, capacity_report=cap, audit_entries=audit_entries
    )
    assert "Minors short" in ans["answer"], ans
    ans = assistant.answer_question("Which fields are tightest?", cfg, run_summary=run, capacity_report=cap)
    assert "Capacity Check" in ans["answer"], ans
    ans = assistant.answer_question("Who changed the schedule? Show the audit log.", cfg, audit_entries=audit_entries)
    assert "Scheduler One" in ans["answer"], ans
    ctx = assistant._build_llm_context(cfg, None, {"version_label": "v", "content_md": ""}, extra_context=assistant.build_extra_context(cfg, run, cap, audit_entries))
    assert "SCHEDULE RUN SUMMARY" in ctx and "CAPACITY CHECK" in ctx and "RECENT AUDIT LOG" in ctx


def test_ui_modules_stay_generic_except_branding():
    text = (REPO_ROOT / "bll_scheduler" / "assistant.py").read_text(encoding="utf-8")
    for tok in ["Weston", "Tiras", "Kindle", "Bayland"]:
        assert tok not in text, tok


def test_sidebar_chat_starters_conversation_and_clear(monkeypatch):
    from streamlit.testing.v1 import AppTest

    for key in ("GEMINI_API_KEY", "XAI_API_KEY", "OPENAI_API_KEY", "BLL_GITHUB_TOKEN"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("BLL_DATA_DIR", tempfile.mkdtemp(prefix="bll-sidebar-chat-"))
    monkeypatch.setenv("BLL_AUTH_DISABLED", "1")

    at = AppTest.from_file(str(REPO_ROOT / "app.py"), default_timeout=120).run()

    def starters():
        return [b.label for b in at.sidebar.button if str(b.key or "").startswith("ask_starter_")]

    assert not at.exception, [e.value for e in at.exception]
    initial = starters()
    assert any("ask-scheduler-sub" in m.value for m in at.sidebar.markdown)
    assert len(initial) == 3
    assert [e.label for e in at.sidebar.expander] == ["AI Key Setup (Gemini / Grok / OpenAI)"]

    at.sidebar.button(key="ask_starter_0").click().run()
    assert not at.exception, [e.value for e in at.exception]
    history = at.session_state["whatif_chat_history"]
    assert [m["role"] for m in history] == ["user", "assistant"]
    assert history[0]["content"] == initial[0]
    assert starters() == []
    assert any('<div class="ask-scheduler-mode">Mode: <b>Built-in assistant (no API key needed)</b>' in m.value for m in at.sidebar.markdown)

    at.sidebar.button(key="ask_scheduler_clear").click().run()
    assert not at.exception, [e.value for e in at.exception]
    assert at.session_state["whatif_chat_history"] == []
    assert starters() == initial

    at.sidebar.text_input(key="whatif_prompt_input").set_value("   ")
    at.sidebar.button(key="ask_scheduler_send").click().run()
    assert at.session_state["whatif_chat_history"] == []
    assert starters() == initial

    at.sidebar.text_input(key="whatif_prompt_input").set_value("Which fields are tightest?")
    at.sidebar.button(key="ask_scheduler_send").click().run()
    assert not at.exception, [e.value for e in at.exception]
    assert [m["role"] for m in at.session_state["whatif_chat_history"]] == ["user", "assistant"]
    assert at.session_state["whatif_chat_history"][0]["content"] == "Which fields are tightest?"
    assert starters() == []

    at.sidebar.text_input(key="ask_scheduler_api_key_input").set_value("AIza-test-key")
    at.sidebar.button(key="ask_scheduler_apply_key").click().run()
    assert not at.exception, [e.value for e in at.exception]
    assert at.session_state["ask_scheduler_api_key"] == "AIza-test-key"
    assert any('<div class="ask-scheduler-mode">Mode: <b>Live AI (GEMINI / ' in m.value for m in at.sidebar.markdown)
    at.sidebar.button(key="ask_scheduler_clear_key").click().run()
    assert at.session_state["ask_scheduler_api_key"] == ""
