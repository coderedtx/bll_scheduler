# Validation and acceptance plan (tests to implement; not completed)

Create a rule-by-rule traceability matrix from the entire Rev A reference, with rule ID, hard/conditional/preference/deferred status, implementation location, independent test, evidence and result. Include positive and deliberately invalid examples.

- Inputs: master vs overrides, blanks, rosters, blackout dates, enabled days, fields, permitted event windows, season-specific flags, malformed inputs.
- Physical scheduling: one event per team per day; field/cage overlap and approved exceptions; time limits and all spacing restrictions in Rev A; practice-only period, special sessions.
- Games: equal counts by league; parity feasibility, targets and proven maximums; shared capacity; no game loss for practices; second meeting allowed; premature third+ forbidden for either team unless explicitly authorized and minimized; chronological home/away alternation.
- Practices: equal totals, ordinary two-team/90-minute structure, TX 11th-Wheel one-team exception, at most one per TX team, counts toward parity/streak; maximum three consecutive in-season practices across idle dates, reset on game; no practice after team final game; first-third vs final-two-thirds spacing preference; open slot handling.
- Fairness: report distinct opponents, excess repeat meetings, home/away balance, field and early/late balance, practice gaps and distribution.
- Solver statuses: OPTIMAL, FEASIBLE, INFEASIBLE, UNKNOWN, MODEL_INVALID; no silent relaxations or unsupported optimality claims. Small cases with brute-force known optima; compare repeated identical inputs and objective vectors.
- Regression: original Fall workbook (blank T-Ball ignored); tiny synthetic fixtures, odd/even teams, shared fields, infeasible cases, Spring features only if enabled; completed events locked under all rainout modes; export/report consistency.

Acceptance: independent hard-rule pass, explicit conditional relaxations with proof/status, reproducible evidence for achieved objectives, runtime benchmarks, no unapproved policy changes. Historical CSV is not an oracle.
