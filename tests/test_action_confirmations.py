import ast
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]


def _full_app():
    import app
    app.main()


@pytest.fixture
def at(tmp_path, monkeypatch):
    monkeypatch.setenv("BLL_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("BLL_AUTH_DISABLED", "1")
    at = AppTest.from_function(_full_app, default_timeout=120).run()
    _ok(at)
    return at


def _ok(at):
    assert not at.exception, [e.value for e in at.exception]


def _lines(at, key):
    return [m.value for m in at.markdown if f'data-action="{key}"' in str(m.value)]


def _toasts(at):
    return [t.value for t in at.toast]


@pytest.mark.parametrize("button,key", [
    ("dash_capacity_btn", "capacity_dashboard"),
    ("inputs_capacity_btn", "capacity_inputs"),
])
def test_capacity_check_confirms_and_persists(at, button, key):
    assert not _lines(at, key)
    at.button(key=button).click().run()
    _ok(at)
    assert any("Capacity Check complete" in t for t in _toasts(at))
    lines = _lines(at, key)
    assert len(lines) == 1
    assert "Last run" in lines[0] and "CPT" in lines[0]
    assert "config: Fall 2026" in lines[0]

    at.button(key=button).click().run()
    _ok(at)
    assert "(run 2)" in _lines(at, key)[0]

    at.run()
    _ok(at)
    assert len(_lines(at, key)) == 1
    assert not any("Capacity Check complete" in t for t in _toasts(at))


def test_actions_with_reruns_and_downloads_confirm(at):
    at.button(key="shared_save_btn").click().run()
    _ok(at)
    assert any("Schedule saved" in t for t in _toasts(at))
    assert _lines(at, "shared_save")
    at.run()  # Refresh the list of saved schedules.
    _ok(at)

    at.button(key="shared_active_btn").click().run()
    _ok(at)
    assert any("Official schedule set" in t for t in _toasts(at))
    assert _lines(at, "shared_load")

    at.button(key="season_template_archive_current_btn").click().run()
    _ok(at)
    assert any("Template archived" in t for t in _toasts(at))
    assert _lines(at, "template_archive")

    apply = next(b for b in at.button if b.label == "Apply Season Inputs")
    apply.click().run()
    _ok(at)
    assert any("Season Inputs applied" in t for t in _toasts(at))
    assert _lines(at, "apply_season_inputs")

    at.button(key="admin_save_branding").click().run()
    _ok(at)
    assert any("League Branding saved" in t for t in _toasts(at))
    assert _lines(at, "branding")


def _download_app():
    import streamlit as st
    from bll_scheduler.action_confirmation import (
        confirmed_download_button, flush_action_toasts, render_action_confirmation,
    )
    confirmed_download_button(st, "test_download", "Download", data=b"abc", file_name="test.csv", key="dl")
    render_action_confirmation("test_download")
    flush_action_toasts()


def test_download_confirmation(tmp_path, monkeypatch):
    monkeypatch.setenv("BLL_DATA_DIR", str(tmp_path))
    at = AppTest.from_function(_download_app, default_timeout=30).run()
    _ok(at)
    at.get("download_button")[0].click().run()
    _ok(at)
    assert any("Download started: test.csv" in t for t in _toasts(at))
    assert "test.csv" in _lines(at, "test_download")[0]


def test_all_downloads_use_shared_confirmation():
    for name in ("app.py", "bll_scheduler/ui_tabs.py"):
        tree = ast.parse((ROOT / name).read_text())
        direct = [
            n.lineno for n in ast.walk(tree)
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
            and n.func.attr == "download_button"
        ]
        assert not direct, f"{name}: use confirmed_download_button at lines {direct}"
