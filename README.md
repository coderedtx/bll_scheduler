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
