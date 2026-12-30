"""League Branding (Admin card, persisted logos, dynamic league name) and Central Prevailing Time display."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
APP = str(REPO_ROOT / "app.py")
SEAL = REPO_ROOT / "assets" / "bellaire_seal_logo.png"
ICON = REPO_ROOT / "static" / "bll-app-icon.png"


def _fresh(monkeypatch) -> str:
    d = tempfile.mkdtemp(prefix="bll-branding-")
    monkeypatch.setenv("BLL_DATA_DIR", d)
    return d


def _png(color=(20, 80, 200, 255)) -> bytes:
    import io
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGBA", (32, 32), color).save(buf, format="PNG")
    return buf.getvalue()


def test_default_branding_persistence_and_retrieval(monkeypatch):
    _fresh(monkeypatch)
    from bll_scheduler import storage

    b = storage.get_league_branding(fallback_league_name="Bellaire Little League")
    assert b["configured"] is False
    assert b["league_name"] == "Bellaire Little League"
    assert b["brand_color"] == "#D4202E"
    assert b["league_logo_mode"] == "default"
    assert b["corner_icon_mode"] == "default"  # untouched deployment keeps the built-in calendar icon
    assert storage.template_db_path().name == "bll_scheduler.db"

    # Saving only the brand color keeps the built-in corner icon.
    b = storage.save_league_branding(brand_color="#1b4965", current_league_name="Bellaire Little League")
    assert b["brand_color"] == "#1B4965"
    assert b["corner_icon_mode"] == "default"
    again = storage.get_league_branding()
    assert again["brand_color"] == "#1B4965" and again["configured"] is True


def test_upload_custom_league_logo_and_corner_icon(monkeypatch):
    _fresh(monkeypatch)
    from bll_scheduler import storage

    logo, icon = _png(), _png((10, 160, 60, 255))
    b = storage.save_league_branding(
        league_name="Oakridge Youth Baseball",
        league_logo_bytes=logo,
        league_logo_mime="image/png",
        corner_icon_bytes=icon,
        corner_icon_mime="image/png",
        current_league_name="Bellaire Little League",
    )
    assert b["league_name"] == "Oakridge Youth Baseball"
    assert b["league_logo_mode"] == "custom" and b["league_logo_bytes"] == logo
    assert b["corner_icon_mode"] == "custom" and b["corner_icon_bytes"] == icon
    assert b["baseline_league_name"] == "Bellaire Little League"

    # A later save without re-uploading keeps both custom images.
    b = storage.save_league_branding(brand_color="#123456")
    assert b["league_logo_mode"] == "custom" and b["corner_icon_mode"] == "custom"

    with pytest.raises(storage.StorageError):
        storage.save_league_branding(league_logo_bytes=b"not an image", league_logo_mime="text/plain")

    prev = storage.reset_league_branding()
    assert prev["baseline_league_name"] == "Bellaire Little League"
    b = storage.get_league_branding(fallback_league_name="Bellaire Little League")
    assert b["configured"] is False
    assert b["league_logo_mode"] == "default" and b["corner_icon_mode"] == "default"
    assert b["brand_color"] == "#D4202E"


def test_league_logo_only_or_cleared_corner_icon_resolves_to_none(monkeypatch):
    _fresh(monkeypatch)
    from bll_scheduler import storage

    b = storage.save_league_branding(
        league_logo_bytes=_png(), league_logo_mime="image/png", current_league_name="Bellaire Little League"
    )
    assert b["league_logo_mode"] == "custom"
    assert b["corner_icon_mode"] == "none"
    assert b["corner_icon_bytes"] is None  # no fallback to the built-in icon

    storage.reset_league_branding()
    b = storage.save_league_branding(league_name="River Oaks Little League", current_league_name="Bellaire Little League")
    assert b["corner_icon_mode"] == "none" and b["corner_icon_bytes"] is None

    storage.reset_league_branding()
    b = storage.save_league_branding(clear_corner_icon=True, current_league_name="Bellaire Little League")
    assert b["corner_icon_mode"] == "none" and b["corner_icon_bytes"] is None
    assert b["league_logo_mode"] == "default"

    b = storage.save_league_branding(clear_league_logo=True)
    assert b["league_logo_mode"] == "none" and b["league_logo_bytes"] is None

    # Workbook / Season Inputs league-name sync follows the same rule.
    storage.reset_league_branding()
    b = storage.sync_branding_league_name("Bellaire Little League", previous_league_name="Bellaire Little League")
    assert b["corner_icon_mode"] == "default" and b["configured"] is False
    b = storage.sync_branding_league_name("West U Little League", previous_league_name="Bellaire Little League")
    assert b["league_name"] == "West U Little League" and b["corner_icon_mode"] == "none"


def _app(monkeypatch, auth_disabled=True):
    from streamlit.testing.v1 import AppTest

    monkeypatch.setenv("BLL_AUTH_DISABLED", "1" if auth_disabled else "0")
    if not auth_disabled:
        monkeypatch.delenv("BLL_AUTH_DISABLED", raising=False)
    return AppTest.from_file(APP, default_timeout=180).run()


def _logo_rows(elements):
    return [str(m.value) for m in elements if 'class="bll-logo-row' in str(m.value)]


def test_dynamic_league_name_propagates_to_sidebar_header_and_login(monkeypatch):
    _fresh(monkeypatch)
    from bll_scheduler import storage

    at = _app(monkeypatch)
    assert not at.exception, [e.value for e in at.exception]
    side = "\n".join(str(m.value) for m in at.sidebar.markdown)
    assert "bll-sidebar-brand-title'>Bellaire Little League<" in side
    assert len(_logo_rows(at.sidebar.markdown)) == 1  # default deployment shows the built-in corner icon
    main = "\n".join(str(m.value) for m in at.markdown)
    assert "Bellaire Little League — Scheduling Dashboard" in main
    assert "Brand Color (optional)" not in [w.label for w in at.color_picker]
    assert "League Branding" in [s.value for s in at.subheader]
    labels = [b.label for b in at.button]
    assert {"admin_save_branding": "Save Branding", "admin_reset_branding": "Reset",
            "admin_clear_league_logo": "Clear", "admin_clear_corner_icon": "Clear"}.items() <= {
            b.key: b.label for b in at.button
        }.items()
    expanders = [e.label for e in at.expander]
    assert "1. Season Name & Dates" in expanders and "1. League Branding & Season Dates" not in expanders

    # Admin saves a new league name and uploads only a League Logo.
    at.text_input(key="admin_brand_league_name").set_value("River Oaks Little League")
    at.get("file_uploader")  # ensure uploaders exist
    logo_uploader = [u for u in at.get("file_uploader") if str(u.key or "").startswith("admin_league_logo_upload_")][0]
    logo_uploader.upload("logo.png", _png(), "image/png")
    at.button(key="admin_save_branding").click().run()
    assert not at.exception, [e.value for e in at.exception]
    b = storage.get_league_branding()
    assert b["league_name"] == "River Oaks Little League"
    assert b["league_logo_mode"] == "custom"
    assert b["corner_icon_mode"] == "none"
    side = "\n".join(str(m.value) for m in at.sidebar.markdown)
    assert "bll-sidebar-brand-title'>River Oaks Little League<" in side
    assert _logo_rows(at.sidebar.markdown) == []  # no upper-left icon
    main = "\n".join(str(m.value) for m in at.markdown)
    assert "River Oaks Little League — Scheduling Dashboard" in main
    assert at.session_state["season_config"].league_name == "River Oaks Little League"

    # Login page (auth enabled, before sign-in) reads persisted branding.
    at2 = _app(monkeypatch, auth_disabled=False)
    assert not at2.exception, [e.value for e in at2.exception]
    login_md = "\n".join(str(m.value) for m in at2.markdown)
    assert "River Oaks Little League" in login_md and "Oswald" in login_md
    rows = _logo_rows(at2.markdown)
    assert len(rows) == 1 and "bll-logo-right" in rows[0]  # league logo only, no upper-left icon

    # Reset restores default branding.
    monkeypatch.setenv("BLL_AUTH_DISABLED", "1")
    at.button(key="admin_reset_branding").click().run()
    assert not at.exception, [e.value for e in at.exception]
    assert storage.get_league_branding()["configured"] is False
    side = "\n".join(str(m.value) for m in at.sidebar.markdown)
    assert "bll-sidebar-brand-title'>Bellaire Little League<" in side
    assert len(_logo_rows(at.sidebar.markdown)) == 1


def test_default_login_page_shows_both_bll_logos(monkeypatch):
    _fresh(monkeypatch)
    at = _app(monkeypatch, auth_disabled=False)
    assert not at.exception, [e.value for e in at.exception]
    rows = _logo_rows(at.markdown)
    assert any("bll-logo-left" in r for r in rows) and any("bll-logo-right" in r for r in rows)
    assert "Bellaire Little League" in "\n".join(str(m.value) for m in at.markdown)


def test_central_prevailing_time_formatting():
    from bll_scheduler.audit import format_central_prevailing_time

    assert format_central_prevailing_time("2026-12-30T22:15:00+00:00") == "2026-12-30 04:15 PM CPT"
    assert format_central_prevailing_time("2026-12-30T22:15:00+00:00", "short") == "Dec 30, 2026 · 4:15 PM CPT"
    assert format_central_prevailing_time("2026-07-01T03:30:00Z", "short") == "Jun 30, 2026 · 10:30 PM CPT"
    assert format_central_prevailing_time("2026-07-01T03:30:00Z", "date") == "Jun 30, 2026"
    assert format_central_prevailing_time("") == ""
