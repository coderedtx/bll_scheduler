# Bellaire Little League Scheduler — Codex handoff

> **Architectural decision — December 27, 2026:** This repository is the unified BLL scheduling project (ChatGPT Codex package as the base, plus the unique Grok project assets). The goal is a **generic, configuration-driven Little League scheduling tool** that can solve **any** Little League season — Fall, Spring, or custom — within parameters the solver can handle. The Fall 2026 workbook in `inputs/` is the **first validation benchmark fixture**, not a template for hard-coded assumptions. See `DECISION_LOG.md`.

Recovered baseline as of November 29, 2026. Open this directory as a local Codex project and select the strongest available model (GPT-6.2 Astra if offered). Start with START_IN_CODEX.md. No production edits were made in this handoff.

## Contents and authority
- AGENTS.md: standing development instructions.
- MASTER_RULES.md and docs/*RevA.docx: September 4 rules (Word original controls).
- docs/*Summary.md: September 1 history and complete embedded historical code.
- bellaire_scheduler_app_CP_SAT_v2_REVISED2.py: unchanged latest recovered standalone candidate.
- inputs/: original Fall 2026 Excel workbook, unchanged.
- archive/: earlier sources including v3 diagnostic branch and superseded rules.
- historical_outputs/: earlier CSV, not a validated golden schedule.
- RECOVERY_REPORT.md and SHA256SUMS.txt: provenance and integrity checks.

## Local setup (after initial audit)
Use a compatible Python version; start with Python 3.11 or 3.12, verify dependencies and record exact versions. From this folder in Terminal:
```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m py_compile bellaire_scheduler_app_CP_SAT_v2_REVISED2.py
python -m streamlit run bellaire_scheduler_app_CP_SAT_v2_REVISED2.py
```
Upload the workbook in inputs through Season Setup. Record machine, Python, OR-Tools version, elapsed time, per-stage status, objective and bounds. The recovered requirements are not a reproducible lockfile. No completed runtime solve is certified by this handoff.

## Unified repository layout (merged December 27, 2026)
- Everything from the ChatGPT Codex package, unchanged (verify against `SHA256SUMS.txt`; the manifest predates the merge and does not list the added files, and `README.md`/`DECISION_LOG.md` were extended afterwards).
- `assets/bellaire_logo.png`, `assets/ui_mockups/` — logo and 8 rendered UI screens from the Grok project.
- `docs/ui_and_context/` — Grok-project status/design decisions, unresolved issues tracker, VS Code run guide, project instructions and memory.
- `inputs/csv_exports/` — CSV exports of the Fall 2026 configuration sheets (reference copies; the workbook remains the input).
- `archive/grok_bellaire_scheduler_app.py` — the Grok project's 3,723-line app, kept for provenance.

## Modular Generic Engine & Streamlit App (December 27, 2026)

The scheduler is now packaged as a decoupled, zero-hardcoding Python engine (`bll_scheduler/`) paired with a Streamlit dashboard (`app.py`).

### Package layout
- `bll_scheduler/config.py` — `SeasonConfig`, `DivisionConfig`, `BlackoutRule`, `FlexRuleConfig`, Excel workbook loader/exporter, and built-in presets (`fall2026`, `sept11`, `spring_sample`).
- `bll_scheduler/solver.py` — Generic 4-stage CP-SAT scheduling engine (games, exact `O(N^2 * D)` third-meeting sequencing, `O(N * S)` practices + soft last-event-is-game, orientation/fairness + ordered flex rules).
- `bll_scheduler/rainouts.py` — Minimal-disruption rainout rescheduler (`reoptimize_minimal_disruption` + `find_surgical_makeups`): locks all completed events `<= as_of_date` and minimizes affected bystander teams and moved future events, with optional soft/flex fallback.
- `bll_scheduler/validator.py` — Independent rule verifier and rules-compliance report builder.
- `bll_scheduler/exports.py` — CSV and formatted Excel workbook exporters.
- `bll_scheduler/__main__.py` — CLI entrypoint.
- `app.py` — Streamlit dashboard with **Dashboard**, **Season Inputs** (direct UI editing of all season parameters + Excel round-trip export), **Schedule Builder**, and **Rainout Rescheduler** tabs.

### Running the Streamlit Dashboard
```sh
source .venv/bin/activate
streamlit run app.py
```
Upload any season configuration workbook (`.xlsx`) or multi-section CSV (`.csv`), download a blank or archived template, or edit every parameter directly in the **Season Inputs** tab and export the updated workbook.

### Running via CLI
```sh
# From an Excel workbook
python -m bll_scheduler --workbook inputs/Bellaire_Little_League_Season_Configuration_Template.xlsx --out schedule.xlsx

# From a built-in preset (fall2026, sept11, or spring_sample)
python -m bll_scheduler --preset sept11 --out sept11_schedule.xlsx
python -m bll_scheduler --preset spring_sample --out spring_schedule.csv
```

### Running the Test Suite
```sh
python tests/test_generic_engine_and_rainouts.py
python tests/test_third_meeting_sequencing.py
python tests/test_stage3_and_rules.py
python tests/test_sept11_replication.py
```

## Production Sign-In, Shared Seasons & Deployment (December 28, 2026)

The Streamlit app can now be hosted for the 5–8 authorized BLL users.

- `bll_scheduler/auth.py` — email + password allowlist using stdlib PBKDF2-SHA256 (random 16-byte salt, 240,000 iterations, constant-time check). Users are stored in `users.json` inside `BLL_DATA_DIR` (default `./data`, `/data` in production) with atomic writes. The first admin is bootstrapped from `BLL_ADMIN_EMAIL` + `BLL_ADMIN_PASSWORD` when `users.json` does not exist; if neither is set, the app shows a first-run **Create Initial Admin Account** form. `BLL_AUTH_DISABLED=1` turns sign-in off for local development only. The last active admin cannot be deleted, deactivated, or demoted.
- `bll_scheduler/storage.py` — shared saved seasons in `BLL_DATA_DIR/seasons/<season_id>/` (`config.json`, `schedule.csv`, `metadata.json` with `saved_by`, `saved_at`, `note`, version), with a versioned backup under `backups/` on every overwrite, plus an active-season pointer so every user opens the same live schedule.
- `app.py` — Bellaire-branded sign-in card, sidebar signed-in user + **Sign Out**, **Shared Seasons** load/save/make-active controls, and an **Admin** tab (admins only) to add users, reset passwords, activate/deactivate, and remove users.
- Deployment: `Dockerfile` (Python 3.13-slim, non-root, health check on `/_stcore/health`), `.dockerignore`, `render.yaml` (1 GB disk at `/data`), and `docs/DEPLOYMENT_GUIDE.md` (Render/Railway/Fly.io, admin setup, `scheduler.bellairell.org` CNAME, WordPress link/embed).

```sh
# Local development without sign-in
BLL_AUTH_DISABLED=1 streamlit run app.py

# Auth & shared storage tests
python tests/test_auth_and_storage.py
```

## v2 Operational Features (December 28, 2026)

- **Season-Scoped Audit Log (`bll_scheduler/audit.py`, `Audit Log` tab):** Chronological tracking of config edits (exact before/after diffs), workbook uploads, schedule solves, rainout reschedules, shared season saves, guidelines revisions, user changes, and email sends, with CSV export and Admin "Archive & Reset for Next Season" rollover.
- **Free Email Notifications & Copy-Paste RainedOut Blurb (`bll_scheduler/notifications.py`):** Per-season contacts store (`board`, `commissioner`, `coach`, `family`) with CSV import/export, targeted recipient selection from the rainout diff, preview-and-confirm sending via free SMTP or Resend, downloadable `.eml` drafts, and a $0 copy-paste RainedOut SMS blurb.
- **Expanded Schedule Builder Filters + Filtered `.ics` Export (`bll_scheduler/exports.py`):** Filters by Division, Team, Field, Event Type, Day of Week, Week of Season, Date Range, and Quick Presets, plus RFC 5545 `.ics` calendar export (`America/Chicago`) compatible with Google Calendar, Outlook, and Apple iCal.
- **Versioned & Historized Guidelines (`bll_scheduler/guidelines.py`, `Guidelines` tab):** Auto-bootstrapped from `MASTER_RULES.md` (`Fall 2026 RevA`) with Google Drive links, full archived revision history, Admin revision publishing, and automatic `guidelines_version` stamping in `storage.py`.
- **Interactive What-If & Guidelines Assistant (`bll_scheduler/assistant.py`, now embedded as **Ask the Scheduler** inside the `About the Scheduler` tab):** Zero-API-key deterministic mode for Master Guidelines Q&A (explicitly reporting uncovered topics), team/field stats, and read-only field-closure simulations, with optional live LLM mode when `XAI_API_KEY` or `OPENAI_API_KEY` is set.
- **Living Master Context:** `docs/BLL_Scheduling_App_Master_Context.md` (synced to Google Drive under `Bellaire Little League/Scheduling App`).

```sh
# Run v2 feature tests (including 8-tab Streamlit AppTest smoke test)
python tests/test_app_features.py
```

## v3 Additions (2026-12-28)
- **Soft Multi-Team Coach Conflict Minimization:** `CoachAssignment` on `SeasonConfig` (JSON + Excel `Coach Conflicts` sheet round-trip), strictly soft Stage 4 objective term in `bll_scheduler/solver.py`, soft-only reporting in `bll_scheduler/validator.py`, and UI editor in **Season Inputs**.
- **Filtered `.csv` Export:** `build_csv_filename()` in `bll_scheduler/exports.py` and primary **Download Filtered CSV (.csv)** button in **Schedule Builder** matching the exact granularity of `.ics`, alongside **Download Full Season CSV**.
- **Daily Field Sheets Tab:** Dedicated `Daily Field Sheets` tab in `app.py` / `bll_scheduler/ui_tabs.py` with Start/End/Duration/Gap-to-Next (<15 min tight-turnaround highlighting), blank Notes/Umpire column, `.csv` export, and print-ready Bellaire-branded `.html` export (`@media print` page breaks per field).
- **Tests:** `PYTHONPATH=. /workspace/bll-scheduler/.venv/bin/python tests/test_v3_coach_and_daily_sheets.py`

## About the Scheduler Tab (2026-12-28)
- **About the Scheduler:** New tab directly after **Dashboard** (`render_about_tab` in `bll_scheduler/ui_tabs.py`) with Cody's approved overview text, the **Constraints & Rules We Handle** one-line list (Hard Constraints, Soft Preferences, Ordered Flex Rules), and three side-by-side **Quick Links** buttons to the BLL Scheduling Guidelines, Season Configuration Spreadsheet, and Scheduling App Shared Folder on Google Drive.
- **Ask the Scheduler:** A chat window in the left sidebar, below the logo and Active Config. Starter questions appear only when the conversation is empty. Ask rainout/what-if questions in chat or use Schedule Builder → Rainout Rescheduler (`render_assistant_tab`, alias `render_whatif_tab`).
- **Word draft:** `docs/BLL_About_the_Scheduler_Draft.docx` updated with Cody's final text and the constraints list.

## BLL Website JSON Export (2026-12-28)
- **Download BLL Website JSON (.json):** Added in **Schedule Builder** next to the `.ics`, `.csv`, and Excel export buttons. Exports the active filtered view (or the full season when unfiltered) as the exact `bellairell.org/schedule/` WordPress `const data=[...]` JSON array.
- **Schema:** Each record has `type` (`G` or `P`), `division`, `home`, `away`, `team`, `date` (`YYYY-MM-DD`), `time` (e.g. `5:30 PM`), and `venue`. Games set `team` to the home team. Each practicing team gets its own `P` record with blank `home`/`away`, so a shared practice becomes two records. Open Time Slots are omitted. Known BLL divisions use the website names `TX League`, `National League`, `American League`, `Rookie Ball`, and `Tee Ball`.
- **Code:** `build_bll_website_records()`, `export_bll_website_json()`, and `build_json_filename()` in `bll_scheduler/exports.py` (e.g. `BLL_Website_Schedule.json`, `BLL_Website_AL-3_Games.json`).
