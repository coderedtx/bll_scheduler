"""Tests for Schedule Builder rename and interactive Monthly/Weekly Schedule Calendar."""
from __future__ import annotations

from datetime import date
import os
from pathlib import Path
import sys
import tempfile

import pandas as pd

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from bll_scheduler import storage
from bll_scheduler.calendar_view import (
    count_events_in_period,
    default_anchor_date,
    group_events_by_date,
    period_header_label,
    render_monthly_calendar_html,
    render_weekly_calendar_html,
    step_month,
    step_week,
)
from bll_scheduler.config import load_generic_spring_sample


def _sample_schedule_df() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {"Date": "2027-03-06", "Day": "Sat", "Time": "5:30 PM", "Field": "Field A", "League": "MAJ", "Type": "Game", "Home": "MAJ-1", "Away": "MAJ-2"},
            {"Date": "2027-03-06", "Day": "Sat", "Time": "9:00 AM", "Field": "Field B", "League": "MIN", "Type": "Game", "Home": "MIN-1", "Away": "MIN-2"},
            {"Date": "2027-03-06", "Day": "Sat", "Time": "11:00 AM", "Field": "Field A", "League": "MAJ", "Type": "Practice", "Home": "MAJ-3", "Away": "MAJ-4"},
            {"Date": "2027-03-06", "Day": "Sat", "Time": "1:00 PM", "Field": "Field C", "League": "AAA", "Type": "Scrimmage", "Home": "AAA-1", "Away": "AAA-2"},
            {"Date": "2027-03-06", "Day": "Sat", "Time": "3:00 PM", "Field": "Field A", "League": "MAJ", "Type": "Game", "Home": "MAJ-3", "Away": "MAJ-1"},
            {"Date": "2027-03-08", "Day": "Mon", "Time": "6:00 PM", "Field": "Field B", "League": "MIN", "Type": "Practice", "Home": "MIN-3", "Away": ""},
            {"Date": "2027-04-03", "Day": "Sat", "Time": "10:00 AM", "Field": "Field A", "League": "MAJ", "Type": "Game", "Home": "MAJ-2", "Away": "MAJ-4"},
        ]
    )


def test_calendar_view_monthly_and_weekly_rendering():
    df = _sample_schedule_df()
    anchor = default_anchor_date(df)
    assert anchor == date(2027, 3, 6)

    grouped = group_events_by_date(df)
    # 2027-03-06 should sort 9:00 AM before 11:00 AM before 1:00 PM before 3:00 PM before 5:30 PM
    sat_times = [e["time"] for e in grouped[date(2027, 3, 6)]]
    assert sat_times == ["9:00 AM", "11:00 AM", "1:00 PM", "3:00 PM", "5:30 PM"], sat_times

    assert period_header_label(anchor, "Monthly") == "March 2027"
    assert count_events_in_period(grouped, anchor, "Monthly") == 6
    assert period_header_label(step_month(anchor, 1), "Monthly") == "April 2027"
    assert count_events_in_period(grouped, step_month(anchor, 1), "Monthly") == 1

    # Monthly HTML has 7 weekday headers, color-coded pills, and +2 more overflow on Sat Mar 6
    month_html = render_monthly_calendar_html(grouped, anchor, max_visible_per_day=3)
    for dow in ["SUN", "MON", "TUE", "WED", "THU", "FRI", "SAT"]:
        assert dow in month_html
    assert "+2 more" in month_html
    assert "MIN-2 @ MIN-1" in month_html
    assert "sched-cal-game" in month_html
    assert "sched-cal-practice" in month_html
    assert "sched-cal-special" in month_html

    # Weekly HTML covers Sun Feb 28 – Sat Mar 6, 2027 and next week Sun Mar 7 – Sat Mar 13, 2027
    assert period_header_label(anchor, "Weekly") == "Feb 28 – Mar 6, 2027"
    assert count_events_in_period(grouped, anchor, "Weekly") == 5
    next_wk = step_week(anchor, 1)
    assert period_header_label(next_wk, "Weekly") == "Mar 7 – 13, 2027"
    assert count_events_in_period(grouped, next_wk, "Weekly") == 1
    week_html = render_weekly_calendar_html(grouped, anchor)
    assert "sched-cal-week-grid" in week_html
    assert "MAJ-2 @ MAJ-1" in week_html


def test_calendar_view_module_is_generic():
    src = (REPO_ROOT / "bll_scheduler" / "calendar_view.py").read_text(encoding="utf-8").lower()
    assert "bellaire" not in src
    assert "bll" not in src


def test_streamlit_schedule_builder_tab_and_calendar_navigation():
    from streamlit.testing.v1 import AppTest

    prev_dir = os.environ.get("BLL_DATA_DIR")
    prev_auth = os.environ.get("BLL_AUTH_DISABLED")
    with tempfile.TemporaryDirectory(prefix="bll_builder_cal_") as tmp:
        try:
            os.environ["BLL_DATA_DIR"] = tmp
            os.environ["BLL_AUTH_DISABLED"] = "1"
            cfg = load_generic_spring_sample()
            sched_df = _sample_schedule_df()
            storage.save_season_state("spring-2027-cal", cfg, sched_df, saved_by="CalTest")
            storage.set_active_season_id("spring-2027-cal")

            at = AppTest.from_file(str(REPO_ROOT / "app.py"), default_timeout=45)
            at.run()
            assert not at.exception, [e.value for e in at.exception]

            tab_labels = [t.label for t in at.tabs]
            assert "Schedule Builder" in tab_labels, tab_labels
            assert "Schedule Explorer" not in tab_labels, tab_labels

            subheaders = [s.value for s in at.subheader]
            assert "Schedule Builder" in subheaders
            assert "Schedule Calendar" in subheaders
            assert subheaders.index("Schedule Builder") < subheaders.index("Schedule Calendar")

            md = "\n".join(str(m.value) for m in at.markdown)
            assert "March 2027" in md
            assert "sched-cal-month-grid" in md

            # Click '>' to advance to April 2027
            at.button(key="cal_next_btn").click().run()
            assert not at.exception, [e.value for e in at.exception]
            md_apr = "\n".join(str(m.value) for m in at.markdown)
            assert "April 2027" in md_apr

            # Click 'Season Start' to jump back to March 2027
            at.button(key="cal_season_start_btn").click().run()
            assert not at.exception, [e.value for e in at.exception]
            md_back = "\n".join(str(m.value) for m in at.markdown)
            assert "March 2027" in md_back

            # Switch to Weekly view
            at.radio(key="builder_cal_view_mode").set_value("Weekly").run()
            assert not at.exception, [e.value for e in at.exception]
            md_wk = "\n".join(str(m.value) for m in at.markdown)
            assert "sched-cal-week-grid" in md_wk
            assert "Feb 28 – Mar 6, 2027" in md_wk
        finally:
            if prev_dir is None:
                os.environ.pop("BLL_DATA_DIR", None)
            else:
                os.environ["BLL_DATA_DIR"] = prev_dir
            if prev_auth is None:
                os.environ.pop("BLL_AUTH_DISABLED", None)
            else:
                os.environ["BLL_AUTH_DISABLED"] = prev_auth
