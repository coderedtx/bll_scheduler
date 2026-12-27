# Bellaire Little League — standing instructions

Read README.md, MASTER_RULES.md, SOLVER_ARCHITECTURE.md, TEST_REQUIREMENTS.md, DEVELOPMENT_ROADMAP.md and RECOVERY_REPORT.md before changing code. The original September 4 Rev A Word document in docs is authoritative; consult it if the transcription is ambiguous. September 1 history is subordinate to Rev A. The workbook supplies season-specific parameters. Do not hard-code season data or invent missing teams.

- Preserve the recovered baseline and historical files. Work in Git with small reviewable commits; do not overwrite user work. Ask approval before modifying governing rules, making architectural tradeoffs affecting priorities, or deploying.
- Use OR-Tools CP-SAT, not a language model, for mathematical optimization. Preserve lexicographic priorities and equal games/practices. Never reduce game count for practice quality.
- Never silently relax a rule. Only relax the conditional third-meeting rule after proven strict infeasibility at fixed maximum equal game counts; minimize leagues affected then premature meetings. UNKNOWN or timeout is not infeasibility; FEASIBLE is not proof of optimality. Report bounds/status and limitations.
- Keep deterministic input ordering, solver configuration and tie breaking; document reproducibility and test repeated runs. Do not promise determinism or optimality without evidence.
- Independently validate exported schedules, including all hard constraints and permitted exceptions; use a validator that does not simply reuse solver constraints. Preserve completed events during rainout workflows.
- Start with a read-only audit and baseline reproduction plan. Report findings, source locations, tests, risks and proposed changes for approval before editing application code. Keep decision log current after approved work.
- Never publish team/player data or push to a remote repository without approval.
