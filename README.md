# Bellaire Little League Scheduler — Codex handoff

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
