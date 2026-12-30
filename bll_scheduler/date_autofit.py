"""Auto-Fit Season Dates: recommend the shortest season window that makes every target achievable.

Given the current season configuration (divisions, teams, fields, allowed days, game and
practice targets, blackouts, soft/flex rules, time slots), search candidate date windows and
use :func:`bll_scheduler.capacity.check_capacity` to find the shortest window with zero
``impossible`` capacity findings. Pure calculation: the input config is never mutated.
"""

from __future__ import annotations

import copy
from datetime import date, timedelta
from typing import Any, Dict, List, Optional, Tuple

from .capacity import check_capacity
from .config import SeasonConfig

MAX_SEARCH_DAYS = 7 * 30  # never look more than ~30 weeks beyond the anchor
COMFORT_EXTRA_WEEKS = 2


def _fmt(d: Optional[date]) -> str:
    return d.strftime("%a %b ") + str(d.day) + d.strftime(", %Y") if isinstance(d, date) else "—"


def _counts(cfg: SeasonConfig) -> Tuple[int, int, List[Any], List[Any]]:
    rep = check_capacity(cfg)
    return len(rep.impossible), len(rep.tight), list(rep.impossible), list(rep.tight)


def _candidate(
    base: SeasonConfig,
    practice_start: date,
    practice_only_end: date,
    games_start: date,
    season_end: date,
    orig: Dict[str, date],
) -> SeasonConfig:
    """Copy ``base`` with new season dates; per-division overrides move with the boundary they sat on."""
    cfg = copy.deepcopy(base)
    end_delta = season_end - orig["season_end"]
    start_delta = practice_start - orig["practice_start"]
    po_delta = practice_only_end - orig["practice_only_end"]
    gs_delta = games_start - orig["games_start"]
    cfg.practice_start = practice_start
    cfg.practice_only_end = practice_only_end
    cfg.games_start = games_start
    cfg.last_game = season_end
    lp_offset = orig["last_practice"] - orig["season_end"]
    cfg.last_practice = season_end + lp_offset

    for d in cfg.divisions:
        if d.practice_start is not None:
            d.practice_start = d.practice_start + start_delta
        if d.practice_only_end is not None:
            d.practice_only_end = d.practice_only_end + po_delta
        if d.games_start is not None:
            d.games_start = d.games_start + gs_delta
        if d.last_game is not None:
            d.last_game = d.last_game + end_delta
        if d.last_practice is not None:
            d.last_practice = d.last_practice + end_delta
    return cfg


def _limiting(impossible: List[Any], tight: List[Any]) -> List[str]:
    out: List[str] = []
    for f in list(impossible) + list(tight):
        scope = str(getattr(f, "scope", "") or "")
        msg = str(getattr(f, "message", "") or "")
        label = f"{scope}: {msg}" if scope and not msg.startswith(scope) else msg
        if label and label not in out:
            out.append(label)
    return out[:6]


def autofit_season_dates(
    cfg: SeasonConfig,
    anchor_mode: str = "start",
    anchor_date: Optional[date] = None,
    keep_practice_only_weeks: Optional[int] = None,
) -> Dict[str, Any]:
    """Recommend season dates that make the configured targets achievable.

    anchor_mode="start": fix the Season Start (Practice Start) and solve for Practice-Only End,
    Regular Season Start, and the Season End.
    anchor_mode="end": fix the Season End and solve backward for the Season Start,
    Practice-Only End, and Regular Season Start.
    """
    mode = str(anchor_mode or "start").strip().lower()
    if mode not in {"start", "end"}:
        raise ValueError("anchor_mode must be 'start' or 'end'.")

    orig = {
        "practice_start": cfg.practice_start,
        "practice_only_end": cfg.practice_only_end,
        "games_start": cfg.games_start,
        "season_end": cfg.last_game,
        "last_practice": cfg.last_practice,
    }
    po_len = (cfg.practice_only_end - cfg.practice_start).days
    gap = (cfg.games_start - cfg.practice_only_end).days
    if keep_practice_only_weeks is not None:
        po_len = max(0, int(keep_practice_only_weeks) * 7 - 1)
    po_len = max(po_len, 0)

    def layout_from_start(start: date) -> Tuple[date, date, date]:
        po_end = start + timedelta(days=po_len)
        g_start = po_end + timedelta(days=gap)
        return start, po_end, g_start

    evaluated = 0

    if mode == "start":
        start = anchor_date or cfg.practice_start
        p_start, po_end, g_start = layout_from_start(start)
        # Keep the configured end as the first guess only when it is after games start;
        # the search always looks for the SHORTEST feasible end, starting the day after games start.
        first_end = g_start + timedelta(days=1)
        found_end: Optional[date] = None
        last_imp: List[Any] = []
        last_tight: List[Any] = []
        day = first_end
        limit = start + timedelta(days=MAX_SEARCH_DAYS)
        while day <= limit:
            cand = _candidate(cfg, p_start, po_end, g_start, day, orig)
            n_imp, n_tight, imp, tight = _counts(cand)
            evaluated += 1
            if n_imp == 0:
                found_end = day
                last_tight = tight
                break
            last_imp = imp
            day += timedelta(days=1)
        season_end = found_end
        rec_start, rec_po, rec_gs = p_start, po_end, g_start
    else:
        season_end = anchor_date or cfg.last_game
        found_start: Optional[date] = None
        last_imp = []
        last_tight = []
        # Latest (shortest) start first: begin at the configured offsets measured back from the end,
        # but never later than what leaves at least one day of games.
        latest_start = season_end - timedelta(days=po_len + gap + 2)
        start = latest_start
        earliest = season_end - timedelta(days=MAX_SEARCH_DAYS)
        rec_start = rec_po = rec_gs = None  # type: ignore[assignment]
        while start >= earliest:
            p_start, po_end, g_start = layout_from_start(start)
            cand = _candidate(cfg, p_start, po_end, g_start, season_end, orig)
            n_imp, n_tight, imp, tight = _counts(cand)
            evaluated += 1
            if n_imp == 0:
                found_start = start
                rec_start, rec_po, rec_gs = p_start, po_end, g_start
                last_tight = tight
                break
            last_imp = imp
            start -= timedelta(days=1)
        if found_start is None:
            rec_start, rec_po, rec_gs = layout_from_start(latest_start)

    feasible = (season_end is not None) if mode == "start" else (found_start is not None)

    comfortable_end: Optional[date] = None
    comfortable_start: Optional[date] = None
    comfortable_po: Optional[date] = None
    comfortable_gs: Optional[date] = None
    final_cfg: Optional[SeasonConfig] = None
    if feasible:
        assert season_end is not None
        final_cfg = _candidate(cfg, rec_start, rec_po, rec_gs, season_end, orig)
        n_imp, n_tight, imp, tight_final = _counts(final_cfg)
        cushion_days = COMFORT_EXTRA_WEEKS * 7 if n_tight else 7
        if mode == "start":
            # Extend the end by up to the cushion; prefer the first end with no tight findings.
            comfortable_end = season_end + timedelta(days=cushion_days)
            comfortable_start, comfortable_po, comfortable_gs = rec_start, rec_po, rec_gs
            if n_tight:
                for extra in range(1, cushion_days + 1):
                    d2 = season_end + timedelta(days=extra)
                    c2 = _candidate(cfg, rec_start, rec_po, rec_gs, d2, orig)
                    i2, t2, _, _ = _counts(c2)
                    evaluated += 1
                    if i2 == 0 and t2 == 0:
                        comfortable_end = d2
                        break
        else:
            # The end is anchored, so the cushion moves the start (and the practice-only /
            # regular-season boundaries that follow it) earlier.
            comfortable_end = season_end
            comfortable_start = rec_start - timedelta(days=cushion_days)
            comfortable_po = rec_po - timedelta(days=cushion_days)
            comfortable_gs = rec_gs - timedelta(days=cushion_days)
            if n_tight:
                for extra in range(1, cushion_days + 1):
                    s2 = rec_start - timedelta(days=extra)
                    p2, po2, g2 = layout_from_start(s2)
                    c2 = _candidate(cfg, p2, po2, g2, season_end, orig)
                    i2, t2, _, _ = _counts(c2)
                    evaluated += 1
                    if i2 == 0 and t2 == 0:
                        comfortable_start, comfortable_po, comfortable_gs = p2, po2, g2
                        break
        last_tight = tight_final
    else:
        tight_final = last_tight

    total_weeks = None
    if feasible and season_end is not None:
        total_weeks = round(((season_end - rec_start).days + 1) / 7, 1)

    limiting = _limiting([] if feasible else last_imp, last_tight if feasible else [])
    if feasible:
        pacing = limiting[0] if limiting else "No single division is tight; every target fits with slack."
    else:
        pacing = ("No date window within the search range clears every impossible capacity finding. "
                  + (last_imp[0].message if last_imp else "")).strip()

    cap_summary: Dict[str, Any] = {}
    if final_cfg is not None:
        rep = check_capacity(final_cfg)
        cap_summary = {
            "impossible": len(rep.impossible),
            "tight": len(rep.tight),
            "impossible_messages": [f.message for f in rep.impossible],
            "tight_messages": [f.message for f in rep.tight],
        }
    else:
        cap_summary = {
            "impossible": len(last_imp),
            "tight": len(last_tight),
            "impossible_messages": [f.message for f in last_imp],
            "tight_messages": [f.message for f in last_tight],
        }

    if feasible:
        parts = [
            f"Recommended: Season Start {_fmt(rec_start)}, Practice-Only End {_fmt(rec_po)}, "
            f"Regular Season Start {_fmt(rec_gs)}, minimum achievable Season End {_fmt(season_end)}",
            f" ({total_weeks} weeks).",
        ]
        if mode == "start" and comfortable_end and comfortable_end != season_end:
            parts.append(f" Comfortable end with rainout cushion: {_fmt(comfortable_end)}.")
        elif mode == "end" and comfortable_start and comfortable_start != rec_start:
            parts.append(f" Comfortable start with rainout cushion: {_fmt(comfortable_start)}.")
        summary = "".join(parts)
    else:
        summary = pacing

    return {
        "feasible": bool(feasible),
        "anchor_mode": mode,
        "recommended_season_start": rec_start,
        "recommended_practice_only_end": rec_po,
        "recommended_regular_season_start": rec_gs,
        "recommended_season_end": season_end if feasible else None,
        "comfortable_season_end": comfortable_end,
        "comfortable_season_start": comfortable_start,
        "comfortable_practice_only_end": comfortable_po,
        "comfortable_regular_season_start": comfortable_gs,
        "total_weeks": total_weeks,
        "limiting_divisions": limiting,
        "pacing_constraint": pacing,
        "capacity_summary": cap_summary,
        "summary": summary,
        "candidates_evaluated": evaluated,
        "recommended_config": final_cfg,
    }


def apply_recommended_dates(cfg: SeasonConfig, result: Dict[str, Any], use_comfortable: bool = False) -> SeasonConfig:
    """Return a copy of ``cfg`` with the recommended dates from ``autofit_season_dates`` applied.

    ``use_comfortable=True`` applies the rainout-cushion dates instead of the minimum window.
    """
    if not result.get("feasible"):
        raise ValueError("No feasible recommended dates to apply.")
    orig = {
        "practice_start": cfg.practice_start,
        "practice_only_end": cfg.practice_only_end,
        "games_start": cfg.games_start,
        "season_end": cfg.last_game,
        "last_practice": cfg.last_practice,
    }
    start = result["recommended_season_start"]
    po = result["recommended_practice_only_end"]
    gs = result["recommended_regular_season_start"]
    end = result["recommended_season_end"]
    if use_comfortable:
        start = result.get("comfortable_season_start") or start
        po = result.get("comfortable_practice_only_end") or po
        gs = result.get("comfortable_regular_season_start") or gs
        end = result.get("comfortable_season_end") or end
    return _candidate(cfg, start, po, gs, end, orig)
