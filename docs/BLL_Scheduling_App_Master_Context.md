# Bellaire Little League (BLL) Scheduling App — Master Context

*Living portable project brief for Cody Moore & authorized Bellaire Little League schedulers. Drop this file into any LLM or new session to continue work with full context.*

---

## 1. Project Purpose & Scope

The **Bellaire Little League Scheduling App** is a generic, configuration-driven youth baseball scheduling solver and Streamlit web dashboard built around **Google OR-Tools CP-SAT**. While designed for Bellaire Little League (BLL), the solver core has **zero league- or season-specific hardcoding** and runs any season configured via Excel workbook upload or direct editing in the **Season Inputs** tab.

- **Primary Users:** 5–8 authorized BLL schedulers / board members (email + password allowlist).
- **Google Drive Home:** `Bellaire Little League/Scheduling App`
- **Master Rules Reference (Baseline):** `Fall 2026 RevA` ([Google Doc](https://docs.google.com/document/d/1oJASCRHK2VSZ45MLQIFoaEzb6lsReTHgRvbnKZ16PrE/edit) | [Master .docx](https://drive.google.com/file/d/1GvSQPXxiEumS7IPOZWqfGqf-2tCOH_o5/view))
- **Active Master Scheduling Guidelines:** `RevC (Dec 28, 2026)` is now the active guidelines version (`v003`, label `RevC — Dec 28, 2026`). It keeps every September 4, 2026 Revision A rule and every Revision B refinement, and adds the **Revision C Addendum — Intra-League & Inter-League Game Spacing Matrix**: the minimum start-to-start minutes between consecutive games on the same field and date for every ordered pair of AL, NL, TX, RL, and TB. `Fall 2026 RevA` remains archived as `v001` and `RevB — Dec 28, 2026` as `v002` in Guidelines history. Source: `docs/Master_Scheduling_Rules_RevC_28Dec2026.md`. Drive copy: [Bellaire Little League Master Scheduling Guidelines - RevC (28 Dec 2026)](https://docs.google.com/document/d/1Ul7HzPgLhuduvjEt49SbnqV17cMNz1NtY2QOLtV4SWQ/edit). The RevB Doc ([RevB (28 Dec 2026)](https://docs.google.com/document/d/1L_zvBvEvKQRt-Vk7ef7fDhgQ3QRB8MMAwsKDzW3xJV8/edit)) and the September 4 RevA Google Doc and `.docx` remain the historical archive. On an existing Render `/data` disk that has only `v001`, or `v001` + `v002` RevB, the app appends RevC as the active `v003` on startup, leaves earlier versions untouched, and does not overwrite a disk that already has RevC or a later user-published revision.
- **Same-Field Game Spacing Matrix (RevC, Dec 28, 2026):** Start-to-start minimum minutes, rows = first (earlier) game's league, columns = second (later) game's league:

  | First \\ Second | AL | NL | TX | RL | TB |
  | --- | --- | --- | --- | --- | --- |
  | **AL** | 120 (observed) | 120 | 90 (observed) | 120 | 120 |
  | **NL** | 120 | 120 (observed) | 120 | 120 | 120 |
  | **TX** | 120 (observed) | 90 | 90 (observed) | 90 | 90 |
  | **RL** | 80 | 80 | 80 | 80 (observed) | 80 |
  | **TB** | 75 | 75 | 75 | 75 | 75 (observed) |

  Unmarked cells are derived from the first league's default slot spacing (AL 120, NL 120, TX 90, RL 80, TB 75). TB-MW / TB-TTh normalize to TB.   Observed mixed handoffs: TB (game or practice) -> TX practice on Gee, 75 min; AL practice <-> TX practice on Tiras, 90 min.   Code: `DEFAULT_GAME_SPACING_MINUTES` and `get_min_game_spacing_minutes()` in `config.py`; optional `SeasonConfig.game_spacing_minutes` (defaults to the matrix, round-trips through JSON).   Storage: `storage.py` seeds `<BLL_DATA_DIR>/game_spacing_rules.json` on startup if missing (`ensure_game_spacing_rules`, `load_game_spacing_rules`, `save_game_spacing_rules`) and never overwrites an existing file.   Enforcement: `solver.py` (and rainout re-solves in `rainouts.py`) forbid two games on the same field and date below the matrix minimum; `validator.py` `find_game_spacing_violations()` flags consecutive same-field games below it, reported as "Same-Field Game Spacing (Start-to-Start)" in the Rules Compliance Report.

---

## 2. Repository & Package Architecture

```text
app.py                             # Streamlit dashboard UI (8 tabs + Admin, Bellaire Red #ED2D3A)
bll_scheduler/
  __init__.py                      # Public Python API
  __main__.py                      # CLI: python -m bll_scheduler --workbook ... / --preset ...
  config.py                        # SeasonConfig, DivisionConfig, BlackoutRule, FlexConfig, game spacing matrix, Excel I/O
  solver.py                        # 4-stage generic CP-SAT scheduling engine
  rainouts.py                      # Minimal-disruption CP-SAT rainout rescheduler + surgical makeups
  validator.py                     # Independent hard-rule verifier & Rules Compliance Report
  exports.py                       # CSV, formatted multi-sheet Excel (.xlsx), RFC 5545 Calendar (.ics), Daily Field Sheets, BLL Website JSON
  auth.py                          # Salted PBKDF2-SHA256 allowlist auth & user management
  storage.py                       # Atomic shared season storage + versioned backups + guidelines stamping + game spacing rules (game_spacing_rules.json)
  audit.py                         # Season-scoped Audit Log, config before/after diffs, season rollover
  guidelines.py                    # Versioned & historized Master Guidelines store (seeds v001 RevA + v002 RevB + active v003 RevC)
  notifications.py                 # Free Email (SMTP / Resend / .eml) + Copy-Paste RainedOut SMS blurb
  assistant.py                     # What-If & Guidelines Q&A (Local zero-API-key mode + optional Live LLM)
  ui_tabs.py                       # Streamlit renderers for About the Scheduler (incl. Ask the Scheduler), Guidelines, Daily Field Sheets, Audit Log, Notifications
docs/
  BLL_Scheduling_App_Master_Context.md  # This living master context file (synced to Google Drive)
  BLL_About_the_Scheduler_Draft.docx  # Cody-approved About the Scheduler text + Constraints & Rules We Handle list
  DEPLOYMENT_GUIDE.md              # Render / Railway / Fly.io + scheduler.bellairell.org CNAME guide
tests/
  test_third_meeting_sequencing.py # 6 tests: strict 3rd-meeting sequencing & relaxation
  test_stage3_and_rules.py         # 6 tests: practice packing, streak automaton, blackouts, Fall 2026 E2E
  test_generic_engine_and_rainouts.py # 4 tests: non-BLL league, minimal-disruption rainouts, Fall 2026, Sept 11
  test_sept11_replication.py       # 6 tests: 38-team Sept 11 published schedule benchmark
  test_auth_and_storage.py         # 8 tests: PBKDF2 auth, last-admin protection, shared storage + login gate
  test_app_features.py             # 10 tests: Audit Log, .ics export, Email/RainedOut, Guidelines incl. RevB/RevC seeding/upgrade, Assistant, About-tab UI smoke
  test_game_spacing_revc.py        # 7 tests: spacing matrix completeness & TB normalization, storage seeding, validator spacing checks, RevC seeding/live-disk upgrade, Ask the Scheduler spacing answers
  test_v3_coach_and_daily_sheets.py # 10 tests: soft coach conflicts, filtered CSV, Daily Field Sheets, practice-first rainouts, BLL Website JSON export
```

---

## 3. Governing Scheduling Rules & Ordered Flex Hierarchy

### Hard Rules (Always Enforced)
1. **Zero Field Overlaps:** No two events overlap in physical time on the same field (even across divisions sharing a field).
2. **One Event Per Team Per Day:** No team plays two games or a game + practice on the same date.
3. **Blackouts & Spring Break:** Full, games-only, practices-only, and division-scoped blackouts strictly respected.
4. **Allowed Days & Time Windows:** Divisions only schedule on configured weekdays and valid start times.
5. **Game & Practice Parity:** Exact target game counts and in-season practice counts per team where feasible.
6. **Third-Meeting Sequencing:** No pair of teams meets a 3rd time until every pair in the division has met twice (strict by default; minimizes premature 3rd meetings only if mathematically infeasible).
7. **Home/Away Alternation:** Repeated matchups alternate Home and Away (strict by default).
8. **Consecutive Practice Cap:** No team exceeds `max_consecutive_practices` without a game (exact automaton).
9. **Soft End-of-Season Rule:** Prefer every team’s final event to be a Game (0 teams ending on a practice whenever feasible).

### Ordered Soft/Flex Levers (Strict Primary Always Tried First)
Unlocked in strict priority order **only** if a division cannot reach target parity under strict rules:
1. Overflow Game Fields
2. Practice Window Alignment (e.g., 60-min practice blocks aligned to game slots)
3. Solo Practices for Odd-Team Divisions
4. Overflow Practice Fields
5. Home/Away Alternation Flex

---

## 4. Minimal-Disruption Rainout Rescheduling

Families plan around the published schedule early in the season. `bll_scheduler/rainouts.py` provides:
- **Minimal-Disruption Re-Solve (Recommended):** Locks 100% of completed events on or before `as_of_date` into CP-SAT history, restores full-season game/practice parity for rained-out events, and lexicographically minimizes **(1) total affected teams**, **(2) moved future events**, and **(3) soft fairness imbalances**, returning an exact before/after diff (`moved_events_df`).
- **Prefer Moving Practices over Games (Cody, Dec 28, 2026):** "On rainout rescheduling, the preference is to move and change practices rather than games." The Mode 2 objective weights disruption of bystander teams' **games** at 25,000 and their **practices** at 5,000, then moved **games** at 4,000 and moved **practices** at 600, so a rained-out game is absorbed by moving practices whenever that is feasible. The disruption report adds `games_moved_count` and `practices_moved_count`, and the Rainout Rescheduler shows **Games Moved** and **Practices Moved** beside the existing summary metrics.
- **Surgical Makeup Mode:** Finds legal open slots for displaced events without touching any other team.
- **Targeted Notifications:** Uses the exact rainout diff to select affected coaches/families + board members, draft a clear email (via free SMTP, Resend free tier, or downloadable `.eml`), and generate a **$0 copy-paste RainedOut SMS blurb**.

---

## 5. Streamlit UI Tabs (v3 + About the Scheduler)

1. **Dashboard:** Top action bar with **Run Capacity Check**, **Generate Schedule**, and a **Solve Details** popover (fairness polish time), a plain-English **Capacity & Run Notes** box, the Schedule Run Summary card, a status strip (**Last Solved Schedule** and **Prevailing Official Schedule**), the Configured Divisions Overview (with Scheduled Games and Scheduled In-Season Practices), division parity table, field utilization chart, flex-lever log, and Rules Compliance Report (with active Guidelines version + Drive link).
2. **About the Scheduler:** Cody's approved overview ("What You Can Do Here"), the **Constraints & Rules We Handle** one-line list (Hard Constraints, Soft Preferences, Ordered Flex Rules), three side-by-side **Quick Links** buttons (BLL Scheduling Guidelines, Season Configuration Spreadsheet, Scheduling App Shared Folder on Google Drive), Ask the Scheduler now lives in the left sidebar (see section 14). The former standalone **What-If & Q&A** tab was consolidated into About the Scheduler and later moved to the sidebar.
3. **Season Inputs:** Full direct UI editors for dates, divisions, rosters, blackouts, flex rules, **Fields & Rules — Prefer Solo Practices** (per-field toggle), **Scrimmage & Special Games** (pre-season scrimmages, per-league Special Events, Rice Day), **Date-Window Rules** (optional cadence overrides), and **Multi-Team Coaches (Soft Constraint)** alongside Excel `.xlsx` upload & export (including optional `Coach Conflicts` sheet).
4. **Schedule Explorer:** Filters by Division, Team, Field, Event Type, Day of Week, Week of Season, Date Range, and Quick Presets (`All Events`, `Games Only`, `Practices Only`, `Upcoming 7 Days`), plus **Filtered Calendar Export (`.ics`)** and **Filtered CSV Export (`.csv`)** matching the exact active filter granularity (alongside Full Season CSV and Multi-Sheet Excel). Also includes **Download BLL Website JSON (.json)**, which exports the current filtered view (or the full season when unfiltered) in the exact `bellairell.org/schedule/` WordPress `const data=[...]` format: 8 keys (`type`, `division`, `home`, `away`, `team`, `date`, `time`, `venue`); games as `"G"` with `team` = home; one `"P"` record per practicing team with blank home/away (shared practices emit two records); Open Time Slots excluded; standard website division names (`TX League`, `National League`, `American League`, `Rookie Ball`, `Tee Ball`); times like `5:30 PM`; sorted by date, time, venue, division, team. Implemented by `build_bll_website_records()` / `export_bll_website_json()` with filter-aware `build_json_filename()` (e.g. `BLL_Website_Schedule.json`, `BLL_Website_AL-3_Games.json`).
5. **Daily Field Sheets:** Dedicated umpire, field-crew, and park-coordinator view filtered by single date or date range, field(s), and event type, showing chronological Start/End times, Duration, Gap to Next (highlighting tight turnarounds < 15 min), and a blank Notes/Umpire column, with `.csv` and Bellaire-branded print-ready `.html` (`@media print` page breaks per field) downloads.
6. **Rainout Rescheduler:** Minimal-Disruption Re-Solve (prefers moving practices over games; shows Games Moved vs Practices Moved), Surgical Makeup picker, Season Contacts manager (CSV import/export), Preview-and-Confirm Free Email sender, `.eml` download, and Copy-Paste RainedOut blurb.
7. **Guidelines:** Active Master Guidelines viewer, Google Drive links, full archived version history selector, and Admin revision publisher.
8. **Audit Log:** Season-scoped chronological audit trail with user/action filters, a matching compact table of before/after changes, Central Time (CT) timestamps, CSV export, and Admin "Archive & Reset for Next Season" rollover.
9. **Admin (Admins Only):** Manage the 5–8 authorized BLL users (add, reset password, activate/deactivate, remove; last active admin protected).

- **Multi-Team Coach Conflicts (Soft, Relaxable):** Coaches assigned to 2+ teams (including across divisions) via `SeasonConfig.coach_assignments` are minimized as a strictly soft objective in Stage 4 (`solver.py`). It never causes infeasibility; any unavoidable overlap is reported as a soft warning in `validator.py` and `build_rules_report()`.
- **Prefer Solo Practices (per-field soft preference, Dec 28, 2026):** `SeasonConfig.field_rules` holds one `FieldRule` per physical field with a generic `prefer_solo_practices: bool = False` flag. On any field with it on, the solver may place 1-team practices even when the division otherwise requires paired practices, and Stage 4 softly penalizes shared (2-team) practice slots on that field (weight 8, below the overflow-practice penalty of 10). Shared practices there remain allowed whenever capacity requires them, so it can never cause infeasibility. Rainout re-solves apply the same permission plus a small tie-breaker (weight 2). Round-trips through JSON (`field_rules`) and the Excel `Fields & Rules` sheet (`Field`, `Prefer Solo Practices`, `Notes`); older JSON/workbooks without it default every field to No. The BLL template's `Fields & Rules` tab now has a **FIELD SETTINGS** table listing Tiras, Weston, Kindle, Fox, Gee, and Bayland (No) plus **Bayland 1** and **Bayland 2** (Yes). Bayland 1/2 are registered fields only; Fall 2026 divisions still practice on the original `Bayland`, so Fall schedules are unchanged until a league's Practice Fields are pointed at Bayland 1/2. Editable in **Season Inputs → 6. Fields & Rules — Prefer Solo Practices**, and listed under Soft Preferences on **About the Scheduler**.
- **Scrimmage & Special Games (Dec 28, 2026):** The template tab `Scrimmage & Special Games` (legacy name `Scrimmages & Special` still loads cleanly) now actively drives the scheduler with three optional sections, editable in both Excel and **Season Inputs → 7. Scrimmage & Special Games**:
  - **Pre-Season Scrimmages (`ScrimmageRule`):** Per-league count (0–3) plus explicit `Window Start` and `Window End` dates. Active only when count > 0 and both window dates are set (preserving backward compatibility with older workbooks). Scheduled via a soft CP-SAT pass on each league's normal game fields/slots, labeled `Type = Scrimmage`, `Counts Toward Standings = No`, excluded from official standing game totals, opponent coverage, and standings, while respecting blackouts, field conflicts, 1 event/team/day, and the 5×5 game spacing matrix. Any shortfalls are reported without causing infeasibility.
  - **Special Events (`SpecialEventRule`):** One row per league per event with free-text `Event Name`, `League`, `Start Date`, `End Date`, `Event Type` (`Game`, `Exhibition`, or `No Other Events`), and `Counts Toward Standings` (`Yes`/`No`). `Game + Yes` tags regular-season games in the window with the event name and counts them normally; `Game + No` schedules non-standing special games in the window (blocking regular events on those dates) excluded from official totals; `Exhibition` schedules non-standing exhibition games (`Type = Exhibition`); `No Other Events` blocks regular games and practices for that league in the window.
  - **Rice Day (`RiceDayConfig`):** `Enable Rice Day?` (`Yes`/`No`, default `No` in the master template), `Start Date`, `End Date`, `No Games at Other Fields` (`Yes`/`No`), `Start Time of First Game` (default `10:00am`, fixing the legacy bogus datetime), and `Minutes Between Games` (default 60). When enabled and in-season, schedules non-standing AL `Exhibition` games at `Rice University` and (when `No Games at Other Fields = Yes`) blocks all other leagues' games during the date range.
- **Optional Date-Window Rules (Dec 28, 2026):** `SeasonConfig.date_window_rules` (`DateWindowRule`) lets any league override `Allowed Game Days`, `Max Games / Week`, and `Max Practices / Week` for a specific `[Window Start, Window End]` date range while using normal defaults everywhere else. Lives at the bottom of **Season Overview Master** in the BLL template (left blank by default), on a dedicated `Date-Window Rules` sheet in structured workbook exports, and in **Season Inputs → 8. Date-Window Rules**. Enforced as hard constraints in Stages 1–4 and verified in `validator.py` and the Rules Compliance Report.
- **Exports & Schedule Display for Non-Standing / Special Events (Dec 28, 2026):** Schedule DataFrame and CSV include `Event` and `Counts Toward Standings` columns; `.ics` calendar exports include `Scrimmage` and `Exhibition` events with Event name and `Non-Standing` notation in summary/description; BLL Website JSON includes `Scrimmage` (`type: "S"`, `standings: "No"`), `Exhibition` (`type: "E"`, `event`, `standings: "No"`), and tagged Special Event games while keeping standard standing games and practices on the exact 8-key schema.

---

## 6. Verified Benchmarks

- **Generic Non-BLL Spring League (12 teams):** Solved in ~6s, 0 hard failures.
- **Minimal-Disruption Rainout Test (3 mid-season games rained out):** OPTIMAL in ~0.3s, 55/55 completed events locked, 18/18 future events unchanged, 0 bystander teams affected.
- **Fall 2026 Template Workbook (31 teams):** Solved cleanly, 0 hard failures, 0 teams ending on a practice.
- **Fall 2026 Sept 11 Published Benchmark (38 teams, 6 divisions):** 100% match on published game/practice counts, strict 3rd-meeting sequencing and H/A alternation, 0 hard failures.

---

## 7. Quick Start & Environment Variables

```sh
# Local dev without login gate
BLL_AUTH_DISABLED=1 streamlit run app.py

# Optional production environment variables
# BLL_DATA_DIR=/data
# BLL_SOLVER_WORKERS=1          # Optional override for solver and rainout worker count
# BLL_SESSION_SECRET=<random>   # Optional signing secret; otherwise stored in BLL_DATA_DIR/.session_secret
# BLL_ADMIN_EMAIL=you@bellairell.org
# BLL_ADMIN_PASSWORD=<strong-password>
# BLL_SMTP_HOST=smtp.gmail.com  BLL_SMTP_PORT=587  BLL_SMTP_USER=...  BLL_SMTP_PASSWORD=...
# RESEND_API_KEY=...            # Alternative free-tier email provider
# XAI_API_KEY=...               # Optional: enables live Grok LLM in Ask the Scheduler (left sidebar)
```

## 8. Pre-Solve Capacity Check (Dec 29, 2026)

`bll_scheduler/capacity.py` adds `check_capacity(cfg) -> CapacityReport`, a counting-only pre-check (no CP-SAT, well under a second) that is the **first thing the model checks and reports**. It reuses the solver's slot builders and the config's date-blocking rules, so its counts match what the solver sees.

- **Team-days:** per league, each team's open event days (allowed days, blackouts, Spring Break, practice-only nights, No Other Events, Date-Window allowed game days, plus scrimmage and non-standing special-event dates) versus required events (official games, non-standing special games, scrimmages, in-season practice target), with one event per team per day. A weekly DP also applies Date-Window max games/practices per week and reports the most in-season practices a team can fit after its games.
- **Game slots:** per shared game-field group, compatible slots (physical overlap plus the same-field spacing matrix) versus games needed, including scrimmages and non-standing special games. Overflow game fields are noted when they would cover a shortfall.
- **Window crunches:** scrimmage and non-standing special-event windows, grouped when leagues share a field on overlapping dates, versus slots inside the window.
- **Practice slots:** per shared practice-field group, in-season non-overlapping practice slots × 2 teams, minus slots displaced by games on those fields. Prefer Solo Practices is noted as lowering throughput but is never treated as a hard limit.
- **Severity:** Impossible (needs > available), Tight (needs ≥ 85% of available), OK. Each finding is one plain-English sentence with the numbers and a suggested fix.
- **Future hooks:** `extra_game_fields_by_league` counts a league's secondary game fields in its field group, and `field_minimums` (`FieldMinimum`) checks a "minimum games per team at field X" requirement. Neither is used by default.
- **Where it shows:** `generate_schedule()` runs it first and stores it on `SolveResult.capacity_report` (and `schedule_df.attrs["capacity_report"]`) without blocking the solve. The sidebar **Solve Schedule** section shows the Capacity Check panel before **Generate Schedule**. **Dashboard** and **Season Inputs** have a **Run Capacity Check** button. The Rules Compliance Report (Dashboard and Excel export) starts with the Capacity Check rows. **About the Scheduler** describes it.
- The check compares targets with raw capacity. It does not model the order in which the solver places games, practices, and scrimmages, so a window that is OK on raw slots can still end short when earlier stages fill it first.


---

## 9. Soft and Flex Rules Tab & v3 Solver Rules (Dec 29, 2026)

- **Workbook:** optional sheet named exactly `Soft and Flex Rules`, present in `inputs/Bellaire_Little_League_Season_Configuration_Template.xlsx` (blank input cells) and `inputs/Bellaire_Little_League_Spring_2027_Configuration.xlsx` (filled with Cody's Dec 29 v3 decisions). One rule per row, 15 columns: `Rule | League (or All) | Field (if any) | Setting / Min | Target | Max | Mode / Toggle | Allowed Nights | Nights per Week (N) | Counts | Priority | Bend Order | Notes / Plain-English description | Window Start | Window End`. Dropdowns for Mode / Toggle, Counts (`Games only / All activities / Practices only`), and Priority (`Must / Strongly prefer / Nice to have`). Older 12- or 13-column sheets still parse cleanly by header name. A league-specific row overrides an `All` row.
- **Code:** `bll_scheduler/soft_flex.py`, stored in `SeasonConfig.soft_flex_rules`; round-trips through JSON and the structured workbook export. Editable in **Season Inputs -> 9. Soft and Flex Rules**; described under **About the Scheduler -> Soft and Flex Rules Tab (Optional)**.
- **Backward compatibility:** a missing tab, or rows with blank input cells, keeps the exact previous behavior (Fall 2026 template and Sept 11 published benchmarks stay 100% unchanged; 105/105 tests green).
- **Enforced in v3:**
  - **Game & practice targets** (`Target` enforced; `Min`/`Max` used by capacity check) and **in-season practice priority** (when the tab is active, required in-season practices outrank extra preseason practices in Stage 3a).
  - **Weeknight assignment** (`Fixed one weeknight per team all season` AND `Rotate N of listed nights per team per week`), with `Counts` (`Games only` vs `All activities`) and `league uses all listed nights every week`. Hard when Priority is `Must`, soft penalty otherwise.
  - **Game-field overflow order** (`Weston, Tiras, Bayland 1` for AL; `Gee, Fox, Kindle` for Tee Ball MW & TTh): ordered primary + overflow game fields used only when earlier fields are full that night; wired into the solver (including scrimmages), capacity check (regular slots and scrimmage/special windows), and validator.
  - **Place scrimmages before practices:** when toggled `Yes`, places preseason scrimmages and non-standing special games right after Stage 2 (before Stage 3a practices) and locks their intervals/team-dates in Stages 3-4.
  - **Per-league times, durations, and Override tab dates:** weekday game start times, weekday practice start times (weeknights only, preserving Saturday times), practice/event durations in minutes (`Practices only` or `All activities`), Saturday start times, and per-league key-date overrides read from `Override <League>` tabs.
  - **Saturday field/time arrangement:** toggleable dedicated-field split when two leagues share two fields on Saturdays (`TX, RL` on `Fox, Kindle`), applied to both games and practices (hard when `Must`, soft penalty otherwise).
  - **Minimum games per team at a named field:** enforced after Stage 1 (so home leagues' official game counts cannot be reduced), using ordered fallback tiers: weeknight at the named field -> Saturday at the named field -> overflow fallback field. Accepted as legal game fields by the validator.
  - **Bend order:** exact order for Stage 3a practice flex levers; weighted approximation for Stage 4 soft preferences (solo practices bend first, strict opponent rotation second).
  - **Stage 3a timeout fix:** raised fixed-games time cap to 45s with a clean no-hint 8-worker retry on `UNKNOWN`, plus scoping TX rotation to `Games only` removes practice variables from Stage 3a.
- **Read but not yet enforced:** lowering counts from Target to Min in the solver; scrimmage ranges (counts still come from Scrimmage & Special Games); bye-team practice after last Saturday game; practice-only nights blocking other leagues' games.
- **Spring 2027 v3 verified results (Dec 29, 2026):**
  - **Capacity check:** 0 hard impossible, 0 soft impossible, 7 tight, 18 OK. AL Mon 2/8 scrimmage downgraded from Impossible to Tight (5 games for 6 slots with `Bayland 1` tertiary overflow). Tee Ball Gee is 42/45 Tight with `Fox, Kindle` backup capacity noted.
  - **Full v3 solve:** Primary optima proven in 210.5s, **0 hard failures**, 1 soft warning.
  - **Games vs target:** AL 18/18, NL 12/12, TX 12/12, RL 10/10, TB-MW 8/8, TB-TTh 9/9 (100% of all game targets hit).
  - **In-season practices:** AL 10/10, NL 10-11 (target 14, +6-7 pre), TX 13-15 (target 15, restored from 10 via Games-only cap), RL 4-5 in-season (+4-5 pre = 9-10 total under 2/wk + 1 fixed weeknight cap), TB-MW 6-7 (+3-4 pre), TB-TTh 7 (+5 pre).
  - **Scrimmages:** 100% placed -- AL 5/5 (4 Weston/Tiras + 1 on `Bayland 1`), NL 13/13, TX 13/13.
  - **TX Weston minimum:** 13/13 TX teams play >= 1 game at Weston (12 x 1, 1 x 2 = 7 weeknight games, 0 Tiras fallbacks, 0 games cost to AL/NL).
  - **Rookie fixed weeknight:** 8/8 teams 100% consistent on one weeknight all season (6 Tue, 2 Thu).
  - **TX weekly game nights:** 0 team-weeks > 2 of Mon/Wed/Fri; 7/9 game weeks use all 3 nights (only Spring Break return week and Good Friday blackout week use 2).
  - **TX/RL Saturday split:** 7/10 Saturdays 100% clean (TX on Kindle, RL on Fox); only Sat 2/13 scrimmages, Sat 4/3 Moms Takeover Weekend (6 TX games for 5 Kindle slots), and Sat 5/1 had any overlap.

## 10. Dated Saturday Field Assignments & Spring 2027 v4 (Dec 29, 2026)

- The optional `Window Start` and `Window End` columns (N and O) on **Soft and Flex Rules** give each Saturday field/time arrangement row an inclusive date window. The first league listed uses the first field, and the second league uses the second field. Add one row per window to swap fields during the season. A blank bound means the season start or end. A dated window overrides an undated split for the same two leagues on that date; overlapping dated windows are configuration errors.
- Rows without windows, and older workbooks without these columns, keep the previous behavior: the solver chooses either orientation for each Saturday.
- Dated assignments apply to regular games, practices, scrimmages, and special events. `Must` is hard; `Strongly prefer` remains a soft penalty so a game can spill to the other field when the assigned field is full. The validator reports violations accordingly, and the capacity check reports each window and fixed-day events that exceed the assigned field's capacity. The columns are editable in **Season Inputs -> 9. Soft and Flex Rules**.
- **Spring 2027, approved by Cody per Matt Hudlow:** TX on Fox and RL on Kindle from 2027-01-25 through Sat 2027-03-27; TX on Kindle and RL on Fox from Sat 2027-04-03 through 2027-05-01, including Moms Takeover Weekend. Both rows are **Strongly prefer**. No other targets changed.

**Spring 2027 v4 verified results:**
- Full test suite: 105/105 passed. Capacity check: 0 impossible, 8 tight, 20 OK; the new tight item is TX's 6 Moms weekend games for 5 Kindle slots on 4/3.
- Full solve: 223.6s, 0 hard failures, 2 soft warnings.
- Games: every league hit its target (AL 18, NL 12, TX 12, RL 10, TB-MW 8, TB-TTh 9). All scrimmages placed: AL 5, NL 13, TX 13.
- In-season practices: AL 10, NL 9-10, TX 12-14, RL 4-5, TB-MW 6-7, TB-TTh 7.
- Saturdays: 9/10 exactly as assigned. On 4/3, TX played 5 games on Kindle and 1 on Fox; RL played 4 on Fox. On 2/20, TX also had 1 game at Weston.
- TX Weston: all 13 teams have at least 1 game (10 teams x 1, 3 teams x 2; 8 games). Rookie weeknights: 8/8 consistent.
- Overflow: 50 TX overflow practices (v3: 52); 1 AL scrimmage at Bayland 1; no Tee Ball overflow games.
- Compared with v3, NL in-season practices fell from 10-11 to 9-10 and TX from 13-15 to 12-14; TX Teams 6, 9, and 12 have 12, below the configured minimum of 13.

## 11. Spring 2027 v5: Rookie Saturday games and AL scrimmage on another evening (Dec 30, 2026)

- **Rookie weekday = practice, Saturday = games.** Each Rookie team's fixed weeknight (Tue or Thu) is practices only. Official Rookie games are Saturday only, so all 8 teams can play each other regardless of weeknight. The post-Spring Break Date-Window Rule (2027-03-16 to 2027-05-01) changed Allowed Game Days from `Tue, Thu, Sat` to `Sat`. The early window (2027-02-09 to 2027-03-06) was already Saturday-only. Rookie overview days stay Tue, Thu, Sat so weekday practices remain. Fixed weeknight (Tue/Thu, Strongly prefer) and max 2 activities/week are unchanged. The 10-game target was left as Cody entered it.
- **Open regular Rookie Saturdays, 2027-02-13 through 2027-05-01:** 2/13, 2/20, 3/6, 3/20, 4/10, 4/17, 5/1 (7). Blocked: 2/27 Opening Day, 3/13 spring break, 3/27 Easter, 4/24 Passover. Sat 4/3 is Moms Takeover Weekend and is not a regular standing game day; v5 still placed 4 non-standing Rookie Moms games that day. Seven Saturdays give at most 7 official games per team, so the capacity check reports RL Impossible against the target of 10. Stage 1 still ran and solved 7 equal official games per team.
- **AL 5th scrimmage on another evening before the regular season, not on Bayland.** AL official games start Wed 2/10. Tue 2/9 on Weston/Tiras can share an evening slot with NL scrimmages, so the AL scrimmage window is `2027-02-08` to `2027-02-09` and does not extend past Tue 2/9. The backward window `2027-02-05` to `2027-02-09` was not needed. AL game-field order stays Weston, Tiras, Bayland 1.
- **Scrimmage placement:** `_schedule_non_standing_games` prefers the earliest in-window date on the league's earliest allowed weekday (Mon 2/8 for AL), then later dates in the window, then earlier dates. Weekend scrimmage slots are softly discouraged. The overflow-field penalty rose from 15 to 60 so a primary/secondary field on another open night beats tertiary overflow (Bayland 1) on an earlier night.
- **Spring 2027 v5 verified results:**
  - Full test suite: 107/107 passed.
  - Capacity check: 2 impossible (both RL, 10-game target vs 7 Saturday game days), 0 soft impossible, 6 tight, 19 OK. The old AL single-night Tight flag is gone; the AL/NL scrimmage window is OK on raw slots.
  - Full solve: 181.0s, primary optima proven, 0 hard failures, 3 soft warnings (teams ending the season on a practice; Sat 4/3 RL spill to Kindle; Sat 4/3 TX spill to Fox).
  - Rookie: 0 weekday games. Official Saturday games on 2/13, 2/20, 3/6, 3/20, 4/10, 4/17, 5/1, 4 games each date, 7 official games per team (target remains 10). Plus 4 non-standing Moms games on Sat 4/3. Practices: Tue 24 rows, Thu 24 rows, Sat 8 rows. In-season practices 9 per team (target 10), preseason 5. Weeknight consistency 8/8.
  - AL scrimmages, all on Weston/Tiras, none on Bayland 1, none after Tue 2/9: Mon 2/8 5:30pm Tiras AL Team 1 vs AL Team 10; Mon 2/8 5:30pm Weston AL Team 4 vs AL Team 6; Mon 2/8 7:30pm Tiras AL Team 5 vs AL Team 7; Mon 2/8 7:30pm Weston AL Team 8 vs AL Team 9; Tue 2/9 7:30pm Weston AL Team 2 vs AL Team 3.
  - Games vs target: AL 18, NL 12, TX 12, RL 7 (target 10), TB-MW 8, TB-TTh 9.
  - In-season practices: AL 9-10 (v4 10), NL 10-11 (v4 9-10), TX 11-14 (v4 12-14), RL 9 (v4 4-5), TB-MW 6-7, TB-TTh 7. TX teams below the minimum of 13: Team 3, 6, 7, 10, and 12 at 12; Team 8 at 11.
  - Saturday assignment: 9/10 clean. On 4/3, RL had 1 event at Kindle (expected Fox) and TX had 2 events at Fox (expected Kindle).

## 12. Dashboard Run Summary (Dec 30, 2026)

- `bll_scheduler/narrative.py` provides `build_run_narrative(...)`, which returns a `RunNarrative` with `headline`, `bullets`, `markdown`, and `plain_text`. It works for any season from the schedule, configuration, capacity report, independent verification, and saved run details.
- When a schedule is present, the top of the Dashboard shows a highlighted **Schedule Run Summary** above the capacity check, key metrics, and Rules Compliance Report. It reports hard-rule violations, runtime, game and scrimmage targets, tight capacity, practices and minimums, overflow fields, flexible adjustments, named-field minimums, weeknight consistency, Saturday field splits, and teams ending on a practice.
- The card includes an expander to copy or download the summary as plain text. **About the Scheduler** describes the feature. Tests are in `tests/test_run_narrative.py`.

## 13. Render Memory Limits & Persistent Login (Dec 30, 2026)

- **Solver workers:** The solver and rainout rescheduler use 1 CP-SAT worker when the container memory limit is 1 GiB or less, or when running on Render and the limit cannot be read. Containers with more than 1 GiB and up to 2 GiB use at most 2 workers. Otherwise up to 8 workers are used, depending on CPU count. `BLL_SOLVER_WORKERS` overrides this selection, and explicit stage requests do not exceed the selected cap. Finished solver models are released between stages and garbage-collected.
- **Spring 2027 measurements:** The original default run peaked at 2,408.6 MB RSS in 189.6 s. After the change, 1 worker peaked at 655.2 MB in 446.9 s, and the successful 2-worker run peaked at 1,111.2 MB in 378.3 s; all three had 0 hard-rule violations. These are standalone solver measurements.
- **Hosting:** Render Starter (512 MB) is insufficient for Spring 2027. Render Standard (2 GB) has room for a single solve with the cap; the `render.yaml` Blueprint still specifies Starter, so the service must be upgraded separately.
- **Persistent login:** After a successful sign-in, the browser stores a `bll_session` cookie valid for 14 days. The HMAC-SHA256 signed token contains the user's email, expiration time, and a password fingerprint, never the password. Restoring a session reloads the current active user. Password resets, deactivation, and account removal invalidate saved sessions. **Sign Out** clears the cookie. It uses `Path=/`, `SameSite=Lax`, and `Secure` on HTTPS.
- **Signing secret:** `BLL_SESSION_SECRET` takes precedence. Otherwise a random secret is generated and saved with mode 0600 in `BLL_DATA_DIR/.session_secret`, which persists across Render restarts on the `/data` disk. Tests are in `tests/test_auth_sessions.py`.

## 14. Dashboard Redesign & Ask the Scheduler Sidebar Wiki (Dec 30, 2026)

- **Top margin (all tabs):** Streamlit's default top padding is reduced so the banner starts about 100 px (about 1 inch) from the top of the window on every tab.
- **Logo:** The sidebar and sign-in screens use `assets/bellaire_script_b.png`, the script "B" from the league logo as used on the app icon. It is cropped tight, has a transparent background (no white square), and keeps its natural aspect ratio (about 0.80 wide to tall) instead of the taller, narrower old logo on a white square.
- **Dashboard actions:** **Generate Schedule** moved from the sidebar to the top of the Dashboard, directly right of **Run Capacity Check**. **Solve Details** next to them holds the Fairness Polish Time slider. A bordered **Capacity & Run Notes** box under the buttons gives the plain-English capacity summary and the flagged Impossible/Tight items. After a solve the page reruns so the results show immediately.
- **Status strip:** The "Divisions Configured" KPI row was removed. In its place, **Last Solved Schedule** shows the season, solve or save time (Central), runtime, and hard-rule status (or "Not solved yet"), and **Prevailing Official Schedule** shows the Active saved schedule with its version, who saved it, and when. If that schedule is not the one loaded, a **Load Prevailing Official Schedule** button appears. If the saved note or metadata contains a URL, it is linked as "Open master schedule".
- **Configured Divisions Overview:** Shown before and after a solve. **Scheduled Games** follows Target Games, and **Scheduled In-Season Practices** follows Target In-Season Practices. They show "—" before a solve and the per-team count afterward (a range when teams differ). Columns have compact fixed widths and the table is sized to its content, leaving space on the right.
- **Left sidebar:** Vertical spacing is tightened. **Shared Seasons** is relabeled **Official & Saved Schedules**, with a caption explaining that the Active schedule is the Prevailing Official Schedule. **Ask the Scheduler** is one branded card (red top bar, short subtitle, starter questions "Which fields are tightest?", "Why did practices fall short?", and "What if <field> is closed?"), containing the chat, the read-only **Quick What-If: Field Closure / Rainout Simulator**, and the optional LLM API key setup. It sits below Official & Saved Schedules. The duplicate section was removed from About the Scheduler.
- **Assistant context:** `bll_scheduler/assistant.py` now also receives the Schedule Run Summary, Capacity Check, configured Soft and Flex Rules, and recent Audit Log entries, both for the built-in answers and for the optional live LLM prompt.
- **About the Scheduler:** **Quick Links** is the first row under the tabs. All section headings use the same smaller size in league red (#D4202E). Every bullet list is now a two-column table (Item, Description) that wraps long descriptions.
- **Tests:** `tests/test_dashboard_redesign.py`, plus updated About/Ask assertions in `tests/test_app_features.py` and `tests/test_v3_coach_and_daily_sheets.py`.


## 15. GitHub Actions Cloud Solve Engine (Dec 30, 2026)

- **Why:** A full 53-team Spring solve needs more memory than Render Starter (512 MB). The cloud engine lets the web app stay on Starter: **Generate Schedule** sends the season config to a GitHub Actions Linux runner (4 CPU / 16 GB RAM), waits, and loads the finished schedule back into the Dashboard. Schedulers never see GitHub. Private repos include 2,000 free Actions minutes per month.
- **Workflow:** `.github/workflows/solve_schedule.yml` (`workflow_dispatch` inputs `job_id`, `stage_time_limit_sec` default 120, `polish_time_limit_sec` default 30; run name `bll-solve-<job_id>`). It checks out `main`, reads `jobs/<job_id>/config.json` from the `solve-jobs` branch, installs dependencies with pip caching, runs `python -m bll_scheduler.remote_runner` with `BLL_SOLVER_WORKERS=4`, uploads `result.json`, `schedule.xlsx`, and `schedule.csv` as artifact `bll-solve-<job_id>` (7-day retention), then removes the job config from `solve-jobs`.
- **Runner:** `bll_scheduler/remote_runner.py` loads the lossless `SeasonConfig` JSON, runs the capacity check and `generate_schedule`, and writes `result.json` (status, schedule rows/columns, attrs, stage timings, flex log, capacity report, config snapshot).
- **Client:** `bll_scheduler/remote_solver.py` uses only the Python standard library. Env vars: `BLL_GITHUB_TOKEN`, `BLL_GITHUB_REPO` (owner/repo), `BLL_GITHUB_WORKFLOW` (default `solve_schedule.yml`), `BLL_GITHUB_REF` (default `main`), `BLL_SOLVE_MODE` (`auto` default, `remote`, `local`). It creates the `solve-jobs` branch if missing, uploads the config, dispatches the workflow (requesting the run id), finds and polls the run, and downloads the artifact. The artifact download follows GitHub's redirect to blob storage without forwarding the Authorization header. The result is rebuilt into a `SolveResult` with the schedule DataFrame, attrs, and a `CapacityReport` object.
- **Dashboard:** When the token and repo are set, **Generate Schedule** uses the cloud engine unless **Run locally on web server** is checked in **Solve Details**. A status widget steps through Submitting job, Solving schedule on cloud engine, and Loading results, then the Dashboard reruns. **Solve Details** shows the active engine (Cloud Engine or Local Server) and **Load Recent Cloud Solve** lists the last five cloud runs so a solve can be loaded if the browser was closed mid-solve. Each cloud solve is written to the audit log.
- **Setup:** See section 5 of `docs/DEPLOYMENT_GUIDE.md`. Until `BLL_GITHUB_TOKEN` and `BLL_GITHUB_REPO=coderedtx/bll_scheduler` are set in Render, the app keeps solving locally.
- **Sidebar polish:** The **Official & Saved Schedules** description and the **Ask the Scheduler** subtitle and mode line now use one compact style (0.78rem, line-height 1.35, even spacing). The Solve Details slider label is now **Fairness Tuning Time (sec)** (internal `polish_time_limit_sec` unchanged).
- **Tests:** `tests/test_remote_solver.py`.

### December 30, 2026 — UI Layout Batch, Gemini API Key Support & Login Seal Redesign
- **7-Tab Structure (Reordered & Consolidated):** `Dashboard` → `Season Inputs` → `Schedule Explorer` (now includes **Rainout Rescheduler** as an inner sub-tab alongside **Schedule View & Exports**) → `Daily Field Sheets` → `About the Scheduler` (now includes **Master Scheduling Guidelines (Versioned & Historized)** as an embedded section) → `Audit Log` → `Admin`.
- **Dashboard Top Row & Scrollable Capacity Box:** Moved **Last Solved Schedule** and **Prevailing Official Schedule** (compact fit-to-text cards) onto the same top row to the left of **Run Capacity Check**, **Generate Schedule**, and **Solve Details**, all styled with the signature thicker-left-red rounded outline. Compressed **Capacity & Run Notes** to a compact scrollable box (`max-height: 145px`, right-margin scrollbar showing all flagged items) so **Configured Divisions Overview** stays visible above the fold on `1440x900`.
- **Decluttered Sidebar & Pulled-Up Top Margins:** Pulled top margins up ~3/4 inch on both sidebar and main content across all tabs. Moved **Load Season Config** (Excel uploader & presets) and **Official & Saved Schedules** out of the sidebar onto two side-by-side cards at the top of **Season Inputs**. Removed the sidebar Master Guidelines link; **Ask the Scheduler** now sits directly below the B logo / Active Config divider line.
- **Google Gemini API Key Support (`GEMINI_API_KEY`):** Added stdlib `urllib.request` support for Google Gemini (`gemini-2.5-flash` default, configurable via `BLL_GEMINI_MODEL` / `BLL_LLM_MODEL`) alongside `XAI_API_KEY` and `OPENAI_API_KEY`, plus a session **AI Key Setup (Gemini / Grok / OpenAI)** expander in **Ask the Scheduler**.
- **Login Page Redesign:** Replaced the bare "B" logo on the login screen with the circular **Bellaire Little League (Est. 1953)** seal (`assets/bellaire_seal_logo.png`) in the upper-left corner and pulled the sign-in card higher for balanced framing.
- **GitHub Actions Cloud Solve Workflow File:** Preserved the workflow template at `docs/github_workflow_solve_schedule.yml` (and `/workspace/bll-scheduler/solve_schedule.yml`) so `git push origin main` succeeds without `workflow` OAuth scope while keeping all cloud solver modules (`bll_scheduler/remote_solver.py`, `bll_scheduler/remote_runner.py`) deployed.


### December 30, 2026 — Standardized Dashboard Top Row & Sidebar Spacing
- **Dashboard:** The five top-row tiles run left to right: **Prevailing Official Schedule** → **Last Solved Schedule** → **Run Capacity Check** → **Generate Schedule** → **Solve Details** (renamed from Solve Options). All five have identical dimensions, white backgrounds, thin borders, 8px rounded corners, and a 4px BLL-red (#D4202E) left accent. They are left-aligned with 0.5 cm between tiles. **Generate Schedule** is distinguished by bold red text. Status cards show compact summaries with full details on hover; loading a different official schedule remains a separate action below the row.
- **Sidebar:** Added about 2 cm of breathing room inside **Ask the Scheduler**, moving the account footer (Signed in as, Role, Sign Out) down by the same amount and separating the assistant description from the starter questions.


### December 30, 2026 — Simplified Ask the Scheduler Chat & Taller Capacity Notes
- **Ask the Scheduler:** Remains in the left sidebar below the logo / Active Config divider and above the account footer. It is now a minimal chat window with a single header row containing a small new-chat icon and an optional **AI Key** popover for a session key. The inline Rainout What-If Simulator and large setup expander were removed; users can ask rainout/what-if questions in chat (include the field and date) or use **Schedule Explorer → Rainout Rescheduler**.
- **Conversation:** Three clickable starter questions appear only when the chat is empty and disappear as soon as the first question is sent. The scrollable conversation uses the space gained by lowering the account footer, with a single-line input and send button at the bottom and a small mode caption (**Local mode**, **Gemini**, **Grok**, or **OpenAI**). Clearing the chat restores the starter questions.
- **Dashboard:** **Capacity & Run Notes** is about 2 cm taller (maximum height increased from 145px to 220px). The full **Configured Divisions Overview** table remains visible above the fold at 1440×900.

### December 30, 2026 — Restored Ask the Scheduler Card Formatting
- **Ask the Scheduler:** Uses the minimal Claude-like chat pane from `9881d5a`, with only the outer card background, outline, red top border, and rounded corners from `c95a91a`. The extra sidebar spacing and 220px Capacity & Run Notes box are preserved.

### December 30, 2026 — Ask the Scheduler (ATS) Answers from the Active Schedule First
- **Schedule outcome first:** Both live AI mode (Gemini, Grok, OpenAI) and local deterministic mode answer in two parts: (1) what the current solved schedule actually produced, and (2) what the Season Inputs / Config, Soft & Flex Rules, and Master Scheduling Guidelines say should happen, including differences between the two.
- **Schedule context:** ATS identifies the loaded schedule as the **Active (Prevailing Official) Schedule** or a **Current Working Draft**. If no schedule is loaded, it reads the saved Active schedule from storage without changing the session; if none exists, it says so. Per-division actuals include games per team, pre-season and in-season practices, game and practice field counts, weekday and Saturday activity, scrimmages, special events, hard failures, the Run Summary, and the flex/soft rules that bent.
- **Source citations:** Every answer identifies the sources of each part inline or in a final **Sources** line, such as `Active Schedule (<season_label>)`, `Current Working Draft (<season_label>)`, `Season Inputs / Config`, `Soft & Flex Rules`, `Capacity Check`, `Audit Log`, and `Master Guidelines (RevC)`. If a live model omits its citations, ATS appends them.
- **Verification:** 45/45 targeted tests passed across the Gemini assistant, Dashboard redesign, app features, authentication sessions, and remote solver tests.

### December 30, 2026 — Season Inputs & Schedule Explorer Upgrades (Templates, CSV, Auto-Fit Dates)
- **Official & Saved Schedules moved:** Removed from **Season Inputs** and placed in a bordered card at the top of **Schedule Explorer**, above the **Schedule View & Exports** / **Rainout Rescheduler** sub-tabs. Saving, loading, and **Make Active** work the same. The Dashboard's empty **Prevailing Official Schedule** hint now reads "Set Active in Schedule Explorer".
- **Download Season Configuration Template:** New bordered card directly above **Load Season Config** on **Season Inputs**. Its dropdown offers **Blank Template (.xlsx)**, **Blank Template (.csv)**, and up to the last 6 previous season final templates (for example `Spring 2027 (Final · Dec 30, 2026)`), each archived template downloadable as .xlsx or .csv. **Archive Current Config as Template** adds the loaded configuration manually.
- **Template archive database:** New SQLite table `template_archive` (`id`, `season_label`, `archived_at`, `archived_by`, `is_official`, `config_json`, `xlsx_bytes`, `csv_text`) in `BLL_DATA_DIR/bll_scheduler.db`. Helpers in `bll_scheduler/storage.py`: `archive_season_template`, `list_archived_templates(limit=6)` (newest first, latest version per season label), `get_archived_template`, and `seed_default_archived_templates` (seeds the built-in Fall 2026 and Spring 2027 workbooks on first run while the archive has fewer than 2 entries; paths are passed from `app.py`). Marking a saved schedule **Active** archives its configuration automatically as a final template; saving without activating archives it as a saved template.
- **CSV upload support:** **Load Season Config** accepts `.xlsx` or `.csv` ("Upload Season Config (.xlsx or .csv)"). `bll_scheduler/config.py` adds `export_config_to_csv_bytes`, `build_blank_template_csv_bytes`, `build_blank_template_xlsx_bytes`, and `load_config_from_csv_bytes`. The CSV is one multi-section file with `#SECTION,<sheet>` marker rows mirroring the structured workbook tabs, written with a UTF-8 BOM. The loader tolerates a BOM, Excel trailing commas and blank rows, `M/D/YYYY` dates, and `TRUE`/`FALSE` booleans, and rebuilds an in-memory workbook so CSV loads are as lossless as workbook loads.
- **Auto-Fit Season Dates:** New `bll_scheduler/date_autofit.py` (`autofit_season_dates`, `apply_recommended_dates`) and an **Auto-Fit Season Dates** expander right below **1. League Branding & Season Dates**. Choose **Anchor Start Date (solve for End Date)** or **Anchor End Date (solve for Start Date)**, optionally set practice-only weeks, then click **Calculate Recommended Dates**. It keeps the current practice-only length and the gap before games start, then searches day by day for the shortest window whose Capacity Check has zero impossible findings. It reports Season Start, Practice-Only End, Regular Season Start, the minimum achievable Season End, a comfortable date with a 1–2 week rainout cushion, total weeks, and the pacing constraint. **Apply Recommended Dates** updates the loaded Season Config (optionally using the comfortable dates).
- **Tests:** `tests/test_season_inputs_upgrades.py`.

### December 30, 2026 — Schedule Builder Rename, Interactive Monthly/Weekly Schedule Calendar & Cohesive UI Polish
- **Schedule Builder rename:** Renamed the **Schedule Explorer** tab and all in-app headings, Dashboard empty-state hints ("Set Active in **Schedule Builder**"), About tab descriptions, docstrings, and tests to **Schedule Builder** (tab order preserved: `Dashboard` → `Season Inputs` → `Schedule Builder` → `Daily Field Sheets` → `About the Scheduler` → `Audit Log` → `Admin`). Updated legacy test `test_streamlit_app_renders_daily_field_sheets_and_coach_editor` so it no longer expects a standalone top-level `Guidelines` tab.
- **Interactive Monthly / Weekly Schedule Calendar (`bll_scheduler/calendar_view.py`):** Added a league-agnostic Google Calendar-style **Schedule Calendar** section below the existing `Official & Saved Schedules`, `Schedule View & Exports`, and `Rainout Rescheduler` controls inside **Schedule Builder**. Uses the active/loaded schedule and respects the active Division / Team / Field / Event Type filters. Includes a **Monthly / Weekly** view toggle, clickable `<` and `>` prev/next navigation arrows, a **Season Start** quick-jump button, a clear period header with event count, and color-coded event pills (BLL red for Games, slate/navy for Practices, amber for Scrimmages / Special Events) with expandable `+N more` overflow in Monthly view and 7-day chronological columns in Weekly view.
- **Cohesive Dashboard-matched polish, 3-up 1/3-width cards & soft ATS blush fills:** Carried the Dashboard's clean white rounded cards with 4px BLL-red (`#D4202E`) left accent borders across **Season Inputs**, **Schedule Builder**, **Daily Field Sheets**, **About the Scheduler**, **Audit Log**, and **Admin**. Compressed vertical whitespace across main tabs, arranged the top sections of **Season Inputs** (**Download Season Configuration Template**, **Load Season Config**, **Load Built-in Preset**) and **Schedule Builder** (**Official & Saved Schedules**, **Schedule Status & Load**, **Save Current Schedule**) into matched-height 3-column (1/3-width) side-by-side card rows, and replaced heavy solid-red primary button fills globally with the soft ATS light-red blush fill (`#FFF5F5` / `#F9DFDF` hover, `#E8B8BC` border, 4px `#D4202E` left accent, bold `#B81D29` text).
- **Tests:** `tests/test_schedule_builder_calendar.py` plus full pytest suite passing.

### December 30, 2026 — Login and Sidebar App Icon Update
- **Login:** The new rounded-square BLL baseball app icon (`static/bll-app-icon.png`, also used for browser and Home Screen icons) appears on the left of the sign-in and first-time setup headers. The circular **Bellaire Little League (Est. 1953)** seal (`assets/bellaire_seal_logo.png`) appears on the far right.
- **Logged-in branding:** The shared sidebar on every tab replaces the bare script "B" (`assets/bellaire_script_b.png`) with the same app icon for default league branding. Custom league logos are preserved.
- **Filter chips:** Multiselect chips use the soft ATS colors (background #FFF5F5, text #B81D29, border #E8B8BC), supporting both current Streamlit `[data-tag]` chips and legacy BaseWeb tags.

### December 30, 2026 — Season Inputs Required and Optional Field Colors
- **Season Inputs colors:** Required input fields use a light yellow fill (#FEF9E7), and optional fields use a light green fill (#EAF7EE) with **(optional)** in their labels. A compact legend appears below the Direct Configuration Editor heading. Existing field outlines and card accents are unchanged.
- **Editable tables:** Required table sections (Divisions, Team Rosters, Fields) have light yellow headers; optional table sections have light green headers. Optional columns use display-only **(optional)** labels, leaving underlying column names, saved configurations, and workbook/CSV formats unchanged.
- **Tests:** 21 passed across `tests/test_season_inputs_upgrades.py`, `tests/test_app_features.py`, and `tests/test_dashboard_redesign.py`.

### December 30, 2026 — Holidays & Blackout Dates Tracker, Sidebar Website Headline Font, 1/3-Width Lower Season Inputs, and Dashboard Restoration
- **Sidebar & login headline font:** Matched the `bellairell.org` website headline font (**`Oswald`**, loaded via Google Fonts) on the sidebar league title (`.bll-sidebar-brand-title`) and login card headline, and centered both `Bellaire Little League` and the `Active Config` subtitle directly beneath the centered 80x80 BLL baseball app icon.
- **Holidays & Blackout Dates Tracker (`bll_scheduler/holidays.py`):** Removed the legacy single `Include Spring Break Blackout` checkbox from Season Inputs and replaced it with a league-agnostic, toggleable **Holidays & Blackout Dates Tracker** (`Active`, `Holiday / Event`, `Category`, `Start Date`, `End Date`, `Scope`, `Divisions`) plus a one-click **Suggest Holidays for Season** button covering School Breaks, Jewish Holidays (Passover, Rosh Hashanah, Yom Kippur for 2024–2032), and Civic/Federal holidays without overwriting existing rows. Fully backward-compatible with legacy `blackouts` and `.xlsx`/`.csv` workbooks (exports expanded active dates to `Blackouts` and structured toggleable rows to `Holidays`).
- **Compact 1/3-width lower Season Inputs & Multi-Team Coaches nesting:** Arranged lower Season Inputs sections onto a compact 3-column grid (`3. Team Rosters` 1/3 + `4. Holidays & Blackout Dates` 2/3; `5. Ordered Flex Rules`, `6. Fields & Rules`, `7. Scrimmage & Special Games` 3-up; `8. Date-Window Rules` and `9. Soft and Flex Rules` 1/3-width), and moved **Multi-Team Coaches (optional) (Soft Constraint)** and **Add / Update Multi-Team Coach (optional)** cleanly inside **9. Soft and Flex Rules (optional)**.
- **Dashboard restoration:** Scoped all non-Dashboard compact vertical-spacing, heading, button, and expander CSS rules strictly to `[data-testid="stTabs"] [role="tabpanel"]:not(:first-of-type)` so the **Dashboard** tab is 100% insulated and retains its exact `522a22e` spacing and `220px` **Capacity & Run Notes** height.
- **Tests:** 35 passed across `tests/test_holidays_tracker.py`, `tests/test_season_inputs_upgrades.py`, `tests/test_app_features.py`, `tests/test_dashboard_redesign.py`, and `tests/test_capacity_check.py`.

### December 30, 2026 — Compact Audit Log and Central Time
- **Audit Log:** The main table and **Detailed Change Diffs** share compact 24px rows, content-sized narrow columns, and matching table formatting. The **Detailed Change Diffs** heading matches the **Timestamp (CT)** column header typography.
- **Time zone:** Both tables and the CSV export show **Timestamp (CT)** in America/Chicago, automatically accounting for CST/CDT. Stored audit records remain in UTC. The Dashboard is unchanged.
- **Tests:** 23 passed across `tests/test_app_features.py`, `tests/test_auth_and_storage.py`, and `tests/test_dashboard_redesign.py`.

### December 30, 2026 — Admin League Branding, Central Prevailing Time, Audit Log Layout, and Brand-Color Borders
- **League Branding (Admin):** Brand Color moved off Season Inputs (section renamed **1. Season Name & Dates**) into a new compact **League Branding** card at the top of **Admin**. It holds **League Name**, **Brand Color**, **Slot 1: League Logo** (upload + preview + **Clear League Logo**), **Slot 2: Upper-Left Corner / App Icon (optional)** (upload + preview + **Clear Corner Icon**), **Save Branding**, and **Reset to Default BLL Branding**. Settings persist in a `league_branding` table in `BLL_DATA_DIR/bll_scheduler.db` via `get_league_branding()`, `save_league_branding(...)`, `sync_branding_league_name(...)`, and `reset_league_branding()` in `bll_scheduler/storage.py`.
- **Logo rules:** Before branding is edited, the login page and sidebar keep the built-in calendar app icon and the login page keeps the Bellaire seal. Uploading only a League Logo, changing League Name (Admin, Season Inputs, or workbook upload), or clearing the corner icon sets Slot 2 to none, so no upper-left icon renders on the login page or any tab (never a fallback to the built-in icon). Clearing the League Logo hides the far-right login seal. Reset restores the defaults and the baseline league name.
- **Dynamic names and color:** League Name drives the login headline, sidebar title, and `<league_name> — Scheduling Dashboard` header. Brand Color (default `#D4202E`) drives accent borders, button accents, and fades.
- **Central Prevailing Time:** Shared `format_central_prevailing_time()` in `bll_scheduler/audit.py` formats user-facing timestamps as `2026-12-30 04:15 PM CPT` or `Dec 30, 2026 · 4:15 PM CPT`. Applied to the Audit Log tables and CSV (**Timestamp (CPT)**), Dashboard last solved/official saved times, template archive dates, guidelines versions, cloud solve list, assistant audit answers, saved schedules, and Admin user Created/Last Login. Storage stays ISO UTC.
- **Audit Log layout:** **Download CSV** top edge aligns with the filter input boxes. **Roll Over for Next Season (Admin)** moved from the bottom into a compact card on the upper right, directly under and left-justified with **Filter by Action**; the tables stay full width below it so they remain readable. Audit Log and Admin card titles/subtitles use line-height 1.4 with a 6px gap.
- **Borders and gradients:** Boxes, cards, expanders, and buttons with a thicker brand-color edge now use a thin 1px border of the same brand color on their other sides instead of gray. Left-accented boxes use the subtle ATS fade left to right; the ATS sidebar card keeps its top-to-bottom fade. Dashboard spacing and heights are unchanged.
- **Tests:** `tests/test_league_branding.py`.

### December 30, 2026 — Daily Field Sheets Per-Field Frames with PDF Export, and About Quick Links
- **Daily Field Sheets:** For the selected date (or each date in a date range), every field with events gets its own framed card in the season's configured field order. Each frame uses the Dashboard ribbon styling: an Oswald field title with the formatted date (for example `Saturday, Mar 20, 2027`), a 4px brand-color left edge, a 1px brand-color outline on the other sides, and the subtle left-to-right brand fade. Each frame has a compact **Export <Field> PDF** button and a compact table (26px rows) with **Time**, **Division**, **Type**, **Home Team**, **Away Team**, and **Attending Umpires**. Solo practices show `—` for Away Team. Attending Umpires reads an optional `Umpires` / `Attending Umpires` schedule column for future umpire scheduling; otherwise games, scrimmages, and special events show `TBD` and practices show `—`. Scrimmages and special events are now included, with a **Scrimmages Only** filter. Tight turnarounds appear as a small caption under the field table. A combined **Export All Fields (PDF)** button sits at the top right beside the summary metrics; the existing CSV and HTML downloads remain at the bottom.
- **PDF export (`bll_scheduler/field_sheet_pdf.py`):** ReportLab (added to `requirements.txt`) builds print-ready US Letter pages with the saved League Branding league name and brand-color accent bar, a bold field name and date, a shaded header row, alternating row shading, a wide Attending Umpires column, an umpire check-in/notes line, and a footer with the generation time in Central Prevailing Time (`CPT`). The combined export puts one field/date per page.
- **About the Scheduler:** **Quick Links** now shows only **BLL Scheduling Guidelines** and **Scheduling App Shared Folder**; **Season Configuration Spreadsheet** was removed because that is handled on Schedule Builder. The remaining tiles keep the Dashboard top-ribbon styling.
- **Tests:** `tests/test_daily_field_sheets_pdf.py`.

### December 30, 2026 — Full Audit Log Transparency and Read Only Users
- **Audit Log:** Admin, Scheduler, and Read Only users all see every change made by every user in the season. **Filter by User** and **Filter by Action** start empty (**All users** / **All actions**); an empty filter shows all entries, and clearing a selected filter immediately restores all entries. The compact 24px rows, CPT timestamps, Download CSV alignment, and admin-only **Roll Over for Next Season (Admin)** card are unchanged.
- **Read Only role:** Admins can add users as `scheduler`, `read_only` (displayed as **Read Only**), or `admin`. Read Only users appear in Authorized Users and can be managed through Reset a Password, Activate / Deactivate, and Remove a User. The Admin tab still fits on one 1440×900 screen.
- **Read Only permissions:** `is_read_only()` and `can_edit()` in `bll_scheduler/auth.py` define editing permissions. Read Only users can view the Dashboard, load saved schedules, filter schedules, use Calendar view, view Daily Field Sheets, download schedule/field-sheet/audit exports, read rules and Guidelines, view the full Audit Log, and ask ATS questions. They cannot generate schedules, run capacity checks, edit/upload/save/archive configuration, save or activate schedules, run rainout rescheduling, change contacts, send notifications, or publish Guidelines. Shared-data writes are also rejected server-side. Admin and audit rollover remain admin-only.
- **Tests:** `tests/test_readonly_and_audit.py`; 42 passed across that file and the existing auth, session, app feature, and Dashboard tests.
