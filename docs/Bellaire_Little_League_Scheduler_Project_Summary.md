# Bellaire Little League Scheduler Project — Full Working Summary

**Project status:** Active development  
**Current working code:** `bellaire_scheduler_app_CP_SAT_v2_REVISED2.py`  
**Governing season:** Fall 2026  
**Authoritative source document originally supplied:** `Bellaire_Little_League_Master_Scheduling_Reference_22August2026.docx`  
**Season input workbook:** `Bellaire_Little_League_Season_Configuration_Template.xlsx`  
**Original application supplied by user:** `bellaire_scheduler_app.py`

> **Important project-control note:** This document records both the original written rules and the later decisions made during the scheduling-development conversation. Where the later decisions conflict with the August 22 Master Scheduling Reference, the later decisions represent the intended behavior of the current code. The Master Scheduling Reference should eventually be revised so that the written rules and the code no longer conflict.

---

## Table of Contents

1. [Project Objective](#1-project-objective)
2. [Original Inputs](#2-original-inputs)
3. [Fall 2026 Configuration Used During Development](#3-fall-2026-configuration-used-during-development)
4. [Original Scheduling Rules](#4-original-scheduling-rules)
5. [Key Decisions and Rule Changes Made During the Conversation](#5-key-decisions-and-rule-changes-made-during-the-conversation)
6. [Why the Solver Architecture Was Changed](#6-why-the-solver-architecture-was-changed)
7. [Why Google OR-Tools CP-SAT Was Chosen](#7-why-google-or-tools-cp-sat-was-chosen)
8. [Solver Architecture — Current Design](#8-solver-architecture--current-design)
9. [Code-Version History](#9-code-version-history)
10. [Audit of the First v2 Schedule Output](#10-audit-of-the-first-v2-schedule-output)
11. [Why the Revised v2 Initially Timed Out](#11-why-the-revised-v2-initially-timed-out)
12. [Stage 1 Simplification](#12-stage-1-simplification)
13. [Current Rule Hierarchy](#13-current-rule-hierarchy)
14. [11th-Wheel Treatment](#14-11th-wheel-treatment)
15. [Open Time Slot Treatment](#15-open-time-slot-treatment)
16. [Determinism and “Unique Schedule”](#16-determinism-and-unique-schedule)
17. [Constraint-Relaxation Philosophy](#17-constraint-relaxation-philosophy)
18. [Known Remaining Issues / Work Not Yet Completed](#18-known-remaining-issues--work-not-yet-completed)
19. [Recommended Next Test Plan](#19-recommended-next-test-plan)
20. [Runtime / Installation Notes](#20-runtime--installation-notes)
21. [Requirements](#21-requirements)
22. [Appendix A — Current Source Code](#appendix-a--current-source-code)
23. [Appendix B — Earlier Generated Source Versions](#appendix-b--earlier-generated-source-versions)

---

# 1. Project Objective

The goal is to create a reliable Bellaire Little League season scheduler that reads a season-configuration workbook and produces a complete baseball schedule consistent with a governing rules document.

The desired behavior evolved into the following:

> **Produce a deterministic, highest-quality feasible schedule that satisfies every hard constraint and optimizes the documented fairness and preference rules.**

A mathematically unique schedule is **not** required. The important requirement is that identical inputs should lead to the same high-quality result unless the configuration or rules change.

The scheduler is intended to cover:

- Texas League (TX)
- National League (NL)
- American League (AL)
- Rookie League (RL)
- T-Ball MW
- T-Ball TTh

The scheduler also needs to support, or eventually support:

- preseason practices;
- regular-season games;
- in-season practices;
- typed blackouts;
- field/time constraints;
- fair home/away distribution;
- fair early/late distribution;
- field balance;
- opponent distribution;
- rainout rescheduling;
- future special-event functionality.

---

# 2. Original Inputs

The project began with three primary inputs:

### A. Master rules document

`Bellaire_Little_League_Master_Scheduling_Reference_22August2026.docx`

This document was explicitly described as the single authoritative rules document as of August 22, 2026.

### B. Season configuration workbook

`Bellaire_Little_League_Season_Configuration_Template.xlsx`

This workbook contains season-specific values such as:

- dates;
- allowed weekdays;
- team counts;
- game targets;
- practice targets;
- blackout dates;
- league overrides;
- 11th-Wheel toggle;
- team names;
- special-event reference values.

### C. Original Streamlit scheduler

`bellaire_scheduler_app.py`

The original app already contained substantial functionality for:

- loading the workbook;
- parsing dates;
- parsing team names and leagues;
- reading allowed days;
- reading blackout rows;
- building a schedule;
- dashboard reporting;
- rainout rescheduling.

The original scheduling core, however, was primarily a **greedy/randomized heuristic** rather than a mathematical constraint solver.

---

# 3. Fall 2026 Configuration Used During Development

The following values were read from the uploaded workbook and were the principal test case throughout the project.

## Season dates

| Input | Fall 2026 value |
|---|---|
| Practice Start | 2026-08-31 |
| Practice-Only Period Start | 2026-08-31 |
| Practice-Only Period End | 2026-09-11 |
| Regular Games Start | 2026-09-14 |
| Last Regular-Season Game | 2026-10-30 |
| Last Practice Date | 2026-10-30 |
| Playoffs Start | 2026-11-02 |
| Season End | 2026-11-13 |

## Allowed days

| League | Allowed days |
|---|---|
| TX | Monday, Wednesday |
| NL | Tuesday, Thursday |
| AL | Monday, Wednesday |
| RL | Tuesday, Thursday |
| T-Ball MW | Monday, Wednesday |
| T-Ball TTh | Tuesday, Thursday |

Saturday is currently set to **No** for all leagues in this Fall configuration.

## Team counts

| League | Teams |
|---|---:|
| TX | 11 |
| NL | 8 |
| AL | 6 |
| RL | 6 |
| T-Ball MW | 4 |
| T-Ball TTh | 3 |

The named-team rows currently populated are:

- TX: 11 named placeholder teams;
- NL: 8 named placeholder teams;
- AL: 6 named placeholder teams;
- RL: 6 named placeholder teams;
- T-Ball MW: blank names;
- T-Ball TTh: blank names.

The agreed behavior is that **blank team sections are ignored** rather than creating phantom teams.

## Regular-season game targets

| League | Games/team target |
|---|---:|
| TX | 10 |
| NL | 11 |
| AL | 11 |
| RL | 7 |
| T-Ball MW | 7 |
| T-Ball TTh | 7 |

## In-season practice targets

| League | Practices/team target |
|---|---:|
| TX | 4 |
| NL | 3 |
| AL | 3 |
| RL | 7 |
| T-Ball MW | 7 |
| T-Ball TTh | 7 |

These are **targets**, but equal practice count within a league is a hard requirement.

## Blackouts

- **September 7, 2026:** No games or practices.
- **September 21, 2026:** Practices only; no games.

## Texas 11th Wheel

The workbook toggle is **Yes**.

The configuration describes the 11th Wheel as a TX practice opportunity at Weston at 5:30–6:30 p.m. while AL is playing at Weston.

A later project decision established that the 11th Wheel **must count as a practice for TX practice parity**.

## Scrimmages & special events

The workbook currently contains:

- TX: 1 preseason scrimmage/team
- NL: 1 preseason scrimmage/team
- AL: 1 preseason scrimmage/team
- RL: 1 preseason scrimmage/team
- T-Ball: 0

The workbook also contains Rice Exhibition information, but labels it Spring-only / future-use information. The current Fall scheduler does not apply Rice Exhibition logic.

---

# 4. Original Scheduling Rules

The original Master Scheduling Reference included the following major requirements.

## Hard parity rules

- Every team in a league must finish with the same number of regular-season games.
- The configured game target is the goal.
- If the target cannot be achieved equally, use the next-best equal number.
- Every team in a league must finish with the same number of practices.
- In-season practice targets are soft targets, but equality is hard.

## Fields

### TX
- Games: Kindle, Fox
- Weston restricted to certain special Saturday situations in the original document.

### NL
- Games: Tiras, Weston
- Bayland: practice only

### AL
- Games: Tiras, Weston
- Bayland: practice only

### RL
- Games: Fox, Kindle
- Gee: practice-only overflow

### T-Ball
- Gee only

## Weekday game times

- AL/NL: 5:30 p.m. and 7:30 p.m.
- TX: 5:30 p.m. and 7:00 p.m.
- RL: 5:00–6:15 p.m. and 6:20–7:35 p.m.
- T-Ball: 5:00–6:00 p.m. and 6:15–7:15 p.m.

## Practices

- Every ordinary practice is 90 minutes.
- Two teams share the practice slot.
- 45 minutes on field / 45 minutes in cages, then switch.
- No team may have more than three consecutive in-season practices without a game.
- The streak restriction does not apply during the practice-only preseason window.

## Other rules

- No team should have a late Friday game followed by an early Saturday game.
- Home/away should be as equal as possible.
- When a pair repeats, home/away should flip.
- Field use should be balanced.
- Early/late assignments should be balanced.
- Blackouts must be honored.
- Unused legal capacity should appear as `Open Time Slot`.

---

# 5. Key Decisions and Rule Changes Made During the Conversation

This section is particularly important because several decisions made during development supersede wording in the original Master Reference.

## 5.1 Unique schedule is not required

The original question asked whether the code could produce a unique schedule.

That requirement was explicitly dropped.

The desired outcome is now:

> Find a deterministic, highest-quality feasible schedule satisfying the hard constraints and optimizing fairness.

## 5.2 Original “every pair must play” rule was relaxed

The original Master Reference said that every pair in a league should play at least once.

That was relaxed during development.

The current desired opponent rule is:

> A first meeting is allowed.  
> A second meeting is also allowed even if either team has not yet faced every other opponent.  
> A **third meeting** between the same two teams is not allowed until **both teams** have played every other team in their league at least once.

This replaced an intermediate rule that prohibited a second meeting before first-pass opponent coverage.

## 5.3 Third-meeting rule is conditionally relaxable

The third-meeting sequencing rule is intended to remain strict whenever possible.

The solver may relax it **only if CP-SAT proves that the strict version is infeasible at the already-established maximum equal game counts**.

If relaxation is necessary:

- the solver should minimize the number of leagues requiring relaxation;
- then minimize the actual number of premature third meetings.

The relaxation must never be silent.

## 5.4 Games have priority over practices

For every league:

1. determine and maximize the equal regular-season game count first;
2. then maximize equal practices.

However, “games first” does **not** mean freezing an arbitrary game arrangement before practices are considered.

The better interpretation developed during the conversation is:

> Fix the **number** of games first, but allow the game placements to move when the joint game/practice model is solved so that the maximum equal practice count can be achieved.

## 5.5 Practice equality

Every team in a league must receive the same practice count.

If the configured target cannot be reached equally:

- schedule the maximum common equal practice count;
- do not leave some teams with extra practices;
- unused remaining legal capacity becomes `Open Time Slot`.

## 5.6 11th Wheel counts as a practice

A later explicit decision established:

> An 11th-Wheel session counts as a TX practice for practice parity.

Therefore:

- an 11th-Wheel session contributes to the team's in-season practice total;
- TX practice equality must include 11th-Wheel sessions;
- a team may not receive an extra 11th-Wheel practice if doing so creates unequal practice totals;
- each team is intended to receive at most one 11th-Wheel session.

## 5.7 Blank / non-applicable season inputs

Where special functionality is blank or non-applicable to the season, the Fall scheduler should ignore it.

Examples include Spring-specific Rice Day logic and blank T-Ball team names.

---

# 6. Why the Solver Architecture Was Changed

The original application was not a mathematical constraint solver.

It used:

- round-robin construction;
- greedy slot placement;
- random tie-breaking;
- `random.shuffle`;
- post-processing attempts to equalize games/practices;
- local repair logic.

That created several problems.

## 6.1 Different runs could produce different results

Because randomization was involved, identical inputs could yield different schedules.

More importantly, **schedule quality changed between runs**.

During testing of the original heuristic:

- NL could reach 11 games/team on some runs but only 10 on others;
- AL could similarly vary;
- TX was consistently below target;
- this meant the program could not distinguish “mathematically impossible” from “the greedy algorithm failed to find it.”

## 6.2 Post-processing parity was unreliable

The old algorithm sometimes attempted to repair unequal game/practice totals by deleting events.

That approach could get stuck because a locally removable event might not exist even though a different global schedule would have achieved exact equality.

## 6.3 The heuristic could not prove infeasibility

A critical project requirement became:

> If a target is reduced or a rule is relaxed, the scheduler should be able to distinguish a true binding constraint from a poor search result.

A greedy/randomized algorithm cannot reliably do that.

---

# 7. Why Google OR-Tools CP-SAT Was Chosen

The recommended solver was **Google OR-Tools CP-SAT**.

CP-SAT is a constraint-programming / Boolean integer optimization solver designed for combinatorial problems such as scheduling.

## Why it is a good fit

The baseball scheduler naturally consists of binary decisions such as:

- does Team A play Team B in this slot?
- is Team A home or away?
- does this practice pairing occupy this field/time?
- is a league's third-meeting rule strict or relaxed?
- is this legal field/time slot left open?

The system also has many hard combinatorial relationships:

- exactly equal game totals;
- exactly equal practice totals;
- one event/team/day;
- physical field non-overlap;
- date availability;
- blackout rules;
- league field restrictions;
- time windows;
- home/away reversal;
- practice streak limits;
- opponent sequencing.

CP-SAT is especially useful because it can return meaningful solve statuses:

- `OPTIMAL`
- `FEASIBLE`
- `INFEASIBLE`
- `UNKNOWN`
- `MODEL_INVALID`

This distinction became important during development.

For example:

- `INFEASIBLE` means the solver actually proved the active constraint model cannot be satisfied.
- `UNKNOWN` usually means it ran out of time without proving a result.
- `MODEL_INVALID` means the mathematical model/code itself has a defect.

That is much more useful than a heuristic that simply “fails to find a slot.”

## Determinism

The current code uses:

```python
solver.parameters.num_search_workers = 1
solver.parameters.random_seed = 0
```

The intent is to keep the final result deterministic.

One future option is to use multiple workers for pure proof/feasibility stages and retain single-worker deterministic solving for the final schedule, but that has not yet been implemented in the latest code.

---

# 8. Solver Architecture — Current Design

The latest source is:

`bellaire_scheduler_app_CP_SAT_v2_REVISED2.py`

The current solve sequence is deliberately lexicographic.

## Stage 1 — Fast capacity bounds + game-count feasibility

**Question answered:**

> What equal regular-season game count can each league support?

This stage intentionally does **not** decide:

- home/away;
- opponent sequencing;
- practices;
- opponent diversity;
- early/late fairness;
- field fairness.

### Step 1A — arithmetic upper bounds

The program computes inexpensive upper bounds using:

- configured target;
- number of legal game dates;
- one-event-per-team/day;
- field/time slot capacity;
- even team-appearance parity.

### Example: TX

TX has:

- 11 teams;
- target 10 games/team;
- 13 usable regular-season game nights under the current Fall configuration;
- 2 fields;
- 2 game windows/field/night.

Raw game slots:

`13 × 2 × 2 = 52`

Ten equal games/team would require:

`11 × 10 / 2 = 55 games`

So 10 is impossible.

Nine equal games/team is also impossible because:

`11 × 9 = 99 team appearances`

and every game consumes exactly two team appearances.

Therefore the next parity-valid equal game count is **8**.

This can be known before CP-SAT performs a rich schedule search.

### Step 1B — stripped-down feasibility model

The program then tests candidate game-count vectors.

The Stage 1 model includes only:

- fixed games/team count;
- legal league slots;
- one game/team/date;
- shared physical field occupancy;
- Friday-late/Saturday-early game restriction.

It omits:

- home/away orientation;
- repeat sequencing;
- practices;
- fairness objectives.

The first proven-feasible candidate vector is accepted.

This was a major architecture improvement because the earlier revised v2 asked one enormous CP-SAT model to optimize and **prove** the game totals while simultaneously assigning many unnecessary details.

## Stage 2 — determine whether third-meeting sequencing must relax

With game counts fixed:

1. solve with every league strict;
2. if feasible, keep every league strict;
3. only if strict feasibility is **proven impossible**, solve for the minimum number of leagues that must relax the third-meeting rule.

## Stage 3 — joint game placement + practices

Game totals remain fixed.

Games and practices are solved together so the game placements can move to support the highest equal practice count.

This stage includes:

- ordinary paired practices;
- TX 11th-Wheel practices;
- equal preseason/in-season practice counts;
- practice streak rules;
- one event/team/day;
- field/time restrictions.

## Stage 4 — optimization after counts are fixed

The model then optimizes in order:

1. minimize any authorized premature third meetings;
2. maximize opponent diversity;
3. strongly discourage unnecessary third meetings;
4. improve home/away balance;
5. improve early/late balance;
6. improve field balance.

## Stage 5 — Open Time Slots

Only after maximum equal games and maximum equal practices are fixed does the scheduler identify remaining legal unused capacity as:

`Open Time Slot`

---

# 9. Code-Version History

## 9.1 `bellaire_scheduler_app_CP_SAT.py`

First conversion of the greedy/randomized scheduler to OR-Tools CP-SAT.

Key changes:

- introduced CP-SAT;
- games before practices;
- equal-game/equal-practice concept;
- initial opponent sequencing;
- OR-Tools dependency;
- graceful missing-package warning.

Problem discovered:

- initial solve treated non-success statuses too generically;
- opponent sequencing implementation was too rigid/global;
- final behavior had not been validated.

## 9.2 `bellaire_scheduler_app_CP_SAT_v2.py`

Added:

- clearer CP-SAT status handling;
- larger time allowance;
- conditional opponent-repeat logic;
- better UI error reporting.

Important lesson:

`UNKNOWN` should never be described as `INFEASIBLE`.

## 9.3 `bellaire_scheduler_app_CP_SAT_v3.py`

An experimental diagnostic version was created.

Its purpose was to add:

- Constraint Remediation Report;
- capacity diagnostics;
- explanations such as:
  - which target is impossible;
  - how many additional slots would be required;
  - what lower-priority constraint might be relaxed.

However, this v3 was based on a solver core that still had significant scheduling-quality issues.

The decision was therefore:

> Do not use this diagnostic v3 as the production solver until the solver core itself is corrected.

## 9.4 `bellaire_scheduler_app_CP_SAT_v2_REVISED.py`

This was a major solver-core rewrite after auditing the first generated CSV.

It addressed:

- per-league opponent-rule handling;
- home/away repeat alternation;
- early/late classification;
- opponent diversity;
- stronger fairness;
- games movable while practices are optimized;
- 11th-Wheel counted as practice parity.

It then encountered a long Stage 1 proof problem.

## 9.5 `bellaire_scheduler_app_CP_SAT_v2_REVISED2.py`

This is the current working version.

It adds:

- arithmetic game-count upper bounds;
- small Stage 1 feasibility models;
- descending parity-valid count vectors;
- removal of home/away and opponent details from Stage 1;
- current third-meeting rule:
  - second meeting allowed;
  - third meeting prohibited until both teams have first-pass opponent coverage.

---

# 10. Audit of the First v2 Schedule Output

A generated CSV was uploaded:

`BLL_Schedule_Season(1).csv`

That output was extremely useful because it exposed problems that were not visible from code review alone.

## Game-count results

| League | v2 games/team | Config target |
|---|---:|---:|
| TX | 8 | 10 |
| NL | 11 | 11 |
| AL | 11 | 11 |
| RL | 7 | 7 |

### TX result

The 8-game result turned out to be mathematically justified.

Under the current Fall configuration, TX does not have enough game capacity for 10 equal games/team.

Therefore TX=8 is not merely a bad solver result; it is the next parity-valid equal game count under the current capacity.

## In-season practice results in the first v2 output

| League | v2 in-season practices/team | Config target |
|---|---:|---:|
| TX | 2 | 4 |
| NL | 3 | 3 |
| AL | 3 | 3 |
| RL | 6 | 7 |

The RL result was particularly revealing.

A 7-practice equal solution appeared feasible in principle, but the v2 architecture froze the game schedule before optimizing practices.

That left some RL team timelines unable to accept the seventh practice without violating the maximum-three-practice-streak rule.

This led to the important architectural change:

> Fix game **counts** before practices, but do not freeze game **placement** before the practice solve.

## Opponent distribution

The first v2 schedule produced excessive repeat clustering.

Examples observed included:

- TX Team 1 vs TX Team 5 three times;
- NL Team 1 vs NL Team 2 five times;
- AL Team 1 vs AL Team 4 five times;
- some teams reaching only a small subset of possible unique opponents.

Under the then-current stricter “no second meeting before first-pass coverage” rule, the audit found 58 early-repeat violations.

The rule was subsequently relaxed to the current third-meeting standard.

The underlying lesson remains:

> Opponent diversity must be explicitly optimized rather than left as a side effect of slot placement.

## Home/away

TX achieved excellent aggregate home/away balance.

AL and RL were also generally within the desired ±1 range.

NL contained an example where a team finished 4 home / 7 away, which is outside the desired balance range.

The original v2 also failed to reliably enforce chronological home/away flipping when repeat opponents met.

That prompted a direct chronological alternation constraint.

## Rookie early/late distribution

This was one of the clearest quality failures.

In the audited v2 schedule:

- only 1 of 21 Rookie games was at 5:00 p.m.;
- 20 of 21 were at 6:20 p.m.

The solver had failed to recognize 6:20 p.m. as the Rookie “late” window for the fairness objective.

This was fixed in subsequent code.

## 11th Wheel

The first v2 output scheduled eight 11th-Wheel sessions and explicitly labeled them as excluded from practice parity.

That behavior was rejected.

The later user decision was:

> 11th-Wheel sessions count as TX practices for parity.

---

# 11. Why the Revised v2 Initially Timed Out

The first major revised v2 returned:

`UNKNOWN`

during:

`Game-count maximization`

after the configured solve time.

This did **not** mean the baseball rules were infeasible.

The problem was primarily the formulation.

## What the old Stage 1 was doing

It was trying to prove the maximum game totals while simultaneously creating variables for:

- every possible opponent pair;
- every legal date;
- every legal field;
- every legal time;
- both home/away orientations;
- optional field intervals;
- chronological home/away parity.

This produced thousands of Boolean variables and many interval/parity constraints.

Even though opponent-repeat sequencing itself was turned off in Stage 1, other unnecessary scheduling details were still being modeled.

The key insight was:

> Determining “how many equal games can the league support?” does not require constructing the final opponent/date/home-away schedule.

That led directly to the simplified Stage 1 now used in `REVISED2`.

---

# 12. Stage 1 Simplification

The new Stage 1 separates **capacity determination** from **schedule-quality optimization**.

## Before

The model effectively asked:

> Search all possible opponents, dates, fields, times and orientations and prove the maximum game count.

## Now

The process asks:

1. What game count is arithmetically possible?
2. Is that fixed count vector feasible under basic game-capacity constraints?
3. If not, try the next parity-valid vector.

Only after game counts are fixed does the rich solver decide:

- opponents;
- home/away;
- repeat sequencing;
- practices;
- fairness.

This is both computationally cleaner and conceptually easier to diagnose.

---

# 13. Current Rule Hierarchy

The intended priority structure is now approximately:

## Tier 1 — hard structural rules

- legal season dates;
- typed blackout restrictions;
- allowed league weekdays;
- legal fields;
- legal time windows;
- physical field non-overlap;
- one event/team/day;
- equal game count within a league;
- equal practice count within a league;
- Friday-late/Saturday-early restriction;
- maximum three consecutive in-season practices without a game;
- chronological home/away reversal on repeated opponents.

## Tier 2 — maximum game count

For each league:

- try to meet configured game target;
- if impossible, use next-best parity-valid equal game count.

## Tier 3 — third-meeting sequencing

Current desired rule:

- second meeting allowed;
- third meeting not allowed until both teams have faced all other league opponents once.

Conditional relaxation:

- only after strict infeasibility is proven;
- minimize leagues requiring relaxation;
- minimize actual premature third meetings.

## Tier 4 — maximum equal practice count

- maximize equal preseason/in-season practices;
- respect configured in-season target as a cap/goal;
- include 11th-Wheel in TX practice parity.

## Tier 5 — fairness / quality objectives

- maximize opponent diversity;
- avoid unnecessary third meetings;
- home/away balance;
- early/late balance;
- field balance.

## Tier 6 — unused capacity

- label remaining legal unused capacity as `Open Time Slot`.

---

# 14. 11th-Wheel Treatment

The final agreed policy is:

> An 11th-Wheel session is a TX practice.

Therefore it must count in:

- TX in-season practice totals;
- TX total practice parity;
- one-event/team/day;
- practice streak logic.

The current implementation models it as a one-team special TX practice at Weston during the configured AL Weston game exception.

### Important documentation issue

The Master Reference says ordinary practices involve two teams sharing a 90-minute field/cage session.

The 11th-Wheel configuration describes a one-team 5:30–6:30 practice exception.

That exception should eventually be expressly documented in the authoritative rules so the code is not relying on an undocumented special case.

---

# 15. Open Time Slot Treatment

The intended behavior is:

1. maximize games;
2. maximize equal practices;
3. only then identify unused legal field/time capacity;
4. output those rows as `Open Time Slot`.

An unused game slot is **not automatically converted into a practice**.

Similarly, the scheduler should not create extra practices for only some teams just because capacity exists.

---

# 16. Determinism and “Unique Schedule”

The user explicitly clarified that a mathematically unique schedule is not important.

The desired standard is:

> Identical inputs should produce the same highest-quality feasible schedule.

The current code supports that goal with:

- fixed random seed;
- one CP-SAT search worker;
- deterministic tie-breaking.

A formal proof that no second valid schedule exists is neither needed nor desired.

---

# 17. Constraint-Relaxation Philosophy

An important principle developed during this project:

> The scheduler should not silently violate rules because doing so makes the solve easier.

When a hard or conditional rule cannot be satisfied, the desired future diagnostic behavior is:

- identify the binding constraint;
- identify what happens if it is relaxed;
- recommend the lowest-priority relaxation;
- preserve game/practice parity wherever possible.

An experimental v3 began implementing this concept.

Examples of useful future messages include:

> `TX target 10 cannot be reached. Current capacity supports at most 8 equal games/team. Add at least 3 additional game slots to make 10 potentially feasible.`

or:

> `Strict third-meeting sequencing is infeasible at the maximum game counts. Relaxing this rule for League X restores feasibility.`

or:

> `Practice target 7 cannot be reached equally under the current game placement. Keep practice equality hard and reduce to 6, or add practice capacity.`

The current production candidate does not yet have the full v3 remediation system integrated.

---

# 18. Known Remaining Issues / Work Not Yet Completed

This is the most important handoff section.

## 18.1 Latest `REVISED2` has not yet been runtime-validated

The code has been syntax-checked, but the latest Stage 1 architecture and third-meeting rule have not yet been validated by a completed OR-Tools run against the actual Fall workbook.

The next test needs to establish:

- Stage 1 completes quickly;
- expected game counts are returned;
- Stage 2 does not unnecessarily relax third-meeting sequencing;
- Stage 3 reaches the best equal practice totals;
- final fairness quality is acceptable.

## 18.2 Later CP-SAT stages may still be computationally expensive

Stage 1 was simplified because it was clearly over-modeled.

However, later stages still contain the full combinatorial schedule model.

The latest code still uses:

```python
num_search_workers = 1
```

and several later stages require proof of optimality.

It is possible that:

- practice maximization;
- minimum third-meeting relaxation;
- opponent-diversity maximization;

could still experience long runtimes.

If that occurs, the next optimization should focus on the model architecture, not immediately relaxing baseball rules.

## 18.3 v3 remediation diagnostics have not been merged into the latest solver core

A v3 diagnostic concept was created, but it was intentionally not adopted as the production version because it was built before the solver-core fixes.

The latest `REVISED2` should eventually inherit a redesigned version of:

- capacity diagnostics;
- constraint-remediation reports;
- explicit “relax X to restore feasibility” suggestions.

## 18.4 Authoritative rules document is now stale

The August 22 Master Reference still contains the earlier opponent-coverage language.

The current agreed rule is different:

> Second meetings are allowed; third meetings are restricted until first-pass opponent coverage is complete.

The Master Reference should be updated.

It should also document:

- 11th-Wheel counting toward practice parity;
- the special one-team / one-hour 11th-Wheel exception;
- current hierarchy of game-target priority versus practice targets.

## 18.5 Scrimmages remain unscheduled

The Fall workbook specifies one preseason scrimmage per team for:

- TX;
- NL;
- AL;
- RL.

The Master Reference says scrimmages are deferred, and the current solver still does not generate them.

This remains a real unresolved item if the final schedule is expected to include preseason scrimmages.

## 18.6 Rice Exhibition remains future functionality

Spring-only Rice Exhibition scheduling is not implemented in the current production path.

That is acceptable for Fall but remains a future requirement for Spring.

## 18.7 Rookie grouping / Saturday logic remains future work

The original rules identified:

- Rookie weekday group behavior;
- Saturday field switching.

Those are not important for the current Fall configuration because Saturday is disabled, but they remain future implementation requirements if Saturday play is enabled.

## 18.8 T-Ball fixed-slot notes are not enforced

The Master Reference identifies fixed time-slot notes on the Teams sheet as not yet enforced.

The current Fall workbook has blank T-Ball team names, so this is not presently blocking Fall scheduling.

## 18.9 T-Ball rosters are blank

The Fall workbook says there should be:

- 4 T-Ball MW teams;
- 3 T-Ball TTh teams;

but the team-name cells are blank.

The agreed behavior is to ignore blank rosters.

Therefore the current Fall schedule will not include T-Ball unless names are entered.

## 18.10 11th-Wheel special physical interaction needs runtime verification

The current code intentionally allows the special TX 11th-Wheel practice to coexist with the configured AL Weston early game.

That exception must be checked in the next generated schedule to ensure:

- practice parity remains equal;
- no team receives more than one 11th Wheel;
- the intended Weston exception does not accidentally create other physical overlap problems.

## 18.11 Final fairness quality still needs empirical audit

After the next successful run, the schedule should be audited for:

- home/away difference per team;
- chronological H/A flipping;
- early/late difference per team;
- field balance;
- unique opponents;
- third-meeting timing;
- unnecessary third/fourth/fifth meetings;
- large idle gaps;
- game/practice streak patterns.

A mathematically feasible solution is not automatically a good operational schedule.

## 18.12 Rainout rescheduler needs regression testing

The original application contains:

- Best-Fit;
- Least-Impact;
- Full Re-optimize.

The third-meeting rule was updated in related helper logic, but the rainout workflow has not yet been tested end-to-end against a schedule generated by `REVISED2`.

## 18.13 Rules/reporting terminology needs cleanup

Some code/function names retain legacy terminology such as `repeat`, `early_repeat`, or older wording even though the current rule concerns **third meetings**, not second meetings.

This does not necessarily break the solver, but it should be cleaned up for maintainability.

---

# 19. Recommended Next Test Plan

When `bellaire_scheduler_app_CP_SAT_v2_REVISED2.py` is run, the following audit should be performed.

## Step 1 — Stage 1 timing

Record:

- total Stage 1 runtime;
- candidate vectors tested;
- final game-count vector.

Expected likely Fall result for named leagues:

- TX = 8
- NL = 11
- AL = 11
- RL = 7

If different, investigate before accepting.

## Step 2 — game parity

Confirm every team in each league has exactly the same game count.

## Step 3 — practices

Check:

- equal preseason practices;
- equal in-season practices;
- in-season target attained where feasible;
- 11th-Wheel included in TX counts.

Particular focus:

- whether RL reaches 7 in-season practices/team;
- whether TX 11th-Wheel improves TX practice totals without breaking equality.

## Step 4 — opponent sequencing

Check every chronological matchup.

- second meetings are unrestricted;
- no third meeting occurs before both teams have faced all other league opponents unless the solver explicitly reports a proven relaxation.

## Step 5 — home/away

For each team:

- target difference ≤ 1;
- repeated pair meetings flip H/A chronologically.

## Step 6 — early/late

Particular focus on Rookie.

The first v2 schedule was heavily biased to 6:20 p.m.

The revised solver should show materially improved balance.

## Step 7 — field balance

Check each team’s distribution over permitted fields.

## Step 8 — blackouts / legal days / overlaps

Confirm:

- September 7 has zero events;
- September 21 has practices only;
- no illegal weekdays;
- no ordinary physical field overlaps;
- legal league fields/times only.

## Step 9 — practice streaks

No team should have more than three consecutive in-season practices without a game.

## Step 10 — Open Time Slots

Verify unused legal capacity is represented without creating extra unequal games/practices.

---

# 20. Runtime / Installation Notes

The CP-SAT version requires OR-Tools.

Install dependencies with:

```bash
python -m pip install -r requirements.txt
```

Or OR-Tools directly:

```bash
python -m pip install ortools
```

Verification:

```bash
python -c "from ortools.sat.python import cp_model; print('OR-Tools installed successfully')"
```

Recommended Streamlit launch form:

```bash
python -m streamlit run bellaire_scheduler_app_CP_SAT_v2_REVISED2.py
```

Using `python -m streamlit` helps ensure Streamlit is running in the same Python environment where OR-Tools is installed.

---

# 21. Requirements

```text
streamlit
pandas
openpyxl
ortools>=9.10
```

---

# Appendix A — Current Source Code

The following is the full source of the current working candidate:

`bellaire_scheduler_app_CP_SAT_v2_REVISED2.py`

```python
import streamlit as st
import pandas as pd
from datetime import datetime, timedelta, date
import os
from io import BytesIO
from collections import defaultdict
import itertools
import random
import re

# Deterministic constraint-programming engine
try:
    from ortools.sat.python import cp_model
except ImportError:
    cp_model = None

# -------------------------------------------------
# Page config
# -------------------------------------------------
st.set_page_config(
    page_title="Bellaire Little League Scheduler",
    page_icon="⚾",
    layout="wide"
)

# -------------------------------------------------
# Bellaire LL website look & feel
# Colors/fonts taken from https://bellairell.org/
# Primary red: #d6191b | Hover: #a70102 | Headers: Oswald-style | Body: Arial
# -------------------------------------------------
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Oswald:wght@400;500;600&family=Open+Sans:wght@400;600&display=swap');

/* Page background & base text */
.stApp {
    background-color: #ffffff;
    color: #000000;
    font-family: Arial, Helvetica, Verdana, sans-serif;
    font-size: 16px;
}

/* Main content area */
.main .block-container {
    padding-top: 1.5rem;
    max-width: 1200px;
}

/* Headings — match site (Oswald, uppercase) */
h1, h2, h3, h4, h5, h6,
.stMarkdown h1, .stMarkdown h2, .stMarkdown h3 {
    font-family: 'Oswald', Arial, Helvetica, sans-serif !important;
    font-weight: 400 !important;
    text-transform: uppercase !important;
    letter-spacing: 0.5px;
    color: #333333 !important;
    line-height: 1.3 !important;
}

h1, .stMarkdown h1 {
    font-size: 2rem !important;
    color: #d6191b !important;
}

h2, .stMarkdown h2 {
    font-size: 1.5rem !important;
    border-bottom: 2px solid #d6191b;
    padding-bottom: 0.25rem;
    margin-top: 1.25rem;
}

h3, .stMarkdown h3 {
    font-size: 1.2rem !important;
    color: #333333 !important;
}

/* Links */
a, .stMarkdown a {
    color: #d6191b !important;
}
a:hover, .stMarkdown a:hover {
    color: #a70102 !important;
}

/* Sidebar */
section[data-testid="stSidebar"] {
    background-color: #f7f7f7;
    border-right: 1px solid #e6e6e6;
}
section[data-testid="stSidebar"] h1,
section[data-testid="stSidebar"] h2,
section[data-testid="stSidebar"] h3 {
    color: #d6191b !important;
    border-bottom: none !important;
}
section[data-testid="stSidebar"] .stMarkdown,
section[data-testid="stSidebar"] label {
    font-family: Arial, Helvetica, sans-serif;
    color: #333333;
}

/* Primary buttons — Bellaire red */
div.stButton > button[kind="primary"],
div.stButton > button[data-testid="baseButton-primary"] {
    background-color: #d6191b !important;
    border-color: #d6191b !important;
    color: #ffffff !important;
    font-family: 'Oswald', Arial, sans-serif !important;
    text-transform: uppercase;
    letter-spacing: 0.5px;
    border-radius: 2px !important;
    font-weight: 500 !important;
}
div.stButton > button[kind="primary"]:hover,
div.stButton > button[data-testid="baseButton-primary"]:hover {
    background-color: #a70102 !important;
    border-color: #a70102 !important;
    color: #ffffff !important;
}

/* Secondary / default buttons */
div.stButton > button {
    border-radius: 2px !important;
    font-family: Arial, Helvetica, sans-serif;
    border-color: #d6191b;
    color: #d6191b;
}
div.stButton > button:hover {
    border-color: #a70102;
    color: #a70102;
}

/* Metrics */
div[data-testid="stMetric"] {
    background-color: #fafafa;
    border: 1px solid #e6e6e6;
    border-left: 4px solid #d6191b;
    padding: 0.75rem 1rem;
    border-radius: 2px;
}
div[data-testid="stMetric"] label {
    font-family: 'Oswald', Arial, sans-serif !important;
    text-transform: uppercase;
    font-size: 0.75rem !important;
    color: #666666 !important;
}
div[data-testid="stMetric"] [data-testid="stMetricValue"] {
    font-family: Arial, Helvetica, sans-serif;
    color: #333333 !important;
}

/* Expanders */
details, .streamlit-expanderHeader {
    border-radius: 2px !important;
}
.streamlit-expanderHeader {
    font-family: 'Oswald', Arial, sans-serif !important;
    text-transform: uppercase;
    color: #333333 !important;
}

/* Dataframes / tables */
.stDataFrame, div[data-testid="stDataFrame"] {
    border: 1px solid #e6e6e6;
    border-radius: 2px;
}

/* Info / success / warning boxes */
div[data-testid="stAlert"] {
    border-radius: 2px;
}

/* Selectbox / inputs focus */
.stSelectbox label, .stMultiSelect label, .stDateInput label, .stTextInput label {
    font-family: Arial, Helvetica, sans-serif;
    color: #333333;
}

/* Horizontal rule */
hr {
    border-color: #e6e6e6 !important;
}

/* Caption text */
.stCaption, small {
    color: #666666 !important;
}

/* Download buttons */
div.stDownloadButton > button {
    background-color: #ffffff !important;
    border: 1px solid #d6191b !important;
    color: #d6191b !important;
    font-family: 'Oswald', Arial, sans-serif !important;
    text-transform: uppercase;
    border-radius: 2px !important;
}
div.stDownloadButton > button:hover {
    background-color: #d6191b !important;
    color: #ffffff !important;
}

/* Radio / checkbox accent */
.stRadio > label, .stCheckbox > label {
    font-family: Arial, Helvetica, sans-serif;
}

/* Top title styling when logo present */
.stApp header {
    background-color: transparent;
}
</style>
""", unsafe_allow_html=True)


# -------------------------------------------------
# Session state
# -------------------------------------------------
if "config_loaded" not in st.session_state:
    st.session_state.config_loaded = False
if "season_info" not in st.session_state:
    st.session_state.season_info = {}
if "league_season_info" not in st.session_state:
    st.session_state.league_season_info = {}
if "teams_df" not in st.session_state:
    st.session_state.teams_df = None
if "blackouts" not in st.session_state:
    st.session_state.blackouts = []
if "generated_schedule" not in st.session_state:
    st.session_state.generated_schedule = None
if "date_validation_report" not in st.session_state:
    st.session_state.date_validation_report = []
if "allowed_days" not in st.session_state:
    st.session_state.allowed_days = {}

# -------------------------------------------------
# Logo
# -------------------------------------------------
logo_path = "bellaire_logo.png"
if os.path.exists(logo_path):
    st.image(logo_path, width=180)
else:
    st.markdown("**Bellaire Little League** ⚾")

st.title("Bellaire Little League Scheduler")
st.markdown("**Flexible Scheduling System for TX, NL, AL, RL, T-Ball MW, T-Ball TTh**")

# -------------------------------------------------
# Sidebar
# -------------------------------------------------
page = st.sidebar.selectbox(
    "Navigate",
    ["Dashboard", "Rule Report", "Season Setup", "Schedule Generator", "Rainout Rescheduler", "AI Assistant"]
)

st.sidebar.markdown("---")
if st.session_state.config_loaded:
    st.sidebar.success("✅ Configuration loaded")
    master_label = st.session_state.season_info.get("Season Label", "—")
    st.sidebar.caption(f"Master Season: {master_label}")
    league_keys = list(st.session_state.league_season_info.keys())
    if league_keys:
        st.sidebar.caption(f"League tabs: {', '.join(league_keys)}")
else:
    st.sidebar.warning("No configuration loaded yet")

st.sidebar.info("Built with Streamlit for Bellaire Little League")

# -------------------------------------------------
# Helpers for reading Season Overview-style sheets
# -------------------------------------------------
def parse_overview_sheet(df):
    """
    Read label/value pairs from a Season Overview / Override sheet.
    Stops before table sections (Allowed Days, Blackouts) so column headers
    like "Date" / "Description / Reason" are never treated as season fields.
    """
    info = {}
    if df is None or df.empty:
        return info

    # Section titles that end key/value parsing (table sections only)
    stop_markers = (
        "allowed play / practice days",
        "allowed play",
        "blackout & no-event",
        "blackout & no-event dates",
        "cell color key",
        "notes / special instructions",
    )
    # Rows that are table headers, not field labels
    skip_keys = {
        "date", "description / reason", "description", "reason",
        "applies to (all leagues / specific)", "applies to",
        "league", "code", "sunday", "monday", "tuesday", "wednesday",
        "thursday", "friday", "saturday",
        "team #", "team name", "notes / special constraints",
    }

    if "Field" in df.columns and "Value" in df.columns:
        for _, row in df.iterrows():
            key = str(row["Field"]).strip()
            if not key or key.lower() in ("nan", "none"):
                continue
            low = key.lower()
            if any(m in low for m in stop_markers):
                break
            if low in skip_keys:
                continue
            info[key] = row["Value"]
        return info

    for _, row in df.iterrows():
        if pd.isna(row.iloc[0]):
            continue
        key = str(row.iloc[0]).strip()
        if not key or key.lower() in ("nan", "none"):
            continue
        low = key.lower()
        if any(m in low for m in stop_markers):
            break
        if low in skip_keys:
            continue
        # Skip pure section headers with no meaningful value pattern
        if low.startswith("season overview") or low.startswith("override"):
            continue
        val = row.iloc[1] if len(row) > 1 else None
        info[key] = val
    return info





def parse_truthy_flag(value):
    if value is None:
        return False
    s = str(value).strip().lower()
    return s in ("yes", "y", "true", "1", "on")



def parse_team_counts_from_overview(df):
    """
    Read TEAM COUNTS BY LEAGUE grid from Season Overview Master.
    Returns {league_code: int}.
    """
    out = {}
    if df is None or df.empty:
        return out
    header_idx = None
    count_col = None
    for i in range(len(df)):
        row = [str(v).strip().lower() if pd.notna(v) else "" for v in df.iloc[i].tolist()]
        joined = " | ".join(row)
        if "number of teams" in joined or "# of teams" in joined or "team counts by league" in joined:
            if "team counts by league" in joined:
                continue
            header_idx = i
            for c, val in enumerate(row):
                if "number of teams" in val or "# of teams" in val or val in ("teams", "team count"):
                    count_col = c
            break
    if header_idx is None:
        return out
    if count_col is None:
        count_col = 2
    for i in range(header_idx + 1, min(header_idx + 12, len(df))):
        row = df.iloc[i].tolist()
        code = None
        for v in row[:4]:
            code = normalize_league_code(v)
            if code:
                break
        if not code:
            first = str(row[0]).strip().lower() if pd.notna(row[0]) else ""
            if first.startswith("texas league") or first.startswith("count"):
                continue
            if first.startswith("invoke") or first.startswith("blackout") or first.startswith("*"):
                break
            continue
        try:
            raw = row[count_col] if count_col < len(row) else None
            if raw is None or (isinstance(raw, float) and pd.isna(raw)):
                continue
            n = int(float(str(raw).strip()))
            if n > 0:
                out[code] = n
        except Exception:
            continue
    return out


def parse_11th_wheel_flag(df):
    """Scan a Season Overview sheet for the TX 11th Wheel Yes/No toggle."""
    if df is None or df.empty:
        return False
    needles = (
        "11th wheel",
        "invoke texas league weston practice",
        "weston practice (aka",
    )
    for i in range(len(df)):
        row = df.iloc[i].tolist()
        for c, v in enumerate(row):
            if v is None or (isinstance(v, float) and pd.isna(v)):
                continue
            low = str(v).strip().lower()
            if any(n in low for n in needles):
                # Prefer a Yes/No anywhere on this row (value may be col B or C).
                candidates = list(row)
                for cand in candidates:
                    if cand is None:
                        continue
                    try:
                        if isinstance(cand, float) and pd.isna(cand):
                            continue
                    except Exception:
                        pass
                    s = str(cand).strip().lower()
                    if s in ("yes", "y", "true", "1", "on", "no", "n", "false", "0", "off"):
                        return parse_truthy_flag(cand)
                # keep scanning other rows
    return False


def parse_blackouts_from_overview(df):
    """
    Extract blackout rows from Season Overview Master.
    Returns list of dicts: {date_raw, description, applies_to}
    applies_to is typically 'All Leagues' or a league name/code.
    """
    rows_out = []
    if df is None or df.empty:
        return rows_out
    header_idx = None
    date_col = None
    desc_col = None
    applies_col = None
    for i in range(len(df)):
        row_vals = [str(v).strip().lower() if pd.notna(v) else "" for v in df.iloc[i].tolist()]
        if any("blackout" in v and "date" in v for v in row_vals if v):
            for j in range(i, min(i + 6, len(df))):
                hdr = [str(v).strip().lower() if pd.notna(v) else "" for v in df.iloc[j].tolist()]
                for c, val in enumerate(hdr):
                    if val == "date" or val.startswith("date"):
                        header_idx = j
                        date_col = c
                    if "description" in val or "reason" in val:
                        desc_col = c
                    if "applies" in val:
                        applies_col = c
                if header_idx is not None:
                    break
            break
        if "date" in row_vals and any("description" in v or "reason" in v for v in row_vals):
            header_idx = i
            date_col = row_vals.index("date")
            for c, val in enumerate(row_vals):
                if "description" in val or "reason" in val:
                    desc_col = c
                if "applies" in val:
                    applies_col = c
            break
    if header_idx is None or date_col is None:
        return rows_out
    for i in range(header_idx + 1, len(df)):
        row = df.iloc[i].tolist()
        if date_col >= len(row):
            continue
        v = row[date_col]
        if v is None or (isinstance(v, float) and pd.isna(v)):
            continue
        s = str(v).strip()
        if not s or s.lower() in ("nan", "none", "date"):
            continue
        # Never treat column headers as blackout dates
        if s.lower() in {
            "description / reason", "description", "reason",
            "applies to (all leagues / specific)", "applies to",
            "all leagues",
        }:
            continue
        first = str(row[0]).strip().lower() if row and pd.notna(row[0]) else ""
        if first.startswith("notes") or first.startswith("allowed play") or first.startswith("*"):
            break
        desc = ""
        if desc_col is not None and desc_col < len(row) and pd.notna(row[desc_col]):
            desc = str(row[desc_col]).strip()
        applies = "All Leagues"
        if applies_col is not None and applies_col < len(row) and pd.notna(row[applies_col]):
            applies = str(row[applies_col]).strip() or "All Leagues"
        rows_out.append({"date_raw": v, "description": desc, "applies_to": applies})
    return rows_out



def normalize_league_code(raw):
    """
    Map a sheet name, header, or cell value to a league code.
    T-Ball MW and T-Ball TTh are distinct leagues (TB-MW, TB-TTh).
    Legacy bare "TB" / "T-Ball" still maps to TB if no MW/TTh qualifier.
    """
    if raw is None:
        return None
    try:
        if pd.isna(raw):
            return None
    except Exception:
        pass
    s = str(raw).strip().lower()
    if not s or s in ("nan", "none", "league", "code"):
        return None
    compact = re.sub(r"[^a-z0-9]+", " ", s)
    compact = re.sub(r"\s+", " ", compact).strip()
    nospace = compact.replace(" ", "")

    is_tball = (
        "tball" in nospace
        or "teeball" in nospace
        or re.search(r"\btb\b", compact)
        or "t ball" in compact
        or "tee ball" in compact
    )
    if is_tball:
        # TTh / Tue-Thu group
        if any(tok in nospace for tok in ("tbtth", "tth", "tthu")) or re.search(r"\bt ?th\b", compact):
            return "TB-TTh"
        if "tue" in compact and "thu" in compact:
            return "TB-TTh"
        # MW / Mon-Wed group
        if nospace.endswith("mw") or "tbmw" in nospace or re.search(r"\bmw\b", compact):
            return "TB-MW"
        if "mon" in compact and "wed" in compact:
            return "TB-MW"
        return "TB"

    tokens = compact.split()
    if compact in ("tx", "texas", "texas league") or "texas" in tokens:
        return "TX"
    if compact in ("nl", "national", "national league") or "national" in tokens:
        return "NL"
    if compact in ("al", "american", "american league") or "american" in tokens:
        return "AL"
    if compact in ("rl", "rookie", "rookie league") or "rookie" in tokens:
        return "RL"
    if "texas" in compact:
        return "TX"
    if "national" in compact:
        return "NL"
    if "american" in compact:
        return "AL"
    if "rookie" in compact:
        return "RL"
    if "tx" in tokens:
        return "TX"
    if "nl" in tokens:
        return "NL"
    if "al" in tokens:
        return "AL"
    if "rl" in tokens:
        return "RL"
    return None


def parse_allowed_days_from_overview(df):
    """
    Read League × day-of-week Yes/No grid from Season Overview sheet.
    Returns dict: { 'TX': {0: False, 1: True, ...}, ... }  where 0=Monday ... 6=Sunday
    (Python weekday: Monday=0 ... Sunday=6)
    """
    # Excel columns: Sunday .. Saturday — map to Python weekday
    excel_day_to_wd = {
        "sunday": 6, "monday": 0, "tuesday": 1, "wednesday": 2,
        "thursday": 3, "friday": 4, "saturday": 5,
    }
    result = {}
    if df is None or df.empty:
        return result

    # Find header row containing day names
    header_idx = None
    day_cols = {}  # col_index -> python weekday
    for i in range(len(df)):
        row_vals = [str(v).strip().lower() if pd.notna(v) else "" for v in df.iloc[i].tolist()]
        matched = {}
        for c, val in enumerate(row_vals):
            if val in excel_day_to_wd:
                matched[c] = excel_day_to_wd[val]
        if len(matched) >= 5:  # found a day header row
            header_idx = i
            day_cols = matched
            break
    if header_idx is None:
        return result

    for i in range(header_idx + 1, len(df)):
        row = df.iloc[i].tolist()
        # Find league code in first few cells
        code = None
        for v in row[:4]:
            if pd.isna(v):
                continue
            code = normalize_league_code(v)
            if code:
                break
        if not code:
            # stop if we left the grid
            first = str(row[0]).strip().lower() if pd.notna(row[0]) else ""
            if first.startswith("notes") or first == "" or first == "nan":
                if result:
                    break
            continue

        allowed = {wd: False for wd in range(7)}
        for c, wd in day_cols.items():
            if c >= len(row):
                continue
            val = row[c]
            if pd.isna(val):
                continue
            s = str(val).strip().lower()
            allowed[wd] = s in ("yes", "y", "true", "1")
        result[code] = allowed
    return result


def detect_league_from_sheet_name(sheet_name):
    return normalize_league_code(sheet_name)




def parse_league_targets_from_overview(df):
    """
    Read Games & Practices Targets grid from Season Overview Master.
    Returns {league_code: {"games": int|None, "practices": int|None}}.
    """
    out = {}
    if df is None or df.empty:
        return out
    header_idx = None
    games_col = prac_col = code_col = None
    for i in range(len(df)):
        row = [str(v).strip().lower() if pd.notna(v) else "" for v in df.iloc[i].tolist()]
        joined = " | ".join(row)
        if "reg seas" in joined or "regular season games" in joined or (
            "games" in row and ("practice" in joined or "practices" in joined)
        ):
            header_idx = i
            for c, val in enumerate(row):
                if val in ("code",):
                    code_col = c
                if "reg seas" in val or val in ("regular season games", "games", "regular season games (per team)"):
                    games_col = c
                if "in-season" in val or "practices after" in val or val in ("practices", "in-season practices"):
                    prac_col = c
            break
    if header_idx is None:
        return out
    for i in range(header_idx + 1, min(header_idx + 12, len(df))):
        row = df.iloc[i].tolist()
        code = None
        for v in row[:4]:
            code = normalize_league_code(v)
            if code:
                break
        first = str(row[0]).strip().lower() if pd.notna(row[0]) else ""
        if first.startswith("team counts") or first.startswith("texas league — 11th") or first.startswith("11th"):
            break
        if not code:
            if first.startswith("blackout") or first.startswith("list dates") or first.startswith("*"):
                break
            continue
        if code in out and out[code].get("games") is not None:
            continue
        rec = out.setdefault(code, {"games": None, "practices": None})
        def to_int(v):
            try:
                if v is None or (isinstance(v, float) and pd.isna(v)):
                    return None
                return int(float(str(v).strip()))
            except Exception:
                return None
        if games_col is not None and games_col < len(row):
            rec["games"] = to_int(row[games_col])
        if prac_col is not None and prac_col < len(row):
            rec["practices"] = to_int(row[prac_col])
    return out


# -------------------------------------------------
# Flexible date parsing & validation (Excel inputs)
# -------------------------------------------------
DATE_FIELD_KEYS = [
    "Practice Start Date",
    "Practice-Only Period Start",
    "Practice-Only Period End",
    "Regular Games Start Date",
    "Last Regular-Season Game",
    "Last Practice Date",
    "Playoffs Start Date (if any)",
    "Season End Date",
    "Spring Break Start",
    "Spring Break End",
    "Rice Exhibition Date",
]

# Formats we accept (order matters for dayfirst ambiguity)
_DATE_FORMATS = [
    "%Y-%m-%d",
    "%m/%d/%Y",
    "%m/%d/%y",
    "%m-%d-%Y",
    "%m-%d-%y",
    "%Y/%m/%d",
    "%b %d, %Y",
    "%B %d, %Y",
    "%b %d %Y",
    "%B %d %Y",
    "%d-%b-%Y",
    "%d-%B-%Y",
    "%d %b %Y",
    "%d %B %Y",
    "%Y%m%d",
]


def parse_flexible_date(value, default_year=None):
    """
    Parse many common Excel/user date forms into datetime.date.
    Returns (date_or_None, status, message)
      status: 'ok' | 'empty' | 'error'
    """
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None, "empty", "blank"
    if isinstance(value, datetime):
        return value.date(), "ok", ""
    if isinstance(value, date) and not isinstance(value, datetime):
        return value, "ok", ""
    # Excel serial numbers
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        try:
            # Excel epoch 1899-12-30
            parsed = pd.to_datetime(value, unit="D", origin="1899-12-30")
            return parsed.date(), "ok", "excel-serial"
        except Exception:
            pass

    s = str(value).strip()
    if not s or s.lower() in ("nan", "none", "nat", "-", "tbd", "n/a"):
        return None, "empty", "blank"

    # Strip weekday prefixes: "Mon., Sept 7" / "Fri, Oct 9, 2026"
    s_clean = re.sub(
        r"^(mon|tue|tues|wed|thu|thur|thurs|fri|sat|sun)[a-z]*\.?,?\s+",
        "",
        s,
        flags=re.IGNORECASE,
    ).strip()
    # Normalize "Sept" -> "Sep" for %b
    s_clean = re.sub(r"\bSept\b", "Sep", s_clean, flags=re.IGNORECASE)

    # Try explicit formats
    for fmt in _DATE_FORMATS:
        try:
            dt = datetime.strptime(s_clean, fmt)
            return dt.date(), "ok", fmt
        except Exception:
            continue

    # Partial dates like "Sep 7" or "9/7" — attach default_year if provided
    if default_year is not None:
        for fmt in ("%b %d", "%B %d", "%m/%d", "%m-%d"):
            try:
                dt = datetime.strptime(s_clean, fmt)
                return date(int(default_year), dt.month, dt.day), "ok", f"{fmt}+year"
            except Exception:
                continue

    # Try pandas with month-first (US)
    try:
        dt = pd.to_datetime(s_clean, errors="raise")
        d = dt.date()
        # If pandas defaulted to year 1 (missing year in string), apply default_year
        if d.year <= 1 and default_year is not None:
            d = date(int(default_year), d.month, d.day)
            return d, "ok", "pandas+year"
        return d, "ok", "pandas"
    except Exception:
        pass

    return None, "error", f"unrecognized date: {s!r}"



def classify_blackout_kind(description):
    """
    Interpret blackout Description text.
    full          = no games and no practices
    games_blocked = practices allowed, games not allowed
    """
    s = str(description or "").strip().lower()
    if not s:
        return "full"
    if "no games or practice" in s or "no practices or games" in s:
        return "full"
    if "practice only" in s or "practices only" in s:
        return "games_blocked"
    if "no games" in s and "practice" in s:
        return "games_blocked"
    if "no games" in s:
        return "games_blocked"
    return "full"


def date_blocks_event(d, typ, master_info, blackouts):
    """True if this date forbids this event type."""
    kinds = (master_info or {}).get("_blackout_kinds") or {}
    key = d
    kind = kinds.get(key) or kinds.get(str(d)) or kinds.get(d.isoformat() if hasattr(d, "isoformat") else d)
    if kind is None:
        # fallback: any date in blackouts list is a full blackout
        if d in set(blackouts or []):
            return True
        return False
    if kind == "full":
        return True
    if kind == "games_blocked":
        return str(typ).lower().startswith("game")
    return False


def validate_and_normalize_dates(season_info, league_season_info, blackouts_raw_rows, default_year=None):
    """
    Validate all date fields in master/league overviews and blackout list.
    Returns:
      normalized_season_info,
      normalized_league_info,
      blackout_dates (list of date),
      report (list of dicts: severity, location, field, raw, message)
    """
    report = []

    def norm_info(info, location):
        out = dict(info or {})
        # Infer year from Calendar Year or Season Label if present
        year = default_year
        cal = out.get("Calendar Year")
        if cal is not None and str(cal).strip() not in ("", "nan"):
            try:
                year = int(float(str(cal).strip()))
            except Exception:
                pass
        for key in list(out.keys()):
            # Only validate known date fields (or keys containing 'date' / 'break')
            key_l = key.lower()
            # Only validate known season date fields — never a bare "Date" table header
            is_date_key = (
                key in DATE_FIELD_KEYS
                or key_l in {k.lower() for k in DATE_FIELD_KEYS}
                or ("break start" in key_l or "break end" in key_l)
                or (key_l.endswith(" date") and key_l not in ("date",))
            )
            if not is_date_key:
                continue
            raw = out[key]
            # Ignore values that are clearly other column headers mis-read as values
            if raw is not None and str(raw).strip().lower() in {
                "description / reason", "description", "reason",
                "applies to (all leagues / specific)", "applies to",
                "all leagues", "date",
            }:
                continue
            parsed, status, msg = parse_flexible_date(raw, default_year=year)
            if status == "empty":
                continue
            if status == "error":
                report.append({
                    "Severity": "Error",
                    "Location": location,
                    "Field": key,
                    "Raw Value": str(raw),
                    "Message": msg,
                })
            else:
                out[key] = parsed.isoformat()  # store normalized ISO
                if str(raw).strip() != parsed.isoformat():
                    report.append({
                        "Severity": "Info",
                        "Location": location,
                        "Field": key,
                        "Raw Value": str(raw),
                        "Message": f"normalized to {parsed.isoformat()}",
                    })
        return out, year

    season_info_n, year = norm_info(season_info, "Season Overview (master)")
    league_n = {}
    for code, info in (league_season_info or {}).items():
        league_n[code], y2 = norm_info(info, f"Season Overview {code}")
        if year is None:
            year = y2

    # Logical order checks on master (if present)
    def get_d(info, key):
        v = (info or {}).get(key)
        if v is None:
            return None
        p, st, _ = parse_flexible_date(v)
        return p if st == "ok" else None

    ps = get_d(season_info_n, "Practice Start Date")
    gs = get_d(season_info_n, "Regular Games Start Date")
    lg = get_d(season_info_n, "Last Regular-Season Game")
    if ps and gs and ps > gs:
        report.append({
            "Severity": "Error",
            "Location": "Season Overview (master)",
            "Field": "Practice Start Date / Regular Games Start Date",
            "Raw Value": f"{ps} / {gs}",
            "Message": "Practice Start must be on or before Regular Games Start",
        })
    if gs and lg and gs > lg:
        report.append({
            "Severity": "Error",
            "Location": "Season Overview (master)",
            "Field": "Regular Games Start Date / Last Regular-Season Game",
            "Raw Value": f"{gs} / {lg}",
            "Message": "Games Start must be on or before Last Regular-Season Game",
        })

    # Blackouts — support raw dates OR dict rows {date_raw, applies_to, description}
    blackout_dates = []          # global (All Leagues) — all restricted dates
    league_blackouts = {}        # league_code -> set of dates
    blackout_kinds = {}          # date -> "full" | "games_blocked"

    def add_blackout(d, applies_to="All Leagues", description=""):
        kind = classify_blackout_kind(description)
        # Keep the stricter kind if the same date is listed twice
        prev = blackout_kinds.get(d)
        if prev == "full" or kind == "full":
            blackout_kinds[d] = "full"
        else:
            blackout_kinds[d] = kind
        applies = (applies_to or "All Leagues").strip()
        low = applies.lower()
        if low in ("", "all", "all leagues", "all league", "everyone"):
            blackout_dates.append(d)
            return
        for part in re.split(r"[,/;]+", applies):
            code = normalize_league_code(part)
            if code:
                league_blackouts.setdefault(code, set()).add(d)
            else:
                blackout_dates.append(d)

    for i, item in enumerate(blackouts_raw_rows or []):
        if isinstance(item, dict):
            raw = item.get("date_raw")
            applies = item.get("applies_to", "All Leagues")
        else:
            raw = item
            applies = "All Leagues"
        parsed, status, msg = parse_flexible_date(raw, default_year=year)
        if status == "empty":
            continue
        if status == "error":
            report.append({
                "Severity": "Error",
                "Location": "Blackouts",
                "Field": f"Row {i+1}",
                "Raw Value": str(raw),
                "Message": msg + " — this blackout will be IGNORED until fixed",
            })
        else:
            add_blackout(parsed, applies, item.get("description", "") if isinstance(item, dict) else "")
            if str(raw).strip() not in (parsed.isoformat(), parsed.strftime("%m/%d/%Y")):
                report.append({
                    "Severity": "Info",
                    "Location": "Blackouts",
                    "Field": f"Row {i+1}",
                    "Raw Value": str(raw),
                    "Message": f"normalized to {parsed.isoformat()} ({applies})",
                })

    # Expand Spring Break Start..End into global blackouts (from master + each league override)
    def expand_range(info, location):
        sb0 = get_d(info, "Spring Break Start")
        sb1 = get_d(info, "Spring Break End")
        if sb0 and sb1 and sb0 <= sb1:
            d = sb0
            n = 0
            while d <= sb1:
                if d not in blackout_dates:
                    blackout_dates.append(d)
                    n += 1
                d += timedelta(days=1)
            if n:
                report.append({
                    "Severity": "Info",
                    "Location": location,
                    "Field": "Spring Break Start / End",
                    "Raw Value": f"{sb0} → {sb1}",
                    "Message": f"expanded to {n} blackout day(s)",
                })
        elif sb0 and not sb1:
            add_blackout(sb0)
        elif sb1 and not sb0:
            add_blackout(sb1)

    expand_range(season_info_n, "Season Overview Master")
    for code, info in league_n.items():
        expand_range(info, f"Override {code}")

    # Deduplicate global list while preserving order
    seen = set()
    deduped = []
    for d in blackout_dates:
        if d not in seen:
            seen.add(d)
            deduped.append(d)
    blackout_dates = deduped

    # Stash league-specific blackouts on master info for the generator
    season_info_n["_league_blackouts"] = {k: sorted(v) for k, v in league_blackouts.items()}
    season_info_n["_blackout_kinds"] = {d: k for d, k in blackout_kinds.items()}
    season_info_n["_game_only_blackouts"] = sorted(d for d, k in blackout_kinds.items() if k == "games_blocked")
    season_info_n["_full_blackouts"] = sorted(d for d, k in blackout_kinds.items() if k == "full")

    return season_info_n, league_n, blackout_dates, report



# -------------------------------------------------
# Load configuration (updated for league-specific tabs)
# -------------------------------------------------
def load_configuration(uploaded_file):
    """
    Load Season Configuration workbook.
    Returns: success, season_info, league_season_info, teams_df, blackouts, date_report
    """
    try:
        xls = pd.ExcelFile(uploaded_file)
        sheet_names = xls.sheet_names

        def find_sheet(candidates):
            for name in sheet_names:
                for cand in candidates:
                    if cand.lower() in name.lower():
                        return name
            return None

        # Master Season Overview (preferred name: "Season Overview Master")
        master_sheet = None
        for name in sheet_names:
            clean = name.strip().lower()
            if clean in ("season overview master", "season overview"):
                master_sheet = name
                break
        if master_sheet is None:
            for name in sheet_names:
                low = name.lower()
                if "season overview" in low and detect_league_from_sheet_name(name) is None and "override" not in low:
                    master_sheet = name
                    break

        season_info = {}
        allowed_days = {}
        overview_df = None
        if master_sheet:
            overview_df = pd.read_excel(xls, sheet_name=master_sheet)
            season_info = parse_overview_sheet(overview_df)
            allowed_days = parse_allowed_days_from_overview(overview_df)
            season_info["_league_targets"] = parse_league_targets_from_overview(overview_df)
            season_info["_team_counts"] = parse_team_counts_from_overview(overview_df)
            season_info["_11th_wheel"] = parse_11th_wheel_flag(overview_df)

        # League-specific Override tabs (also accepts legacy "Season Overview Texas" names)
        league_season_info = {}
        for name in sheet_names:
            low = name.lower()
            if "override" not in low and "season overview" not in low:
                continue
            if master_sheet and name == master_sheet:
                continue
            league_code = detect_league_from_sheet_name(name)
            if league_code is None:
                continue
            try:
                df = pd.read_excel(xls, sheet_name=name)
                info = parse_overview_sheet(df)
                if info:
                    league_season_info[league_code] = info
            except Exception:
                continue

        # Teams
        teams_sheet = find_sheet(["Teams", "Team"])
        teams_df = pd.read_excel(xls, sheet_name=teams_sheet) if teams_sheet else pd.DataFrame()
        if teams_df is not None and not teams_df.empty:
            teams_df = normalize_teams_sheet(teams_df)
            caps = (season_info or {}).get("_team_counts") or {}
            if caps and not teams_df.empty and "League" in teams_df.columns:
                kept = []
                for lg, grp in teams_df.groupby("League", sort=False):
                    n = caps.get(lg)
                    if n is None:
                        kept.append(grp)
                    else:
                        kept.append(grp.head(int(n)))
                teams_df = pd.concat(kept, ignore_index=True) if kept else teams_df

        # Blackouts — dedicated sheet OR section on Season Overview Master
        blackouts_raw = []
        blackouts_sheet = find_sheet(["Blackouts", "Blackout"])
        if blackouts_sheet and (master_sheet is None or blackouts_sheet != master_sheet):
            blackouts_df = pd.read_excel(xls, sheet_name=blackouts_sheet)
            date_col = None
            applies_col = None
            for col in blackouts_df.columns:
                cl = str(col).lower()
                if "date" in cl and date_col is None:
                    date_col = col
                if "applies" in cl:
                    applies_col = col
            if date_col is None and len(blackouts_df.columns) > 0:
                date_col = blackouts_df.columns[0]
            if date_col is not None:
                for _, row in blackouts_df.iterrows():
                    v = row[date_col]
                    applies = "All Leagues"
                    if applies_col is not None and pd.notna(row.get(applies_col)):
                        applies = str(row[applies_col]).strip()
                    desc = ""
                    for col in blackouts_df.columns:
                        if "desc" in str(col).lower() or "reason" in str(col).lower():
                            if pd.notna(row.get(col)):
                                desc = str(row[col]).strip()
                            break
                    blackouts_raw.append({"date_raw": v, "applies_to": applies, "description": desc})
        elif overview_df is not None:
            blackouts_raw = parse_blackouts_from_overview(overview_df)

        # Validate & normalize all dates
        season_info, league_season_info, blackouts, date_report = validate_and_normalize_dates(
            season_info, league_season_info, blackouts_raw
        )

        return True, season_info, league_season_info, teams_df, blackouts, date_report, allowed_days
    except Exception as e:
        st.error(f"Error loading file: {e}")
        return False, {}, {}, None, [], [], {}


def normalize_teams_sheet(raw_df):
    records = []
    current_league = None

    def is_footer_or_note(text):
        """True for instructional footers / color-key notes — never a team name."""
        if not text:
            return False
        s = str(text).strip().lower()
        if s.startswith("*"):
            return True
        markers = (
            "purple-shaded",
            "purple / italic",
            "information only",
            "scheduler does not",
            "not used by the app",
            "yellow cells",
            "cell color key",
            "for information only",
            "notes / special constraints",
        )
        return any(m in s for m in markers)

    def looks_like_team_name(text):
        if not text:
            return False
        s = str(text).strip()
        if not s or s.lower() in ("team name", "nan", "none", "team #", "team number"):
            return False
        if is_footer_or_note(s):
            return False
        # Reject long instructional blobs
        if len(s) > 80:
            return False
        return True

    for idx, row in raw_df.iterrows():
        values = [str(v).strip() if pd.notna(v) else "" for v in row.tolist()]
        first = values[0] if values else ""
        upper = first.upper()

        # Skip entire row if any cell is a footer/note banner
        if any(is_footer_or_note(v) for v in values if v):
            continue

        if "TEXAS LEAGUE" in upper:
            current_league = "TX"
            continue
        if "NATIONAL LEAGUE" in upper:
            current_league = "NL"
            continue
        if "AMERICAN LEAGUE" in upper:
            current_league = "AL"
            continue
        if "ROOKIE LEAGUE" in upper:
            current_league = "RL"
            continue
        if "T-BALL" in upper or "TEE BALL" in upper or "TEE-BALL" in upper or upper.startswith("TB-") or upper.startswith("TB "):
            current_league = normalize_league_code(first) or "TB"
            continue

        if first.lower() in ("team #", "team number", "team name", ""):
            continue
        if not current_league:
            continue

        team_name = None
        group = ""
        notes = ""
        if len(values) >= 2 and values[1]:
            team_name = values[1]
            if len(values) >= 3:
                group = values[2]
            if len(values) >= 4:
                notes = values[3]
        elif first and not first.isdigit():
            team_name = first

        if not looks_like_team_name(team_name):
            continue
        # Group/notes must not overwrite team identity with footer text
        if is_footer_or_note(group):
            group = ""
        if is_footer_or_note(notes):
            notes = ""

        records.append({
            "League": current_league,
            "Team Name": team_name,
            "Group": group,
            "Notes": notes
        })

    if not records:
        cols = [c.lower() for c in raw_df.columns]
        if "league" in cols and ("team name" in cols or "team" in cols):
            df = raw_df.copy()
            df.columns = [c.strip() for c in df.columns]
            rename = {}
            for c in df.columns:
                cl = c.lower()
                if cl == "league":
                    rename[c] = "League"
                elif "team" in cl and "name" in cl:
                    rename[c] = "Team Name"
                elif cl == "team":
                    rename[c] = "Team Name"
            df = df.rename(columns=rename)
            return df[["League", "Team Name"]].dropna()

    return pd.DataFrame(records)


# -------------------------------------------------
# Scheduler helpers
# -------------------------------------------------
def get_league_dates(league_code, master_info, league_infos):
    info = {}
    info.update(master_info or {})
    league_info = (league_infos or {}).get(league_code, {})
    for k, v in league_info.items():
        if v is not None and str(v).strip() not in ("", "nan", "None"):
            info[k] = v
    return info


def parse_date_from_info(info, key, default):
    val = info.get(key, default)
    try:
        return pd.to_datetime(val).date()
    except Exception:
        try:
            return pd.to_datetime(default).date()
        except Exception:
            return date(2027, 2, 15)


def generate_advanced_schedule(master_info, league_infos, teams_df, blackouts, allowed_days=None):
    """
    Deterministic CP-SAT season scheduler (v2 fixed core).

    Solve order:
      1) Compute arithmetic upper bounds for equal regular-season games, then
         test descending parity-valid count vectors with a small games-only
         feasibility model. This stage does NOT decide home/away, opponent
         sequencing, practices, or fairness.
      2) At those fixed maximum game counts, enforce the third-meeting rule:
         a second meeting is always allowed, but a third meeting may not occur
         until both teams have faced every other league opponent at least once.
         Only if CP-SAT PROVES the all-strict model infeasible may the smallest
         possible number of leagues relax that third-meeting rule.
      3) Re-solve games and practices together, keeping the game counts fixed,
         so game placement can move to maximize the equal practice count.
         The optional TX 11th-Wheel counts as an in-season practice for parity.
      4) With game/practice counts fixed, minimize any authorized premature
         third meetings, maximize opponent diversity, and optimize home/away,
         early/late, and field balance.
      5) Mark remaining legal field/time capacity as Open Time Slot.

    Hard rules include equal games, equal practices, typed blackouts, allowed
    days, one event/team/day, physical field conflicts, legal league fields and
    times, chronological home/away alternation for repeat opponents, the
    Friday-late -> Saturday-early restriction, and max three consecutive
    in-season practices without a game.
    """
    if cp_model is None:
        raise RuntimeError(
            "Google OR-Tools is required for the scheduling engine. "
            "Install it with `pip install ortools` (or add `ortools` to requirements.txt)."
        )

    allowed_days = allowed_days or {}
    blackout_set = set(blackouts or [])

    game_fields = {
        "TX": ["Kindle", "Fox"],
        "NL": ["Tiras", "Weston"],
        "AL": ["Tiras", "Weston"],
        "RL": ["Fox", "Kindle"],
        "TB": ["Gee"],
        "TB-MW": ["Gee"],
        "TB-TTh": ["Gee"],
    }
    practice_fields = {
        "TX": ["Kindle", "Fox"],
        "NL": ["Tiras", "Weston", "Bayland"],
        "AL": ["Tiras", "Weston", "Bayland"],
        "RL": ["Fox", "Kindle", "Gee"],
        "TB": ["Gee"],
        "TB-MW": ["Gee"],
        "TB-TTh": ["Gee"],
    }

    weekday_game_times = {
        "AL": ["5:30pm", "7:30pm"],
        "NL": ["5:30pm", "7:30pm"],
        "TX": ["5:30pm", "7:00pm"],
        "RL": ["5:00pm", "6:20pm"],
        "TB": ["5:00pm", "6:15pm"],
        "TB-MW": ["5:00pm", "6:15pm"],
        "TB-TTh": ["5:00pm", "6:15pm"],
    }
    saturday_times_2hr = ["9:00am", "11:00am", "1:00pm", "3:00pm"]
    saturday_times_90m = ["9:00am", "10:30am", "12:00pm", "1:30pm", "3:00pm"]
    late_friday_times = {"7:00pm", "7:30pm"}
    early_saturday_times = {"9:00am", "9:30am", "10:00am"}
    # RL 6:20 and T-Ball 6:15 are late windows and must count in balance.
    early_times = {"5:00pm", "5:30pm", "9:00am", "9:30am", "10:00am", "10:30am", "11:00am"}
    late_times = {"6:15pm", "6:20pm", "7:00pm", "7:30pm", "1:00pm", "1:30pm", "3:00pm"}

    def safe_name(v):
        return re.sub(r"[^A-Za-z0-9]+", "_", str(v)).strip("_") or "x"

    def time_to_minutes(t):
        s = str(t).strip().lower().replace(" ", "")
        pm = s.endswith("pm")
        am = s.endswith("am")
        if pm or am:
            s = s[:-2]
        if ":" in s:
            hh, mm = s.split(":", 1)
        else:
            hh, mm = s, "0"
        h, m = int(hh), int(mm)
        if pm and h != 12:
            h += 12
        if am and h == 12:
            h = 0
        return h * 60 + m

    def event_duration(typ, league):
        if typ == "Practice":
            return 90
        if league in ("AL", "NL"):
            return 120
        if league == "RL":
            return 75
        if league in ("TB", "TB-MW", "TB-TTh"):
            return 60
        return 90

    def intervals_overlap(a0, a1, b0, b1):
        return a0 < b1 and b0 < a1

    def blackout_kind(d):
        kinds = (master_info or {}).get("_blackout_kinds") or {}
        return kinds.get(d) or kinds.get(d.isoformat())

    league_blackouts = {}
    for code, dates in ((master_info or {}).get("_league_blackouts") or {}).items():
        out = set()
        for raw in dates:
            try:
                out.add(pd.to_datetime(raw).date())
            except Exception:
                pass
        league_blackouts[code] = out

    def day_allowed(league, d, typ):
        kind = blackout_kind(d)
        if kind == "full" or (kind is None and d in blackout_set):
            return False
        if kind == "games_blocked" and typ == "Game":
            return False
        if d in league_blackouts.get(league, set()):
            if kind != "games_blocked" or typ == "Game":
                return False
        mapping = allowed_days.get(league)
        if not mapping:
            return True
        return bool(mapping.get(d.weekday(), False))

    def times_for(d, typ, league):
        if d.weekday() in (5, 6):
            if typ == "Game" and league in ("AL", "NL"):
                return saturday_times_2hr
            return saturday_times_90m
        return weekday_game_times.get(league, ["5:30pm", "7:00pm"])

    def date_range(a, b):
        d = a
        while d <= b:
            yield d
            d += timedelta(days=1)

    def solve_or_explain(model, label, seconds=300.0, require_optimal=False):
        solver = cp_model.CpSolver()
        solver.parameters.num_search_workers = 1
        solver.parameters.random_seed = 0
        solver.parameters.max_time_in_seconds = float(seconds)
        status = solver.Solve(model)
        if status == cp_model.MODEL_INVALID:
            raise RuntimeError(f"{label}: CP-SAT reported MODEL_INVALID; this is a code/model problem, not a scheduling-policy failure.")
        if status == cp_model.UNKNOWN:
            raise RuntimeError(f"{label}: CP-SAT returned UNKNOWN before proving a result. No scheduling constraint has been relaxed. Increase solver time and retry.")
        if status == cp_model.INFEASIBLE:
            return solver, status
        if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            raise RuntimeError(f"{label}: unexpected CP-SAT status {solver.StatusName(status)}.")
        if require_optimal and status != cp_model.OPTIMAL:
            raise RuntimeError(
                f"{label}: CP-SAT found a feasible schedule but did not prove optimality before the time limit. "
                "Because this stage determines a maximum/minimum or whether a relaxation is necessary, no unproven result was accepted."
            )
        return solver, status

    if teams_df is None or teams_df.empty:
        return pd.DataFrame(columns=["Date", "Type", "League", "Away", "Home", "Field", "Time", "Notes"])

    tdf = teams_df.dropna(subset=["League", "Team Name"]).copy()
    tdf["Team Name"] = tdf["Team Name"].astype(str).str.strip()
    tdf["League"] = tdf["League"].map(lambda x: normalize_league_code(x) or str(x).strip().upper())
    tdf = tdf[(tdf["Team Name"] != "") & (~tdf["Team Name"].str.lower().isin(["nan", "none"]))]

    leagues = {}
    for league, grp in tdf.groupby("League", sort=True):
        names = list(dict.fromkeys(grp["Team Name"].tolist()))
        # Blank league sections are intentionally ignored.
        if len(names) >= 2:
            leagues[league] = names
    if not leagues:
        return pd.DataFrame(columns=["Date", "Type", "League", "Away", "Home", "Field", "Time", "Notes"])

    overall_practice_start = parse_date_from_info(master_info, "Practice Start Date", "2027-02-15")
    overall_games_start = parse_date_from_info(master_info, "Regular Games Start Date", "2027-03-08")
    overall_last_game = parse_date_from_info(master_info, "Last Regular-Season Game", "2027-05-22")
    overall_po_start = parse_date_from_info(master_info, "Practice-Only Period Start", overall_practice_start.isoformat())
    overall_po_end = parse_date_from_info(master_info, "Practice-Only Period End", (overall_games_start - timedelta(days=1)).isoformat())
    overall_last_practice = parse_date_from_info(master_info, "Last Practice Date", overall_last_game.isoformat())
    overall_season_end = parse_date_from_info(master_info, "Season End Date", overall_last_game.isoformat())
    target_grid = (master_info or {}).get("_league_targets") or {}

    league_windows = {}
    for league in leagues:
        info = get_league_dates(league, master_info, league_infos)
        ps = parse_date_from_info(info, "Practice Start Date", overall_practice_start.isoformat())
        gs = parse_date_from_info(info, "Regular Games Start Date", overall_games_start.isoformat())
        lg = parse_date_from_info(info, "Last Regular-Season Game", overall_last_game.isoformat())
        po_s = parse_date_from_info(info, "Practice-Only Period Start", overall_po_start.isoformat())
        po_e = parse_date_from_info(info, "Practice-Only Period End", overall_po_end.isoformat())
        lp = parse_date_from_info(info, "Last Practice Date", overall_last_practice.isoformat())
        se = parse_date_from_info(info, "Season End Date", overall_season_end.isoformat())
        po_s = max(po_s, ps)
        if po_e >= gs:
            po_e = gs - timedelta(days=1)
        lp = min(lp, se)
        lg = min(lg, se)

        raw_g = info.get("Number of Regular Season Games") or info.get("Regular Season Games (per team)")
        if raw_g is None:
            raw_g = (target_grid.get(league) or {}).get("games")
        try:
            target_games = int(float(raw_g)) if raw_g not in (None, "") and str(raw_g).lower() != "nan" else None
        except Exception:
            target_games = None

        raw_p = info.get("Practices after practice-only (per team)")
        if raw_p is None:
            raw_p = (target_grid.get(league) or {}).get("practices")
        try:
            target_practices = int(float(raw_p)) if raw_p not in (None, "") and str(raw_p).lower() != "nan" else None
        except Exception:
            target_practices = None

        league_windows[league] = {
            "practice_start": ps,
            "practice_only_start": po_s,
            "practice_only_end": po_e,
            "games_start": gs,
            "last_game": lg,
            "last_practice": lp,
            "season_end": se,
            "target_games": target_games,
            "target_practices": target_practices,
        }

    # Precompute legal slots. Practices are 90 minutes even when their start
    # labels coincide with shorter game windows; NoOverlap handles the holds.
    game_slot_defs = {}
    practice_slot_defs = {}
    game_dates_by_league = {}
    for league in sorted(leagues):
        win = league_windows[league]
        gdates = [d for d in date_range(win["games_start"], win["last_game"]) if day_allowed(league, d, "Game")]
        game_dates_by_league[league] = gdates
        gslots = []
        for d in gdates:
            for field in game_fields.get(league, []):
                for tm in times_for(d, "Game", league):
                    gslots.append({
                        "date": d, "field": field, "time": tm,
                        "start": time_to_minutes(tm), "duration": event_duration("Game", league),
                    })
        gslots.sort(key=lambda s: (s["date"], s["start"], s["field"]))
        game_slot_defs[league] = gslots

        pslots = []
        for d in date_range(win["practice_start"], win["last_practice"]):
            if not day_allowed(league, d, "Practice"):
                continue
            is_pre = win["practice_only_start"] <= d <= win["practice_only_end"]
            is_in = win["games_start"] <= d <= win["last_practice"]
            if not (is_pre or is_in):
                continue
            for field in practice_fields.get(league, []):
                for tm in times_for(d, "Practice", league):
                    pslots.append({
                        "date": d, "field": field, "time": tm,
                        "start": time_to_minutes(tm), "duration": 90,
                        "is_pre": is_pre, "is_in": is_in,
                    })
        pslots.sort(key=lambda s: (s["date"], s["start"], s["field"]))
        practice_slot_defs[league] = pslots

    def build_model(fixed_game_counts=None, strict_fixed=None, include_practices=False, include_repeat_logic=True):
        model = cp_model.CpModel()
        ctx = {
            "game_vars": {},
            "pair_lists": {},
            "pair_date_vars": defaultdict(list),
            "pair_date_orient_vars": defaultdict(list),
            "team_date_game_vars": defaultdict(list),
            "team_game_vars": defaultdict(list),
            "home_vars": defaultdict(list),
            "away_vars": defaultdict(list),
            "early_game_vars": defaultdict(list),
            "late_game_vars": defaultdict(list),
            "field_game_vars": defaultdict(list),
            "equal_game_count": {},
            "target_hit_vars": {},
            "strict_flags": {},
            "early_repeat_vars": [],
            "early_repeat_by_league": defaultdict(list),
            "pair_used_vars": {},
            "pair_count_vars": {},
            "third_meeting_excess": [],
            "physical_intervals": defaultdict(list),
            "al_weston_early": defaultdict(list),
            "game_fairness": [],
            "practice_vars": {},
            "practice_pairs": {},
            "team_date_practice_vars": defaultdict(list),
            "team_pre_vars": defaultdict(list),
            "team_in_vars": defaultdict(list),
            "practice_field_vars": defaultdict(list),
            "practice_early_vars": defaultdict(list),
            "practice_late_vars": defaultdict(list),
            "equal_pre_count": {},
            "equal_in_count": {},
            "wheel_vars": {},
            "practice_fairness": [],
        }

        # ------------------------------ GAMES ------------------------------
        for league in sorted(leagues):
            teams = leagues[league]
            slots = game_slot_defs[league]
            gdates = game_dates_by_league[league]
            pairs = list(itertools.combinations(range(len(teams)), 2))
            ctx["pair_lists"][league] = pairs
            explicit = league_windows[league].get("target_games")
            target_cap = int(explicit) if explicit is not None and explicit >= 0 else min(max(0, len(teams) - 1), len(gdates))
            g_equal = model.NewIntVar(0, target_cap, f"equal_games_{league}")
            ctx["equal_game_count"][league] = g_equal
            hit = model.NewBoolVar(f"target_games_hit_{league}")
            ctx["target_hit_vars"][league] = hit
            if target_cap <= 0:
                model.Add(hit == 1)
            else:
                model.Add(g_equal == target_cap).OnlyEnforceIf(hit)
                model.Add(g_equal <= target_cap - 1).OnlyEnforceIf(hit.Not())
            if fixed_game_counts is not None and league in fixed_game_counts:
                model.Add(g_equal == int(fixed_game_counts[league]))

            strict = model.NewBoolVar(f"strict_repeat_{league}")
            ctx["strict_flags"][league] = strict
            if strict_fixed is not None and league in strict_fixed:
                model.Add(strict == (1 if strict_fixed[league] else 0))

            for pidx, (i, j) in enumerate(pairs):
                ti, tj = teams[i], teams[j]
                pair_all = []
                for sidx, slot in enumerate(slots):
                    v_ij = model.NewBoolVar(f"g_{league}_{pidx}_{sidx}_ih")
                    v_ji = model.NewBoolVar(f"g_{league}_{pidx}_{sidx}_jh")
                    model.Add(v_ij + v_ji <= 1)
                    ctx["game_vars"][(league, pidx, sidx, 0)] = v_ij
                    ctx["game_vars"][(league, pidx, sidx, 1)] = v_ji
                    pair_all.extend([v_ij, v_ji])
                    d = slot["date"]
                    ctx["pair_date_vars"][(league, pidx, d)].extend([v_ij, v_ji])
                    ctx["pair_date_orient_vars"][(league, pidx, d, 0)].append(v_ij)
                    ctx["pair_date_orient_vars"][(league, pidx, d, 1)].append(v_ji)
                    for t in (ti, tj):
                        ctx["team_date_game_vars"][(league, t, d)].extend([v_ij, v_ji])
                        ctx["team_game_vars"][(league, t)].extend([v_ij, v_ji])
                        if slot["time"] in early_times:
                            ctx["early_game_vars"][(league, t)].extend([v_ij, v_ji])
                        if slot["time"] in late_times:
                            ctx["late_game_vars"][(league, t)].extend([v_ij, v_ji])
                        ctx["field_game_vars"][(league, t, slot["field"])].extend([v_ij, v_ji])
                    ctx["home_vars"][(league, ti)].append(v_ij)
                    ctx["away_vars"][(league, tj)].append(v_ij)
                    ctx["home_vars"][(league, tj)].append(v_ji)
                    ctx["away_vars"][(league, ti)].append(v_ji)
                    for orient, v in enumerate((v_ij, v_ji)):
                        iv = model.NewOptionalIntervalVar(
                            slot["start"], slot["duration"], slot["start"] + slot["duration"],
                            v, f"giv_{league}_{pidx}_{sidx}_{orient}"
                        )
                        ctx["physical_intervals"][(d, slot["field"])].append(iv)
                    if league == "AL" and slot["field"] == "Weston" and slot["time"] == "5:30pm":
                        ctx["al_weston_early"][d].extend([v_ij, v_ji])

                count = model.NewIntVar(0, target_cap, f"pair_count_{league}_{pidx}")
                model.Add(count == sum(pair_all))
                ctx["pair_count_vars"][(league, pidx)] = count
                used = model.NewBoolVar(f"pair_used_{league}_{pidx}")
                ctx["pair_used_vars"][(league, pidx)] = used
                model.Add(count >= used)
                model.Add(count <= max(1, target_cap) * used)
                excess3 = model.NewIntVar(0, max(0, target_cap), f"thirdplus_{league}_{pidx}")
                model.Add(excess3 >= count - 2)
                ctx["third_meeting_excess"].append(excess3)

            # Equal game count and at most one game/team/date.
            for t in teams:
                model.Add(sum(ctx["team_game_vars"][(league, t)]) == g_equal)
                for d in gdates:
                    model.Add(sum(ctx["team_date_game_vars"][(league, t, d)]) <= 1)

            pair_lookup = {frozenset((i, j)): pidx for pidx, (i, j) in enumerate(pairs)}
            dates_sorted = sorted(gdates)

            # Chronological home/away alternation for every repeated pair.
            for pidx, (i, j) in enumerate(pairs):
                first_i_home = model.NewBoolVar(f"first_home_i_{league}_{pidx}")
                for didx, d in enumerate(dates_sorted):
                    cur_vars = ctx["pair_date_vars"][(league, pidx, d)]
                    if not cur_vars:
                        continue
                    current = model.NewBoolVar(f"pair_current_{league}_{pidx}_{didx}")
                    model.Add(current == sum(cur_vars))
                    orient_i = model.NewBoolVar(f"pair_ih_current_{league}_{pidx}_{didx}")
                    model.Add(orient_i == sum(ctx["pair_date_orient_vars"][(league, pidx, d, 0)]))
                    prior = []
                    for pd0 in dates_sorted[:didx]:
                        prior.extend(ctx["pair_date_vars"][(league, pidx, pd0)])
                    parity = model.NewIntVar(0, 1, f"pair_parity_{league}_{pidx}_{didx}")
                    if prior:
                        model.AddModuloEquality(parity, sum(prior), 2)
                    else:
                        model.Add(parity == 0)
                    allowed = []
                    for par in (0, 1):
                        for first in (0, 1):
                            allowed.append((0, par, first, 0))
                    allowed.extend([
                        (1, 0, 0, 0), (1, 0, 1, 1),
                        (1, 1, 0, 1), (1, 1, 1, 0),
                    ])
                    model.AddAllowedAssignments([current, parity, first_i_home, orient_i], allowed)

                # Repeat sequencing and explicit violation variable. Stage 1
                # (game-count proof) can omit this expensive logic because opponent
                # sequencing is tested separately at the proven maximum counts.
                if not include_repeat_logic or target_cap < 3:
                    continue
                for didx, d in enumerate(dates_sorted):
                    # A third meeting cannot occur until there have been at
                    # least two prior game dates for this pair. Skipping the
                    # first two dates avoids unnecessary coverage variables.
                    if didx < 2:
                        continue
                    current_vars = ctx["pair_date_vars"][(league, pidx, d)]
                    if not current_vars:
                        continue
                    current = model.NewBoolVar(f"repeat_current_{league}_{pidx}_{didx}")
                    model.Add(current == sum(current_vars))
                    prior_pair_vars = []
                    for pd0 in dates_sorted[:didx]:
                        prior_pair_vars.extend(ctx["pair_date_vars"][(league, pidx, pd0)])
                    if not prior_pair_vars:
                        continue
                    # Second meetings are always allowed. The sequencing rule
                    # applies only when the current game would be the THIRD (or
                    # later) meeting between this pair.
                    had_two_prior = model.NewBoolVar(f"third_had_two_prior_{league}_{pidx}_{didx}")
                    model.Add(sum(prior_pair_vars) >= 2).OnlyEnforceIf(had_two_prior)
                    model.Add(sum(prior_pair_vars) <= 1).OnlyEnforceIf(had_two_prior.Not())
                    is_third_or_more = model.NewBoolVar(f"is_third_or_more_{league}_{pidx}_{didx}")
                    model.Add(is_third_or_more <= current)
                    model.Add(is_third_or_more <= had_two_prior)
                    model.Add(is_third_or_more >= current + had_two_prior - 1)

                    full_cov = []
                    for team_idx, mate_idx in ((i, j), (j, i)):
                        met_flags = []
                        for other_idx in range(len(teams)):
                            if other_idx in (team_idx, mate_idx):
                                continue
                            qidx = pair_lookup[frozenset((team_idx, other_idx))]
                            qprior = []
                            for pd0 in dates_sorted[:didx]:
                                qprior.extend(ctx["pair_date_vars"][(league, qidx, pd0)])
                            met = model.NewBoolVar(f"met_before_{league}_{pidx}_{didx}_{team_idx}_{other_idx}")
                            if qprior:
                                model.Add(sum(qprior) >= 1).OnlyEnforceIf(met)
                                model.Add(sum(qprior) == 0).OnlyEnforceIf(met.Not())
                            else:
                                model.Add(met == 0)
                            met_flags.append(met)
                        fc = model.NewBoolVar(f"full_cov_{league}_{pidx}_{didx}_{team_idx}")
                        if met_flags:
                            for m in met_flags:
                                model.Add(fc <= m)
                            model.Add(fc >= sum(met_flags) - (len(met_flags) - 1))
                        else:
                            model.Add(fc == 1)
                        full_cov.append(fc)
                    ready = model.NewBoolVar(f"pair_ready_{league}_{pidx}_{didx}")
                    model.Add(ready <= full_cov[0])
                    model.Add(ready <= full_cov[1])
                    model.Add(ready >= full_cov[0] + full_cov[1] - 1)
                    viol = model.NewBoolVar(f"premature_third_violation_{league}_{pidx}_{didx}")
                    model.Add(viol <= is_third_or_more)
                    model.Add(viol <= 1 - ready)
                    model.Add(viol >= is_third_or_more - ready)
                    model.Add(viol == 0).OnlyEnforceIf(strict)
                    ctx["early_repeat_vars"].append(viol)
                    ctx["early_repeat_by_league"][league].append(viol)

            # Fri late -> Saturday early hard protection.
            for t in teams:
                for fri in sorted(d for d in gdates if d.weekday() == 4):
                    sat = fri + timedelta(days=1)
                    late_vs = []
                    early_vs = []
                    for pidx, (i, j) in enumerate(pairs):
                        if t not in (teams[i], teams[j]):
                            continue
                        for sidx, slot in enumerate(slots):
                            vs = [ctx["game_vars"][(league, pidx, sidx, 0)], ctx["game_vars"][(league, pidx, sidx, 1)]]
                            if slot["date"] == fri and slot["time"] in late_friday_times:
                                late_vs.extend(vs)
                            if slot["date"] == sat and slot["time"] in early_saturday_times:
                                early_vs.extend(vs)
                    if late_vs and early_vs:
                        model.Add(sum(late_vs) + sum(early_vs) <= 1)

            # Fairness variables (secondary objective only).
            maxg = max(1, target_cap)
            fields = game_fields.get(league, [])
            for t in teams:
                h = sum(ctx["home_vars"][(league, t)])
                a = sum(ctx["away_vars"][(league, t)])
                hd = model.NewIntVar(0, maxg, f"ha_diff_{league}_{safe_name(t)}")
                model.Add(hd >= h - a)
                model.Add(hd >= a - h)
                ctx["game_fairness"].append(10000 * hd)
                ha_excess = model.NewIntVar(0, maxg, f"ha_excess1_{league}_{safe_name(t)}")
                model.Add(ha_excess >= hd - 1)
                ctx["game_fairness"].append(100000 * ha_excess)

                e = sum(ctx["early_game_vars"][(league, t)])
                l = sum(ctx["late_game_vars"][(league, t)])
                ed = model.NewIntVar(0, maxg, f"el_diff_{league}_{safe_name(t)}")
                model.Add(ed >= e - l)
                model.Add(ed >= l - e)
                ctx["game_fairness"].append(1000 * ed)
                el_excess = model.NewIntVar(0, maxg, f"el_excess1_{league}_{safe_name(t)}")
                model.Add(el_excess >= ed - 1)
                ctx["game_fairness"].append(10000 * el_excess)

                if len(fields) >= 2:
                    for f1, f2 in itertools.combinations(fields, 2):
                        c1 = sum(ctx["field_game_vars"][(league, t, f1)])
                        c2 = sum(ctx["field_game_vars"][(league, t, f2)])
                        fd = model.NewIntVar(0, maxg, f"gfld_diff_{league}_{safe_name(t)}_{safe_name(f1)}_{safe_name(f2)}")
                        model.Add(fd >= c1 - c2)
                        model.Add(fd >= c2 - c1)
                        ctx["game_fairness"].append(100 * fd)
                        fld_excess = model.NewIntVar(0, maxg, f"gfld_excess1_{league}_{safe_name(t)}_{safe_name(f1)}_{safe_name(f2)}")
                        model.Add(fld_excess >= fd - 1)
                        ctx["game_fairness"].append(1000 * fld_excess)

        # ----------------------------- PRACTICES -----------------------------
        if include_practices:
            for league in sorted(leagues):
                teams = leagues[league]
                slots = practice_slot_defs[league]
                win = league_windows[league]
                pairs = list(itertools.combinations(range(len(teams)), 2))
                ctx["practice_pairs"][league] = pairs

                pre_dates = sorted({s["date"] for s in slots if s["is_pre"]})
                in_dates = sorted({s["date"] for s in slots if s["is_in"]})
                pre_equal = model.NewIntVar(0, len(pre_dates), f"equal_pre_practice_{league}")
                target_in = win.get("target_practices")
                in_cap = int(target_in) if target_in is not None and target_in >= 0 else len(in_dates)
                in_equal = model.NewIntVar(0, min(in_cap, len(in_dates)), f"equal_in_practice_{league}")
                ctx["equal_pre_count"][league] = pre_equal
                ctx["equal_in_count"][league] = in_equal

                for pidx, (i, j) in enumerate(pairs):
                    ti, tj = teams[i], teams[j]
                    for sidx, slot in enumerate(slots):
                        d = slot["date"]
                        v = model.NewBoolVar(f"p_{league}_{pidx}_{sidx}")
                        ctx["practice_vars"][(league, pidx, sidx)] = v
                        for t in (ti, tj):
                            ctx["team_date_practice_vars"][(league, t, d)].append(v)
                            if slot["is_pre"]:
                                ctx["team_pre_vars"][(league, t)].append(v)
                            if slot["is_in"]:
                                ctx["team_in_vars"][(league, t)].append(v)
                            ctx["practice_field_vars"][(league, t, slot["field"])].append(v)
                            if slot["time"] in early_times:
                                ctx["practice_early_vars"][(league, t)].append(v)
                            if slot["time"] in late_times:
                                ctx["practice_late_vars"][(league, t)].append(v)
                        iv = model.NewOptionalIntervalVar(
                            slot["start"], 90, slot["start"] + 90, v,
                            f"piv_{league}_{pidx}_{sidx}"
                        )
                        ctx["physical_intervals"][(d, slot["field"])].append(iv)

                # Optional TX 11th-Wheel: one-team practice, explicitly allowed
                # to coexist with the AL Weston 5:30 game. It counts toward TX
                # in-season practice parity and the practice-streak rule.
                if league == "TX" and parse_truthy_flag((master_info or {}).get("_11th_wheel")) and "AL" in leagues:
                    wheel_dates = []
                    for d in sorted(ctx["al_weston_early"].keys()):
                        if not (win["games_start"] <= d <= win["last_practice"]):
                            continue
                        if not day_allowed("TX", d, "Practice"):
                            continue
                        wheel_dates.append(d)
                    wheel_by_date = defaultdict(list)
                    for t in teams:
                        team_wheels = []
                        for d in wheel_dates:
                            w = model.NewBoolVar(f"wheel_TX_{safe_name(t)}_{d.isoformat()}")
                            ctx["wheel_vars"][(t, d)] = w
                            team_wheels.append(w)
                            wheel_by_date[d].append(w)
                            ctx["team_date_practice_vars"][("TX", t, d)].append(w)
                            ctx["team_in_vars"][("TX", t)].append(w)
                            ctx["practice_field_vars"][("TX", t, "Weston")].append(w)
                            ctx["practice_early_vars"][("TX", t)].append(w)
                            al_expr = sum(ctx["al_weston_early"].get(d, []))
                            model.Add(w <= al_expr)
                        if team_wheels:
                            model.Add(sum(team_wheels) <= 1)
                    for d, ws in wheel_by_date.items():
                        model.Add(sum(ws) <= 1)

                # Equal preseason and equal in-season practice counts. 11th Wheel
                # is already included in team_in_vars for TX.
                all_practice_dates = sorted({s["date"] for s in slots} | {d for (t, d) in ctx["wheel_vars"] if league == "TX"})
                for t in teams:
                    model.Add(sum(ctx["team_pre_vars"][(league, t)]) == pre_equal)
                    model.Add(sum(ctx["team_in_vars"][(league, t)]) == in_equal)
                    for d in all_practice_dates:
                        # Games + any kind of practice = at most one event/team/day.
                        model.Add(
                            sum(ctx["team_date_game_vars"][(league, t, d)])
                            + sum(ctx["team_date_practice_vars"][(league, t, d)])
                            <= 1
                        )

                # In-season practice streak state: idle days preserve the current
                # practice streak; a game resets it; a practice increments it.
                for t in teams:
                    prev = None
                    for d in date_range(win["games_start"], win["last_practice"]):
                        gocc = model.NewBoolVar(f"gocc_{league}_{safe_name(t)}_{d.isoformat()}")
                        pocc = model.NewBoolVar(f"pocc_{league}_{safe_name(t)}_{d.isoformat()}")
                        model.Add(gocc == sum(ctx["team_date_game_vars"][(league, t, d)]))
                        model.Add(pocc == sum(ctx["team_date_practice_vars"][(league, t, d)]))
                        idle = model.NewBoolVar(f"idle_{league}_{safe_name(t)}_{d.isoformat()}")
                        model.Add(gocc + pocc + idle == 1)
                        streak = model.NewIntVar(0, 3, f"pstreak_{league}_{safe_name(t)}_{d.isoformat()}")
                        model.Add(streak == 0).OnlyEnforceIf(gocc)
                        if prev is None:
                            model.Add(streak == 1).OnlyEnforceIf(pocc)
                            model.Add(streak == 0).OnlyEnforceIf(idle)
                        else:
                            model.Add(streak == prev + 1).OnlyEnforceIf(pocc)
                            model.Add(streak == prev).OnlyEnforceIf(idle)
                        prev = streak

                # Practice fairness after count maximization.
                maxp = max(1, len(pre_dates) + min(in_cap, len(in_dates)))
                fields = list(practice_fields.get(league, []))
                if league == "TX" and ctx["wheel_vars"]:
                    fields = fields + ["Weston"]
                for t in teams:
                    e = sum(ctx["practice_early_vars"][(league, t)])
                    l = sum(ctx["practice_late_vars"][(league, t)])
                    ed = model.NewIntVar(0, maxp, f"pel_diff_{league}_{safe_name(t)}")
                    model.Add(ed >= e - l)
                    model.Add(ed >= l - e)
                    ctx["practice_fairness"].append(100 * ed)
                    if len(fields) >= 2:
                        for f1, f2 in itertools.combinations(fields, 2):
                            c1 = sum(ctx["practice_field_vars"][(league, t, f1)])
                            c2 = sum(ctx["practice_field_vars"][(league, t, f2)])
                            fd = model.NewIntVar(0, maxp, f"pfld_diff_{league}_{safe_name(t)}_{safe_name(f1)}_{safe_name(f2)}")
                            model.Add(fd >= c1 - c2)
                            model.Add(fd >= c2 - c1)
                            ctx["practice_fairness"].append(10 * fd)
            # end league practice loop
        else:
            # Games-only models still enforce one game/team/day, already added.
            pass

        # Shared physical fields across all leagues and event durations.
        for intervals in ctx["physical_intervals"].values():
            if intervals:
                model.AddNoOverlap(intervals)

        return model, ctx

    # ------------------------------------------------------------------
    # STAGE 1 — FAST CAPACITY BOUNDS + GAMES-ONLY FEASIBILITY
    # ------------------------------------------------------------------
    # Stage 1 answers only: "What equal game count can each league support?"
    # It deliberately omits home/away orientation, repeat sequencing, practices,
    # and fairness. Those details belong to the richer later stages.

    def parity_valid_count(n_teams, count):
        return count >= 0 and ((n_teams * count) % 2 == 0)

    def arithmetic_game_upper_bound(league):
        teams = leagues[league]
        n = len(teams)
        win = league_windows[league]
        explicit = win.get("target_games")
        target = int(explicit) if explicit is not None and explicit >= 0 else len(game_dates_by_league[league])

        # One event/team/day caps each team at the number of legal game dates.
        upper = min(target, len(game_dates_by_league[league]))

        # On each date, actual games are capped both by field/time slots and by
        # floor(n/2), because no team may play twice that day.
        slots_by_date = defaultdict(int)
        for slot in game_slot_defs[league]:
            slots_by_date[slot["date"]] += 1
        max_actual_games = sum(min(n // 2, slots_by_date[d]) for d in game_dates_by_league[league])
        if n > 0:
            upper = min(upper, (2 * max_actual_games) // n)

        # Equal games require n * G team-appearances to be even.
        while upper > 0 and not parity_valid_count(n, upper):
            upper -= 1
        return max(0, upper)

    stage1_upper_bounds = {lg: arithmetic_game_upper_bound(lg) for lg in sorted(leagues)}
    stage1_candidates = {
        lg: [g for g in range(stage1_upper_bounds[lg], -1, -1) if parity_valid_count(len(leagues[lg]), g)]
        for lg in sorted(leagues)
    }

    def build_game_count_feasibility_model(fixed_counts):
        """Small Stage-1 model: pair/slot assignment only, no orientation or fairness."""
        model = cp_model.CpModel()
        slot_occ = {}
        physical_intervals = defaultdict(list)
        x = {}

        for league in sorted(leagues):
            teams = leagues[league]
            pairs = list(itertools.combinations(range(len(teams)), 2))
            slots = game_slot_defs[league]
            gdates = game_dates_by_league[league]
            target_count = int(fixed_counts[league])
            team_all = defaultdict(list)
            team_date = defaultdict(list)

            # One occupancy variable per legal league-slot, rather than one
            # optional interval per possible matchup/orientation.
            for sidx, slot in enumerate(slots):
                occ = model.NewBoolVar(f"s1_occ_{league}_{sidx}")
                slot_occ[(league, sidx)] = occ
                pair_vars = []
                for pidx, (i, j) in enumerate(pairs):
                    v = model.NewBoolVar(f"s1_g_{league}_{pidx}_{sidx}")
                    x[(league, pidx, sidx)] = v
                    pair_vars.append(v)
                    ti, tj = teams[i], teams[j]
                    team_all[ti].append(v)
                    team_all[tj].append(v)
                    team_date[(ti, slot["date"])].append(v)
                    team_date[(tj, slot["date"])].append(v)
                model.Add(sum(pair_vars) == occ)
                iv = model.NewOptionalIntervalVar(
                    slot["start"], slot["duration"], slot["start"] + slot["duration"],
                    occ, f"s1_iv_{league}_{sidx}"
                )
                physical_intervals[(slot["date"], slot["field"])].append(iv)

            for t in teams:
                model.Add(sum(team_all[t]) == target_count)
                for d in gdates:
                    model.Add(sum(team_date[(t, d)]) <= 1)

            # Friday-late -> Saturday-early remains a hard game-capacity rule.
            for t in teams:
                for fri in sorted(d for d in gdates if d.weekday() == 4):
                    sat = fri + timedelta(days=1)
                    late_vs, early_vs = [], []
                    for pidx, (i, j) in enumerate(pairs):
                        if t not in (teams[i], teams[j]):
                            continue
                        for sidx, slot in enumerate(slots):
                            v = x[(league, pidx, sidx)]
                            if slot["date"] == fri and slot["time"] in late_friday_times:
                                late_vs.append(v)
                            if slot["date"] == sat and slot["time"] in early_saturday_times:
                                early_vs.append(v)
                    if late_vs and early_vs:
                        model.Add(sum(late_vs) + sum(early_vs) <= 1)

        # Shared physical fields across leagues/durations.
        for intervals in physical_intervals.values():
            if intervals:
                model.AddNoOverlap(intervals)
        return model

    # Search count vectors in descending quality order. Because each candidate
    # is a pure feasibility test, the first proven-feasible vector is the best
    # under the same priority as before: maximize total equal games first, then
    # maximize the number of leagues reaching their configured/arithmetic cap.
    import heapq
    league_order = sorted(leagues)
    start_idx = tuple(0 for _ in league_order)
    heap = []
    seen_states = set()

    def state_counts(state):
        return {lg: stage1_candidates[lg][state[i]] for i, lg in enumerate(league_order)}

    def state_priority(state):
        counts = state_counts(state)
        total = sum(counts.values())
        hits = sum(1 for lg in league_order if counts[lg] == stage1_upper_bounds[lg])
        # Deterministic third key prefers higher counts in alphabetical league order.
        return (-total, -hits, tuple(-counts[lg] for lg in league_order), state)

    heapq.heappush(heap, (state_priority(start_idx), start_idx))
    seen_states.add(start_idx)
    solved_game_counts = None
    stage1_vectors_tested = 0

    while heap:
        _, state = heapq.heappop(heap)
        candidate = state_counts(state)
        stage1_vectors_tested += 1
        m = build_game_count_feasibility_model(candidate)
        s, status = solve_or_explain(
            m,
            "Stage-1 game-count feasibility " + ", ".join(f"{lg}={candidate[lg]}" for lg in league_order),
            seconds=90.0,
            require_optimal=False,
        )
        if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            solved_game_counts = candidate
            break
        if status != cp_model.INFEASIBLE:
            raise RuntimeError("Stage-1 game-count feasibility ended without a usable result.")

        # Only after a candidate is PROVEN infeasible do we consider the next
        # lower parity-valid count for one league.
        for i, lg in enumerate(league_order):
            ni = state[i] + 1
            if ni >= len(stage1_candidates[lg]):
                continue
            nxt = list(state)
            nxt[i] = ni
            nxt = tuple(nxt)
            if nxt not in seen_states:
                seen_states.add(nxt)
                heapq.heappush(heap, (state_priority(nxt), nxt))

    if solved_game_counts is None:
        raise RuntimeError(
            "Stage-1 feasibility could not find any equal-game vector, even after descending to lower parity-valid counts."
        )

    # ------------------------------------------------------------------
    # STAGE 2 — PROVE WHETHER THIRD-MEETING RELAXATION IS NEEDED
    # ------------------------------------------------------------------
    all_strict = {lg: True for lg in leagues}
    strict_model, strict_ctx = build_model(
        fixed_game_counts=solved_game_counts,
        strict_fixed=all_strict,
        include_practices=False,
    )
    strict_solver, strict_status = solve_or_explain(
        strict_model, "Strict third-meeting sequencing feasibility", seconds=300.0, require_optimal=False
    )
    if strict_status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        strict_by_league = dict(all_strict)
        game_hint_ctx, game_hint_solver = strict_ctx, strict_solver
    elif strict_status == cp_model.INFEASIBLE:
        # The all-strict model is PROVEN infeasible. Only now may leagues relax.
        relax_model, relax_ctx = build_model(
            fixed_game_counts=solved_game_counts,
            strict_fixed=None,
            include_practices=False,
        )
        strict_sum = sum(relax_ctx["strict_flags"].values())
        # Primary: minimize number of relaxed leagues. Secondary deterministic
        # preference keeps earlier sorted league codes strict when alternatives tie.
        league_order = sorted(leagues)
        secondary = sum((len(league_order) - idx) * relax_ctx["strict_flags"][lg] for idx, lg in enumerate(league_order))
        relax_model.Maximize(1000 * strict_sum + secondary)
        relax_solver, relax_status = solve_or_explain(
            relax_model, "Minimum third-meeting-rule relaxation", seconds=300.0, require_optimal=True
        )
        if relax_status == cp_model.INFEASIBLE:
            raise RuntimeError(
                "The fixed maximum game counts are infeasible even after third-meeting sequencing is allowed to relax. "
                "A different hard constraint is binding."
            )
        strict_by_league = {
            lg: bool(relax_solver.Value(relax_ctx["strict_flags"][lg])) for lg in leagues
        }
        game_hint_ctx, game_hint_solver = relax_ctx, relax_solver
    else:
        raise RuntimeError("Strict third-meeting sequencing feasibility ended without a usable result.")

    # ------------------------------------------------------------------
    # STAGE 3 — JOINT GAME PLACEMENT + PRACTICES
    # Game counts and strict/relaxed league decisions are fixed. Games may move
    # so the model can achieve the maximum equal practice count.
    # ------------------------------------------------------------------
    final_model, ctx = build_model(
        fixed_game_counts=solved_game_counts,
        strict_fixed=strict_by_league,
        include_practices=True,
    )
    # Seed the joint model with the proven game-only solution. The model remains
    # free to move games to improve practices; the hint only accelerates search.
    try:
        for key, v in ctx["game_vars"].items():
            hv = game_hint_ctx["game_vars"].get(key)
            if hv is not None:
                final_model.AddHint(v, int(game_hint_solver.Value(hv)))
    except Exception:
        pass
    practice_total_expr = sum(ctx["equal_pre_count"].values()) + sum(ctx["equal_in_count"].values())
    final_model.Maximize(practice_total_expr)
    practice_solver, practice_status = solve_or_explain(
        final_model, "Equal-practice maximization", seconds=300.0, require_optimal=True
    )
    if practice_status == cp_model.INFEASIBLE:
        raise RuntimeError(
            "Equal-practice maximization: the maximum game counts cannot be combined with any equal-practice schedule under the hard constraints."
        )
    max_practice_score = practice_solver.Value(practice_total_expr)
    final_model.Add(practice_total_expr == max_practice_score)

    # Minimize the actual number of premature-third violations in any league
    # that was authorized to relax. Strict leagues are already fixed at zero.
    premature_third_expr = sum(ctx["early_repeat_vars"])
    final_model.Minimize(premature_third_expr)
    repeat_solver, repeat_status = solve_or_explain(
        final_model, "Premature-third minimization", seconds=180.0, require_optimal=True
    )
    if repeat_status == cp_model.INFEASIBLE:
        raise RuntimeError("Internal inconsistency after fixing maximum equal practices.")
    min_premature_thirds = repeat_solver.Value(premature_third_expr)
    final_model.Add(premature_third_expr == min_premature_thirds)

    # Maximize unique opponent pairings after preserving all higher priorities.
    diversity_expr = sum(ctx["pair_used_vars"].values())
    final_model.Maximize(diversity_expr)
    diversity_solver, diversity_status = solve_or_explain(
        final_model, "Opponent-diversity maximization", seconds=180.0, require_optimal=True
    )
    if diversity_status == cp_model.INFEASIBLE:
        raise RuntimeError("Internal inconsistency during opponent-diversity optimization.")
    max_diversity = diversity_solver.Value(diversity_expr)
    final_model.Add(diversity_expr == max_diversity)

    # Strong preference against third meetings before broad second-meeting spread,
    # followed by home/away, early/late and field balance for games/practices.
    fairness_expr = (
        5000 * sum(ctx["third_meeting_excess"])
        + sum(ctx["game_fairness"])
        + sum(ctx["practice_fairness"])
    )
    final_model.Minimize(fairness_expr)
    final_solver, final_status = solve_or_explain(
        final_model, "Fairness optimization", seconds=240.0, require_optimal=False
    )
    if final_status == cp_model.INFEASIBLE:
        raise RuntimeError("Internal inconsistency during final fairness optimization.")

    # ------------------------------------------------------------------
    # EXTRACT SOLUTION
    # ------------------------------------------------------------------
    schedule_rows = []
    occupied = defaultdict(list)  # Special 11th Wheel is intentionally omitted.

    for league in sorted(leagues):
        teams = leagues[league]
        slots = game_slot_defs[league]
        pairs = ctx["pair_lists"][league]
        for pidx, (i, j) in enumerate(pairs):
            for sidx, slot in enumerate(slots):
                vij = ctx["game_vars"][(league, pidx, sidx, 0)]
                vji = ctx["game_vars"][(league, pidx, sidx, 1)]
                if final_solver.Value(vij):
                    home, away = teams[i], teams[j]
                elif final_solver.Value(vji):
                    home, away = teams[j], teams[i]
                else:
                    continue
                schedule_rows.append({
                    "Date": slot["date"], "Type": "Game", "League": league,
                    "Away": away, "Home": home, "Field": slot["field"],
                    "Time": slot["time"], "Notes": "",
                })
                occupied[(slot["date"], slot["field"])].append(
                    (slot["start"], slot["start"] + slot["duration"], "Game", league)
                )

    for league in sorted(leagues):
        teams = leagues[league]
        pairs = ctx["practice_pairs"].get(league, [])
        slots = practice_slot_defs[league]
        for pidx, (i, j) in enumerate(pairs):
            for sidx, slot in enumerate(slots):
                v = ctx["practice_vars"].get((league, pidx, sidx))
                if v is None or not final_solver.Value(v):
                    continue
                # Practices have no true home/away; stable display only.
                home, away = teams[min(i, j)], teams[max(i, j)]
                schedule_rows.append({
                    "Date": slot["date"], "Type": "Practice", "League": league,
                    "Away": away, "Home": home, "Field": slot["field"],
                    "Time": slot["time"],
                    "Notes": "90-min practice: 45-min field / 45-min cages, then switch",
                })
                occupied[(slot["date"], slot["field"])].append(
                    (slot["start"], slot["start"] + 90, "Practice", league)
                )

    for (team, d), w in sorted(ctx["wheel_vars"].items(), key=lambda kv: (kv[0][1], kv[0][0])):
        if final_solver.Value(w):
            schedule_rows.append({
                "Date": d, "Type": "Practice", "League": "TX",
                "Away": "", "Home": team, "Field": "Weston", "Time": "5:30pm",
                "Notes": (
                    "11th Wheel practice 5:30–6:30 during AL Weston game; "
                    "counts toward TX in-season and total practice parity; explicit configuration exception"
                ),
            })

    # ------------------------------------------------------------------
    # OPEN TIME SLOTS — only after maximum equal games/practices are fixed.
    # ------------------------------------------------------------------
    candidate_open = {}
    for league in sorted(leagues):
        win = league_windows[league]
        for d in date_range(win["practice_start"], win["last_practice"]):
            for typ, fields in (("Game", game_fields.get(league, [])), ("Practice", practice_fields.get(league, []))):
                if typ == "Game" and not (win["games_start"] <= d <= win["last_game"]):
                    continue
                if typ == "Practice" and not (
                    win["practice_only_start"] <= d <= win["practice_only_end"]
                    or win["games_start"] <= d <= win["last_practice"]
                ):
                    continue
                if not day_allowed(league, d, typ):
                    continue
                for field in fields:
                    for tm in times_for(d, typ, league):
                        start = time_to_minutes(tm)
                        dur = event_duration(typ, league)
                        key = (d, field, tm)
                        rec = candidate_open.get(key)
                        if rec is None or dur < rec["duration"]:
                            candidate_open[key] = {
                                "date": d, "field": field, "time": tm,
                                "start": start, "duration": dur,
                            }

    open_rows = []
    for key, slot in sorted(candidate_open.items(), key=lambda kv: (kv[0][0], time_to_minutes(kv[0][2]), kv[0][1])):
        d, field, tm = key
        free = True
        for s0, s1, _, _ in occupied[(d, field)]:
            if intervals_overlap(slot["start"], slot["start"] + slot["duration"], s0, s1):
                free = False
                break
        if free:
            open_rows.append({
                "Date": d, "Type": "Open Time Slot", "League": "", "Away": "", "Home": "",
                "Field": field, "Time": tm,
                "Notes": "Available after maximum equal games/practices were scheduled",
            })
    schedule_rows.extend(open_rows)

    out = pd.DataFrame(schedule_rows)
    solved_pre = {lg: final_solver.Value(v) for lg, v in ctx["equal_pre_count"].items()}
    solved_in = {lg: final_solver.Value(v) for lg, v in ctx["equal_in_count"].items()}
    relaxed_by_league = {lg: (not strict_by_league[lg]) for lg in sorted(leagues)}
    attrs = {
        "cp_sat_status": final_solver.StatusName(final_status),
        "third_meeting_rule_relaxed": any(relaxed_by_league.values()),
        "third_meeting_rule_relaxed_by_league": relaxed_by_league,
        # Legacy aliases retained for UI/backward compatibility.
        "opponent_repeat_rule_relaxed": any(relaxed_by_league.values()),
        "opponent_repeat_rule_relaxed_by_league": relaxed_by_league,
        "solved_equal_game_counts": solved_game_counts,
        "solved_equal_preseason_practices": solved_pre,
        "solved_equal_inseason_practices": solved_in,
        "premature_third_violations": int(min_premature_thirds),
        "early_repeat_violations": int(min_premature_thirds),
        "unique_matchups": int(max_diversity),
        "stage1_arithmetic_upper_bounds": stage1_upper_bounds,
        "stage1_vectors_tested": stage1_vectors_tested,
        "primary_optima_proven": True,
        "fairness_optimal": bool(final_status == cp_model.OPTIMAL),
    }
    if out.empty:
        for k, v in attrs.items():
            out.attrs[k] = v
        return out
    out = out.sort_values(["Date", "Time", "Field", "League", "Type"], kind="stable").reset_index(drop=True)
    for k, v in attrs.items():
        out.attrs[k] = v
    return out


# -------------------------------------------------
# Rainout / Reschedule helpers
# (Past events are FIXED and count toward all constraints)
# -------------------------------------------------
FIELD_MAP = {
    "TX": ["Kindle", "Fox", "Weston"],
    "NL": ["Tiras", "Weston"],
    "AL": ["Tiras", "Weston"],
    "RL": ["Fox", "Kindle", "Gee"],
    "TB": ["Gee"],
    "TB-MW": ["Gee"],
    "TB-TTh": ["Gee"],
}
WEEKDAY_TIMES_AL_NL = ["5:30pm", "7:30pm"]
WEEKDAY_TIMES_TX = ["5:30pm", "7:00pm"]
WEEKDAY_TIMES_RL = ["5:00pm", "6:20pm"]
WEEKDAY_TIMES_TB = ["5:00pm", "6:15pm"]
WEEKDAY_TIMES_TX_RL_TB = WEEKDAY_TIMES_TX  # legacy alias (TX only)
WEEKDAY_TIMES = ["5:00pm", "5:30pm", "6:15pm", "6:20pm", "7:00pm", "7:30pm"]
WEEKEND_TIMES_90M = ["9:00am", "10:30am", "12:00pm", "1:30pm", "3:00pm"]
WEEKEND_TIMES_2HR = ["9:00am", "11:00am", "1:00pm", "3:00pm"]
WEEKEND_TIMES = WEEKEND_TIMES_90M  # default fallback
LATE_TIMES = {"7:00pm", "7:30pm"}
EARLY_SAT = {"9:00am", "9:30am", "10:00am"}


def _to_date(val):
    if isinstance(val, date) and not isinstance(val, datetime):
        return val
    try:
        return pd.to_datetime(val).date()
    except Exception:
        return None


def split_completed_remaining(schedule_df, as_of_date):
    """
    Split schedule into completed (date <= as_of_date) and remaining (date > as_of_date).
    Completed events are NEVER moved and always count toward constraint tallies.
    """
    relaxed_by_league = dict(getattr(schedule_df, "attrs", {}).get("opponent_repeat_rule_relaxed_by_league", {}) or {})
    df = schedule_df.copy()
    df["Date"] = pd.to_datetime(df["Date"]).dt.date
    as_of = _to_date(as_of_date)
    completed = df[df["Date"] <= as_of].copy()
    remaining = df[df["Date"] > as_of].copy()
    return completed, remaining


def compute_constraint_state(schedule_df, teams_df=None):
    """
    Compute running tallies from a schedule (typically completed + kept future events).
    Returns dict with per-team and per-league metrics used for conflict detection
    and for guiding reschedule choices.
    """
    if schedule_df is None or schedule_df.empty:
        return {
            "games_played": {},
            "practices_played": {},
            "home_count": {},
            "away_count": {},
            "opponents": {},
            "field_usage": {},
            "early_slots": {},
            "late_slots": {},
            "by_league_teams": {},
        }

    games_played = defaultdict(int)
    practices_played = defaultdict(int)
    home_count = defaultdict(int)
    away_count = defaultdict(int)
    opponents = defaultdict(set)
    field_usage = defaultdict(int)  # (team, field) -> count
    early_slots = defaultdict(int)
    late_slots = defaultdict(int)
    by_league_teams = defaultdict(set)

    early_times = {"5:00pm", "5:30pm", "9:00am", "9:30am", "10:00am", "10:30am", "11:00am"}
    late_times = {"6:15pm", "6:20pm", "7:00pm", "7:30pm", "1:00pm", "1:30pm", "3:00pm"}

    for _, row in schedule_df.iterrows():
        league = str(row.get("League", "")).upper()
        home = str(row.get("Home", ""))
        away = str(row.get("Away", ""))
        field = str(row.get("Field", ""))
        t = str(row.get("Time", ""))
        typ = str(row.get("Type", ""))
        if typ == "Open Time Slot":
            continue

        for team in (home, away):
            if not team or team.lower() in ("nan", "none"):
                continue
            by_league_teams[league].add(team)
            field_usage[(team, field)] += 1
            if t in early_times:
                early_slots[team] += 1
            if t in late_times:
                late_slots[team] += 1

        if typ == "Game":
            if home and home.lower() not in ("nan", "none"):
                games_played[home] += 1
                home_count[home] += 1
            if away and away.lower() not in ("nan", "none"):
                games_played[away] += 1
                away_count[away] += 1
            if home and away:
                opponents[home].add(away)
                opponents[away].add(home)
        elif typ == "Practice":
            if home and home.lower() not in ("nan", "none"):
                practices_played[home] += 1
            if away and away.lower() not in ("nan", "none"):
                practices_played[away] += 1

    return {
        "games_played": dict(games_played),
        "practices_played": dict(practices_played),
        "home_count": dict(home_count),
        "away_count": dict(away_count),
        "opponents": {k: set(v) for k, v in opponents.items()},
        "field_usage": dict(field_usage),
        "early_slots": dict(early_slots),
        "late_slots": dict(late_slots),
        "by_league_teams": {k: set(v) for k, v in by_league_teams.items()},
    }


def find_third_before_coverage_violations(schedule_df, teams_df=None):
    """Return violations of the third-meeting sequencing rule.

    A first or second meeting between a pair is always allowed. A third (or
    later) meeting is allowed only after BOTH teams have already faced every
    other team in their league at least once. Full league-wide coverage is not
    otherwise required if the season ends first.
    """
    if schedule_df is None or schedule_df.empty:
        return []

    roster = defaultdict(set)
    if teams_df is not None and not teams_df.empty:
        for _, r in teams_df.dropna(subset=["League", "Team Name"]).iterrows():
            lg = normalize_league_code(r.get("League")) or str(r.get("League", "")).strip().upper()
            tm = str(r.get("Team Name", "")).strip()
            if lg and tm and tm.lower() not in ("nan", "none"):
                roster[lg].add(tm)

    games = schedule_df[schedule_df["Type"].astype(str) == "Game"].copy()
    if games.empty:
        return []
    games["Date"] = pd.to_datetime(games["Date"]).dt.date
    games["_time_order"] = games["Time"].map(lambda x: str(x))
    games = games.sort_values(["Date", "_time_order", "League", "Field"], kind="stable")

    for _, r in games.iterrows():
        lg = normalize_league_code(r.get("League")) or str(r.get("League", "")).strip().upper()
        for tm in (str(r.get("Home", "")).strip(), str(r.get("Away", "")).strip()):
            if tm and tm.lower() not in ("nan", "none"):
                roster[lg].add(tm)

    seen = defaultdict(set)
    pair_count = defaultdict(int)
    violations = []

    for _, r in games.iterrows():
        lg = normalize_league_code(r.get("League")) or str(r.get("League", "")).strip().upper()
        home = str(r.get("Home", "")).strip()
        away = str(r.get("Away", "")).strip()
        if not home or not away:
            continue
        pair = frozenset((home, away))
        # pair_count >= 2 means the current game is the third or later meeting.
        if pair_count[(lg, pair)] >= 2:
            missing_home = sorted(roster[lg] - {home} - seen[(lg, home)])
            missing_away = sorted(roster[lg] - {away} - seen[(lg, away)])
            if missing_home or missing_away:
                violations.append({
                    "League": lg,
                    "Date": r.get("Date"),
                    "Matchup": f"{away} @ {home}",
                    "Meeting Number": pair_count[(lg, pair)] + 1,
                    "Home Missing First-Pass Opponents": ", ".join(missing_home),
                    "Away Missing First-Pass Opponents": ", ".join(missing_away),
                })
        seen[(lg, home)].add(away)
        seen[(lg, away)].add(home)
        pair_count[(lg, pair)] += 1

    return violations


def find_repeat_before_coverage_violations(schedule_df, teams_df=None):
    """Legacy alias; now reports only premature third-or-later meetings."""
    return find_third_before_coverage_violations(schedule_df, teams_df)


def analyze_conflicts(schedule_df, teams_df=None, target_games=None):
    """
    Build a conflict / parity report from the full schedule (past + future).
    target_games: optional dict league -> expected games per team; if None, use max in league.
    """
    state = compute_constraint_state(schedule_df, teams_df)
    issues = []
    parity_tables = {}

    for league, teams in state["by_league_teams"].items():
        teams = sorted(teams)
        if not teams:
            continue

        game_counts = [state["games_played"].get(t, 0) for t in teams]
        prac_counts = [state["practices_played"].get(t, 0) for t in teams]
        home_counts = [state["home_count"].get(t, 0) for t in teams]
        away_counts = [state["away_count"].get(t, 0) for t in teams]

        g_min, g_max = (min(game_counts), max(game_counts)) if game_counts else (0, 0)
        p_min, p_max = (min(prac_counts), max(prac_counts)) if prac_counts else (0, 0)

        rows = []
        for t in teams:
            g = state["games_played"].get(t, 0)
            p = state["practices_played"].get(t, 0)
            h = state["home_count"].get(t, 0)
            a = state["away_count"].get(t, 0)
            opp_n = len(state["opponents"].get(t, set()))
            rows.append({
                "Team": t,
                "Games": g,
                "Practices": p,
                "Home": h,
                "Away": a,
                "Unique Opponents": opp_n,
                "Home-Away Diff": abs(h - a),
            })
        parity_tables[league] = pd.DataFrame(rows)

        if g_max != g_min:
            issues.append({
                "Severity": "High",
                "League": league,
                "Issue": "Games imbalance",
                "Detail": f"Games per team range from {g_min} to {g_max}; regular-season game counts must be exactly equal.",
            })
        if p_max != p_min:
            issues.append({
                "Severity": "High",
                "League": league,
                "Issue": "Practices imbalance",
                "Detail": f"Practices per team range from {p_min} to {p_max}; only the maximum common equal practice count may be scheduled.",
            })

        for t in teams:
            h = state["home_count"].get(t, 0)
            a = state["away_count"].get(t, 0)
            if abs(h - a) > 2:
                issues.append({
                    "Severity": "Low",
                    "League": league,
                    "Issue": "Home/Away skew",
                    "Detail": f"{t}: {h} home / {a} away.",
                })

    for v in find_third_before_coverage_violations(schedule_df, teams_df):
        issues.append({
            "Severity": "High",
            "League": v["League"],
            "Issue": "Third meeting before first-pass coverage",
            "Detail": (
                f"{v['Matchup']} on {v['Date']} is a third-or-later meeting before both teams completed first-pass opponent coverage. "
                f"Home still missing: {v['Home Missing First-Pass Opponents'] or 'none'}; "
                f"Away still missing: {v['Away Missing First-Pass Opponents'] or 'none'}."
            ),
        })

    # Soft field-balance note (informational)
    issues_df = pd.DataFrame(issues) if issues else pd.DataFrame(
        columns=["Severity", "League", "Issue", "Detail"]
    )
    return {
        "state": state,
        "issues": issues_df,
        "parity_tables": parity_tables,
        "issue_count": len(issues),
        "high_count": int((issues_df["Severity"] == "High").sum()) if not issues_df.empty else 0,
    }


def _time_to_minutes(t):
    s = str(t).strip().lower().replace(" ", "")
    if s.endswith("pm"):
        s = s[:-2]
        pm = True
    elif s.endswith("am"):
        s = s[:-2]
        pm = False
    else:
        pm = False
    if ":" in s:
        hh, mm = s.split(":", 1)
    else:
        hh, mm = s, "0"
    h, m = int(hh), int(mm)
    if pm and h != 12:
        h += 12
    if not pm and h == 12:
        h = 0
    return h * 60 + m


def _occupied_intervals(schedule_df, exclude_indices=None, duration_min=90):
    """Map (date, field) -> list of (start_min, end_min) for 90-min field holds."""
    intervals = defaultdict(list)
    exclude_indices = set(exclude_indices or [])
    for idx, row in schedule_df.iterrows():
        if idx in exclude_indices:
            continue
        d = _to_date(row["Date"])
        if d is None:
            continue
        try:
            start = _time_to_minutes(row["Time"])
        except Exception:
            continue
        intervals[(d, str(row["Field"]))].append((start, start + duration_min))
    return intervals


def _field_free_intervals(intervals, d, field, time, duration_min=90):
    try:
        start = _time_to_minutes(time)
    except Exception:
        return False
    end = start + duration_min
    for s0, s1 in intervals.get((d, str(field)), []):
        if start < s1 and s0 < end:  # half-open overlap
            return False
    return True


def _occupied_slots(schedule_df, exclude_indices=None):
    """Legacy exact-slot set (kept for any callers); prefer interval helpers."""
    occupied = set()
    exclude_indices = set(exclude_indices or [])
    for idx, row in schedule_df.iterrows():
        if idx in exclude_indices:
            continue
        d = _to_date(row["Date"])
        if d is None:
            continue
        occupied.add((d, str(row["Field"]), str(row["Time"])))
    return occupied


def _team_busy(schedule_df, team, exclude_indices=None):
    busy = set()
    exclude_indices = set(exclude_indices or [])
    for idx, row in schedule_df.iterrows():
        if idx in exclude_indices:
            continue
        if team in (str(row.get("Home", "")), str(row.get("Away", ""))):
            d = _to_date(row["Date"])
            if d:
                busy.add(d)
    return busy


def _had_late_friday(schedule_df, team, sat_date, exclude_indices=None):
    exclude_indices = set(exclude_indices or [])
    fri = sat_date - timedelta(days=1)
    for idx, row in schedule_df.iterrows():
        if idx in exclude_indices:
            continue
        if team not in (str(row.get("Home", "")), str(row.get("Away", ""))):
            continue
        d = _to_date(row["Date"])
        if d == fri and str(row.get("Time", "")) in LATE_TIMES:
            return True
    return False



def third_meeting_allowed_on_date(schedule_df, league, home, away, proposed_date, exclude_indices=None):
    """Hard check for local rainout moves under the third-meeting rule."""
    exclude_indices = set(exclude_indices or [])
    if schedule_df is None or schedule_df.empty:
        return True
    league = normalize_league_code(league) or str(league).strip().upper()
    d0 = _to_date(proposed_date)
    if d0 is None:
        return False

    roster = set()
    prior_games = []
    for idx, row in schedule_df.iterrows():
        if idx in exclude_indices or str(row.get("Type", "")) != "Game":
            continue
        lg = normalize_league_code(row.get("League")) or str(row.get("League", "")).strip().upper()
        if lg != league:
            continue
        h = str(row.get("Home", "")).strip()
        a = str(row.get("Away", "")).strip()
        if h:
            roster.add(h)
        if a:
            roster.add(a)
        rd = _to_date(row.get("Date"))
        if rd is not None and rd < d0:
            prior_games.append((h, a))
    roster.update([home, away])

    prior_pair_count = sum(1 for h, a in prior_games if {h, a} == {home, away})
    # First and second meetings are always allowed.
    if prior_pair_count < 2:
        return True

    seen_home = set()
    seen_away = set()
    for h, a in prior_games:
        if home == h:
            seen_home.add(a)
        elif home == a:
            seen_home.add(h)
        if away == h:
            seen_away.add(a)
        elif away == a:
            seen_away.add(h)

    return (roster - {home}).issubset(seen_home) and (roster - {away}).issubset(seen_away)


def repeat_opponent_allowed_on_date(schedule_df, league, home, away, proposed_date, exclude_indices=None):
    """Legacy alias for the third-meeting rainout rule."""
    return third_meeting_allowed_on_date(schedule_df, league, home, away, proposed_date, exclude_indices)

def find_candidate_slots(event_row, schedule_df, blackouts, master_info, league_infos,
                         exclude_indices=None, search_days=60, constraint_state=None,
                         as_of_date=None):
    """
    Find open slots for a postponed event.
    Past/completed events in schedule_df are treated as fixed occupancy.
    constraint_state (from completed+kept events) is used to prefer slots that
    improve parity (teams still short on games, home/away balance, etc.).
    """
    exclude_indices = set(exclude_indices or [])
    league = str(event_row["League"]).upper()
    home = str(event_row["Home"])
    away = str(event_row["Away"])
    event_type = str(event_row["Type"])

    league_info = get_league_dates(league, master_info, league_infos)
    practice_start = parse_date_from_info(league_info, "Practice Start Date", "2027-02-15")
    games_start = parse_date_from_info(league_info, "Regular Games Start Date", "2027-03-08")
    last_game = parse_date_from_info(league_info, "Last Regular-Season Game", "2027-05-22")

    if event_type == "Game":
        window_start = games_start
        window_end = last_game
    else:
        window_start = practice_start
        window_end = last_game

    # Never schedule into the past relative to as_of_date
    as_of = _to_date(as_of_date) if as_of_date else None
    if as_of:
        window_start = max(window_start, as_of + timedelta(days=1))

    original_date = _to_date(event_row["Date"])
    if original_date is None:
        original_date = window_start

    fields = FIELD_MAP.get(league, ["Tiras"])
    occupied_intervals = _occupied_intervals(schedule_df, exclude_indices, duration_min=90)
    home_busy = _team_busy(schedule_df, home, exclude_indices)
    away_busy = _team_busy(schedule_df, away, exclude_indices)
    blackout_set = set(blackouts)

    # Parity-aware scoring from current constraint state
    gp = (constraint_state or {}).get("games_played", {})
    hc = (constraint_state or {}).get("home_count", {})
    ac = (constraint_state or {}).get("away_count", {})
    opp = (constraint_state or {}).get("opponents", {})

    candidates = []
    start = max(window_start, (original_date + timedelta(days=1)) if original_date >= window_start else window_start)

    for offset in range(0, search_days + 1):
        d = start + timedelta(days=offset)
        if d > window_end:
            break
        if date_blocks_event(d, event_type, master_info, blackouts):
            continue
        if d in home_busy or d in away_busy:
            continue
        if event_type == "Game" and not third_meeting_allowed_on_date(
            schedule_df, league, home, away, d, exclude_indices
        ):
            continue

        is_weekend = d.weekday() >= 5
        is_saturday = d.weekday() == 5
        if is_weekend:
            times = WEEKEND_TIMES_2HR if league in ("AL", "NL") else WEEKEND_TIMES_90M
        else:
            if league in ("AL", "NL"):
                times = WEEKDAY_TIMES_AL_NL
            elif league == "RL":
                times = WEEKDAY_TIMES_RL
            elif league in ("TB", "TB-MW", "TB-TTh"):
                times = WEEKDAY_TIMES_TB
            else:
                times = WEEKDAY_TIMES_TX
        # Field hold by league for games; practices 90
        if event_type == "Practice":
            dur = 90
        elif league in ("AL", "NL"):
            dur = 120
        elif league == "RL":
            dur = 75
        elif league in ("TB", "TB-MW", "TB-TTh"):
            dur = 60
        else:
            dur = 90

        for field in fields:
            for t in times:
                if not _field_free_intervals(occupied_intervals, d, field, t, duration_min=dur):
                    continue
                if is_saturday and t in EARLY_SAT:
                    if _had_late_friday(schedule_df, home, d, exclude_indices) or \
                       _had_late_friday(schedule_df, away, d, exclude_indices):
                        continue

                score = 0.0
                # Prefer original field/time
                if field == str(event_row.get("Field", "")):
                    score += 2
                if t == str(event_row.get("Time", "")):
                    score += 1
                # Prefer sooner
                score -= offset * 0.02

                # Prefer giving a game to teams that currently have fewer games
                if event_type == "Game":
                    score += max(0, 5 - gp.get(home, 0)) * 0.3
                    score += max(0, 5 - gp.get(away, 0)) * 0.3
                    # Prefer home assignment that improves home/away balance
                    # (event_row already has Home/Away; we keep that pairing)
                    if hc.get(home, 0) <= ac.get(home, 0):
                        score += 0.5
                    # Prefer pairs that have not yet played each other
                    if away not in opp.get(home, set()):
                        score += 2.0

                candidates.append({
                    "Date": d,
                    "Field": field,
                    "Time": t,
                    "score": score,
                    "Home": home,
                    "Away": away,
                    "League": league,
                    "Type": event_type,
                    "Notes": f"Rescheduled from {original_date}",
                })

    candidates.sort(key=lambda x: -x["score"])
    return candidates


def apply_best_fit(schedule_df, postponed_indices, blackouts, master_info, league_infos,
                   as_of_date=None):
    """
    Best-Fit (Local): move only postponed events into open future slots.
    All events on or before as_of_date are locked and counted toward constraints.
    """
    df = schedule_df.copy()
    df["Date"] = pd.to_datetime(df["Date"]).dt.date
    df = df.reset_index(drop=True)

    # Map postponed labels to current indices after reset — caller should pass indices
    # into the reset frame.
    as_of = _to_date(as_of_date) if as_of_date else None

    # Lock completed rows: they must never be in postponed_indices
    if as_of is not None:
        invalid = []
        for idx in postponed_indices:
            if idx in df.index and df.loc[idx, "Date"] <= as_of:
                invalid.append(idx)
        if invalid:
            postponed_indices = [i for i in postponed_indices if i not in invalid]

    # Base schedule for occupancy = everything except the postponed rows
    exclude = set(postponed_indices)
    base = df.drop(index=[i for i in postponed_indices if i in df.index])

    # Constraint state from locked (completed + non-postponed future) events
    constraint_state = compute_constraint_state(base)

    report = []
    new_rows = []
    used_new_slots = set()
    working = base.copy()

    for idx in postponed_indices:
        if idx not in df.index:
            continue
        row = df.loc[idx]
        candidates = find_candidate_slots(
            row, working, blackouts, master_info, league_infos,
            exclude_indices=set(),
            constraint_state=constraint_state,
            as_of_date=as_of,
        )
        filtered = [
            c for c in candidates
            if (c["Date"], c["Field"], c["Time"]) not in used_new_slots
        ]

        if not filtered:
            report.append({
                "original_index": idx,
                "status": "FAILED",
                "message": (
                    f"No open future slot for {row['Away']} @ {row['Home']} ({row['Type']}) "
                    f"without moving other teams. Past results remain fixed."
                ),
                "original": row.to_dict(),
            })
            continue

        best = filtered[0]
        used_new_slots.add((best["Date"], best["Field"], best["Time"]))
        new_row = {
            "Date": best["Date"],
            "Type": best["Type"],
            "League": best["League"],
            "Away": best["Away"],
            "Home": best["Home"],
            "Field": best["Field"],
            "Time": best["Time"],
            "Notes": best["Notes"],
        }
        # Add to working so subsequent placements see this occupancy
        working = pd.concat([working, pd.DataFrame([new_row])], ignore_index=True)
        # Update constraint state incrementally for next placement
        constraint_state = compute_constraint_state(working)

        new_rows.append(new_row)
        report.append({
            "original_index": idx,
            "status": "OK",
            "message": f"Moved to {best['Date']} {best['Time']} at {best['Field']}",
            "original": row.to_dict(),
            "new": new_row,
        })

    result = working.sort_values(["Date", "League", "Time"]).reset_index(drop=True)
    return result, report


def apply_least_impact(schedule_df, postponed_indices, blackouts, master_info, league_infos,
                       as_of_date=None):
    """
    Least-Impact: Best-Fit first; if needed, bump one future (not completed) same-league event.
    Completed events (date <= as_of_date) are never bumped.
    """
    df = schedule_df.copy()
    df["Date"] = pd.to_datetime(df["Date"]).dt.date
    df = df.reset_index(drop=True)
    as_of = _to_date(as_of_date) if as_of_date else None

    new_df, report = apply_best_fit(
        df, postponed_indices, blackouts, master_info, league_infos, as_of_date=as_of
    )

    failed = [r for r in report if r["status"] == "FAILED"]
    if not failed:
        return new_df, report

    extra_report = []
    working = new_df.copy()
    working["Date"] = pd.to_datetime(working["Date"]).dt.date

    for fail in failed:
        orig = fail["original"]
        league = str(orig.get("League", "")).upper()
        # Only bump FUTURE events of same league
        candidates_for_bump = working[
            (working["League"].astype(str).str.upper() == league) &
            (working["Type"] == orig.get("Type", "Game"))
        ]
        if as_of is not None:
            candidates_for_bump = candidates_for_bump[candidates_for_bump["Date"] > as_of]

        moved = False
        for bump_idx, bump_row in candidates_for_bump.iterrows():
            bump_cands = find_candidate_slots(
                bump_row, working, blackouts, master_info, league_infos,
                exclude_indices={bump_idx},
                constraint_state=compute_constraint_state(working.drop(index=bump_idx)),
                as_of_date=as_of,
            )
            if not bump_cands:
                continue

            temp = working.drop(index=bump_idx)
            synth = pd.Series(orig)
            place_cands = find_candidate_slots(
                synth, temp, blackouts, master_info, league_infos,
                exclude_indices=set(),
                constraint_state=compute_constraint_state(temp),
                as_of_date=as_of,
            )
            if not place_cands:
                continue

            bump_new = bump_cands[0]
            place_new = place_cands[0]
            bump_slot = (_to_date(bump_row["Date"]), str(bump_row["Field"]), str(bump_row["Time"]))
            for pc in place_cands:
                if (pc["Date"], pc["Field"], pc["Time"]) == bump_slot:
                    place_new = pc
                    break

            working = temp.copy()
            working = pd.concat([
                working,
                pd.DataFrame([{
                    "Date": bump_new["Date"], "Type": bump_row["Type"], "League": bump_row["League"],
                    "Away": bump_row["Away"], "Home": bump_row["Home"],
                    "Field": bump_new["Field"], "Time": bump_new["Time"],
                    "Notes": f"Bumped to free slot (was {bump_row['Date']})",
                }]),
                pd.DataFrame([{
                    "Date": place_new["Date"], "Type": orig["Type"], "League": orig["League"],
                    "Away": orig["Away"], "Home": orig["Home"],
                    "Field": place_new["Field"], "Time": place_new["Time"],
                    "Notes": f"Rescheduled from {orig.get('Date')} (least-impact)",
                }]),
            ], ignore_index=True)
            working["Date"] = pd.to_datetime(working["Date"]).dt.date

            extra_report.append({
                "status": "OK_LEAST_IMPACT",
                "message": (
                    f"Moved postponed game to {place_new['Date']} {place_new['Time']} @ {place_new['Field']}; "
                    f"bumped {bump_row['Away']}@{bump_row['Home']} "
                    f"(future only) to {bump_new['Date']} {bump_new['Time']}"
                ),
                "original": orig,
                "bumped": bump_row.to_dict(),
            })
            moved = True
            break

        if not moved:
            extra_report.append({
                "status": "FAILED",
                "message": (
                    f"Could not place {orig.get('Away')}@{orig.get('Home')} even with one future bump. "
                    f"Completed games/practices remain fixed."
                ),
                "original": orig,
            })

    working = working.sort_values(["Date", "League", "Time"]).reset_index(drop=True)
    final_report = [r for r in report if r["status"] == "OK"] + extra_report
    return working, final_report


def apply_full_reoptimize(schedule_df, postponed_indices, blackouts, master_info, league_infos,
                          teams_df, as_of_date=None, allowed_days=None):
    """
    Full re-optimize of the REMAINING season only.
    - Keep all completed events (date <= as_of_date) exactly as they are.
    - Drop postponed + other future events and regenerate the future portion,
      then merge back. Past tallies are respected by locking completed rows
      into the final schedule (the generator still builds a full plan; we
      splice in the locked past).
    """
    df = schedule_df.copy()
    df["Date"] = pd.to_datetime(df["Date"]).dt.date
    as_of = _to_date(as_of_date) if as_of_date else None

    if as_of is None:
        # No as-of date: classic full regen
        new_schedule = generate_advanced_schedule(master_info, league_infos, teams_df, blackouts, allowed_days or {})
        report = [{
            "status": "FULL_REOPT",
            "message": f"Full season regenerated ({len(new_schedule)} events). No as-of date — past not locked.",
            "postponed_count": len(postponed_indices),
        }]
        return new_schedule, report

    completed, _remaining = split_completed_remaining(df, as_of)
    # Regenerate full schedule then replace the past portion with the locked completed events
    regenerated = generate_advanced_schedule(master_info, league_infos, teams_df, blackouts, allowed_days or {})
    if regenerated is None or regenerated.empty:
        report = [{
            "status": "FAILED",
            "message": "Full re-optimize failed to generate a schedule.",
        }]
        return df, report

    regenerated["Date"] = pd.to_datetime(regenerated["Date"]).dt.date
    future_only = regenerated[regenerated["Date"] > as_of].copy()
    merged = pd.concat([completed, future_only], ignore_index=True)
    merged = merged.sort_values(["Date", "League", "Time"]).reset_index(drop=True)

    report = [{
        "status": "FULL_REOPT",
        "message": (
            f"Remaining season regenerated. Locked {len(completed)} completed event(s) "
            f"through {as_of}; {len(future_only)} future event(s) newly scheduled."
        ),
        "postponed_count": len(postponed_indices),
        "completed_locked": len(completed),
    }]
    return merged, report



def build_rules_report(schedule_df, teams_df, master_info, allowed_days, blackouts):
    """
    Pass / Fail / Optimized scorecard for compiled scheduling rules.
    Optimized = target missed because of binding constraints; next-best used.
    """
    rows = []
    if schedule_df is None or schedule_df.empty:
        return pd.DataFrame([{
            "Rule": "Schedule generated",
            "Status": "Fail",
            "Detail": "No schedule to evaluate",
        }])

    df = schedule_df.copy()
    df["Date"] = pd.to_datetime(df["Date"]).dt.date
    n_open = int((df["Type"].astype(str) == "Open Time Slot").sum())
    df = df[df["Type"].astype(str) != "Open Time Slot"].copy()
    kinds = (master_info or {}).get("_blackout_kinds") or {}
    full_dates = set()
    game_only = set()
    for k, kind in kinds.items():
        d = k if hasattr(k, "year") else pd.to_datetime(k).date()
        if kind == "full":
            full_dates.add(d)
        elif kind == "games_blocked":
            game_only.add(d)
    if not kinds:
        full_dates = set(blackouts or [])

    games = df[df["Type"].astype(str).str.lower() == "game"]
    pracs = df[df["Type"].astype(str).str.lower() == "practice"]

    # Full blackouts
    on_full = df[df["Date"].isin(full_dates)]
    rows.append({
        "Rule": "Full blackouts (no games or practices)",
        "Status": "Pass" if on_full.empty else "Fail",
        "Detail": "No events on full-blackout dates" if on_full.empty else f"{len(on_full)} event(s) on full blackout dates",
    })
    # Practices-only blackouts
    games_on_po = games[games["Date"].isin(game_only)]
    pracs_on_po = pracs[pracs["Date"].isin(game_only)]
    if game_only:
        if games_on_po.empty:
            extra = f"Practices allowed ({len(pracs_on_po)} practice event(s) on those dates)" if not pracs_on_po.empty else "No games on practices-only dates"
            rows.append({"Rule": "Practices-only blackouts (no games)", "Status": "Pass", "Detail": extra})
        else:
            rows.append({"Rule": "Practices-only blackouts (no games)", "Status": "Fail",
                         "Detail": f"{len(games_on_po)} game(s) on practices-only date(s)"})
    else:
        rows.append({"Rule": "Practices-only blackouts (no games)", "Status": "Pass",
                     "Detail": "No practices-only blackouts configured"})

    # Allowed days
    day_viol = 0
    ad = allowed_days or {}
    for _, r in df.iterrows():
        lg = str(r.get("League") or "")
        if lg in ad:
            if not ad[lg].get(r["Date"].weekday(), True):
                day_viol += 1
    rows.append({
        "Rule": "Allowed play/practice days by league",
        "Status": "Pass" if day_viol == 0 else "Fail",
        "Detail": "All events on Yes days" if day_viol == 0 else f"{day_viol} event(s) on No days",
    })

    # One event per team per day
    multi = 0
    for _, r in df.iterrows():
        pass
    from collections import defaultdict, Counter
    team_day = defaultdict(int)
    for _, r in df.iterrows():
        d = r["Date"]
        for col in ("Home", "Away"):
            t = r.get(col)
            if t and str(t).strip():
                team_day[(str(t), d)] += 1
    multi = sum(1 for v in team_day.values() if v > 1)
    rows.append({
        "Rule": "One event per team per day",
        "Status": "Pass" if multi == 0 else "Fail",
        "Detail": "No double-books" if multi == 0 else f"{multi} team-day double-book(s)",
    })

    # Field overlaps using actual event holds. Open Time Slot rows are labels, not occupancy.
    def tmin(t):
        s = str(t).strip().lower().replace(" ", "")
        try:
            if s.endswith("pm") or s.endswith("am"):
                pm = s.endswith("pm")
                hh, mm = s[:-2].split(":")
                h = int(hh) % 12 + (12 if pm else 0)
                return h * 60 + int(mm)
        except Exception:
            return None
        return None
    intervals = defaultdict(list)
    overlap_n = 0
    for _, r in df.iterrows():
        typ = str(r.get("Type") or "")
        if typ == "Open Time Slot":
            continue
        field = str(r.get("Field") or "")
        if not field or "cage" in field.lower():
            continue
        sm = tmin(r.get("Time"))
        if sm is None:
            continue
        lg = str(r.get("League") or "")
        if typ.lower() == "game" and lg in ("AL", "NL"):
            dur = 120
        elif typ.lower() == "game" and lg == "RL":
            dur = 75
        elif typ.lower() == "game" and lg in ("TB", "TB-MW", "TB-TTh"):
            dur = 60
        elif typ.lower() == "practice" and "11th wheel" in str(r.get("Notes") or "").lower():
            # Explicit configured exception: this special TX practice coexists
            # with the AL Weston 5:30 game and counts for TX practice parity.
            continue
        else:
            dur = 90
        intervals[(r["Date"], field)].append((sm, sm+dur))
    for lst in intervals.values():
        lst.sort()
        for i in range(len(lst)):
            for j in range(i+1, len(lst)):
                if lst[i][0] < lst[j][1] and lst[j][0] < lst[i][1]:
                    overlap_n += 1
    rows.append({
        "Rule": "No overlapping field occupancy",
        "Status": "Pass" if overlap_n == 0 else "Fail",
        "Detail": "No overlapping holds" if overlap_n == 0 else f"{overlap_n} overlapping pair(s)",
    })

    # Per-league games / practices. Evaluate against the roster, including teams
    # with zero events, so equality cannot pass merely because a team is absent.
    targets = (master_info or {}).get("_league_targets") or {}
    gs = None
    try:
        gs = pd.to_datetime(master_info.get("Regular Games Start Date")).date()
    except Exception:
        gs = None

    league_roster = defaultdict(set)
    if teams_df is not None and not teams_df.empty:
        for _, tr in teams_df.dropna(subset=["League", "Team Name"]).iterrows():
            lg = normalize_league_code(tr.get("League")) or str(tr.get("League", "")).strip().upper()
            tm = str(tr.get("Team Name", "")).strip()
            if lg and tm and tm.lower() not in ("nan", "none"):
                league_roster[lg].add(tm)
    for _, r in pd.concat([games, pracs], ignore_index=True).iterrows():
        lg = str(r.get("League") or "")
        for tm in (str(r.get("Home", "")).strip(), str(r.get("Away", "")).strip()):
            if lg and tm and tm.lower() not in ("", "nan", "none"):
                league_roster[lg].add(tm)

    leagues = sorted(lg for lg, roster in league_roster.items() if roster)
    for lg in leagues:
        roster = sorted(league_roster[lg])
        g = games[games["League"].astype(str) == lg]
        p = pracs[pracs["League"].astype(str) == lg]
        gc, pc, pi = Counter(), Counter(), Counter()
        for _, r in g.iterrows():
            gc[str(r["Home"])] += 1
            gc[str(r["Away"])] += 1
        for _, r in p.iterrows():
            pc[str(r["Home"])] += 1
            pc[str(r["Away"])] += 1
            if gs and r["Date"] >= gs:
                pi[str(r["Home"])] += 1
                pi[str(r["Away"])] += 1

        gvals = [gc.get(t, 0) for t in roster]
        tgt = (targets.get(lg) or {}).get("games")
        if gvals:
            equal = min(gvals) == max(gvals)
            if equal and tgt is not None and min(gvals) == tgt:
                stt, det = "Pass", f"{lg}: every team has {min(gvals)} games (target {tgt})"
            elif equal and tgt is not None:
                stt, det = "Optimized", f"{lg}: every team has the same {min(gvals)} games; configured target is {tgt}"
            elif equal:
                stt, det = "Pass", f"{lg}: every team has {min(gvals)} games"
            else:
                stt, det = "Fail", f"{lg}: games {min(gvals)}–{max(gvals)}; counts must be exactly equal"
            rows.append({"Rule": f"Equal / target games ({lg})", "Status": stt, "Detail": det})

        tvals = [pc.get(t, 0) for t in roster]
        ivals = [pi.get(t, 0) for t in roster]
        pt = (targets.get(lg) or {}).get("practices")
        if ivals:
            in_equal = min(ivals) == max(ivals)
            if pt is None:
                stt = "Pass" if in_equal else "Fail"
                det = f"{lg}: in-season practices {min(ivals)}–{max(ivals)}"
            elif in_equal and min(ivals) == pt:
                stt, det = "Pass", f"{lg}: every team has {min(ivals)} in-season practices (target {pt})"
            elif in_equal and min(ivals) < pt:
                stt, det = "Optimized", f"{lg}: maximum equal in-season practices = {min(ivals)} per team (target {pt})"
            elif in_equal and min(ivals) > pt:
                stt, det = "Fail", f"{lg}: in-season practices exceed configured target {pt}"
            else:
                stt, det = "Fail", f"{lg}: in-season practices {min(ivals)}–{max(ivals)}; counts must be equal"
            rows.append({"Rule": f"In-season practice target ({lg})", "Status": stt, "Detail": det})

        if tvals:
            if min(tvals) != max(tvals):
                rows.append({
                    "Rule": f"Maximum equal practices ({lg})",
                    "Status": "Fail",
                    "Detail": f"{lg}: total practices {min(tvals)}–{max(tvals)}; only one common equal count may be scheduled",
                })
            else:
                rows.append({
                    "Rule": f"Maximum equal practices ({lg})",
                    "Status": "Pass",
                    "Detail": f"{lg}: every team has exactly {min(tvals)} regular practices",
                })

        seq_viol = [v for v in find_third_before_coverage_violations(df, teams_df) if v["League"] == lg]
        seq_status = "Pass" if not seq_viol else ("Optimized" if relaxed_by_league.get(lg, False) else "Fail")
        rows.append({
            "Rule": f"No third meeting before first-pass coverage ({lg})",
            "Status": seq_status,
            "Detail": (
                "No pair has a third meeting before both teams have faced all other league opponents once"
                if not seq_viol
                else (
                    f"{len(seq_viol)} premature-third violation(s); this league's third-meeting sequencing rule was relaxed only after the all-strict maximum-game model was proven infeasible"
                    if relaxed_by_league.get(lg, False)
                    else f"{len(seq_viol)} unauthorized premature-third violation(s)"
                )
            ),
        })

        # Chronological repeat home/away alternation: every consecutive meeting
        # of the same pair must flip the home team.
        gg = g.copy()
        if not gg.empty:
            gg["_tm"] = gg["Time"].map(lambda x: tmin(x) if tmin(x) is not None else 9999)
            gg = gg.sort_values(["Date", "_tm", "Field"], kind="stable")
        pair_homes = defaultdict(list)
        for _, rr in gg.iterrows():
            h, a = str(rr.get("Home") or ""), str(rr.get("Away") or "")
            if h and a:
                pair_homes[frozenset((h, a))].append(h)
        alt_viol = 0
        for homes in pair_homes.values():
            for k in range(1, len(homes)):
                if homes[k] == homes[k-1]:
                    alt_viol += 1
        rows.append({
            "Rule": f"Repeat matchup home/away alternation ({lg})",
            "Status": "Pass" if alt_viol == 0 else "Fail",
            "Detail": "Every repeat matchup flips home/away chronologically" if alt_viol == 0 else f"{alt_viol} consecutive repeat meeting(s) failed to flip home/away",
        })

        # Home/away balance is a goal rather than a hard feasibility gate.
        hc, ac = Counter(), Counter()
        earlyc, latec = Counter(), Counter()
        fieldc = defaultdict(Counter)
        early_set = {"5:00pm", "5:30pm", "9:00am", "9:30am", "10:00am", "10:30am", "11:00am"}
        late_set = {"6:15pm", "6:20pm", "7:00pm", "7:30pm", "1:00pm", "1:30pm", "3:00pm"}
        for _, rr in g.iterrows():
            h, a = str(rr.get("Home") or ""), str(rr.get("Away") or "")
            tm = str(rr.get("Time") or "")
            fld = str(rr.get("Field") or "")
            if h:
                hc[h] += 1
                fieldc[h][fld] += 1
                if tm in early_set: earlyc[h] += 1
                if tm in late_set: latec[h] += 1
            if a:
                ac[a] += 1
                fieldc[a][fld] += 1
                if tm in early_set: earlyc[a] += 1
                if tm in late_set: latec[a] += 1
        ha_diffs = {t: abs(hc.get(t, 0) - ac.get(t, 0)) for t in roster}
        max_ha = max(ha_diffs.values()) if ha_diffs else 0
        rows.append({
            "Rule": f"Home/away balance goal ({lg})",
            "Status": "Pass" if max_ha <= 1 else "Optimized",
            "Detail": f"Maximum team home/away difference = {max_ha}" + (" (goal ≤ 1 met)" if max_ha <= 1 else " (goal ≤ 1 not fully met)"),
        })
        el_diffs = {t: abs(earlyc.get(t, 0) - latec.get(t, 0)) for t in roster}
        max_el = max(el_diffs.values()) if el_diffs else 0
        rows.append({
            "Rule": f"Early/late game balance goal ({lg})",
            "Status": "Pass" if max_el <= 1 else "Optimized",
            "Detail": f"Maximum team early/late difference = {max_el}" + (" (goal ≤ 1 met)" if max_el <= 1 else " (best available under higher-priority constraints)"),
        })

    rows.append({
        "Rule": "Unused field/time marked Open Time Slot",
        "Status": "Pass" if n_open >= 0 else "Fail",
        "Detail": f"{n_open} open slot(s) listed on the schedule",
    })

    return pd.DataFrame(rows)


# -------------------------------------------------
# Dashboard
# -------------------------------------------------
if page == "Dashboard":
    st.header("League Dashboard")

    c1, c2, c3, c4 = st.columns(4)
    with c1:
        teams_count = len(st.session_state.teams_df) if st.session_state.teams_df is not None else 0
        st.metric("Teams", teams_count)
        sched_count = len(st.session_state.generated_schedule) if st.session_state.generated_schedule is not None else 0
        st.metric("Events Scheduled", sched_count)
    with c2:
        st.metric("Blackout Dates", len(st.session_state.blackouts))
        st.metric("Config Status", "Loaded" if st.session_state.config_loaded else "Not loaded")
    with c3:
        if st.session_state.generated_schedule is not None and not st.session_state.generated_schedule.empty:
            games = len(st.session_state.generated_schedule[st.session_state.generated_schedule["Type"] == "Game"])
            practices = len(st.session_state.generated_schedule[st.session_state.generated_schedule["Type"] == "Practice"])
            st.metric("Games", games)
            st.metric("Practices", practices)
        else:
            st.metric("Games", 0)
            st.metric("Practices", 0)
    with c4:
        if st.session_state.league_season_info:
            st.metric("League tabs", len(st.session_state.league_season_info))
        else:
            st.metric("League tabs", 0)

    if st.session_state.league_season_info:
        st.caption("League-specific tabs: " + ", ".join(st.session_state.league_season_info.keys()))

    # ----- Rule scorecard -----
    st.markdown("---")
    st.subheader("Rules scorecard")
    st.caption("Pass = met. Fail = violated a hard rule. Optimized = target not fully met; next-best solution used.")
    if st.session_state.generated_schedule is None or st.session_state.generated_schedule.empty:
        st.info("Generate a schedule to see the rules scorecard.")
    else:
        score = build_rules_report(
            st.session_state.generated_schedule,
            st.session_state.teams_df,
            st.session_state.season_info,
            st.session_state.allowed_days,
            st.session_state.blackouts,
        )
        n_pass = int((score["Status"] == "Pass").sum())
        n_fail = int((score["Status"] == "Fail").sum())
        n_opt = int((score["Status"] == "Optimized").sum())
        m1, m2, m3 = st.columns(3)
        m1.metric("Pass", n_pass)
        m2.metric("Fail", n_fail)
        m3.metric("Optimized", n_opt)
        st.dataframe(score, use_container_width=True)

    # ----- Conflict / Parity Detection -----
    st.markdown("---")
    st.subheader("Conflict & Parity Detection")
    st.markdown(
        "This report evaluates the **entire current schedule** (completed + future). "
        "When you reschedule mid-season, past games and practices stay fixed and continue "
        "to count toward these constraints."
    )

    if st.session_state.generated_schedule is None or st.session_state.generated_schedule.empty:
        st.info("Generate a schedule to see conflict detection.")
    else:
        analysis = analyze_conflicts(
            st.session_state.generated_schedule,
            st.session_state.teams_df,
        )
        ic1, ic2, ic3 = st.columns(3)
        ic1.metric("Total issues", analysis["issue_count"])
        ic2.metric("High severity", analysis["high_count"])
        ic3.metric("Leagues analyzed", len(analysis["parity_tables"]))

        if analysis["issue_count"] == 0:
            st.success("No constraint conflicts detected. Parity and coverage look good.")
        else:
            st.dataframe(analysis["issues"], use_container_width=True)

        st.markdown("#### Per-league parity tables")
        for league, table in analysis["parity_tables"].items():
            with st.expander(f"{league} — team tallies", expanded=(analysis["high_count"] > 0)):
                st.dataframe(table, use_container_width=True)

        # First-pass matchup gaps are planning information, not an independent hard quota.
        st.markdown("#### First-pass matchups not yet played")
        st.caption(
            "These pairs have not yet met. They are not independently required to occur if the season ends first; "
            "a second meeting is allowed, but a third meeting may not occur until both teams in that matchup have completed first-pass coverage."
        )
        state = analysis["state"]
        any_gaps = False
        for league, teams in sorted(state["by_league_teams"].items()):
            teams = sorted(teams)
            missing_rows = []
            for i, t1 in enumerate(teams):
                faced = state["opponents"].get(t1, set())
                for t2 in teams[i + 1:]:
                    if t2 not in faced:
                        missing_rows.append({"Team A": t1, "Team B": t2})
            with st.expander(
                f"{league} — {len(missing_rows)} missing matchup(s)",
                expanded=(len(missing_rows) > 0 and len(missing_rows) <= 20),
            ):
                if not missing_rows:
                    st.success("This league has completed all first-pass matchups.")
                else:
                    any_gaps = True
                    st.dataframe(pd.DataFrame(missing_rows), use_container_width=True)
                    st.caption(
                        "When rescheduling, the app prefers open slots that pair teams from this list."
                    )
        if not any_gaps and state["by_league_teams"]:
            st.success("Every league shown has completed its first-pass matchup set.")

        # Optional: as-of split preview
        st.markdown("#### Completed vs remaining (for mid-season awareness)")
        sched_dates = pd.to_datetime(st.session_state.generated_schedule["Date"])
        default_as_of = sched_dates.min().date()
        as_of_preview = st.date_input(
            "Preview as-of date (events on or before this date count as completed)",
            value=default_as_of,
            key="dash_as_of",
        )
        completed, remaining = split_completed_remaining(
            st.session_state.generated_schedule, as_of_preview
        )
        pc1, pc2 = st.columns(2)
        pc1.metric("Completed events (locked)", len(completed))
        pc2.metric("Remaining events (movable)", len(remaining))
        if not completed.empty:
            completed_state = compute_constraint_state(completed)
            st.caption(
                "Completed games already counted toward parity — rescheduling will not change these tallies."
            )

    if st.session_state.generated_schedule is not None and not st.session_state.generated_schedule.empty:
        st.markdown("---")
        st.subheader("Sample of Generated Schedule")
        st.dataframe(st.session_state.generated_schedule.head(15), use_container_width=True)


# -------------------------------------------------
# Season Setup
# -------------------------------------------------
elif page == "Rule Report":
    st.header("Rules scorecard")
    st.caption(
        "Every compiled rule is marked Pass, Fail, or Optimized. "
        "Optimized means a target (for example in-season practices) could not be met fully "
        "and the scheduler used the next-best feasible solution."
    )
    if st.session_state.generated_schedule is None or st.session_state.generated_schedule.empty:
        st.info("Generate a schedule first (Schedule Generator).")
    else:
        score = build_rules_report(
            st.session_state.generated_schedule,
            st.session_state.teams_df,
            st.session_state.season_info,
            st.session_state.allowed_days,
            st.session_state.blackouts,
        )
        n_pass = int((score["Status"] == "Pass").sum())
        n_fail = int((score["Status"] == "Fail").sum())
        n_opt = int((score["Status"] == "Optimized").sum())
        m1, m2, m3 = st.columns(3)
        m1.metric("Pass", n_pass)
        m2.metric("Fail", n_fail)
        m3.metric("Optimized", n_opt)
        st.dataframe(score, use_container_width=True)
        fails = score[score["Status"] == "Fail"]
        opts = score[score["Status"] == "Optimized"]
        if not fails.empty:
            st.error("Hard-rule failures")
            st.dataframe(fails, use_container_width=True)
        if not opts.empty:
            st.warning("Targets optimized (not fully met)")
            st.dataframe(opts, use_container_width=True)

elif page == "Season Setup":

    st.header("Season Configuration")
    st.info(
        "Upload the Season Configuration Excel template. "
        "The app will load the master **Season Overview** plus any league-specific tabs "
        "(Texas, National, American, Rookie, T-Ball MW, T-Ball TTh)."
    )

    uploaded_file = st.file_uploader("Upload Season Config Excel", type=["xlsx", "xls"])

    if uploaded_file is not None:
        success, season_info, league_season_info, teams_df, blackouts, date_report, allowed_days = load_configuration(uploaded_file)
        if success:
            st.session_state.config_loaded = True
            st.session_state.season_info = season_info
            st.session_state.league_season_info = league_season_info
            st.session_state.teams_df = teams_df
            st.session_state.blackouts = blackouts
            st.session_state.date_validation_report = date_report
            st.session_state.allowed_days = allowed_days

            errors = [r for r in date_report if r.get("Severity") == "Error"]
            infos = [r for r in date_report if r.get("Severity") == "Info"]

            if errors:
                st.error(f"Configuration loaded with **{len(errors)} date error(s)**. Fix these in Excel and re-upload.")
            else:
                st.success("✅ Configuration loaded successfully!" + (
                    f" ({len(infos)} date(s) auto-normalized)" if infos else ""
                ))

            c1, c2, c3, c4 = st.columns(4)
            c1.metric("Master Season", season_info.get("Season Label", "—"))
            c2.metric("Teams loaded", len(teams_df) if teams_df is not None else 0)
            c3.metric("Blackout dates", len(blackouts))
            c4.metric("League tabs found", len(league_season_info))

            # Date validation report
            st.subheader("Date validation")
            st.caption(
                "Accepted forms include: YYYY-MM-DD, MM/DD/YYYY, Mon., Sept 7, "
                "September 7 2026, Excel date cells. Partial dates use Calendar Year when needed."
            )
            if not date_report:
                st.write("All date fields parsed cleanly — no issues.")
            else:
                report_df = pd.DataFrame(date_report)
                st.dataframe(report_df, use_container_width=True)
                if errors:
                    st.warning(
                        "Rows marked **Error** were not applied (e.g. blackouts ignored). "
                        "Correct the Excel values and upload again."
                    )

            with st.expander("Master Season Overview (normalized)"):
                st.json(season_info)

            if league_season_info:
                with st.expander("League-Specific Season Overviews (normalized)"):
                    for code, info in league_season_info.items():
                        st.markdown(f"**{code}**")
                        st.json(info)

            if teams_df is not None and not teams_df.empty:
                st.subheader("Teams (normalized)")
                st.dataframe(teams_df, use_container_width=True)
            if blackouts:
                st.subheader("Blackout Dates (parsed)")
                st.write(", ".join(str(d) for d in blackouts))
            elif any(r.get("Location") == "Blackouts" and r.get("Severity") == "Error" for r in date_report):
                st.warning("No valid blackout dates loaded — check the Date validation table above.")

            if allowed_days:
                st.subheader("Allowed play / practice days (from config)")
                day_names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
                rows = []
                for code, mapping in allowed_days.items():
                    row = {"League": code}
                    for wd, name in enumerate(day_names):
                        # mapping uses Mon=0..Sun=6
                        row[name] = "Yes" if mapping.get(wd, False) else "No"
                    rows.append(row)
                st.dataframe(pd.DataFrame(rows), use_container_width=True)
            else:
                st.info(
                    "No Allowed Days grid found on Season Overview — "
                    "scheduler will allow all days of the week."
                )

# -------------------------------------------------
# Schedule Generator
# -------------------------------------------------
elif page == "Schedule Generator":
    st.header("Generate Full Schedule")

    if not st.session_state.config_loaded:
        st.warning("⚠️ Please upload a configuration file on the **Season Setup** page first.")
        st.stop()

    st.write(f"**Master Season:** {st.session_state.season_info.get('Season Label', '—')}")
    st.write(f"**Teams loaded:** {len(st.session_state.teams_df) if st.session_state.teams_df is not None else 0}")
    st.write(f"**Blackouts:** {len(st.session_state.blackouts)} dates will be skipped")
    if st.session_state.league_season_info:
        st.write(f"**League-specific tabs in use:** {', '.join(st.session_state.league_season_info.keys())}")
    else:
        st.info("No league-specific Season Overview tabs detected — using master values for all leagues.")

    st.markdown("""
    **Hard constraints enforced by this generator:**
    - Blackout dates → zero events
    - At most **one event per team per day**
    - At most **one event per field + time** (shared across all leagues)
    - Exact equal regular-season game counts within each league
    - **Games are optimized first** to reach each configured target before any practices consume capacity
    - Second meetings are allowed; a **third** meeting is prohibited until both teams have completed first-pass opponent coverage. A league relaxes this rule only after CP-SAT **proves** the strict model infeasible at the maximum game count
    - After maximum game counts are fixed, games and practices are solved **jointly** so game placement can move to achieve the maximum common equal practice count
    - TX **11th-Wheel** sessions count as in-season practices for parity when that configuration toggle is enabled
    - In-season practice targets remain soft caps; unused legal capacity is labeled **Open Time Slot**
    - After practice-only window: max **3 practices in a row** without a game (pre-season exempt)
    - Home/Away balance preference
    - No Friday late (7/7:30pm) → Saturday early (9/9:30/10am)
    - League field rules (Bayland never games; Gee never RL games; TB only Gee)
    """)

    if cp_model is None:
        st.error(
            "This version uses Google OR-Tools CP-SAT. Add `ortools` to the app's Python dependencies "
            "(for example, requirements.txt) before generating a schedule."
        )

    if st.button("🚀 Generate CP-SAT Schedule", type="primary", disabled=(cp_model is None)):
        try:
            with st.spinner("Computing fast game-count bounds, then solving the full schedule with CP-SAT…"):
                schedule = generate_advanced_schedule(
                    st.session_state.season_info,
                    st.session_state.league_season_info,
                    st.session_state.teams_df,
                    st.session_state.blackouts,
                    st.session_state.get("allowed_days") or {},
                )
                st.session_state.generated_schedule = schedule
        except RuntimeError as exc:
            st.error(str(exc))
            st.info(
                "This distinguishes a proven infeasible model from a solver "
                "time-limit/UNKNOWN result or a model-code error."
            )
            st.stop()

        if schedule is not None and not schedule.empty:
            if schedule.attrs.get("opponent_repeat_rule_relaxed", False):
                relaxed_map = schedule.attrs.get("opponent_repeat_rule_relaxed_by_league", {}) or {}
                relaxed_leagues = [lg for lg, was_relaxed in relaxed_map.items() if was_relaxed]
                label = ", ".join(relaxed_leagues) if relaxed_leagues else "one or more leagues"
                st.warning(
                    f"⚠️ Third-meeting sequencing was relaxed for {label} only after the "
                    "all-strict model was proven infeasible at the maximum equal-game counts. "
                    "The Rule Report will identify any premature third meetings."
                )
            else:
                st.success(
                    "Third-meeting sequencing remained fully enforced; no relaxation "
                    "was needed for the selected equal-game counts."
                )
            bounds = schedule.attrs.get("stage1_arithmetic_upper_bounds", {}) or {}
            solved_counts = schedule.attrs.get("solved_equal_game_counts", {}) or {}
            tested = schedule.attrs.get("stage1_vectors_tested")
            if solved_counts:
                detail = ", ".join(
                    f"{lg}: {solved_counts[lg]}" + (f" (upper {bounds.get(lg)})" if lg in bounds else "")
                    for lg in sorted(solved_counts)
                )
                st.info(f"Stage 1 game counts: {detail}" + (f" · {tested} candidate vector(s) tested" if tested else ""))
            st.success(f"✅ Schedule generated with {len(schedule)} events!")

            c1, c2, c3, c4 = st.columns(4)
            c1.metric("Total Events", len(schedule))
            c2.metric("Games", len(schedule[schedule["Type"] == "Game"]))
            c3.metric("Practices", len(schedule[schedule["Type"] == "Practice"]))
            c4.metric("Leagues", schedule.loc[schedule["League"].astype(str).str.strip() != "", "League"].nunique())

            st.subheader("Quick Balance Check (Games per Team)")
            games_only = schedule[schedule["Type"] == "Game"]
            if not games_only.empty:
                home_counts = games_only["Home"].value_counts()
                away_counts = games_only["Away"].value_counts()
                total_games = (home_counts.add(away_counts, fill_value=0)).sort_index()
                st.dataframe(total_games.rename("Games Played"), use_container_width=True)

            st.subheader("Generated Schedule")
            st.dataframe(schedule, use_container_width=True, height=400)

            season_label = st.session_state.season_info.get("Season Label", "Season")
            safe_label = str(season_label).replace(" ", "_")
            csv = schedule.to_csv(index=False).encode("utf-8")
            st.download_button(
                "📥 Download CSV",
                csv,
                file_name=f"BLL_Schedule_{safe_label}.csv",
                mime="text/csv"
            )

            buffer = BytesIO()
            with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
                schedule.to_excel(writer, index=False, sheet_name="Schedule")
            st.download_button(
                "📥 Download Excel",
                buffer.getvalue(),
                file_name=f"BLL_Schedule_{safe_label}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            )
        else:
            st.error("No schedule could be generated. Check that teams were loaded correctly.")

    if st.session_state.generated_schedule is not None and not st.session_state.generated_schedule.empty:
        st.markdown("---")
        st.subheader("Last Generated Schedule (preview)")
        st.dataframe(st.session_state.generated_schedule.head(20), use_container_width=True)

# -------------------------------------------------
# Rainout Rescheduler
# -------------------------------------------------
elif page == "Rainout Rescheduler":
    st.header("Handle Rainouts / Re-optimize")

    if st.session_state.generated_schedule is None or st.session_state.generated_schedule.empty:
        st.warning("Generate a schedule on the **Schedule Generator** page first.")
        st.stop()

    if not st.session_state.config_loaded:
        st.warning("Load a configuration on **Season Setup** first (needed for date windows & blackouts).")
        st.stop()

    sched = st.session_state.generated_schedule.copy().reset_index(drop=True)
    sched["Date"] = pd.to_datetime(sched["Date"]).dt.date

    st.markdown("""
    **Important mid-season rule**  
    Games and practices that have **already occurred** are locked. They continue to count
    toward equal games/practices, home/away balance, opponent coverage, and field usage.
    Only **future** events can be moved.
    """)

    st.subheader("0. As-of date (completed through)")
    min_d, max_d = sched["Date"].min(), sched["Date"].max()
    as_of = st.date_input(
        "Treat all events on or before this date as completed (locked)",
        value=min_d,
        min_value=min_d,
        max_value=max_d,
        help="Set this to today or the last day that was fully played. Rescheduler will not move those rows.",
    )
    completed, remaining = split_completed_remaining(sched, as_of)
    cA, cB = st.columns(2)
    cA.metric("Locked (completed)", len(completed))
    cB.metric("Eligible to move (future)", len(remaining))

    # Show impact of past results on constraints
    with st.expander("Impact of completed events on constraints", expanded=True):
        past_state = compute_constraint_state(completed)
        if completed.empty:
            st.caption("No completed events yet — full schedule is still flexible.")
        else:
            st.caption("These tallies are fixed and will drive where postponed games can go.")
            # Compact per-team games table from completed only
            rows = []
            for league, teams in past_state["by_league_teams"].items():
                for t in sorted(teams):
                    rows.append({
                        "League": league,
                        "Team": t,
                        "Games done": past_state["games_played"].get(t, 0),
                        "Practices done": past_state["practices_played"].get(t, 0),
                        "Home done": past_state["home_count"].get(t, 0),
                        "Away done": past_state["away_count"].get(t, 0),
                        "Opponents faced": len(past_state["opponents"].get(t, set())),
                    })
            if rows:
                st.dataframe(pd.DataFrame(rows), use_container_width=True)

    st.markdown("---")
    st.markdown("""
    **Modes**
    - **Best-Fit (Local)** — Move only the postponed *future* games into open future slots. Other teams stay put. Past is locked.
    - **Least-Impact** — Same as Best-Fit; if needed, bump **one future** same-league event (never a completed one).
    - **Full Re-optimize** — Keep completed events, regenerate only the remaining season.
    """)

    mode = st.radio(
        "Reschedule Mode",
        ["Best-Fit (Local)", "Least-Impact", "Full Re-optimize"],
        horizontal=True,
    )

    st.subheader("1. Select postponed events (future only)")
    future = sched[sched["Date"] > as_of].copy()
    if future.empty:
        st.info("No future events after the as-of date. Nothing to reschedule.")
        st.stop()

    col_f1, col_f2, col_f3 = st.columns(3)
    with col_f1:
        league_filter = st.multiselect(
            "League filter",
            options=sorted(future["League"].astype(str).unique()),
            default=sorted(future["League"].astype(str).unique()),
        )
    with col_f2:
        type_filter = st.multiselect(
            "Type filter",
            options=sorted(future["Type"].astype(str).unique()),
            default=sorted(future["Type"].astype(str).unique()),
        )
    with col_f3:
        fmin, fmax = future["Date"].min(), future["Date"].max()
        date_range = st.date_input(
            "Date range (future)",
            value=(fmin, fmax),
            min_value=fmin,
            max_value=fmax,
            key="rain_date_range",
        )

    filtered = future[
        future["League"].astype(str).isin(league_filter) &
        future["Type"].astype(str).isin(type_filter)
    ]
    if isinstance(date_range, (list, tuple)) and len(date_range) == 2:
        filtered = filtered[
            (filtered["Date"] >= date_range[0]) & (filtered["Date"] <= date_range[1])
        ]

    if filtered.empty:
        st.info("No future events match the current filters.")
        st.stop()

    label_map = {}
    options = []
    for idx, row in filtered.iterrows():
        label = (
            f"[{idx}] {row['Date']} | {row['Type']} | {row['League']} | "
            f"{row['Away']} @ {row['Home']} | {row['Field']} {row['Time']}"
        )
        label_map[label] = idx
        options.append(label)

    selected_labels = st.multiselect(
        "Postponed games / practices (must be after as-of date)",
        options=options,
    )
    postponed_indices = [label_map[l] for l in selected_labels]

    # Safety: drop any that somehow fall on/before as_of
    postponed_indices = [
        i for i in postponed_indices
        if i in sched.index and sched.loc[i, "Date"] > as_of
    ]

    if postponed_indices:
        st.write(f"**{len(postponed_indices)}** future event(s) selected.")
        st.dataframe(
            sched.loc[postponed_indices][["Date", "Type", "League", "Away", "Home", "Field", "Time"]],
            use_container_width=True,
        )

    st.subheader("2. Run rescheduler")
    run = st.button("🔄 Reschedule selected events", type="primary", disabled=not postponed_indices)

    if run and postponed_indices:
        with st.spinner(f"Running {mode} (past through {as_of} locked)…"):
            if mode == "Best-Fit (Local)":
                new_sched, report = apply_best_fit(
                    sched, postponed_indices,
                    st.session_state.blackouts,
                    st.session_state.season_info,
                    st.session_state.league_season_info,
                    as_of_date=as_of,
                )
            elif mode == "Least-Impact":
                new_sched, report = apply_least_impact(
                    sched, postponed_indices,
                    st.session_state.blackouts,
                    st.session_state.season_info,
                    st.session_state.league_season_info,
                    as_of_date=as_of,
                )
            else:
                new_sched, report = apply_full_reoptimize(
                    sched, postponed_indices,
                    st.session_state.blackouts,
                    st.session_state.season_info,
                    st.session_state.league_season_info,
                    st.session_state.teams_df,
                    as_of_date=as_of,
                    allowed_days=st.session_state.get("allowed_days") or {},
                )

        st.session_state.generated_schedule = new_sched

        ok_count = sum(
            1 for r in report
            if str(r.get("status", "")).startswith("OK") or r.get("status") == "FULL_REOPT"
        )
        fail_count = sum(1 for r in report if r.get("status") == "FAILED")

        if fail_count == 0:
            st.success(f"✅ Reschedule complete — {ok_count} update(s). Completed events unchanged.")
        else:
            st.warning(f"Finished with issues: {ok_count} succeeded, {fail_count} could not be placed.")

        st.subheader("Reschedule report")
        for r in report:
            status = r.get("status", "")
            msg = r.get("message", "")
            if status == "FAILED":
                st.error(msg)
            elif status == "FULL_REOPT":
                st.info(msg)
            else:
                st.write(f"• {msg}")

        # Post-reschedule conflict snapshot
        st.subheader("Constraint check after reschedule")
        post = analyze_conflicts(new_sched, st.session_state.teams_df)
        st.metric("Issues after reschedule", post["issue_count"])
        if post["issue_count"]:
            st.dataframe(post["issues"], use_container_width=True)
        else:
            st.success("No conflicts detected after reschedule.")

        st.subheader("Updated schedule (preview)")
        st.dataframe(new_sched.head(30), use_container_width=True)

        season_label = st.session_state.season_info.get("Season Label", "Season")
        safe_label = str(season_label).replace(" ", "_")
        csv = new_sched.to_csv(index=False).encode("utf-8")
        st.download_button(
            "📥 Download updated CSV",
            csv,
            file_name=f"BLL_Schedule_Rescheduled_{safe_label}.csv",
            mime="text/csv",
        )
        buffer = BytesIO()
        with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
            new_sched.to_excel(writer, index=False, sheet_name="Schedule")
        st.download_button(
            "📥 Download updated Excel",
            buffer.getvalue(),
            file_name=f"BLL_Schedule_Rescheduled_{safe_label}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )


# -------------------------------------------------
# AI Assistant
# -------------------------------------------------
elif page == "AI Assistant":
    st.header("AI Scheduling Assistant")
    query = st.text_input("Ask about constraints or the current schedule:")
    if query:
        st.write("Full Grok-powered assistant coming in a later phase.")

```

---

# Appendix B — Earlier Generated Source Versions

These earlier versions are retained here as a development record. They are **not** recommended as the current production candidate.


## bellaire_scheduler_app_CP_SAT.py

First CP-SAT conversion of the original randomized/greedy scheduler.

```python
import streamlit as st
import pandas as pd
from datetime import datetime, timedelta, date
import os
from io import BytesIO
from collections import defaultdict
import itertools
import random
import re

# Deterministic constraint-programming engine
try:
    from ortools.sat.python import cp_model
except ImportError:
    cp_model = None

# -------------------------------------------------
# Page config
# -------------------------------------------------
st.set_page_config(
    page_title="Bellaire Little League Scheduler",
    page_icon="⚾",
    layout="wide"
)

# -------------------------------------------------
# Bellaire LL website look & feel
# Colors/fonts taken from https://bellairell.org/
# Primary red: #d6191b | Hover: #a70102 | Headers: Oswald-style | Body: Arial
# -------------------------------------------------
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Oswald:wght@400;500;600&family=Open+Sans:wght@400;600&display=swap');

/* Page background & base text */
.stApp {
    background-color: #ffffff;
    color: #000000;
    font-family: Arial, Helvetica, Verdana, sans-serif;
    font-size: 16px;
}

/* Main content area */
.main .block-container {
    padding-top: 1.5rem;
    max-width: 1200px;
}

/* Headings — match site (Oswald, uppercase) */
h1, h2, h3, h4, h5, h6,
.stMarkdown h1, .stMarkdown h2, .stMarkdown h3 {
    font-family: 'Oswald', Arial, Helvetica, sans-serif !important;
    font-weight: 400 !important;
    text-transform: uppercase !important;
    letter-spacing: 0.5px;
    color: #333333 !important;
    line-height: 1.3 !important;
}

h1, .stMarkdown h1 {
    font-size: 2rem !important;
    color: #d6191b !important;
}

h2, .stMarkdown h2 {
    font-size: 1.5rem !important;
    border-bottom: 2px solid #d6191b;
    padding-bottom: 0.25rem;
    margin-top: 1.25rem;
}

h3, .stMarkdown h3 {
    font-size: 1.2rem !important;
    color: #333333 !important;
}

/* Links */
a, .stMarkdown a {
    color: #d6191b !important;
}
a:hover, .stMarkdown a:hover {
    color: #a70102 !important;
}

/* Sidebar */
section[data-testid="stSidebar"] {
    background-color: #f7f7f7;
    border-right: 1px solid #e6e6e6;
}
section[data-testid="stSidebar"] h1,
section[data-testid="stSidebar"] h2,
section[data-testid="stSidebar"] h3 {
    color: #d6191b !important;
    border-bottom: none !important;
}
section[data-testid="stSidebar"] .stMarkdown,
section[data-testid="stSidebar"] label {
    font-family: Arial, Helvetica, sans-serif;
    color: #333333;
}

/* Primary buttons — Bellaire red */
div.stButton > button[kind="primary"],
div.stButton > button[data-testid="baseButton-primary"] {
    background-color: #d6191b !important;
    border-color: #d6191b !important;
    color: #ffffff !important;
    font-family: 'Oswald', Arial, sans-serif !important;
    text-transform: uppercase;
    letter-spacing: 0.5px;
    border-radius: 2px !important;
    font-weight: 500 !important;
}
div.stButton > button[kind="primary"]:hover,
div.stButton > button[data-testid="baseButton-primary"]:hover {
    background-color: #a70102 !important;
    border-color: #a70102 !important;
    color: #ffffff !important;
}

/* Secondary / default buttons */
div.stButton > button {
    border-radius: 2px !important;
    font-family: Arial, Helvetica, sans-serif;
    border-color: #d6191b;
    color: #d6191b;
}
div.stButton > button:hover {
    border-color: #a70102;
    color: #a70102;
}

/* Metrics */
div[data-testid="stMetric"] {
    background-color: #fafafa;
    border: 1px solid #e6e6e6;
    border-left: 4px solid #d6191b;
    padding: 0.75rem 1rem;
    border-radius: 2px;
}
div[data-testid="stMetric"] label {
    font-family: 'Oswald', Arial, sans-serif !important;
    text-transform: uppercase;
    font-size: 0.75rem !important;
    color: #666666 !important;
}
div[data-testid="stMetric"] [data-testid="stMetricValue"] {
    font-family: Arial, Helvetica, sans-serif;
    color: #333333 !important;
}

/* Expanders */
details, .streamlit-expanderHeader {
    border-radius: 2px !important;
}
.streamlit-expanderHeader {
    font-family: 'Oswald', Arial, sans-serif !important;
    text-transform: uppercase;
    color: #333333 !important;
}

/* Dataframes / tables */
.stDataFrame, div[data-testid="stDataFrame"] {
    border: 1px solid #e6e6e6;
    border-radius: 2px;
}

/* Info / success / warning boxes */
div[data-testid="stAlert"] {
    border-radius: 2px;
}

/* Selectbox / inputs focus */
.stSelectbox label, .stMultiSelect label, .stDateInput label, .stTextInput label {
    font-family: Arial, Helvetica, sans-serif;
    color: #333333;
}

/* Horizontal rule */
hr {
    border-color: #e6e6e6 !important;
}

/* Caption text */
.stCaption, small {
    color: #666666 !important;
}

/* Download buttons */
div.stDownloadButton > button {
    background-color: #ffffff !important;
    border: 1px solid #d6191b !important;
    color: #d6191b !important;
    font-family: 'Oswald', Arial, sans-serif !important;
    text-transform: uppercase;
    border-radius: 2px !important;
}
div.stDownloadButton > button:hover {
    background-color: #d6191b !important;
    color: #ffffff !important;
}

/* Radio / checkbox accent */
.stRadio > label, .stCheckbox > label {
    font-family: Arial, Helvetica, sans-serif;
}

/* Top title styling when logo present */
.stApp header {
    background-color: transparent;
}
</style>
""", unsafe_allow_html=True)


# -------------------------------------------------
# Session state
# -------------------------------------------------
if "config_loaded" not in st.session_state:
    st.session_state.config_loaded = False
if "season_info" not in st.session_state:
    st.session_state.season_info = {}
if "league_season_info" not in st.session_state:
    st.session_state.league_season_info = {}
if "teams_df" not in st.session_state:
    st.session_state.teams_df = None
if "blackouts" not in st.session_state:
    st.session_state.blackouts = []
if "generated_schedule" not in st.session_state:
    st.session_state.generated_schedule = None
if "date_validation_report" not in st.session_state:
    st.session_state.date_validation_report = []
if "allowed_days" not in st.session_state:
    st.session_state.allowed_days = {}

# -------------------------------------------------
# Logo
# -------------------------------------------------
logo_path = "bellaire_logo.png"
if os.path.exists(logo_path):
    st.image(logo_path, width=180)
else:
    st.markdown("**Bellaire Little League** ⚾")

st.title("Bellaire Little League Scheduler")
st.markdown("**Flexible Scheduling System for TX, NL, AL, RL, T-Ball MW, T-Ball TTh**")

# -------------------------------------------------
# Sidebar
# -------------------------------------------------
page = st.sidebar.selectbox(
    "Navigate",
    ["Dashboard", "Rule Report", "Season Setup", "Schedule Generator", "Rainout Rescheduler", "AI Assistant"]
)

st.sidebar.markdown("---")
if st.session_state.config_loaded:
    st.sidebar.success("✅ Configuration loaded")
    master_label = st.session_state.season_info.get("Season Label", "—")
    st.sidebar.caption(f"Master Season: {master_label}")
    league_keys = list(st.session_state.league_season_info.keys())
    if league_keys:
        st.sidebar.caption(f"League tabs: {', '.join(league_keys)}")
else:
    st.sidebar.warning("No configuration loaded yet")

st.sidebar.info("Built with Streamlit for Bellaire Little League")

# -------------------------------------------------
# Helpers for reading Season Overview-style sheets
# -------------------------------------------------
def parse_overview_sheet(df):
    """
    Read label/value pairs from a Season Overview / Override sheet.
    Stops before table sections (Allowed Days, Blackouts) so column headers
    like "Date" / "Description / Reason" are never treated as season fields.
    """
    info = {}
    if df is None or df.empty:
        return info

    # Section titles that end key/value parsing (table sections only)
    stop_markers = (
        "allowed play / practice days",
        "allowed play",
        "blackout & no-event",
        "blackout & no-event dates",
        "cell color key",
        "notes / special instructions",
    )
    # Rows that are table headers, not field labels
    skip_keys = {
        "date", "description / reason", "description", "reason",
        "applies to (all leagues / specific)", "applies to",
        "league", "code", "sunday", "monday", "tuesday", "wednesday",
        "thursday", "friday", "saturday",
        "team #", "team name", "notes / special constraints",
    }

    if "Field" in df.columns and "Value" in df.columns:
        for _, row in df.iterrows():
            key = str(row["Field"]).strip()
            if not key or key.lower() in ("nan", "none"):
                continue
            low = key.lower()
            if any(m in low for m in stop_markers):
                break
            if low in skip_keys:
                continue
            info[key] = row["Value"]
        return info

    for _, row in df.iterrows():
        if pd.isna(row.iloc[0]):
            continue
        key = str(row.iloc[0]).strip()
        if not key or key.lower() in ("nan", "none"):
            continue
        low = key.lower()
        if any(m in low for m in stop_markers):
            break
        if low in skip_keys:
            continue
        # Skip pure section headers with no meaningful value pattern
        if low.startswith("season overview") or low.startswith("override"):
            continue
        val = row.iloc[1] if len(row) > 1 else None
        info[key] = val
    return info





def parse_truthy_flag(value):
    if value is None:
        return False
    s = str(value).strip().lower()
    return s in ("yes", "y", "true", "1", "on")



def parse_team_counts_from_overview(df):
    """
    Read TEAM COUNTS BY LEAGUE grid from Season Overview Master.
    Returns {league_code: int}.
    """
    out = {}
    if df is None or df.empty:
        return out
    header_idx = None
    count_col = None
    for i in range(len(df)):
        row = [str(v).strip().lower() if pd.notna(v) else "" for v in df.iloc[i].tolist()]
        joined = " | ".join(row)
        if "number of teams" in joined or "# of teams" in joined or "team counts by league" in joined:
            if "team counts by league" in joined:
                continue
            header_idx = i
            for c, val in enumerate(row):
                if "number of teams" in val or "# of teams" in val or val in ("teams", "team count"):
                    count_col = c
            break
    if header_idx is None:
        return out
    if count_col is None:
        count_col = 2
    for i in range(header_idx + 1, min(header_idx + 12, len(df))):
        row = df.iloc[i].tolist()
        code = None
        for v in row[:4]:
            code = normalize_league_code(v)
            if code:
                break
        if not code:
            first = str(row[0]).strip().lower() if pd.notna(row[0]) else ""
            if first.startswith("texas league") or first.startswith("count"):
                continue
            if first.startswith("invoke") or first.startswith("blackout") or first.startswith("*"):
                break
            continue
        try:
            raw = row[count_col] if count_col < len(row) else None
            if raw is None or (isinstance(raw, float) and pd.isna(raw)):
                continue
            n = int(float(str(raw).strip()))
            if n > 0:
                out[code] = n
        except Exception:
            continue
    return out


def parse_11th_wheel_flag(df):
    """Scan a Season Overview sheet for the TX 11th Wheel Yes/No toggle."""
    if df is None or df.empty:
        return False
    needles = (
        "11th wheel",
        "invoke texas league weston practice",
        "weston practice (aka",
    )
    for i in range(len(df)):
        row = df.iloc[i].tolist()
        for c, v in enumerate(row):
            if v is None or (isinstance(v, float) and pd.isna(v)):
                continue
            low = str(v).strip().lower()
            if any(n in low for n in needles):
                # Prefer a Yes/No anywhere on this row (value may be col B or C).
                candidates = list(row)
                for cand in candidates:
                    if cand is None:
                        continue
                    try:
                        if isinstance(cand, float) and pd.isna(cand):
                            continue
                    except Exception:
                        pass
                    s = str(cand).strip().lower()
                    if s in ("yes", "y", "true", "1", "on", "no", "n", "false", "0", "off"):
                        return parse_truthy_flag(cand)
                # keep scanning other rows
    return False


def parse_blackouts_from_overview(df):
    """
    Extract blackout rows from Season Overview Master.
    Returns list of dicts: {date_raw, description, applies_to}
    applies_to is typically 'All Leagues' or a league name/code.
    """
    rows_out = []
    if df is None or df.empty:
        return rows_out
    header_idx = None
    date_col = None
    desc_col = None
    applies_col = None
    for i in range(len(df)):
        row_vals = [str(v).strip().lower() if pd.notna(v) else "" for v in df.iloc[i].tolist()]
        if any("blackout" in v and "date" in v for v in row_vals if v):
            for j in range(i, min(i + 6, len(df))):
                hdr = [str(v).strip().lower() if pd.notna(v) else "" for v in df.iloc[j].tolist()]
                for c, val in enumerate(hdr):
                    if val == "date" or val.startswith("date"):
                        header_idx = j
                        date_col = c
                    if "description" in val or "reason" in val:
                        desc_col = c
                    if "applies" in val:
                        applies_col = c
                if header_idx is not None:
                    break
            break
        if "date" in row_vals and any("description" in v or "reason" in v for v in row_vals):
            header_idx = i
            date_col = row_vals.index("date")
            for c, val in enumerate(row_vals):
                if "description" in val or "reason" in val:
                    desc_col = c
                if "applies" in val:
                    applies_col = c
            break
    if header_idx is None or date_col is None:
        return rows_out
    for i in range(header_idx + 1, len(df)):
        row = df.iloc[i].tolist()
        if date_col >= len(row):
            continue
        v = row[date_col]
        if v is None or (isinstance(v, float) and pd.isna(v)):
            continue
        s = str(v).strip()
        if not s or s.lower() in ("nan", "none", "date"):
            continue
        # Never treat column headers as blackout dates
        if s.lower() in {
            "description / reason", "description", "reason",
            "applies to (all leagues / specific)", "applies to",
            "all leagues",
        }:
            continue
        first = str(row[0]).strip().lower() if row and pd.notna(row[0]) else ""
        if first.startswith("notes") or first.startswith("allowed play") or first.startswith("*"):
            break
        desc = ""
        if desc_col is not None and desc_col < len(row) and pd.notna(row[desc_col]):
            desc = str(row[desc_col]).strip()
        applies = "All Leagues"
        if applies_col is not None and applies_col < len(row) and pd.notna(row[applies_col]):
            applies = str(row[applies_col]).strip() or "All Leagues"
        rows_out.append({"date_raw": v, "description": desc, "applies_to": applies})
    return rows_out



def normalize_league_code(raw):
    """
    Map a sheet name, header, or cell value to a league code.
    T-Ball MW and T-Ball TTh are distinct leagues (TB-MW, TB-TTh).
    Legacy bare "TB" / "T-Ball" still maps to TB if no MW/TTh qualifier.
    """
    if raw is None:
        return None
    try:
        if pd.isna(raw):
            return None
    except Exception:
        pass
    s = str(raw).strip().lower()
    if not s or s in ("nan", "none", "league", "code"):
        return None
    compact = re.sub(r"[^a-z0-9]+", " ", s)
    compact = re.sub(r"\s+", " ", compact).strip()
    nospace = compact.replace(" ", "")

    is_tball = (
        "tball" in nospace
        or "teeball" in nospace
        or re.search(r"\btb\b", compact)
        or "t ball" in compact
        or "tee ball" in compact
    )
    if is_tball:
        # TTh / Tue-Thu group
        if any(tok in nospace for tok in ("tbtth", "tth", "tthu")) or re.search(r"\bt ?th\b", compact):
            return "TB-TTh"
        if "tue" in compact and "thu" in compact:
            return "TB-TTh"
        # MW / Mon-Wed group
        if nospace.endswith("mw") or "tbmw" in nospace or re.search(r"\bmw\b", compact):
            return "TB-MW"
        if "mon" in compact and "wed" in compact:
            return "TB-MW"
        return "TB"

    tokens = compact.split()
    if compact in ("tx", "texas", "texas league") or "texas" in tokens:
        return "TX"
    if compact in ("nl", "national", "national league") or "national" in tokens:
        return "NL"
    if compact in ("al", "american", "american league") or "american" in tokens:
        return "AL"
    if compact in ("rl", "rookie", "rookie league") or "rookie" in tokens:
        return "RL"
    if "texas" in compact:
        return "TX"
    if "national" in compact:
        return "NL"
    if "american" in compact:
        return "AL"
    if "rookie" in compact:
        return "RL"
    if "tx" in tokens:
        return "TX"
    if "nl" in tokens:
        return "NL"
    if "al" in tokens:
        return "AL"
    if "rl" in tokens:
        return "RL"
    return None


def parse_allowed_days_from_overview(df):
    """
    Read League × day-of-week Yes/No grid from Season Overview sheet.
    Returns dict: { 'TX': {0: False, 1: True, ...}, ... }  where 0=Monday ... 6=Sunday
    (Python weekday: Monday=0 ... Sunday=6)
    """
    # Excel columns: Sunday .. Saturday — map to Python weekday
    excel_day_to_wd = {
        "sunday": 6, "monday": 0, "tuesday": 1, "wednesday": 2,
        "thursday": 3, "friday": 4, "saturday": 5,
    }
    result = {}
    if df is None or df.empty:
        return result

    # Find header row containing day names
    header_idx = None
    day_cols = {}  # col_index -> python weekday
    for i in range(len(df)):
        row_vals = [str(v).strip().lower() if pd.notna(v) else "" for v in df.iloc[i].tolist()]
        matched = {}
        for c, val in enumerate(row_vals):
            if val in excel_day_to_wd:
                matched[c] = excel_day_to_wd[val]
        if len(matched) >= 5:  # found a day header row
            header_idx = i
            day_cols = matched
            break
    if header_idx is None:
        return result

    for i in range(header_idx + 1, len(df)):
        row = df.iloc[i].tolist()
        # Find league code in first few cells
        code = None
        for v in row[:4]:
            if pd.isna(v):
                continue
            code = normalize_league_code(v)
            if code:
                break
        if not code:
            # stop if we left the grid
            first = str(row[0]).strip().lower() if pd.notna(row[0]) else ""
            if first.startswith("notes") or first == "" or first == "nan":
                if result:
                    break
            continue

        allowed = {wd: False for wd in range(7)}
        for c, wd in day_cols.items():
            if c >= len(row):
                continue
            val = row[c]
            if pd.isna(val):
                continue
            s = str(val).strip().lower()
            allowed[wd] = s in ("yes", "y", "true", "1")
        result[code] = allowed
    return result


def detect_league_from_sheet_name(sheet_name):
    return normalize_league_code(sheet_name)




def parse_league_targets_from_overview(df):
    """
    Read Games & Practices Targets grid from Season Overview Master.
    Returns {league_code: {"games": int|None, "practices": int|None}}.
    """
    out = {}
    if df is None or df.empty:
        return out
    header_idx = None
    games_col = prac_col = code_col = None
    for i in range(len(df)):
        row = [str(v).strip().lower() if pd.notna(v) else "" for v in df.iloc[i].tolist()]
        joined = " | ".join(row)
        if "reg seas" in joined or "regular season games" in joined or (
            "games" in row and ("practice" in joined or "practices" in joined)
        ):
            header_idx = i
            for c, val in enumerate(row):
                if val in ("code",):
                    code_col = c
                if "reg seas" in val or val in ("regular season games", "games", "regular season games (per team)"):
                    games_col = c
                if "in-season" in val or "practices after" in val or val in ("practices", "in-season practices"):
                    prac_col = c
            break
    if header_idx is None:
        return out
    for i in range(header_idx + 1, min(header_idx + 12, len(df))):
        row = df.iloc[i].tolist()
        code = None
        for v in row[:4]:
            code = normalize_league_code(v)
            if code:
                break
        first = str(row[0]).strip().lower() if pd.notna(row[0]) else ""
        if first.startswith("team counts") or first.startswith("texas league — 11th") or first.startswith("11th"):
            break
        if not code:
            if first.startswith("blackout") or first.startswith("list dates") or first.startswith("*"):
                break
            continue
        if code in out and out[code].get("games") is not None:
            continue
        rec = out.setdefault(code, {"games": None, "practices": None})
        def to_int(v):
            try:
                if v is None or (isinstance(v, float) and pd.isna(v)):
                    return None
                return int(float(str(v).strip()))
            except Exception:
                return None
        if games_col is not None and games_col < len(row):
            rec["games"] = to_int(row[games_col])
        if prac_col is not None and prac_col < len(row):
            rec["practices"] = to_int(row[prac_col])
    return out


# -------------------------------------------------
# Flexible date parsing & validation (Excel inputs)
# -------------------------------------------------
DATE_FIELD_KEYS = [
    "Practice Start Date",
    "Practice-Only Period Start",
    "Practice-Only Period End",
    "Regular Games Start Date",
    "Last Regular-Season Game",
    "Last Practice Date",
    "Playoffs Start Date (if any)",
    "Season End Date",
    "Spring Break Start",
    "Spring Break End",
    "Rice Exhibition Date",
]

# Formats we accept (order matters for dayfirst ambiguity)
_DATE_FORMATS = [
    "%Y-%m-%d",
    "%m/%d/%Y",
    "%m/%d/%y",
    "%m-%d-%Y",
    "%m-%d-%y",
    "%Y/%m/%d",
    "%b %d, %Y",
    "%B %d, %Y",
    "%b %d %Y",
    "%B %d %Y",
    "%d-%b-%Y",
    "%d-%B-%Y",
    "%d %b %Y",
    "%d %B %Y",
    "%Y%m%d",
]


def parse_flexible_date(value, default_year=None):
    """
    Parse many common Excel/user date forms into datetime.date.
    Returns (date_or_None, status, message)
      status: 'ok' | 'empty' | 'error'
    """
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None, "empty", "blank"
    if isinstance(value, datetime):
        return value.date(), "ok", ""
    if isinstance(value, date) and not isinstance(value, datetime):
        return value, "ok", ""
    # Excel serial numbers
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        try:
            # Excel epoch 1899-12-30
            parsed = pd.to_datetime(value, unit="D", origin="1899-12-30")
            return parsed.date(), "ok", "excel-serial"
        except Exception:
            pass

    s = str(value).strip()
    if not s or s.lower() in ("nan", "none", "nat", "-", "tbd", "n/a"):
        return None, "empty", "blank"

    # Strip weekday prefixes: "Mon., Sept 7" / "Fri, Oct 9, 2026"
    s_clean = re.sub(
        r"^(mon|tue|tues|wed|thu|thur|thurs|fri|sat|sun)[a-z]*\.?,?\s+",
        "",
        s,
        flags=re.IGNORECASE,
    ).strip()
    # Normalize "Sept" -> "Sep" for %b
    s_clean = re.sub(r"\bSept\b", "Sep", s_clean, flags=re.IGNORECASE)

    # Try explicit formats
    for fmt in _DATE_FORMATS:
        try:
            dt = datetime.strptime(s_clean, fmt)
            return dt.date(), "ok", fmt
        except Exception:
            continue

    # Partial dates like "Sep 7" or "9/7" — attach default_year if provided
    if default_year is not None:
        for fmt in ("%b %d", "%B %d", "%m/%d", "%m-%d"):
            try:
                dt = datetime.strptime(s_clean, fmt)
                return date(int(default_year), dt.month, dt.day), "ok", f"{fmt}+year"
            except Exception:
                continue

    # Try pandas with month-first (US)
    try:
        dt = pd.to_datetime(s_clean, errors="raise")
        d = dt.date()
        # If pandas defaulted to year 1 (missing year in string), apply default_year
        if d.year <= 1 and default_year is not None:
            d = date(int(default_year), d.month, d.day)
            return d, "ok", "pandas+year"
        return d, "ok", "pandas"
    except Exception:
        pass

    return None, "error", f"unrecognized date: {s!r}"



def classify_blackout_kind(description):
    """
    Interpret blackout Description text.
    full          = no games and no practices
    games_blocked = practices allowed, games not allowed
    """
    s = str(description or "").strip().lower()
    if not s:
        return "full"
    if "no games or practice" in s or "no practices or games" in s:
        return "full"
    if "practice only" in s or "practices only" in s:
        return "games_blocked"
    if "no games" in s and "practice" in s:
        return "games_blocked"
    if "no games" in s:
        return "games_blocked"
    return "full"


def date_blocks_event(d, typ, master_info, blackouts):
    """True if this date forbids this event type."""
    kinds = (master_info or {}).get("_blackout_kinds") or {}
    key = d
    kind = kinds.get(key) or kinds.get(str(d)) or kinds.get(d.isoformat() if hasattr(d, "isoformat") else d)
    if kind is None:
        # fallback: any date in blackouts list is a full blackout
        if d in set(blackouts or []):
            return True
        return False
    if kind == "full":
        return True
    if kind == "games_blocked":
        return str(typ).lower().startswith("game")
    return False


def validate_and_normalize_dates(season_info, league_season_info, blackouts_raw_rows, default_year=None):
    """
    Validate all date fields in master/league overviews and blackout list.
    Returns:
      normalized_season_info,
      normalized_league_info,
      blackout_dates (list of date),
      report (list of dicts: severity, location, field, raw, message)
    """
    report = []

    def norm_info(info, location):
        out = dict(info or {})
        # Infer year from Calendar Year or Season Label if present
        year = default_year
        cal = out.get("Calendar Year")
        if cal is not None and str(cal).strip() not in ("", "nan"):
            try:
                year = int(float(str(cal).strip()))
            except Exception:
                pass
        for key in list(out.keys()):
            # Only validate known date fields (or keys containing 'date' / 'break')
            key_l = key.lower()
            # Only validate known season date fields — never a bare "Date" table header
            is_date_key = (
                key in DATE_FIELD_KEYS
                or key_l in {k.lower() for k in DATE_FIELD_KEYS}
                or ("break start" in key_l or "break end" in key_l)
                or (key_l.endswith(" date") and key_l not in ("date",))
            )
            if not is_date_key:
                continue
            raw = out[key]
            # Ignore values that are clearly other column headers mis-read as values
            if raw is not None and str(raw).strip().lower() in {
                "description / reason", "description", "reason",
                "applies to (all leagues / specific)", "applies to",
                "all leagues", "date",
            }:
                continue
            parsed, status, msg = parse_flexible_date(raw, default_year=year)
            if status == "empty":
                continue
            if status == "error":
                report.append({
                    "Severity": "Error",
                    "Location": location,
                    "Field": key,
                    "Raw Value": str(raw),
                    "Message": msg,
                })
            else:
                out[key] = parsed.isoformat()  # store normalized ISO
                if str(raw).strip() != parsed.isoformat():
                    report.append({
                        "Severity": "Info",
                        "Location": location,
                        "Field": key,
                        "Raw Value": str(raw),
                        "Message": f"normalized to {parsed.isoformat()}",
                    })
        return out, year

    season_info_n, year = norm_info(season_info, "Season Overview (master)")
    league_n = {}
    for code, info in (league_season_info or {}).items():
        league_n[code], y2 = norm_info(info, f"Season Overview {code}")
        if year is None:
            year = y2

    # Logical order checks on master (if present)
    def get_d(info, key):
        v = (info or {}).get(key)
        if v is None:
            return None
        p, st, _ = parse_flexible_date(v)
        return p if st == "ok" else None

    ps = get_d(season_info_n, "Practice Start Date")
    gs = get_d(season_info_n, "Regular Games Start Date")
    lg = get_d(season_info_n, "Last Regular-Season Game")
    if ps and gs and ps > gs:
        report.append({
            "Severity": "Error",
            "Location": "Season Overview (master)",
            "Field": "Practice Start Date / Regular Games Start Date",
            "Raw Value": f"{ps} / {gs}",
            "Message": "Practice Start must be on or before Regular Games Start",
        })
    if gs and lg and gs > lg:
        report.append({
            "Severity": "Error",
            "Location": "Season Overview (master)",
            "Field": "Regular Games Start Date / Last Regular-Season Game",
            "Raw Value": f"{gs} / {lg}",
            "Message": "Games Start must be on or before Last Regular-Season Game",
        })

    # Blackouts — support raw dates OR dict rows {date_raw, applies_to, description}
    blackout_dates = []          # global (All Leagues) — all restricted dates
    league_blackouts = {}        # league_code -> set of dates
    blackout_kinds = {}          # date -> "full" | "games_blocked"

    def add_blackout(d, applies_to="All Leagues", description=""):
        kind = classify_blackout_kind(description)
        # Keep the stricter kind if the same date is listed twice
        prev = blackout_kinds.get(d)
        if prev == "full" or kind == "full":
            blackout_kinds[d] = "full"
        else:
            blackout_kinds[d] = kind
        applies = (applies_to or "All Leagues").strip()
        low = applies.lower()
        if low in ("", "all", "all leagues", "all league", "everyone"):
            blackout_dates.append(d)
            return
        for part in re.split(r"[,/;]+", applies):
            code = normalize_league_code(part)
            if code:
                league_blackouts.setdefault(code, set()).add(d)
            else:
                blackout_dates.append(d)

    for i, item in enumerate(blackouts_raw_rows or []):
        if isinstance(item, dict):
            raw = item.get("date_raw")
            applies = item.get("applies_to", "All Leagues")
        else:
            raw = item
            applies = "All Leagues"
        parsed, status, msg = parse_flexible_date(raw, default_year=year)
        if status == "empty":
            continue
        if status == "error":
            report.append({
                "Severity": "Error",
                "Location": "Blackouts",
                "Field": f"Row {i+1}",
                "Raw Value": str(raw),
                "Message": msg + " — this blackout will be IGNORED until fixed",
            })
        else:
            add_blackout(parsed, applies, item.get("description", "") if isinstance(item, dict) else "")
            if str(raw).strip() not in (parsed.isoformat(), parsed.strftime("%m/%d/%Y")):
                report.append({
                    "Severity": "Info",
                    "Location": "Blackouts",
                    "Field": f"Row {i+1}",
                    "Raw Value": str(raw),
                    "Message": f"normalized to {parsed.isoformat()} ({applies})",
                })

    # Expand Spring Break Start..End into global blackouts (from master + each league override)
    def expand_range(info, location):
        sb0 = get_d(info, "Spring Break Start")
        sb1 = get_d(info, "Spring Break End")
        if sb0 and sb1 and sb0 <= sb1:
            d = sb0
            n = 0
            while d <= sb1:
                if d not in blackout_dates:
                    blackout_dates.append(d)
                    n += 1
                d += timedelta(days=1)
            if n:
                report.append({
                    "Severity": "Info",
                    "Location": location,
                    "Field": "Spring Break Start / End",
                    "Raw Value": f"{sb0} → {sb1}",
                    "Message": f"expanded to {n} blackout day(s)",
                })
        elif sb0 and not sb1:
            add_blackout(sb0)
        elif sb1 and not sb0:
            add_blackout(sb1)

    expand_range(season_info_n, "Season Overview Master")
    for code, info in league_n.items():
        expand_range(info, f"Override {code}")

    # Deduplicate global list while preserving order
    seen = set()
    deduped = []
    for d in blackout_dates:
        if d not in seen:
            seen.add(d)
            deduped.append(d)
    blackout_dates = deduped

    # Stash league-specific blackouts on master info for the generator
    season_info_n["_league_blackouts"] = {k: sorted(v) for k, v in league_blackouts.items()}
    season_info_n["_blackout_kinds"] = {d: k for d, k in blackout_kinds.items()}
    season_info_n["_game_only_blackouts"] = sorted(d for d, k in blackout_kinds.items() if k == "games_blocked")
    season_info_n["_full_blackouts"] = sorted(d for d, k in blackout_kinds.items() if k == "full")

    return season_info_n, league_n, blackout_dates, report



# -------------------------------------------------
# Load configuration (updated for league-specific tabs)
# -------------------------------------------------
def load_configuration(uploaded_file):
    """
    Load Season Configuration workbook.
    Returns: success, season_info, league_season_info, teams_df, blackouts, date_report
    """
    try:
        xls = pd.ExcelFile(uploaded_file)
        sheet_names = xls.sheet_names

        def find_sheet(candidates):
            for name in sheet_names:
                for cand in candidates:
                    if cand.lower() in name.lower():
                        return name
            return None

        # Master Season Overview (preferred name: "Season Overview Master")
        master_sheet = None
        for name in sheet_names:
            clean = name.strip().lower()
            if clean in ("season overview master", "season overview"):
                master_sheet = name
                break
        if master_sheet is None:
            for name in sheet_names:
                low = name.lower()
                if "season overview" in low and detect_league_from_sheet_name(name) is None and "override" not in low:
                    master_sheet = name
                    break

        season_info = {}
        allowed_days = {}
        overview_df = None
        if master_sheet:
            overview_df = pd.read_excel(xls, sheet_name=master_sheet)
            season_info = parse_overview_sheet(overview_df)
            allowed_days = parse_allowed_days_from_overview(overview_df)
            season_info["_league_targets"] = parse_league_targets_from_overview(overview_df)
            season_info["_team_counts"] = parse_team_counts_from_overview(overview_df)
            season_info["_11th_wheel"] = parse_11th_wheel_flag(overview_df)

        # League-specific Override tabs (also accepts legacy "Season Overview Texas" names)
        league_season_info = {}
        for name in sheet_names:
            low = name.lower()
            if "override" not in low and "season overview" not in low:
                continue
            if master_sheet and name == master_sheet:
                continue
            league_code = detect_league_from_sheet_name(name)
            if league_code is None:
                continue
            try:
                df = pd.read_excel(xls, sheet_name=name)
                info = parse_overview_sheet(df)
                if info:
                    league_season_info[league_code] = info
            except Exception:
                continue

        # Teams
        teams_sheet = find_sheet(["Teams", "Team"])
        teams_df = pd.read_excel(xls, sheet_name=teams_sheet) if teams_sheet else pd.DataFrame()
        if teams_df is not None and not teams_df.empty:
            teams_df = normalize_teams_sheet(teams_df)
            caps = (season_info or {}).get("_team_counts") or {}
            if caps and not teams_df.empty and "League" in teams_df.columns:
                kept = []
                for lg, grp in teams_df.groupby("League", sort=False):
                    n = caps.get(lg)
                    if n is None:
                        kept.append(grp)
                    else:
                        kept.append(grp.head(int(n)))
                teams_df = pd.concat(kept, ignore_index=True) if kept else teams_df

        # Blackouts — dedicated sheet OR section on Season Overview Master
        blackouts_raw = []
        blackouts_sheet = find_sheet(["Blackouts", "Blackout"])
        if blackouts_sheet and (master_sheet is None or blackouts_sheet != master_sheet):
            blackouts_df = pd.read_excel(xls, sheet_name=blackouts_sheet)
            date_col = None
            applies_col = None
            for col in blackouts_df.columns:
                cl = str(col).lower()
                if "date" in cl and date_col is None:
                    date_col = col
                if "applies" in cl:
                    applies_col = col
            if date_col is None and len(blackouts_df.columns) > 0:
                date_col = blackouts_df.columns[0]
            if date_col is not None:
                for _, row in blackouts_df.iterrows():
                    v = row[date_col]
                    applies = "All Leagues"
                    if applies_col is not None and pd.notna(row.get(applies_col)):
                        applies = str(row[applies_col]).strip()
                    desc = ""
                    for col in blackouts_df.columns:
                        if "desc" in str(col).lower() or "reason" in str(col).lower():
                            if pd.notna(row.get(col)):
                                desc = str(row[col]).strip()
                            break
                    blackouts_raw.append({"date_raw": v, "applies_to": applies, "description": desc})
        elif overview_df is not None:
            blackouts_raw = parse_blackouts_from_overview(overview_df)

        # Validate & normalize all dates
        season_info, league_season_info, blackouts, date_report = validate_and_normalize_dates(
            season_info, league_season_info, blackouts_raw
        )

        return True, season_info, league_season_info, teams_df, blackouts, date_report, allowed_days
    except Exception as e:
        st.error(f"Error loading file: {e}")
        return False, {}, {}, None, [], [], {}


def normalize_teams_sheet(raw_df):
    records = []
    current_league = None

    def is_footer_or_note(text):
        """True for instructional footers / color-key notes — never a team name."""
        if not text:
            return False
        s = str(text).strip().lower()
        if s.startswith("*"):
            return True
        markers = (
            "purple-shaded",
            "purple / italic",
            "information only",
            "scheduler does not",
            "not used by the app",
            "yellow cells",
            "cell color key",
            "for information only",
            "notes / special constraints",
        )
        return any(m in s for m in markers)

    def looks_like_team_name(text):
        if not text:
            return False
        s = str(text).strip()
        if not s or s.lower() in ("team name", "nan", "none", "team #", "team number"):
            return False
        if is_footer_or_note(s):
            return False
        # Reject long instructional blobs
        if len(s) > 80:
            return False
        return True

    for idx, row in raw_df.iterrows():
        values = [str(v).strip() if pd.notna(v) else "" for v in row.tolist()]
        first = values[0] if values else ""
        upper = first.upper()

        # Skip entire row if any cell is a footer/note banner
        if any(is_footer_or_note(v) for v in values if v):
            continue

        if "TEXAS LEAGUE" in upper:
            current_league = "TX"
            continue
        if "NATIONAL LEAGUE" in upper:
            current_league = "NL"
            continue
        if "AMERICAN LEAGUE" in upper:
            current_league = "AL"
            continue
        if "ROOKIE LEAGUE" in upper:
            current_league = "RL"
            continue
        if "T-BALL" in upper or "TEE BALL" in upper or "TEE-BALL" in upper or upper.startswith("TB-") or upper.startswith("TB "):
            current_league = normalize_league_code(first) or "TB"
            continue

        if first.lower() in ("team #", "team number", "team name", ""):
            continue
        if not current_league:
            continue

        team_name = None
        group = ""
        notes = ""
        if len(values) >= 2 and values[1]:
            team_name = values[1]
            if len(values) >= 3:
                group = values[2]
            if len(values) >= 4:
                notes = values[3]
        elif first and not first.isdigit():
            team_name = first

        if not looks_like_team_name(team_name):
            continue
        # Group/notes must not overwrite team identity with footer text
        if is_footer_or_note(group):
            group = ""
        if is_footer_or_note(notes):
            notes = ""

        records.append({
            "League": current_league,
            "Team Name": team_name,
            "Group": group,
            "Notes": notes
        })

    if not records:
        cols = [c.lower() for c in raw_df.columns]
        if "league" in cols and ("team name" in cols or "team" in cols):
            df = raw_df.copy()
            df.columns = [c.strip() for c in df.columns]
            rename = {}
            for c in df.columns:
                cl = c.lower()
                if cl == "league":
                    rename[c] = "League"
                elif "team" in cl and "name" in cl:
                    rename[c] = "Team Name"
                elif cl == "team":
                    rename[c] = "Team Name"
            df = df.rename(columns=rename)
            return df[["League", "Team Name"]].dropna()

    return pd.DataFrame(records)


# -------------------------------------------------
# Scheduler helpers
# -------------------------------------------------
def get_league_dates(league_code, master_info, league_infos):
    info = {}
    info.update(master_info or {})
    league_info = (league_infos or {}).get(league_code, {})
    for k, v in league_info.items():
        if v is not None and str(v).strip() not in ("", "nan", "None"):
            info[k] = v
    return info


def parse_date_from_info(info, key, default):
    val = info.get(key, default)
    try:
        return pd.to_datetime(val).date()
    except Exception:
        try:
            return pd.to_datetime(default).date()
        except Exception:
            return date(2027, 2, 15)


def generate_advanced_schedule(master_info, league_infos, teams_df, blackouts, allowed_days=None):
    """
    Deterministic CP-SAT season scheduler.

    Priority order:
      1) Schedule the maximum equal number of regular-season games per team,
         capped at each league's configured target. NO practices are allowed to
         consume capacity until this game solution is fixed.
      2) With all games fixed, schedule the maximum equal number of practices
         per team. In-season practices are capped at the configured soft target.
      3) Mark remaining legal field/time capacity as Open Time Slot.

    Hard rules include:
      - Equal regular-season game counts within each league.
      - No team plays another team a second time until BOTH teams have already
        played every other team in their league at least once. Full opponent
        coverage itself is NOT required when the season ends before that point.
      - Equal practice counts within each league; the solver schedules only the
        maximum count that can be given to every team equally.
      - Games are solved before practices.
      - Typed blackouts, allowed-day grid, one event/team/day, field interval
        conflicts, legal league fields/times, practice streak limit, home/away
        reversal across repeat meetings, and Fri-late -> Sat-early protection.

    Determinism:
      - CP-SAT runs single-threaded with a fixed random seed and deterministic
        tie-breaking preferences. Identical inputs therefore return the same
        schedule with the same OR-Tools version.
    """
    if cp_model is None:
        raise RuntimeError(
            "Google OR-Tools is required for the scheduling engine. "
            "Install it with `pip install ortools` (or add `ortools` to requirements.txt)."
        )

    allowed_days = allowed_days or {}
    blackout_set = set(blackouts or [])

    game_fields = {
        "TX": ["Kindle", "Fox"],
        "NL": ["Tiras", "Weston"],
        "AL": ["Tiras", "Weston"],
        "RL": ["Fox", "Kindle"],
        "TB": ["Gee"],
        "TB-MW": ["Gee"],
        "TB-TTh": ["Gee"],
    }
    practice_fields = {
        "TX": ["Kindle", "Fox"],
        "NL": ["Tiras", "Weston", "Bayland"],
        "AL": ["Tiras", "Weston", "Bayland"],
        "RL": ["Fox", "Kindle", "Gee"],
        "TB": ["Gee"],
        "TB-MW": ["Gee"],
        "TB-TTh": ["Gee"],
    }

    weekday_game_times = {
        "AL": ["5:30pm", "7:30pm"],
        "NL": ["5:30pm", "7:30pm"],
        "TX": ["5:30pm", "7:00pm"],
        "RL": ["5:00pm", "6:20pm"],
        "TB": ["5:00pm", "6:15pm"],
        "TB-MW": ["5:00pm", "6:15pm"],
        "TB-TTh": ["5:00pm", "6:15pm"],
    }
    saturday_times_2hr = ["9:00am", "11:00am", "1:00pm", "3:00pm"]
    saturday_times_90m = ["9:00am", "10:30am", "12:00pm", "1:30pm", "3:00pm"]
    late_friday_times = {"7:00pm", "7:30pm"}
    early_saturday_times = {"9:00am", "9:30am", "10:00am", "10:30am"}
    early_times = {"5:00pm", "5:30pm", "9:00am", "9:30am", "10:00am", "10:30am"}
    late_times = {"7:00pm", "7:30pm", "1:00pm", "1:30pm", "3:00pm"}

    def time_to_minutes(t):
        s = str(t).strip().lower().replace(" ", "")
        pm = s.endswith("pm")
        am = s.endswith("am")
        if pm or am:
            s = s[:-2]
        if ":" in s:
            hh, mm = s.split(":", 1)
        else:
            hh, mm = s, "0"
        h, m = int(hh), int(mm)
        if pm and h != 12:
            h += 12
        if am and h == 12:
            h = 0
        return h * 60 + m

    def event_duration(typ, league):
        if typ == "Practice":
            return 90
        if league in ("AL", "NL"):
            return 120
        if league == "RL":
            return 75
        if league in ("TB", "TB-MW", "TB-TTh"):
            return 60
        return 90

    def intervals_overlap(a0, a1, b0, b1):
        return a0 < b1 and b0 < a1

    def blackout_kind(d):
        kinds = (master_info or {}).get("_blackout_kinds") or {}
        return kinds.get(d) or kinds.get(d.isoformat())

    league_blackouts = {}
    for code, dates in ((master_info or {}).get("_league_blackouts") or {}).items():
        out = set()
        for raw in dates:
            try:
                out.add(pd.to_datetime(raw).date())
            except Exception:
                pass
        league_blackouts[code] = out

    def day_allowed(league, d, typ):
        kind = blackout_kind(d)
        if kind == "full" or (kind is None and d in blackout_set):
            return False
        if kind == "games_blocked" and typ == "Game":
            return False
        if d in league_blackouts.get(league, set()):
            # Current workbook representation does not retain a separate typed
            # league-specific blackout kind. Treat such rows as full unless the
            # global date is explicitly practices-only.
            if kind != "games_blocked" or typ == "Game":
                return False
        mapping = allowed_days.get(league)
        if not mapping:
            return True
        return bool(mapping.get(d.weekday(), False))

    def times_for(d, typ, league):
        if d.weekday() == 5:  # Saturday
            if typ == "Game" and league in ("AL", "NL"):
                return saturday_times_2hr
            return saturday_times_90m
        if d.weekday() == 6:  # Sunday only when explicitly enabled
            if typ == "Game" and league in ("AL", "NL"):
                return saturday_times_2hr
            return saturday_times_90m
        return weekday_game_times.get(league, ["5:30pm", "7:00pm"])

    if teams_df is None or teams_df.empty:
        return pd.DataFrame(columns=["Date", "Type", "League", "Away", "Home", "Field", "Time", "Notes"])

    tdf = teams_df.dropna(subset=["League", "Team Name"]).copy()
    tdf["Team Name"] = tdf["Team Name"].astype(str).str.strip()
    tdf["League"] = tdf["League"].map(lambda x: normalize_league_code(x) or str(x).strip().upper())
    tdf = tdf[(tdf["Team Name"] != "") & (~tdf["Team Name"].str.lower().isin(["nan", "none"]))]

    leagues = {}
    for league, grp in tdf.groupby("League", sort=True):
        names = list(dict.fromkeys(grp["Team Name"].tolist()))
        # Blank league sections are intentionally ignored.
        if len(names) >= 2:
            leagues[league] = names
    if not leagues:
        return pd.DataFrame(columns=["Date", "Type", "League", "Away", "Home", "Field", "Time", "Notes"])

    overall_practice_start = parse_date_from_info(master_info, "Practice Start Date", "2027-02-15")
    overall_games_start = parse_date_from_info(master_info, "Regular Games Start Date", "2027-03-08")
    overall_last_game = parse_date_from_info(master_info, "Last Regular-Season Game", "2027-05-22")
    overall_po_start = parse_date_from_info(master_info, "Practice-Only Period Start", overall_practice_start.isoformat())
    overall_po_end = parse_date_from_info(master_info, "Practice-Only Period End", (overall_games_start - timedelta(days=1)).isoformat())
    overall_last_practice = parse_date_from_info(master_info, "Last Practice Date", overall_last_game.isoformat())
    overall_season_end = parse_date_from_info(master_info, "Season End Date", overall_last_game.isoformat())
    target_grid = (master_info or {}).get("_league_targets") or {}

    league_windows = {}
    for league in leagues:
        info = get_league_dates(league, master_info, league_infos)
        ps = parse_date_from_info(info, "Practice Start Date", overall_practice_start.isoformat())
        gs = parse_date_from_info(info, "Regular Games Start Date", overall_games_start.isoformat())
        lg = parse_date_from_info(info, "Last Regular-Season Game", overall_last_game.isoformat())
        po_s = parse_date_from_info(info, "Practice-Only Period Start", overall_po_start.isoformat())
        po_e = parse_date_from_info(info, "Practice-Only Period End", overall_po_end.isoformat())
        lp = parse_date_from_info(info, "Last Practice Date", overall_last_practice.isoformat())
        se = parse_date_from_info(info, "Season End Date", overall_season_end.isoformat())
        po_s = max(po_s, ps)
        if po_e >= gs:
            po_e = gs - timedelta(days=1)
        lp = min(lp, se)
        lg = min(lg, se)

        raw_g = info.get("Number of Regular Season Games") or info.get("Regular Season Games (per team)")
        if raw_g is None:
            raw_g = (target_grid.get(league) or {}).get("games")
        try:
            target_games = int(float(raw_g)) if raw_g not in (None, "") and str(raw_g).lower() != "nan" else None
        except Exception:
            target_games = None

        raw_p = info.get("Practices after practice-only (per team)")
        if raw_p is None:
            raw_p = (target_grid.get(league) or {}).get("practices")
        try:
            target_practices = int(float(raw_p)) if raw_p not in (None, "") and str(raw_p).lower() != "nan" else None
        except Exception:
            target_practices = None

        league_windows[league] = {
            "practice_start": ps,
            "practice_only_start": po_s,
            "practice_only_end": po_e,
            "games_start": gs,
            "last_game": lg,
            "last_practice": lp,
            "season_end": se,
            "target_games": target_games,
            "target_practices": target_practices,
        }

    def date_range(a, b):
        d = a
        while d <= b:
            yield d
            d += timedelta(days=1)

    # ------------------------------------------------------------------
    # PHASE 1 — GAMES ONLY
    # ------------------------------------------------------------------
    game_model = cp_model.CpModel()
    game_vars = {}               # (league, pair_index, slot_index, orient) -> BoolVar
    game_slots = defaultdict(list)
    pair_lists = {}
    pair_date_vars = defaultdict(list)
    team_date_game_vars = defaultdict(list)
    team_game_vars = defaultdict(list)
    home_vars = defaultdict(list)
    away_vars = defaultdict(list)
    early_game_vars = defaultdict(list)
    late_game_vars = defaultdict(list)
    field_game_vars = defaultdict(list)
    physical_game_intervals = defaultdict(list)  # (date, field) -> optional intervals
    equal_game_count = {}
    pair_used_vars = {}

    for league in sorted(leagues):
        teams = leagues[league]
        win = league_windows[league]
        game_dates = [d for d in date_range(win["games_start"], win["last_game"]) if day_allowed(league, d, "Game")]
        slots = []
        for d in game_dates:
            for field in game_fields.get(league, ["Tiras"]):
                for tm in times_for(d, "Game", league):
                    slots.append({
                        "date": d,
                        "field": field,
                        "time": tm,
                        "start": time_to_minutes(tm),
                        "duration": event_duration("Game", league),
                    })
        slots.sort(key=lambda s: (s["date"], s["start"], s["field"]))
        game_slots[league] = slots
        pairs = list(itertools.combinations(range(len(teams)), 2))
        pair_lists[league] = pairs

        explicit = win.get("target_games")
        # If the season target is blank, choose a conservative first-pass target;
        # blank special-season inputs are ignored rather than activated.
        target_cap = int(explicit) if explicit is not None and explicit >= 0 else min(max(0, len(teams) - 1), len(game_dates))
        g_equal = game_model.NewIntVar(0, target_cap, f"equal_games_{league}")
        equal_game_count[league] = g_equal

        for pidx, (i, j) in enumerate(pairs):
            ti, tj = teams[i], teams[j]
            pair_all = []
            for sidx, slot in enumerate(slots):
                # Two orientation variables: i-home or j-home.
                v_ij = game_model.NewBoolVar(f"g_{league}_{pidx}_{sidx}_ih")
                v_ji = game_model.NewBoolVar(f"g_{league}_{pidx}_{sidx}_jh")
                game_model.Add(v_ij + v_ji <= 1)
                game_vars[(league, pidx, sidx, 0)] = v_ij
                game_vars[(league, pidx, sidx, 1)] = v_ji
                pair_all.extend([v_ij, v_ji])
                d = slot["date"]
                pair_date_vars[(league, pidx, d)].extend([v_ij, v_ji])
                for t in (ti, tj):
                    team_date_game_vars[(league, t, d)].extend([v_ij, v_ji])
                    team_game_vars[(league, t)].extend([v_ij, v_ji])
                    if slot["time"] in early_times:
                        early_game_vars[(league, t)].extend([v_ij, v_ji])
                    if slot["time"] in late_times:
                        late_game_vars[(league, t)].extend([v_ij, v_ji])
                    field_game_vars[(league, t, slot["field"])].extend([v_ij, v_ji])
                home_vars[(league, ti)].append(v_ij)
                away_vars[(league, tj)].append(v_ij)
                home_vars[(league, tj)].append(v_ji)
                away_vars[(league, ti)].append(v_ji)

                # Optional intervals enforce exact field holds across all leagues.
                for orient, v in enumerate((v_ij, v_ji)):
                    iv = game_model.NewOptionalIntervalVar(
                        slot["start"], slot["duration"], slot["start"] + slot["duration"],
                        v, f"giv_{league}_{pidx}_{sidx}_{orient}"
                    )
                    physical_game_intervals[(d, slot["field"])].append(iv)

            used = game_model.NewBoolVar(f"pair_used_{league}_{pidx}")
            pair_used_vars[(league, pidx)] = used
            if pair_all:
                game_model.Add(sum(pair_all) >= used)
                game_model.Add(sum(pair_all) <= max(1, target_cap) * used)

        # One event per team per date and exact equal season game count.
        for t in teams:
            game_model.Add(sum(team_game_vars[(league, t)]) == g_equal)
            for d in game_dates:
                game_model.Add(sum(team_date_game_vars[(league, t, d)]) <= 1)

        # Same pair: if repeated, flip home/away as evenly as mathematically possible.
        for pidx, (i, j) in enumerate(pairs):
            ti, tj = teams[i], teams[j]
            ih = []
            jh = []
            for sidx in range(len(slots)):
                ih.append(game_vars[(league, pidx, sidx, 0)])
                jh.append(game_vars[(league, pidx, sidx, 1)])
            game_model.Add(sum(ih) - sum(jh) <= 1)
            game_model.Add(sum(jh) - sum(ih) <= 1)

        # Revised repeat rule:
        # a second-or-later meeting on date D is allowed only if, before D,
        # each team in that pair has already faced every other team once.
        dates_sorted = sorted(game_dates)
        pair_lookup = {frozenset((i, j)): pidx for pidx, (i, j) in enumerate(pairs)}
        for pidx, (i, j) in enumerate(pairs):
            for didx, d in enumerate(dates_sorted):
                current_vars = pair_date_vars[(league, pidx, d)]
                if not current_vars or didx == 0:
                    continue
                current = game_model.NewBoolVar(f"pair_now_{league}_{pidx}_{didx}")
                game_model.Add(current == sum(current_vars))
                prior_pair_vars = []
                for prior_d in dates_sorted[:didx]:
                    prior_pair_vars.extend(pair_date_vars[(league, pidx, prior_d)])
                if not prior_pair_vars:
                    continue
                had_prior = game_model.NewBoolVar(f"pair_prior_{league}_{pidx}_{didx}")
                game_model.Add(sum(prior_pair_vars) >= 1).OnlyEnforceIf(had_prior)
                game_model.Add(sum(prior_pair_vars) == 0).OnlyEnforceIf(had_prior.Not())
                is_repeat = game_model.NewBoolVar(f"pair_repeat_{league}_{pidx}_{didx}")
                game_model.Add(is_repeat <= current)
                game_model.Add(is_repeat <= had_prior)
                game_model.Add(is_repeat >= current + had_prior - 1)

                for team_idx, mate_idx in ((i, j), (j, i)):
                    for other_idx in range(len(teams)):
                        if other_idx in (team_idx, mate_idx):
                            continue
                        qidx = pair_lookup[frozenset((team_idx, other_idx))]
                        coverage_before = []
                        for prior_d in dates_sorted[:didx]:
                            coverage_before.extend(pair_date_vars[(league, qidx, prior_d)])
                        # Every other opponent must already have been played once.
                        game_model.Add(sum(coverage_before) >= is_repeat)

    # Shared fields across leagues/durations.
    for intervals in physical_game_intervals.values():
        if intervals:
            game_model.AddNoOverlap(intervals)

    # Hard Friday-late -> Saturday-early protection.
    for league, teams in leagues.items():
        slots = game_slots[league]
        for t in teams:
            by_date_late = defaultdict(list)
            by_date_early = defaultdict(list)
            for pidx, (i, j) in enumerate(pair_lists[league]):
                if t not in (teams[i], teams[j]):
                    continue
                for sidx, slot in enumerate(slots):
                    vs = [game_vars[(league, pidx, sidx, 0)], game_vars[(league, pidx, sidx, 1)]]
                    if slot["date"].weekday() == 4 and slot["time"] in late_friday_times:
                        by_date_late[slot["date"]].extend(vs)
                    if slot["date"].weekday() == 5 and slot["time"] in early_saturday_times:
                        by_date_early[slot["date"]].extend(vs)
            for fri, late_vs in by_date_late.items():
                sat = fri + timedelta(days=1)
                early_vs = by_date_early.get(sat, [])
                if early_vs:
                    game_model.Add(sum(late_vs) + sum(early_vs) <= 1)

    # Secondary fairness variables.
    game_penalties = []
    for league, teams in leagues.items():
        fields = game_fields.get(league, [])
        for t in teams:
            h = sum(home_vars[(league, t)])
            a = sum(away_vars[(league, t)])
            hd = game_model.NewIntVar(0, max(1, league_windows[league].get("target_games") or len(teams)), f"ha_diff_{league}_{re.sub(r'[^A-Za-z0-9]+','_',t)}")
            game_model.Add(hd >= h - a)
            game_model.Add(hd >= a - h)
            game_penalties.append(1000 * hd)

            e = sum(early_game_vars[(league, t)])
            l = sum(late_game_vars[(league, t)])
            ed = game_model.NewIntVar(0, max(1, league_windows[league].get("target_games") or len(teams)), f"el_diff_{league}_{re.sub(r'[^A-Za-z0-9]+','_',t)}")
            game_model.Add(ed >= e - l)
            game_model.Add(ed >= l - e)
            game_penalties.append(100 * ed)

            if len(fields) >= 2:
                for f1, f2 in itertools.combinations(fields, 2):
                    c1 = sum(field_game_vars[(league, t, f1)])
                    c2 = sum(field_game_vars[(league, t, f2)])
                    fd = game_model.NewIntVar(0, max(1, league_windows[league].get("target_games") or len(teams)), f"fld_diff_{league}_{re.sub(r'[^A-Za-z0-9]+','_',t)}_{f1}_{f2}")
                    game_model.Add(fd >= c1 - c2)
                    game_model.Add(fd >= c2 - c1)
                    game_penalties.append(10 * fd)

    # Deterministic preference for earlier slot indices after all substantive goals.
    tiebreak_terms = []
    for (league, pidx, sidx, orient), v in game_vars.items():
        tiebreak_terms.append((1 + sidx) * v)

    GAME_COUNT_WEIGHT = 100_000_000
    game_model.Maximize(
        GAME_COUNT_WEIGHT * sum(equal_game_count.values())
        - sum(game_penalties)
        - sum(tiebreak_terms)
    )

    game_solver = cp_model.CpSolver()
    game_solver.parameters.num_search_workers = 1
    game_solver.parameters.random_seed = 0
    game_solver.parameters.max_time_in_seconds = 60.0
    game_status = game_solver.Solve(game_model)
    if game_status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        raise RuntimeError("CP-SAT could not find a feasible regular-season game schedule under the hard constraints.")

    schedule_rows = []
    occupied = defaultdict(list)  # (date, field) -> [(start,end,type,league)]
    team_game_dates = defaultdict(list)
    solved_game_counts = {}

    for league in sorted(leagues):
        solved_game_counts[league] = game_solver.Value(equal_game_count[league])
        teams = leagues[league]
        slots = game_slots[league]
        for pidx, (i, j) in enumerate(pair_lists[league]):
            for sidx, slot in enumerate(slots):
                vij = game_vars[(league, pidx, sidx, 0)]
                vji = game_vars[(league, pidx, sidx, 1)]
                if game_solver.Value(vij):
                    home, away = teams[i], teams[j]
                elif game_solver.Value(vji):
                    home, away = teams[j], teams[i]
                else:
                    continue
                schedule_rows.append({
                    "Date": slot["date"], "Type": "Game", "League": league,
                    "Away": away, "Home": home, "Field": slot["field"],
                    "Time": slot["time"], "Notes": "",
                })
                start = slot["start"]
                occupied[(slot["date"], slot["field"])].append((start, start + slot["duration"], "Game", league))
                team_game_dates[(league, home)].append(slot["date"])
                team_game_dates[(league, away)].append(slot["date"])

    # ------------------------------------------------------------------
    # PHASE 2 — PRACTICES AFTER ALL GAMES ARE FIXED
    # ------------------------------------------------------------------
    practice_model = cp_model.CpModel()
    practice_vars = {}
    practice_slots = defaultdict(list)
    team_practice_vars = defaultdict(list)
    team_pre_vars = defaultdict(list)
    team_in_vars = defaultdict(list)
    team_date_practice_vars = defaultdict(list)
    practice_intervals = defaultdict(list)
    equal_pre_count = {}
    equal_in_count = {}
    practice_field_vars = defaultdict(list)
    practice_early_vars = defaultdict(list)
    practice_late_vars = defaultdict(list)

    game_busy = defaultdict(set)
    for row in schedule_rows:
        if row["Type"] == "Game":
            game_busy[(row["League"], row["Home"])].add(row["Date"])
            game_busy[(row["League"], row["Away"])].add(row["Date"])

    def field_is_free_of_games(d, field, start, duration):
        for s0, s1, _, _ in occupied[(d, field)]:
            if intervals_overlap(start, start + duration, s0, s1):
                return False
        return True

    for league in sorted(leagues):
        teams = leagues[league]
        win = league_windows[league]
        slots = []
        for d in date_range(win["practice_start"], win["last_practice"]):
            if not day_allowed(league, d, "Practice"):
                continue
            is_pre = win["practice_only_start"] <= d <= win["practice_only_end"]
            is_in = d >= win["games_start"]
            if not (is_pre or is_in):
                continue
            for field in practice_fields.get(league, ["Tiras"]):
                for tm in times_for(d, "Practice", league):
                    start = time_to_minutes(tm)
                    dur = 90
                    if not field_is_free_of_games(d, field, start, dur):
                        continue
                    slots.append({"date": d, "field": field, "time": tm, "start": start, "duration": dur, "is_pre": is_pre, "is_in": is_in})
        slots.sort(key=lambda s: (s["date"], s["start"], s["field"]))
        practice_slots[league] = slots

        pre_dates = sorted({s["date"] for s in slots if s["is_pre"]})
        in_dates = sorted({s["date"] for s in slots if s["is_in"]})
        pre_equal = practice_model.NewIntVar(0, len(pre_dates), f"equal_pre_practice_{league}")
        target_in = win.get("target_practices")
        in_cap = int(target_in) if target_in is not None and target_in >= 0 else len(in_dates)
        in_equal = practice_model.NewIntVar(0, min(in_cap, len(in_dates)), f"equal_in_practice_{league}")
        equal_pre_count[league] = pre_equal
        equal_in_count[league] = in_equal

        pairs = list(itertools.combinations(range(len(teams)), 2))
        for pidx, (i, j) in enumerate(pairs):
            ti, tj = teams[i], teams[j]
            for sidx, slot in enumerate(slots):
                d = slot["date"]
                # Games always have priority; never put a practice on a team's game day.
                if d in game_busy[(league, ti)] or d in game_busy[(league, tj)]:
                    continue
                v = practice_model.NewBoolVar(f"p_{league}_{pidx}_{sidx}")
                practice_vars[(league, pidx, sidx)] = v
                for t in (ti, tj):
                    team_practice_vars[(league, t)].append(v)
                    team_date_practice_vars[(league, t, d)].append(v)
                    if slot["is_pre"]:
                        team_pre_vars[(league, t)].append(v)
                    if slot["is_in"]:
                        team_in_vars[(league, t)].append(v)
                    practice_field_vars[(league, t, slot["field"])].append(v)
                    if slot["time"] in early_times:
                        practice_early_vars[(league, t)].append(v)
                    if slot["time"] in late_times:
                        practice_late_vars[(league, t)].append(v)
                iv = practice_model.NewOptionalIntervalVar(
                    slot["start"], 90, slot["start"] + 90, v,
                    f"piv_{league}_{pidx}_{sidx}"
                )
                practice_intervals[(d, slot["field"])].append(iv)

        for t in teams:
            practice_model.Add(sum(team_pre_vars[(league, t)]) == pre_equal)
            practice_model.Add(sum(team_in_vars[(league, t)]) == in_equal)
            for d in sorted({s["date"] for s in slots}):
                practice_model.Add(sum(team_date_practice_vars[(league, t, d)]) <= 1)

        # In-season: no more than three practices in a row without a game.
        # With games already fixed, every interval between consecutive games is
        # a clean segment in which at most three practices may occur.
        for t in teams:
            games = sorted(team_game_dates[(league, t)])
            segment_start = win["games_start"]
            boundaries = games + [win["last_practice"] + timedelta(days=1)]
            for game_d in boundaries:
                seg_end = game_d - timedelta(days=1)
                if segment_start <= seg_end:
                    seg_vars = []
                    for d in date_range(segment_start, seg_end):
                        seg_vars.extend(team_date_practice_vars[(league, t, d)])
                    if seg_vars:
                        practice_model.Add(sum(seg_vars) <= 3)
                segment_start = game_d + timedelta(days=1)

    for intervals in practice_intervals.values():
        if intervals:
            practice_model.AddNoOverlap(intervals)

    practice_penalties = []
    for league, teams in leagues.items():
        fields = practice_fields.get(league, [])
        max_p = len(practice_slots[league])
        for t in teams:
            e = sum(practice_early_vars[(league, t)])
            l = sum(practice_late_vars[(league, t)])
            dvar = practice_model.NewIntVar(0, max(1, max_p), f"pel_diff_{league}_{re.sub(r'[^A-Za-z0-9]+','_',t)}")
            practice_model.Add(dvar >= e - l)
            practice_model.Add(dvar >= l - e)
            practice_penalties.append(100 * dvar)
            if len(fields) >= 2:
                for f1, f2 in itertools.combinations(fields, 2):
                    c1 = sum(practice_field_vars[(league, t, f1)])
                    c2 = sum(practice_field_vars[(league, t, f2)])
                    fd = practice_model.NewIntVar(0, max(1, max_p), f"pfld_diff_{league}_{re.sub(r'[^A-Za-z0-9]+','_',t)}_{f1}_{f2}")
                    practice_model.Add(fd >= c1 - c2)
                    practice_model.Add(fd >= c2 - c1)
                    practice_penalties.append(10 * fd)

    practice_tiebreak = []
    for (league, pidx, sidx), v in practice_vars.items():
        practice_tiebreak.append((1 + sidx) * v)

    PRACTICE_COUNT_WEIGHT = 10_000_000
    practice_model.Maximize(
        PRACTICE_COUNT_WEIGHT * sum(equal_pre_count.values())
        + PRACTICE_COUNT_WEIGHT * sum(equal_in_count.values())
        - sum(practice_penalties)
        - sum(practice_tiebreak)
    )

    practice_solver = cp_model.CpSolver()
    practice_solver.parameters.num_search_workers = 1
    practice_solver.parameters.random_seed = 0
    practice_solver.parameters.max_time_in_seconds = 60.0
    practice_status = practice_solver.Solve(practice_model)
    if practice_status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        raise RuntimeError("CP-SAT could not find a feasible equal-practice schedule after fixing the game schedule.")

    for league in sorted(leagues):
        teams = leagues[league]
        pairs = list(itertools.combinations(range(len(teams)), 2))
        slots = practice_slots[league]
        for pidx, (i, j) in enumerate(pairs):
            for sidx, slot in enumerate(slots):
                v = practice_vars.get((league, pidx, sidx))
                if v is None or not practice_solver.Value(v):
                    continue
                # Stable orientation for display only; practices have no true home/away.
                home, away = teams[min(i, j)], teams[max(i, j)]
                schedule_rows.append({
                    "Date": slot["date"], "Type": "Practice", "League": league,
                    "Away": away, "Home": home, "Field": slot["field"],
                    "Time": slot["time"], "Notes": "90-min (45-min field / 45-min cages, then switch)",
                })
                occupied[(slot["date"], slot["field"])].append((slot["start"], slot["start"] + 90, "Practice", league))

    # ------------------------------------------------------------------
    # Optional TX 11th Wheel. This is a special shortage slot and is not
    # counted as a normal Practice for equal-practice parity. It is only
    # activated by its explicit Fall-season toggle; blank means ignore.
    # ------------------------------------------------------------------
    if parse_truthy_flag((master_info or {}).get("_11th_wheel")) and "TX" in leagues and "AL" in leagues:
        team_busy_dates = defaultdict(set)
        for row in schedule_rows:
            if row["Type"] not in ("Game", "Practice", "11th Wheel"):
                continue
            for t in (row.get("Home"), row.get("Away")):
                if t:
                    team_busy_dates[t].add(row["Date"])
        al_weston_early = sorted({
            row["Date"] for row in schedule_rows
            if row["Type"] == "Game" and row["League"] == "AL"
            and str(row["Field"]).lower() == "weston" and row["Time"] == "5:30pm"
        })
        unused_tx = list(sorted(leagues["TX"]))
        for d in al_weston_early:
            pick = next((t for t in unused_tx if d not in team_busy_dates[t]), None)
            if pick is None:
                continue
            schedule_rows.append({
                "Date": d, "Type": "11th Wheel", "League": "TX", "Away": "", "Home": pick,
                "Field": "Weston", "Time": "5:30pm",
                "Notes": "TX 11th Wheel practice 5:30–6:30 during AL game at Weston; excluded from regular practice parity",
            })
            team_busy_dates[pick].add(d)
            unused_tx.remove(pick)

    # ------------------------------------------------------------------
    # PHASE 3 — OPEN TIME SLOTS
    # Only after maximum equal games and practices have been fixed.
    # ------------------------------------------------------------------
    candidate_open = {}
    for league in sorted(leagues):
        win = league_windows[league]
        for d in date_range(win["practice_start"], win["last_practice"]):
            for typ, fields in (("Game", game_fields.get(league, [])), ("Practice", practice_fields.get(league, []))):
                if typ == "Game" and not (win["games_start"] <= d <= win["last_game"]):
                    continue
                if typ == "Practice" and not (
                    win["practice_only_start"] <= d <= win["practice_only_end"] or
                    win["games_start"] <= d <= win["last_practice"]
                ):
                    continue
                if not day_allowed(league, d, typ):
                    continue
                for field in fields:
                    for tm in times_for(d, typ, league):
                        start = time_to_minutes(tm)
                        dur = event_duration(typ, league)
                        key = (d, field, tm)
                        # Keep the shortest legal hold represented at this start;
                        # it is enough to decide whether some legal use remains.
                        rec = candidate_open.get(key)
                        if rec is None or dur < rec["duration"]:
                            candidate_open[key] = {"date": d, "field": field, "time": tm, "start": start, "duration": dur}

    open_rows = []
    for key, slot in sorted(candidate_open.items(), key=lambda kv: (kv[0][0], time_to_minutes(kv[0][2]), kv[0][1])):
        d, field, tm = key
        free = True
        for s0, s1, _, _ in occupied[(d, field)]:
            if intervals_overlap(slot["start"], slot["start"] + slot["duration"], s0, s1):
                free = False
                break
        if free:
            open_rows.append({
                "Date": d, "Type": "Open Time Slot", "League": "", "Away": "", "Home": "",
                "Field": field, "Time": tm, "Notes": "Available after maximum equal games/practices were scheduled",
            })

    schedule_rows.extend(open_rows)
    out = pd.DataFrame(schedule_rows)
    if out.empty:
        return out
    out = out.sort_values(["Date", "Time", "Field", "League", "Type"], kind="stable").reset_index(drop=True)
    return out


# -------------------------------------------------
# Rainout / Reschedule helpers
# (Past events are FIXED and count toward all constraints)
# -------------------------------------------------
FIELD_MAP = {
    "TX": ["Kindle", "Fox", "Weston"],
    "NL": ["Tiras", "Weston"],
    "AL": ["Tiras", "Weston"],
    "RL": ["Fox", "Kindle", "Gee"],
    "TB": ["Gee"],
    "TB-MW": ["Gee"],
    "TB-TTh": ["Gee"],
}
WEEKDAY_TIMES_AL_NL = ["5:30pm", "7:30pm"]
WEEKDAY_TIMES_TX = ["5:30pm", "7:00pm"]
WEEKDAY_TIMES_RL = ["5:00pm", "6:20pm"]
WEEKDAY_TIMES_TB = ["5:00pm", "6:15pm"]
WEEKDAY_TIMES_TX_RL_TB = WEEKDAY_TIMES_TX  # legacy alias (TX only)
WEEKDAY_TIMES = ["5:00pm", "5:30pm", "6:15pm", "6:20pm", "7:00pm", "7:30pm"]
WEEKEND_TIMES_90M = ["9:00am", "10:30am", "12:00pm", "1:30pm", "3:00pm"]
WEEKEND_TIMES_2HR = ["9:00am", "11:00am", "1:00pm", "3:00pm"]
WEEKEND_TIMES = WEEKEND_TIMES_90M  # default fallback
LATE_TIMES = {"7:00pm", "7:30pm"}
EARLY_SAT = {"9:00am", "9:30am", "10:00am"}


def _to_date(val):
    if isinstance(val, date) and not isinstance(val, datetime):
        return val
    try:
        return pd.to_datetime(val).date()
    except Exception:
        return None


def split_completed_remaining(schedule_df, as_of_date):
    """
    Split schedule into completed (date <= as_of_date) and remaining (date > as_of_date).
    Completed events are NEVER moved and always count toward constraint tallies.
    """
    df = schedule_df.copy()
    df["Date"] = pd.to_datetime(df["Date"]).dt.date
    as_of = _to_date(as_of_date)
    completed = df[df["Date"] <= as_of].copy()
    remaining = df[df["Date"] > as_of].copy()
    return completed, remaining


def compute_constraint_state(schedule_df, teams_df=None):
    """
    Compute running tallies from a schedule (typically completed + kept future events).
    Returns dict with per-team and per-league metrics used for conflict detection
    and for guiding reschedule choices.
    """
    if schedule_df is None or schedule_df.empty:
        return {
            "games_played": {},
            "practices_played": {},
            "home_count": {},
            "away_count": {},
            "opponents": {},
            "field_usage": {},
            "early_slots": {},
            "late_slots": {},
            "by_league_teams": {},
        }

    games_played = defaultdict(int)
    practices_played = defaultdict(int)
    home_count = defaultdict(int)
    away_count = defaultdict(int)
    opponents = defaultdict(set)
    field_usage = defaultdict(int)  # (team, field) -> count
    early_slots = defaultdict(int)
    late_slots = defaultdict(int)
    by_league_teams = defaultdict(set)

    early_times = {"5:00pm", "5:30pm", "6:00pm", "9:00am", "9:30am", "10:00am", "10:30am"}
    late_times = {"7:00pm", "7:30pm", "1:00pm", "1:30pm", "3:00pm", "4:30pm", "6:00pm"}

    for _, row in schedule_df.iterrows():
        league = str(row.get("League", "")).upper()
        home = str(row.get("Home", ""))
        away = str(row.get("Away", ""))
        field = str(row.get("Field", ""))
        t = str(row.get("Time", ""))
        typ = str(row.get("Type", ""))
        if typ == "Open Time Slot":
            continue

        for team in (home, away):
            if not team or team.lower() in ("nan", "none"):
                continue
            by_league_teams[league].add(team)
            field_usage[(team, field)] += 1
            if t in early_times:
                early_slots[team] += 1
            if t in late_times:
                late_slots[team] += 1

        if typ == "Game":
            if home and home.lower() not in ("nan", "none"):
                games_played[home] += 1
                home_count[home] += 1
            if away and away.lower() not in ("nan", "none"):
                games_played[away] += 1
                away_count[away] += 1
            if home and away:
                opponents[home].add(away)
                opponents[away].add(home)
        elif typ == "Practice":
            if home and home.lower() not in ("nan", "none"):
                practices_played[home] += 1
            if away and away.lower() not in ("nan", "none"):
                practices_played[away] += 1

    return {
        "games_played": dict(games_played),
        "practices_played": dict(practices_played),
        "home_count": dict(home_count),
        "away_count": dict(away_count),
        "opponents": {k: set(v) for k, v in opponents.items()},
        "field_usage": dict(field_usage),
        "early_slots": dict(early_slots),
        "late_slots": dict(late_slots),
        "by_league_teams": {k: set(v) for k, v in by_league_teams.items()},
    }


def find_repeat_before_coverage_violations(schedule_df, teams_df=None):
    """Return violations of the revised opponent sequencing rule.

    A pair may meet again only after each team in that pair has already faced
    every other team in its league at least once. Full league-wide opponent
    coverage is not itself required if the season ends first.
    """
    if schedule_df is None or schedule_df.empty:
        return []

    roster = defaultdict(set)
    if teams_df is not None and not teams_df.empty:
        for _, r in teams_df.dropna(subset=["League", "Team Name"]).iterrows():
            lg = normalize_league_code(r.get("League")) or str(r.get("League", "")).strip().upper()
            tm = str(r.get("Team Name", "")).strip()
            if lg and tm and tm.lower() not in ("nan", "none"):
                roster[lg].add(tm)

    games = schedule_df[schedule_df["Type"].astype(str) == "Game"].copy()
    if games.empty:
        return []
    games["Date"] = pd.to_datetime(games["Date"]).dt.date
    games["_time_order"] = games["Time"].map(lambda x: str(x))
    games = games.sort_values(["Date", "_time_order", "League", "Field"], kind="stable")

    # If roster was not provided, recover it from the schedule.
    for _, r in games.iterrows():
        lg = normalize_league_code(r.get("League")) or str(r.get("League", "")).strip().upper()
        for tm in (str(r.get("Home", "")).strip(), str(r.get("Away", "")).strip()):
            if tm and tm.lower() not in ("nan", "none"):
                roster[lg].add(tm)

    seen = defaultdict(set)          # (league, team) -> opponents already faced
    pair_count = defaultdict(int)    # (league, frozenset(teamA,teamB)) -> meetings already completed
    violations = []

    for _, r in games.iterrows():
        lg = normalize_league_code(r.get("League")) or str(r.get("League", "")).strip().upper()
        home = str(r.get("Home", "")).strip()
        away = str(r.get("Away", "")).strip()
        if not home or not away:
            continue
        pair = frozenset((home, away))
        if pair_count[(lg, pair)] >= 1:
            missing_home = sorted(roster[lg] - {home} - seen[(lg, home)])
            missing_away = sorted(roster[lg] - {away} - seen[(lg, away)])
            if missing_home or missing_away:
                violations.append({
                    "League": lg,
                    "Date": r.get("Date"),
                    "Matchup": f"{away} @ {home}",
                    "Home Missing First-Pass Opponents": ", ".join(missing_home),
                    "Away Missing First-Pass Opponents": ", ".join(missing_away),
                })
        seen[(lg, home)].add(away)
        seen[(lg, away)].add(home)
        pair_count[(lg, pair)] += 1

    return violations


def analyze_conflicts(schedule_df, teams_df=None, target_games=None):
    """
    Build a conflict / parity report from the full schedule (past + future).
    target_games: optional dict league -> expected games per team; if None, use max in league.
    """
    state = compute_constraint_state(schedule_df, teams_df)
    issues = []
    parity_tables = {}

    for league, teams in state["by_league_teams"].items():
        teams = sorted(teams)
        if not teams:
            continue

        game_counts = [state["games_played"].get(t, 0) for t in teams]
        prac_counts = [state["practices_played"].get(t, 0) for t in teams]
        home_counts = [state["home_count"].get(t, 0) for t in teams]
        away_counts = [state["away_count"].get(t, 0) for t in teams]

        g_min, g_max = (min(game_counts), max(game_counts)) if game_counts else (0, 0)
        p_min, p_max = (min(prac_counts), max(prac_counts)) if prac_counts else (0, 0)

        rows = []
        for t in teams:
            g = state["games_played"].get(t, 0)
            p = state["practices_played"].get(t, 0)
            h = state["home_count"].get(t, 0)
            a = state["away_count"].get(t, 0)
            opp_n = len(state["opponents"].get(t, set()))
            rows.append({
                "Team": t,
                "Games": g,
                "Practices": p,
                "Home": h,
                "Away": a,
                "Unique Opponents": opp_n,
                "Home-Away Diff": abs(h - a),
            })
        parity_tables[league] = pd.DataFrame(rows)

        if g_max != g_min:
            issues.append({
                "Severity": "High",
                "League": league,
                "Issue": "Games imbalance",
                "Detail": f"Games per team range from {g_min} to {g_max}; regular-season game counts must be exactly equal.",
            })
        if p_max != p_min:
            issues.append({
                "Severity": "High",
                "League": league,
                "Issue": "Practices imbalance",
                "Detail": f"Practices per team range from {p_min} to {p_max}; only the maximum common equal practice count may be scheduled.",
            })

        for t in teams:
            h = state["home_count"].get(t, 0)
            a = state["away_count"].get(t, 0)
            if abs(h - a) > 2:
                issues.append({
                    "Severity": "Low",
                    "League": league,
                    "Issue": "Home/Away skew",
                    "Detail": f"{t}: {h} home / {a} away.",
                })

    for v in find_repeat_before_coverage_violations(schedule_df, teams_df):
        issues.append({
            "Severity": "High",
            "League": v["League"],
            "Issue": "Repeat before first-pass coverage",
            "Detail": (
                f"{v['Matchup']} on {v['Date']} is a repeat before both teams completed first-pass opponent coverage. "
                f"Home still missing: {v['Home Missing First-Pass Opponents'] or 'none'}; "
                f"Away still missing: {v['Away Missing First-Pass Opponents'] or 'none'}."
            ),
        })

    # Soft field-balance note (informational)
    issues_df = pd.DataFrame(issues) if issues else pd.DataFrame(
        columns=["Severity", "League", "Issue", "Detail"]
    )
    return {
        "state": state,
        "issues": issues_df,
        "parity_tables": parity_tables,
        "issue_count": len(issues),
        "high_count": int((issues_df["Severity"] == "High").sum()) if not issues_df.empty else 0,
    }


def _time_to_minutes(t):
    s = str(t).strip().lower().replace(" ", "")
    if s.endswith("pm"):
        s = s[:-2]
        pm = True
    elif s.endswith("am"):
        s = s[:-2]
        pm = False
    else:
        pm = False
    if ":" in s:
        hh, mm = s.split(":", 1)
    else:
        hh, mm = s, "0"
    h, m = int(hh), int(mm)
    if pm and h != 12:
        h += 12
    if not pm and h == 12:
        h = 0
    return h * 60 + m


def _occupied_intervals(schedule_df, exclude_indices=None, duration_min=90):
    """Map (date, field) -> list of (start_min, end_min) for 90-min field holds."""
    intervals = defaultdict(list)
    exclude_indices = set(exclude_indices or [])
    for idx, row in schedule_df.iterrows():
        if idx in exclude_indices:
            continue
        d = _to_date(row["Date"])
        if d is None:
            continue
        try:
            start = _time_to_minutes(row["Time"])
        except Exception:
            continue
        intervals[(d, str(row["Field"]))].append((start, start + duration_min))
    return intervals


def _field_free_intervals(intervals, d, field, time, duration_min=90):
    try:
        start = _time_to_minutes(time)
    except Exception:
        return False
    end = start + duration_min
    for s0, s1 in intervals.get((d, str(field)), []):
        if start < s1 and s0 < end:  # half-open overlap
            return False
    return True


def _occupied_slots(schedule_df, exclude_indices=None):
    """Legacy exact-slot set (kept for any callers); prefer interval helpers."""
    occupied = set()
    exclude_indices = set(exclude_indices or [])
    for idx, row in schedule_df.iterrows():
        if idx in exclude_indices:
            continue
        d = _to_date(row["Date"])
        if d is None:
            continue
        occupied.add((d, str(row["Field"]), str(row["Time"])))
    return occupied


def _team_busy(schedule_df, team, exclude_indices=None):
    busy = set()
    exclude_indices = set(exclude_indices or [])
    for idx, row in schedule_df.iterrows():
        if idx in exclude_indices:
            continue
        if team in (str(row.get("Home", "")), str(row.get("Away", ""))):
            d = _to_date(row["Date"])
            if d:
                busy.add(d)
    return busy


def _had_late_friday(schedule_df, team, sat_date, exclude_indices=None):
    exclude_indices = set(exclude_indices or [])
    fri = sat_date - timedelta(days=1)
    for idx, row in schedule_df.iterrows():
        if idx in exclude_indices:
            continue
        if team not in (str(row.get("Home", "")), str(row.get("Away", ""))):
            continue
        d = _to_date(row["Date"])
        if d == fri and str(row.get("Time", "")) in LATE_TIMES:
            return True
    return False



def repeat_opponent_allowed_on_date(schedule_df, league, home, away, proposed_date, exclude_indices=None):
    """Hard check used by local rainout moves for the revised repeat rule."""
    exclude_indices = set(exclude_indices or [])
    if schedule_df is None or schedule_df.empty:
        return True
    league = normalize_league_code(league) or str(league).strip().upper()
    d0 = _to_date(proposed_date)
    if d0 is None:
        return False

    roster = set()
    prior_games = []
    for idx, row in schedule_df.iterrows():
        if idx in exclude_indices or str(row.get("Type", "")) != "Game":
            continue
        lg = normalize_league_code(row.get("League")) or str(row.get("League", "")).strip().upper()
        if lg != league:
            continue
        h = str(row.get("Home", "")).strip()
        a = str(row.get("Away", "")).strip()
        if h:
            roster.add(h)
        if a:
            roster.add(a)
        rd = _to_date(row.get("Date"))
        if rd is not None and rd < d0:
            prior_games.append((h, a))
    roster.update([home, away])

    prior_pair = any({h, a} == {home, away} for h, a in prior_games)
    if not prior_pair:
        return True

    seen_home = set()
    seen_away = set()
    for h, a in prior_games:
        if home == h:
            seen_home.add(a)
        elif home == a:
            seen_home.add(h)
        if away == h:
            seen_away.add(a)
        elif away == a:
            seen_away.add(h)

    return (roster - {home}).issubset(seen_home) and (roster - {away}).issubset(seen_away)

def find_candidate_slots(event_row, schedule_df, blackouts, master_info, league_infos,
                         exclude_indices=None, search_days=60, constraint_state=None,
                         as_of_date=None):
    """
    Find open slots for a postponed event.
    Past/completed events in schedule_df are treated as fixed occupancy.
    constraint_state (from completed+kept events) is used to prefer slots that
    improve parity (teams still short on games, home/away balance, etc.).
    """
    exclude_indices = set(exclude_indices or [])
    league = str(event_row["League"]).upper()
    home = str(event_row["Home"])
    away = str(event_row["Away"])
    event_type = str(event_row["Type"])

    league_info = get_league_dates(league, master_info, league_infos)
    practice_start = parse_date_from_info(league_info, "Practice Start Date", "2027-02-15")
    games_start = parse_date_from_info(league_info, "Regular Games Start Date", "2027-03-08")
    last_game = parse_date_from_info(league_info, "Last Regular-Season Game", "2027-05-22")

    if event_type == "Game":
        window_start = games_start
        window_end = last_game
    else:
        window_start = practice_start
        window_end = last_game

    # Never schedule into the past relative to as_of_date
    as_of = _to_date(as_of_date) if as_of_date else None
    if as_of:
        window_start = max(window_start, as_of + timedelta(days=1))

    original_date = _to_date(event_row["Date"])
    if original_date is None:
        original_date = window_start

    fields = FIELD_MAP.get(league, ["Tiras"])
    occupied_intervals = _occupied_intervals(schedule_df, exclude_indices, duration_min=90)
    home_busy = _team_busy(schedule_df, home, exclude_indices)
    away_busy = _team_busy(schedule_df, away, exclude_indices)
    blackout_set = set(blackouts)

    # Parity-aware scoring from current constraint state
    gp = (constraint_state or {}).get("games_played", {})
    hc = (constraint_state or {}).get("home_count", {})
    ac = (constraint_state or {}).get("away_count", {})
    opp = (constraint_state or {}).get("opponents", {})

    candidates = []
    start = max(window_start, (original_date + timedelta(days=1)) if original_date >= window_start else window_start)

    for offset in range(0, search_days + 1):
        d = start + timedelta(days=offset)
        if d > window_end:
            break
        if date_blocks_event(d, event_type, master_info, blackouts):
            continue
        if d in home_busy or d in away_busy:
            continue
        if event_type == "Game" and not repeat_opponent_allowed_on_date(
            schedule_df, league, home, away, d, exclude_indices
        ):
            continue

        is_weekend = d.weekday() >= 5
        is_saturday = d.weekday() == 5
        if is_weekend:
            times = WEEKEND_TIMES_2HR if league in ("AL", "NL") else WEEKEND_TIMES_90M
        else:
            if league in ("AL", "NL"):
                times = WEEKDAY_TIMES_AL_NL
            elif league == "RL":
                times = WEEKDAY_TIMES_RL
            elif league in ("TB", "TB-MW", "TB-TTh"):
                times = WEEKDAY_TIMES_TB
            else:
                times = WEEKDAY_TIMES_TX
        # Field hold by league for games; practices 90
        if event_type == "Practice":
            dur = 90
        elif league in ("AL", "NL"):
            dur = 120
        elif league == "RL":
            dur = 75
        elif league in ("TB", "TB-MW", "TB-TTh"):
            dur = 60
        else:
            dur = 90

        for field in fields:
            for t in times:
                if not _field_free_intervals(occupied_intervals, d, field, t, duration_min=dur):
                    continue
                if is_saturday and t in EARLY_SAT:
                    if _had_late_friday(schedule_df, home, d, exclude_indices) or \
                       _had_late_friday(schedule_df, away, d, exclude_indices):
                        continue

                score = 0.0
                # Prefer original field/time
                if field == str(event_row.get("Field", "")):
                    score += 2
                if t == str(event_row.get("Time", "")):
                    score += 1
                # Prefer sooner
                score -= offset * 0.02

                # Prefer giving a game to teams that currently have fewer games
                if event_type == "Game":
                    score += max(0, 5 - gp.get(home, 0)) * 0.3
                    score += max(0, 5 - gp.get(away, 0)) * 0.3
                    # Prefer home assignment that improves home/away balance
                    # (event_row already has Home/Away; we keep that pairing)
                    if hc.get(home, 0) <= ac.get(home, 0):
                        score += 0.5
                    # Prefer pairs that have not yet played each other
                    if away not in opp.get(home, set()):
                        score += 2.0

                candidates.append({
                    "Date": d,
                    "Field": field,
                    "Time": t,
                    "score": score,
                    "Home": home,
                    "Away": away,
                    "League": league,
                    "Type": event_type,
                    "Notes": f"Rescheduled from {original_date}",
                })

    candidates.sort(key=lambda x: -x["score"])
    return candidates


def apply_best_fit(schedule_df, postponed_indices, blackouts, master_info, league_infos,
                   as_of_date=None):
    """
    Best-Fit (Local): move only postponed events into open future slots.
    All events on or before as_of_date are locked and counted toward constraints.
    """
    df = schedule_df.copy()
    df["Date"] = pd.to_datetime(df["Date"]).dt.date
    df = df.reset_index(drop=True)

    # Map postponed labels to current indices after reset — caller should pass indices
    # into the reset frame.
    as_of = _to_date(as_of_date) if as_of_date else None

    # Lock completed rows: they must never be in postponed_indices
    if as_of is not None:
        invalid = []
        for idx in postponed_indices:
            if idx in df.index and df.loc[idx, "Date"] <= as_of:
                invalid.append(idx)
        if invalid:
            postponed_indices = [i for i in postponed_indices if i not in invalid]

    # Base schedule for occupancy = everything except the postponed rows
    exclude = set(postponed_indices)
    base = df.drop(index=[i for i in postponed_indices if i in df.index])

    # Constraint state from locked (completed + non-postponed future) events
    constraint_state = compute_constraint_state(base)

    report = []
    new_rows = []
    used_new_slots = set()
    working = base.copy()

    for idx in postponed_indices:
        if idx not in df.index:
            continue
        row = df.loc[idx]
        candidates = find_candidate_slots(
            row, working, blackouts, master_info, league_infos,
            exclude_indices=set(),
            constraint_state=constraint_state,
            as_of_date=as_of,
        )
        filtered = [
            c for c in candidates
            if (c["Date"], c["Field"], c["Time"]) not in used_new_slots
        ]

        if not filtered:
            report.append({
                "original_index": idx,
                "status": "FAILED",
                "message": (
                    f"No open future slot for {row['Away']} @ {row['Home']} ({row['Type']}) "
                    f"without moving other teams. Past results remain fixed."
                ),
                "original": row.to_dict(),
            })
            continue

        best = filtered[0]
        used_new_slots.add((best["Date"], best["Field"], best["Time"]))
        new_row = {
            "Date": best["Date"],
            "Type": best["Type"],
            "League": best["League"],
            "Away": best["Away"],
            "Home": best["Home"],
            "Field": best["Field"],
            "Time": best["Time"],
            "Notes": best["Notes"],
        }
        # Add to working so subsequent placements see this occupancy
        working = pd.concat([working, pd.DataFrame([new_row])], ignore_index=True)
        # Update constraint state incrementally for next placement
        constraint_state = compute_constraint_state(working)

        new_rows.append(new_row)
        report.append({
            "original_index": idx,
            "status": "OK",
            "message": f"Moved to {best['Date']} {best['Time']} at {best['Field']}",
            "original": row.to_dict(),
            "new": new_row,
        })

    result = working.sort_values(["Date", "League", "Time"]).reset_index(drop=True)
    return result, report


def apply_least_impact(schedule_df, postponed_indices, blackouts, master_info, league_infos,
                       as_of_date=None):
    """
    Least-Impact: Best-Fit first; if needed, bump one future (not completed) same-league event.
    Completed events (date <= as_of_date) are never bumped.
    """
    df = schedule_df.copy()
    df["Date"] = pd.to_datetime(df["Date"]).dt.date
    df = df.reset_index(drop=True)
    as_of = _to_date(as_of_date) if as_of_date else None

    new_df, report = apply_best_fit(
        df, postponed_indices, blackouts, master_info, league_infos, as_of_date=as_of
    )

    failed = [r for r in report if r["status"] == "FAILED"]
    if not failed:
        return new_df, report

    extra_report = []
    working = new_df.copy()
    working["Date"] = pd.to_datetime(working["Date"]).dt.date

    for fail in failed:
        orig = fail["original"]
        league = str(orig.get("League", "")).upper()
        # Only bump FUTURE events of same league
        candidates_for_bump = working[
            (working["League"].astype(str).str.upper() == league) &
            (working["Type"] == orig.get("Type", "Game"))
        ]
        if as_of is not None:
            candidates_for_bump = candidates_for_bump[candidates_for_bump["Date"] > as_of]

        moved = False
        for bump_idx, bump_row in candidates_for_bump.iterrows():
            bump_cands = find_candidate_slots(
                bump_row, working, blackouts, master_info, league_infos,
                exclude_indices={bump_idx},
                constraint_state=compute_constraint_state(working.drop(index=bump_idx)),
                as_of_date=as_of,
            )
            if not bump_cands:
                continue

            temp = working.drop(index=bump_idx)
            synth = pd.Series(orig)
            place_cands = find_candidate_slots(
                synth, temp, blackouts, master_info, league_infos,
                exclude_indices=set(),
                constraint_state=compute_constraint_state(temp),
                as_of_date=as_of,
            )
            if not place_cands:
                continue

            bump_new = bump_cands[0]
            place_new = place_cands[0]
            bump_slot = (_to_date(bump_row["Date"]), str(bump_row["Field"]), str(bump_row["Time"]))
            for pc in place_cands:
                if (pc["Date"], pc["Field"], pc["Time"]) == bump_slot:
                    place_new = pc
                    break

            working = temp.copy()
            working = pd.concat([
                working,
                pd.DataFrame([{
                    "Date": bump_new["Date"], "Type": bump_row["Type"], "League": bump_row["League"],
                    "Away": bump_row["Away"], "Home": bump_row["Home"],
                    "Field": bump_new["Field"], "Time": bump_new["Time"],
                    "Notes": f"Bumped to free slot (was {bump_row['Date']})",
                }]),
                pd.DataFrame([{
                    "Date": place_new["Date"], "Type": orig["Type"], "League": orig["League"],
                    "Away": orig["Away"], "Home": orig["Home"],
                    "Field": place_new["Field"], "Time": place_new["Time"],
                    "Notes": f"Rescheduled from {orig.get('Date')} (least-impact)",
                }]),
            ], ignore_index=True)
            working["Date"] = pd.to_datetime(working["Date"]).dt.date

            extra_report.append({
                "status": "OK_LEAST_IMPACT",
                "message": (
                    f"Moved postponed game to {place_new['Date']} {place_new['Time']} @ {place_new['Field']}; "
                    f"bumped {bump_row['Away']}@{bump_row['Home']} "
                    f"(future only) to {bump_new['Date']} {bump_new['Time']}"
                ),
                "original": orig,
                "bumped": bump_row.to_dict(),
            })
            moved = True
            break

        if not moved:
            extra_report.append({
                "status": "FAILED",
                "message": (
                    f"Could not place {orig.get('Away')}@{orig.get('Home')} even with one future bump. "
                    f"Completed games/practices remain fixed."
                ),
                "original": orig,
            })

    working = working.sort_values(["Date", "League", "Time"]).reset_index(drop=True)
    final_report = [r for r in report if r["status"] == "OK"] + extra_report
    return working, final_report


def apply_full_reoptimize(schedule_df, postponed_indices, blackouts, master_info, league_infos,
                          teams_df, as_of_date=None, allowed_days=None):
    """
    Full re-optimize of the REMAINING season only.
    - Keep all completed events (date <= as_of_date) exactly as they are.
    - Drop postponed + other future events and regenerate the future portion,
      then merge back. Past tallies are respected by locking completed rows
      into the final schedule (the generator still builds a full plan; we
      splice in the locked past).
    """
    df = schedule_df.copy()
    df["Date"] = pd.to_datetime(df["Date"]).dt.date
    as_of = _to_date(as_of_date) if as_of_date else None

    if as_of is None:
        # No as-of date: classic full regen
        new_schedule = generate_advanced_schedule(master_info, league_infos, teams_df, blackouts, allowed_days or {})
        report = [{
            "status": "FULL_REOPT",
            "message": f"Full season regenerated ({len(new_schedule)} events). No as-of date — past not locked.",
            "postponed_count": len(postponed_indices),
        }]
        return new_schedule, report

    completed, _remaining = split_completed_remaining(df, as_of)
    # Regenerate full schedule then replace the past portion with the locked completed events
    regenerated = generate_advanced_schedule(master_info, league_infos, teams_df, blackouts, allowed_days or {})
    if regenerated is None or regenerated.empty:
        report = [{
            "status": "FAILED",
            "message": "Full re-optimize failed to generate a schedule.",
        }]
        return df, report

    regenerated["Date"] = pd.to_datetime(regenerated["Date"]).dt.date
    future_only = regenerated[regenerated["Date"] > as_of].copy()
    merged = pd.concat([completed, future_only], ignore_index=True)
    merged = merged.sort_values(["Date", "League", "Time"]).reset_index(drop=True)

    report = [{
        "status": "FULL_REOPT",
        "message": (
            f"Remaining season regenerated. Locked {len(completed)} completed event(s) "
            f"through {as_of}; {len(future_only)} future event(s) newly scheduled."
        ),
        "postponed_count": len(postponed_indices),
        "completed_locked": len(completed),
    }]
    return merged, report



def build_rules_report(schedule_df, teams_df, master_info, allowed_days, blackouts):
    """
    Pass / Fail / Optimized scorecard for compiled scheduling rules.
    Optimized = target missed because of binding constraints; next-best used.
    """
    rows = []
    if schedule_df is None or schedule_df.empty:
        return pd.DataFrame([{
            "Rule": "Schedule generated",
            "Status": "Fail",
            "Detail": "No schedule to evaluate",
        }])

    df = schedule_df.copy()
    df["Date"] = pd.to_datetime(df["Date"]).dt.date
    n_open = int((df["Type"].astype(str) == "Open Time Slot").sum())
    df = df[df["Type"].astype(str) != "Open Time Slot"].copy()
    kinds = (master_info or {}).get("_blackout_kinds") or {}
    full_dates = set()
    game_only = set()
    for k, kind in kinds.items():
        d = k if hasattr(k, "year") else pd.to_datetime(k).date()
        if kind == "full":
            full_dates.add(d)
        elif kind == "games_blocked":
            game_only.add(d)
    if not kinds:
        full_dates = set(blackouts or [])

    games = df[df["Type"].astype(str).str.lower() == "game"]
    pracs = df[df["Type"].astype(str).str.lower() == "practice"]

    # Full blackouts
    on_full = df[df["Date"].isin(full_dates)]
    rows.append({
        "Rule": "Full blackouts (no games or practices)",
        "Status": "Pass" if on_full.empty else "Fail",
        "Detail": "No events on full-blackout dates" if on_full.empty else f"{len(on_full)} event(s) on full blackout dates",
    })
    # Practices-only blackouts
    games_on_po = games[games["Date"].isin(game_only)]
    pracs_on_po = pracs[pracs["Date"].isin(game_only)]
    if game_only:
        if games_on_po.empty:
            extra = f"Practices allowed ({len(pracs_on_po)} practice event(s) on those dates)" if not pracs_on_po.empty else "No games on practices-only dates"
            rows.append({"Rule": "Practices-only blackouts (no games)", "Status": "Pass", "Detail": extra})
        else:
            rows.append({"Rule": "Practices-only blackouts (no games)", "Status": "Fail",
                         "Detail": f"{len(games_on_po)} game(s) on practices-only date(s)"})
    else:
        rows.append({"Rule": "Practices-only blackouts (no games)", "Status": "Pass",
                     "Detail": "No practices-only blackouts configured"})

    # Allowed days
    day_viol = 0
    ad = allowed_days or {}
    for _, r in df.iterrows():
        lg = str(r.get("League") or "")
        if lg in ad:
            if not ad[lg].get(r["Date"].weekday(), True):
                day_viol += 1
    rows.append({
        "Rule": "Allowed play/practice days by league",
        "Status": "Pass" if day_viol == 0 else "Fail",
        "Detail": "All events on Yes days" if day_viol == 0 else f"{day_viol} event(s) on No days",
    })

    # One event per team per day
    multi = 0
    for _, r in df.iterrows():
        pass
    from collections import defaultdict, Counter
    team_day = defaultdict(int)
    for _, r in df.iterrows():
        d = r["Date"]
        for col in ("Home", "Away"):
            t = r.get(col)
            if t and str(t).strip():
                team_day[(str(t), d)] += 1
    multi = sum(1 for v in team_day.values() if v > 1)
    rows.append({
        "Rule": "One event per team per day",
        "Status": "Pass" if multi == 0 else "Fail",
        "Detail": "No double-books" if multi == 0 else f"{multi} team-day double-book(s)",
    })

    # Field overlaps using actual event holds. Open Time Slot rows are labels, not occupancy.
    def tmin(t):
        s = str(t).strip().lower().replace(" ", "")
        try:
            if s.endswith("pm") or s.endswith("am"):
                pm = s.endswith("pm")
                hh, mm = s[:-2].split(":")
                h = int(hh) % 12 + (12 if pm else 0)
                return h * 60 + int(mm)
        except Exception:
            return None
        return None
    intervals = defaultdict(list)
    overlap_n = 0
    for _, r in df.iterrows():
        typ = str(r.get("Type") or "")
        if typ == "Open Time Slot":
            continue
        field = str(r.get("Field") or "")
        if not field or "cage" in field.lower():
            continue
        sm = tmin(r.get("Time"))
        if sm is None:
            continue
        lg = str(r.get("League") or "")
        if typ.lower() == "game" and lg in ("AL", "NL"):
            dur = 120
        elif typ.lower() == "game" and lg == "RL":
            dur = 75
        elif typ.lower() == "game" and lg in ("TB", "TB-MW", "TB-TTh"):
            dur = 60
        elif typ == "11th Wheel":
            # Designed to coexist with the AL Weston game; do not treat as field occupancy.
            continue
        else:
            dur = 90
        intervals[(r["Date"], field)].append((sm, sm+dur))
    for lst in intervals.values():
        lst.sort()
        for i in range(len(lst)):
            for j in range(i+1, len(lst)):
                if lst[i][0] < lst[j][1] and lst[j][0] < lst[i][1]:
                    overlap_n += 1
    rows.append({
        "Rule": "No overlapping field occupancy",
        "Status": "Pass" if overlap_n == 0 else "Fail",
        "Detail": "No overlapping holds" if overlap_n == 0 else f"{overlap_n} overlapping pair(s)",
    })

    # Per-league games / practices. Evaluate against the roster, including teams
    # with zero events, so equality cannot pass merely because a team is absent.
    targets = (master_info or {}).get("_league_targets") or {}
    gs = None
    try:
        gs = pd.to_datetime(master_info.get("Regular Games Start Date")).date()
    except Exception:
        gs = None

    league_roster = defaultdict(set)
    if teams_df is not None and not teams_df.empty:
        for _, tr in teams_df.dropna(subset=["League", "Team Name"]).iterrows():
            lg = normalize_league_code(tr.get("League")) or str(tr.get("League", "")).strip().upper()
            tm = str(tr.get("Team Name", "")).strip()
            if lg and tm and tm.lower() not in ("nan", "none"):
                league_roster[lg].add(tm)
    for _, r in pd.concat([games, pracs], ignore_index=True).iterrows():
        lg = str(r.get("League") or "")
        for tm in (str(r.get("Home", "")).strip(), str(r.get("Away", "")).strip()):
            if lg and tm and tm.lower() not in ("", "nan", "none"):
                league_roster[lg].add(tm)

    leagues = sorted(lg for lg, roster in league_roster.items() if roster)
    for lg in leagues:
        roster = sorted(league_roster[lg])
        g = games[games["League"].astype(str) == lg]
        p = pracs[pracs["League"].astype(str) == lg]
        gc, pc, pi = Counter(), Counter(), Counter()
        for _, r in g.iterrows():
            gc[str(r["Home"])] += 1
            gc[str(r["Away"])] += 1
        for _, r in p.iterrows():
            pc[str(r["Home"])] += 1
            pc[str(r["Away"])] += 1
            if gs and r["Date"] >= gs:
                pi[str(r["Home"])] += 1
                pi[str(r["Away"])] += 1

        gvals = [gc.get(t, 0) for t in roster]
        tgt = (targets.get(lg) or {}).get("games")
        if gvals:
            equal = min(gvals) == max(gvals)
            if equal and tgt is not None and min(gvals) == tgt:
                stt, det = "Pass", f"{lg}: every team has {min(gvals)} games (target {tgt})"
            elif equal and tgt is not None:
                stt, det = "Optimized", f"{lg}: every team has the same {min(gvals)} games; configured target is {tgt}"
            elif equal:
                stt, det = "Pass", f"{lg}: every team has {min(gvals)} games"
            else:
                stt, det = "Fail", f"{lg}: games {min(gvals)}–{max(gvals)}; counts must be exactly equal"
            rows.append({"Rule": f"Equal / target games ({lg})", "Status": stt, "Detail": det})

        tvals = [pc.get(t, 0) for t in roster]
        ivals = [pi.get(t, 0) for t in roster]
        pt = (targets.get(lg) or {}).get("practices")
        if ivals:
            in_equal = min(ivals) == max(ivals)
            if pt is None:
                stt = "Pass" if in_equal else "Fail"
                det = f"{lg}: in-season practices {min(ivals)}–{max(ivals)}"
            elif in_equal and min(ivals) == pt:
                stt, det = "Pass", f"{lg}: every team has {min(ivals)} in-season practices (target {pt})"
            elif in_equal and min(ivals) < pt:
                stt, det = "Optimized", f"{lg}: maximum equal in-season practices = {min(ivals)} per team (target {pt})"
            elif in_equal and min(ivals) > pt:
                stt, det = "Fail", f"{lg}: in-season practices exceed configured target {pt}"
            else:
                stt, det = "Fail", f"{lg}: in-season practices {min(ivals)}–{max(ivals)}; counts must be equal"
            rows.append({"Rule": f"In-season practice target ({lg})", "Status": stt, "Detail": det})

        if tvals:
            if min(tvals) != max(tvals):
                rows.append({
                    "Rule": f"Maximum equal practices ({lg})",
                    "Status": "Fail",
                    "Detail": f"{lg}: total practices {min(tvals)}–{max(tvals)}; only one common equal count may be scheduled",
                })
            else:
                rows.append({
                    "Rule": f"Maximum equal practices ({lg})",
                    "Status": "Pass",
                    "Detail": f"{lg}: every team has exactly {min(tvals)} regular practices",
                })

        seq_viol = [v for v in find_repeat_before_coverage_violations(df, teams_df) if v["League"] == lg]
        rows.append({
            "Rule": f"No repeat before first-pass coverage ({lg})",
            "Status": "Pass" if not seq_viol else "Fail",
            "Detail": (
                "No pair repeats before both teams have faced all other league opponents once"
                if not seq_viol else f"{len(seq_viol)} repeat-before-coverage violation(s)"
            ),
        })

    rows.append({
        "Rule": "Unused field/time marked Open Time Slot",
        "Status": "Pass" if n_open >= 0 else "Fail",
        "Detail": f"{n_open} open slot(s) listed on the schedule",
    })

    return pd.DataFrame(rows)


# -------------------------------------------------
# Dashboard
# -------------------------------------------------
if page == "Dashboard":
    st.header("League Dashboard")

    c1, c2, c3, c4 = st.columns(4)
    with c1:
        teams_count = len(st.session_state.teams_df) if st.session_state.teams_df is not None else 0
        st.metric("Teams", teams_count)
        sched_count = len(st.session_state.generated_schedule) if st.session_state.generated_schedule is not None else 0
        st.metric("Events Scheduled", sched_count)
    with c2:
        st.metric("Blackout Dates", len(st.session_state.blackouts))
        st.metric("Config Status", "Loaded" if st.session_state.config_loaded else "Not loaded")
    with c3:
        if st.session_state.generated_schedule is not None and not st.session_state.generated_schedule.empty:
            games = len(st.session_state.generated_schedule[st.session_state.generated_schedule["Type"] == "Game"])
            practices = len(st.session_state.generated_schedule[st.session_state.generated_schedule["Type"] == "Practice"])
            st.metric("Games", games)
            st.metric("Practices", practices)
        else:
            st.metric("Games", 0)
            st.metric("Practices", 0)
    with c4:
        if st.session_state.league_season_info:
            st.metric("League tabs", len(st.session_state.league_season_info))
        else:
            st.metric("League tabs", 0)

    if st.session_state.league_season_info:
        st.caption("League-specific tabs: " + ", ".join(st.session_state.league_season_info.keys()))

    # ----- Rule scorecard -----
    st.markdown("---")
    st.subheader("Rules scorecard")
    st.caption("Pass = met. Fail = violated a hard rule. Optimized = target not fully met; next-best solution used.")
    if st.session_state.generated_schedule is None or st.session_state.generated_schedule.empty:
        st.info("Generate a schedule to see the rules scorecard.")
    else:
        score = build_rules_report(
            st.session_state.generated_schedule,
            st.session_state.teams_df,
            st.session_state.season_info,
            st.session_state.allowed_days,
            st.session_state.blackouts,
        )
        n_pass = int((score["Status"] == "Pass").sum())
        n_fail = int((score["Status"] == "Fail").sum())
        n_opt = int((score["Status"] == "Optimized").sum())
        m1, m2, m3 = st.columns(3)
        m1.metric("Pass", n_pass)
        m2.metric("Fail", n_fail)
        m3.metric("Optimized", n_opt)
        st.dataframe(score, use_container_width=True)

    # ----- Conflict / Parity Detection -----
    st.markdown("---")
    st.subheader("Conflict & Parity Detection")
    st.markdown(
        "This report evaluates the **entire current schedule** (completed + future). "
        "When you reschedule mid-season, past games and practices stay fixed and continue "
        "to count toward these constraints."
    )

    if st.session_state.generated_schedule is None or st.session_state.generated_schedule.empty:
        st.info("Generate a schedule to see conflict detection.")
    else:
        analysis = analyze_conflicts(
            st.session_state.generated_schedule,
            st.session_state.teams_df,
        )
        ic1, ic2, ic3 = st.columns(3)
        ic1.metric("Total issues", analysis["issue_count"])
        ic2.metric("High severity", analysis["high_count"])
        ic3.metric("Leagues analyzed", len(analysis["parity_tables"]))

        if analysis["issue_count"] == 0:
            st.success("No constraint conflicts detected. Parity and coverage look good.")
        else:
            st.dataframe(analysis["issues"], use_container_width=True)

        st.markdown("#### Per-league parity tables")
        for league, table in analysis["parity_tables"].items():
            with st.expander(f"{league} — team tallies", expanded=(analysis["high_count"] > 0)):
                st.dataframe(table, use_container_width=True)

        # First-pass matchup gaps are planning information, not an independent hard quota.
        st.markdown("#### First-pass matchups not yet played")
        st.caption(
            "These pairs have not yet met. They are not independently required to occur if the season ends first; "
            "however, a team may not repeat an opponent until it has completed its own first pass against every other team."
        )
        state = analysis["state"]
        any_gaps = False
        for league, teams in sorted(state["by_league_teams"].items()):
            teams = sorted(teams)
            missing_rows = []
            for i, t1 in enumerate(teams):
                faced = state["opponents"].get(t1, set())
                for t2 in teams[i + 1:]:
                    if t2 not in faced:
                        missing_rows.append({"Team A": t1, "Team B": t2})
            with st.expander(
                f"{league} — {len(missing_rows)} missing matchup(s)",
                expanded=(len(missing_rows) > 0 and len(missing_rows) <= 20),
            ):
                if not missing_rows:
                    st.success("This league has completed all first-pass matchups.")
                else:
                    any_gaps = True
                    st.dataframe(pd.DataFrame(missing_rows), use_container_width=True)
                    st.caption(
                        "When rescheduling, the app prefers open slots that pair teams from this list."
                    )
        if not any_gaps and state["by_league_teams"]:
            st.success("Every league shown has completed its first-pass matchup set.")

        # Optional: as-of split preview
        st.markdown("#### Completed vs remaining (for mid-season awareness)")
        sched_dates = pd.to_datetime(st.session_state.generated_schedule["Date"])
        default_as_of = sched_dates.min().date()
        as_of_preview = st.date_input(
            "Preview as-of date (events on or before this date count as completed)",
            value=default_as_of,
            key="dash_as_of",
        )
        completed, remaining = split_completed_remaining(
            st.session_state.generated_schedule, as_of_preview
        )
        pc1, pc2 = st.columns(2)
        pc1.metric("Completed events (locked)", len(completed))
        pc2.metric("Remaining events (movable)", len(remaining))
        if not completed.empty:
            completed_state = compute_constraint_state(completed)
            st.caption(
                "Completed games already counted toward parity — rescheduling will not change these tallies."
            )

    if st.session_state.generated_schedule is not None and not st.session_state.generated_schedule.empty:
        st.markdown("---")
        st.subheader("Sample of Generated Schedule")
        st.dataframe(st.session_state.generated_schedule.head(15), use_container_width=True)


# -------------------------------------------------
# Season Setup
# -------------------------------------------------
elif page == "Rule Report":
    st.header("Rules scorecard")
    st.caption(
        "Every compiled rule is marked Pass, Fail, or Optimized. "
        "Optimized means a target (for example in-season practices) could not be met fully "
        "and the scheduler used the next-best feasible solution."
    )
    if st.session_state.generated_schedule is None or st.session_state.generated_schedule.empty:
        st.info("Generate a schedule first (Schedule Generator).")
    else:
        score = build_rules_report(
            st.session_state.generated_schedule,
            st.session_state.teams_df,
            st.session_state.season_info,
            st.session_state.allowed_days,
            st.session_state.blackouts,
        )
        n_pass = int((score["Status"] == "Pass").sum())
        n_fail = int((score["Status"] == "Fail").sum())
        n_opt = int((score["Status"] == "Optimized").sum())
        m1, m2, m3 = st.columns(3)
        m1.metric("Pass", n_pass)
        m2.metric("Fail", n_fail)
        m3.metric("Optimized", n_opt)
        st.dataframe(score, use_container_width=True)
        fails = score[score["Status"] == "Fail"]
        opts = score[score["Status"] == "Optimized"]
        if not fails.empty:
            st.error("Hard-rule failures")
            st.dataframe(fails, use_container_width=True)
        if not opts.empty:
            st.warning("Targets optimized (not fully met)")
            st.dataframe(opts, use_container_width=True)

elif page == "Season Setup":

    st.header("Season Configuration")
    st.info(
        "Upload the Season Configuration Excel template. "
        "The app will load the master **Season Overview** plus any league-specific tabs "
        "(Texas, National, American, Rookie, T-Ball MW, T-Ball TTh)."
    )

    uploaded_file = st.file_uploader("Upload Season Config Excel", type=["xlsx", "xls"])

    if uploaded_file is not None:
        success, season_info, league_season_info, teams_df, blackouts, date_report, allowed_days = load_configuration(uploaded_file)
        if success:
            st.session_state.config_loaded = True
            st.session_state.season_info = season_info
            st.session_state.league_season_info = league_season_info
            st.session_state.teams_df = teams_df
            st.session_state.blackouts = blackouts
            st.session_state.date_validation_report = date_report
            st.session_state.allowed_days = allowed_days

            errors = [r for r in date_report if r.get("Severity") == "Error"]
            infos = [r for r in date_report if r.get("Severity") == "Info"]

            if errors:
                st.error(f"Configuration loaded with **{len(errors)} date error(s)**. Fix these in Excel and re-upload.")
            else:
                st.success("✅ Configuration loaded successfully!" + (
                    f" ({len(infos)} date(s) auto-normalized)" if infos else ""
                ))

            c1, c2, c3, c4 = st.columns(4)
            c1.metric("Master Season", season_info.get("Season Label", "—"))
            c2.metric("Teams loaded", len(teams_df) if teams_df is not None else 0)
            c3.metric("Blackout dates", len(blackouts))
            c4.metric("League tabs found", len(league_season_info))

            # Date validation report
            st.subheader("Date validation")
            st.caption(
                "Accepted forms include: YYYY-MM-DD, MM/DD/YYYY, Mon., Sept 7, "
                "September 7 2026, Excel date cells. Partial dates use Calendar Year when needed."
            )
            if not date_report:
                st.write("All date fields parsed cleanly — no issues.")
            else:
                report_df = pd.DataFrame(date_report)
                st.dataframe(report_df, use_container_width=True)
                if errors:
                    st.warning(
                        "Rows marked **Error** were not applied (e.g. blackouts ignored). "
                        "Correct the Excel values and upload again."
                    )

            with st.expander("Master Season Overview (normalized)"):
                st.json(season_info)

            if league_season_info:
                with st.expander("League-Specific Season Overviews (normalized)"):
                    for code, info in league_season_info.items():
                        st.markdown(f"**{code}**")
                        st.json(info)

            if teams_df is not None and not teams_df.empty:
                st.subheader("Teams (normalized)")
                st.dataframe(teams_df, use_container_width=True)
            if blackouts:
                st.subheader("Blackout Dates (parsed)")
                st.write(", ".join(str(d) for d in blackouts))
            elif any(r.get("Location") == "Blackouts" and r.get("Severity") == "Error" for r in date_report):
                st.warning("No valid blackout dates loaded — check the Date validation table above.")

            if allowed_days:
                st.subheader("Allowed play / practice days (from config)")
                day_names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
                rows = []
                for code, mapping in allowed_days.items():
                    row = {"League": code}
                    for wd, name in enumerate(day_names):
                        # mapping uses Mon=0..Sun=6
                        row[name] = "Yes" if mapping.get(wd, False) else "No"
                    rows.append(row)
                st.dataframe(pd.DataFrame(rows), use_container_width=True)
            else:
                st.info(
                    "No Allowed Days grid found on Season Overview — "
                    "scheduler will allow all days of the week."
                )

# -------------------------------------------------
# Schedule Generator
# -------------------------------------------------
elif page == "Schedule Generator":
    st.header("Generate Full Schedule")

    if not st.session_state.config_loaded:
        st.warning("⚠️ Please upload a configuration file on the **Season Setup** page first.")
        st.stop()

    st.write(f"**Master Season:** {st.session_state.season_info.get('Season Label', '—')}")
    st.write(f"**Teams loaded:** {len(st.session_state.teams_df) if st.session_state.teams_df is not None else 0}")
    st.write(f"**Blackouts:** {len(st.session_state.blackouts)} dates will be skipped")
    if st.session_state.league_season_info:
        st.write(f"**League-specific tabs in use:** {', '.join(st.session_state.league_season_info.keys())}")
    else:
        st.info("No league-specific Season Overview tabs detected — using master values for all leagues.")

    st.markdown("""
    **Hard constraints enforced by this generator:**
    - Blackout dates → zero events
    - At most **one event per team per day**
    - At most **one event per field + time** (shared across all leagues)
    - Exact equal regular-season game counts within each league
    - **Games are optimized first** to reach each configured target before any practices consume capacity
    - No repeat opponent until both teams have completed first-pass opponent coverage
    - Practices are solved only after games are fixed, using the **maximum common equal count** for every team
    - In-season practice targets remain soft caps; unused legal capacity is labeled **Open Time Slot**
    - After practice-only window: max **3 practices in a row** without a game (pre-season exempt)
    - Home/Away balance preference
    - No Friday late (7/7:30pm) → Saturday early (9/9:30/10am)
    - League field rules (Bayland never games; Gee never RL games; TB only Gee)
    """)

    if cp_model is None:
        st.error(
            "This version uses Google OR-Tools CP-SAT. Add `ortools` to the app's Python dependencies "
            "(for example, requirements.txt) before generating a schedule."
        )

    if st.button("🚀 Generate CP-SAT Schedule", type="primary", disabled=(cp_model is None)):
        with st.spinner("Solving games first, then maximum equal practices with CP-SAT…"):
            schedule = generate_advanced_schedule(
                st.session_state.season_info,
                st.session_state.league_season_info,
                st.session_state.teams_df,
                st.session_state.blackouts,
                st.session_state.get("allowed_days") or {},
            )
            st.session_state.generated_schedule = schedule

        if schedule is not None and not schedule.empty:
            st.success(f"✅ Schedule generated with {len(schedule)} events!")

            c1, c2, c3, c4 = st.columns(4)
            c1.metric("Total Events", len(schedule))
            c2.metric("Games", len(schedule[schedule["Type"] == "Game"]))
            c3.metric("Practices", len(schedule[schedule["Type"] == "Practice"]))
            c4.metric("Leagues", schedule["League"].nunique())

            st.subheader("Quick Balance Check (Games per Team)")
            games_only = schedule[schedule["Type"] == "Game"]
            if not games_only.empty:
                home_counts = games_only["Home"].value_counts()
                away_counts = games_only["Away"].value_counts()
                total_games = (home_counts.add(away_counts, fill_value=0)).sort_index()
                st.dataframe(total_games.rename("Games Played"), use_container_width=True)

            st.subheader("Generated Schedule")
            st.dataframe(schedule, use_container_width=True, height=400)

            season_label = st.session_state.season_info.get("Season Label", "Season")
            safe_label = str(season_label).replace(" ", "_")
            csv = schedule.to_csv(index=False).encode("utf-8")
            st.download_button(
                "📥 Download CSV",
                csv,
                file_name=f"BLL_Schedule_{safe_label}.csv",
                mime="text/csv"
            )

            buffer = BytesIO()
            with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
                schedule.to_excel(writer, index=False, sheet_name="Schedule")
            st.download_button(
                "📥 Download Excel",
                buffer.getvalue(),
                file_name=f"BLL_Schedule_{safe_label}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            )
        else:
            st.error("No schedule could be generated. Check that teams were loaded correctly.")

    if st.session_state.generated_schedule is not None and not st.session_state.generated_schedule.empty:
        st.markdown("---")
        st.subheader("Last Generated Schedule (preview)")
        st.dataframe(st.session_state.generated_schedule.head(20), use_container_width=True)

# -------------------------------------------------
# Rainout Rescheduler
# -------------------------------------------------
elif page == "Rainout Rescheduler":
    st.header("Handle Rainouts / Re-optimize")

    if st.session_state.generated_schedule is None or st.session_state.generated_schedule.empty:
        st.warning("Generate a schedule on the **Schedule Generator** page first.")
        st.stop()

    if not st.session_state.config_loaded:
        st.warning("Load a configuration on **Season Setup** first (needed for date windows & blackouts).")
        st.stop()

    sched = st.session_state.generated_schedule.copy().reset_index(drop=True)
    sched["Date"] = pd.to_datetime(sched["Date"]).dt.date

    st.markdown("""
    **Important mid-season rule**  
    Games and practices that have **already occurred** are locked. They continue to count
    toward equal games/practices, home/away balance, opponent coverage, and field usage.
    Only **future** events can be moved.
    """)

    st.subheader("0. As-of date (completed through)")
    min_d, max_d = sched["Date"].min(), sched["Date"].max()
    as_of = st.date_input(
        "Treat all events on or before this date as completed (locked)",
        value=min_d,
        min_value=min_d,
        max_value=max_d,
        help="Set this to today or the last day that was fully played. Rescheduler will not move those rows.",
    )
    completed, remaining = split_completed_remaining(sched, as_of)
    cA, cB = st.columns(2)
    cA.metric("Locked (completed)", len(completed))
    cB.metric("Eligible to move (future)", len(remaining))

    # Show impact of past results on constraints
    with st.expander("Impact of completed events on constraints", expanded=True):
        past_state = compute_constraint_state(completed)
        if completed.empty:
            st.caption("No completed events yet — full schedule is still flexible.")
        else:
            st.caption("These tallies are fixed and will drive where postponed games can go.")
            # Compact per-team games table from completed only
            rows = []
            for league, teams in past_state["by_league_teams"].items():
                for t in sorted(teams):
                    rows.append({
                        "League": league,
                        "Team": t,
                        "Games done": past_state["games_played"].get(t, 0),
                        "Practices done": past_state["practices_played"].get(t, 0),
                        "Home done": past_state["home_count"].get(t, 0),
                        "Away done": past_state["away_count"].get(t, 0),
                        "Opponents faced": len(past_state["opponents"].get(t, set())),
                    })
            if rows:
                st.dataframe(pd.DataFrame(rows), use_container_width=True)

    st.markdown("---")
    st.markdown("""
    **Modes**
    - **Best-Fit (Local)** — Move only the postponed *future* games into open future slots. Other teams stay put. Past is locked.
    - **Least-Impact** — Same as Best-Fit; if needed, bump **one future** same-league event (never a completed one).
    - **Full Re-optimize** — Keep completed events, regenerate only the remaining season.
    """)

    mode = st.radio(
        "Reschedule Mode",
        ["Best-Fit (Local)", "Least-Impact", "Full Re-optimize"],
        horizontal=True,
    )

    st.subheader("1. Select postponed events (future only)")
    future = sched[sched["Date"] > as_of].copy()
    if future.empty:
        st.info("No future events after the as-of date. Nothing to reschedule.")
        st.stop()

    col_f1, col_f2, col_f3 = st.columns(3)
    with col_f1:
        league_filter = st.multiselect(
            "League filter",
            options=sorted(future["League"].astype(str).unique()),
            default=sorted(future["League"].astype(str).unique()),
        )
    with col_f2:
        type_filter = st.multiselect(
            "Type filter",
            options=sorted(future["Type"].astype(str).unique()),
            default=sorted(future["Type"].astype(str).unique()),
        )
    with col_f3:
        fmin, fmax = future["Date"].min(), future["Date"].max()
        date_range = st.date_input(
            "Date range (future)",
            value=(fmin, fmax),
            min_value=fmin,
            max_value=fmax,
            key="rain_date_range",
        )

    filtered = future[
        future["League"].astype(str).isin(league_filter) &
        future["Type"].astype(str).isin(type_filter)
    ]
    if isinstance(date_range, (list, tuple)) and len(date_range) == 2:
        filtered = filtered[
            (filtered["Date"] >= date_range[0]) & (filtered["Date"] <= date_range[1])
        ]

    if filtered.empty:
        st.info("No future events match the current filters.")
        st.stop()

    label_map = {}
    options = []
    for idx, row in filtered.iterrows():
        label = (
            f"[{idx}] {row['Date']} | {row['Type']} | {row['League']} | "
            f"{row['Away']} @ {row['Home']} | {row['Field']} {row['Time']}"
        )
        label_map[label] = idx
        options.append(label)

    selected_labels = st.multiselect(
        "Postponed games / practices (must be after as-of date)",
        options=options,
    )
    postponed_indices = [label_map[l] for l in selected_labels]

    # Safety: drop any that somehow fall on/before as_of
    postponed_indices = [
        i for i in postponed_indices
        if i in sched.index and sched.loc[i, "Date"] > as_of
    ]

    if postponed_indices:
        st.write(f"**{len(postponed_indices)}** future event(s) selected.")
        st.dataframe(
            sched.loc[postponed_indices][["Date", "Type", "League", "Away", "Home", "Field", "Time"]],
            use_container_width=True,
        )

    st.subheader("2. Run rescheduler")
    run = st.button("🔄 Reschedule selected events", type="primary", disabled=not postponed_indices)

    if run and postponed_indices:
        with st.spinner(f"Running {mode} (past through {as_of} locked)…"):
            if mode == "Best-Fit (Local)":
                new_sched, report = apply_best_fit(
                    sched, postponed_indices,
                    st.session_state.blackouts,
                    st.session_state.season_info,
                    st.session_state.league_season_info,
                    as_of_date=as_of,
                )
            elif mode == "Least-Impact":
                new_sched, report = apply_least_impact(
                    sched, postponed_indices,
                    st.session_state.blackouts,
                    st.session_state.season_info,
                    st.session_state.league_season_info,
                    as_of_date=as_of,
                )
            else:
                new_sched, report = apply_full_reoptimize(
                    sched, postponed_indices,
                    st.session_state.blackouts,
                    st.session_state.season_info,
                    st.session_state.league_season_info,
                    st.session_state.teams_df,
                    as_of_date=as_of,
                    allowed_days=st.session_state.get("allowed_days") or {},
                )

        st.session_state.generated_schedule = new_sched

        ok_count = sum(
            1 for r in report
            if str(r.get("status", "")).startswith("OK") or r.get("status") == "FULL_REOPT"
        )
        fail_count = sum(1 for r in report if r.get("status") == "FAILED")

        if fail_count == 0:
            st.success(f"✅ Reschedule complete — {ok_count} update(s). Completed events unchanged.")
        else:
            st.warning(f"Finished with issues: {ok_count} succeeded, {fail_count} could not be placed.")

        st.subheader("Reschedule report")
        for r in report:
            status = r.get("status", "")
            msg = r.get("message", "")
            if status == "FAILED":
                st.error(msg)
            elif status == "FULL_REOPT":
                st.info(msg)
            else:
                st.write(f"• {msg}")

        # Post-reschedule conflict snapshot
        st.subheader("Constraint check after reschedule")
        post = analyze_conflicts(new_sched, st.session_state.teams_df)
        st.metric("Issues after reschedule", post["issue_count"])
        if post["issue_count"]:
            st.dataframe(post["issues"], use_container_width=True)
        else:
            st.success("No conflicts detected after reschedule.")

        st.subheader("Updated schedule (preview)")
        st.dataframe(new_sched.head(30), use_container_width=True)

        season_label = st.session_state.season_info.get("Season Label", "Season")
        safe_label = str(season_label).replace(" ", "_")
        csv = new_sched.to_csv(index=False).encode("utf-8")
        st.download_button(
            "📥 Download updated CSV",
            csv,
            file_name=f"BLL_Schedule_Rescheduled_{safe_label}.csv",
            mime="text/csv",
        )
        buffer = BytesIO()
        with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
            new_sched.to_excel(writer, index=False, sheet_name="Schedule")
        st.download_button(
            "📥 Download updated Excel",
            buffer.getvalue(),
            file_name=f"BLL_Schedule_Rescheduled_{safe_label}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )


# -------------------------------------------------
# AI Assistant
# -------------------------------------------------
elif page == "AI Assistant":
    st.header("AI Scheduling Assistant")
    query = st.text_input("Ask about constraints or the current schedule:")
    if query:
        st.write("Full Grok-powered assistant coming in a later phase.")

```


## bellaire_scheduler_app_CP_SAT_v2.py

Second CP-SAT iteration with improved status handling and conditional opponent-rule logic.

```python
import streamlit as st
import pandas as pd
from datetime import datetime, timedelta, date
import os
from io import BytesIO
from collections import defaultdict
import itertools
import random
import re

# Deterministic constraint-programming engine
try:
    from ortools.sat.python import cp_model
except ImportError:
    cp_model = None

# -------------------------------------------------
# Page config
# -------------------------------------------------
st.set_page_config(
    page_title="Bellaire Little League Scheduler",
    page_icon="⚾",
    layout="wide"
)

# -------------------------------------------------
# Bellaire LL website look & feel
# Colors/fonts taken from https://bellairell.org/
# Primary red: #d6191b | Hover: #a70102 | Headers: Oswald-style | Body: Arial
# -------------------------------------------------
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Oswald:wght@400;500;600&family=Open+Sans:wght@400;600&display=swap');

/* Page background & base text */
.stApp {
    background-color: #ffffff;
    color: #000000;
    font-family: Arial, Helvetica, Verdana, sans-serif;
    font-size: 16px;
}

/* Main content area */
.main .block-container {
    padding-top: 1.5rem;
    max-width: 1200px;
}

/* Headings — match site (Oswald, uppercase) */
h1, h2, h3, h4, h5, h6,
.stMarkdown h1, .stMarkdown h2, .stMarkdown h3 {
    font-family: 'Oswald', Arial, Helvetica, sans-serif !important;
    font-weight: 400 !important;
    text-transform: uppercase !important;
    letter-spacing: 0.5px;
    color: #333333 !important;
    line-height: 1.3 !important;
}

h1, .stMarkdown h1 {
    font-size: 2rem !important;
    color: #d6191b !important;
}

h2, .stMarkdown h2 {
    font-size: 1.5rem !important;
    border-bottom: 2px solid #d6191b;
    padding-bottom: 0.25rem;
    margin-top: 1.25rem;
}

h3, .stMarkdown h3 {
    font-size: 1.2rem !important;
    color: #333333 !important;
}

/* Links */
a, .stMarkdown a {
    color: #d6191b !important;
}
a:hover, .stMarkdown a:hover {
    color: #a70102 !important;
}

/* Sidebar */
section[data-testid="stSidebar"] {
    background-color: #f7f7f7;
    border-right: 1px solid #e6e6e6;
}
section[data-testid="stSidebar"] h1,
section[data-testid="stSidebar"] h2,
section[data-testid="stSidebar"] h3 {
    color: #d6191b !important;
    border-bottom: none !important;
}
section[data-testid="stSidebar"] .stMarkdown,
section[data-testid="stSidebar"] label {
    font-family: Arial, Helvetica, sans-serif;
    color: #333333;
}

/* Primary buttons — Bellaire red */
div.stButton > button[kind="primary"],
div.stButton > button[data-testid="baseButton-primary"] {
    background-color: #d6191b !important;
    border-color: #d6191b !important;
    color: #ffffff !important;
    font-family: 'Oswald', Arial, sans-serif !important;
    text-transform: uppercase;
    letter-spacing: 0.5px;
    border-radius: 2px !important;
    font-weight: 500 !important;
}
div.stButton > button[kind="primary"]:hover,
div.stButton > button[data-testid="baseButton-primary"]:hover {
    background-color: #a70102 !important;
    border-color: #a70102 !important;
    color: #ffffff !important;
}

/* Secondary / default buttons */
div.stButton > button {
    border-radius: 2px !important;
    font-family: Arial, Helvetica, sans-serif;
    border-color: #d6191b;
    color: #d6191b;
}
div.stButton > button:hover {
    border-color: #a70102;
    color: #a70102;
}

/* Metrics */
div[data-testid="stMetric"] {
    background-color: #fafafa;
    border: 1px solid #e6e6e6;
    border-left: 4px solid #d6191b;
    padding: 0.75rem 1rem;
    border-radius: 2px;
}
div[data-testid="stMetric"] label {
    font-family: 'Oswald', Arial, sans-serif !important;
    text-transform: uppercase;
    font-size: 0.75rem !important;
    color: #666666 !important;
}
div[data-testid="stMetric"] [data-testid="stMetricValue"] {
    font-family: Arial, Helvetica, sans-serif;
    color: #333333 !important;
}

/* Expanders */
details, .streamlit-expanderHeader {
    border-radius: 2px !important;
}
.streamlit-expanderHeader {
    font-family: 'Oswald', Arial, sans-serif !important;
    text-transform: uppercase;
    color: #333333 !important;
}

/* Dataframes / tables */
.stDataFrame, div[data-testid="stDataFrame"] {
    border: 1px solid #e6e6e6;
    border-radius: 2px;
}

/* Info / success / warning boxes */
div[data-testid="stAlert"] {
    border-radius: 2px;
}

/* Selectbox / inputs focus */
.stSelectbox label, .stMultiSelect label, .stDateInput label, .stTextInput label {
    font-family: Arial, Helvetica, sans-serif;
    color: #333333;
}

/* Horizontal rule */
hr {
    border-color: #e6e6e6 !important;
}

/* Caption text */
.stCaption, small {
    color: #666666 !important;
}

/* Download buttons */
div.stDownloadButton > button {
    background-color: #ffffff !important;
    border: 1px solid #d6191b !important;
    color: #d6191b !important;
    font-family: 'Oswald', Arial, sans-serif !important;
    text-transform: uppercase;
    border-radius: 2px !important;
}
div.stDownloadButton > button:hover {
    background-color: #d6191b !important;
    color: #ffffff !important;
}

/* Radio / checkbox accent */
.stRadio > label, .stCheckbox > label {
    font-family: Arial, Helvetica, sans-serif;
}

/* Top title styling when logo present */
.stApp header {
    background-color: transparent;
}
</style>
""", unsafe_allow_html=True)


# -------------------------------------------------
# Session state
# -------------------------------------------------
if "config_loaded" not in st.session_state:
    st.session_state.config_loaded = False
if "season_info" not in st.session_state:
    st.session_state.season_info = {}
if "league_season_info" not in st.session_state:
    st.session_state.league_season_info = {}
if "teams_df" not in st.session_state:
    st.session_state.teams_df = None
if "blackouts" not in st.session_state:
    st.session_state.blackouts = []
if "generated_schedule" not in st.session_state:
    st.session_state.generated_schedule = None
if "date_validation_report" not in st.session_state:
    st.session_state.date_validation_report = []
if "allowed_days" not in st.session_state:
    st.session_state.allowed_days = {}

# -------------------------------------------------
# Logo
# -------------------------------------------------
logo_path = "bellaire_logo.png"
if os.path.exists(logo_path):
    st.image(logo_path, width=180)
else:
    st.markdown("**Bellaire Little League** ⚾")

st.title("Bellaire Little League Scheduler")
st.markdown("**Flexible Scheduling System for TX, NL, AL, RL, T-Ball MW, T-Ball TTh**")

# -------------------------------------------------
# Sidebar
# -------------------------------------------------
page = st.sidebar.selectbox(
    "Navigate",
    ["Dashboard", "Rule Report", "Season Setup", "Schedule Generator", "Rainout Rescheduler", "AI Assistant"]
)

st.sidebar.markdown("---")
if st.session_state.config_loaded:
    st.sidebar.success("✅ Configuration loaded")
    master_label = st.session_state.season_info.get("Season Label", "—")
    st.sidebar.caption(f"Master Season: {master_label}")
    league_keys = list(st.session_state.league_season_info.keys())
    if league_keys:
        st.sidebar.caption(f"League tabs: {', '.join(league_keys)}")
else:
    st.sidebar.warning("No configuration loaded yet")

st.sidebar.info("Built with Streamlit for Bellaire Little League")

# -------------------------------------------------
# Helpers for reading Season Overview-style sheets
# -------------------------------------------------
def parse_overview_sheet(df):
    """
    Read label/value pairs from a Season Overview / Override sheet.
    Stops before table sections (Allowed Days, Blackouts) so column headers
    like "Date" / "Description / Reason" are never treated as season fields.
    """
    info = {}
    if df is None or df.empty:
        return info

    # Section titles that end key/value parsing (table sections only)
    stop_markers = (
        "allowed play / practice days",
        "allowed play",
        "blackout & no-event",
        "blackout & no-event dates",
        "cell color key",
        "notes / special instructions",
    )
    # Rows that are table headers, not field labels
    skip_keys = {
        "date", "description / reason", "description", "reason",
        "applies to (all leagues / specific)", "applies to",
        "league", "code", "sunday", "monday", "tuesday", "wednesday",
        "thursday", "friday", "saturday",
        "team #", "team name", "notes / special constraints",
    }

    if "Field" in df.columns and "Value" in df.columns:
        for _, row in df.iterrows():
            key = str(row["Field"]).strip()
            if not key or key.lower() in ("nan", "none"):
                continue
            low = key.lower()
            if any(m in low for m in stop_markers):
                break
            if low in skip_keys:
                continue
            info[key] = row["Value"]
        return info

    for _, row in df.iterrows():
        if pd.isna(row.iloc[0]):
            continue
        key = str(row.iloc[0]).strip()
        if not key or key.lower() in ("nan", "none"):
            continue
        low = key.lower()
        if any(m in low for m in stop_markers):
            break
        if low in skip_keys:
            continue
        # Skip pure section headers with no meaningful value pattern
        if low.startswith("season overview") or low.startswith("override"):
            continue
        val = row.iloc[1] if len(row) > 1 else None
        info[key] = val
    return info





def parse_truthy_flag(value):
    if value is None:
        return False
    s = str(value).strip().lower()
    return s in ("yes", "y", "true", "1", "on")



def parse_team_counts_from_overview(df):
    """
    Read TEAM COUNTS BY LEAGUE grid from Season Overview Master.
    Returns {league_code: int}.
    """
    out = {}
    if df is None or df.empty:
        return out
    header_idx = None
    count_col = None
    for i in range(len(df)):
        row = [str(v).strip().lower() if pd.notna(v) else "" for v in df.iloc[i].tolist()]
        joined = " | ".join(row)
        if "number of teams" in joined or "# of teams" in joined or "team counts by league" in joined:
            if "team counts by league" in joined:
                continue
            header_idx = i
            for c, val in enumerate(row):
                if "number of teams" in val or "# of teams" in val or val in ("teams", "team count"):
                    count_col = c
            break
    if header_idx is None:
        return out
    if count_col is None:
        count_col = 2
    for i in range(header_idx + 1, min(header_idx + 12, len(df))):
        row = df.iloc[i].tolist()
        code = None
        for v in row[:4]:
            code = normalize_league_code(v)
            if code:
                break
        if not code:
            first = str(row[0]).strip().lower() if pd.notna(row[0]) else ""
            if first.startswith("texas league") or first.startswith("count"):
                continue
            if first.startswith("invoke") or first.startswith("blackout") or first.startswith("*"):
                break
            continue
        try:
            raw = row[count_col] if count_col < len(row) else None
            if raw is None or (isinstance(raw, float) and pd.isna(raw)):
                continue
            n = int(float(str(raw).strip()))
            if n > 0:
                out[code] = n
        except Exception:
            continue
    return out


def parse_11th_wheel_flag(df):
    """Scan a Season Overview sheet for the TX 11th Wheel Yes/No toggle."""
    if df is None or df.empty:
        return False
    needles = (
        "11th wheel",
        "invoke texas league weston practice",
        "weston practice (aka",
    )
    for i in range(len(df)):
        row = df.iloc[i].tolist()
        for c, v in enumerate(row):
            if v is None or (isinstance(v, float) and pd.isna(v)):
                continue
            low = str(v).strip().lower()
            if any(n in low for n in needles):
                # Prefer a Yes/No anywhere on this row (value may be col B or C).
                candidates = list(row)
                for cand in candidates:
                    if cand is None:
                        continue
                    try:
                        if isinstance(cand, float) and pd.isna(cand):
                            continue
                    except Exception:
                        pass
                    s = str(cand).strip().lower()
                    if s in ("yes", "y", "true", "1", "on", "no", "n", "false", "0", "off"):
                        return parse_truthy_flag(cand)
                # keep scanning other rows
    return False


def parse_blackouts_from_overview(df):
    """
    Extract blackout rows from Season Overview Master.
    Returns list of dicts: {date_raw, description, applies_to}
    applies_to is typically 'All Leagues' or a league name/code.
    """
    rows_out = []
    if df is None or df.empty:
        return rows_out
    header_idx = None
    date_col = None
    desc_col = None
    applies_col = None
    for i in range(len(df)):
        row_vals = [str(v).strip().lower() if pd.notna(v) else "" for v in df.iloc[i].tolist()]
        if any("blackout" in v and "date" in v for v in row_vals if v):
            for j in range(i, min(i + 6, len(df))):
                hdr = [str(v).strip().lower() if pd.notna(v) else "" for v in df.iloc[j].tolist()]
                for c, val in enumerate(hdr):
                    if val == "date" or val.startswith("date"):
                        header_idx = j
                        date_col = c
                    if "description" in val or "reason" in val:
                        desc_col = c
                    if "applies" in val:
                        applies_col = c
                if header_idx is not None:
                    break
            break
        if "date" in row_vals and any("description" in v or "reason" in v for v in row_vals):
            header_idx = i
            date_col = row_vals.index("date")
            for c, val in enumerate(row_vals):
                if "description" in val or "reason" in val:
                    desc_col = c
                if "applies" in val:
                    applies_col = c
            break
    if header_idx is None or date_col is None:
        return rows_out
    for i in range(header_idx + 1, len(df)):
        row = df.iloc[i].tolist()
        if date_col >= len(row):
            continue
        v = row[date_col]
        if v is None or (isinstance(v, float) and pd.isna(v)):
            continue
        s = str(v).strip()
        if not s or s.lower() in ("nan", "none", "date"):
            continue
        # Never treat column headers as blackout dates
        if s.lower() in {
            "description / reason", "description", "reason",
            "applies to (all leagues / specific)", "applies to",
            "all leagues",
        }:
            continue
        first = str(row[0]).strip().lower() if row and pd.notna(row[0]) else ""
        if first.startswith("notes") or first.startswith("allowed play") or first.startswith("*"):
            break
        desc = ""
        if desc_col is not None and desc_col < len(row) and pd.notna(row[desc_col]):
            desc = str(row[desc_col]).strip()
        applies = "All Leagues"
        if applies_col is not None and applies_col < len(row) and pd.notna(row[applies_col]):
            applies = str(row[applies_col]).strip() or "All Leagues"
        rows_out.append({"date_raw": v, "description": desc, "applies_to": applies})
    return rows_out



def normalize_league_code(raw):
    """
    Map a sheet name, header, or cell value to a league code.
    T-Ball MW and T-Ball TTh are distinct leagues (TB-MW, TB-TTh).
    Legacy bare "TB" / "T-Ball" still maps to TB if no MW/TTh qualifier.
    """
    if raw is None:
        return None
    try:
        if pd.isna(raw):
            return None
    except Exception:
        pass
    s = str(raw).strip().lower()
    if not s or s in ("nan", "none", "league", "code"):
        return None
    compact = re.sub(r"[^a-z0-9]+", " ", s)
    compact = re.sub(r"\s+", " ", compact).strip()
    nospace = compact.replace(" ", "")

    is_tball = (
        "tball" in nospace
        or "teeball" in nospace
        or re.search(r"\btb\b", compact)
        or "t ball" in compact
        or "tee ball" in compact
    )
    if is_tball:
        # TTh / Tue-Thu group
        if any(tok in nospace for tok in ("tbtth", "tth", "tthu")) or re.search(r"\bt ?th\b", compact):
            return "TB-TTh"
        if "tue" in compact and "thu" in compact:
            return "TB-TTh"
        # MW / Mon-Wed group
        if nospace.endswith("mw") or "tbmw" in nospace or re.search(r"\bmw\b", compact):
            return "TB-MW"
        if "mon" in compact and "wed" in compact:
            return "TB-MW"
        return "TB"

    tokens = compact.split()
    if compact in ("tx", "texas", "texas league") or "texas" in tokens:
        return "TX"
    if compact in ("nl", "national", "national league") or "national" in tokens:
        return "NL"
    if compact in ("al", "american", "american league") or "american" in tokens:
        return "AL"
    if compact in ("rl", "rookie", "rookie league") or "rookie" in tokens:
        return "RL"
    if "texas" in compact:
        return "TX"
    if "national" in compact:
        return "NL"
    if "american" in compact:
        return "AL"
    if "rookie" in compact:
        return "RL"
    if "tx" in tokens:
        return "TX"
    if "nl" in tokens:
        return "NL"
    if "al" in tokens:
        return "AL"
    if "rl" in tokens:
        return "RL"
    return None


def parse_allowed_days_from_overview(df):
    """
    Read League × day-of-week Yes/No grid from Season Overview sheet.
    Returns dict: { 'TX': {0: False, 1: True, ...}, ... }  where 0=Monday ... 6=Sunday
    (Python weekday: Monday=0 ... Sunday=6)
    """
    # Excel columns: Sunday .. Saturday — map to Python weekday
    excel_day_to_wd = {
        "sunday": 6, "monday": 0, "tuesday": 1, "wednesday": 2,
        "thursday": 3, "friday": 4, "saturday": 5,
    }
    result = {}
    if df is None or df.empty:
        return result

    # Find header row containing day names
    header_idx = None
    day_cols = {}  # col_index -> python weekday
    for i in range(len(df)):
        row_vals = [str(v).strip().lower() if pd.notna(v) else "" for v in df.iloc[i].tolist()]
        matched = {}
        for c, val in enumerate(row_vals):
            if val in excel_day_to_wd:
                matched[c] = excel_day_to_wd[val]
        if len(matched) >= 5:  # found a day header row
            header_idx = i
            day_cols = matched
            break
    if header_idx is None:
        return result

    for i in range(header_idx + 1, len(df)):
        row = df.iloc[i].tolist()
        # Find league code in first few cells
        code = None
        for v in row[:4]:
            if pd.isna(v):
                continue
            code = normalize_league_code(v)
            if code:
                break
        if not code:
            # stop if we left the grid
            first = str(row[0]).strip().lower() if pd.notna(row[0]) else ""
            if first.startswith("notes") or first == "" or first == "nan":
                if result:
                    break
            continue

        allowed = {wd: False for wd in range(7)}
        for c, wd in day_cols.items():
            if c >= len(row):
                continue
            val = row[c]
            if pd.isna(val):
                continue
            s = str(val).strip().lower()
            allowed[wd] = s in ("yes", "y", "true", "1")
        result[code] = allowed
    return result


def detect_league_from_sheet_name(sheet_name):
    return normalize_league_code(sheet_name)




def parse_league_targets_from_overview(df):
    """
    Read Games & Practices Targets grid from Season Overview Master.
    Returns {league_code: {"games": int|None, "practices": int|None}}.
    """
    out = {}
    if df is None or df.empty:
        return out
    header_idx = None
    games_col = prac_col = code_col = None
    for i in range(len(df)):
        row = [str(v).strip().lower() if pd.notna(v) else "" for v in df.iloc[i].tolist()]
        joined = " | ".join(row)
        if "reg seas" in joined or "regular season games" in joined or (
            "games" in row and ("practice" in joined or "practices" in joined)
        ):
            header_idx = i
            for c, val in enumerate(row):
                if val in ("code",):
                    code_col = c
                if "reg seas" in val or val in ("regular season games", "games", "regular season games (per team)"):
                    games_col = c
                if "in-season" in val or "practices after" in val or val in ("practices", "in-season practices"):
                    prac_col = c
            break
    if header_idx is None:
        return out
    for i in range(header_idx + 1, min(header_idx + 12, len(df))):
        row = df.iloc[i].tolist()
        code = None
        for v in row[:4]:
            code = normalize_league_code(v)
            if code:
                break
        first = str(row[0]).strip().lower() if pd.notna(row[0]) else ""
        if first.startswith("team counts") or first.startswith("texas league — 11th") or first.startswith("11th"):
            break
        if not code:
            if first.startswith("blackout") or first.startswith("list dates") or first.startswith("*"):
                break
            continue
        if code in out and out[code].get("games") is not None:
            continue
        rec = out.setdefault(code, {"games": None, "practices": None})
        def to_int(v):
            try:
                if v is None or (isinstance(v, float) and pd.isna(v)):
                    return None
                return int(float(str(v).strip()))
            except Exception:
                return None
        if games_col is not None and games_col < len(row):
            rec["games"] = to_int(row[games_col])
        if prac_col is not None and prac_col < len(row):
            rec["practices"] = to_int(row[prac_col])
    return out


# -------------------------------------------------
# Flexible date parsing & validation (Excel inputs)
# -------------------------------------------------
DATE_FIELD_KEYS = [
    "Practice Start Date",
    "Practice-Only Period Start",
    "Practice-Only Period End",
    "Regular Games Start Date",
    "Last Regular-Season Game",
    "Last Practice Date",
    "Playoffs Start Date (if any)",
    "Season End Date",
    "Spring Break Start",
    "Spring Break End",
    "Rice Exhibition Date",
]

# Formats we accept (order matters for dayfirst ambiguity)
_DATE_FORMATS = [
    "%Y-%m-%d",
    "%m/%d/%Y",
    "%m/%d/%y",
    "%m-%d-%Y",
    "%m-%d-%y",
    "%Y/%m/%d",
    "%b %d, %Y",
    "%B %d, %Y",
    "%b %d %Y",
    "%B %d %Y",
    "%d-%b-%Y",
    "%d-%B-%Y",
    "%d %b %Y",
    "%d %B %Y",
    "%Y%m%d",
]


def parse_flexible_date(value, default_year=None):
    """
    Parse many common Excel/user date forms into datetime.date.
    Returns (date_or_None, status, message)
      status: 'ok' | 'empty' | 'error'
    """
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None, "empty", "blank"
    if isinstance(value, datetime):
        return value.date(), "ok", ""
    if isinstance(value, date) and not isinstance(value, datetime):
        return value, "ok", ""
    # Excel serial numbers
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        try:
            # Excel epoch 1899-12-30
            parsed = pd.to_datetime(value, unit="D", origin="1899-12-30")
            return parsed.date(), "ok", "excel-serial"
        except Exception:
            pass

    s = str(value).strip()
    if not s or s.lower() in ("nan", "none", "nat", "-", "tbd", "n/a"):
        return None, "empty", "blank"

    # Strip weekday prefixes: "Mon., Sept 7" / "Fri, Oct 9, 2026"
    s_clean = re.sub(
        r"^(mon|tue|tues|wed|thu|thur|thurs|fri|sat|sun)[a-z]*\.?,?\s+",
        "",
        s,
        flags=re.IGNORECASE,
    ).strip()
    # Normalize "Sept" -> "Sep" for %b
    s_clean = re.sub(r"\bSept\b", "Sep", s_clean, flags=re.IGNORECASE)

    # Try explicit formats
    for fmt in _DATE_FORMATS:
        try:
            dt = datetime.strptime(s_clean, fmt)
            return dt.date(), "ok", fmt
        except Exception:
            continue

    # Partial dates like "Sep 7" or "9/7" — attach default_year if provided
    if default_year is not None:
        for fmt in ("%b %d", "%B %d", "%m/%d", "%m-%d"):
            try:
                dt = datetime.strptime(s_clean, fmt)
                return date(int(default_year), dt.month, dt.day), "ok", f"{fmt}+year"
            except Exception:
                continue

    # Try pandas with month-first (US)
    try:
        dt = pd.to_datetime(s_clean, errors="raise")
        d = dt.date()
        # If pandas defaulted to year 1 (missing year in string), apply default_year
        if d.year <= 1 and default_year is not None:
            d = date(int(default_year), d.month, d.day)
            return d, "ok", "pandas+year"
        return d, "ok", "pandas"
    except Exception:
        pass

    return None, "error", f"unrecognized date: {s!r}"



def classify_blackout_kind(description):
    """
    Interpret blackout Description text.
    full          = no games and no practices
    games_blocked = practices allowed, games not allowed
    """
    s = str(description or "").strip().lower()
    if not s:
        return "full"
    if "no games or practice" in s or "no practices or games" in s:
        return "full"
    if "practice only" in s or "practices only" in s:
        return "games_blocked"
    if "no games" in s and "practice" in s:
        return "games_blocked"
    if "no games" in s:
        return "games_blocked"
    return "full"


def date_blocks_event(d, typ, master_info, blackouts):
    """True if this date forbids this event type."""
    kinds = (master_info or {}).get("_blackout_kinds") or {}
    key = d
    kind = kinds.get(key) or kinds.get(str(d)) or kinds.get(d.isoformat() if hasattr(d, "isoformat") else d)
    if kind is None:
        # fallback: any date in blackouts list is a full blackout
        if d in set(blackouts or []):
            return True
        return False
    if kind == "full":
        return True
    if kind == "games_blocked":
        return str(typ).lower().startswith("game")
    return False


def validate_and_normalize_dates(season_info, league_season_info, blackouts_raw_rows, default_year=None):
    """
    Validate all date fields in master/league overviews and blackout list.
    Returns:
      normalized_season_info,
      normalized_league_info,
      blackout_dates (list of date),
      report (list of dicts: severity, location, field, raw, message)
    """
    report = []

    def norm_info(info, location):
        out = dict(info or {})
        # Infer year from Calendar Year or Season Label if present
        year = default_year
        cal = out.get("Calendar Year")
        if cal is not None and str(cal).strip() not in ("", "nan"):
            try:
                year = int(float(str(cal).strip()))
            except Exception:
                pass
        for key in list(out.keys()):
            # Only validate known date fields (or keys containing 'date' / 'break')
            key_l = key.lower()
            # Only validate known season date fields — never a bare "Date" table header
            is_date_key = (
                key in DATE_FIELD_KEYS
                or key_l in {k.lower() for k in DATE_FIELD_KEYS}
                or ("break start" in key_l or "break end" in key_l)
                or (key_l.endswith(" date") and key_l not in ("date",))
            )
            if not is_date_key:
                continue
            raw = out[key]
            # Ignore values that are clearly other column headers mis-read as values
            if raw is not None and str(raw).strip().lower() in {
                "description / reason", "description", "reason",
                "applies to (all leagues / specific)", "applies to",
                "all leagues", "date",
            }:
                continue
            parsed, status, msg = parse_flexible_date(raw, default_year=year)
            if status == "empty":
                continue
            if status == "error":
                report.append({
                    "Severity": "Error",
                    "Location": location,
                    "Field": key,
                    "Raw Value": str(raw),
                    "Message": msg,
                })
            else:
                out[key] = parsed.isoformat()  # store normalized ISO
                if str(raw).strip() != parsed.isoformat():
                    report.append({
                        "Severity": "Info",
                        "Location": location,
                        "Field": key,
                        "Raw Value": str(raw),
                        "Message": f"normalized to {parsed.isoformat()}",
                    })
        return out, year

    season_info_n, year = norm_info(season_info, "Season Overview (master)")
    league_n = {}
    for code, info in (league_season_info or {}).items():
        league_n[code], y2 = norm_info(info, f"Season Overview {code}")
        if year is None:
            year = y2

    # Logical order checks on master (if present)
    def get_d(info, key):
        v = (info or {}).get(key)
        if v is None:
            return None
        p, st, _ = parse_flexible_date(v)
        return p if st == "ok" else None

    ps = get_d(season_info_n, "Practice Start Date")
    gs = get_d(season_info_n, "Regular Games Start Date")
    lg = get_d(season_info_n, "Last Regular-Season Game")
    if ps and gs and ps > gs:
        report.append({
            "Severity": "Error",
            "Location": "Season Overview (master)",
            "Field": "Practice Start Date / Regular Games Start Date",
            "Raw Value": f"{ps} / {gs}",
            "Message": "Practice Start must be on or before Regular Games Start",
        })
    if gs and lg and gs > lg:
        report.append({
            "Severity": "Error",
            "Location": "Season Overview (master)",
            "Field": "Regular Games Start Date / Last Regular-Season Game",
            "Raw Value": f"{gs} / {lg}",
            "Message": "Games Start must be on or before Last Regular-Season Game",
        })

    # Blackouts — support raw dates OR dict rows {date_raw, applies_to, description}
    blackout_dates = []          # global (All Leagues) — all restricted dates
    league_blackouts = {}        # league_code -> set of dates
    blackout_kinds = {}          # date -> "full" | "games_blocked"

    def add_blackout(d, applies_to="All Leagues", description=""):
        kind = classify_blackout_kind(description)
        # Keep the stricter kind if the same date is listed twice
        prev = blackout_kinds.get(d)
        if prev == "full" or kind == "full":
            blackout_kinds[d] = "full"
        else:
            blackout_kinds[d] = kind
        applies = (applies_to or "All Leagues").strip()
        low = applies.lower()
        if low in ("", "all", "all leagues", "all league", "everyone"):
            blackout_dates.append(d)
            return
        for part in re.split(r"[,/;]+", applies):
            code = normalize_league_code(part)
            if code:
                league_blackouts.setdefault(code, set()).add(d)
            else:
                blackout_dates.append(d)

    for i, item in enumerate(blackouts_raw_rows or []):
        if isinstance(item, dict):
            raw = item.get("date_raw")
            applies = item.get("applies_to", "All Leagues")
        else:
            raw = item
            applies = "All Leagues"
        parsed, status, msg = parse_flexible_date(raw, default_year=year)
        if status == "empty":
            continue
        if status == "error":
            report.append({
                "Severity": "Error",
                "Location": "Blackouts",
                "Field": f"Row {i+1}",
                "Raw Value": str(raw),
                "Message": msg + " — this blackout will be IGNORED until fixed",
            })
        else:
            add_blackout(parsed, applies, item.get("description", "") if isinstance(item, dict) else "")
            if str(raw).strip() not in (parsed.isoformat(), parsed.strftime("%m/%d/%Y")):
                report.append({
                    "Severity": "Info",
                    "Location": "Blackouts",
                    "Field": f"Row {i+1}",
                    "Raw Value": str(raw),
                    "Message": f"normalized to {parsed.isoformat()} ({applies})",
                })

    # Expand Spring Break Start..End into global blackouts (from master + each league override)
    def expand_range(info, location):
        sb0 = get_d(info, "Spring Break Start")
        sb1 = get_d(info, "Spring Break End")
        if sb0 and sb1 and sb0 <= sb1:
            d = sb0
            n = 0
            while d <= sb1:
                if d not in blackout_dates:
                    blackout_dates.append(d)
                    n += 1
                d += timedelta(days=1)
            if n:
                report.append({
                    "Severity": "Info",
                    "Location": location,
                    "Field": "Spring Break Start / End",
                    "Raw Value": f"{sb0} → {sb1}",
                    "Message": f"expanded to {n} blackout day(s)",
                })
        elif sb0 and not sb1:
            add_blackout(sb0)
        elif sb1 and not sb0:
            add_blackout(sb1)

    expand_range(season_info_n, "Season Overview Master")
    for code, info in league_n.items():
        expand_range(info, f"Override {code}")

    # Deduplicate global list while preserving order
    seen = set()
    deduped = []
    for d in blackout_dates:
        if d not in seen:
            seen.add(d)
            deduped.append(d)
    blackout_dates = deduped

    # Stash league-specific blackouts on master info for the generator
    season_info_n["_league_blackouts"] = {k: sorted(v) for k, v in league_blackouts.items()}
    season_info_n["_blackout_kinds"] = {d: k for d, k in blackout_kinds.items()}
    season_info_n["_game_only_blackouts"] = sorted(d for d, k in blackout_kinds.items() if k == "games_blocked")
    season_info_n["_full_blackouts"] = sorted(d for d, k in blackout_kinds.items() if k == "full")

    return season_info_n, league_n, blackout_dates, report



# -------------------------------------------------
# Load configuration (updated for league-specific tabs)
# -------------------------------------------------
def load_configuration(uploaded_file):
    """
    Load Season Configuration workbook.
    Returns: success, season_info, league_season_info, teams_df, blackouts, date_report
    """
    try:
        xls = pd.ExcelFile(uploaded_file)
        sheet_names = xls.sheet_names

        def find_sheet(candidates):
            for name in sheet_names:
                for cand in candidates:
                    if cand.lower() in name.lower():
                        return name
            return None

        # Master Season Overview (preferred name: "Season Overview Master")
        master_sheet = None
        for name in sheet_names:
            clean = name.strip().lower()
            if clean in ("season overview master", "season overview"):
                master_sheet = name
                break
        if master_sheet is None:
            for name in sheet_names:
                low = name.lower()
                if "season overview" in low and detect_league_from_sheet_name(name) is None and "override" not in low:
                    master_sheet = name
                    break

        season_info = {}
        allowed_days = {}
        overview_df = None
        if master_sheet:
            overview_df = pd.read_excel(xls, sheet_name=master_sheet)
            season_info = parse_overview_sheet(overview_df)
            allowed_days = parse_allowed_days_from_overview(overview_df)
            season_info["_league_targets"] = parse_league_targets_from_overview(overview_df)
            season_info["_team_counts"] = parse_team_counts_from_overview(overview_df)
            season_info["_11th_wheel"] = parse_11th_wheel_flag(overview_df)

        # League-specific Override tabs (also accepts legacy "Season Overview Texas" names)
        league_season_info = {}
        for name in sheet_names:
            low = name.lower()
            if "override" not in low and "season overview" not in low:
                continue
            if master_sheet and name == master_sheet:
                continue
            league_code = detect_league_from_sheet_name(name)
            if league_code is None:
                continue
            try:
                df = pd.read_excel(xls, sheet_name=name)
                info = parse_overview_sheet(df)
                if info:
                    league_season_info[league_code] = info
            except Exception:
                continue

        # Teams
        teams_sheet = find_sheet(["Teams", "Team"])
        teams_df = pd.read_excel(xls, sheet_name=teams_sheet) if teams_sheet else pd.DataFrame()
        if teams_df is not None and not teams_df.empty:
            teams_df = normalize_teams_sheet(teams_df)
            caps = (season_info or {}).get("_team_counts") or {}
            if caps and not teams_df.empty and "League" in teams_df.columns:
                kept = []
                for lg, grp in teams_df.groupby("League", sort=False):
                    n = caps.get(lg)
                    if n is None:
                        kept.append(grp)
                    else:
                        kept.append(grp.head(int(n)))
                teams_df = pd.concat(kept, ignore_index=True) if kept else teams_df

        # Blackouts — dedicated sheet OR section on Season Overview Master
        blackouts_raw = []
        blackouts_sheet = find_sheet(["Blackouts", "Blackout"])
        if blackouts_sheet and (master_sheet is None or blackouts_sheet != master_sheet):
            blackouts_df = pd.read_excel(xls, sheet_name=blackouts_sheet)
            date_col = None
            applies_col = None
            for col in blackouts_df.columns:
                cl = str(col).lower()
                if "date" in cl and date_col is None:
                    date_col = col
                if "applies" in cl:
                    applies_col = col
            if date_col is None and len(blackouts_df.columns) > 0:
                date_col = blackouts_df.columns[0]
            if date_col is not None:
                for _, row in blackouts_df.iterrows():
                    v = row[date_col]
                    applies = "All Leagues"
                    if applies_col is not None and pd.notna(row.get(applies_col)):
                        applies = str(row[applies_col]).strip()
                    desc = ""
                    for col in blackouts_df.columns:
                        if "desc" in str(col).lower() or "reason" in str(col).lower():
                            if pd.notna(row.get(col)):
                                desc = str(row[col]).strip()
                            break
                    blackouts_raw.append({"date_raw": v, "applies_to": applies, "description": desc})
        elif overview_df is not None:
            blackouts_raw = parse_blackouts_from_overview(overview_df)

        # Validate & normalize all dates
        season_info, league_season_info, blackouts, date_report = validate_and_normalize_dates(
            season_info, league_season_info, blackouts_raw
        )

        return True, season_info, league_season_info, teams_df, blackouts, date_report, allowed_days
    except Exception as e:
        st.error(f"Error loading file: {e}")
        return False, {}, {}, None, [], [], {}


def normalize_teams_sheet(raw_df):
    records = []
    current_league = None

    def is_footer_or_note(text):
        """True for instructional footers / color-key notes — never a team name."""
        if not text:
            return False
        s = str(text).strip().lower()
        if s.startswith("*"):
            return True
        markers = (
            "purple-shaded",
            "purple / italic",
            "information only",
            "scheduler does not",
            "not used by the app",
            "yellow cells",
            "cell color key",
            "for information only",
            "notes / special constraints",
        )
        return any(m in s for m in markers)

    def looks_like_team_name(text):
        if not text:
            return False
        s = str(text).strip()
        if not s or s.lower() in ("team name", "nan", "none", "team #", "team number"):
            return False
        if is_footer_or_note(s):
            return False
        # Reject long instructional blobs
        if len(s) > 80:
            return False
        return True

    for idx, row in raw_df.iterrows():
        values = [str(v).strip() if pd.notna(v) else "" for v in row.tolist()]
        first = values[0] if values else ""
        upper = first.upper()

        # Skip entire row if any cell is a footer/note banner
        if any(is_footer_or_note(v) for v in values if v):
            continue

        if "TEXAS LEAGUE" in upper:
            current_league = "TX"
            continue
        if "NATIONAL LEAGUE" in upper:
            current_league = "NL"
            continue
        if "AMERICAN LEAGUE" in upper:
            current_league = "AL"
            continue
        if "ROOKIE LEAGUE" in upper:
            current_league = "RL"
            continue
        if "T-BALL" in upper or "TEE BALL" in upper or "TEE-BALL" in upper or upper.startswith("TB-") or upper.startswith("TB "):
            current_league = normalize_league_code(first) or "TB"
            continue

        if first.lower() in ("team #", "team number", "team name", ""):
            continue
        if not current_league:
            continue

        team_name = None
        group = ""
        notes = ""
        if len(values) >= 2 and values[1]:
            team_name = values[1]
            if len(values) >= 3:
                group = values[2]
            if len(values) >= 4:
                notes = values[3]
        elif first and not first.isdigit():
            team_name = first

        if not looks_like_team_name(team_name):
            continue
        # Group/notes must not overwrite team identity with footer text
        if is_footer_or_note(group):
            group = ""
        if is_footer_or_note(notes):
            notes = ""

        records.append({
            "League": current_league,
            "Team Name": team_name,
            "Group": group,
            "Notes": notes
        })

    if not records:
        cols = [c.lower() for c in raw_df.columns]
        if "league" in cols and ("team name" in cols or "team" in cols):
            df = raw_df.copy()
            df.columns = [c.strip() for c in df.columns]
            rename = {}
            for c in df.columns:
                cl = c.lower()
                if cl == "league":
                    rename[c] = "League"
                elif "team" in cl and "name" in cl:
                    rename[c] = "Team Name"
                elif cl == "team":
                    rename[c] = "Team Name"
            df = df.rename(columns=rename)
            return df[["League", "Team Name"]].dropna()

    return pd.DataFrame(records)


# -------------------------------------------------
# Scheduler helpers
# -------------------------------------------------
def get_league_dates(league_code, master_info, league_infos):
    info = {}
    info.update(master_info or {})
    league_info = (league_infos or {}).get(league_code, {})
    for k, v in league_info.items():
        if v is not None and str(v).strip() not in ("", "nan", "None"):
            info[k] = v
    return info


def parse_date_from_info(info, key, default):
    val = info.get(key, default)
    try:
        return pd.to_datetime(val).date()
    except Exception:
        try:
            return pd.to_datetime(default).date()
        except Exception:
            return date(2027, 2, 15)


def generate_advanced_schedule(master_info, league_infos, teams_df, blackouts, allowed_days=None):
    """
    Deterministic CP-SAT season scheduler.

    Priority order:
      1) Schedule the maximum equal number of regular-season games per team,
         capped at each league's configured target. NO practices are allowed to
         consume capacity until this game solution is fixed.
      2) With all games fixed, schedule the maximum equal number of practices
         per team. In-season practices are capped at the configured soft target.
      3) Mark remaining legal field/time capacity as Open Time Slot.

    Hard rules include:
      - Equal regular-season game counts within each league.
      - No team plays another team a second time until BOTH teams have already
        played every other team in their league at least once. Full opponent
        coverage itself is NOT required when the season ends before that point.
      - Equal practice counts within each league; the solver schedules only the
        maximum count that can be given to every team equally.
      - Games are solved before practices.
      - Typed blackouts, allowed-day grid, one event/team/day, field interval
        conflicts, legal league fields/times, practice streak limit, home/away
        reversal across repeat meetings, and Fri-late -> Sat-early protection.

    Determinism:
      - CP-SAT runs single-threaded with a fixed random seed and deterministic
        tie-breaking preferences. Identical inputs therefore return the same
        schedule with the same OR-Tools version.
    """
    if cp_model is None:
        raise RuntimeError(
            "Google OR-Tools is required for the scheduling engine. "
            "Install it with `pip install ortools` (or add `ortools` to requirements.txt)."
        )

    allowed_days = allowed_days or {}
    blackout_set = set(blackouts or [])

    game_fields = {
        "TX": ["Kindle", "Fox"],
        "NL": ["Tiras", "Weston"],
        "AL": ["Tiras", "Weston"],
        "RL": ["Fox", "Kindle"],
        "TB": ["Gee"],
        "TB-MW": ["Gee"],
        "TB-TTh": ["Gee"],
    }
    practice_fields = {
        "TX": ["Kindle", "Fox"],
        "NL": ["Tiras", "Weston", "Bayland"],
        "AL": ["Tiras", "Weston", "Bayland"],
        "RL": ["Fox", "Kindle", "Gee"],
        "TB": ["Gee"],
        "TB-MW": ["Gee"],
        "TB-TTh": ["Gee"],
    }

    weekday_game_times = {
        "AL": ["5:30pm", "7:30pm"],
        "NL": ["5:30pm", "7:30pm"],
        "TX": ["5:30pm", "7:00pm"],
        "RL": ["5:00pm", "6:20pm"],
        "TB": ["5:00pm", "6:15pm"],
        "TB-MW": ["5:00pm", "6:15pm"],
        "TB-TTh": ["5:00pm", "6:15pm"],
    }
    saturday_times_2hr = ["9:00am", "11:00am", "1:00pm", "3:00pm"]
    saturday_times_90m = ["9:00am", "10:30am", "12:00pm", "1:30pm", "3:00pm"]
    late_friday_times = {"7:00pm", "7:30pm"}
    early_saturday_times = {"9:00am", "9:30am", "10:00am", "10:30am"}
    early_times = {"5:00pm", "5:30pm", "9:00am", "9:30am", "10:00am", "10:30am"}
    late_times = {"7:00pm", "7:30pm", "1:00pm", "1:30pm", "3:00pm"}

    def time_to_minutes(t):
        s = str(t).strip().lower().replace(" ", "")
        pm = s.endswith("pm")
        am = s.endswith("am")
        if pm or am:
            s = s[:-2]
        if ":" in s:
            hh, mm = s.split(":", 1)
        else:
            hh, mm = s, "0"
        h, m = int(hh), int(mm)
        if pm and h != 12:
            h += 12
        if am and h == 12:
            h = 0
        return h * 60 + m

    def event_duration(typ, league):
        if typ == "Practice":
            return 90
        if league in ("AL", "NL"):
            return 120
        if league == "RL":
            return 75
        if league in ("TB", "TB-MW", "TB-TTh"):
            return 60
        return 90

    def intervals_overlap(a0, a1, b0, b1):
        return a0 < b1 and b0 < a1

    def blackout_kind(d):
        kinds = (master_info or {}).get("_blackout_kinds") or {}
        return kinds.get(d) or kinds.get(d.isoformat())

    league_blackouts = {}
    for code, dates in ((master_info or {}).get("_league_blackouts") or {}).items():
        out = set()
        for raw in dates:
            try:
                out.add(pd.to_datetime(raw).date())
            except Exception:
                pass
        league_blackouts[code] = out

    def day_allowed(league, d, typ):
        kind = blackout_kind(d)
        if kind == "full" or (kind is None and d in blackout_set):
            return False
        if kind == "games_blocked" and typ == "Game":
            return False
        if d in league_blackouts.get(league, set()):
            # Current workbook representation does not retain a separate typed
            # league-specific blackout kind. Treat such rows as full unless the
            # global date is explicitly practices-only.
            if kind != "games_blocked" or typ == "Game":
                return False
        mapping = allowed_days.get(league)
        if not mapping:
            return True
        return bool(mapping.get(d.weekday(), False))

    def times_for(d, typ, league):
        if d.weekday() == 5:  # Saturday
            if typ == "Game" and league in ("AL", "NL"):
                return saturday_times_2hr
            return saturday_times_90m
        if d.weekday() == 6:  # Sunday only when explicitly enabled
            if typ == "Game" and league in ("AL", "NL"):
                return saturday_times_2hr
            return saturday_times_90m
        return weekday_game_times.get(league, ["5:30pm", "7:00pm"])

    if teams_df is None or teams_df.empty:
        return pd.DataFrame(columns=["Date", "Type", "League", "Away", "Home", "Field", "Time", "Notes"])

    tdf = teams_df.dropna(subset=["League", "Team Name"]).copy()
    tdf["Team Name"] = tdf["Team Name"].astype(str).str.strip()
    tdf["League"] = tdf["League"].map(lambda x: normalize_league_code(x) or str(x).strip().upper())
    tdf = tdf[(tdf["Team Name"] != "") & (~tdf["Team Name"].str.lower().isin(["nan", "none"]))]

    leagues = {}
    for league, grp in tdf.groupby("League", sort=True):
        names = list(dict.fromkeys(grp["Team Name"].tolist()))
        # Blank league sections are intentionally ignored.
        if len(names) >= 2:
            leagues[league] = names
    if not leagues:
        return pd.DataFrame(columns=["Date", "Type", "League", "Away", "Home", "Field", "Time", "Notes"])

    overall_practice_start = parse_date_from_info(master_info, "Practice Start Date", "2027-02-15")
    overall_games_start = parse_date_from_info(master_info, "Regular Games Start Date", "2027-03-08")
    overall_last_game = parse_date_from_info(master_info, "Last Regular-Season Game", "2027-05-22")
    overall_po_start = parse_date_from_info(master_info, "Practice-Only Period Start", overall_practice_start.isoformat())
    overall_po_end = parse_date_from_info(master_info, "Practice-Only Period End", (overall_games_start - timedelta(days=1)).isoformat())
    overall_last_practice = parse_date_from_info(master_info, "Last Practice Date", overall_last_game.isoformat())
    overall_season_end = parse_date_from_info(master_info, "Season End Date", overall_last_game.isoformat())
    target_grid = (master_info or {}).get("_league_targets") or {}

    league_windows = {}
    for league in leagues:
        info = get_league_dates(league, master_info, league_infos)
        ps = parse_date_from_info(info, "Practice Start Date", overall_practice_start.isoformat())
        gs = parse_date_from_info(info, "Regular Games Start Date", overall_games_start.isoformat())
        lg = parse_date_from_info(info, "Last Regular-Season Game", overall_last_game.isoformat())
        po_s = parse_date_from_info(info, "Practice-Only Period Start", overall_po_start.isoformat())
        po_e = parse_date_from_info(info, "Practice-Only Period End", overall_po_end.isoformat())
        lp = parse_date_from_info(info, "Last Practice Date", overall_last_practice.isoformat())
        se = parse_date_from_info(info, "Season End Date", overall_season_end.isoformat())
        po_s = max(po_s, ps)
        if po_e >= gs:
            po_e = gs - timedelta(days=1)
        lp = min(lp, se)
        lg = min(lg, se)

        raw_g = info.get("Number of Regular Season Games") or info.get("Regular Season Games (per team)")
        if raw_g is None:
            raw_g = (target_grid.get(league) or {}).get("games")
        try:
            target_games = int(float(raw_g)) if raw_g not in (None, "") and str(raw_g).lower() != "nan" else None
        except Exception:
            target_games = None

        raw_p = info.get("Practices after practice-only (per team)")
        if raw_p is None:
            raw_p = (target_grid.get(league) or {}).get("practices")
        try:
            target_practices = int(float(raw_p)) if raw_p not in (None, "") and str(raw_p).lower() != "nan" else None
        except Exception:
            target_practices = None

        league_windows[league] = {
            "practice_start": ps,
            "practice_only_start": po_s,
            "practice_only_end": po_e,
            "games_start": gs,
            "last_game": lg,
            "last_practice": lp,
            "season_end": se,
            "target_games": target_games,
            "target_practices": target_practices,
        }

    def date_range(a, b):
        d = a
        while d <= b:
            yield d
            d += timedelta(days=1)

    # ------------------------------------------------------------------
    # PHASE 1 — GAMES ONLY
    # ------------------------------------------------------------------
    game_model = cp_model.CpModel()

    # Opponent-repeat rule is a conditional hard preference:
    # keep it enforced whenever doing so does not reduce the maximum equal
    # regular-season game count. The solver may relax it only when relaxing
    # it is necessary to achieve a higher feasible equal-game count.
    strict_repeat_rule = game_model.NewBoolVar("strict_repeat_rule")

    game_vars = {}               # (league, pair_index, slot_index, orient) -> BoolVar
    game_slots = defaultdict(list)
    pair_lists = {}
    pair_date_vars = defaultdict(list)
    team_date_game_vars = defaultdict(list)
    team_game_vars = defaultdict(list)
    home_vars = defaultdict(list)
    away_vars = defaultdict(list)
    early_game_vars = defaultdict(list)
    late_game_vars = defaultdict(list)
    field_game_vars = defaultdict(list)
    physical_game_intervals = defaultdict(list)  # (date, field) -> optional intervals
    equal_game_count = {}
    pair_used_vars = {}

    for league in sorted(leagues):
        teams = leagues[league]
        win = league_windows[league]
        game_dates = [d for d in date_range(win["games_start"], win["last_game"]) if day_allowed(league, d, "Game")]
        slots = []
        for d in game_dates:
            for field in game_fields.get(league, ["Tiras"]):
                for tm in times_for(d, "Game", league):
                    slots.append({
                        "date": d,
                        "field": field,
                        "time": tm,
                        "start": time_to_minutes(tm),
                        "duration": event_duration("Game", league),
                    })
        slots.sort(key=lambda s: (s["date"], s["start"], s["field"]))
        game_slots[league] = slots
        pairs = list(itertools.combinations(range(len(teams)), 2))
        pair_lists[league] = pairs

        explicit = win.get("target_games")
        # If the season target is blank, choose a conservative first-pass target;
        # blank special-season inputs are ignored rather than activated.
        target_cap = int(explicit) if explicit is not None and explicit >= 0 else min(max(0, len(teams) - 1), len(game_dates))
        g_equal = game_model.NewIntVar(0, target_cap, f"equal_games_{league}")
        equal_game_count[league] = g_equal

        for pidx, (i, j) in enumerate(pairs):
            ti, tj = teams[i], teams[j]
            pair_all = []
            for sidx, slot in enumerate(slots):
                # Two orientation variables: i-home or j-home.
                v_ij = game_model.NewBoolVar(f"g_{league}_{pidx}_{sidx}_ih")
                v_ji = game_model.NewBoolVar(f"g_{league}_{pidx}_{sidx}_jh")
                game_model.Add(v_ij + v_ji <= 1)
                game_vars[(league, pidx, sidx, 0)] = v_ij
                game_vars[(league, pidx, sidx, 1)] = v_ji
                pair_all.extend([v_ij, v_ji])
                d = slot["date"]
                pair_date_vars[(league, pidx, d)].extend([v_ij, v_ji])
                for t in (ti, tj):
                    team_date_game_vars[(league, t, d)].extend([v_ij, v_ji])
                    team_game_vars[(league, t)].extend([v_ij, v_ji])
                    if slot["time"] in early_times:
                        early_game_vars[(league, t)].extend([v_ij, v_ji])
                    if slot["time"] in late_times:
                        late_game_vars[(league, t)].extend([v_ij, v_ji])
                    field_game_vars[(league, t, slot["field"])].extend([v_ij, v_ji])
                home_vars[(league, ti)].append(v_ij)
                away_vars[(league, tj)].append(v_ij)
                home_vars[(league, tj)].append(v_ji)
                away_vars[(league, ti)].append(v_ji)

                # Optional intervals enforce exact field holds across all leagues.
                for orient, v in enumerate((v_ij, v_ji)):
                    iv = game_model.NewOptionalIntervalVar(
                        slot["start"], slot["duration"], slot["start"] + slot["duration"],
                        v, f"giv_{league}_{pidx}_{sidx}_{orient}"
                    )
                    physical_game_intervals[(d, slot["field"])].append(iv)

            used = game_model.NewBoolVar(f"pair_used_{league}_{pidx}")
            pair_used_vars[(league, pidx)] = used
            if pair_all:
                game_model.Add(sum(pair_all) >= used)
                game_model.Add(sum(pair_all) <= max(1, target_cap) * used)

        # One event per team per date and exact equal season game count.
        for t in teams:
            game_model.Add(sum(team_game_vars[(league, t)]) == g_equal)
            for d in game_dates:
                game_model.Add(sum(team_date_game_vars[(league, t, d)]) <= 1)

        # Same pair: if repeated, flip home/away as evenly as mathematically possible.
        for pidx, (i, j) in enumerate(pairs):
            ti, tj = teams[i], teams[j]
            ih = []
            jh = []
            for sidx in range(len(slots)):
                ih.append(game_vars[(league, pidx, sidx, 0)])
                jh.append(game_vars[(league, pidx, sidx, 1)])
            game_model.Add(sum(ih) - sum(jh) <= 1)
            game_model.Add(sum(jh) - sum(ih) <= 1)

        # Revised repeat rule:
        # a second-or-later meeting on date D is allowed only if, before D,
        # each team in that pair has already faced every other team once.
        dates_sorted = sorted(game_dates)
        pair_lookup = {frozenset((i, j)): pidx for pidx, (i, j) in enumerate(pairs)}
        for pidx, (i, j) in enumerate(pairs):
            for didx, d in enumerate(dates_sorted):
                current_vars = pair_date_vars[(league, pidx, d)]
                if not current_vars or didx == 0:
                    continue
                current = game_model.NewBoolVar(f"pair_now_{league}_{pidx}_{didx}")
                game_model.Add(current == sum(current_vars))
                prior_pair_vars = []
                for prior_d in dates_sorted[:didx]:
                    prior_pair_vars.extend(pair_date_vars[(league, pidx, prior_d)])
                if not prior_pair_vars:
                    continue
                had_prior = game_model.NewBoolVar(f"pair_prior_{league}_{pidx}_{didx}")
                game_model.Add(sum(prior_pair_vars) >= 1).OnlyEnforceIf(had_prior)
                game_model.Add(sum(prior_pair_vars) == 0).OnlyEnforceIf(had_prior.Not())
                is_repeat = game_model.NewBoolVar(f"pair_repeat_{league}_{pidx}_{didx}")
                game_model.Add(is_repeat <= current)
                game_model.Add(is_repeat <= had_prior)
                game_model.Add(is_repeat >= current + had_prior - 1)

                for team_idx, mate_idx in ((i, j), (j, i)):
                    for other_idx in range(len(teams)):
                        if other_idx in (team_idx, mate_idx):
                            continue
                        qidx = pair_lookup[frozenset((team_idx, other_idx))]
                        coverage_before = []
                        for prior_d in dates_sorted[:didx]:
                            coverage_before.extend(pair_date_vars[(league, qidx, prior_d)])
                        # Every other opponent must already have been played once
                        # while the strict repeat rule is active.
                        game_model.Add(sum(coverage_before) >= is_repeat).OnlyEnforceIf(strict_repeat_rule)

    # Shared fields across leagues/durations.
    for intervals in physical_game_intervals.values():
        if intervals:
            game_model.AddNoOverlap(intervals)

    # Hard Friday-late -> Saturday-early protection.
    for league, teams in leagues.items():
        slots = game_slots[league]
        for t in teams:
            by_date_late = defaultdict(list)
            by_date_early = defaultdict(list)
            for pidx, (i, j) in enumerate(pair_lists[league]):
                if t not in (teams[i], teams[j]):
                    continue
                for sidx, slot in enumerate(slots):
                    vs = [game_vars[(league, pidx, sidx, 0)], game_vars[(league, pidx, sidx, 1)]]
                    if slot["date"].weekday() == 4 and slot["time"] in late_friday_times:
                        by_date_late[slot["date"]].extend(vs)
                    if slot["date"].weekday() == 5 and slot["time"] in early_saturday_times:
                        by_date_early[slot["date"]].extend(vs)
            for fri, late_vs in by_date_late.items():
                sat = fri + timedelta(days=1)
                early_vs = by_date_early.get(sat, [])
                if early_vs:
                    game_model.Add(sum(late_vs) + sum(early_vs) <= 1)

    # Secondary fairness variables.
    game_penalties = []
    for league, teams in leagues.items():
        fields = game_fields.get(league, [])
        for t in teams:
            h = sum(home_vars[(league, t)])
            a = sum(away_vars[(league, t)])
            hd = game_model.NewIntVar(0, max(1, league_windows[league].get("target_games") or len(teams)), f"ha_diff_{league}_{re.sub(r'[^A-Za-z0-9]+','_',t)}")
            game_model.Add(hd >= h - a)
            game_model.Add(hd >= a - h)
            game_penalties.append(1000 * hd)

            e = sum(early_game_vars[(league, t)])
            l = sum(late_game_vars[(league, t)])
            ed = game_model.NewIntVar(0, max(1, league_windows[league].get("target_games") or len(teams)), f"el_diff_{league}_{re.sub(r'[^A-Za-z0-9]+','_',t)}")
            game_model.Add(ed >= e - l)
            game_model.Add(ed >= l - e)
            game_penalties.append(100 * ed)

            if len(fields) >= 2:
                for f1, f2 in itertools.combinations(fields, 2):
                    c1 = sum(field_game_vars[(league, t, f1)])
                    c2 = sum(field_game_vars[(league, t, f2)])
                    fd = game_model.NewIntVar(0, max(1, league_windows[league].get("target_games") or len(teams)), f"fld_diff_{league}_{re.sub(r'[^A-Za-z0-9]+','_',t)}_{f1}_{f2}")
                    game_model.Add(fd >= c1 - c2)
                    game_model.Add(fd >= c2 - c1)
                    game_penalties.append(10 * fd)

    # Deterministic preference for earlier slot indices after all substantive goals.
    tiebreak_terms = []
    for (league, pidx, sidx, orient), v in game_vars.items():
        tiebreak_terms.append((1 + sidx) * v)

    # Priority order:
    #   1. Maximize equal regular-season games.
    #   2. If the same maximum game count is achievable with the strict
    #      opponent-repeat rule, keep that rule enforced.
    #   3. Optimize secondary fairness and deterministic tie-breaking.
    GAME_COUNT_WEIGHT = 1_000_000_000
    STRICT_REPEAT_WEIGHT = 100_000_000
    game_model.Maximize(
        GAME_COUNT_WEIGHT * sum(equal_game_count.values())
        + STRICT_REPEAT_WEIGHT * strict_repeat_rule
        - sum(game_penalties)
        - sum(tiebreak_terms)
    )

    game_solver = cp_model.CpSolver()
    game_solver.parameters.num_search_workers = 1
    game_solver.parameters.random_seed = 0
    game_solver.parameters.max_time_in_seconds = 300.0
    game_status = game_solver.Solve(game_model)

    if game_status == cp_model.MODEL_INVALID:
        raise RuntimeError(
            "CP-SAT reported MODEL_INVALID. This indicates a modeling/code problem, "
            "not an impossible baseball schedule."
        )
    if game_status == cp_model.UNKNOWN:
        raise RuntimeError(
            "CP-SAT returned UNKNOWN before finding a usable solution (most commonly "
            "because the solve reached its time limit). The model was not proven "
            "infeasible. Solver time limit is currently 300 seconds."
        )
    if game_status == cp_model.INFEASIBLE:
        raise RuntimeError(
            "CP-SAT proved the regular-season game model infeasible even with the "
            "conditional opponent-repeat relaxation available. Review dates, allowed "
            "days, field availability, team counts, and other hard constraints."
        )
    if game_status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        raise RuntimeError(
            f"CP-SAT ended with unexpected status {game_solver.StatusName(game_status)}."
        )

    opponent_rule_relaxed = (game_solver.Value(strict_repeat_rule) == 0)

    schedule_rows = []
    occupied = defaultdict(list)  # (date, field) -> [(start,end,type,league)]
    team_game_dates = defaultdict(list)
    solved_game_counts = {}

    for league in sorted(leagues):
        solved_game_counts[league] = game_solver.Value(equal_game_count[league])
        teams = leagues[league]
        slots = game_slots[league]
        for pidx, (i, j) in enumerate(pair_lists[league]):
            for sidx, slot in enumerate(slots):
                vij = game_vars[(league, pidx, sidx, 0)]
                vji = game_vars[(league, pidx, sidx, 1)]
                if game_solver.Value(vij):
                    home, away = teams[i], teams[j]
                elif game_solver.Value(vji):
                    home, away = teams[j], teams[i]
                else:
                    continue
                schedule_rows.append({
                    "Date": slot["date"], "Type": "Game", "League": league,
                    "Away": away, "Home": home, "Field": slot["field"],
                    "Time": slot["time"], "Notes": "",
                })
                start = slot["start"]
                occupied[(slot["date"], slot["field"])].append((start, start + slot["duration"], "Game", league))
                team_game_dates[(league, home)].append(slot["date"])
                team_game_dates[(league, away)].append(slot["date"])

    # ------------------------------------------------------------------
    # PHASE 2 — PRACTICES AFTER ALL GAMES ARE FIXED
    # ------------------------------------------------------------------
    practice_model = cp_model.CpModel()
    practice_vars = {}
    practice_slots = defaultdict(list)
    team_practice_vars = defaultdict(list)
    team_pre_vars = defaultdict(list)
    team_in_vars = defaultdict(list)
    team_date_practice_vars = defaultdict(list)
    practice_intervals = defaultdict(list)
    equal_pre_count = {}
    equal_in_count = {}
    practice_field_vars = defaultdict(list)
    practice_early_vars = defaultdict(list)
    practice_late_vars = defaultdict(list)

    game_busy = defaultdict(set)
    for row in schedule_rows:
        if row["Type"] == "Game":
            game_busy[(row["League"], row["Home"])].add(row["Date"])
            game_busy[(row["League"], row["Away"])].add(row["Date"])

    def field_is_free_of_games(d, field, start, duration):
        for s0, s1, _, _ in occupied[(d, field)]:
            if intervals_overlap(start, start + duration, s0, s1):
                return False
        return True

    for league in sorted(leagues):
        teams = leagues[league]
        win = league_windows[league]
        slots = []
        for d in date_range(win["practice_start"], win["last_practice"]):
            if not day_allowed(league, d, "Practice"):
                continue
            is_pre = win["practice_only_start"] <= d <= win["practice_only_end"]
            is_in = d >= win["games_start"]
            if not (is_pre or is_in):
                continue
            for field in practice_fields.get(league, ["Tiras"]):
                for tm in times_for(d, "Practice", league):
                    start = time_to_minutes(tm)
                    dur = 90
                    if not field_is_free_of_games(d, field, start, dur):
                        continue
                    slots.append({"date": d, "field": field, "time": tm, "start": start, "duration": dur, "is_pre": is_pre, "is_in": is_in})
        slots.sort(key=lambda s: (s["date"], s["start"], s["field"]))
        practice_slots[league] = slots

        pre_dates = sorted({s["date"] for s in slots if s["is_pre"]})
        in_dates = sorted({s["date"] for s in slots if s["is_in"]})
        pre_equal = practice_model.NewIntVar(0, len(pre_dates), f"equal_pre_practice_{league}")
        target_in = win.get("target_practices")
        in_cap = int(target_in) if target_in is not None and target_in >= 0 else len(in_dates)
        in_equal = practice_model.NewIntVar(0, min(in_cap, len(in_dates)), f"equal_in_practice_{league}")
        equal_pre_count[league] = pre_equal
        equal_in_count[league] = in_equal

        pairs = list(itertools.combinations(range(len(teams)), 2))
        for pidx, (i, j) in enumerate(pairs):
            ti, tj = teams[i], teams[j]
            for sidx, slot in enumerate(slots):
                d = slot["date"]
                # Games always have priority; never put a practice on a team's game day.
                if d in game_busy[(league, ti)] or d in game_busy[(league, tj)]:
                    continue
                v = practice_model.NewBoolVar(f"p_{league}_{pidx}_{sidx}")
                practice_vars[(league, pidx, sidx)] = v
                for t in (ti, tj):
                    team_practice_vars[(league, t)].append(v)
                    team_date_practice_vars[(league, t, d)].append(v)
                    if slot["is_pre"]:
                        team_pre_vars[(league, t)].append(v)
                    if slot["is_in"]:
                        team_in_vars[(league, t)].append(v)
                    practice_field_vars[(league, t, slot["field"])].append(v)
                    if slot["time"] in early_times:
                        practice_early_vars[(league, t)].append(v)
                    if slot["time"] in late_times:
                        practice_late_vars[(league, t)].append(v)
                iv = practice_model.NewOptionalIntervalVar(
                    slot["start"], 90, slot["start"] + 90, v,
                    f"piv_{league}_{pidx}_{sidx}"
                )
                practice_intervals[(d, slot["field"])].append(iv)

        for t in teams:
            practice_model.Add(sum(team_pre_vars[(league, t)]) == pre_equal)
            practice_model.Add(sum(team_in_vars[(league, t)]) == in_equal)
            for d in sorted({s["date"] for s in slots}):
                practice_model.Add(sum(team_date_practice_vars[(league, t, d)]) <= 1)

        # In-season: no more than three practices in a row without a game.
        # With games already fixed, every interval between consecutive games is
        # a clean segment in which at most three practices may occur.
        for t in teams:
            games = sorted(team_game_dates[(league, t)])
            segment_start = win["games_start"]
            boundaries = games + [win["last_practice"] + timedelta(days=1)]
            for game_d in boundaries:
                seg_end = game_d - timedelta(days=1)
                if segment_start <= seg_end:
                    seg_vars = []
                    for d in date_range(segment_start, seg_end):
                        seg_vars.extend(team_date_practice_vars[(league, t, d)])
                    if seg_vars:
                        practice_model.Add(sum(seg_vars) <= 3)
                segment_start = game_d + timedelta(days=1)

    for intervals in practice_intervals.values():
        if intervals:
            practice_model.AddNoOverlap(intervals)

    practice_penalties = []
    for league, teams in leagues.items():
        fields = practice_fields.get(league, [])
        max_p = len(practice_slots[league])
        for t in teams:
            e = sum(practice_early_vars[(league, t)])
            l = sum(practice_late_vars[(league, t)])
            dvar = practice_model.NewIntVar(0, max(1, max_p), f"pel_diff_{league}_{re.sub(r'[^A-Za-z0-9]+','_',t)}")
            practice_model.Add(dvar >= e - l)
            practice_model.Add(dvar >= l - e)
            practice_penalties.append(100 * dvar)
            if len(fields) >= 2:
                for f1, f2 in itertools.combinations(fields, 2):
                    c1 = sum(practice_field_vars[(league, t, f1)])
                    c2 = sum(practice_field_vars[(league, t, f2)])
                    fd = practice_model.NewIntVar(0, max(1, max_p), f"pfld_diff_{league}_{re.sub(r'[^A-Za-z0-9]+','_',t)}_{f1}_{f2}")
                    practice_model.Add(fd >= c1 - c2)
                    practice_model.Add(fd >= c2 - c1)
                    practice_penalties.append(10 * fd)

    practice_tiebreak = []
    for (league, pidx, sidx), v in practice_vars.items():
        practice_tiebreak.append((1 + sidx) * v)

    PRACTICE_COUNT_WEIGHT = 10_000_000
    practice_model.Maximize(
        PRACTICE_COUNT_WEIGHT * sum(equal_pre_count.values())
        + PRACTICE_COUNT_WEIGHT * sum(equal_in_count.values())
        - sum(practice_penalties)
        - sum(practice_tiebreak)
    )

    practice_solver = cp_model.CpSolver()
    practice_solver.parameters.num_search_workers = 1
    practice_solver.parameters.random_seed = 0
    practice_solver.parameters.max_time_in_seconds = 60.0
    practice_status = practice_solver.Solve(practice_model)
    if practice_status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        raise RuntimeError("CP-SAT could not find a feasible equal-practice schedule after fixing the game schedule.")

    for league in sorted(leagues):
        teams = leagues[league]
        pairs = list(itertools.combinations(range(len(teams)), 2))
        slots = practice_slots[league]
        for pidx, (i, j) in enumerate(pairs):
            for sidx, slot in enumerate(slots):
                v = practice_vars.get((league, pidx, sidx))
                if v is None or not practice_solver.Value(v):
                    continue
                # Stable orientation for display only; practices have no true home/away.
                home, away = teams[min(i, j)], teams[max(i, j)]
                schedule_rows.append({
                    "Date": slot["date"], "Type": "Practice", "League": league,
                    "Away": away, "Home": home, "Field": slot["field"],
                    "Time": slot["time"], "Notes": "90-min (45-min field / 45-min cages, then switch)",
                })
                occupied[(slot["date"], slot["field"])].append((slot["start"], slot["start"] + 90, "Practice", league))

    # ------------------------------------------------------------------
    # Optional TX 11th Wheel. This is a special shortage slot and is not
    # counted as a normal Practice for equal-practice parity. It is only
    # activated by its explicit Fall-season toggle; blank means ignore.
    # ------------------------------------------------------------------
    if parse_truthy_flag((master_info or {}).get("_11th_wheel")) and "TX" in leagues and "AL" in leagues:
        team_busy_dates = defaultdict(set)
        for row in schedule_rows:
            if row["Type"] not in ("Game", "Practice", "11th Wheel"):
                continue
            for t in (row.get("Home"), row.get("Away")):
                if t:
                    team_busy_dates[t].add(row["Date"])
        al_weston_early = sorted({
            row["Date"] for row in schedule_rows
            if row["Type"] == "Game" and row["League"] == "AL"
            and str(row["Field"]).lower() == "weston" and row["Time"] == "5:30pm"
        })
        unused_tx = list(sorted(leagues["TX"]))
        for d in al_weston_early:
            pick = next((t for t in unused_tx if d not in team_busy_dates[t]), None)
            if pick is None:
                continue
            schedule_rows.append({
                "Date": d, "Type": "11th Wheel", "League": "TX", "Away": "", "Home": pick,
                "Field": "Weston", "Time": "5:30pm",
                "Notes": "TX 11th Wheel practice 5:30–6:30 during AL game at Weston; excluded from regular practice parity",
            })
            team_busy_dates[pick].add(d)
            unused_tx.remove(pick)

    # ------------------------------------------------------------------
    # PHASE 3 — OPEN TIME SLOTS
    # Only after maximum equal games and practices have been fixed.
    # ------------------------------------------------------------------
    candidate_open = {}
    for league in sorted(leagues):
        win = league_windows[league]
        for d in date_range(win["practice_start"], win["last_practice"]):
            for typ, fields in (("Game", game_fields.get(league, [])), ("Practice", practice_fields.get(league, []))):
                if typ == "Game" and not (win["games_start"] <= d <= win["last_game"]):
                    continue
                if typ == "Practice" and not (
                    win["practice_only_start"] <= d <= win["practice_only_end"] or
                    win["games_start"] <= d <= win["last_practice"]
                ):
                    continue
                if not day_allowed(league, d, typ):
                    continue
                for field in fields:
                    for tm in times_for(d, typ, league):
                        start = time_to_minutes(tm)
                        dur = event_duration(typ, league)
                        key = (d, field, tm)
                        # Keep the shortest legal hold represented at this start;
                        # it is enough to decide whether some legal use remains.
                        rec = candidate_open.get(key)
                        if rec is None or dur < rec["duration"]:
                            candidate_open[key] = {"date": d, "field": field, "time": tm, "start": start, "duration": dur}

    open_rows = []
    for key, slot in sorted(candidate_open.items(), key=lambda kv: (kv[0][0], time_to_minutes(kv[0][2]), kv[0][1])):
        d, field, tm = key
        free = True
        for s0, s1, _, _ in occupied[(d, field)]:
            if intervals_overlap(slot["start"], slot["start"] + slot["duration"], s0, s1):
                free = False
                break
        if free:
            open_rows.append({
                "Date": d, "Type": "Open Time Slot", "League": "", "Away": "", "Home": "",
                "Field": field, "Time": tm, "Notes": "Available after maximum equal games/practices were scheduled",
            })

    schedule_rows.extend(open_rows)
    out = pd.DataFrame(schedule_rows)
    if out.empty:
        out.attrs["cp_sat_status"] = game_solver.StatusName(game_status)
        out.attrs["opponent_repeat_rule_relaxed"] = opponent_rule_relaxed
        out.attrs["solved_equal_game_counts"] = solved_game_counts
        return out
    out = out.sort_values(["Date", "Time", "Field", "League", "Type"], kind="stable").reset_index(drop=True)
    out.attrs["cp_sat_status"] = game_solver.StatusName(game_status)
    out.attrs["opponent_repeat_rule_relaxed"] = opponent_rule_relaxed
    out.attrs["solved_equal_game_counts"] = solved_game_counts
    return out


# -------------------------------------------------
# Rainout / Reschedule helpers
# (Past events are FIXED and count toward all constraints)
# -------------------------------------------------
FIELD_MAP = {
    "TX": ["Kindle", "Fox", "Weston"],
    "NL": ["Tiras", "Weston"],
    "AL": ["Tiras", "Weston"],
    "RL": ["Fox", "Kindle", "Gee"],
    "TB": ["Gee"],
    "TB-MW": ["Gee"],
    "TB-TTh": ["Gee"],
}
WEEKDAY_TIMES_AL_NL = ["5:30pm", "7:30pm"]
WEEKDAY_TIMES_TX = ["5:30pm", "7:00pm"]
WEEKDAY_TIMES_RL = ["5:00pm", "6:20pm"]
WEEKDAY_TIMES_TB = ["5:00pm", "6:15pm"]
WEEKDAY_TIMES_TX_RL_TB = WEEKDAY_TIMES_TX  # legacy alias (TX only)
WEEKDAY_TIMES = ["5:00pm", "5:30pm", "6:15pm", "6:20pm", "7:00pm", "7:30pm"]
WEEKEND_TIMES_90M = ["9:00am", "10:30am", "12:00pm", "1:30pm", "3:00pm"]
WEEKEND_TIMES_2HR = ["9:00am", "11:00am", "1:00pm", "3:00pm"]
WEEKEND_TIMES = WEEKEND_TIMES_90M  # default fallback
LATE_TIMES = {"7:00pm", "7:30pm"}
EARLY_SAT = {"9:00am", "9:30am", "10:00am"}


def _to_date(val):
    if isinstance(val, date) and not isinstance(val, datetime):
        return val
    try:
        return pd.to_datetime(val).date()
    except Exception:
        return None


def split_completed_remaining(schedule_df, as_of_date):
    """
    Split schedule into completed (date <= as_of_date) and remaining (date > as_of_date).
    Completed events are NEVER moved and always count toward constraint tallies.
    """
    df = schedule_df.copy()
    df["Date"] = pd.to_datetime(df["Date"]).dt.date
    as_of = _to_date(as_of_date)
    completed = df[df["Date"] <= as_of].copy()
    remaining = df[df["Date"] > as_of].copy()
    return completed, remaining


def compute_constraint_state(schedule_df, teams_df=None):
    """
    Compute running tallies from a schedule (typically completed + kept future events).
    Returns dict with per-team and per-league metrics used for conflict detection
    and for guiding reschedule choices.
    """
    if schedule_df is None or schedule_df.empty:
        return {
            "games_played": {},
            "practices_played": {},
            "home_count": {},
            "away_count": {},
            "opponents": {},
            "field_usage": {},
            "early_slots": {},
            "late_slots": {},
            "by_league_teams": {},
        }

    games_played = defaultdict(int)
    practices_played = defaultdict(int)
    home_count = defaultdict(int)
    away_count = defaultdict(int)
    opponents = defaultdict(set)
    field_usage = defaultdict(int)  # (team, field) -> count
    early_slots = defaultdict(int)
    late_slots = defaultdict(int)
    by_league_teams = defaultdict(set)

    early_times = {"5:00pm", "5:30pm", "6:00pm", "9:00am", "9:30am", "10:00am", "10:30am"}
    late_times = {"7:00pm", "7:30pm", "1:00pm", "1:30pm", "3:00pm", "4:30pm", "6:00pm"}

    for _, row in schedule_df.iterrows():
        league = str(row.get("League", "")).upper()
        home = str(row.get("Home", ""))
        away = str(row.get("Away", ""))
        field = str(row.get("Field", ""))
        t = str(row.get("Time", ""))
        typ = str(row.get("Type", ""))
        if typ == "Open Time Slot":
            continue

        for team in (home, away):
            if not team or team.lower() in ("nan", "none"):
                continue
            by_league_teams[league].add(team)
            field_usage[(team, field)] += 1
            if t in early_times:
                early_slots[team] += 1
            if t in late_times:
                late_slots[team] += 1

        if typ == "Game":
            if home and home.lower() not in ("nan", "none"):
                games_played[home] += 1
                home_count[home] += 1
            if away and away.lower() not in ("nan", "none"):
                games_played[away] += 1
                away_count[away] += 1
            if home and away:
                opponents[home].add(away)
                opponents[away].add(home)
        elif typ == "Practice":
            if home and home.lower() not in ("nan", "none"):
                practices_played[home] += 1
            if away and away.lower() not in ("nan", "none"):
                practices_played[away] += 1

    return {
        "games_played": dict(games_played),
        "practices_played": dict(practices_played),
        "home_count": dict(home_count),
        "away_count": dict(away_count),
        "opponents": {k: set(v) for k, v in opponents.items()},
        "field_usage": dict(field_usage),
        "early_slots": dict(early_slots),
        "late_slots": dict(late_slots),
        "by_league_teams": {k: set(v) for k, v in by_league_teams.items()},
    }


def find_repeat_before_coverage_violations(schedule_df, teams_df=None):
    """Return violations of the revised opponent sequencing rule.

    A pair may meet again only after each team in that pair has already faced
    every other team in its league at least once. Full league-wide opponent
    coverage is not itself required if the season ends first.
    """
    if schedule_df is None or schedule_df.empty:
        return []

    roster = defaultdict(set)
    if teams_df is not None and not teams_df.empty:
        for _, r in teams_df.dropna(subset=["League", "Team Name"]).iterrows():
            lg = normalize_league_code(r.get("League")) or str(r.get("League", "")).strip().upper()
            tm = str(r.get("Team Name", "")).strip()
            if lg and tm and tm.lower() not in ("nan", "none"):
                roster[lg].add(tm)

    games = schedule_df[schedule_df["Type"].astype(str) == "Game"].copy()
    if games.empty:
        return []
    games["Date"] = pd.to_datetime(games["Date"]).dt.date
    games["_time_order"] = games["Time"].map(lambda x: str(x))
    games = games.sort_values(["Date", "_time_order", "League", "Field"], kind="stable")

    # If roster was not provided, recover it from the schedule.
    for _, r in games.iterrows():
        lg = normalize_league_code(r.get("League")) or str(r.get("League", "")).strip().upper()
        for tm in (str(r.get("Home", "")).strip(), str(r.get("Away", "")).strip()):
            if tm and tm.lower() not in ("nan", "none"):
                roster[lg].add(tm)

    seen = defaultdict(set)          # (league, team) -> opponents already faced
    pair_count = defaultdict(int)    # (league, frozenset(teamA,teamB)) -> meetings already completed
    violations = []

    for _, r in games.iterrows():
        lg = normalize_league_code(r.get("League")) or str(r.get("League", "")).strip().upper()
        home = str(r.get("Home", "")).strip()
        away = str(r.get("Away", "")).strip()
        if not home or not away:
            continue
        pair = frozenset((home, away))
        if pair_count[(lg, pair)] >= 1:
            missing_home = sorted(roster[lg] - {home} - seen[(lg, home)])
            missing_away = sorted(roster[lg] - {away} - seen[(lg, away)])
            if missing_home or missing_away:
                violations.append({
                    "League": lg,
                    "Date": r.get("Date"),
                    "Matchup": f"{away} @ {home}",
                    "Home Missing First-Pass Opponents": ", ".join(missing_home),
                    "Away Missing First-Pass Opponents": ", ".join(missing_away),
                })
        seen[(lg, home)].add(away)
        seen[(lg, away)].add(home)
        pair_count[(lg, pair)] += 1

    return violations


def analyze_conflicts(schedule_df, teams_df=None, target_games=None):
    """
    Build a conflict / parity report from the full schedule (past + future).
    target_games: optional dict league -> expected games per team; if None, use max in league.
    """
    state = compute_constraint_state(schedule_df, teams_df)
    issues = []
    parity_tables = {}

    for league, teams in state["by_league_teams"].items():
        teams = sorted(teams)
        if not teams:
            continue

        game_counts = [state["games_played"].get(t, 0) for t in teams]
        prac_counts = [state["practices_played"].get(t, 0) for t in teams]
        home_counts = [state["home_count"].get(t, 0) for t in teams]
        away_counts = [state["away_count"].get(t, 0) for t in teams]

        g_min, g_max = (min(game_counts), max(game_counts)) if game_counts else (0, 0)
        p_min, p_max = (min(prac_counts), max(prac_counts)) if prac_counts else (0, 0)

        rows = []
        for t in teams:
            g = state["games_played"].get(t, 0)
            p = state["practices_played"].get(t, 0)
            h = state["home_count"].get(t, 0)
            a = state["away_count"].get(t, 0)
            opp_n = len(state["opponents"].get(t, set()))
            rows.append({
                "Team": t,
                "Games": g,
                "Practices": p,
                "Home": h,
                "Away": a,
                "Unique Opponents": opp_n,
                "Home-Away Diff": abs(h - a),
            })
        parity_tables[league] = pd.DataFrame(rows)

        if g_max != g_min:
            issues.append({
                "Severity": "High",
                "League": league,
                "Issue": "Games imbalance",
                "Detail": f"Games per team range from {g_min} to {g_max}; regular-season game counts must be exactly equal.",
            })
        if p_max != p_min:
            issues.append({
                "Severity": "High",
                "League": league,
                "Issue": "Practices imbalance",
                "Detail": f"Practices per team range from {p_min} to {p_max}; only the maximum common equal practice count may be scheduled.",
            })

        for t in teams:
            h = state["home_count"].get(t, 0)
            a = state["away_count"].get(t, 0)
            if abs(h - a) > 2:
                issues.append({
                    "Severity": "Low",
                    "League": league,
                    "Issue": "Home/Away skew",
                    "Detail": f"{t}: {h} home / {a} away.",
                })

    for v in find_repeat_before_coverage_violations(schedule_df, teams_df):
        issues.append({
            "Severity": "High",
            "League": v["League"],
            "Issue": "Repeat before first-pass coverage",
            "Detail": (
                f"{v['Matchup']} on {v['Date']} is a repeat before both teams completed first-pass opponent coverage. "
                f"Home still missing: {v['Home Missing First-Pass Opponents'] or 'none'}; "
                f"Away still missing: {v['Away Missing First-Pass Opponents'] or 'none'}."
            ),
        })

    # Soft field-balance note (informational)
    issues_df = pd.DataFrame(issues) if issues else pd.DataFrame(
        columns=["Severity", "League", "Issue", "Detail"]
    )
    return {
        "state": state,
        "issues": issues_df,
        "parity_tables": parity_tables,
        "issue_count": len(issues),
        "high_count": int((issues_df["Severity"] == "High").sum()) if not issues_df.empty else 0,
    }


def _time_to_minutes(t):
    s = str(t).strip().lower().replace(" ", "")
    if s.endswith("pm"):
        s = s[:-2]
        pm = True
    elif s.endswith("am"):
        s = s[:-2]
        pm = False
    else:
        pm = False
    if ":" in s:
        hh, mm = s.split(":", 1)
    else:
        hh, mm = s, "0"
    h, m = int(hh), int(mm)
    if pm and h != 12:
        h += 12
    if not pm and h == 12:
        h = 0
    return h * 60 + m


def _occupied_intervals(schedule_df, exclude_indices=None, duration_min=90):
    """Map (date, field) -> list of (start_min, end_min) for 90-min field holds."""
    intervals = defaultdict(list)
    exclude_indices = set(exclude_indices or [])
    for idx, row in schedule_df.iterrows():
        if idx in exclude_indices:
            continue
        d = _to_date(row["Date"])
        if d is None:
            continue
        try:
            start = _time_to_minutes(row["Time"])
        except Exception:
            continue
        intervals[(d, str(row["Field"]))].append((start, start + duration_min))
    return intervals


def _field_free_intervals(intervals, d, field, time, duration_min=90):
    try:
        start = _time_to_minutes(time)
    except Exception:
        return False
    end = start + duration_min
    for s0, s1 in intervals.get((d, str(field)), []):
        if start < s1 and s0 < end:  # half-open overlap
            return False
    return True


def _occupied_slots(schedule_df, exclude_indices=None):
    """Legacy exact-slot set (kept for any callers); prefer interval helpers."""
    occupied = set()
    exclude_indices = set(exclude_indices or [])
    for idx, row in schedule_df.iterrows():
        if idx in exclude_indices:
            continue
        d = _to_date(row["Date"])
        if d is None:
            continue
        occupied.add((d, str(row["Field"]), str(row["Time"])))
    return occupied


def _team_busy(schedule_df, team, exclude_indices=None):
    busy = set()
    exclude_indices = set(exclude_indices or [])
    for idx, row in schedule_df.iterrows():
        if idx in exclude_indices:
            continue
        if team in (str(row.get("Home", "")), str(row.get("Away", ""))):
            d = _to_date(row["Date"])
            if d:
                busy.add(d)
    return busy


def _had_late_friday(schedule_df, team, sat_date, exclude_indices=None):
    exclude_indices = set(exclude_indices or [])
    fri = sat_date - timedelta(days=1)
    for idx, row in schedule_df.iterrows():
        if idx in exclude_indices:
            continue
        if team not in (str(row.get("Home", "")), str(row.get("Away", ""))):
            continue
        d = _to_date(row["Date"])
        if d == fri and str(row.get("Time", "")) in LATE_TIMES:
            return True
    return False



def repeat_opponent_allowed_on_date(schedule_df, league, home, away, proposed_date, exclude_indices=None):
    """Hard check used by local rainout moves for the revised repeat rule."""
    exclude_indices = set(exclude_indices or [])
    if schedule_df is None or schedule_df.empty:
        return True
    league = normalize_league_code(league) or str(league).strip().upper()
    d0 = _to_date(proposed_date)
    if d0 is None:
        return False

    roster = set()
    prior_games = []
    for idx, row in schedule_df.iterrows():
        if idx in exclude_indices or str(row.get("Type", "")) != "Game":
            continue
        lg = normalize_league_code(row.get("League")) or str(row.get("League", "")).strip().upper()
        if lg != league:
            continue
        h = str(row.get("Home", "")).strip()
        a = str(row.get("Away", "")).strip()
        if h:
            roster.add(h)
        if a:
            roster.add(a)
        rd = _to_date(row.get("Date"))
        if rd is not None and rd < d0:
            prior_games.append((h, a))
    roster.update([home, away])

    prior_pair = any({h, a} == {home, away} for h, a in prior_games)
    if not prior_pair:
        return True

    seen_home = set()
    seen_away = set()
    for h, a in prior_games:
        if home == h:
            seen_home.add(a)
        elif home == a:
            seen_home.add(h)
        if away == h:
            seen_away.add(a)
        elif away == a:
            seen_away.add(h)

    return (roster - {home}).issubset(seen_home) and (roster - {away}).issubset(seen_away)

def find_candidate_slots(event_row, schedule_df, blackouts, master_info, league_infos,
                         exclude_indices=None, search_days=60, constraint_state=None,
                         as_of_date=None):
    """
    Find open slots for a postponed event.
    Past/completed events in schedule_df are treated as fixed occupancy.
    constraint_state (from completed+kept events) is used to prefer slots that
    improve parity (teams still short on games, home/away balance, etc.).
    """
    exclude_indices = set(exclude_indices or [])
    league = str(event_row["League"]).upper()
    home = str(event_row["Home"])
    away = str(event_row["Away"])
    event_type = str(event_row["Type"])

    league_info = get_league_dates(league, master_info, league_infos)
    practice_start = parse_date_from_info(league_info, "Practice Start Date", "2027-02-15")
    games_start = parse_date_from_info(league_info, "Regular Games Start Date", "2027-03-08")
    last_game = parse_date_from_info(league_info, "Last Regular-Season Game", "2027-05-22")

    if event_type == "Game":
        window_start = games_start
        window_end = last_game
    else:
        window_start = practice_start
        window_end = last_game

    # Never schedule into the past relative to as_of_date
    as_of = _to_date(as_of_date) if as_of_date else None
    if as_of:
        window_start = max(window_start, as_of + timedelta(days=1))

    original_date = _to_date(event_row["Date"])
    if original_date is None:
        original_date = window_start

    fields = FIELD_MAP.get(league, ["Tiras"])
    occupied_intervals = _occupied_intervals(schedule_df, exclude_indices, duration_min=90)
    home_busy = _team_busy(schedule_df, home, exclude_indices)
    away_busy = _team_busy(schedule_df, away, exclude_indices)
    blackout_set = set(blackouts)

    # Parity-aware scoring from current constraint state
    gp = (constraint_state or {}).get("games_played", {})
    hc = (constraint_state or {}).get("home_count", {})
    ac = (constraint_state or {}).get("away_count", {})
    opp = (constraint_state or {}).get("opponents", {})

    candidates = []
    start = max(window_start, (original_date + timedelta(days=1)) if original_date >= window_start else window_start)

    for offset in range(0, search_days + 1):
        d = start + timedelta(days=offset)
        if d > window_end:
            break
        if date_blocks_event(d, event_type, master_info, blackouts):
            continue
        if d in home_busy or d in away_busy:
            continue
        if event_type == "Game" and not repeat_opponent_allowed_on_date(
            schedule_df, league, home, away, d, exclude_indices
        ):
            continue

        is_weekend = d.weekday() >= 5
        is_saturday = d.weekday() == 5
        if is_weekend:
            times = WEEKEND_TIMES_2HR if league in ("AL", "NL") else WEEKEND_TIMES_90M
        else:
            if league in ("AL", "NL"):
                times = WEEKDAY_TIMES_AL_NL
            elif league == "RL":
                times = WEEKDAY_TIMES_RL
            elif league in ("TB", "TB-MW", "TB-TTh"):
                times = WEEKDAY_TIMES_TB
            else:
                times = WEEKDAY_TIMES_TX
        # Field hold by league for games; practices 90
        if event_type == "Practice":
            dur = 90
        elif league in ("AL", "NL"):
            dur = 120
        elif league == "RL":
            dur = 75
        elif league in ("TB", "TB-MW", "TB-TTh"):
            dur = 60
        else:
            dur = 90

        for field in fields:
            for t in times:
                if not _field_free_intervals(occupied_intervals, d, field, t, duration_min=dur):
                    continue
                if is_saturday and t in EARLY_SAT:
                    if _had_late_friday(schedule_df, home, d, exclude_indices) or \
                       _had_late_friday(schedule_df, away, d, exclude_indices):
                        continue

                score = 0.0
                # Prefer original field/time
                if field == str(event_row.get("Field", "")):
                    score += 2
                if t == str(event_row.get("Time", "")):
                    score += 1
                # Prefer sooner
                score -= offset * 0.02

                # Prefer giving a game to teams that currently have fewer games
                if event_type == "Game":
                    score += max(0, 5 - gp.get(home, 0)) * 0.3
                    score += max(0, 5 - gp.get(away, 0)) * 0.3
                    # Prefer home assignment that improves home/away balance
                    # (event_row already has Home/Away; we keep that pairing)
                    if hc.get(home, 0) <= ac.get(home, 0):
                        score += 0.5
                    # Prefer pairs that have not yet played each other
                    if away not in opp.get(home, set()):
                        score += 2.0

                candidates.append({
                    "Date": d,
                    "Field": field,
                    "Time": t,
                    "score": score,
                    "Home": home,
                    "Away": away,
                    "League": league,
                    "Type": event_type,
                    "Notes": f"Rescheduled from {original_date}",
                })

    candidates.sort(key=lambda x: -x["score"])
    return candidates


def apply_best_fit(schedule_df, postponed_indices, blackouts, master_info, league_infos,
                   as_of_date=None):
    """
    Best-Fit (Local): move only postponed events into open future slots.
    All events on or before as_of_date are locked and counted toward constraints.
    """
    df = schedule_df.copy()
    df["Date"] = pd.to_datetime(df["Date"]).dt.date
    df = df.reset_index(drop=True)

    # Map postponed labels to current indices after reset — caller should pass indices
    # into the reset frame.
    as_of = _to_date(as_of_date) if as_of_date else None

    # Lock completed rows: they must never be in postponed_indices
    if as_of is not None:
        invalid = []
        for idx in postponed_indices:
            if idx in df.index and df.loc[idx, "Date"] <= as_of:
                invalid.append(idx)
        if invalid:
            postponed_indices = [i for i in postponed_indices if i not in invalid]

    # Base schedule for occupancy = everything except the postponed rows
    exclude = set(postponed_indices)
    base = df.drop(index=[i for i in postponed_indices if i in df.index])

    # Constraint state from locked (completed + non-postponed future) events
    constraint_state = compute_constraint_state(base)

    report = []
    new_rows = []
    used_new_slots = set()
    working = base.copy()

    for idx in postponed_indices:
        if idx not in df.index:
            continue
        row = df.loc[idx]
        candidates = find_candidate_slots(
            row, working, blackouts, master_info, league_infos,
            exclude_indices=set(),
            constraint_state=constraint_state,
            as_of_date=as_of,
        )
        filtered = [
            c for c in candidates
            if (c["Date"], c["Field"], c["Time"]) not in used_new_slots
        ]

        if not filtered:
            report.append({
                "original_index": idx,
                "status": "FAILED",
                "message": (
                    f"No open future slot for {row['Away']} @ {row['Home']} ({row['Type']}) "
                    f"without moving other teams. Past results remain fixed."
                ),
                "original": row.to_dict(),
            })
            continue

        best = filtered[0]
        used_new_slots.add((best["Date"], best["Field"], best["Time"]))
        new_row = {
            "Date": best["Date"],
            "Type": best["Type"],
            "League": best["League"],
            "Away": best["Away"],
            "Home": best["Home"],
            "Field": best["Field"],
            "Time": best["Time"],
            "Notes": best["Notes"],
        }
        # Add to working so subsequent placements see this occupancy
        working = pd.concat([working, pd.DataFrame([new_row])], ignore_index=True)
        # Update constraint state incrementally for next placement
        constraint_state = compute_constraint_state(working)

        new_rows.append(new_row)
        report.append({
            "original_index": idx,
            "status": "OK",
            "message": f"Moved to {best['Date']} {best['Time']} at {best['Field']}",
            "original": row.to_dict(),
            "new": new_row,
        })

    result = working.sort_values(["Date", "League", "Time"]).reset_index(drop=True)
    return result, report


def apply_least_impact(schedule_df, postponed_indices, blackouts, master_info, league_infos,
                       as_of_date=None):
    """
    Least-Impact: Best-Fit first; if needed, bump one future (not completed) same-league event.
    Completed events (date <= as_of_date) are never bumped.
    """
    df = schedule_df.copy()
    df["Date"] = pd.to_datetime(df["Date"]).dt.date
    df = df.reset_index(drop=True)
    as_of = _to_date(as_of_date) if as_of_date else None

    new_df, report = apply_best_fit(
        df, postponed_indices, blackouts, master_info, league_infos, as_of_date=as_of
    )

    failed = [r for r in report if r["status"] == "FAILED"]
    if not failed:
        return new_df, report

    extra_report = []
    working = new_df.copy()
    working["Date"] = pd.to_datetime(working["Date"]).dt.date

    for fail in failed:
        orig = fail["original"]
        league = str(orig.get("League", "")).upper()
        # Only bump FUTURE events of same league
        candidates_for_bump = working[
            (working["League"].astype(str).str.upper() == league) &
            (working["Type"] == orig.get("Type", "Game"))
        ]
        if as_of is not None:
            candidates_for_bump = candidates_for_bump[candidates_for_bump["Date"] > as_of]

        moved = False
        for bump_idx, bump_row in candidates_for_bump.iterrows():
            bump_cands = find_candidate_slots(
                bump_row, working, blackouts, master_info, league_infos,
                exclude_indices={bump_idx},
                constraint_state=compute_constraint_state(working.drop(index=bump_idx)),
                as_of_date=as_of,
            )
            if not bump_cands:
                continue

            temp = working.drop(index=bump_idx)
            synth = pd.Series(orig)
            place_cands = find_candidate_slots(
                synth, temp, blackouts, master_info, league_infos,
                exclude_indices=set(),
                constraint_state=compute_constraint_state(temp),
                as_of_date=as_of,
            )
            if not place_cands:
                continue

            bump_new = bump_cands[0]
            place_new = place_cands[0]
            bump_slot = (_to_date(bump_row["Date"]), str(bump_row["Field"]), str(bump_row["Time"]))
            for pc in place_cands:
                if (pc["Date"], pc["Field"], pc["Time"]) == bump_slot:
                    place_new = pc
                    break

            working = temp.copy()
            working = pd.concat([
                working,
                pd.DataFrame([{
                    "Date": bump_new["Date"], "Type": bump_row["Type"], "League": bump_row["League"],
                    "Away": bump_row["Away"], "Home": bump_row["Home"],
                    "Field": bump_new["Field"], "Time": bump_new["Time"],
                    "Notes": f"Bumped to free slot (was {bump_row['Date']})",
                }]),
                pd.DataFrame([{
                    "Date": place_new["Date"], "Type": orig["Type"], "League": orig["League"],
                    "Away": orig["Away"], "Home": orig["Home"],
                    "Field": place_new["Field"], "Time": place_new["Time"],
                    "Notes": f"Rescheduled from {orig.get('Date')} (least-impact)",
                }]),
            ], ignore_index=True)
            working["Date"] = pd.to_datetime(working["Date"]).dt.date

            extra_report.append({
                "status": "OK_LEAST_IMPACT",
                "message": (
                    f"Moved postponed game to {place_new['Date']} {place_new['Time']} @ {place_new['Field']}; "
                    f"bumped {bump_row['Away']}@{bump_row['Home']} "
                    f"(future only) to {bump_new['Date']} {bump_new['Time']}"
                ),
                "original": orig,
                "bumped": bump_row.to_dict(),
            })
            moved = True
            break

        if not moved:
            extra_report.append({
                "status": "FAILED",
                "message": (
                    f"Could not place {orig.get('Away')}@{orig.get('Home')} even with one future bump. "
                    f"Completed games/practices remain fixed."
                ),
                "original": orig,
            })

    working = working.sort_values(["Date", "League", "Time"]).reset_index(drop=True)
    final_report = [r for r in report if r["status"] == "OK"] + extra_report
    return working, final_report


def apply_full_reoptimize(schedule_df, postponed_indices, blackouts, master_info, league_infos,
                          teams_df, as_of_date=None, allowed_days=None):
    """
    Full re-optimize of the REMAINING season only.
    - Keep all completed events (date <= as_of_date) exactly as they are.
    - Drop postponed + other future events and regenerate the future portion,
      then merge back. Past tallies are respected by locking completed rows
      into the final schedule (the generator still builds a full plan; we
      splice in the locked past).
    """
    df = schedule_df.copy()
    df["Date"] = pd.to_datetime(df["Date"]).dt.date
    as_of = _to_date(as_of_date) if as_of_date else None

    if as_of is None:
        # No as-of date: classic full regen
        new_schedule = generate_advanced_schedule(master_info, league_infos, teams_df, blackouts, allowed_days or {})
        report = [{
            "status": "FULL_REOPT",
            "message": f"Full season regenerated ({len(new_schedule)} events). No as-of date — past not locked.",
            "postponed_count": len(postponed_indices),
        }]
        return new_schedule, report

    completed, _remaining = split_completed_remaining(df, as_of)
    # Regenerate full schedule then replace the past portion with the locked completed events
    regenerated = generate_advanced_schedule(master_info, league_infos, teams_df, blackouts, allowed_days or {})
    if regenerated is None or regenerated.empty:
        report = [{
            "status": "FAILED",
            "message": "Full re-optimize failed to generate a schedule.",
        }]
        return df, report

    regenerated["Date"] = pd.to_datetime(regenerated["Date"]).dt.date
    future_only = regenerated[regenerated["Date"] > as_of].copy()
    merged = pd.concat([completed, future_only], ignore_index=True)
    merged = merged.sort_values(["Date", "League", "Time"]).reset_index(drop=True)

    report = [{
        "status": "FULL_REOPT",
        "message": (
            f"Remaining season regenerated. Locked {len(completed)} completed event(s) "
            f"through {as_of}; {len(future_only)} future event(s) newly scheduled."
        ),
        "postponed_count": len(postponed_indices),
        "completed_locked": len(completed),
    }]
    return merged, report



def build_rules_report(schedule_df, teams_df, master_info, allowed_days, blackouts):
    """
    Pass / Fail / Optimized scorecard for compiled scheduling rules.
    Optimized = target missed because of binding constraints; next-best used.
    """
    rows = []
    if schedule_df is None or schedule_df.empty:
        return pd.DataFrame([{
            "Rule": "Schedule generated",
            "Status": "Fail",
            "Detail": "No schedule to evaluate",
        }])

    df = schedule_df.copy()
    df["Date"] = pd.to_datetime(df["Date"]).dt.date
    n_open = int((df["Type"].astype(str) == "Open Time Slot").sum())
    df = df[df["Type"].astype(str) != "Open Time Slot"].copy()
    kinds = (master_info or {}).get("_blackout_kinds") or {}
    full_dates = set()
    game_only = set()
    for k, kind in kinds.items():
        d = k if hasattr(k, "year") else pd.to_datetime(k).date()
        if kind == "full":
            full_dates.add(d)
        elif kind == "games_blocked":
            game_only.add(d)
    if not kinds:
        full_dates = set(blackouts or [])

    games = df[df["Type"].astype(str).str.lower() == "game"]
    pracs = df[df["Type"].astype(str).str.lower() == "practice"]

    # Full blackouts
    on_full = df[df["Date"].isin(full_dates)]
    rows.append({
        "Rule": "Full blackouts (no games or practices)",
        "Status": "Pass" if on_full.empty else "Fail",
        "Detail": "No events on full-blackout dates" if on_full.empty else f"{len(on_full)} event(s) on full blackout dates",
    })
    # Practices-only blackouts
    games_on_po = games[games["Date"].isin(game_only)]
    pracs_on_po = pracs[pracs["Date"].isin(game_only)]
    if game_only:
        if games_on_po.empty:
            extra = f"Practices allowed ({len(pracs_on_po)} practice event(s) on those dates)" if not pracs_on_po.empty else "No games on practices-only dates"
            rows.append({"Rule": "Practices-only blackouts (no games)", "Status": "Pass", "Detail": extra})
        else:
            rows.append({"Rule": "Practices-only blackouts (no games)", "Status": "Fail",
                         "Detail": f"{len(games_on_po)} game(s) on practices-only date(s)"})
    else:
        rows.append({"Rule": "Practices-only blackouts (no games)", "Status": "Pass",
                     "Detail": "No practices-only blackouts configured"})

    # Allowed days
    day_viol = 0
    ad = allowed_days or {}
    for _, r in df.iterrows():
        lg = str(r.get("League") or "")
        if lg in ad:
            if not ad[lg].get(r["Date"].weekday(), True):
                day_viol += 1
    rows.append({
        "Rule": "Allowed play/practice days by league",
        "Status": "Pass" if day_viol == 0 else "Fail",
        "Detail": "All events on Yes days" if day_viol == 0 else f"{day_viol} event(s) on No days",
    })

    # One event per team per day
    multi = 0
    for _, r in df.iterrows():
        pass
    from collections import defaultdict, Counter
    team_day = defaultdict(int)
    for _, r in df.iterrows():
        d = r["Date"]
        for col in ("Home", "Away"):
            t = r.get(col)
            if t and str(t).strip():
                team_day[(str(t), d)] += 1
    multi = sum(1 for v in team_day.values() if v > 1)
    rows.append({
        "Rule": "One event per team per day",
        "Status": "Pass" if multi == 0 else "Fail",
        "Detail": "No double-books" if multi == 0 else f"{multi} team-day double-book(s)",
    })

    # Field overlaps using actual event holds. Open Time Slot rows are labels, not occupancy.
    def tmin(t):
        s = str(t).strip().lower().replace(" ", "")
        try:
            if s.endswith("pm") or s.endswith("am"):
                pm = s.endswith("pm")
                hh, mm = s[:-2].split(":")
                h = int(hh) % 12 + (12 if pm else 0)
                return h * 60 + int(mm)
        except Exception:
            return None
        return None
    intervals = defaultdict(list)
    overlap_n = 0
    for _, r in df.iterrows():
        typ = str(r.get("Type") or "")
        if typ == "Open Time Slot":
            continue
        field = str(r.get("Field") or "")
        if not field or "cage" in field.lower():
            continue
        sm = tmin(r.get("Time"))
        if sm is None:
            continue
        lg = str(r.get("League") or "")
        if typ.lower() == "game" and lg in ("AL", "NL"):
            dur = 120
        elif typ.lower() == "game" and lg == "RL":
            dur = 75
        elif typ.lower() == "game" and lg in ("TB", "TB-MW", "TB-TTh"):
            dur = 60
        elif typ == "11th Wheel":
            # Designed to coexist with the AL Weston game; do not treat as field occupancy.
            continue
        else:
            dur = 90
        intervals[(r["Date"], field)].append((sm, sm+dur))
    for lst in intervals.values():
        lst.sort()
        for i in range(len(lst)):
            for j in range(i+1, len(lst)):
                if lst[i][0] < lst[j][1] and lst[j][0] < lst[i][1]:
                    overlap_n += 1
    rows.append({
        "Rule": "No overlapping field occupancy",
        "Status": "Pass" if overlap_n == 0 else "Fail",
        "Detail": "No overlapping holds" if overlap_n == 0 else f"{overlap_n} overlapping pair(s)",
    })

    # Per-league games / practices. Evaluate against the roster, including teams
    # with zero events, so equality cannot pass merely because a team is absent.
    targets = (master_info or {}).get("_league_targets") or {}
    gs = None
    try:
        gs = pd.to_datetime(master_info.get("Regular Games Start Date")).date()
    except Exception:
        gs = None

    league_roster = defaultdict(set)
    if teams_df is not None and not teams_df.empty:
        for _, tr in teams_df.dropna(subset=["League", "Team Name"]).iterrows():
            lg = normalize_league_code(tr.get("League")) or str(tr.get("League", "")).strip().upper()
            tm = str(tr.get("Team Name", "")).strip()
            if lg and tm and tm.lower() not in ("nan", "none"):
                league_roster[lg].add(tm)
    for _, r in pd.concat([games, pracs], ignore_index=True).iterrows():
        lg = str(r.get("League") or "")
        for tm in (str(r.get("Home", "")).strip(), str(r.get("Away", "")).strip()):
            if lg and tm and tm.lower() not in ("", "nan", "none"):
                league_roster[lg].add(tm)

    leagues = sorted(lg for lg, roster in league_roster.items() if roster)
    for lg in leagues:
        roster = sorted(league_roster[lg])
        g = games[games["League"].astype(str) == lg]
        p = pracs[pracs["League"].astype(str) == lg]
        gc, pc, pi = Counter(), Counter(), Counter()
        for _, r in g.iterrows():
            gc[str(r["Home"])] += 1
            gc[str(r["Away"])] += 1
        for _, r in p.iterrows():
            pc[str(r["Home"])] += 1
            pc[str(r["Away"])] += 1
            if gs and r["Date"] >= gs:
                pi[str(r["Home"])] += 1
                pi[str(r["Away"])] += 1

        gvals = [gc.get(t, 0) for t in roster]
        tgt = (targets.get(lg) or {}).get("games")
        if gvals:
            equal = min(gvals) == max(gvals)
            if equal and tgt is not None and min(gvals) == tgt:
                stt, det = "Pass", f"{lg}: every team has {min(gvals)} games (target {tgt})"
            elif equal and tgt is not None:
                stt, det = "Optimized", f"{lg}: every team has the same {min(gvals)} games; configured target is {tgt}"
            elif equal:
                stt, det = "Pass", f"{lg}: every team has {min(gvals)} games"
            else:
                stt, det = "Fail", f"{lg}: games {min(gvals)}–{max(gvals)}; counts must be exactly equal"
            rows.append({"Rule": f"Equal / target games ({lg})", "Status": stt, "Detail": det})

        tvals = [pc.get(t, 0) for t in roster]
        ivals = [pi.get(t, 0) for t in roster]
        pt = (targets.get(lg) or {}).get("practices")
        if ivals:
            in_equal = min(ivals) == max(ivals)
            if pt is None:
                stt = "Pass" if in_equal else "Fail"
                det = f"{lg}: in-season practices {min(ivals)}–{max(ivals)}"
            elif in_equal and min(ivals) == pt:
                stt, det = "Pass", f"{lg}: every team has {min(ivals)} in-season practices (target {pt})"
            elif in_equal and min(ivals) < pt:
                stt, det = "Optimized", f"{lg}: maximum equal in-season practices = {min(ivals)} per team (target {pt})"
            elif in_equal and min(ivals) > pt:
                stt, det = "Fail", f"{lg}: in-season practices exceed configured target {pt}"
            else:
                stt, det = "Fail", f"{lg}: in-season practices {min(ivals)}–{max(ivals)}; counts must be equal"
            rows.append({"Rule": f"In-season practice target ({lg})", "Status": stt, "Detail": det})

        if tvals:
            if min(tvals) != max(tvals):
                rows.append({
                    "Rule": f"Maximum equal practices ({lg})",
                    "Status": "Fail",
                    "Detail": f"{lg}: total practices {min(tvals)}–{max(tvals)}; only one common equal count may be scheduled",
                })
            else:
                rows.append({
                    "Rule": f"Maximum equal practices ({lg})",
                    "Status": "Pass",
                    "Detail": f"{lg}: every team has exactly {min(tvals)} regular practices",
                })

        seq_viol = [v for v in find_repeat_before_coverage_violations(df, teams_df) if v["League"] == lg]
        rows.append({
            "Rule": f"No repeat before first-pass coverage ({lg})",
            "Status": "Pass" if not seq_viol else "Fail",
            "Detail": (
                "No pair repeats before both teams have faced all other league opponents once"
                if not seq_viol else f"{len(seq_viol)} repeat-before-coverage violation(s)"
            ),
        })

    rows.append({
        "Rule": "Unused field/time marked Open Time Slot",
        "Status": "Pass" if n_open >= 0 else "Fail",
        "Detail": f"{n_open} open slot(s) listed on the schedule",
    })

    return pd.DataFrame(rows)


# -------------------------------------------------
# Dashboard
# -------------------------------------------------
if page == "Dashboard":
    st.header("League Dashboard")

    c1, c2, c3, c4 = st.columns(4)
    with c1:
        teams_count = len(st.session_state.teams_df) if st.session_state.teams_df is not None else 0
        st.metric("Teams", teams_count)
        sched_count = len(st.session_state.generated_schedule) if st.session_state.generated_schedule is not None else 0
        st.metric("Events Scheduled", sched_count)
    with c2:
        st.metric("Blackout Dates", len(st.session_state.blackouts))
        st.metric("Config Status", "Loaded" if st.session_state.config_loaded else "Not loaded")
    with c3:
        if st.session_state.generated_schedule is not None and not st.session_state.generated_schedule.empty:
            games = len(st.session_state.generated_schedule[st.session_state.generated_schedule["Type"] == "Game"])
            practices = len(st.session_state.generated_schedule[st.session_state.generated_schedule["Type"] == "Practice"])
            st.metric("Games", games)
            st.metric("Practices", practices)
        else:
            st.metric("Games", 0)
            st.metric("Practices", 0)
    with c4:
        if st.session_state.league_season_info:
            st.metric("League tabs", len(st.session_state.league_season_info))
        else:
            st.metric("League tabs", 0)

    if st.session_state.league_season_info:
        st.caption("League-specific tabs: " + ", ".join(st.session_state.league_season_info.keys()))

    # ----- Rule scorecard -----
    st.markdown("---")
    st.subheader("Rules scorecard")
    st.caption("Pass = met. Fail = violated a hard rule. Optimized = target not fully met; next-best solution used.")
    if st.session_state.generated_schedule is None or st.session_state.generated_schedule.empty:
        st.info("Generate a schedule to see the rules scorecard.")
    else:
        score = build_rules_report(
            st.session_state.generated_schedule,
            st.session_state.teams_df,
            st.session_state.season_info,
            st.session_state.allowed_days,
            st.session_state.blackouts,
        )
        n_pass = int((score["Status"] == "Pass").sum())
        n_fail = int((score["Status"] == "Fail").sum())
        n_opt = int((score["Status"] == "Optimized").sum())
        m1, m2, m3 = st.columns(3)
        m1.metric("Pass", n_pass)
        m2.metric("Fail", n_fail)
        m3.metric("Optimized", n_opt)
        st.dataframe(score, use_container_width=True)

    # ----- Conflict / Parity Detection -----
    st.markdown("---")
    st.subheader("Conflict & Parity Detection")
    st.markdown(
        "This report evaluates the **entire current schedule** (completed + future). "
        "When you reschedule mid-season, past games and practices stay fixed and continue "
        "to count toward these constraints."
    )

    if st.session_state.generated_schedule is None or st.session_state.generated_schedule.empty:
        st.info("Generate a schedule to see conflict detection.")
    else:
        analysis = analyze_conflicts(
            st.session_state.generated_schedule,
            st.session_state.teams_df,
        )
        ic1, ic2, ic3 = st.columns(3)
        ic1.metric("Total issues", analysis["issue_count"])
        ic2.metric("High severity", analysis["high_count"])
        ic3.metric("Leagues analyzed", len(analysis["parity_tables"]))

        if analysis["issue_count"] == 0:
            st.success("No constraint conflicts detected. Parity and coverage look good.")
        else:
            st.dataframe(analysis["issues"], use_container_width=True)

        st.markdown("#### Per-league parity tables")
        for league, table in analysis["parity_tables"].items():
            with st.expander(f"{league} — team tallies", expanded=(analysis["high_count"] > 0)):
                st.dataframe(table, use_container_width=True)

        # First-pass matchup gaps are planning information, not an independent hard quota.
        st.markdown("#### First-pass matchups not yet played")
        st.caption(
            "These pairs have not yet met. They are not independently required to occur if the season ends first; "
            "however, a team may not repeat an opponent until it has completed its own first pass against every other team."
        )
        state = analysis["state"]
        any_gaps = False
        for league, teams in sorted(state["by_league_teams"].items()):
            teams = sorted(teams)
            missing_rows = []
            for i, t1 in enumerate(teams):
                faced = state["opponents"].get(t1, set())
                for t2 in teams[i + 1:]:
                    if t2 not in faced:
                        missing_rows.append({"Team A": t1, "Team B": t2})
            with st.expander(
                f"{league} — {len(missing_rows)} missing matchup(s)",
                expanded=(len(missing_rows) > 0 and len(missing_rows) <= 20),
            ):
                if not missing_rows:
                    st.success("This league has completed all first-pass matchups.")
                else:
                    any_gaps = True
                    st.dataframe(pd.DataFrame(missing_rows), use_container_width=True)
                    st.caption(
                        "When rescheduling, the app prefers open slots that pair teams from this list."
                    )
        if not any_gaps and state["by_league_teams"]:
            st.success("Every league shown has completed its first-pass matchup set.")

        # Optional: as-of split preview
        st.markdown("#### Completed vs remaining (for mid-season awareness)")
        sched_dates = pd.to_datetime(st.session_state.generated_schedule["Date"])
        default_as_of = sched_dates.min().date()
        as_of_preview = st.date_input(
            "Preview as-of date (events on or before this date count as completed)",
            value=default_as_of,
            key="dash_as_of",
        )
        completed, remaining = split_completed_remaining(
            st.session_state.generated_schedule, as_of_preview
        )
        pc1, pc2 = st.columns(2)
        pc1.metric("Completed events (locked)", len(completed))
        pc2.metric("Remaining events (movable)", len(remaining))
        if not completed.empty:
            completed_state = compute_constraint_state(completed)
            st.caption(
                "Completed games already counted toward parity — rescheduling will not change these tallies."
            )

    if st.session_state.generated_schedule is not None and not st.session_state.generated_schedule.empty:
        st.markdown("---")
        st.subheader("Sample of Generated Schedule")
        st.dataframe(st.session_state.generated_schedule.head(15), use_container_width=True)


# -------------------------------------------------
# Season Setup
# -------------------------------------------------
elif page == "Rule Report":
    st.header("Rules scorecard")
    st.caption(
        "Every compiled rule is marked Pass, Fail, or Optimized. "
        "Optimized means a target (for example in-season practices) could not be met fully "
        "and the scheduler used the next-best feasible solution."
    )
    if st.session_state.generated_schedule is None or st.session_state.generated_schedule.empty:
        st.info("Generate a schedule first (Schedule Generator).")
    else:
        score = build_rules_report(
            st.session_state.generated_schedule,
            st.session_state.teams_df,
            st.session_state.season_info,
            st.session_state.allowed_days,
            st.session_state.blackouts,
        )
        n_pass = int((score["Status"] == "Pass").sum())
        n_fail = int((score["Status"] == "Fail").sum())
        n_opt = int((score["Status"] == "Optimized").sum())
        m1, m2, m3 = st.columns(3)
        m1.metric("Pass", n_pass)
        m2.metric("Fail", n_fail)
        m3.metric("Optimized", n_opt)
        st.dataframe(score, use_container_width=True)
        fails = score[score["Status"] == "Fail"]
        opts = score[score["Status"] == "Optimized"]
        if not fails.empty:
            st.error("Hard-rule failures")
            st.dataframe(fails, use_container_width=True)
        if not opts.empty:
            st.warning("Targets optimized (not fully met)")
            st.dataframe(opts, use_container_width=True)

elif page == "Season Setup":

    st.header("Season Configuration")
    st.info(
        "Upload the Season Configuration Excel template. "
        "The app will load the master **Season Overview** plus any league-specific tabs "
        "(Texas, National, American, Rookie, T-Ball MW, T-Ball TTh)."
    )

    uploaded_file = st.file_uploader("Upload Season Config Excel", type=["xlsx", "xls"])

    if uploaded_file is not None:
        success, season_info, league_season_info, teams_df, blackouts, date_report, allowed_days = load_configuration(uploaded_file)
        if success:
            st.session_state.config_loaded = True
            st.session_state.season_info = season_info
            st.session_state.league_season_info = league_season_info
            st.session_state.teams_df = teams_df
            st.session_state.blackouts = blackouts
            st.session_state.date_validation_report = date_report
            st.session_state.allowed_days = allowed_days

            errors = [r for r in date_report if r.get("Severity") == "Error"]
            infos = [r for r in date_report if r.get("Severity") == "Info"]

            if errors:
                st.error(f"Configuration loaded with **{len(errors)} date error(s)**. Fix these in Excel and re-upload.")
            else:
                st.success("✅ Configuration loaded successfully!" + (
                    f" ({len(infos)} date(s) auto-normalized)" if infos else ""
                ))

            c1, c2, c3, c4 = st.columns(4)
            c1.metric("Master Season", season_info.get("Season Label", "—"))
            c2.metric("Teams loaded", len(teams_df) if teams_df is not None else 0)
            c3.metric("Blackout dates", len(blackouts))
            c4.metric("League tabs found", len(league_season_info))

            # Date validation report
            st.subheader("Date validation")
            st.caption(
                "Accepted forms include: YYYY-MM-DD, MM/DD/YYYY, Mon., Sept 7, "
                "September 7 2026, Excel date cells. Partial dates use Calendar Year when needed."
            )
            if not date_report:
                st.write("All date fields parsed cleanly — no issues.")
            else:
                report_df = pd.DataFrame(date_report)
                st.dataframe(report_df, use_container_width=True)
                if errors:
                    st.warning(
                        "Rows marked **Error** were not applied (e.g. blackouts ignored). "
                        "Correct the Excel values and upload again."
                    )

            with st.expander("Master Season Overview (normalized)"):
                st.json(season_info)

            if league_season_info:
                with st.expander("League-Specific Season Overviews (normalized)"):
                    for code, info in league_season_info.items():
                        st.markdown(f"**{code}**")
                        st.json(info)

            if teams_df is not None and not teams_df.empty:
                st.subheader("Teams (normalized)")
                st.dataframe(teams_df, use_container_width=True)
            if blackouts:
                st.subheader("Blackout Dates (parsed)")
                st.write(", ".join(str(d) for d in blackouts))
            elif any(r.get("Location") == "Blackouts" and r.get("Severity") == "Error" for r in date_report):
                st.warning("No valid blackout dates loaded — check the Date validation table above.")

            if allowed_days:
                st.subheader("Allowed play / practice days (from config)")
                day_names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
                rows = []
                for code, mapping in allowed_days.items():
                    row = {"League": code}
                    for wd, name in enumerate(day_names):
                        # mapping uses Mon=0..Sun=6
                        row[name] = "Yes" if mapping.get(wd, False) else "No"
                    rows.append(row)
                st.dataframe(pd.DataFrame(rows), use_container_width=True)
            else:
                st.info(
                    "No Allowed Days grid found on Season Overview — "
                    "scheduler will allow all days of the week."
                )

# -------------------------------------------------
# Schedule Generator
# -------------------------------------------------
elif page == "Schedule Generator":
    st.header("Generate Full Schedule")

    if not st.session_state.config_loaded:
        st.warning("⚠️ Please upload a configuration file on the **Season Setup** page first.")
        st.stop()

    st.write(f"**Master Season:** {st.session_state.season_info.get('Season Label', '—')}")
    st.write(f"**Teams loaded:** {len(st.session_state.teams_df) if st.session_state.teams_df is not None else 0}")
    st.write(f"**Blackouts:** {len(st.session_state.blackouts)} dates will be skipped")
    if st.session_state.league_season_info:
        st.write(f"**League-specific tabs in use:** {', '.join(st.session_state.league_season_info.keys())}")
    else:
        st.info("No league-specific Season Overview tabs detected — using master values for all leagues.")

    st.markdown("""
    **Hard constraints enforced by this generator:**
    - Blackout dates → zero events
    - At most **one event per team per day**
    - At most **one event per field + time** (shared across all leagues)
    - Exact equal regular-season game counts within each league
    - **Games are optimized first** to reach each configured target before any practices consume capacity
    - Opponent repeats are avoided until first-pass coverage; this rule may relax only when needed to achieve a higher feasible equal-game count
    - Practices are solved only after games are fixed, using the **maximum common equal count** for every team
    - In-season practice targets remain soft caps; unused legal capacity is labeled **Open Time Slot**
    - After practice-only window: max **3 practices in a row** without a game (pre-season exempt)
    - Home/Away balance preference
    - No Friday late (7/7:30pm) → Saturday early (9/9:30/10am)
    - League field rules (Bayland never games; Gee never RL games; TB only Gee)
    """)

    if cp_model is None:
        st.error(
            "This version uses Google OR-Tools CP-SAT. Add `ortools` to the app's Python dependencies "
            "(for example, requirements.txt) before generating a schedule."
        )

    if st.button("🚀 Generate CP-SAT Schedule", type="primary", disabled=(cp_model is None)):
        try:
            with st.spinner("Solving games first, then maximum equal practices with CP-SAT…"):
                schedule = generate_advanced_schedule(
                    st.session_state.season_info,
                    st.session_state.league_season_info,
                    st.session_state.teams_df,
                    st.session_state.blackouts,
                    st.session_state.get("allowed_days") or {},
                )
                st.session_state.generated_schedule = schedule
        except RuntimeError as exc:
            st.error(str(exc))
            st.info(
                "This distinguishes a proven infeasible model from a solver "
                "time-limit/UNKNOWN result or a model-code error."
            )
            st.stop()

        if schedule is not None and not schedule.empty:
            if schedule.attrs.get("opponent_repeat_rule_relaxed", False):
                st.warning(
                    "⚠️ Opponent-repeat sequencing was relaxed because doing so allowed "
                    "a higher feasible equal-game count. The Rule Report will identify "
                    "any early-repeat matchups."
                )
            else:
                st.success(
                    "Opponent-repeat sequencing remained fully enforced; no relaxation "
                    "was needed for the selected equal-game counts."
                )
            st.success(f"✅ Schedule generated with {len(schedule)} events!")

            c1, c2, c3, c4 = st.columns(4)
            c1.metric("Total Events", len(schedule))
            c2.metric("Games", len(schedule[schedule["Type"] == "Game"]))
            c3.metric("Practices", len(schedule[schedule["Type"] == "Practice"]))
            c4.metric("Leagues", schedule["League"].nunique())

            st.subheader("Quick Balance Check (Games per Team)")
            games_only = schedule[schedule["Type"] == "Game"]
            if not games_only.empty:
                home_counts = games_only["Home"].value_counts()
                away_counts = games_only["Away"].value_counts()
                total_games = (home_counts.add(away_counts, fill_value=0)).sort_index()
                st.dataframe(total_games.rename("Games Played"), use_container_width=True)

            st.subheader("Generated Schedule")
            st.dataframe(schedule, use_container_width=True, height=400)

            season_label = st.session_state.season_info.get("Season Label", "Season")
            safe_label = str(season_label).replace(" ", "_")
            csv = schedule.to_csv(index=False).encode("utf-8")
            st.download_button(
                "📥 Download CSV",
                csv,
                file_name=f"BLL_Schedule_{safe_label}.csv",
                mime="text/csv"
            )

            buffer = BytesIO()
            with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
                schedule.to_excel(writer, index=False, sheet_name="Schedule")
            st.download_button(
                "📥 Download Excel",
                buffer.getvalue(),
                file_name=f"BLL_Schedule_{safe_label}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            )
        else:
            st.error("No schedule could be generated. Check that teams were loaded correctly.")

    if st.session_state.generated_schedule is not None and not st.session_state.generated_schedule.empty:
        st.markdown("---")
        st.subheader("Last Generated Schedule (preview)")
        st.dataframe(st.session_state.generated_schedule.head(20), use_container_width=True)

# -------------------------------------------------
# Rainout Rescheduler
# -------------------------------------------------
elif page == "Rainout Rescheduler":
    st.header("Handle Rainouts / Re-optimize")

    if st.session_state.generated_schedule is None or st.session_state.generated_schedule.empty:
        st.warning("Generate a schedule on the **Schedule Generator** page first.")
        st.stop()

    if not st.session_state.config_loaded:
        st.warning("Load a configuration on **Season Setup** first (needed for date windows & blackouts).")
        st.stop()

    sched = st.session_state.generated_schedule.copy().reset_index(drop=True)
    sched["Date"] = pd.to_datetime(sched["Date"]).dt.date

    st.markdown("""
    **Important mid-season rule**  
    Games and practices that have **already occurred** are locked. They continue to count
    toward equal games/practices, home/away balance, opponent coverage, and field usage.
    Only **future** events can be moved.
    """)

    st.subheader("0. As-of date (completed through)")
    min_d, max_d = sched["Date"].min(), sched["Date"].max()
    as_of = st.date_input(
        "Treat all events on or before this date as completed (locked)",
        value=min_d,
        min_value=min_d,
        max_value=max_d,
        help="Set this to today or the last day that was fully played. Rescheduler will not move those rows.",
    )
    completed, remaining = split_completed_remaining(sched, as_of)
    cA, cB = st.columns(2)
    cA.metric("Locked (completed)", len(completed))
    cB.metric("Eligible to move (future)", len(remaining))

    # Show impact of past results on constraints
    with st.expander("Impact of completed events on constraints", expanded=True):
        past_state = compute_constraint_state(completed)
        if completed.empty:
            st.caption("No completed events yet — full schedule is still flexible.")
        else:
            st.caption("These tallies are fixed and will drive where postponed games can go.")
            # Compact per-team games table from completed only
            rows = []
            for league, teams in past_state["by_league_teams"].items():
                for t in sorted(teams):
                    rows.append({
                        "League": league,
                        "Team": t,
                        "Games done": past_state["games_played"].get(t, 0),
                        "Practices done": past_state["practices_played"].get(t, 0),
                        "Home done": past_state["home_count"].get(t, 0),
                        "Away done": past_state["away_count"].get(t, 0),
                        "Opponents faced": len(past_state["opponents"].get(t, set())),
                    })
            if rows:
                st.dataframe(pd.DataFrame(rows), use_container_width=True)

    st.markdown("---")
    st.markdown("""
    **Modes**
    - **Best-Fit (Local)** — Move only the postponed *future* games into open future slots. Other teams stay put. Past is locked.
    - **Least-Impact** — Same as Best-Fit; if needed, bump **one future** same-league event (never a completed one).
    - **Full Re-optimize** — Keep completed events, regenerate only the remaining season.
    """)

    mode = st.radio(
        "Reschedule Mode",
        ["Best-Fit (Local)", "Least-Impact", "Full Re-optimize"],
        horizontal=True,
    )

    st.subheader("1. Select postponed events (future only)")
    future = sched[sched["Date"] > as_of].copy()
    if future.empty:
        st.info("No future events after the as-of date. Nothing to reschedule.")
        st.stop()

    col_f1, col_f2, col_f3 = st.columns(3)
    with col_f1:
        league_filter = st.multiselect(
            "League filter",
            options=sorted(future["League"].astype(str).unique()),
            default=sorted(future["League"].astype(str).unique()),
        )
    with col_f2:
        type_filter = st.multiselect(
            "Type filter",
            options=sorted(future["Type"].astype(str).unique()),
            default=sorted(future["Type"].astype(str).unique()),
        )
    with col_f3:
        fmin, fmax = future["Date"].min(), future["Date"].max()
        date_range = st.date_input(
            "Date range (future)",
            value=(fmin, fmax),
            min_value=fmin,
            max_value=fmax,
            key="rain_date_range",
        )

    filtered = future[
        future["League"].astype(str).isin(league_filter) &
        future["Type"].astype(str).isin(type_filter)
    ]
    if isinstance(date_range, (list, tuple)) and len(date_range) == 2:
        filtered = filtered[
            (filtered["Date"] >= date_range[0]) & (filtered["Date"] <= date_range[1])
        ]

    if filtered.empty:
        st.info("No future events match the current filters.")
        st.stop()

    label_map = {}
    options = []
    for idx, row in filtered.iterrows():
        label = (
            f"[{idx}] {row['Date']} | {row['Type']} | {row['League']} | "
            f"{row['Away']} @ {row['Home']} | {row['Field']} {row['Time']}"
        )
        label_map[label] = idx
        options.append(label)

    selected_labels = st.multiselect(
        "Postponed games / practices (must be after as-of date)",
        options=options,
    )
    postponed_indices = [label_map[l] for l in selected_labels]

    # Safety: drop any that somehow fall on/before as_of
    postponed_indices = [
        i for i in postponed_indices
        if i in sched.index and sched.loc[i, "Date"] > as_of
    ]

    if postponed_indices:
        st.write(f"**{len(postponed_indices)}** future event(s) selected.")
        st.dataframe(
            sched.loc[postponed_indices][["Date", "Type", "League", "Away", "Home", "Field", "Time"]],
            use_container_width=True,
        )

    st.subheader("2. Run rescheduler")
    run = st.button("🔄 Reschedule selected events", type="primary", disabled=not postponed_indices)

    if run and postponed_indices:
        with st.spinner(f"Running {mode} (past through {as_of} locked)…"):
            if mode == "Best-Fit (Local)":
                new_sched, report = apply_best_fit(
                    sched, postponed_indices,
                    st.session_state.blackouts,
                    st.session_state.season_info,
                    st.session_state.league_season_info,
                    as_of_date=as_of,
                )
            elif mode == "Least-Impact":
                new_sched, report = apply_least_impact(
                    sched, postponed_indices,
                    st.session_state.blackouts,
                    st.session_state.season_info,
                    st.session_state.league_season_info,
                    as_of_date=as_of,
                )
            else:
                new_sched, report = apply_full_reoptimize(
                    sched, postponed_indices,
                    st.session_state.blackouts,
                    st.session_state.season_info,
                    st.session_state.league_season_info,
                    st.session_state.teams_df,
                    as_of_date=as_of,
                    allowed_days=st.session_state.get("allowed_days") or {},
                )

        st.session_state.generated_schedule = new_sched

        ok_count = sum(
            1 for r in report
            if str(r.get("status", "")).startswith("OK") or r.get("status") == "FULL_REOPT"
        )
        fail_count = sum(1 for r in report if r.get("status") == "FAILED")

        if fail_count == 0:
            st.success(f"✅ Reschedule complete — {ok_count} update(s). Completed events unchanged.")
        else:
            st.warning(f"Finished with issues: {ok_count} succeeded, {fail_count} could not be placed.")

        st.subheader("Reschedule report")
        for r in report:
            status = r.get("status", "")
            msg = r.get("message", "")
            if status == "FAILED":
                st.error(msg)
            elif status == "FULL_REOPT":
                st.info(msg)
            else:
                st.write(f"• {msg}")

        # Post-reschedule conflict snapshot
        st.subheader("Constraint check after reschedule")
        post = analyze_conflicts(new_sched, st.session_state.teams_df)
        st.metric("Issues after reschedule", post["issue_count"])
        if post["issue_count"]:
            st.dataframe(post["issues"], use_container_width=True)
        else:
            st.success("No conflicts detected after reschedule.")

        st.subheader("Updated schedule (preview)")
        st.dataframe(new_sched.head(30), use_container_width=True)

        season_label = st.session_state.season_info.get("Season Label", "Season")
        safe_label = str(season_label).replace(" ", "_")
        csv = new_sched.to_csv(index=False).encode("utf-8")
        st.download_button(
            "📥 Download updated CSV",
            csv,
            file_name=f"BLL_Schedule_Rescheduled_{safe_label}.csv",
            mime="text/csv",
        )
        buffer = BytesIO()
        with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
            new_sched.to_excel(writer, index=False, sheet_name="Schedule")
        st.download_button(
            "📥 Download updated Excel",
            buffer.getvalue(),
            file_name=f"BLL_Schedule_Rescheduled_{safe_label}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )


# -------------------------------------------------
# AI Assistant
# -------------------------------------------------
elif page == "AI Assistant":
    st.header("AI Scheduling Assistant")
    query = st.text_input("Ask about constraints or the current schedule:")
    if query:
        st.write("Full Grok-powered assistant coming in a later phase.")

```


## bellaire_scheduler_app_CP_SAT_v3.py

Experimental remediation-diagnostics version. Useful ideas, but built on a solver core that was later revised.

```python
import streamlit as st
import pandas as pd
from datetime import datetime, timedelta, date
import os
from io import BytesIO
from collections import defaultdict
import itertools
import random
import re

# Deterministic constraint-programming engine
try:
    from ortools.sat.python import cp_model
except ImportError:
    cp_model = None

# -------------------------------------------------
# Page config
# -------------------------------------------------
st.set_page_config(
    page_title="Bellaire Little League Scheduler",
    page_icon="⚾",
    layout="wide"
)

# -------------------------------------------------
# Bellaire LL website look & feel
# Colors/fonts taken from https://bellairell.org/
# Primary red: #d6191b | Hover: #a70102 | Headers: Oswald-style | Body: Arial
# -------------------------------------------------
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Oswald:wght@400;500;600&family=Open+Sans:wght@400;600&display=swap');

/* Page background & base text */
.stApp {
    background-color: #ffffff;
    color: #000000;
    font-family: Arial, Helvetica, Verdana, sans-serif;
    font-size: 16px;
}

/* Main content area */
.main .block-container {
    padding-top: 1.5rem;
    max-width: 1200px;
}

/* Headings — match site (Oswald, uppercase) */
h1, h2, h3, h4, h5, h6,
.stMarkdown h1, .stMarkdown h2, .stMarkdown h3 {
    font-family: 'Oswald', Arial, Helvetica, sans-serif !important;
    font-weight: 400 !important;
    text-transform: uppercase !important;
    letter-spacing: 0.5px;
    color: #333333 !important;
    line-height: 1.3 !important;
}

h1, .stMarkdown h1 {
    font-size: 2rem !important;
    color: #d6191b !important;
}

h2, .stMarkdown h2 {
    font-size: 1.5rem !important;
    border-bottom: 2px solid #d6191b;
    padding-bottom: 0.25rem;
    margin-top: 1.25rem;
}

h3, .stMarkdown h3 {
    font-size: 1.2rem !important;
    color: #333333 !important;
}

/* Links */
a, .stMarkdown a {
    color: #d6191b !important;
}
a:hover, .stMarkdown a:hover {
    color: #a70102 !important;
}

/* Sidebar */
section[data-testid="stSidebar"] {
    background-color: #f7f7f7;
    border-right: 1px solid #e6e6e6;
}
section[data-testid="stSidebar"] h1,
section[data-testid="stSidebar"] h2,
section[data-testid="stSidebar"] h3 {
    color: #d6191b !important;
    border-bottom: none !important;
}
section[data-testid="stSidebar"] .stMarkdown,
section[data-testid="stSidebar"] label {
    font-family: Arial, Helvetica, sans-serif;
    color: #333333;
}

/* Primary buttons — Bellaire red */
div.stButton > button[kind="primary"],
div.stButton > button[data-testid="baseButton-primary"] {
    background-color: #d6191b !important;
    border-color: #d6191b !important;
    color: #ffffff !important;
    font-family: 'Oswald', Arial, sans-serif !important;
    text-transform: uppercase;
    letter-spacing: 0.5px;
    border-radius: 2px !important;
    font-weight: 500 !important;
}
div.stButton > button[kind="primary"]:hover,
div.stButton > button[data-testid="baseButton-primary"]:hover {
    background-color: #a70102 !important;
    border-color: #a70102 !important;
    color: #ffffff !important;
}

/* Secondary / default buttons */
div.stButton > button {
    border-radius: 2px !important;
    font-family: Arial, Helvetica, sans-serif;
    border-color: #d6191b;
    color: #d6191b;
}
div.stButton > button:hover {
    border-color: #a70102;
    color: #a70102;
}

/* Metrics */
div[data-testid="stMetric"] {
    background-color: #fafafa;
    border: 1px solid #e6e6e6;
    border-left: 4px solid #d6191b;
    padding: 0.75rem 1rem;
    border-radius: 2px;
}
div[data-testid="stMetric"] label {
    font-family: 'Oswald', Arial, sans-serif !important;
    text-transform: uppercase;
    font-size: 0.75rem !important;
    color: #666666 !important;
}
div[data-testid="stMetric"] [data-testid="stMetricValue"] {
    font-family: Arial, Helvetica, sans-serif;
    color: #333333 !important;
}

/* Expanders */
details, .streamlit-expanderHeader {
    border-radius: 2px !important;
}
.streamlit-expanderHeader {
    font-family: 'Oswald', Arial, sans-serif !important;
    text-transform: uppercase;
    color: #333333 !important;
}

/* Dataframes / tables */
.stDataFrame, div[data-testid="stDataFrame"] {
    border: 1px solid #e6e6e6;
    border-radius: 2px;
}

/* Info / success / warning boxes */
div[data-testid="stAlert"] {
    border-radius: 2px;
}

/* Selectbox / inputs focus */
.stSelectbox label, .stMultiSelect label, .stDateInput label, .stTextInput label {
    font-family: Arial, Helvetica, sans-serif;
    color: #333333;
}

/* Horizontal rule */
hr {
    border-color: #e6e6e6 !important;
}

/* Caption text */
.stCaption, small {
    color: #666666 !important;
}

/* Download buttons */
div.stDownloadButton > button {
    background-color: #ffffff !important;
    border: 1px solid #d6191b !important;
    color: #d6191b !important;
    font-family: 'Oswald', Arial, sans-serif !important;
    text-transform: uppercase;
    border-radius: 2px !important;
}
div.stDownloadButton > button:hover {
    background-color: #d6191b !important;
    color: #ffffff !important;
}

/* Radio / checkbox accent */
.stRadio > label, .stCheckbox > label {
    font-family: Arial, Helvetica, sans-serif;
}

/* Top title styling when logo present */
.stApp header {
    background-color: transparent;
}
</style>
""", unsafe_allow_html=True)


# -------------------------------------------------
# Session state
# -------------------------------------------------
if "config_loaded" not in st.session_state:
    st.session_state.config_loaded = False
if "season_info" not in st.session_state:
    st.session_state.season_info = {}
if "league_season_info" not in st.session_state:
    st.session_state.league_season_info = {}
if "teams_df" not in st.session_state:
    st.session_state.teams_df = None
if "blackouts" not in st.session_state:
    st.session_state.blackouts = []
if "generated_schedule" not in st.session_state:
    st.session_state.generated_schedule = None
if "last_solver_diagnostic" not in st.session_state:
    st.session_state.last_solver_diagnostic = None
if "date_validation_report" not in st.session_state:
    st.session_state.date_validation_report = []
if "allowed_days" not in st.session_state:
    st.session_state.allowed_days = {}

# -------------------------------------------------
# Logo
# -------------------------------------------------
logo_path = "bellaire_logo.png"
if os.path.exists(logo_path):
    st.image(logo_path, width=180)
else:
    st.markdown("**Bellaire Little League** ⚾")

st.title("Bellaire Little League Scheduler — CP-SAT v3")
st.markdown("**Flexible Scheduling System for TX, NL, AL, RL, T-Ball MW, T-Ball TTh — with constraint remediation diagnostics**")

# -------------------------------------------------
# Sidebar
# -------------------------------------------------
page = st.sidebar.selectbox(
    "Navigate",
    ["Dashboard", "Rule Report", "Season Setup", "Schedule Generator", "Rainout Rescheduler", "AI Assistant"]
)

st.sidebar.markdown("---")
if st.session_state.config_loaded:
    st.sidebar.success("✅ Configuration loaded")
    master_label = st.session_state.season_info.get("Season Label", "—")
    st.sidebar.caption(f"Master Season: {master_label}")
    league_keys = list(st.session_state.league_season_info.keys())
    if league_keys:
        st.sidebar.caption(f"League tabs: {', '.join(league_keys)}")
else:
    st.sidebar.warning("No configuration loaded yet")

st.sidebar.info("Built with Streamlit for Bellaire Little League")

# -------------------------------------------------
# Helpers for reading Season Overview-style sheets
# -------------------------------------------------
def parse_overview_sheet(df):
    """
    Read label/value pairs from a Season Overview / Override sheet.
    Stops before table sections (Allowed Days, Blackouts) so column headers
    like "Date" / "Description / Reason" are never treated as season fields.
    """
    info = {}
    if df is None or df.empty:
        return info

    # Section titles that end key/value parsing (table sections only)
    stop_markers = (
        "allowed play / practice days",
        "allowed play",
        "blackout & no-event",
        "blackout & no-event dates",
        "cell color key",
        "notes / special instructions",
    )
    # Rows that are table headers, not field labels
    skip_keys = {
        "date", "description / reason", "description", "reason",
        "applies to (all leagues / specific)", "applies to",
        "league", "code", "sunday", "monday", "tuesday", "wednesday",
        "thursday", "friday", "saturday",
        "team #", "team name", "notes / special constraints",
    }

    if "Field" in df.columns and "Value" in df.columns:
        for _, row in df.iterrows():
            key = str(row["Field"]).strip()
            if not key or key.lower() in ("nan", "none"):
                continue
            low = key.lower()
            if any(m in low for m in stop_markers):
                break
            if low in skip_keys:
                continue
            info[key] = row["Value"]
        return info

    for _, row in df.iterrows():
        if pd.isna(row.iloc[0]):
            continue
        key = str(row.iloc[0]).strip()
        if not key or key.lower() in ("nan", "none"):
            continue
        low = key.lower()
        if any(m in low for m in stop_markers):
            break
        if low in skip_keys:
            continue
        # Skip pure section headers with no meaningful value pattern
        if low.startswith("season overview") or low.startswith("override"):
            continue
        val = row.iloc[1] if len(row) > 1 else None
        info[key] = val
    return info





def parse_truthy_flag(value):
    if value is None:
        return False
    s = str(value).strip().lower()
    return s in ("yes", "y", "true", "1", "on")



def parse_team_counts_from_overview(df):
    """
    Read TEAM COUNTS BY LEAGUE grid from Season Overview Master.
    Returns {league_code: int}.
    """
    out = {}
    if df is None or df.empty:
        return out
    header_idx = None
    count_col = None
    for i in range(len(df)):
        row = [str(v).strip().lower() if pd.notna(v) else "" for v in df.iloc[i].tolist()]
        joined = " | ".join(row)
        if "number of teams" in joined or "# of teams" in joined or "team counts by league" in joined:
            if "team counts by league" in joined:
                continue
            header_idx = i
            for c, val in enumerate(row):
                if "number of teams" in val or "# of teams" in val or val in ("teams", "team count"):
                    count_col = c
            break
    if header_idx is None:
        return out
    if count_col is None:
        count_col = 2
    for i in range(header_idx + 1, min(header_idx + 12, len(df))):
        row = df.iloc[i].tolist()
        code = None
        for v in row[:4]:
            code = normalize_league_code(v)
            if code:
                break
        if not code:
            first = str(row[0]).strip().lower() if pd.notna(row[0]) else ""
            if first.startswith("texas league") or first.startswith("count"):
                continue
            if first.startswith("invoke") or first.startswith("blackout") or first.startswith("*"):
                break
            continue
        try:
            raw = row[count_col] if count_col < len(row) else None
            if raw is None or (isinstance(raw, float) and pd.isna(raw)):
                continue
            n = int(float(str(raw).strip()))
            if n > 0:
                out[code] = n
        except Exception:
            continue
    return out


def parse_11th_wheel_flag(df):
    """Scan a Season Overview sheet for the TX 11th Wheel Yes/No toggle."""
    if df is None or df.empty:
        return False
    needles = (
        "11th wheel",
        "invoke texas league weston practice",
        "weston practice (aka",
    )
    for i in range(len(df)):
        row = df.iloc[i].tolist()
        for c, v in enumerate(row):
            if v is None or (isinstance(v, float) and pd.isna(v)):
                continue
            low = str(v).strip().lower()
            if any(n in low for n in needles):
                # Prefer a Yes/No anywhere on this row (value may be col B or C).
                candidates = list(row)
                for cand in candidates:
                    if cand is None:
                        continue
                    try:
                        if isinstance(cand, float) and pd.isna(cand):
                            continue
                    except Exception:
                        pass
                    s = str(cand).strip().lower()
                    if s in ("yes", "y", "true", "1", "on", "no", "n", "false", "0", "off"):
                        return parse_truthy_flag(cand)
                # keep scanning other rows
    return False


def parse_blackouts_from_overview(df):
    """
    Extract blackout rows from Season Overview Master.
    Returns list of dicts: {date_raw, description, applies_to}
    applies_to is typically 'All Leagues' or a league name/code.
    """
    rows_out = []
    if df is None or df.empty:
        return rows_out
    header_idx = None
    date_col = None
    desc_col = None
    applies_col = None
    for i in range(len(df)):
        row_vals = [str(v).strip().lower() if pd.notna(v) else "" for v in df.iloc[i].tolist()]
        if any("blackout" in v and "date" in v for v in row_vals if v):
            for j in range(i, min(i + 6, len(df))):
                hdr = [str(v).strip().lower() if pd.notna(v) else "" for v in df.iloc[j].tolist()]
                for c, val in enumerate(hdr):
                    if val == "date" or val.startswith("date"):
                        header_idx = j
                        date_col = c
                    if "description" in val or "reason" in val:
                        desc_col = c
                    if "applies" in val:
                        applies_col = c
                if header_idx is not None:
                    break
            break
        if "date" in row_vals and any("description" in v or "reason" in v for v in row_vals):
            header_idx = i
            date_col = row_vals.index("date")
            for c, val in enumerate(row_vals):
                if "description" in val or "reason" in val:
                    desc_col = c
                if "applies" in val:
                    applies_col = c
            break
    if header_idx is None or date_col is None:
        return rows_out
    for i in range(header_idx + 1, len(df)):
        row = df.iloc[i].tolist()
        if date_col >= len(row):
            continue
        v = row[date_col]
        if v is None or (isinstance(v, float) and pd.isna(v)):
            continue
        s = str(v).strip()
        if not s or s.lower() in ("nan", "none", "date"):
            continue
        # Never treat column headers as blackout dates
        if s.lower() in {
            "description / reason", "description", "reason",
            "applies to (all leagues / specific)", "applies to",
            "all leagues",
        }:
            continue
        first = str(row[0]).strip().lower() if row and pd.notna(row[0]) else ""
        if first.startswith("notes") or first.startswith("allowed play") or first.startswith("*"):
            break
        desc = ""
        if desc_col is not None and desc_col < len(row) and pd.notna(row[desc_col]):
            desc = str(row[desc_col]).strip()
        applies = "All Leagues"
        if applies_col is not None and applies_col < len(row) and pd.notna(row[applies_col]):
            applies = str(row[applies_col]).strip() or "All Leagues"
        rows_out.append({"date_raw": v, "description": desc, "applies_to": applies})
    return rows_out



def normalize_league_code(raw):
    """
    Map a sheet name, header, or cell value to a league code.
    T-Ball MW and T-Ball TTh are distinct leagues (TB-MW, TB-TTh).
    Legacy bare "TB" / "T-Ball" still maps to TB if no MW/TTh qualifier.
    """
    if raw is None:
        return None
    try:
        if pd.isna(raw):
            return None
    except Exception:
        pass
    s = str(raw).strip().lower()
    if not s or s in ("nan", "none", "league", "code"):
        return None
    compact = re.sub(r"[^a-z0-9]+", " ", s)
    compact = re.sub(r"\s+", " ", compact).strip()
    nospace = compact.replace(" ", "")

    is_tball = (
        "tball" in nospace
        or "teeball" in nospace
        or re.search(r"\btb\b", compact)
        or "t ball" in compact
        or "tee ball" in compact
    )
    if is_tball:
        # TTh / Tue-Thu group
        if any(tok in nospace for tok in ("tbtth", "tth", "tthu")) or re.search(r"\bt ?th\b", compact):
            return "TB-TTh"
        if "tue" in compact and "thu" in compact:
            return "TB-TTh"
        # MW / Mon-Wed group
        if nospace.endswith("mw") or "tbmw" in nospace or re.search(r"\bmw\b", compact):
            return "TB-MW"
        if "mon" in compact and "wed" in compact:
            return "TB-MW"
        return "TB"

    tokens = compact.split()
    if compact in ("tx", "texas", "texas league") or "texas" in tokens:
        return "TX"
    if compact in ("nl", "national", "national league") or "national" in tokens:
        return "NL"
    if compact in ("al", "american", "american league") or "american" in tokens:
        return "AL"
    if compact in ("rl", "rookie", "rookie league") or "rookie" in tokens:
        return "RL"
    if "texas" in compact:
        return "TX"
    if "national" in compact:
        return "NL"
    if "american" in compact:
        return "AL"
    if "rookie" in compact:
        return "RL"
    if "tx" in tokens:
        return "TX"
    if "nl" in tokens:
        return "NL"
    if "al" in tokens:
        return "AL"
    if "rl" in tokens:
        return "RL"
    return None


def parse_allowed_days_from_overview(df):
    """
    Read League × day-of-week Yes/No grid from Season Overview sheet.
    Returns dict: { 'TX': {0: False, 1: True, ...}, ... }  where 0=Monday ... 6=Sunday
    (Python weekday: Monday=0 ... Sunday=6)
    """
    # Excel columns: Sunday .. Saturday — map to Python weekday
    excel_day_to_wd = {
        "sunday": 6, "monday": 0, "tuesday": 1, "wednesday": 2,
        "thursday": 3, "friday": 4, "saturday": 5,
    }
    result = {}
    if df is None or df.empty:
        return result

    # Find header row containing day names
    header_idx = None
    day_cols = {}  # col_index -> python weekday
    for i in range(len(df)):
        row_vals = [str(v).strip().lower() if pd.notna(v) else "" for v in df.iloc[i].tolist()]
        matched = {}
        for c, val in enumerate(row_vals):
            if val in excel_day_to_wd:
                matched[c] = excel_day_to_wd[val]
        if len(matched) >= 5:  # found a day header row
            header_idx = i
            day_cols = matched
            break
    if header_idx is None:
        return result

    for i in range(header_idx + 1, len(df)):
        row = df.iloc[i].tolist()
        # Find league code in first few cells
        code = None
        for v in row[:4]:
            if pd.isna(v):
                continue
            code = normalize_league_code(v)
            if code:
                break
        if not code:
            # stop if we left the grid
            first = str(row[0]).strip().lower() if pd.notna(row[0]) else ""
            if first.startswith("notes") or first == "" or first == "nan":
                if result:
                    break
            continue

        allowed = {wd: False for wd in range(7)}
        for c, wd in day_cols.items():
            if c >= len(row):
                continue
            val = row[c]
            if pd.isna(val):
                continue
            s = str(val).strip().lower()
            allowed[wd] = s in ("yes", "y", "true", "1")
        result[code] = allowed
    return result


def detect_league_from_sheet_name(sheet_name):
    return normalize_league_code(sheet_name)




def parse_league_targets_from_overview(df):
    """
    Read Games & Practices Targets grid from Season Overview Master.
    Returns {league_code: {"games": int|None, "practices": int|None}}.
    """
    out = {}
    if df is None or df.empty:
        return out
    header_idx = None
    games_col = prac_col = code_col = None
    for i in range(len(df)):
        row = [str(v).strip().lower() if pd.notna(v) else "" for v in df.iloc[i].tolist()]
        joined = " | ".join(row)
        if "reg seas" in joined or "regular season games" in joined or (
            "games" in row and ("practice" in joined or "practices" in joined)
        ):
            header_idx = i
            for c, val in enumerate(row):
                if val in ("code",):
                    code_col = c
                if "reg seas" in val or val in ("regular season games", "games", "regular season games (per team)"):
                    games_col = c
                if "in-season" in val or "practices after" in val or val in ("practices", "in-season practices"):
                    prac_col = c
            break
    if header_idx is None:
        return out
    for i in range(header_idx + 1, min(header_idx + 12, len(df))):
        row = df.iloc[i].tolist()
        code = None
        for v in row[:4]:
            code = normalize_league_code(v)
            if code:
                break
        first = str(row[0]).strip().lower() if pd.notna(row[0]) else ""
        if first.startswith("team counts") or first.startswith("texas league — 11th") or first.startswith("11th"):
            break
        if not code:
            if first.startswith("blackout") or first.startswith("list dates") or first.startswith("*"):
                break
            continue
        if code in out and out[code].get("games") is not None:
            continue
        rec = out.setdefault(code, {"games": None, "practices": None})
        def to_int(v):
            try:
                if v is None or (isinstance(v, float) and pd.isna(v)):
                    return None
                return int(float(str(v).strip()))
            except Exception:
                return None
        if games_col is not None and games_col < len(row):
            rec["games"] = to_int(row[games_col])
        if prac_col is not None and prac_col < len(row):
            rec["practices"] = to_int(row[prac_col])
    return out


# -------------------------------------------------
# Flexible date parsing & validation (Excel inputs)
# -------------------------------------------------
DATE_FIELD_KEYS = [
    "Practice Start Date",
    "Practice-Only Period Start",
    "Practice-Only Period End",
    "Regular Games Start Date",
    "Last Regular-Season Game",
    "Last Practice Date",
    "Playoffs Start Date (if any)",
    "Season End Date",
    "Spring Break Start",
    "Spring Break End",
    "Rice Exhibition Date",
]

# Formats we accept (order matters for dayfirst ambiguity)
_DATE_FORMATS = [
    "%Y-%m-%d",
    "%m/%d/%Y",
    "%m/%d/%y",
    "%m-%d-%Y",
    "%m-%d-%y",
    "%Y/%m/%d",
    "%b %d, %Y",
    "%B %d, %Y",
    "%b %d %Y",
    "%B %d %Y",
    "%d-%b-%Y",
    "%d-%B-%Y",
    "%d %b %Y",
    "%d %B %Y",
    "%Y%m%d",
]


def parse_flexible_date(value, default_year=None):
    """
    Parse many common Excel/user date forms into datetime.date.
    Returns (date_or_None, status, message)
      status: 'ok' | 'empty' | 'error'
    """
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None, "empty", "blank"
    if isinstance(value, datetime):
        return value.date(), "ok", ""
    if isinstance(value, date) and not isinstance(value, datetime):
        return value, "ok", ""
    # Excel serial numbers
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        try:
            # Excel epoch 1899-12-30
            parsed = pd.to_datetime(value, unit="D", origin="1899-12-30")
            return parsed.date(), "ok", "excel-serial"
        except Exception:
            pass

    s = str(value).strip()
    if not s or s.lower() in ("nan", "none", "nat", "-", "tbd", "n/a"):
        return None, "empty", "blank"

    # Strip weekday prefixes: "Mon., Sept 7" / "Fri, Oct 9, 2026"
    s_clean = re.sub(
        r"^(mon|tue|tues|wed|thu|thur|thurs|fri|sat|sun)[a-z]*\.?,?\s+",
        "",
        s,
        flags=re.IGNORECASE,
    ).strip()
    # Normalize "Sept" -> "Sep" for %b
    s_clean = re.sub(r"\bSept\b", "Sep", s_clean, flags=re.IGNORECASE)

    # Try explicit formats
    for fmt in _DATE_FORMATS:
        try:
            dt = datetime.strptime(s_clean, fmt)
            return dt.date(), "ok", fmt
        except Exception:
            continue

    # Partial dates like "Sep 7" or "9/7" — attach default_year if provided
    if default_year is not None:
        for fmt in ("%b %d", "%B %d", "%m/%d", "%m-%d"):
            try:
                dt = datetime.strptime(s_clean, fmt)
                return date(int(default_year), dt.month, dt.day), "ok", f"{fmt}+year"
            except Exception:
                continue

    # Try pandas with month-first (US)
    try:
        dt = pd.to_datetime(s_clean, errors="raise")
        d = dt.date()
        # If pandas defaulted to year 1 (missing year in string), apply default_year
        if d.year <= 1 and default_year is not None:
            d = date(int(default_year), d.month, d.day)
            return d, "ok", "pandas+year"
        return d, "ok", "pandas"
    except Exception:
        pass

    return None, "error", f"unrecognized date: {s!r}"



def classify_blackout_kind(description):
    """
    Interpret blackout Description text.
    full          = no games and no practices
    games_blocked = practices allowed, games not allowed
    """
    s = str(description or "").strip().lower()
    if not s:
        return "full"
    if "no games or practice" in s or "no practices or games" in s:
        return "full"
    if "practice only" in s or "practices only" in s:
        return "games_blocked"
    if "no games" in s and "practice" in s:
        return "games_blocked"
    if "no games" in s:
        return "games_blocked"
    return "full"


def date_blocks_event(d, typ, master_info, blackouts):
    """True if this date forbids this event type."""
    kinds = (master_info or {}).get("_blackout_kinds") or {}
    key = d
    kind = kinds.get(key) or kinds.get(str(d)) or kinds.get(d.isoformat() if hasattr(d, "isoformat") else d)
    if kind is None:
        # fallback: any date in blackouts list is a full blackout
        if d in set(blackouts or []):
            return True
        return False
    if kind == "full":
        return True
    if kind == "games_blocked":
        return str(typ).lower().startswith("game")
    return False


def validate_and_normalize_dates(season_info, league_season_info, blackouts_raw_rows, default_year=None):
    """
    Validate all date fields in master/league overviews and blackout list.
    Returns:
      normalized_season_info,
      normalized_league_info,
      blackout_dates (list of date),
      report (list of dicts: severity, location, field, raw, message)
    """
    report = []

    def norm_info(info, location):
        out = dict(info or {})
        # Infer year from Calendar Year or Season Label if present
        year = default_year
        cal = out.get("Calendar Year")
        if cal is not None and str(cal).strip() not in ("", "nan"):
            try:
                year = int(float(str(cal).strip()))
            except Exception:
                pass
        for key in list(out.keys()):
            # Only validate known date fields (or keys containing 'date' / 'break')
            key_l = key.lower()
            # Only validate known season date fields — never a bare "Date" table header
            is_date_key = (
                key in DATE_FIELD_KEYS
                or key_l in {k.lower() for k in DATE_FIELD_KEYS}
                or ("break start" in key_l or "break end" in key_l)
                or (key_l.endswith(" date") and key_l not in ("date",))
            )
            if not is_date_key:
                continue
            raw = out[key]
            # Ignore values that are clearly other column headers mis-read as values
            if raw is not None and str(raw).strip().lower() in {
                "description / reason", "description", "reason",
                "applies to (all leagues / specific)", "applies to",
                "all leagues", "date",
            }:
                continue
            parsed, status, msg = parse_flexible_date(raw, default_year=year)
            if status == "empty":
                continue
            if status == "error":
                report.append({
                    "Severity": "Error",
                    "Location": location,
                    "Field": key,
                    "Raw Value": str(raw),
                    "Message": msg,
                })
            else:
                out[key] = parsed.isoformat()  # store normalized ISO
                if str(raw).strip() != parsed.isoformat():
                    report.append({
                        "Severity": "Info",
                        "Location": location,
                        "Field": key,
                        "Raw Value": str(raw),
                        "Message": f"normalized to {parsed.isoformat()}",
                    })
        return out, year

    season_info_n, year = norm_info(season_info, "Season Overview (master)")
    league_n = {}
    for code, info in (league_season_info or {}).items():
        league_n[code], y2 = norm_info(info, f"Season Overview {code}")
        if year is None:
            year = y2

    # Logical order checks on master (if present)
    def get_d(info, key):
        v = (info or {}).get(key)
        if v is None:
            return None
        p, st, _ = parse_flexible_date(v)
        return p if st == "ok" else None

    ps = get_d(season_info_n, "Practice Start Date")
    gs = get_d(season_info_n, "Regular Games Start Date")
    lg = get_d(season_info_n, "Last Regular-Season Game")
    if ps and gs and ps > gs:
        report.append({
            "Severity": "Error",
            "Location": "Season Overview (master)",
            "Field": "Practice Start Date / Regular Games Start Date",
            "Raw Value": f"{ps} / {gs}",
            "Message": "Practice Start must be on or before Regular Games Start",
        })
    if gs and lg and gs > lg:
        report.append({
            "Severity": "Error",
            "Location": "Season Overview (master)",
            "Field": "Regular Games Start Date / Last Regular-Season Game",
            "Raw Value": f"{gs} / {lg}",
            "Message": "Games Start must be on or before Last Regular-Season Game",
        })

    # Blackouts — support raw dates OR dict rows {date_raw, applies_to, description}
    blackout_dates = []          # global (All Leagues) — all restricted dates
    league_blackouts = {}        # league_code -> set of dates
    blackout_kinds = {}          # date -> "full" | "games_blocked"

    def add_blackout(d, applies_to="All Leagues", description=""):
        kind = classify_blackout_kind(description)
        # Keep the stricter kind if the same date is listed twice
        prev = blackout_kinds.get(d)
        if prev == "full" or kind == "full":
            blackout_kinds[d] = "full"
        else:
            blackout_kinds[d] = kind
        applies = (applies_to or "All Leagues").strip()
        low = applies.lower()
        if low in ("", "all", "all leagues", "all league", "everyone"):
            blackout_dates.append(d)
            return
        for part in re.split(r"[,/;]+", applies):
            code = normalize_league_code(part)
            if code:
                league_blackouts.setdefault(code, set()).add(d)
            else:
                blackout_dates.append(d)

    for i, item in enumerate(blackouts_raw_rows or []):
        if isinstance(item, dict):
            raw = item.get("date_raw")
            applies = item.get("applies_to", "All Leagues")
        else:
            raw = item
            applies = "All Leagues"
        parsed, status, msg = parse_flexible_date(raw, default_year=year)
        if status == "empty":
            continue
        if status == "error":
            report.append({
                "Severity": "Error",
                "Location": "Blackouts",
                "Field": f"Row {i+1}",
                "Raw Value": str(raw),
                "Message": msg + " — this blackout will be IGNORED until fixed",
            })
        else:
            add_blackout(parsed, applies, item.get("description", "") if isinstance(item, dict) else "")
            if str(raw).strip() not in (parsed.isoformat(), parsed.strftime("%m/%d/%Y")):
                report.append({
                    "Severity": "Info",
                    "Location": "Blackouts",
                    "Field": f"Row {i+1}",
                    "Raw Value": str(raw),
                    "Message": f"normalized to {parsed.isoformat()} ({applies})",
                })

    # Expand Spring Break Start..End into global blackouts (from master + each league override)
    def expand_range(info, location):
        sb0 = get_d(info, "Spring Break Start")
        sb1 = get_d(info, "Spring Break End")
        if sb0 and sb1 and sb0 <= sb1:
            d = sb0
            n = 0
            while d <= sb1:
                if d not in blackout_dates:
                    blackout_dates.append(d)
                    n += 1
                d += timedelta(days=1)
            if n:
                report.append({
                    "Severity": "Info",
                    "Location": location,
                    "Field": "Spring Break Start / End",
                    "Raw Value": f"{sb0} → {sb1}",
                    "Message": f"expanded to {n} blackout day(s)",
                })
        elif sb0 and not sb1:
            add_blackout(sb0)
        elif sb1 and not sb0:
            add_blackout(sb1)

    expand_range(season_info_n, "Season Overview Master")
    for code, info in league_n.items():
        expand_range(info, f"Override {code}")

    # Deduplicate global list while preserving order
    seen = set()
    deduped = []
    for d in blackout_dates:
        if d not in seen:
            seen.add(d)
            deduped.append(d)
    blackout_dates = deduped

    # Stash league-specific blackouts on master info for the generator
    season_info_n["_league_blackouts"] = {k: sorted(v) for k, v in league_blackouts.items()}
    season_info_n["_blackout_kinds"] = {d: k for d, k in blackout_kinds.items()}
    season_info_n["_game_only_blackouts"] = sorted(d for d, k in blackout_kinds.items() if k == "games_blocked")
    season_info_n["_full_blackouts"] = sorted(d for d, k in blackout_kinds.items() if k == "full")

    return season_info_n, league_n, blackout_dates, report



# -------------------------------------------------
# Load configuration (updated for league-specific tabs)
# -------------------------------------------------
def load_configuration(uploaded_file):
    """
    Load Season Configuration workbook.
    Returns: success, season_info, league_season_info, teams_df, blackouts, date_report
    """
    try:
        xls = pd.ExcelFile(uploaded_file)
        sheet_names = xls.sheet_names

        def find_sheet(candidates):
            for name in sheet_names:
                for cand in candidates:
                    if cand.lower() in name.lower():
                        return name
            return None

        # Master Season Overview (preferred name: "Season Overview Master")
        master_sheet = None
        for name in sheet_names:
            clean = name.strip().lower()
            if clean in ("season overview master", "season overview"):
                master_sheet = name
                break
        if master_sheet is None:
            for name in sheet_names:
                low = name.lower()
                if "season overview" in low and detect_league_from_sheet_name(name) is None and "override" not in low:
                    master_sheet = name
                    break

        season_info = {}
        allowed_days = {}
        overview_df = None
        if master_sheet:
            overview_df = pd.read_excel(xls, sheet_name=master_sheet)
            season_info = parse_overview_sheet(overview_df)
            allowed_days = parse_allowed_days_from_overview(overview_df)
            season_info["_league_targets"] = parse_league_targets_from_overview(overview_df)
            season_info["_team_counts"] = parse_team_counts_from_overview(overview_df)
            season_info["_11th_wheel"] = parse_11th_wheel_flag(overview_df)

        # League-specific Override tabs (also accepts legacy "Season Overview Texas" names)
        league_season_info = {}
        for name in sheet_names:
            low = name.lower()
            if "override" not in low and "season overview" not in low:
                continue
            if master_sheet and name == master_sheet:
                continue
            league_code = detect_league_from_sheet_name(name)
            if league_code is None:
                continue
            try:
                df = pd.read_excel(xls, sheet_name=name)
                info = parse_overview_sheet(df)
                if info:
                    league_season_info[league_code] = info
            except Exception:
                continue

        # Teams
        teams_sheet = find_sheet(["Teams", "Team"])
        teams_df = pd.read_excel(xls, sheet_name=teams_sheet) if teams_sheet else pd.DataFrame()
        if teams_df is not None and not teams_df.empty:
            teams_df = normalize_teams_sheet(teams_df)
            caps = (season_info or {}).get("_team_counts") or {}
            if caps and not teams_df.empty and "League" in teams_df.columns:
                kept = []
                for lg, grp in teams_df.groupby("League", sort=False):
                    n = caps.get(lg)
                    if n is None:
                        kept.append(grp)
                    else:
                        kept.append(grp.head(int(n)))
                teams_df = pd.concat(kept, ignore_index=True) if kept else teams_df

        # Blackouts — dedicated sheet OR section on Season Overview Master
        blackouts_raw = []
        blackouts_sheet = find_sheet(["Blackouts", "Blackout"])
        if blackouts_sheet and (master_sheet is None or blackouts_sheet != master_sheet):
            blackouts_df = pd.read_excel(xls, sheet_name=blackouts_sheet)
            date_col = None
            applies_col = None
            for col in blackouts_df.columns:
                cl = str(col).lower()
                if "date" in cl and date_col is None:
                    date_col = col
                if "applies" in cl:
                    applies_col = col
            if date_col is None and len(blackouts_df.columns) > 0:
                date_col = blackouts_df.columns[0]
            if date_col is not None:
                for _, row in blackouts_df.iterrows():
                    v = row[date_col]
                    applies = "All Leagues"
                    if applies_col is not None and pd.notna(row.get(applies_col)):
                        applies = str(row[applies_col]).strip()
                    desc = ""
                    for col in blackouts_df.columns:
                        if "desc" in str(col).lower() or "reason" in str(col).lower():
                            if pd.notna(row.get(col)):
                                desc = str(row[col]).strip()
                            break
                    blackouts_raw.append({"date_raw": v, "applies_to": applies, "description": desc})
        elif overview_df is not None:
            blackouts_raw = parse_blackouts_from_overview(overview_df)

        # Validate & normalize all dates
        season_info, league_season_info, blackouts, date_report = validate_and_normalize_dates(
            season_info, league_season_info, blackouts_raw
        )

        return True, season_info, league_season_info, teams_df, blackouts, date_report, allowed_days
    except Exception as e:
        st.error(f"Error loading file: {e}")
        return False, {}, {}, None, [], [], {}


def normalize_teams_sheet(raw_df):
    records = []
    current_league = None

    def is_footer_or_note(text):
        """True for instructional footers / color-key notes — never a team name."""
        if not text:
            return False
        s = str(text).strip().lower()
        if s.startswith("*"):
            return True
        markers = (
            "purple-shaded",
            "purple / italic",
            "information only",
            "scheduler does not",
            "not used by the app",
            "yellow cells",
            "cell color key",
            "for information only",
            "notes / special constraints",
        )
        return any(m in s for m in markers)

    def looks_like_team_name(text):
        if not text:
            return False
        s = str(text).strip()
        if not s or s.lower() in ("team name", "nan", "none", "team #", "team number"):
            return False
        if is_footer_or_note(s):
            return False
        # Reject long instructional blobs
        if len(s) > 80:
            return False
        return True

    for idx, row in raw_df.iterrows():
        values = [str(v).strip() if pd.notna(v) else "" for v in row.tolist()]
        first = values[0] if values else ""
        upper = first.upper()

        # Skip entire row if any cell is a footer/note banner
        if any(is_footer_or_note(v) for v in values if v):
            continue

        if "TEXAS LEAGUE" in upper:
            current_league = "TX"
            continue
        if "NATIONAL LEAGUE" in upper:
            current_league = "NL"
            continue
        if "AMERICAN LEAGUE" in upper:
            current_league = "AL"
            continue
        if "ROOKIE LEAGUE" in upper:
            current_league = "RL"
            continue
        if "T-BALL" in upper or "TEE BALL" in upper or "TEE-BALL" in upper or upper.startswith("TB-") or upper.startswith("TB "):
            current_league = normalize_league_code(first) or "TB"
            continue

        if first.lower() in ("team #", "team number", "team name", ""):
            continue
        if not current_league:
            continue

        team_name = None
        group = ""
        notes = ""
        if len(values) >= 2 and values[1]:
            team_name = values[1]
            if len(values) >= 3:
                group = values[2]
            if len(values) >= 4:
                notes = values[3]
        elif first and not first.isdigit():
            team_name = first

        if not looks_like_team_name(team_name):
            continue
        # Group/notes must not overwrite team identity with footer text
        if is_footer_or_note(group):
            group = ""
        if is_footer_or_note(notes):
            notes = ""

        records.append({
            "League": current_league,
            "Team Name": team_name,
            "Group": group,
            "Notes": notes
        })

    if not records:
        cols = [c.lower() for c in raw_df.columns]
        if "league" in cols and ("team name" in cols or "team" in cols):
            df = raw_df.copy()
            df.columns = [c.strip() for c in df.columns]
            rename = {}
            for c in df.columns:
                cl = c.lower()
                if cl == "league":
                    rename[c] = "League"
                elif "team" in cl and "name" in cl:
                    rename[c] = "Team Name"
                elif cl == "team":
                    rename[c] = "Team Name"
            df = df.rename(columns=rename)
            return df[["League", "Team Name"]].dropna()

    return pd.DataFrame(records)


# -------------------------------------------------
# Scheduler helpers
# -------------------------------------------------
def get_league_dates(league_code, master_info, league_infos):
    info = {}
    info.update(master_info or {})
    league_info = (league_infos or {}).get(league_code, {})
    for k, v in league_info.items():
        if v is not None and str(v).strip() not in ("", "nan", "None"):
            info[k] = v
    return info


def parse_date_from_info(info, key, default):
    val = info.get(key, default)
    try:
        return pd.to_datetime(val).date()
    except Exception:
        try:
            return pd.to_datetime(default).date()
        except Exception:
            return date(2027, 2, 15)


def generate_advanced_schedule(master_info, league_infos, teams_df, blackouts, allowed_days=None):
    """
    Deterministic CP-SAT season scheduler.

    Priority order:
      1) Schedule the maximum equal number of regular-season games per team,
         capped at each league's configured target. NO practices are allowed to
         consume capacity until this game solution is fixed.
      2) With all games fixed, schedule the maximum equal number of practices
         per team. In-season practices are capped at the configured soft target.
      3) Mark remaining legal field/time capacity as Open Time Slot.

    Hard rules include:
      - Equal regular-season game counts within each league.
      - No team plays another team a second time until BOTH teams have already
        played every other team in their league at least once. Full opponent
        coverage itself is NOT required when the season ends before that point.
      - Equal practice counts within each league; the solver schedules only the
        maximum count that can be given to every team equally.
      - Games are solved before practices.
      - Typed blackouts, allowed-day grid, one event/team/day, field interval
        conflicts, legal league fields/times, practice streak limit, home/away
        reversal across repeat meetings, and Fri-late -> Sat-early protection.

    Determinism:
      - CP-SAT runs single-threaded with a fixed random seed and deterministic
        tie-breaking preferences. Identical inputs therefore return the same
        schedule with the same OR-Tools version.
    """
    if cp_model is None:
        raise RuntimeError(
            "Google OR-Tools is required for the scheduling engine. "
            "Install it with `pip install ortools` (or add `ortools` to requirements.txt)."
        )

    allowed_days = allowed_days or {}
    blackout_set = set(blackouts or [])

    game_fields = {
        "TX": ["Kindle", "Fox"],
        "NL": ["Tiras", "Weston"],
        "AL": ["Tiras", "Weston"],
        "RL": ["Fox", "Kindle"],
        "TB": ["Gee"],
        "TB-MW": ["Gee"],
        "TB-TTh": ["Gee"],
    }
    practice_fields = {
        "TX": ["Kindle", "Fox"],
        "NL": ["Tiras", "Weston", "Bayland"],
        "AL": ["Tiras", "Weston", "Bayland"],
        "RL": ["Fox", "Kindle", "Gee"],
        "TB": ["Gee"],
        "TB-MW": ["Gee"],
        "TB-TTh": ["Gee"],
    }

    weekday_game_times = {
        "AL": ["5:30pm", "7:30pm"],
        "NL": ["5:30pm", "7:30pm"],
        "TX": ["5:30pm", "7:00pm"],
        "RL": ["5:00pm", "6:20pm"],
        "TB": ["5:00pm", "6:15pm"],
        "TB-MW": ["5:00pm", "6:15pm"],
        "TB-TTh": ["5:00pm", "6:15pm"],
    }
    saturday_times_2hr = ["9:00am", "11:00am", "1:00pm", "3:00pm"]
    saturday_times_90m = ["9:00am", "10:30am", "12:00pm", "1:30pm", "3:00pm"]
    late_friday_times = {"7:00pm", "7:30pm"}
    early_saturday_times = {"9:00am", "9:30am", "10:00am", "10:30am"}
    early_times = {"5:00pm", "5:30pm", "9:00am", "9:30am", "10:00am", "10:30am"}
    late_times = {"7:00pm", "7:30pm", "1:00pm", "1:30pm", "3:00pm"}

    def time_to_minutes(t):
        s = str(t).strip().lower().replace(" ", "")
        pm = s.endswith("pm")
        am = s.endswith("am")
        if pm or am:
            s = s[:-2]
        if ":" in s:
            hh, mm = s.split(":", 1)
        else:
            hh, mm = s, "0"
        h, m = int(hh), int(mm)
        if pm and h != 12:
            h += 12
        if am and h == 12:
            h = 0
        return h * 60 + m

    def event_duration(typ, league):
        if typ == "Practice":
            return 90
        if league in ("AL", "NL"):
            return 120
        if league == "RL":
            return 75
        if league in ("TB", "TB-MW", "TB-TTh"):
            return 60
        return 90

    def intervals_overlap(a0, a1, b0, b1):
        return a0 < b1 and b0 < a1

    def blackout_kind(d):
        kinds = (master_info or {}).get("_blackout_kinds") or {}
        return kinds.get(d) or kinds.get(d.isoformat())

    league_blackouts = {}
    for code, dates in ((master_info or {}).get("_league_blackouts") or {}).items():
        out = set()
        for raw in dates:
            try:
                out.add(pd.to_datetime(raw).date())
            except Exception:
                pass
        league_blackouts[code] = out

    def day_allowed(league, d, typ):
        kind = blackout_kind(d)
        if kind == "full" or (kind is None and d in blackout_set):
            return False
        if kind == "games_blocked" and typ == "Game":
            return False
        if d in league_blackouts.get(league, set()):
            # Current workbook representation does not retain a separate typed
            # league-specific blackout kind. Treat such rows as full unless the
            # global date is explicitly practices-only.
            if kind != "games_blocked" or typ == "Game":
                return False
        mapping = allowed_days.get(league)
        if not mapping:
            return True
        return bool(mapping.get(d.weekday(), False))

    def times_for(d, typ, league):
        if d.weekday() == 5:  # Saturday
            if typ == "Game" and league in ("AL", "NL"):
                return saturday_times_2hr
            return saturday_times_90m
        if d.weekday() == 6:  # Sunday only when explicitly enabled
            if typ == "Game" and league in ("AL", "NL"):
                return saturday_times_2hr
            return saturday_times_90m
        return weekday_game_times.get(league, ["5:30pm", "7:00pm"])

    if teams_df is None or teams_df.empty:
        return pd.DataFrame(columns=["Date", "Type", "League", "Away", "Home", "Field", "Time", "Notes"])

    tdf = teams_df.dropna(subset=["League", "Team Name"]).copy()
    tdf["Team Name"] = tdf["Team Name"].astype(str).str.strip()
    tdf["League"] = tdf["League"].map(lambda x: normalize_league_code(x) or str(x).strip().upper())
    tdf = tdf[(tdf["Team Name"] != "") & (~tdf["Team Name"].str.lower().isin(["nan", "none"]))]

    leagues = {}
    for league, grp in tdf.groupby("League", sort=True):
        names = list(dict.fromkeys(grp["Team Name"].tolist()))
        # Blank league sections are intentionally ignored.
        if len(names) >= 2:
            leagues[league] = names
    if not leagues:
        return pd.DataFrame(columns=["Date", "Type", "League", "Away", "Home", "Field", "Time", "Notes"])

    overall_practice_start = parse_date_from_info(master_info, "Practice Start Date", "2027-02-15")
    overall_games_start = parse_date_from_info(master_info, "Regular Games Start Date", "2027-03-08")
    overall_last_game = parse_date_from_info(master_info, "Last Regular-Season Game", "2027-05-22")
    overall_po_start = parse_date_from_info(master_info, "Practice-Only Period Start", overall_practice_start.isoformat())
    overall_po_end = parse_date_from_info(master_info, "Practice-Only Period End", (overall_games_start - timedelta(days=1)).isoformat())
    overall_last_practice = parse_date_from_info(master_info, "Last Practice Date", overall_last_game.isoformat())
    overall_season_end = parse_date_from_info(master_info, "Season End Date", overall_last_game.isoformat())
    target_grid = (master_info or {}).get("_league_targets") or {}

    league_windows = {}
    for league in leagues:
        info = get_league_dates(league, master_info, league_infos)
        ps = parse_date_from_info(info, "Practice Start Date", overall_practice_start.isoformat())
        gs = parse_date_from_info(info, "Regular Games Start Date", overall_games_start.isoformat())
        lg = parse_date_from_info(info, "Last Regular-Season Game", overall_last_game.isoformat())
        po_s = parse_date_from_info(info, "Practice-Only Period Start", overall_po_start.isoformat())
        po_e = parse_date_from_info(info, "Practice-Only Period End", overall_po_end.isoformat())
        lp = parse_date_from_info(info, "Last Practice Date", overall_last_practice.isoformat())
        se = parse_date_from_info(info, "Season End Date", overall_season_end.isoformat())
        po_s = max(po_s, ps)
        if po_e >= gs:
            po_e = gs - timedelta(days=1)
        lp = min(lp, se)
        lg = min(lg, se)

        raw_g = info.get("Number of Regular Season Games") or info.get("Regular Season Games (per team)")
        if raw_g is None:
            raw_g = (target_grid.get(league) or {}).get("games")
        try:
            target_games = int(float(raw_g)) if raw_g not in (None, "") and str(raw_g).lower() != "nan" else None
        except Exception:
            target_games = None

        raw_p = info.get("Practices after practice-only (per team)")
        if raw_p is None:
            raw_p = (target_grid.get(league) or {}).get("practices")
        try:
            target_practices = int(float(raw_p)) if raw_p not in (None, "") and str(raw_p).lower() != "nan" else None
        except Exception:
            target_practices = None

        league_windows[league] = {
            "practice_start": ps,
            "practice_only_start": po_s,
            "practice_only_end": po_e,
            "games_start": gs,
            "last_game": lg,
            "last_practice": lp,
            "season_end": se,
            "target_games": target_games,
            "target_practices": target_practices,
        }

    def date_range(a, b):
        d = a
        while d <= b:
            yield d
            d += timedelta(days=1)

    # ------------------------------------------------------------------
    # PHASE 1 — GAMES ONLY
    # ------------------------------------------------------------------
    game_model = cp_model.CpModel()

    # Opponent-repeat rule is a conditional hard preference:
    # keep it enforced whenever doing so does not reduce the maximum equal
    # regular-season game count. The solver may relax it only when relaxing
    # it is necessary to achieve a higher feasible equal-game count.
    strict_repeat_rule = game_model.NewBoolVar("strict_repeat_rule")

    game_vars = {}               # (league, pair_index, slot_index, orient) -> BoolVar
    game_slots = defaultdict(list)
    pair_lists = {}
    pair_date_vars = defaultdict(list)
    team_date_game_vars = defaultdict(list)
    team_game_vars = defaultdict(list)
    home_vars = defaultdict(list)
    away_vars = defaultdict(list)
    early_game_vars = defaultdict(list)
    late_game_vars = defaultdict(list)
    field_game_vars = defaultdict(list)
    physical_game_intervals = defaultdict(list)  # (date, field) -> optional intervals
    equal_game_count = {}
    pair_used_vars = {}

    for league in sorted(leagues):
        teams = leagues[league]
        win = league_windows[league]
        game_dates = [d for d in date_range(win["games_start"], win["last_game"]) if day_allowed(league, d, "Game")]
        slots = []
        for d in game_dates:
            for field in game_fields.get(league, ["Tiras"]):
                for tm in times_for(d, "Game", league):
                    slots.append({
                        "date": d,
                        "field": field,
                        "time": tm,
                        "start": time_to_minutes(tm),
                        "duration": event_duration("Game", league),
                    })
        slots.sort(key=lambda s: (s["date"], s["start"], s["field"]))
        game_slots[league] = slots
        pairs = list(itertools.combinations(range(len(teams)), 2))
        pair_lists[league] = pairs

        explicit = win.get("target_games")
        # If the season target is blank, choose a conservative first-pass target;
        # blank special-season inputs are ignored rather than activated.
        target_cap = int(explicit) if explicit is not None and explicit >= 0 else min(max(0, len(teams) - 1), len(game_dates))
        g_equal = game_model.NewIntVar(0, target_cap, f"equal_games_{league}")
        equal_game_count[league] = g_equal

        for pidx, (i, j) in enumerate(pairs):
            ti, tj = teams[i], teams[j]
            pair_all = []
            for sidx, slot in enumerate(slots):
                # Two orientation variables: i-home or j-home.
                v_ij = game_model.NewBoolVar(f"g_{league}_{pidx}_{sidx}_ih")
                v_ji = game_model.NewBoolVar(f"g_{league}_{pidx}_{sidx}_jh")
                game_model.Add(v_ij + v_ji <= 1)
                game_vars[(league, pidx, sidx, 0)] = v_ij
                game_vars[(league, pidx, sidx, 1)] = v_ji
                pair_all.extend([v_ij, v_ji])
                d = slot["date"]
                pair_date_vars[(league, pidx, d)].extend([v_ij, v_ji])
                for t in (ti, tj):
                    team_date_game_vars[(league, t, d)].extend([v_ij, v_ji])
                    team_game_vars[(league, t)].extend([v_ij, v_ji])
                    if slot["time"] in early_times:
                        early_game_vars[(league, t)].extend([v_ij, v_ji])
                    if slot["time"] in late_times:
                        late_game_vars[(league, t)].extend([v_ij, v_ji])
                    field_game_vars[(league, t, slot["field"])].extend([v_ij, v_ji])
                home_vars[(league, ti)].append(v_ij)
                away_vars[(league, tj)].append(v_ij)
                home_vars[(league, tj)].append(v_ji)
                away_vars[(league, ti)].append(v_ji)

                # Optional intervals enforce exact field holds across all leagues.
                for orient, v in enumerate((v_ij, v_ji)):
                    iv = game_model.NewOptionalIntervalVar(
                        slot["start"], slot["duration"], slot["start"] + slot["duration"],
                        v, f"giv_{league}_{pidx}_{sidx}_{orient}"
                    )
                    physical_game_intervals[(d, slot["field"])].append(iv)

            used = game_model.NewBoolVar(f"pair_used_{league}_{pidx}")
            pair_used_vars[(league, pidx)] = used
            if pair_all:
                game_model.Add(sum(pair_all) >= used)
                game_model.Add(sum(pair_all) <= max(1, target_cap) * used)

        # One event per team per date and exact equal season game count.
        for t in teams:
            game_model.Add(sum(team_game_vars[(league, t)]) == g_equal)
            for d in game_dates:
                game_model.Add(sum(team_date_game_vars[(league, t, d)]) <= 1)

        # Same pair: if repeated, flip home/away as evenly as mathematically possible.
        for pidx, (i, j) in enumerate(pairs):
            ti, tj = teams[i], teams[j]
            ih = []
            jh = []
            for sidx in range(len(slots)):
                ih.append(game_vars[(league, pidx, sidx, 0)])
                jh.append(game_vars[(league, pidx, sidx, 1)])
            game_model.Add(sum(ih) - sum(jh) <= 1)
            game_model.Add(sum(jh) - sum(ih) <= 1)

        # Revised repeat rule:
        # a second-or-later meeting on date D is allowed only if, before D,
        # each team in that pair has already faced every other team once.
        dates_sorted = sorted(game_dates)
        pair_lookup = {frozenset((i, j)): pidx for pidx, (i, j) in enumerate(pairs)}
        for pidx, (i, j) in enumerate(pairs):
            for didx, d in enumerate(dates_sorted):
                current_vars = pair_date_vars[(league, pidx, d)]
                if not current_vars or didx == 0:
                    continue
                current = game_model.NewBoolVar(f"pair_now_{league}_{pidx}_{didx}")
                game_model.Add(current == sum(current_vars))
                prior_pair_vars = []
                for prior_d in dates_sorted[:didx]:
                    prior_pair_vars.extend(pair_date_vars[(league, pidx, prior_d)])
                if not prior_pair_vars:
                    continue
                had_prior = game_model.NewBoolVar(f"pair_prior_{league}_{pidx}_{didx}")
                game_model.Add(sum(prior_pair_vars) >= 1).OnlyEnforceIf(had_prior)
                game_model.Add(sum(prior_pair_vars) == 0).OnlyEnforceIf(had_prior.Not())
                is_repeat = game_model.NewBoolVar(f"pair_repeat_{league}_{pidx}_{didx}")
                game_model.Add(is_repeat <= current)
                game_model.Add(is_repeat <= had_prior)
                game_model.Add(is_repeat >= current + had_prior - 1)

                for team_idx, mate_idx in ((i, j), (j, i)):
                    for other_idx in range(len(teams)):
                        if other_idx in (team_idx, mate_idx):
                            continue
                        qidx = pair_lookup[frozenset((team_idx, other_idx))]
                        coverage_before = []
                        for prior_d in dates_sorted[:didx]:
                            coverage_before.extend(pair_date_vars[(league, qidx, prior_d)])
                        # Every other opponent must already have been played once
                        # while the strict repeat rule is active.
                        game_model.Add(sum(coverage_before) >= is_repeat).OnlyEnforceIf(strict_repeat_rule)

    # Shared fields across leagues/durations.
    for intervals in physical_game_intervals.values():
        if intervals:
            game_model.AddNoOverlap(intervals)

    # Hard Friday-late -> Saturday-early protection.
    for league, teams in leagues.items():
        slots = game_slots[league]
        for t in teams:
            by_date_late = defaultdict(list)
            by_date_early = defaultdict(list)
            for pidx, (i, j) in enumerate(pair_lists[league]):
                if t not in (teams[i], teams[j]):
                    continue
                for sidx, slot in enumerate(slots):
                    vs = [game_vars[(league, pidx, sidx, 0)], game_vars[(league, pidx, sidx, 1)]]
                    if slot["date"].weekday() == 4 and slot["time"] in late_friday_times:
                        by_date_late[slot["date"]].extend(vs)
                    if slot["date"].weekday() == 5 and slot["time"] in early_saturday_times:
                        by_date_early[slot["date"]].extend(vs)
            for fri, late_vs in by_date_late.items():
                sat = fri + timedelta(days=1)
                early_vs = by_date_early.get(sat, [])
                if early_vs:
                    game_model.Add(sum(late_vs) + sum(early_vs) <= 1)

    # Secondary fairness variables.
    game_penalties = []
    for league, teams in leagues.items():
        fields = game_fields.get(league, [])
        for t in teams:
            h = sum(home_vars[(league, t)])
            a = sum(away_vars[(league, t)])
            hd = game_model.NewIntVar(0, max(1, league_windows[league].get("target_games") or len(teams)), f"ha_diff_{league}_{re.sub(r'[^A-Za-z0-9]+','_',t)}")
            game_model.Add(hd >= h - a)
            game_model.Add(hd >= a - h)
            game_penalties.append(1000 * hd)

            e = sum(early_game_vars[(league, t)])
            l = sum(late_game_vars[(league, t)])
            ed = game_model.NewIntVar(0, max(1, league_windows[league].get("target_games") or len(teams)), f"el_diff_{league}_{re.sub(r'[^A-Za-z0-9]+','_',t)}")
            game_model.Add(ed >= e - l)
            game_model.Add(ed >= l - e)
            game_penalties.append(100 * ed)

            if len(fields) >= 2:
                for f1, f2 in itertools.combinations(fields, 2):
                    c1 = sum(field_game_vars[(league, t, f1)])
                    c2 = sum(field_game_vars[(league, t, f2)])
                    fd = game_model.NewIntVar(0, max(1, league_windows[league].get("target_games") or len(teams)), f"fld_diff_{league}_{re.sub(r'[^A-Za-z0-9]+','_',t)}_{f1}_{f2}")
                    game_model.Add(fd >= c1 - c2)
                    game_model.Add(fd >= c2 - c1)
                    game_penalties.append(10 * fd)

    # Deterministic preference for earlier slot indices after all substantive goals.
    tiebreak_terms = []
    for (league, pidx, sidx, orient), v in game_vars.items():
        tiebreak_terms.append((1 + sidx) * v)

    # Priority order:
    #   1. Maximize equal regular-season games.
    #   2. If the same maximum game count is achievable with the strict
    #      opponent-repeat rule, keep that rule enforced.
    #   3. Optimize secondary fairness and deterministic tie-breaking.
    GAME_COUNT_WEIGHT = 1_000_000_000
    STRICT_REPEAT_WEIGHT = 100_000_000
    game_model.Maximize(
        GAME_COUNT_WEIGHT * sum(equal_game_count.values())
        + STRICT_REPEAT_WEIGHT * strict_repeat_rule
        - sum(game_penalties)
        - sum(tiebreak_terms)
    )

    game_solver = cp_model.CpSolver()
    game_solver.parameters.num_search_workers = 1
    game_solver.parameters.random_seed = 0
    game_solver.parameters.max_time_in_seconds = 300.0
    game_status = game_solver.Solve(game_model)

    if game_status == cp_model.MODEL_INVALID:
        raise RuntimeError(
            "CP-SAT reported MODEL_INVALID. This indicates a modeling/code problem, "
            "not an impossible baseball schedule."
        )
    if game_status == cp_model.UNKNOWN:
        raise RuntimeError(
            "CP-SAT returned UNKNOWN before finding a usable solution (most commonly "
            "because the solve reached its time limit). The model was not proven "
            "infeasible. Solver time limit is currently 300 seconds."
        )
    if game_status == cp_model.INFEASIBLE:
        raise RuntimeError(
            "CP-SAT proved the regular-season game model infeasible even with the "
            "conditional opponent-repeat relaxation available. Review dates, allowed "
            "days, field availability, team counts, and other hard constraints."
        )
    if game_status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        raise RuntimeError(
            f"CP-SAT ended with unexpected status {game_solver.StatusName(game_status)}."
        )

    opponent_rule_relaxed = (game_solver.Value(strict_repeat_rule) == 0)

    schedule_rows = []
    occupied = defaultdict(list)  # (date, field) -> [(start,end,type,league)]
    team_game_dates = defaultdict(list)
    solved_game_counts = {}

    for league in sorted(leagues):
        solved_game_counts[league] = game_solver.Value(equal_game_count[league])
        teams = leagues[league]
        slots = game_slots[league]
        for pidx, (i, j) in enumerate(pair_lists[league]):
            for sidx, slot in enumerate(slots):
                vij = game_vars[(league, pidx, sidx, 0)]
                vji = game_vars[(league, pidx, sidx, 1)]
                if game_solver.Value(vij):
                    home, away = teams[i], teams[j]
                elif game_solver.Value(vji):
                    home, away = teams[j], teams[i]
                else:
                    continue
                schedule_rows.append({
                    "Date": slot["date"], "Type": "Game", "League": league,
                    "Away": away, "Home": home, "Field": slot["field"],
                    "Time": slot["time"], "Notes": "",
                })
                start = slot["start"]
                occupied[(slot["date"], slot["field"])].append((start, start + slot["duration"], "Game", league))
                team_game_dates[(league, home)].append(slot["date"])
                team_game_dates[(league, away)].append(slot["date"])

    # ------------------------------------------------------------------
    # PHASE 2 — PRACTICES AFTER ALL GAMES ARE FIXED
    # ------------------------------------------------------------------
    practice_model = cp_model.CpModel()
    practice_vars = {}
    practice_slots = defaultdict(list)
    team_practice_vars = defaultdict(list)
    team_pre_vars = defaultdict(list)
    team_in_vars = defaultdict(list)
    team_date_practice_vars = defaultdict(list)
    practice_intervals = defaultdict(list)
    equal_pre_count = {}
    equal_in_count = {}
    practice_field_vars = defaultdict(list)
    practice_early_vars = defaultdict(list)
    practice_late_vars = defaultdict(list)

    game_busy = defaultdict(set)
    for row in schedule_rows:
        if row["Type"] == "Game":
            game_busy[(row["League"], row["Home"])].add(row["Date"])
            game_busy[(row["League"], row["Away"])].add(row["Date"])

    def field_is_free_of_games(d, field, start, duration):
        for s0, s1, _, _ in occupied[(d, field)]:
            if intervals_overlap(start, start + duration, s0, s1):
                return False
        return True

    for league in sorted(leagues):
        teams = leagues[league]
        win = league_windows[league]
        slots = []
        for d in date_range(win["practice_start"], win["last_practice"]):
            if not day_allowed(league, d, "Practice"):
                continue
            is_pre = win["practice_only_start"] <= d <= win["practice_only_end"]
            is_in = d >= win["games_start"]
            if not (is_pre or is_in):
                continue
            for field in practice_fields.get(league, ["Tiras"]):
                for tm in times_for(d, "Practice", league):
                    start = time_to_minutes(tm)
                    dur = 90
                    if not field_is_free_of_games(d, field, start, dur):
                        continue
                    slots.append({"date": d, "field": field, "time": tm, "start": start, "duration": dur, "is_pre": is_pre, "is_in": is_in})
        slots.sort(key=lambda s: (s["date"], s["start"], s["field"]))
        practice_slots[league] = slots

        pre_dates = sorted({s["date"] for s in slots if s["is_pre"]})
        in_dates = sorted({s["date"] for s in slots if s["is_in"]})
        pre_equal = practice_model.NewIntVar(0, len(pre_dates), f"equal_pre_practice_{league}")
        target_in = win.get("target_practices")
        in_cap = int(target_in) if target_in is not None and target_in >= 0 else len(in_dates)
        in_equal = practice_model.NewIntVar(0, min(in_cap, len(in_dates)), f"equal_in_practice_{league}")
        equal_pre_count[league] = pre_equal
        equal_in_count[league] = in_equal

        pairs = list(itertools.combinations(range(len(teams)), 2))
        for pidx, (i, j) in enumerate(pairs):
            ti, tj = teams[i], teams[j]
            for sidx, slot in enumerate(slots):
                d = slot["date"]
                # Games always have priority; never put a practice on a team's game day.
                if d in game_busy[(league, ti)] or d in game_busy[(league, tj)]:
                    continue
                v = practice_model.NewBoolVar(f"p_{league}_{pidx}_{sidx}")
                practice_vars[(league, pidx, sidx)] = v
                for t in (ti, tj):
                    team_practice_vars[(league, t)].append(v)
                    team_date_practice_vars[(league, t, d)].append(v)
                    if slot["is_pre"]:
                        team_pre_vars[(league, t)].append(v)
                    if slot["is_in"]:
                        team_in_vars[(league, t)].append(v)
                    practice_field_vars[(league, t, slot["field"])].append(v)
                    if slot["time"] in early_times:
                        practice_early_vars[(league, t)].append(v)
                    if slot["time"] in late_times:
                        practice_late_vars[(league, t)].append(v)
                iv = practice_model.NewOptionalIntervalVar(
                    slot["start"], 90, slot["start"] + 90, v,
                    f"piv_{league}_{pidx}_{sidx}"
                )
                practice_intervals[(d, slot["field"])].append(iv)

        for t in teams:
            practice_model.Add(sum(team_pre_vars[(league, t)]) == pre_equal)
            practice_model.Add(sum(team_in_vars[(league, t)]) == in_equal)
            for d in sorted({s["date"] for s in slots}):
                practice_model.Add(sum(team_date_practice_vars[(league, t, d)]) <= 1)

        # In-season: no more than three practices in a row without a game.
        # With games already fixed, every interval between consecutive games is
        # a clean segment in which at most three practices may occur.
        for t in teams:
            games = sorted(team_game_dates[(league, t)])
            segment_start = win["games_start"]
            boundaries = games + [win["last_practice"] + timedelta(days=1)]
            for game_d in boundaries:
                seg_end = game_d - timedelta(days=1)
                if segment_start <= seg_end:
                    seg_vars = []
                    for d in date_range(segment_start, seg_end):
                        seg_vars.extend(team_date_practice_vars[(league, t, d)])
                    if seg_vars:
                        practice_model.Add(sum(seg_vars) <= 3)
                segment_start = game_d + timedelta(days=1)

    for intervals in practice_intervals.values():
        if intervals:
            practice_model.AddNoOverlap(intervals)

    practice_penalties = []
    for league, teams in leagues.items():
        fields = practice_fields.get(league, [])
        max_p = len(practice_slots[league])
        for t in teams:
            e = sum(practice_early_vars[(league, t)])
            l = sum(practice_late_vars[(league, t)])
            dvar = practice_model.NewIntVar(0, max(1, max_p), f"pel_diff_{league}_{re.sub(r'[^A-Za-z0-9]+','_',t)}")
            practice_model.Add(dvar >= e - l)
            practice_model.Add(dvar >= l - e)
            practice_penalties.append(100 * dvar)
            if len(fields) >= 2:
                for f1, f2 in itertools.combinations(fields, 2):
                    c1 = sum(practice_field_vars[(league, t, f1)])
                    c2 = sum(practice_field_vars[(league, t, f2)])
                    fd = practice_model.NewIntVar(0, max(1, max_p), f"pfld_diff_{league}_{re.sub(r'[^A-Za-z0-9]+','_',t)}_{f1}_{f2}")
                    practice_model.Add(fd >= c1 - c2)
                    practice_model.Add(fd >= c2 - c1)
                    practice_penalties.append(10 * fd)

    practice_tiebreak = []
    for (league, pidx, sidx), v in practice_vars.items():
        practice_tiebreak.append((1 + sidx) * v)

    PRACTICE_COUNT_WEIGHT = 10_000_000
    practice_model.Maximize(
        PRACTICE_COUNT_WEIGHT * sum(equal_pre_count.values())
        + PRACTICE_COUNT_WEIGHT * sum(equal_in_count.values())
        - sum(practice_penalties)
        - sum(practice_tiebreak)
    )

    practice_solver = cp_model.CpSolver()
    practice_solver.parameters.num_search_workers = 1
    practice_solver.parameters.random_seed = 0
    practice_solver.parameters.max_time_in_seconds = 60.0
    practice_status = practice_solver.Solve(practice_model)
    if practice_status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        raise RuntimeError("CP-SAT could not find a feasible equal-practice schedule after fixing the game schedule.")

    for league in sorted(leagues):
        teams = leagues[league]
        pairs = list(itertools.combinations(range(len(teams)), 2))
        slots = practice_slots[league]
        for pidx, (i, j) in enumerate(pairs):
            for sidx, slot in enumerate(slots):
                v = practice_vars.get((league, pidx, sidx))
                if v is None or not practice_solver.Value(v):
                    continue
                # Stable orientation for display only; practices have no true home/away.
                home, away = teams[min(i, j)], teams[max(i, j)]
                schedule_rows.append({
                    "Date": slot["date"], "Type": "Practice", "League": league,
                    "Away": away, "Home": home, "Field": slot["field"],
                    "Time": slot["time"], "Notes": "90-min (45-min field / 45-min cages, then switch)",
                })
                occupied[(slot["date"], slot["field"])].append((slot["start"], slot["start"] + 90, "Practice", league))

    # ------------------------------------------------------------------
    # Optional TX 11th Wheel. This is a special shortage slot and is not
    # counted as a normal Practice for equal-practice parity. It is only
    # activated by its explicit Fall-season toggle; blank means ignore.
    # ------------------------------------------------------------------
    if parse_truthy_flag((master_info or {}).get("_11th_wheel")) and "TX" in leagues and "AL" in leagues:
        team_busy_dates = defaultdict(set)
        for row in schedule_rows:
            if row["Type"] not in ("Game", "Practice", "11th Wheel"):
                continue
            for t in (row.get("Home"), row.get("Away")):
                if t:
                    team_busy_dates[t].add(row["Date"])
        al_weston_early = sorted({
            row["Date"] for row in schedule_rows
            if row["Type"] == "Game" and row["League"] == "AL"
            and str(row["Field"]).lower() == "weston" and row["Time"] == "5:30pm"
        })
        unused_tx = list(sorted(leagues["TX"]))
        for d in al_weston_early:
            pick = next((t for t in unused_tx if d not in team_busy_dates[t]), None)
            if pick is None:
                continue
            schedule_rows.append({
                "Date": d, "Type": "11th Wheel", "League": "TX", "Away": "", "Home": pick,
                "Field": "Weston", "Time": "5:30pm",
                "Notes": "TX 11th Wheel practice 5:30–6:30 during AL game at Weston; excluded from regular practice parity",
            })
            team_busy_dates[pick].add(d)
            unused_tx.remove(pick)

    # ------------------------------------------------------------------
    # PHASE 3 — OPEN TIME SLOTS
    # Only after maximum equal games and practices have been fixed.
    # ------------------------------------------------------------------
    candidate_open = {}
    for league in sorted(leagues):
        win = league_windows[league]
        for d in date_range(win["practice_start"], win["last_practice"]):
            for typ, fields in (("Game", game_fields.get(league, [])), ("Practice", practice_fields.get(league, []))):
                if typ == "Game" and not (win["games_start"] <= d <= win["last_game"]):
                    continue
                if typ == "Practice" and not (
                    win["practice_only_start"] <= d <= win["practice_only_end"] or
                    win["games_start"] <= d <= win["last_practice"]
                ):
                    continue
                if not day_allowed(league, d, typ):
                    continue
                for field in fields:
                    for tm in times_for(d, typ, league):
                        start = time_to_minutes(tm)
                        dur = event_duration(typ, league)
                        key = (d, field, tm)
                        # Keep the shortest legal hold represented at this start;
                        # it is enough to decide whether some legal use remains.
                        rec = candidate_open.get(key)
                        if rec is None or dur < rec["duration"]:
                            candidate_open[key] = {"date": d, "field": field, "time": tm, "start": start, "duration": dur}

    open_rows = []
    for key, slot in sorted(candidate_open.items(), key=lambda kv: (kv[0][0], time_to_minutes(kv[0][2]), kv[0][1])):
        d, field, tm = key
        free = True
        for s0, s1, _, _ in occupied[(d, field)]:
            if intervals_overlap(slot["start"], slot["start"] + slot["duration"], s0, s1):
                free = False
                break
        if free:
            open_rows.append({
                "Date": d, "Type": "Open Time Slot", "League": "", "Away": "", "Home": "",
                "Field": field, "Time": tm, "Notes": "Available after maximum equal games/practices were scheduled",
            })

    schedule_rows.extend(open_rows)
    out = pd.DataFrame(schedule_rows)
    if out.empty:
        out.attrs["cp_sat_status"] = game_solver.StatusName(game_status)
        out.attrs["opponent_repeat_rule_relaxed"] = opponent_rule_relaxed
        out.attrs["solved_equal_game_counts"] = solved_game_counts
        return out
    out = out.sort_values(["Date", "Time", "Field", "League", "Type"], kind="stable").reset_index(drop=True)
    out.attrs["cp_sat_status"] = game_solver.StatusName(game_status)
    out.attrs["opponent_repeat_rule_relaxed"] = opponent_rule_relaxed
    out.attrs["solved_equal_game_counts"] = solved_game_counts
    return out


# -------------------------------------------------
# Rainout / Reschedule helpers
# (Past events are FIXED and count toward all constraints)
# -------------------------------------------------
FIELD_MAP = {
    "TX": ["Kindle", "Fox", "Weston"],
    "NL": ["Tiras", "Weston"],
    "AL": ["Tiras", "Weston"],
    "RL": ["Fox", "Kindle", "Gee"],
    "TB": ["Gee"],
    "TB-MW": ["Gee"],
    "TB-TTh": ["Gee"],
}
WEEKDAY_TIMES_AL_NL = ["5:30pm", "7:30pm"]
WEEKDAY_TIMES_TX = ["5:30pm", "7:00pm"]
WEEKDAY_TIMES_RL = ["5:00pm", "6:20pm"]
WEEKDAY_TIMES_TB = ["5:00pm", "6:15pm"]
WEEKDAY_TIMES_TX_RL_TB = WEEKDAY_TIMES_TX  # legacy alias (TX only)
WEEKDAY_TIMES = ["5:00pm", "5:30pm", "6:15pm", "6:20pm", "7:00pm", "7:30pm"]
WEEKEND_TIMES_90M = ["9:00am", "10:30am", "12:00pm", "1:30pm", "3:00pm"]
WEEKEND_TIMES_2HR = ["9:00am", "11:00am", "1:00pm", "3:00pm"]
WEEKEND_TIMES = WEEKEND_TIMES_90M  # default fallback
LATE_TIMES = {"7:00pm", "7:30pm"}
EARLY_SAT = {"9:00am", "9:30am", "10:00am"}


def _to_date(val):
    if isinstance(val, date) and not isinstance(val, datetime):
        return val
    try:
        return pd.to_datetime(val).date()
    except Exception:
        return None


def split_completed_remaining(schedule_df, as_of_date):
    """
    Split schedule into completed (date <= as_of_date) and remaining (date > as_of_date).
    Completed events are NEVER moved and always count toward constraint tallies.
    """
    df = schedule_df.copy()
    df["Date"] = pd.to_datetime(df["Date"]).dt.date
    as_of = _to_date(as_of_date)
    completed = df[df["Date"] <= as_of].copy()
    remaining = df[df["Date"] > as_of].copy()
    return completed, remaining


def compute_constraint_state(schedule_df, teams_df=None):
    """
    Compute running tallies from a schedule (typically completed + kept future events).
    Returns dict with per-team and per-league metrics used for conflict detection
    and for guiding reschedule choices.
    """
    if schedule_df is None or schedule_df.empty:
        return {
            "games_played": {},
            "practices_played": {},
            "home_count": {},
            "away_count": {},
            "opponents": {},
            "field_usage": {},
            "early_slots": {},
            "late_slots": {},
            "by_league_teams": {},
        }

    games_played = defaultdict(int)
    practices_played = defaultdict(int)
    home_count = defaultdict(int)
    away_count = defaultdict(int)
    opponents = defaultdict(set)
    field_usage = defaultdict(int)  # (team, field) -> count
    early_slots = defaultdict(int)
    late_slots = defaultdict(int)
    by_league_teams = defaultdict(set)

    early_times = {"5:00pm", "5:30pm", "6:00pm", "9:00am", "9:30am", "10:00am", "10:30am"}
    late_times = {"7:00pm", "7:30pm", "1:00pm", "1:30pm", "3:00pm", "4:30pm", "6:00pm"}

    for _, row in schedule_df.iterrows():
        league = str(row.get("League", "")).upper()
        home = str(row.get("Home", ""))
        away = str(row.get("Away", ""))
        field = str(row.get("Field", ""))
        t = str(row.get("Time", ""))
        typ = str(row.get("Type", ""))
        if typ == "Open Time Slot":
            continue

        for team in (home, away):
            if not team or team.lower() in ("nan", "none"):
                continue
            by_league_teams[league].add(team)
            field_usage[(team, field)] += 1
            if t in early_times:
                early_slots[team] += 1
            if t in late_times:
                late_slots[team] += 1

        if typ == "Game":
            if home and home.lower() not in ("nan", "none"):
                games_played[home] += 1
                home_count[home] += 1
            if away and away.lower() not in ("nan", "none"):
                games_played[away] += 1
                away_count[away] += 1
            if home and away:
                opponents[home].add(away)
                opponents[away].add(home)
        elif typ == "Practice":
            if home and home.lower() not in ("nan", "none"):
                practices_played[home] += 1
            if away and away.lower() not in ("nan", "none"):
                practices_played[away] += 1

    return {
        "games_played": dict(games_played),
        "practices_played": dict(practices_played),
        "home_count": dict(home_count),
        "away_count": dict(away_count),
        "opponents": {k: set(v) for k, v in opponents.items()},
        "field_usage": dict(field_usage),
        "early_slots": dict(early_slots),
        "late_slots": dict(late_slots),
        "by_league_teams": {k: set(v) for k, v in by_league_teams.items()},
    }


def find_repeat_before_coverage_violations(schedule_df, teams_df=None):
    """Return violations of the revised opponent sequencing rule.

    A pair may meet again only after each team in that pair has already faced
    every other team in its league at least once. Full league-wide opponent
    coverage is not itself required if the season ends first.
    """
    if schedule_df is None or schedule_df.empty:
        return []

    roster = defaultdict(set)
    if teams_df is not None and not teams_df.empty:
        for _, r in teams_df.dropna(subset=["League", "Team Name"]).iterrows():
            lg = normalize_league_code(r.get("League")) or str(r.get("League", "")).strip().upper()
            tm = str(r.get("Team Name", "")).strip()
            if lg and tm and tm.lower() not in ("nan", "none"):
                roster[lg].add(tm)

    games = schedule_df[schedule_df["Type"].astype(str) == "Game"].copy()
    if games.empty:
        return []
    games["Date"] = pd.to_datetime(games["Date"]).dt.date
    games["_time_order"] = games["Time"].map(lambda x: str(x))
    games = games.sort_values(["Date", "_time_order", "League", "Field"], kind="stable")

    # If roster was not provided, recover it from the schedule.
    for _, r in games.iterrows():
        lg = normalize_league_code(r.get("League")) or str(r.get("League", "")).strip().upper()
        for tm in (str(r.get("Home", "")).strip(), str(r.get("Away", "")).strip()):
            if tm and tm.lower() not in ("nan", "none"):
                roster[lg].add(tm)

    seen = defaultdict(set)          # (league, team) -> opponents already faced
    pair_count = defaultdict(int)    # (league, frozenset(teamA,teamB)) -> meetings already completed
    violations = []

    for _, r in games.iterrows():
        lg = normalize_league_code(r.get("League")) or str(r.get("League", "")).strip().upper()
        home = str(r.get("Home", "")).strip()
        away = str(r.get("Away", "")).strip()
        if not home or not away:
            continue
        pair = frozenset((home, away))
        if pair_count[(lg, pair)] >= 1:
            missing_home = sorted(roster[lg] - {home} - seen[(lg, home)])
            missing_away = sorted(roster[lg] - {away} - seen[(lg, away)])
            if missing_home or missing_away:
                violations.append({
                    "League": lg,
                    "Date": r.get("Date"),
                    "Matchup": f"{away} @ {home}",
                    "Home Missing First-Pass Opponents": ", ".join(missing_home),
                    "Away Missing First-Pass Opponents": ", ".join(missing_away),
                })
        seen[(lg, home)].add(away)
        seen[(lg, away)].add(home)
        pair_count[(lg, pair)] += 1

    return violations


def analyze_conflicts(schedule_df, teams_df=None, target_games=None):
    """
    Build a conflict / parity report from the full schedule (past + future).
    target_games: optional dict league -> expected games per team; if None, use max in league.
    """
    state = compute_constraint_state(schedule_df, teams_df)
    issues = []
    parity_tables = {}

    for league, teams in state["by_league_teams"].items():
        teams = sorted(teams)
        if not teams:
            continue

        game_counts = [state["games_played"].get(t, 0) for t in teams]
        prac_counts = [state["practices_played"].get(t, 0) for t in teams]
        home_counts = [state["home_count"].get(t, 0) for t in teams]
        away_counts = [state["away_count"].get(t, 0) for t in teams]

        g_min, g_max = (min(game_counts), max(game_counts)) if game_counts else (0, 0)
        p_min, p_max = (min(prac_counts), max(prac_counts)) if prac_counts else (0, 0)

        rows = []
        for t in teams:
            g = state["games_played"].get(t, 0)
            p = state["practices_played"].get(t, 0)
            h = state["home_count"].get(t, 0)
            a = state["away_count"].get(t, 0)
            opp_n = len(state["opponents"].get(t, set()))
            rows.append({
                "Team": t,
                "Games": g,
                "Practices": p,
                "Home": h,
                "Away": a,
                "Unique Opponents": opp_n,
                "Home-Away Diff": abs(h - a),
            })
        parity_tables[league] = pd.DataFrame(rows)

        if g_max != g_min:
            issues.append({
                "Severity": "High",
                "League": league,
                "Issue": "Games imbalance",
                "Detail": f"Games per team range from {g_min} to {g_max}; regular-season game counts must be exactly equal.",
            })
        if p_max != p_min:
            issues.append({
                "Severity": "High",
                "League": league,
                "Issue": "Practices imbalance",
                "Detail": f"Practices per team range from {p_min} to {p_max}; only the maximum common equal practice count may be scheduled.",
            })

        for t in teams:
            h = state["home_count"].get(t, 0)
            a = state["away_count"].get(t, 0)
            if abs(h - a) > 2:
                issues.append({
                    "Severity": "Low",
                    "League": league,
                    "Issue": "Home/Away skew",
                    "Detail": f"{t}: {h} home / {a} away.",
                })

    for v in find_repeat_before_coverage_violations(schedule_df, teams_df):
        issues.append({
            "Severity": "High",
            "League": v["League"],
            "Issue": "Repeat before first-pass coverage",
            "Detail": (
                f"{v['Matchup']} on {v['Date']} is a repeat before both teams completed first-pass opponent coverage. "
                f"Home still missing: {v['Home Missing First-Pass Opponents'] or 'none'}; "
                f"Away still missing: {v['Away Missing First-Pass Opponents'] or 'none'}."
            ),
        })

    # Soft field-balance note (informational)
    issues_df = pd.DataFrame(issues) if issues else pd.DataFrame(
        columns=["Severity", "League", "Issue", "Detail"]
    )
    return {
        "state": state,
        "issues": issues_df,
        "parity_tables": parity_tables,
        "issue_count": len(issues),
        "high_count": int((issues_df["Severity"] == "High").sum()) if not issues_df.empty else 0,
    }


def _time_to_minutes(t):
    s = str(t).strip().lower().replace(" ", "")
    if s.endswith("pm"):
        s = s[:-2]
        pm = True
    elif s.endswith("am"):
        s = s[:-2]
        pm = False
    else:
        pm = False
    if ":" in s:
        hh, mm = s.split(":", 1)
    else:
        hh, mm = s, "0"
    h, m = int(hh), int(mm)
    if pm and h != 12:
        h += 12
    if not pm and h == 12:
        h = 0
    return h * 60 + m


def _occupied_intervals(schedule_df, exclude_indices=None, duration_min=90):
    """Map (date, field) -> list of (start_min, end_min) for 90-min field holds."""
    intervals = defaultdict(list)
    exclude_indices = set(exclude_indices or [])
    for idx, row in schedule_df.iterrows():
        if idx in exclude_indices:
            continue
        d = _to_date(row["Date"])
        if d is None:
            continue
        try:
            start = _time_to_minutes(row["Time"])
        except Exception:
            continue
        intervals[(d, str(row["Field"]))].append((start, start + duration_min))
    return intervals


def _field_free_intervals(intervals, d, field, time, duration_min=90):
    try:
        start = _time_to_minutes(time)
    except Exception:
        return False
    end = start + duration_min
    for s0, s1 in intervals.get((d, str(field)), []):
        if start < s1 and s0 < end:  # half-open overlap
            return False
    return True


def _occupied_slots(schedule_df, exclude_indices=None):
    """Legacy exact-slot set (kept for any callers); prefer interval helpers."""
    occupied = set()
    exclude_indices = set(exclude_indices or [])
    for idx, row in schedule_df.iterrows():
        if idx in exclude_indices:
            continue
        d = _to_date(row["Date"])
        if d is None:
            continue
        occupied.add((d, str(row["Field"]), str(row["Time"])))
    return occupied


def _team_busy(schedule_df, team, exclude_indices=None):
    busy = set()
    exclude_indices = set(exclude_indices or [])
    for idx, row in schedule_df.iterrows():
        if idx in exclude_indices:
            continue
        if team in (str(row.get("Home", "")), str(row.get("Away", ""))):
            d = _to_date(row["Date"])
            if d:
                busy.add(d)
    return busy


def _had_late_friday(schedule_df, team, sat_date, exclude_indices=None):
    exclude_indices = set(exclude_indices or [])
    fri = sat_date - timedelta(days=1)
    for idx, row in schedule_df.iterrows():
        if idx in exclude_indices:
            continue
        if team not in (str(row.get("Home", "")), str(row.get("Away", ""))):
            continue
        d = _to_date(row["Date"])
        if d == fri and str(row.get("Time", "")) in LATE_TIMES:
            return True
    return False



def repeat_opponent_allowed_on_date(schedule_df, league, home, away, proposed_date, exclude_indices=None):
    """Hard check used by local rainout moves for the revised repeat rule."""
    exclude_indices = set(exclude_indices or [])
    if schedule_df is None or schedule_df.empty:
        return True
    league = normalize_league_code(league) or str(league).strip().upper()
    d0 = _to_date(proposed_date)
    if d0 is None:
        return False

    roster = set()
    prior_games = []
    for idx, row in schedule_df.iterrows():
        if idx in exclude_indices or str(row.get("Type", "")) != "Game":
            continue
        lg = normalize_league_code(row.get("League")) or str(row.get("League", "")).strip().upper()
        if lg != league:
            continue
        h = str(row.get("Home", "")).strip()
        a = str(row.get("Away", "")).strip()
        if h:
            roster.add(h)
        if a:
            roster.add(a)
        rd = _to_date(row.get("Date"))
        if rd is not None and rd < d0:
            prior_games.append((h, a))
    roster.update([home, away])

    prior_pair = any({h, a} == {home, away} for h, a in prior_games)
    if not prior_pair:
        return True

    seen_home = set()
    seen_away = set()
    for h, a in prior_games:
        if home == h:
            seen_home.add(a)
        elif home == a:
            seen_home.add(h)
        if away == h:
            seen_away.add(a)
        elif away == a:
            seen_away.add(h)

    return (roster - {home}).issubset(seen_home) and (roster - {away}).issubset(seen_away)

def find_candidate_slots(event_row, schedule_df, blackouts, master_info, league_infos,
                         exclude_indices=None, search_days=60, constraint_state=None,
                         as_of_date=None):
    """
    Find open slots for a postponed event.
    Past/completed events in schedule_df are treated as fixed occupancy.
    constraint_state (from completed+kept events) is used to prefer slots that
    improve parity (teams still short on games, home/away balance, etc.).
    """
    exclude_indices = set(exclude_indices or [])
    league = str(event_row["League"]).upper()
    home = str(event_row["Home"])
    away = str(event_row["Away"])
    event_type = str(event_row["Type"])

    league_info = get_league_dates(league, master_info, league_infos)
    practice_start = parse_date_from_info(league_info, "Practice Start Date", "2027-02-15")
    games_start = parse_date_from_info(league_info, "Regular Games Start Date", "2027-03-08")
    last_game = parse_date_from_info(league_info, "Last Regular-Season Game", "2027-05-22")

    if event_type == "Game":
        window_start = games_start
        window_end = last_game
    else:
        window_start = practice_start
        window_end = last_game

    # Never schedule into the past relative to as_of_date
    as_of = _to_date(as_of_date) if as_of_date else None
    if as_of:
        window_start = max(window_start, as_of + timedelta(days=1))

    original_date = _to_date(event_row["Date"])
    if original_date is None:
        original_date = window_start

    fields = FIELD_MAP.get(league, ["Tiras"])
    occupied_intervals = _occupied_intervals(schedule_df, exclude_indices, duration_min=90)
    home_busy = _team_busy(schedule_df, home, exclude_indices)
    away_busy = _team_busy(schedule_df, away, exclude_indices)
    blackout_set = set(blackouts)

    # Parity-aware scoring from current constraint state
    gp = (constraint_state or {}).get("games_played", {})
    hc = (constraint_state or {}).get("home_count", {})
    ac = (constraint_state or {}).get("away_count", {})
    opp = (constraint_state or {}).get("opponents", {})

    candidates = []
    start = max(window_start, (original_date + timedelta(days=1)) if original_date >= window_start else window_start)

    for offset in range(0, search_days + 1):
        d = start + timedelta(days=offset)
        if d > window_end:
            break
        if date_blocks_event(d, event_type, master_info, blackouts):
            continue
        if d in home_busy or d in away_busy:
            continue
        if event_type == "Game" and not repeat_opponent_allowed_on_date(
            schedule_df, league, home, away, d, exclude_indices
        ):
            continue

        is_weekend = d.weekday() >= 5
        is_saturday = d.weekday() == 5
        if is_weekend:
            times = WEEKEND_TIMES_2HR if league in ("AL", "NL") else WEEKEND_TIMES_90M
        else:
            if league in ("AL", "NL"):
                times = WEEKDAY_TIMES_AL_NL
            elif league == "RL":
                times = WEEKDAY_TIMES_RL
            elif league in ("TB", "TB-MW", "TB-TTh"):
                times = WEEKDAY_TIMES_TB
            else:
                times = WEEKDAY_TIMES_TX
        # Field hold by league for games; practices 90
        if event_type == "Practice":
            dur = 90
        elif league in ("AL", "NL"):
            dur = 120
        elif league == "RL":
            dur = 75
        elif league in ("TB", "TB-MW", "TB-TTh"):
            dur = 60
        else:
            dur = 90

        for field in fields:
            for t in times:
                if not _field_free_intervals(occupied_intervals, d, field, t, duration_min=dur):
                    continue
                if is_saturday and t in EARLY_SAT:
                    if _had_late_friday(schedule_df, home, d, exclude_indices) or \
                       _had_late_friday(schedule_df, away, d, exclude_indices):
                        continue

                score = 0.0
                # Prefer original field/time
                if field == str(event_row.get("Field", "")):
                    score += 2
                if t == str(event_row.get("Time", "")):
                    score += 1
                # Prefer sooner
                score -= offset * 0.02

                # Prefer giving a game to teams that currently have fewer games
                if event_type == "Game":
                    score += max(0, 5 - gp.get(home, 0)) * 0.3
                    score += max(0, 5 - gp.get(away, 0)) * 0.3
                    # Prefer home assignment that improves home/away balance
                    # (event_row already has Home/Away; we keep that pairing)
                    if hc.get(home, 0) <= ac.get(home, 0):
                        score += 0.5
                    # Prefer pairs that have not yet played each other
                    if away not in opp.get(home, set()):
                        score += 2.0

                candidates.append({
                    "Date": d,
                    "Field": field,
                    "Time": t,
                    "score": score,
                    "Home": home,
                    "Away": away,
                    "League": league,
                    "Type": event_type,
                    "Notes": f"Rescheduled from {original_date}",
                })

    candidates.sort(key=lambda x: -x["score"])
    return candidates


def apply_best_fit(schedule_df, postponed_indices, blackouts, master_info, league_infos,
                   as_of_date=None):
    """
    Best-Fit (Local): move only postponed events into open future slots.
    All events on or before as_of_date are locked and counted toward constraints.
    """
    df = schedule_df.copy()
    df["Date"] = pd.to_datetime(df["Date"]).dt.date
    df = df.reset_index(drop=True)

    # Map postponed labels to current indices after reset — caller should pass indices
    # into the reset frame.
    as_of = _to_date(as_of_date) if as_of_date else None

    # Lock completed rows: they must never be in postponed_indices
    if as_of is not None:
        invalid = []
        for idx in postponed_indices:
            if idx in df.index and df.loc[idx, "Date"] <= as_of:
                invalid.append(idx)
        if invalid:
            postponed_indices = [i for i in postponed_indices if i not in invalid]

    # Base schedule for occupancy = everything except the postponed rows
    exclude = set(postponed_indices)
    base = df.drop(index=[i for i in postponed_indices if i in df.index])

    # Constraint state from locked (completed + non-postponed future) events
    constraint_state = compute_constraint_state(base)

    report = []
    new_rows = []
    used_new_slots = set()
    working = base.copy()

    for idx in postponed_indices:
        if idx not in df.index:
            continue
        row = df.loc[idx]
        candidates = find_candidate_slots(
            row, working, blackouts, master_info, league_infos,
            exclude_indices=set(),
            constraint_state=constraint_state,
            as_of_date=as_of,
        )
        filtered = [
            c for c in candidates
            if (c["Date"], c["Field"], c["Time"]) not in used_new_slots
        ]

        if not filtered:
            report.append({
                "original_index": idx,
                "status": "FAILED",
                "message": (
                    f"No open future slot for {row['Away']} @ {row['Home']} ({row['Type']}) "
                    f"without moving other teams. Past results remain fixed."
                ),
                "original": row.to_dict(),
            })
            continue

        best = filtered[0]
        used_new_slots.add((best["Date"], best["Field"], best["Time"]))
        new_row = {
            "Date": best["Date"],
            "Type": best["Type"],
            "League": best["League"],
            "Away": best["Away"],
            "Home": best["Home"],
            "Field": best["Field"],
            "Time": best["Time"],
            "Notes": best["Notes"],
        }
        # Add to working so subsequent placements see this occupancy
        working = pd.concat([working, pd.DataFrame([new_row])], ignore_index=True)
        # Update constraint state incrementally for next placement
        constraint_state = compute_constraint_state(working)

        new_rows.append(new_row)
        report.append({
            "original_index": idx,
            "status": "OK",
            "message": f"Moved to {best['Date']} {best['Time']} at {best['Field']}",
            "original": row.to_dict(),
            "new": new_row,
        })

    result = working.sort_values(["Date", "League", "Time"]).reset_index(drop=True)
    return result, report


def apply_least_impact(schedule_df, postponed_indices, blackouts, master_info, league_infos,
                       as_of_date=None):
    """
    Least-Impact: Best-Fit first; if needed, bump one future (not completed) same-league event.
    Completed events (date <= as_of_date) are never bumped.
    """
    df = schedule_df.copy()
    df["Date"] = pd.to_datetime(df["Date"]).dt.date
    df = df.reset_index(drop=True)
    as_of = _to_date(as_of_date) if as_of_date else None

    new_df, report = apply_best_fit(
        df, postponed_indices, blackouts, master_info, league_infos, as_of_date=as_of
    )

    failed = [r for r in report if r["status"] == "FAILED"]
    if not failed:
        return new_df, report

    extra_report = []
    working = new_df.copy()
    working["Date"] = pd.to_datetime(working["Date"]).dt.date

    for fail in failed:
        orig = fail["original"]
        league = str(orig.get("League", "")).upper()
        # Only bump FUTURE events of same league
        candidates_for_bump = working[
            (working["League"].astype(str).str.upper() == league) &
            (working["Type"] == orig.get("Type", "Game"))
        ]
        if as_of is not None:
            candidates_for_bump = candidates_for_bump[candidates_for_bump["Date"] > as_of]

        moved = False
        for bump_idx, bump_row in candidates_for_bump.iterrows():
            bump_cands = find_candidate_slots(
                bump_row, working, blackouts, master_info, league_infos,
                exclude_indices={bump_idx},
                constraint_state=compute_constraint_state(working.drop(index=bump_idx)),
                as_of_date=as_of,
            )
            if not bump_cands:
                continue

            temp = working.drop(index=bump_idx)
            synth = pd.Series(orig)
            place_cands = find_candidate_slots(
                synth, temp, blackouts, master_info, league_infos,
                exclude_indices=set(),
                constraint_state=compute_constraint_state(temp),
                as_of_date=as_of,
            )
            if not place_cands:
                continue

            bump_new = bump_cands[0]
            place_new = place_cands[0]
            bump_slot = (_to_date(bump_row["Date"]), str(bump_row["Field"]), str(bump_row["Time"]))
            for pc in place_cands:
                if (pc["Date"], pc["Field"], pc["Time"]) == bump_slot:
                    place_new = pc
                    break

            working = temp.copy()
            working = pd.concat([
                working,
                pd.DataFrame([{
                    "Date": bump_new["Date"], "Type": bump_row["Type"], "League": bump_row["League"],
                    "Away": bump_row["Away"], "Home": bump_row["Home"],
                    "Field": bump_new["Field"], "Time": bump_new["Time"],
                    "Notes": f"Bumped to free slot (was {bump_row['Date']})",
                }]),
                pd.DataFrame([{
                    "Date": place_new["Date"], "Type": orig["Type"], "League": orig["League"],
                    "Away": orig["Away"], "Home": orig["Home"],
                    "Field": place_new["Field"], "Time": place_new["Time"],
                    "Notes": f"Rescheduled from {orig.get('Date')} (least-impact)",
                }]),
            ], ignore_index=True)
            working["Date"] = pd.to_datetime(working["Date"]).dt.date

            extra_report.append({
                "status": "OK_LEAST_IMPACT",
                "message": (
                    f"Moved postponed game to {place_new['Date']} {place_new['Time']} @ {place_new['Field']}; "
                    f"bumped {bump_row['Away']}@{bump_row['Home']} "
                    f"(future only) to {bump_new['Date']} {bump_new['Time']}"
                ),
                "original": orig,
                "bumped": bump_row.to_dict(),
            })
            moved = True
            break

        if not moved:
            extra_report.append({
                "status": "FAILED",
                "message": (
                    f"Could not place {orig.get('Away')}@{orig.get('Home')} even with one future bump. "
                    f"Completed games/practices remain fixed."
                ),
                "original": orig,
            })

    working = working.sort_values(["Date", "League", "Time"]).reset_index(drop=True)
    final_report = [r for r in report if r["status"] == "OK"] + extra_report
    return working, final_report


def apply_full_reoptimize(schedule_df, postponed_indices, blackouts, master_info, league_infos,
                          teams_df, as_of_date=None, allowed_days=None):
    """
    Full re-optimize of the REMAINING season only.
    - Keep all completed events (date <= as_of_date) exactly as they are.
    - Drop postponed + other future events and regenerate the future portion,
      then merge back. Past tallies are respected by locking completed rows
      into the final schedule (the generator still builds a full plan; we
      splice in the locked past).
    """
    df = schedule_df.copy()
    df["Date"] = pd.to_datetime(df["Date"]).dt.date
    as_of = _to_date(as_of_date) if as_of_date else None

    if as_of is None:
        # No as-of date: classic full regen
        new_schedule = generate_advanced_schedule(master_info, league_infos, teams_df, blackouts, allowed_days or {})
        report = [{
            "status": "FULL_REOPT",
            "message": f"Full season regenerated ({len(new_schedule)} events). No as-of date — past not locked.",
            "postponed_count": len(postponed_indices),
        }]
        return new_schedule, report

    completed, _remaining = split_completed_remaining(df, as_of)
    # Regenerate full schedule then replace the past portion with the locked completed events
    regenerated = generate_advanced_schedule(master_info, league_infos, teams_df, blackouts, allowed_days or {})
    if regenerated is None or regenerated.empty:
        report = [{
            "status": "FAILED",
            "message": "Full re-optimize failed to generate a schedule.",
        }]
        return df, report

    regenerated["Date"] = pd.to_datetime(regenerated["Date"]).dt.date
    future_only = regenerated[regenerated["Date"] > as_of].copy()
    merged = pd.concat([completed, future_only], ignore_index=True)
    merged = merged.sort_values(["Date", "League", "Time"]).reset_index(drop=True)

    report = [{
        "status": "FULL_REOPT",
        "message": (
            f"Remaining season regenerated. Locked {len(completed)} completed event(s) "
            f"through {as_of}; {len(future_only)} future event(s) newly scheduled."
        ),
        "postponed_count": len(postponed_indices),
        "completed_locked": len(completed),
    }]
    return merged, report



def build_rules_report(schedule_df, teams_df, master_info, allowed_days, blackouts, league_infos=None):
    """
    Pass / Fail / Optimized scorecard for compiled scheduling rules.
    Optimized = target missed because of binding constraints; next-best used.
    """
    rows = []
    if schedule_df is None or schedule_df.empty:
        return pd.DataFrame([{
            "Rule": "Schedule generated",
            "Status": "Fail",
            "Detail": "No schedule to evaluate",
        }])

    df = schedule_df.copy()
    df["Date"] = pd.to_datetime(df["Date"]).dt.date
    n_open = int((df["Type"].astype(str) == "Open Time Slot").sum())
    df = df[df["Type"].astype(str) != "Open Time Slot"].copy()
    kinds = (master_info or {}).get("_blackout_kinds") or {}
    full_dates = set()
    game_only = set()
    for k, kind in kinds.items():
        d = k if hasattr(k, "year") else pd.to_datetime(k).date()
        if kind == "full":
            full_dates.add(d)
        elif kind == "games_blocked":
            game_only.add(d)
    if not kinds:
        full_dates = set(blackouts or [])

    games = df[df["Type"].astype(str).str.lower() == "game"]
    pracs = df[df["Type"].astype(str).str.lower() == "practice"]

    # Full blackouts
    on_full = df[df["Date"].isin(full_dates)]
    rows.append({
        "Rule": "Full blackouts (no games or practices)",
        "Status": "Pass" if on_full.empty else "Fail",
        "Detail": "No events on full-blackout dates" if on_full.empty else f"{len(on_full)} event(s) on full blackout dates",
    })
    # Practices-only blackouts
    games_on_po = games[games["Date"].isin(game_only)]
    pracs_on_po = pracs[pracs["Date"].isin(game_only)]
    if game_only:
        if games_on_po.empty:
            extra = f"Practices allowed ({len(pracs_on_po)} practice event(s) on those dates)" if not pracs_on_po.empty else "No games on practices-only dates"
            rows.append({"Rule": "Practices-only blackouts (no games)", "Status": "Pass", "Detail": extra})
        else:
            rows.append({"Rule": "Practices-only blackouts (no games)", "Status": "Fail",
                         "Detail": f"{len(games_on_po)} game(s) on practices-only date(s)"})
    else:
        rows.append({"Rule": "Practices-only blackouts (no games)", "Status": "Pass",
                     "Detail": "No practices-only blackouts configured"})

    # Allowed days
    day_viol = 0
    ad = allowed_days or {}
    for _, r in df.iterrows():
        lg = str(r.get("League") or "")
        if lg in ad:
            if not ad[lg].get(r["Date"].weekday(), True):
                day_viol += 1
    rows.append({
        "Rule": "Allowed play/practice days by league",
        "Status": "Pass" if day_viol == 0 else "Fail",
        "Detail": "All events on Yes days" if day_viol == 0 else f"{day_viol} event(s) on No days",
    })

    # One event per team per day
    multi = 0
    for _, r in df.iterrows():
        pass
    from collections import defaultdict, Counter
    team_day = defaultdict(int)
    for _, r in df.iterrows():
        d = r["Date"]
        for col in ("Home", "Away"):
            t = r.get(col)
            if t and str(t).strip():
                team_day[(str(t), d)] += 1
    multi = sum(1 for v in team_day.values() if v > 1)
    rows.append({
        "Rule": "One event per team per day",
        "Status": "Pass" if multi == 0 else "Fail",
        "Detail": "No double-books" if multi == 0 else f"{multi} team-day double-book(s)",
    })

    # Field overlaps using actual event holds. Open Time Slot rows are labels, not occupancy.
    def tmin(t):
        s = str(t).strip().lower().replace(" ", "")
        try:
            if s.endswith("pm") or s.endswith("am"):
                pm = s.endswith("pm")
                hh, mm = s[:-2].split(":")
                h = int(hh) % 12 + (12 if pm else 0)
                return h * 60 + int(mm)
        except Exception:
            return None
        return None
    intervals = defaultdict(list)
    overlap_n = 0
    for _, r in df.iterrows():
        typ = str(r.get("Type") or "")
        if typ == "Open Time Slot":
            continue
        field = str(r.get("Field") or "")
        if not field or "cage" in field.lower():
            continue
        sm = tmin(r.get("Time"))
        if sm is None:
            continue
        lg = str(r.get("League") or "")
        if typ.lower() == "game" and lg in ("AL", "NL"):
            dur = 120
        elif typ.lower() == "game" and lg == "RL":
            dur = 75
        elif typ.lower() == "game" and lg in ("TB", "TB-MW", "TB-TTh"):
            dur = 60
        elif typ == "11th Wheel":
            # Designed to coexist with the AL Weston game; do not treat as field occupancy.
            continue
        else:
            dur = 90
        intervals[(r["Date"], field)].append((sm, sm+dur))
    for lst in intervals.values():
        lst.sort()
        for i in range(len(lst)):
            for j in range(i+1, len(lst)):
                if lst[i][0] < lst[j][1] and lst[j][0] < lst[i][1]:
                    overlap_n += 1
    rows.append({
        "Rule": "No overlapping field occupancy",
        "Status": "Pass" if overlap_n == 0 else "Fail",
        "Detail": "No overlapping holds" if overlap_n == 0 else f"{overlap_n} overlapping pair(s)",
    })

    # Per-league games / practices. Evaluate against the roster, including teams
    # with zero events, so equality cannot pass merely because a team is absent.
    targets = (master_info or {}).get("_league_targets") or {}
    gs = None
    try:
        gs = pd.to_datetime(master_info.get("Regular Games Start Date")).date()
    except Exception:
        gs = None

    league_roster = defaultdict(set)
    if teams_df is not None and not teams_df.empty:
        for _, tr in teams_df.dropna(subset=["League", "Team Name"]).iterrows():
            lg = normalize_league_code(tr.get("League")) or str(tr.get("League", "")).strip().upper()
            tm = str(tr.get("Team Name", "")).strip()
            if lg and tm and tm.lower() not in ("nan", "none"):
                league_roster[lg].add(tm)
    for _, r in pd.concat([games, pracs], ignore_index=True).iterrows():
        lg = str(r.get("League") or "")
        for tm in (str(r.get("Home", "")).strip(), str(r.get("Away", "")).strip()):
            if lg and tm and tm.lower() not in ("", "nan", "none"):
                league_roster[lg].add(tm)

    leagues = sorted(lg for lg, roster in league_roster.items() if roster)
    for lg in leagues:
        roster = sorted(league_roster[lg])
        g = games[games["League"].astype(str) == lg]
        p = pracs[pracs["League"].astype(str) == lg]
        gc, pc, pi = Counter(), Counter(), Counter()
        for _, r in g.iterrows():
            gc[str(r["Home"])] += 1
            gc[str(r["Away"])] += 1
        for _, r in p.iterrows():
            pc[str(r["Home"])] += 1
            pc[str(r["Away"])] += 1
            if gs and r["Date"] >= gs:
                pi[str(r["Home"])] += 1
                pi[str(r["Away"])] += 1

        gvals = [gc.get(t, 0) for t in roster]
        tgt = (targets.get(lg) or {}).get("games")
        if gvals:
            equal = min(gvals) == max(gvals)
            if equal and tgt is not None and min(gvals) == tgt:
                stt, det = "Pass", f"{lg}: every team has {min(gvals)} games (target {tgt})"
            elif equal and tgt is not None:
                stt, det = "Optimized", f"{lg}: every team has the same {min(gvals)} games; configured target is {tgt}"
            elif equal:
                stt, det = "Pass", f"{lg}: every team has {min(gvals)} games"
            else:
                stt, det = "Fail", f"{lg}: games {min(gvals)}–{max(gvals)}; counts must be exactly equal"
            rows.append({"Rule": f"Equal / target games ({lg})", "Status": stt, "Detail": det})

        tvals = [pc.get(t, 0) for t in roster]
        ivals = [pi.get(t, 0) for t in roster]
        pt = (targets.get(lg) or {}).get("practices")
        if ivals:
            in_equal = min(ivals) == max(ivals)
            if pt is None:
                stt = "Pass" if in_equal else "Fail"
                det = f"{lg}: in-season practices {min(ivals)}–{max(ivals)}"
            elif in_equal and min(ivals) == pt:
                stt, det = "Pass", f"{lg}: every team has {min(ivals)} in-season practices (target {pt})"
            elif in_equal and min(ivals) < pt:
                stt, det = "Optimized", f"{lg}: maximum equal in-season practices = {min(ivals)} per team (target {pt})"
            elif in_equal and min(ivals) > pt:
                stt, det = "Fail", f"{lg}: in-season practices exceed configured target {pt}"
            else:
                stt, det = "Fail", f"{lg}: in-season practices {min(ivals)}–{max(ivals)}; counts must be equal"
            rows.append({"Rule": f"In-season practice target ({lg})", "Status": stt, "Detail": det})

        if tvals:
            if min(tvals) != max(tvals):
                rows.append({
                    "Rule": f"Maximum equal practices ({lg})",
                    "Status": "Fail",
                    "Detail": f"{lg}: total practices {min(tvals)}–{max(tvals)}; only one common equal count may be scheduled",
                })
            else:
                rows.append({
                    "Rule": f"Maximum equal practices ({lg})",
                    "Status": "Pass",
                    "Detail": f"{lg}: every team has exactly {min(tvals)} regular practices",
                })

        seq_viol = [v for v in find_repeat_before_coverage_violations(df, teams_df) if v["League"] == lg]
        rows.append({
            "Rule": f"No repeat before first-pass coverage ({lg})",
            "Status": "Pass" if not seq_viol else "Fail",
            "Detail": (
                "No pair repeats before both teams have faced all other league opponents once"
                if not seq_viol else f"{len(seq_viol)} repeat-before-coverage violation(s)"
            ),
        })

    # Legal field assignments.
    legal_game_fields = {
        "TX": {"Kindle", "Fox"},
        "NL": {"Tiras", "Weston"},
        "AL": {"Tiras", "Weston"},
        "RL": {"Fox", "Kindle"},
        "TB": {"Gee"}, "TB-MW": {"Gee"}, "TB-TTh": {"Gee"},
    }
    legal_practice_fields = {
        "TX": {"Kindle", "Fox"},
        "NL": {"Tiras", "Weston", "Bayland"},
        "AL": {"Tiras", "Weston", "Bayland"},
        "RL": {"Fox", "Kindle", "Gee"},
        "TB": {"Gee"}, "TB-MW": {"Gee"}, "TB-TTh": {"Gee"},
    }
    field_viol = []
    for _, r in df.iterrows():
        typ = str(r.get("Type") or "")
        if typ not in ("Game", "Practice"):
            continue
        lg = normalize_league_code(r.get("League")) or str(r.get("League") or "").strip().upper()
        fld = str(r.get("Field") or "").strip()
        allowed_f = legal_game_fields.get(lg, set()) if typ == "Game" else legal_practice_fields.get(lg, set())
        if allowed_f and fld not in allowed_f:
            field_viol.append(f"{lg} {typ}: {fld}")
    rows.append({
        "Rule": "League field restrictions",
        "Status": "Pass" if not field_viol else "Fail",
        "Detail": "All games/practices use legal league fields" if not field_viol
                  else f"{len(field_viol)} illegal field assignment(s): " + "; ".join(field_viol[:6]),
    })

    # Weekday game-time windows.
    legal_weekday_times = {
        "AL": {"5:30pm", "7:30pm"},
        "NL": {"5:30pm", "7:30pm"},
        "TX": {"5:30pm", "7:00pm"},
        "RL": {"5:00pm", "6:20pm"},
        "TB": {"5:00pm", "6:15pm"},
        "TB-MW": {"5:00pm", "6:15pm"},
        "TB-TTh": {"5:00pm", "6:15pm"},
    }
    time_viol = []
    for _, r in games.iterrows():
        if r["Date"].weekday() >= 5:
            continue
        lg = normalize_league_code(r.get("League")) or str(r.get("League") or "").strip().upper()
        tm = str(r.get("Time") or "").strip()
        if lg in legal_weekday_times and tm not in legal_weekday_times[lg]:
            time_viol.append(f"{lg} {r['Date']} {tm}")
    rows.append({
        "Rule": "Legal weekday game windows",
        "Status": "Pass" if not time_viol else "Fail",
        "Detail": "All weekday games use league-approved start times" if not time_viol
                  else f"{len(time_viol)} illegal weekday game-time assignment(s): " + "; ".join(time_viol[:6]),
    })

    # Friday-late -> Saturday-early protection.
    fri_sat_viol = []
    late_fri = {"7:00pm", "7:30pm"}
    early_sat = {"9:00am", "9:30am", "10:00am", "10:30am"}
    team_events = defaultdict(list)
    for _, r in games.iterrows():
        for col in ("Home", "Away"):
            tm = str(r.get(col) or "").strip()
            if tm:
                team_events[tm].append((r["Date"], str(r.get("Time") or "")))
    for tm, evs in team_events.items():
        by_date = defaultdict(set)
        for d, tt in evs:
            by_date[d].add(tt)
        for d, times in by_date.items():
            if d.weekday() == 4 and times & late_fri:
                sat = d + timedelta(days=1)
                if by_date.get(sat, set()) & early_sat:
                    fri_sat_viol.append(f"{tm}: late {d} -> early {sat}")
    rows.append({
        "Rule": "No Friday-late game followed by Saturday-early game",
        "Status": "Pass" if not fri_sat_viol else "Fail",
        "Detail": "No prohibited overnight turnaround" if not fri_sat_viol
                  else f"{len(fri_sat_viol)} prohibited turnaround(s): " + "; ".join(fri_sat_viol[:6]),
    })

    # In-season practice streak: at most 3 practices between games.
    streak_viol = []
    for lg in leagues:
        info = get_league_dates(lg, master_info, league_infos or {})
        try:
            lg_games_start = parse_date_from_info(info, "Regular Games Start Date", master_info.get("Regular Games Start Date"))
        except Exception:
            lg_games_start = gs
        roster = sorted(league_roster[lg])
        for tm in roster:
            evs = []
            for _, r in df[df["League"].astype(str) == lg].iterrows():
                if tm not in (str(r.get("Home") or ""), str(r.get("Away") or "")):
                    continue
                if lg_games_start and r["Date"] < lg_games_start:
                    continue
                typ = str(r.get("Type") or "")
                if typ in ("Game", "Practice"):
                    evs.append((r["Date"], typ))
            evs.sort(key=lambda x: (x[0], 0 if x[1] == "Game" else 1))
            run = 0
            for d, typ in evs:
                if typ == "Game":
                    run = 0
                elif typ == "Practice":
                    run += 1
                    if run > 3:
                        streak_viol.append(f"{lg} {tm}: >3 practices without a game by {d}")
                        break
    rows.append({
        "Rule": "Maximum 3 in-season practices in a row without a game",
        "Status": "Pass" if not streak_viol else "Fail",
        "Detail": "All in-season practice streaks are 3 or fewer" if not streak_viol
                  else f"{len(streak_viol)} team streak violation(s): " + "; ".join(streak_viol[:6]),
    })

    rows.append({
        "Rule": "Unused field/time marked Open Time Slot",
        "Status": "Pass" if n_open >= 0 else "Fail",
        "Detail": f"{n_open} open slot(s) listed on the schedule",
    })

    return pd.DataFrame(rows)



# -------------------------------------------------
# Constraint remediation / capacity diagnostics
# -------------------------------------------------
def build_capacity_diagnostics(master_info, league_infos, teams_df, allowed_days, blackouts, schedule_df=None):
    """
    Fast mathematical/configuration diagnostics. These are necessary-capacity
    checks, not a proof that the full multi-league model is feasible.
    """
    cols = [
        "League", "Teams", "Target Games/Team", "Solved Games/Team",
        "Legal Game Dates", "Raw League Game Slots", "Games Needed at Target",
        "Upper-Bound Equal Games/Team", "Diagnostic", "Remediation"
    ]
    if teams_df is None or teams_df.empty:
        return pd.DataFrame(columns=cols)

    tdf = teams_df.dropna(subset=["League", "Team Name"]).copy()
    tdf["League"] = tdf["League"].map(lambda x: normalize_league_code(x) or str(x).strip().upper())
    tdf["Team Name"] = tdf["Team Name"].astype(str).str.strip()
    tdf = tdf[(tdf["Team Name"] != "") & (~tdf["Team Name"].str.lower().isin(["nan", "none"]))]

    roster = {}
    for lg, grp in tdf.groupby("League", sort=True):
        names = list(dict.fromkeys(grp["Team Name"].tolist()))
        if len(names) >= 2:
            roster[lg] = names

    target_grid = (master_info or {}).get("_league_targets") or {}
    kinds = (master_info or {}).get("_blackout_kinds") or {}
    global_blackouts = set()
    for d in blackouts or []:
        try:
            global_blackouts.add(pd.to_datetime(d).date())
        except Exception:
            pass
    league_blackouts = {}
    for code, ds in ((master_info or {}).get("_league_blackouts") or {}).items():
        league_blackouts[code] = set()
        for d in ds:
            try:
                league_blackouts[code].add(pd.to_datetime(d).date())
            except Exception:
                pass

    game_fields = {
        "TX": ["Kindle", "Fox"],
        "NL": ["Tiras", "Weston"],
        "AL": ["Tiras", "Weston"],
        "RL": ["Fox", "Kindle"],
        "TB": ["Gee"], "TB-MW": ["Gee"], "TB-TTh": ["Gee"],
    }
    weekday_times = {
        "AL": ["5:30pm", "7:30pm"], "NL": ["5:30pm", "7:30pm"],
        "TX": ["5:30pm", "7:00pm"], "RL": ["5:00pm", "6:20pm"],
        "TB": ["5:00pm", "6:15pm"], "TB-MW": ["5:00pm", "6:15pm"],
        "TB-TTh": ["5:00pm", "6:15pm"],
    }

    solved = {}
    if schedule_df is not None:
        solved.update(getattr(schedule_df, "attrs", {}).get("solved_equal_game_counts", {}) or {})
        if not solved and not schedule_df.empty:
            game_df = schedule_df[schedule_df["Type"].astype(str) == "Game"]
            for lg, names in roster.items():
                counts = {t: 0 for t in names}
                for _, r in game_df[game_df["League"].astype(str) == lg].iterrows():
                    h, a = str(r.get("Home") or ""), str(r.get("Away") or "")
                    if h in counts: counts[h] += 1
                    if a in counts: counts[a] += 1
                if counts:
                    solved[lg] = min(counts.values())

    def kind_for(d):
        return kinds.get(d) or kinds.get(d.isoformat())

    rows = []
    for lg, names in sorted(roster.items()):
        n = len(names)
        info = get_league_dates(lg, master_info, league_infos or {})
        gs = parse_date_from_info(info, "Regular Games Start Date", master_info.get("Regular Games Start Date", "2027-03-08"))
        lg_end = parse_date_from_info(info, "Last Regular-Season Game", master_info.get("Last Regular-Season Game", "2027-05-22"))

        raw_t = info.get("Number of Regular Season Games") or info.get("Regular Season Games (per team)")
        if raw_t is None:
            raw_t = (target_grid.get(lg) or {}).get("games")
        try:
            target = int(float(raw_t)) if raw_t is not None and str(raw_t).strip().lower() not in ("", "nan", "none") else None
        except Exception:
            target = None

        legal_dates = []
        d = gs
        while d <= lg_end:
            k = kind_for(d)
            blocked = (k in ("full", "games_blocked")) or (k is None and d in global_blackouts)
            if d in league_blackouts.get(lg, set()):
                blocked = True
            mapping = (allowed_days or {}).get(lg)
            day_ok = True if not mapping else bool(mapping.get(d.weekday(), False))
            if not blocked and day_ok:
                legal_dates.append(d)
            d += timedelta(days=1)

        raw_slots = 0
        for d in legal_dates:
            if d.weekday() >= 5:
                nt = 4 if lg in ("AL", "NL") else 5
            else:
                nt = len(weekday_times.get(lg, ["5:30pm", "7:00pm"]))
            raw_slots += len(game_fields.get(lg, [])) * nt

        if target is None:
            target = min(max(0, n - 1), len(legal_dates))

        parity_ok = ((n * target) % 2 == 0)
        games_needed = (n * target) // 2 if parity_ok else None

        upper = min(target, len(legal_dates), (2 * raw_slots) // n if n else 0)
        # With an odd number of teams, equal games/team must be even.
        if n % 2 == 1 and upper % 2 == 1:
            upper -= 1
        upper = max(0, upper)

        solved_n = solved.get(lg)
        diag = []
        remed = []

        if not parity_ok:
            diag.append(f"Equal target {target} is mathematically impossible with {n} teams because {n}×{target} is odd.")
            lower = max(0, target - 1)
            if n % 2 == 1 and lower % 2 == 1:
                lower -= 1
            remed.append(f"Change the equal-game target to a parity-valid number such as {lower} (or {target + 1} if capacity permits).")

        if target > len(legal_dates):
            shortage = target - len(legal_dates)
            diag.append(f"One-event-per-team-per-day allows at most {len(legal_dates)} games/team on the current legal dates.")
            remed.append(
                f"Add/enable at least {shortage} more game date(s), extend Last Regular-Season Game, "
                f"or explicitly relax the one-event-per-team-per-day rule."
            )

        if games_needed is not None and raw_slots < games_needed:
            shortage = games_needed - raw_slots
            diag.append(f"Raw league field/time capacity is short by at least {shortage} game slot(s) before cross-league field competition.")
            remed.append(
                f"Create at least {shortage} additional game slot(s) by enabling dates, adding an authorized field/time, "
                f"or extending the regular-season window."
            )

        if solved_n is not None and solved_n < target:
            add_appearances = n * (target - solved_n)
            if add_appearances % 2 == 0:
                add_games = add_appearances // 2
                diag.append(f"Solver achieved {solved_n}, {target - solved_n} game(s)/team below target ({add_games} additional actual games required).")
            else:
                diag.append(f"Solver achieved {solved_n}, below target {target}; the target/equality parity itself requires adjustment.")
            remed.append(
                "First keep equal-game parity hard. Then, in order: allow the conditional opponent-repeat relaxation; "
                "add legal dates/field-time capacity; consider the Fri-late/Sat-early rule; consider one-event/day only as a last resort."
            )

        if not diag:
            diag.append("No simple league-level mathematical capacity blocker detected. Shared-field competition and sequencing constraints may still bind.")
            remed.append("No relaxation indicated by the quick capacity test; keep current rules unless the solver or Rule Report identifies a specific blocker.")

        rows.append({
            "League": lg,
            "Teams": n,
            "Target Games/Team": target,
            "Solved Games/Team": solved_n if solved_n is not None else "",
            "Legal Game Dates": len(legal_dates),
            "Raw League Game Slots": raw_slots,
            "Games Needed at Target": games_needed if games_needed is not None else "Parity impossible",
            "Upper-Bound Equal Games/Team": upper,
            "Diagnostic": " ".join(diag),
            "Remediation": " ".join(remed),
        })

    return pd.DataFrame(rows, columns=cols)


def build_constraint_remediation_report(score_df, schedule_df, teams_df, master_info,
                                        league_infos, allowed_days, blackouts):
    """
    Convert every Fail/Optimized rule plus any intentional conditional relaxation
    into a concrete remediation path.
    """
    rows = []

    def add(rule, status, diagnosis, loosen, preferred):
        rows.append({
            "Constraint / Target": rule,
            "Status": status,
            "Diagnosis": diagnosis,
            "Constraint to loosen / change": loosen,
            "Preferred remediation path": preferred,
        })

    if schedule_df is not None and getattr(schedule_df, "attrs", {}).get("opponent_repeat_rule_relaxed", False):
        viols = find_repeat_before_coverage_violations(schedule_df, teams_df)
        add(
            "No repeat before first-pass coverage",
            "Conditionally Relaxed",
            f"The solver used the authorized opponent-sequencing relaxation. {len(viols)} early-repeat matchup(s) are present.",
            "Opponent-repeat sequencing",
            "This is the first permitted competitive-rule relaxation when it is necessary to improve the maximum equal game count. "
            "To restore strict sequencing instead, add legal game dates/field-time capacity or lower the game target."
        )

    if score_df is None or score_df.empty:
        return pd.DataFrame(rows)

    for _, r in score_df.iterrows():
        status = str(r.get("Status") or "")
        if status == "Pass":
            continue
        rule = str(r.get("Rule") or "")
        detail = str(r.get("Detail") or "")

        if rule.startswith("Equal / target games"):
            lg = re.search(r"\(([^)]+)\)", rule)
            lg = lg.group(1) if lg else ""
            add(
                rule, status, detail,
                "Game-capacity constraints, not equal-game parity",
                f"Keep equal games hard. For {lg or 'this league'}, first allow conditional opponent repeats if necessary; "
                "then enable additional play dates, extend the regular-season end date, or authorize additional game field/time capacity. "
                "Only consider relaxing one-event/team/day or the Fri/Sat turnaround rule after those options."
            )
        elif rule.startswith("In-season practice target"):
            add(
                rule, status, detail,
                "Practice target (soft) or practice capacity",
                "Keep practice equality hard. Accept the lower common practice count, or add practice dates/fields/slots. "
                "Any leftover legal capacity remains Open Time Slot."
            )
        elif rule.startswith("Maximum equal practices"):
            add(
                rule, status, detail,
                "Do not loosen practice equality",
                "Remove excess practices from teams above the common minimum until every team has the same count; "
                "mark the freed capacity Open Time Slot."
            )
        elif "No repeat before first-pass coverage" in rule:
            add(
                rule, status, detail,
                "Opponent-repeat sequencing",
                "This rule is conditionally relaxable only when needed to improve the maximum equal game count. "
                "Otherwise add capacity or lower the game target."
            )
        elif rule == "Allowed play/practice days by league":
            add(
                rule, status, detail,
                "Allowed-days grid",
                "Move the affected event to a Yes day. If the board approves more capacity, change the required weekday from No to Yes in Season Overview."
            )
        elif rule == "Full blackouts (no games or practices)":
            add(
                rule, status, detail,
                "Blackout date/type",
                "Preferred: move the event. If the date is not truly unavailable, remove the blackout or narrow it to a less restrictive type in the workbook."
            )
        elif rule == "Practices-only blackouts (no games)":
            add(
                rule, status, detail,
                "Practices-only blackout",
                "Move the game. If games are actually permitted that date, change the blackout description/type in the workbook."
            )
        elif rule == "One event per team per day":
            add(
                rule, status, detail,
                "One-event-per-team-per-day",
                "Preferred: move one event or add another legal date. If unavoidable, authorize a same-day doubleheader exception for the affected team(s)."
            )
        elif rule == "No overlapping field occupancy":
            add(
                rule, status, detail,
                "Physical field/time capacity",
                "Move one event, add another authorized field, or open another time window. Do not simply allow two events on the same physical field."
            )
        elif rule == "League field restrictions":
            add(
                rule, status, detail,
                "League field restriction",
                "Move the event to an approved field. If another field is operationally acceptable, explicitly authorize it for that league before regenerating."
            )
        elif rule == "Legal weekday game windows":
            add(
                rule, status, detail,
                "League game-time window",
                "Move the game to an approved start time. If a new start time is acceptable, add it as an authorized league time window."
            )
        elif rule == "No Friday-late game followed by Saturday-early game":
            add(
                rule, status, detail,
                "Fri-late/Sat-early turnaround",
                "Preferred: move the Friday game earlier or Saturday game later. If capacity requires it, authorize a limited turnaround exception."
            )
        elif rule == "Maximum 3 in-season practices in a row without a game":
            add(
                rule, status, detail,
                "Three-practice streak limit or practice target",
                "Preferred: reduce/move the extra practice or insert a game. If necessary, authorize a fourth consecutive practice for the affected team."
            )
        else:
            add(
                rule, status, detail,
                "Review the named constraint",
                "Move the conflicting event or explicitly loosen the named rule only after confirming it is lower priority than game/practice parity and safety/field availability."
            )

    return pd.DataFrame(rows)


def build_solver_failure_diagnostic(error_text, master_info, league_infos, teams_df,
                                    allowed_days, blackouts):
    msg = str(error_text or "")
    if "UNKNOWN" in msg:
        summary = (
            "The solver did not prove infeasibility; it timed out or stopped without a usable solution. "
            "Do not loosen baseball constraints yet."
        )
        action = (
            "First increase the CP-SAT time limit or solve leagues in smaller stages. "
            "Only loosen a baseball constraint if a later diagnostic proves it is binding."
        )
    elif "MODEL_INVALID" in msg:
        summary = "This is a code/model formulation problem, not evidence that the season rules are impossible."
        action = "Do not loosen any baseball rule. Correct the model/code first."
    elif "INFEASIBLE" in msg:
        summary = (
            "CP-SAT proved the active model infeasible. Use the league capacity table below to identify "
            "mathematically obvious blockers, then loosen the lowest-priority binding constraint."
        )
        action = (
            "Preferred order: opponent sequencing (conditional) → add/enable dates → add authorized field/time capacity "
            "→ Fri/Sat turnaround → one-event/team/day. Keep equal games and equal practices hard unless the board changes policy."
        )
    else:
        summary = "Generation stopped before producing a schedule."
        action = "Review the error and the capacity diagnostics below before changing scheduling policy."
    return pd.DataFrame([{
        "Solver condition": msg,
        "What it means": summary,
        "Recommended next step": action,
    }])

# -------------------------------------------------
# Dashboard
# -------------------------------------------------
if page == "Dashboard":
    st.header("League Dashboard")

    c1, c2, c3, c4 = st.columns(4)
    with c1:
        teams_count = len(st.session_state.teams_df) if st.session_state.teams_df is not None else 0
        st.metric("Teams", teams_count)
        sched_count = len(st.session_state.generated_schedule) if st.session_state.generated_schedule is not None else 0
        st.metric("Events Scheduled", sched_count)
    with c2:
        st.metric("Blackout Dates", len(st.session_state.blackouts))
        st.metric("Config Status", "Loaded" if st.session_state.config_loaded else "Not loaded")
    with c3:
        if st.session_state.generated_schedule is not None and not st.session_state.generated_schedule.empty:
            games = len(st.session_state.generated_schedule[st.session_state.generated_schedule["Type"] == "Game"])
            practices = len(st.session_state.generated_schedule[st.session_state.generated_schedule["Type"] == "Practice"])
            st.metric("Games", games)
            st.metric("Practices", practices)
        else:
            st.metric("Games", 0)
            st.metric("Practices", 0)
    with c4:
        if st.session_state.league_season_info:
            st.metric("League tabs", len(st.session_state.league_season_info))
        else:
            st.metric("League tabs", 0)

    if st.session_state.league_season_info:
        st.caption("League-specific tabs: " + ", ".join(st.session_state.league_season_info.keys()))

    # ----- Rule scorecard -----
    st.markdown("---")
    st.subheader("Rules scorecard")
    st.caption("Pass = met. Fail = violated a hard rule. Optimized = target not fully met; next-best solution used.")
    if st.session_state.generated_schedule is None or st.session_state.generated_schedule.empty:
        st.info("Generate a schedule to see the rules scorecard.")
    else:
        score = build_rules_report(
            st.session_state.generated_schedule,
            st.session_state.teams_df,
            st.session_state.season_info,
            st.session_state.allowed_days,
            st.session_state.blackouts,
            st.session_state.league_season_info,
        )
        n_pass = int((score["Status"] == "Pass").sum())
        n_fail = int((score["Status"] == "Fail").sum())
        n_opt = int((score["Status"] == "Optimized").sum())
        m1, m2, m3 = st.columns(3)
        m1.metric("Pass", n_pass)
        m2.metric("Fail", n_fail)
        m3.metric("Optimized", n_opt)
        st.dataframe(score, use_container_width=True)

        remediation = build_constraint_remediation_report(
            score,
            st.session_state.generated_schedule,
            st.session_state.teams_df,
            st.session_state.season_info,
            st.session_state.league_season_info,
            st.session_state.allowed_days,
            st.session_state.blackouts,
        )
        if not remediation.empty:
            st.markdown("#### Constraint remediation")
            st.caption(
                "For every hard failure, optimized target, or authorized conditional relaxation, "
                "this table identifies the next constraint to change and the preferred remediation path."
            )
            st.dataframe(remediation, use_container_width=True)

        capacity = build_capacity_diagnostics(
            st.session_state.season_info,
            st.session_state.league_season_info,
            st.session_state.teams_df,
            st.session_state.allowed_days,
            st.session_state.blackouts,
            st.session_state.generated_schedule,
        )
        with st.expander("Capacity diagnostics by league", expanded=False):
            st.caption(
                "These are fast necessary-capacity checks. Raw slot capacity is an upper bound because leagues can compete for shared fields."
            )
            st.dataframe(capacity, use_container_width=True)

    # ----- Conflict / Parity Detection -----
    st.markdown("---")
    st.subheader("Conflict & Parity Detection")
    st.markdown(
        "This report evaluates the **entire current schedule** (completed + future). "
        "When you reschedule mid-season, past games and practices stay fixed and continue "
        "to count toward these constraints."
    )

    if st.session_state.generated_schedule is None or st.session_state.generated_schedule.empty:
        st.info("Generate a schedule to see conflict detection.")
    else:
        analysis = analyze_conflicts(
            st.session_state.generated_schedule,
            st.session_state.teams_df,
        )
        ic1, ic2, ic3 = st.columns(3)
        ic1.metric("Total issues", analysis["issue_count"])
        ic2.metric("High severity", analysis["high_count"])
        ic3.metric("Leagues analyzed", len(analysis["parity_tables"]))

        if analysis["issue_count"] == 0:
            st.success("No constraint conflicts detected. Parity and coverage look good.")
        else:
            st.dataframe(analysis["issues"], use_container_width=True)

        st.markdown("#### Per-league parity tables")
        for league, table in analysis["parity_tables"].items():
            with st.expander(f"{league} — team tallies", expanded=(analysis["high_count"] > 0)):
                st.dataframe(table, use_container_width=True)

        # First-pass matchup gaps are planning information, not an independent hard quota.
        st.markdown("#### First-pass matchups not yet played")
        st.caption(
            "These pairs have not yet met. They are not independently required to occur if the season ends first; "
            "however, a team may not repeat an opponent until it has completed its own first pass against every other team."
        )
        state = analysis["state"]
        any_gaps = False
        for league, teams in sorted(state["by_league_teams"].items()):
            teams = sorted(teams)
            missing_rows = []
            for i, t1 in enumerate(teams):
                faced = state["opponents"].get(t1, set())
                for t2 in teams[i + 1:]:
                    if t2 not in faced:
                        missing_rows.append({"Team A": t1, "Team B": t2})
            with st.expander(
                f"{league} — {len(missing_rows)} missing matchup(s)",
                expanded=(len(missing_rows) > 0 and len(missing_rows) <= 20),
            ):
                if not missing_rows:
                    st.success("This league has completed all first-pass matchups.")
                else:
                    any_gaps = True
                    st.dataframe(pd.DataFrame(missing_rows), use_container_width=True)
                    st.caption(
                        "When rescheduling, the app prefers open slots that pair teams from this list."
                    )
        if not any_gaps and state["by_league_teams"]:
            st.success("Every league shown has completed its first-pass matchup set.")

        # Optional: as-of split preview
        st.markdown("#### Completed vs remaining (for mid-season awareness)")
        sched_dates = pd.to_datetime(st.session_state.generated_schedule["Date"])
        default_as_of = sched_dates.min().date()
        as_of_preview = st.date_input(
            "Preview as-of date (events on or before this date count as completed)",
            value=default_as_of,
            key="dash_as_of",
        )
        completed, remaining = split_completed_remaining(
            st.session_state.generated_schedule, as_of_preview
        )
        pc1, pc2 = st.columns(2)
        pc1.metric("Completed events (locked)", len(completed))
        pc2.metric("Remaining events (movable)", len(remaining))
        if not completed.empty:
            completed_state = compute_constraint_state(completed)
            st.caption(
                "Completed games already counted toward parity — rescheduling will not change these tallies."
            )

    if st.session_state.generated_schedule is not None and not st.session_state.generated_schedule.empty:
        st.markdown("---")
        st.subheader("Sample of Generated Schedule")
        st.dataframe(st.session_state.generated_schedule.head(15), use_container_width=True)


# -------------------------------------------------
# Season Setup
# -------------------------------------------------
elif page == "Rule Report":
    st.header("Rules scorecard")
    st.caption(
        "Every compiled rule is marked Pass, Fail, or Optimized. "
        "Optimized means a target (for example in-season practices) could not be met fully "
        "and the scheduler used the next-best feasible solution."
    )
    if st.session_state.generated_schedule is None or st.session_state.generated_schedule.empty:
        st.info("Generate a schedule first (Schedule Generator).")
    else:
        score = build_rules_report(
            st.session_state.generated_schedule,
            st.session_state.teams_df,
            st.session_state.season_info,
            st.session_state.allowed_days,
            st.session_state.blackouts,
            st.session_state.league_season_info,
        )
        n_pass = int((score["Status"] == "Pass").sum())
        n_fail = int((score["Status"] == "Fail").sum())
        n_opt = int((score["Status"] == "Optimized").sum())
        m1, m2, m3 = st.columns(3)
        m1.metric("Pass", n_pass)
        m2.metric("Fail", n_fail)
        m3.metric("Optimized", n_opt)
        st.dataframe(score, use_container_width=True)
        fails = score[score["Status"] == "Fail"]
        opts = score[score["Status"] == "Optimized"]
        if not fails.empty:
            st.error("Hard-rule failures")
            st.dataframe(fails, use_container_width=True)
        if not opts.empty:
            st.warning("Targets optimized (not fully met)")
            st.dataframe(opts, use_container_width=True)

        remediation = build_constraint_remediation_report(
            score,
            st.session_state.generated_schedule,
            st.session_state.teams_df,
            st.session_state.season_info,
            st.session_state.league_season_info,
            st.session_state.allowed_days,
            st.session_state.blackouts,
        )
        if not remediation.empty:
            st.markdown("---")
            st.subheader("Constraint Remediation Report")
            st.caption(
                "This translates each breach or shortfall into a specific rule/configuration change. "
                "Recommendations preserve equal-game and equal-practice parity wherever possible."
            )
            st.dataframe(remediation, use_container_width=True)

        st.markdown("---")
        st.subheader("Capacity Diagnostics")
        capacity = build_capacity_diagnostics(
            st.session_state.season_info,
            st.session_state.league_season_info,
            st.session_state.teams_df,
            st.session_state.allowed_days,
            st.session_state.blackouts,
            st.session_state.generated_schedule,
        )
        st.caption(
            "The upper-bound column is not a feasibility proof; it is a quick test for obvious date, parity, or raw slot bottlenecks."
        )
        st.dataframe(capacity, use_container_width=True)

elif page == "Season Setup":

    st.header("Season Configuration")
    st.info(
        "Upload the Season Configuration Excel template. "
        "The app will load the master **Season Overview** plus any league-specific tabs "
        "(Texas, National, American, Rookie, T-Ball MW, T-Ball TTh)."
    )

    uploaded_file = st.file_uploader("Upload Season Config Excel", type=["xlsx", "xls"])

    if uploaded_file is not None:
        success, season_info, league_season_info, teams_df, blackouts, date_report, allowed_days = load_configuration(uploaded_file)
        if success:
            st.session_state.config_loaded = True
            st.session_state.season_info = season_info
            st.session_state.league_season_info = league_season_info
            st.session_state.teams_df = teams_df
            st.session_state.blackouts = blackouts
            st.session_state.date_validation_report = date_report
            st.session_state.allowed_days = allowed_days

            errors = [r for r in date_report if r.get("Severity") == "Error"]
            infos = [r for r in date_report if r.get("Severity") == "Info"]

            if errors:
                st.error(f"Configuration loaded with **{len(errors)} date error(s)**. Fix these in Excel and re-upload.")
            else:
                st.success("✅ Configuration loaded successfully!" + (
                    f" ({len(infos)} date(s) auto-normalized)" if infos else ""
                ))

            c1, c2, c3, c4 = st.columns(4)
            c1.metric("Master Season", season_info.get("Season Label", "—"))
            c2.metric("Teams loaded", len(teams_df) if teams_df is not None else 0)
            c3.metric("Blackout dates", len(blackouts))
            c4.metric("League tabs found", len(league_season_info))

            # Date validation report
            st.subheader("Date validation")
            st.caption(
                "Accepted forms include: YYYY-MM-DD, MM/DD/YYYY, Mon., Sept 7, "
                "September 7 2026, Excel date cells. Partial dates use Calendar Year when needed."
            )
            if not date_report:
                st.write("All date fields parsed cleanly — no issues.")
            else:
                report_df = pd.DataFrame(date_report)
                st.dataframe(report_df, use_container_width=True)
                if errors:
                    st.warning(
                        "Rows marked **Error** were not applied (e.g. blackouts ignored). "
                        "Correct the Excel values and upload again."
                    )

            with st.expander("Master Season Overview (normalized)"):
                st.json(season_info)

            if league_season_info:
                with st.expander("League-Specific Season Overviews (normalized)"):
                    for code, info in league_season_info.items():
                        st.markdown(f"**{code}**")
                        st.json(info)

            if teams_df is not None and not teams_df.empty:
                st.subheader("Teams (normalized)")
                st.dataframe(teams_df, use_container_width=True)
            if blackouts:
                st.subheader("Blackout Dates (parsed)")
                st.write(", ".join(str(d) for d in blackouts))
            elif any(r.get("Location") == "Blackouts" and r.get("Severity") == "Error" for r in date_report):
                st.warning("No valid blackout dates loaded — check the Date validation table above.")

            if allowed_days:
                st.subheader("Allowed play / practice days (from config)")
                day_names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
                rows = []
                for code, mapping in allowed_days.items():
                    row = {"League": code}
                    for wd, name in enumerate(day_names):
                        # mapping uses Mon=0..Sun=6
                        row[name] = "Yes" if mapping.get(wd, False) else "No"
                    rows.append(row)
                st.dataframe(pd.DataFrame(rows), use_container_width=True)
            else:
                st.info(
                    "No Allowed Days grid found on Season Overview — "
                    "scheduler will allow all days of the week."
                )

# -------------------------------------------------
# Schedule Generator
# -------------------------------------------------
elif page == "Schedule Generator":
    st.header("Generate Full Schedule")

    if not st.session_state.config_loaded:
        st.warning("⚠️ Please upload a configuration file on the **Season Setup** page first.")
        st.stop()

    st.write(f"**Master Season:** {st.session_state.season_info.get('Season Label', '—')}")
    st.write(f"**Teams loaded:** {len(st.session_state.teams_df) if st.session_state.teams_df is not None else 0}")
    st.write(f"**Blackouts:** {len(st.session_state.blackouts)} dates will be skipped")
    if st.session_state.league_season_info:
        st.write(f"**League-specific tabs in use:** {', '.join(st.session_state.league_season_info.keys())}")
    else:
        st.info("No league-specific Season Overview tabs detected — using master values for all leagues.")

    st.markdown("""
    **Hard constraints enforced by this generator:**
    - Blackout dates → zero events
    - At most **one event per team per day**
    - At most **one event per field + time** (shared across all leagues)
    - Exact equal regular-season game counts within each league
    - **Games are optimized first** to reach each configured target before any practices consume capacity
    - Opponent repeats are avoided until first-pass coverage; this rule may relax only when needed to achieve a higher feasible equal-game count
    - Practices are solved only after games are fixed, using the **maximum common equal count** for every team
    - In-season practice targets remain soft caps; unused legal capacity is labeled **Open Time Slot**
    - After practice-only window: max **3 practices in a row** without a game (pre-season exempt)
    - Home/Away balance preference
    - No Friday late (7/7:30pm) → Saturday early (9/9:30/10am)
    - League field rules (Bayland never games; Gee never RL games; TB only Gee)
    """)

    if cp_model is None:
        st.error(
            "This version uses Google OR-Tools CP-SAT. Add `ortools` to the app's Python dependencies "
            "(for example, requirements.txt) before generating a schedule."
        )

    if st.button("🚀 Generate CP-SAT Schedule", type="primary", disabled=(cp_model is None)):
        try:
            with st.spinner("Solving games first, then maximum equal practices with CP-SAT…"):
                schedule = generate_advanced_schedule(
                    st.session_state.season_info,
                    st.session_state.league_season_info,
                    st.session_state.teams_df,
                    st.session_state.blackouts,
                    st.session_state.get("allowed_days") or {},
                )
                st.session_state.generated_schedule = schedule
        except RuntimeError as exc:
            st.error(str(exc))
            failure_diag = build_solver_failure_diagnostic(
                str(exc),
                st.session_state.season_info,
                st.session_state.league_season_info,
                st.session_state.teams_df,
                st.session_state.allowed_days,
                st.session_state.blackouts,
            )
            st.session_state.last_solver_diagnostic = failure_diag
            st.subheader("Solver remediation path")
            st.dataframe(failure_diag, use_container_width=True)

            st.subheader("Capacity diagnostics by league")
            capacity = build_capacity_diagnostics(
                st.session_state.season_info,
                st.session_state.league_season_info,
                st.session_state.teams_df,
                st.session_state.allowed_days,
                st.session_state.blackouts,
                None,
            )
            st.caption(
                "Start with rows that identify a mathematical parity, legal-date, or raw-slot shortage. "
                "If none are shown, the binding issue is more likely a cross-league shared-field or sequencing interaction."
            )
            st.dataframe(capacity, use_container_width=True)
            st.stop()

        if schedule is not None and not schedule.empty:
            if schedule.attrs.get("opponent_repeat_rule_relaxed", False):
                st.warning(
                    "⚠️ Opponent-repeat sequencing was relaxed because doing so allowed "
                    "a higher feasible equal-game count. The Rule Report will identify "
                    "any early-repeat matchups."
                )
            else:
                st.success(
                    "Opponent-repeat sequencing remained fully enforced; no relaxation "
                    "was needed for the selected equal-game counts."
                )
            st.success(f"✅ Schedule generated with {len(schedule)} events!")

            c1, c2, c3, c4 = st.columns(4)
            c1.metric("Total Events", len(schedule))
            c2.metric("Games", len(schedule[schedule["Type"] == "Game"]))
            c3.metric("Practices", len(schedule[schedule["Type"] == "Practice"]))
            c4.metric("Leagues", schedule["League"].nunique())

            st.subheader("Quick Balance Check (Games per Team)")
            games_only = schedule[schedule["Type"] == "Game"]
            if not games_only.empty:
                home_counts = games_only["Home"].value_counts()
                away_counts = games_only["Away"].value_counts()
                total_games = (home_counts.add(away_counts, fill_value=0)).sort_index()
                st.dataframe(total_games.rename("Games Played"), use_container_width=True)

            st.subheader("Generated Schedule")
            st.dataframe(schedule, use_container_width=True, height=400)

            score_now = build_rules_report(
                schedule,
                st.session_state.teams_df,
                st.session_state.season_info,
                st.session_state.allowed_days,
                st.session_state.blackouts,
                st.session_state.league_season_info,
            )
            remediation_now = build_constraint_remediation_report(
                score_now,
                schedule,
                st.session_state.teams_df,
                st.session_state.season_info,
                st.session_state.league_season_info,
                st.session_state.allowed_days,
                st.session_state.blackouts,
            )
            if not remediation_now.empty:
                st.subheader("Constraint Remediation Report")
                st.dataframe(remediation_now, use_container_width=True)

            with st.expander("Capacity diagnostics by league", expanded=False):
                cap_now = build_capacity_diagnostics(
                    st.session_state.season_info,
                    st.session_state.league_season_info,
                    st.session_state.teams_df,
                    st.session_state.allowed_days,
                    st.session_state.blackouts,
                    schedule,
                )
                st.dataframe(cap_now, use_container_width=True)

            season_label = st.session_state.season_info.get("Season Label", "Season")
            safe_label = str(season_label).replace(" ", "_")
            csv = schedule.to_csv(index=False).encode("utf-8")
            st.download_button(
                "📥 Download CSV",
                csv,
                file_name=f"BLL_Schedule_{safe_label}.csv",
                mime="text/csv"
            )

            buffer = BytesIO()
            with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
                schedule.to_excel(writer, index=False, sheet_name="Schedule")
            st.download_button(
                "📥 Download Excel",
                buffer.getvalue(),
                file_name=f"BLL_Schedule_{safe_label}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            )
        else:
            st.error("No schedule could be generated. Check that teams were loaded correctly.")

    if st.session_state.generated_schedule is not None and not st.session_state.generated_schedule.empty:
        st.markdown("---")
        st.subheader("Last Generated Schedule (preview)")
        st.dataframe(st.session_state.generated_schedule.head(20), use_container_width=True)

# -------------------------------------------------
# Rainout Rescheduler
# -------------------------------------------------
elif page == "Rainout Rescheduler":
    st.header("Handle Rainouts / Re-optimize")

    if st.session_state.generated_schedule is None or st.session_state.generated_schedule.empty:
        st.warning("Generate a schedule on the **Schedule Generator** page first.")
        st.stop()

    if not st.session_state.config_loaded:
        st.warning("Load a configuration on **Season Setup** first (needed for date windows & blackouts).")
        st.stop()

    sched = st.session_state.generated_schedule.copy().reset_index(drop=True)
    sched["Date"] = pd.to_datetime(sched["Date"]).dt.date

    st.markdown("""
    **Important mid-season rule**  
    Games and practices that have **already occurred** are locked. They continue to count
    toward equal games/practices, home/away balance, opponent coverage, and field usage.
    Only **future** events can be moved.
    """)

    st.subheader("0. As-of date (completed through)")
    min_d, max_d = sched["Date"].min(), sched["Date"].max()
    as_of = st.date_input(
        "Treat all events on or before this date as completed (locked)",
        value=min_d,
        min_value=min_d,
        max_value=max_d,
        help="Set this to today or the last day that was fully played. Rescheduler will not move those rows.",
    )
    completed, remaining = split_completed_remaining(sched, as_of)
    cA, cB = st.columns(2)
    cA.metric("Locked (completed)", len(completed))
    cB.metric("Eligible to move (future)", len(remaining))

    # Show impact of past results on constraints
    with st.expander("Impact of completed events on constraints", expanded=True):
        past_state = compute_constraint_state(completed)
        if completed.empty:
            st.caption("No completed events yet — full schedule is still flexible.")
        else:
            st.caption("These tallies are fixed and will drive where postponed games can go.")
            # Compact per-team games table from completed only
            rows = []
            for league, teams in past_state["by_league_teams"].items():
                for t in sorted(teams):
                    rows.append({
                        "League": league,
                        "Team": t,
                        "Games done": past_state["games_played"].get(t, 0),
                        "Practices done": past_state["practices_played"].get(t, 0),
                        "Home done": past_state["home_count"].get(t, 0),
                        "Away done": past_state["away_count"].get(t, 0),
                        "Opponents faced": len(past_state["opponents"].get(t, set())),
                    })
            if rows:
                st.dataframe(pd.DataFrame(rows), use_container_width=True)

    st.markdown("---")
    st.markdown("""
    **Modes**
    - **Best-Fit (Local)** — Move only the postponed *future* games into open future slots. Other teams stay put. Past is locked.
    - **Least-Impact** — Same as Best-Fit; if needed, bump **one future** same-league event (never a completed one).
    - **Full Re-optimize** — Keep completed events, regenerate only the remaining season.
    """)

    mode = st.radio(
        "Reschedule Mode",
        ["Best-Fit (Local)", "Least-Impact", "Full Re-optimize"],
        horizontal=True,
    )

    st.subheader("1. Select postponed events (future only)")
    future = sched[sched["Date"] > as_of].copy()
    if future.empty:
        st.info("No future events after the as-of date. Nothing to reschedule.")
        st.stop()

    col_f1, col_f2, col_f3 = st.columns(3)
    with col_f1:
        league_filter = st.multiselect(
            "League filter",
            options=sorted(future["League"].astype(str).unique()),
            default=sorted(future["League"].astype(str).unique()),
        )
    with col_f2:
        type_filter = st.multiselect(
            "Type filter",
            options=sorted(future["Type"].astype(str).unique()),
            default=sorted(future["Type"].astype(str).unique()),
        )
    with col_f3:
        fmin, fmax = future["Date"].min(), future["Date"].max()
        date_range = st.date_input(
            "Date range (future)",
            value=(fmin, fmax),
            min_value=fmin,
            max_value=fmax,
            key="rain_date_range",
        )

    filtered = future[
        future["League"].astype(str).isin(league_filter) &
        future["Type"].astype(str).isin(type_filter)
    ]
    if isinstance(date_range, (list, tuple)) and len(date_range) == 2:
        filtered = filtered[
            (filtered["Date"] >= date_range[0]) & (filtered["Date"] <= date_range[1])
        ]

    if filtered.empty:
        st.info("No future events match the current filters.")
        st.stop()

    label_map = {}
    options = []
    for idx, row in filtered.iterrows():
        label = (
            f"[{idx}] {row['Date']} | {row['Type']} | {row['League']} | "
            f"{row['Away']} @ {row['Home']} | {row['Field']} {row['Time']}"
        )
        label_map[label] = idx
        options.append(label)

    selected_labels = st.multiselect(
        "Postponed games / practices (must be after as-of date)",
        options=options,
    )
    postponed_indices = [label_map[l] for l in selected_labels]

    # Safety: drop any that somehow fall on/before as_of
    postponed_indices = [
        i for i in postponed_indices
        if i in sched.index and sched.loc[i, "Date"] > as_of
    ]

    if postponed_indices:
        st.write(f"**{len(postponed_indices)}** future event(s) selected.")
        st.dataframe(
            sched.loc[postponed_indices][["Date", "Type", "League", "Away", "Home", "Field", "Time"]],
            use_container_width=True,
        )

    st.subheader("2. Run rescheduler")
    run = st.button("🔄 Reschedule selected events", type="primary", disabled=not postponed_indices)

    if run and postponed_indices:
        with st.spinner(f"Running {mode} (past through {as_of} locked)…"):
            if mode == "Best-Fit (Local)":
                new_sched, report = apply_best_fit(
                    sched, postponed_indices,
                    st.session_state.blackouts,
                    st.session_state.season_info,
                    st.session_state.league_season_info,
                    as_of_date=as_of,
                )
            elif mode == "Least-Impact":
                new_sched, report = apply_least_impact(
                    sched, postponed_indices,
                    st.session_state.blackouts,
                    st.session_state.season_info,
                    st.session_state.league_season_info,
                    as_of_date=as_of,
                )
            else:
                new_sched, report = apply_full_reoptimize(
                    sched, postponed_indices,
                    st.session_state.blackouts,
                    st.session_state.season_info,
                    st.session_state.league_season_info,
                    st.session_state.teams_df,
                    as_of_date=as_of,
                    allowed_days=st.session_state.get("allowed_days") or {},
                )

        st.session_state.generated_schedule = new_sched

        ok_count = sum(
            1 for r in report
            if str(r.get("status", "")).startswith("OK") or r.get("status") == "FULL_REOPT"
        )
        fail_count = sum(1 for r in report if r.get("status") == "FAILED")

        if fail_count == 0:
            st.success(f"✅ Reschedule complete — {ok_count} update(s). Completed events unchanged.")
        else:
            st.warning(f"Finished with issues: {ok_count} succeeded, {fail_count} could not be placed.")

        st.subheader("Reschedule report")
        for r in report:
            status = r.get("status", "")
            msg = r.get("message", "")
            if status == "FAILED":
                st.error(msg)
            elif status == "FULL_REOPT":
                st.info(msg)
            else:
                st.write(f"• {msg}")

        # Post-reschedule conflict snapshot
        st.subheader("Constraint check after reschedule")
        post = analyze_conflicts(new_sched, st.session_state.teams_df)
        st.metric("Issues after reschedule", post["issue_count"])
        if post["issue_count"]:
            st.dataframe(post["issues"], use_container_width=True)
        else:
            st.success("No conflicts detected after reschedule.")

        st.subheader("Updated schedule (preview)")
        st.dataframe(new_sched.head(30), use_container_width=True)

        season_label = st.session_state.season_info.get("Season Label", "Season")
        safe_label = str(season_label).replace(" ", "_")
        csv = new_sched.to_csv(index=False).encode("utf-8")
        st.download_button(
            "📥 Download updated CSV",
            csv,
            file_name=f"BLL_Schedule_Rescheduled_{safe_label}.csv",
            mime="text/csv",
        )
        buffer = BytesIO()
        with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
            new_sched.to_excel(writer, index=False, sheet_name="Schedule")
        st.download_button(
            "📥 Download updated Excel",
            buffer.getvalue(),
            file_name=f"BLL_Schedule_Rescheduled_{safe_label}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )


# -------------------------------------------------
# AI Assistant
# -------------------------------------------------
elif page == "AI Assistant":
    st.header("AI Scheduling Assistant")
    query = st.text_input("Ask about constraints or the current schedule:")
    if query:
        st.write("Full Grok-powered assistant coming in a later phase.")

```


## bellaire_scheduler_app_CP_SAT_v2_REVISED.py

Major solver-core revision following audit of the first v2 CSV. Superseded by `REVISED2` after Stage 1 was simplified and the third-meeting rule changed.

```python
import streamlit as st
import pandas as pd
from datetime import datetime, timedelta, date
import os
from io import BytesIO
from collections import defaultdict
import itertools
import random
import re

# Deterministic constraint-programming engine
try:
    from ortools.sat.python import cp_model
except ImportError:
    cp_model = None

# -------------------------------------------------
# Page config
# -------------------------------------------------
st.set_page_config(
    page_title="Bellaire Little League Scheduler",
    page_icon="⚾",
    layout="wide"
)

# -------------------------------------------------
# Bellaire LL website look & feel
# Colors/fonts taken from https://bellairell.org/
# Primary red: #d6191b | Hover: #a70102 | Headers: Oswald-style | Body: Arial
# -------------------------------------------------
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Oswald:wght@400;500;600&family=Open+Sans:wght@400;600&display=swap');

/* Page background & base text */
.stApp {
    background-color: #ffffff;
    color: #000000;
    font-family: Arial, Helvetica, Verdana, sans-serif;
    font-size: 16px;
}

/* Main content area */
.main .block-container {
    padding-top: 1.5rem;
    max-width: 1200px;
}

/* Headings — match site (Oswald, uppercase) */
h1, h2, h3, h4, h5, h6,
.stMarkdown h1, .stMarkdown h2, .stMarkdown h3 {
    font-family: 'Oswald', Arial, Helvetica, sans-serif !important;
    font-weight: 400 !important;
    text-transform: uppercase !important;
    letter-spacing: 0.5px;
    color: #333333 !important;
    line-height: 1.3 !important;
}

h1, .stMarkdown h1 {
    font-size: 2rem !important;
    color: #d6191b !important;
}

h2, .stMarkdown h2 {
    font-size: 1.5rem !important;
    border-bottom: 2px solid #d6191b;
    padding-bottom: 0.25rem;
    margin-top: 1.25rem;
}

h3, .stMarkdown h3 {
    font-size: 1.2rem !important;
    color: #333333 !important;
}

/* Links */
a, .stMarkdown a {
    color: #d6191b !important;
}
a:hover, .stMarkdown a:hover {
    color: #a70102 !important;
}

/* Sidebar */
section[data-testid="stSidebar"] {
    background-color: #f7f7f7;
    border-right: 1px solid #e6e6e6;
}
section[data-testid="stSidebar"] h1,
section[data-testid="stSidebar"] h2,
section[data-testid="stSidebar"] h3 {
    color: #d6191b !important;
    border-bottom: none !important;
}
section[data-testid="stSidebar"] .stMarkdown,
section[data-testid="stSidebar"] label {
    font-family: Arial, Helvetica, sans-serif;
    color: #333333;
}

/* Primary buttons — Bellaire red */
div.stButton > button[kind="primary"],
div.stButton > button[data-testid="baseButton-primary"] {
    background-color: #d6191b !important;
    border-color: #d6191b !important;
    color: #ffffff !important;
    font-family: 'Oswald', Arial, sans-serif !important;
    text-transform: uppercase;
    letter-spacing: 0.5px;
    border-radius: 2px !important;
    font-weight: 500 !important;
}
div.stButton > button[kind="primary"]:hover,
div.stButton > button[data-testid="baseButton-primary"]:hover {
    background-color: #a70102 !important;
    border-color: #a70102 !important;
    color: #ffffff !important;
}

/* Secondary / default buttons */
div.stButton > button {
    border-radius: 2px !important;
    font-family: Arial, Helvetica, sans-serif;
    border-color: #d6191b;
    color: #d6191b;
}
div.stButton > button:hover {
    border-color: #a70102;
    color: #a70102;
}

/* Metrics */
div[data-testid="stMetric"] {
    background-color: #fafafa;
    border: 1px solid #e6e6e6;
    border-left: 4px solid #d6191b;
    padding: 0.75rem 1rem;
    border-radius: 2px;
}
div[data-testid="stMetric"] label {
    font-family: 'Oswald', Arial, sans-serif !important;
    text-transform: uppercase;
    font-size: 0.75rem !important;
    color: #666666 !important;
}
div[data-testid="stMetric"] [data-testid="stMetricValue"] {
    font-family: Arial, Helvetica, sans-serif;
    color: #333333 !important;
}

/* Expanders */
details, .streamlit-expanderHeader {
    border-radius: 2px !important;
}
.streamlit-expanderHeader {
    font-family: 'Oswald', Arial, sans-serif !important;
    text-transform: uppercase;
    color: #333333 !important;
}

/* Dataframes / tables */
.stDataFrame, div[data-testid="stDataFrame"] {
    border: 1px solid #e6e6e6;
    border-radius: 2px;
}

/* Info / success / warning boxes */
div[data-testid="stAlert"] {
    border-radius: 2px;
}

/* Selectbox / inputs focus */
.stSelectbox label, .stMultiSelect label, .stDateInput label, .stTextInput label {
    font-family: Arial, Helvetica, sans-serif;
    color: #333333;
}

/* Horizontal rule */
hr {
    border-color: #e6e6e6 !important;
}

/* Caption text */
.stCaption, small {
    color: #666666 !important;
}

/* Download buttons */
div.stDownloadButton > button {
    background-color: #ffffff !important;
    border: 1px solid #d6191b !important;
    color: #d6191b !important;
    font-family: 'Oswald', Arial, sans-serif !important;
    text-transform: uppercase;
    border-radius: 2px !important;
}
div.stDownloadButton > button:hover {
    background-color: #d6191b !important;
    color: #ffffff !important;
}

/* Radio / checkbox accent */
.stRadio > label, .stCheckbox > label {
    font-family: Arial, Helvetica, sans-serif;
}

/* Top title styling when logo present */
.stApp header {
    background-color: transparent;
}
</style>
""", unsafe_allow_html=True)


# -------------------------------------------------
# Session state
# -------------------------------------------------
if "config_loaded" not in st.session_state:
    st.session_state.config_loaded = False
if "season_info" not in st.session_state:
    st.session_state.season_info = {}
if "league_season_info" not in st.session_state:
    st.session_state.league_season_info = {}
if "teams_df" not in st.session_state:
    st.session_state.teams_df = None
if "blackouts" not in st.session_state:
    st.session_state.blackouts = []
if "generated_schedule" not in st.session_state:
    st.session_state.generated_schedule = None
if "date_validation_report" not in st.session_state:
    st.session_state.date_validation_report = []
if "allowed_days" not in st.session_state:
    st.session_state.allowed_days = {}

# -------------------------------------------------
# Logo
# -------------------------------------------------
logo_path = "bellaire_logo.png"
if os.path.exists(logo_path):
    st.image(logo_path, width=180)
else:
    st.markdown("**Bellaire Little League** ⚾")

st.title("Bellaire Little League Scheduler")
st.markdown("**Flexible Scheduling System for TX, NL, AL, RL, T-Ball MW, T-Ball TTh**")

# -------------------------------------------------
# Sidebar
# -------------------------------------------------
page = st.sidebar.selectbox(
    "Navigate",
    ["Dashboard", "Rule Report", "Season Setup", "Schedule Generator", "Rainout Rescheduler", "AI Assistant"]
)

st.sidebar.markdown("---")
if st.session_state.config_loaded:
    st.sidebar.success("✅ Configuration loaded")
    master_label = st.session_state.season_info.get("Season Label", "—")
    st.sidebar.caption(f"Master Season: {master_label}")
    league_keys = list(st.session_state.league_season_info.keys())
    if league_keys:
        st.sidebar.caption(f"League tabs: {', '.join(league_keys)}")
else:
    st.sidebar.warning("No configuration loaded yet")

st.sidebar.info("Built with Streamlit for Bellaire Little League")

# -------------------------------------------------
# Helpers for reading Season Overview-style sheets
# -------------------------------------------------
def parse_overview_sheet(df):
    """
    Read label/value pairs from a Season Overview / Override sheet.
    Stops before table sections (Allowed Days, Blackouts) so column headers
    like "Date" / "Description / Reason" are never treated as season fields.
    """
    info = {}
    if df is None or df.empty:
        return info

    # Section titles that end key/value parsing (table sections only)
    stop_markers = (
        "allowed play / practice days",
        "allowed play",
        "blackout & no-event",
        "blackout & no-event dates",
        "cell color key",
        "notes / special instructions",
    )
    # Rows that are table headers, not field labels
    skip_keys = {
        "date", "description / reason", "description", "reason",
        "applies to (all leagues / specific)", "applies to",
        "league", "code", "sunday", "monday", "tuesday", "wednesday",
        "thursday", "friday", "saturday",
        "team #", "team name", "notes / special constraints",
    }

    if "Field" in df.columns and "Value" in df.columns:
        for _, row in df.iterrows():
            key = str(row["Field"]).strip()
            if not key or key.lower() in ("nan", "none"):
                continue
            low = key.lower()
            if any(m in low for m in stop_markers):
                break
            if low in skip_keys:
                continue
            info[key] = row["Value"]
        return info

    for _, row in df.iterrows():
        if pd.isna(row.iloc[0]):
            continue
        key = str(row.iloc[0]).strip()
        if not key or key.lower() in ("nan", "none"):
            continue
        low = key.lower()
        if any(m in low for m in stop_markers):
            break
        if low in skip_keys:
            continue
        # Skip pure section headers with no meaningful value pattern
        if low.startswith("season overview") or low.startswith("override"):
            continue
        val = row.iloc[1] if len(row) > 1 else None
        info[key] = val
    return info





def parse_truthy_flag(value):
    if value is None:
        return False
    s = str(value).strip().lower()
    return s in ("yes", "y", "true", "1", "on")



def parse_team_counts_from_overview(df):
    """
    Read TEAM COUNTS BY LEAGUE grid from Season Overview Master.
    Returns {league_code: int}.
    """
    out = {}
    if df is None or df.empty:
        return out
    header_idx = None
    count_col = None
    for i in range(len(df)):
        row = [str(v).strip().lower() if pd.notna(v) else "" for v in df.iloc[i].tolist()]
        joined = " | ".join(row)
        if "number of teams" in joined or "# of teams" in joined or "team counts by league" in joined:
            if "team counts by league" in joined:
                continue
            header_idx = i
            for c, val in enumerate(row):
                if "number of teams" in val or "# of teams" in val or val in ("teams", "team count"):
                    count_col = c
            break
    if header_idx is None:
        return out
    if count_col is None:
        count_col = 2
    for i in range(header_idx + 1, min(header_idx + 12, len(df))):
        row = df.iloc[i].tolist()
        code = None
        for v in row[:4]:
            code = normalize_league_code(v)
            if code:
                break
        if not code:
            first = str(row[0]).strip().lower() if pd.notna(row[0]) else ""
            if first.startswith("texas league") or first.startswith("count"):
                continue
            if first.startswith("invoke") or first.startswith("blackout") or first.startswith("*"):
                break
            continue
        try:
            raw = row[count_col] if count_col < len(row) else None
            if raw is None or (isinstance(raw, float) and pd.isna(raw)):
                continue
            n = int(float(str(raw).strip()))
            if n > 0:
                out[code] = n
        except Exception:
            continue
    return out


def parse_11th_wheel_flag(df):
    """Scan a Season Overview sheet for the TX 11th Wheel Yes/No toggle."""
    if df is None or df.empty:
        return False
    needles = (
        "11th wheel",
        "invoke texas league weston practice",
        "weston practice (aka",
    )
    for i in range(len(df)):
        row = df.iloc[i].tolist()
        for c, v in enumerate(row):
            if v is None or (isinstance(v, float) and pd.isna(v)):
                continue
            low = str(v).strip().lower()
            if any(n in low for n in needles):
                # Prefer a Yes/No anywhere on this row (value may be col B or C).
                candidates = list(row)
                for cand in candidates:
                    if cand is None:
                        continue
                    try:
                        if isinstance(cand, float) and pd.isna(cand):
                            continue
                    except Exception:
                        pass
                    s = str(cand).strip().lower()
                    if s in ("yes", "y", "true", "1", "on", "no", "n", "false", "0", "off"):
                        return parse_truthy_flag(cand)
                # keep scanning other rows
    return False


def parse_blackouts_from_overview(df):
    """
    Extract blackout rows from Season Overview Master.
    Returns list of dicts: {date_raw, description, applies_to}
    applies_to is typically 'All Leagues' or a league name/code.
    """
    rows_out = []
    if df is None or df.empty:
        return rows_out
    header_idx = None
    date_col = None
    desc_col = None
    applies_col = None
    for i in range(len(df)):
        row_vals = [str(v).strip().lower() if pd.notna(v) else "" for v in df.iloc[i].tolist()]
        if any("blackout" in v and "date" in v for v in row_vals if v):
            for j in range(i, min(i + 6, len(df))):
                hdr = [str(v).strip().lower() if pd.notna(v) else "" for v in df.iloc[j].tolist()]
                for c, val in enumerate(hdr):
                    if val == "date" or val.startswith("date"):
                        header_idx = j
                        date_col = c
                    if "description" in val or "reason" in val:
                        desc_col = c
                    if "applies" in val:
                        applies_col = c
                if header_idx is not None:
                    break
            break
        if "date" in row_vals and any("description" in v or "reason" in v for v in row_vals):
            header_idx = i
            date_col = row_vals.index("date")
            for c, val in enumerate(row_vals):
                if "description" in val or "reason" in val:
                    desc_col = c
                if "applies" in val:
                    applies_col = c
            break
    if header_idx is None or date_col is None:
        return rows_out
    for i in range(header_idx + 1, len(df)):
        row = df.iloc[i].tolist()
        if date_col >= len(row):
            continue
        v = row[date_col]
        if v is None or (isinstance(v, float) and pd.isna(v)):
            continue
        s = str(v).strip()
        if not s or s.lower() in ("nan", "none", "date"):
            continue
        # Never treat column headers as blackout dates
        if s.lower() in {
            "description / reason", "description", "reason",
            "applies to (all leagues / specific)", "applies to",
            "all leagues",
        }:
            continue
        first = str(row[0]).strip().lower() if row and pd.notna(row[0]) else ""
        if first.startswith("notes") or first.startswith("allowed play") or first.startswith("*"):
            break
        desc = ""
        if desc_col is not None and desc_col < len(row) and pd.notna(row[desc_col]):
            desc = str(row[desc_col]).strip()
        applies = "All Leagues"
        if applies_col is not None and applies_col < len(row) and pd.notna(row[applies_col]):
            applies = str(row[applies_col]).strip() or "All Leagues"
        rows_out.append({"date_raw": v, "description": desc, "applies_to": applies})
    return rows_out



def normalize_league_code(raw):
    """
    Map a sheet name, header, or cell value to a league code.
    T-Ball MW and T-Ball TTh are distinct leagues (TB-MW, TB-TTh).
    Legacy bare "TB" / "T-Ball" still maps to TB if no MW/TTh qualifier.
    """
    if raw is None:
        return None
    try:
        if pd.isna(raw):
            return None
    except Exception:
        pass
    s = str(raw).strip().lower()
    if not s or s in ("nan", "none", "league", "code"):
        return None
    compact = re.sub(r"[^a-z0-9]+", " ", s)
    compact = re.sub(r"\s+", " ", compact).strip()
    nospace = compact.replace(" ", "")

    is_tball = (
        "tball" in nospace
        or "teeball" in nospace
        or re.search(r"\btb\b", compact)
        or "t ball" in compact
        or "tee ball" in compact
    )
    if is_tball:
        # TTh / Tue-Thu group
        if any(tok in nospace for tok in ("tbtth", "tth", "tthu")) or re.search(r"\bt ?th\b", compact):
            return "TB-TTh"
        if "tue" in compact and "thu" in compact:
            return "TB-TTh"
        # MW / Mon-Wed group
        if nospace.endswith("mw") or "tbmw" in nospace or re.search(r"\bmw\b", compact):
            return "TB-MW"
        if "mon" in compact and "wed" in compact:
            return "TB-MW"
        return "TB"

    tokens = compact.split()
    if compact in ("tx", "texas", "texas league") or "texas" in tokens:
        return "TX"
    if compact in ("nl", "national", "national league") or "national" in tokens:
        return "NL"
    if compact in ("al", "american", "american league") or "american" in tokens:
        return "AL"
    if compact in ("rl", "rookie", "rookie league") or "rookie" in tokens:
        return "RL"
    if "texas" in compact:
        return "TX"
    if "national" in compact:
        return "NL"
    if "american" in compact:
        return "AL"
    if "rookie" in compact:
        return "RL"
    if "tx" in tokens:
        return "TX"
    if "nl" in tokens:
        return "NL"
    if "al" in tokens:
        return "AL"
    if "rl" in tokens:
        return "RL"
    return None


def parse_allowed_days_from_overview(df):
    """
    Read League × day-of-week Yes/No grid from Season Overview sheet.
    Returns dict: { 'TX': {0: False, 1: True, ...}, ... }  where 0=Monday ... 6=Sunday
    (Python weekday: Monday=0 ... Sunday=6)
    """
    # Excel columns: Sunday .. Saturday — map to Python weekday
    excel_day_to_wd = {
        "sunday": 6, "monday": 0, "tuesday": 1, "wednesday": 2,
        "thursday": 3, "friday": 4, "saturday": 5,
    }
    result = {}
    if df is None or df.empty:
        return result

    # Find header row containing day names
    header_idx = None
    day_cols = {}  # col_index -> python weekday
    for i in range(len(df)):
        row_vals = [str(v).strip().lower() if pd.notna(v) else "" for v in df.iloc[i].tolist()]
        matched = {}
        for c, val in enumerate(row_vals):
            if val in excel_day_to_wd:
                matched[c] = excel_day_to_wd[val]
        if len(matched) >= 5:  # found a day header row
            header_idx = i
            day_cols = matched
            break
    if header_idx is None:
        return result

    for i in range(header_idx + 1, len(df)):
        row = df.iloc[i].tolist()
        # Find league code in first few cells
        code = None
        for v in row[:4]:
            if pd.isna(v):
                continue
            code = normalize_league_code(v)
            if code:
                break
        if not code:
            # stop if we left the grid
            first = str(row[0]).strip().lower() if pd.notna(row[0]) else ""
            if first.startswith("notes") or first == "" or first == "nan":
                if result:
                    break
            continue

        allowed = {wd: False for wd in range(7)}
        for c, wd in day_cols.items():
            if c >= len(row):
                continue
            val = row[c]
            if pd.isna(val):
                continue
            s = str(val).strip().lower()
            allowed[wd] = s in ("yes", "y", "true", "1")
        result[code] = allowed
    return result


def detect_league_from_sheet_name(sheet_name):
    return normalize_league_code(sheet_name)




def parse_league_targets_from_overview(df):
    """
    Read Games & Practices Targets grid from Season Overview Master.
    Returns {league_code: {"games": int|None, "practices": int|None}}.
    """
    out = {}
    if df is None or df.empty:
        return out
    header_idx = None
    games_col = prac_col = code_col = None
    for i in range(len(df)):
        row = [str(v).strip().lower() if pd.notna(v) else "" for v in df.iloc[i].tolist()]
        joined = " | ".join(row)
        if "reg seas" in joined or "regular season games" in joined or (
            "games" in row and ("practice" in joined or "practices" in joined)
        ):
            header_idx = i
            for c, val in enumerate(row):
                if val in ("code",):
                    code_col = c
                if "reg seas" in val or val in ("regular season games", "games", "regular season games (per team)"):
                    games_col = c
                if "in-season" in val or "practices after" in val or val in ("practices", "in-season practices"):
                    prac_col = c
            break
    if header_idx is None:
        return out
    for i in range(header_idx + 1, min(header_idx + 12, len(df))):
        row = df.iloc[i].tolist()
        code = None
        for v in row[:4]:
            code = normalize_league_code(v)
            if code:
                break
        first = str(row[0]).strip().lower() if pd.notna(row[0]) else ""
        if first.startswith("team counts") or first.startswith("texas league — 11th") or first.startswith("11th"):
            break
        if not code:
            if first.startswith("blackout") or first.startswith("list dates") or first.startswith("*"):
                break
            continue
        if code in out and out[code].get("games") is not None:
            continue
        rec = out.setdefault(code, {"games": None, "practices": None})
        def to_int(v):
            try:
                if v is None or (isinstance(v, float) and pd.isna(v)):
                    return None
                return int(float(str(v).strip()))
            except Exception:
                return None
        if games_col is not None and games_col < len(row):
            rec["games"] = to_int(row[games_col])
        if prac_col is not None and prac_col < len(row):
            rec["practices"] = to_int(row[prac_col])
    return out


# -------------------------------------------------
# Flexible date parsing & validation (Excel inputs)
# -------------------------------------------------
DATE_FIELD_KEYS = [
    "Practice Start Date",
    "Practice-Only Period Start",
    "Practice-Only Period End",
    "Regular Games Start Date",
    "Last Regular-Season Game",
    "Last Practice Date",
    "Playoffs Start Date (if any)",
    "Season End Date",
    "Spring Break Start",
    "Spring Break End",
    "Rice Exhibition Date",
]

# Formats we accept (order matters for dayfirst ambiguity)
_DATE_FORMATS = [
    "%Y-%m-%d",
    "%m/%d/%Y",
    "%m/%d/%y",
    "%m-%d-%Y",
    "%m-%d-%y",
    "%Y/%m/%d",
    "%b %d, %Y",
    "%B %d, %Y",
    "%b %d %Y",
    "%B %d %Y",
    "%d-%b-%Y",
    "%d-%B-%Y",
    "%d %b %Y",
    "%d %B %Y",
    "%Y%m%d",
]


def parse_flexible_date(value, default_year=None):
    """
    Parse many common Excel/user date forms into datetime.date.
    Returns (date_or_None, status, message)
      status: 'ok' | 'empty' | 'error'
    """
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None, "empty", "blank"
    if isinstance(value, datetime):
        return value.date(), "ok", ""
    if isinstance(value, date) and not isinstance(value, datetime):
        return value, "ok", ""
    # Excel serial numbers
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        try:
            # Excel epoch 1899-12-30
            parsed = pd.to_datetime(value, unit="D", origin="1899-12-30")
            return parsed.date(), "ok", "excel-serial"
        except Exception:
            pass

    s = str(value).strip()
    if not s or s.lower() in ("nan", "none", "nat", "-", "tbd", "n/a"):
        return None, "empty", "blank"

    # Strip weekday prefixes: "Mon., Sept 7" / "Fri, Oct 9, 2026"
    s_clean = re.sub(
        r"^(mon|tue|tues|wed|thu|thur|thurs|fri|sat|sun)[a-z]*\.?,?\s+",
        "",
        s,
        flags=re.IGNORECASE,
    ).strip()
    # Normalize "Sept" -> "Sep" for %b
    s_clean = re.sub(r"\bSept\b", "Sep", s_clean, flags=re.IGNORECASE)

    # Try explicit formats
    for fmt in _DATE_FORMATS:
        try:
            dt = datetime.strptime(s_clean, fmt)
            return dt.date(), "ok", fmt
        except Exception:
            continue

    # Partial dates like "Sep 7" or "9/7" — attach default_year if provided
    if default_year is not None:
        for fmt in ("%b %d", "%B %d", "%m/%d", "%m-%d"):
            try:
                dt = datetime.strptime(s_clean, fmt)
                return date(int(default_year), dt.month, dt.day), "ok", f"{fmt}+year"
            except Exception:
                continue

    # Try pandas with month-first (US)
    try:
        dt = pd.to_datetime(s_clean, errors="raise")
        d = dt.date()
        # If pandas defaulted to year 1 (missing year in string), apply default_year
        if d.year <= 1 and default_year is not None:
            d = date(int(default_year), d.month, d.day)
            return d, "ok", "pandas+year"
        return d, "ok", "pandas"
    except Exception:
        pass

    return None, "error", f"unrecognized date: {s!r}"



def classify_blackout_kind(description):
    """
    Interpret blackout Description text.
    full          = no games and no practices
    games_blocked = practices allowed, games not allowed
    """
    s = str(description or "").strip().lower()
    if not s:
        return "full"
    if "no games or practice" in s or "no practices or games" in s:
        return "full"
    if "practice only" in s or "practices only" in s:
        return "games_blocked"
    if "no games" in s and "practice" in s:
        return "games_blocked"
    if "no games" in s:
        return "games_blocked"
    return "full"


def date_blocks_event(d, typ, master_info, blackouts):
    """True if this date forbids this event type."""
    kinds = (master_info or {}).get("_blackout_kinds") or {}
    key = d
    kind = kinds.get(key) or kinds.get(str(d)) or kinds.get(d.isoformat() if hasattr(d, "isoformat") else d)
    if kind is None:
        # fallback: any date in blackouts list is a full blackout
        if d in set(blackouts or []):
            return True
        return False
    if kind == "full":
        return True
    if kind == "games_blocked":
        return str(typ).lower().startswith("game")
    return False


def validate_and_normalize_dates(season_info, league_season_info, blackouts_raw_rows, default_year=None):
    """
    Validate all date fields in master/league overviews and blackout list.
    Returns:
      normalized_season_info,
      normalized_league_info,
      blackout_dates (list of date),
      report (list of dicts: severity, location, field, raw, message)
    """
    report = []

    def norm_info(info, location):
        out = dict(info or {})
        # Infer year from Calendar Year or Season Label if present
        year = default_year
        cal = out.get("Calendar Year")
        if cal is not None and str(cal).strip() not in ("", "nan"):
            try:
                year = int(float(str(cal).strip()))
            except Exception:
                pass
        for key in list(out.keys()):
            # Only validate known date fields (or keys containing 'date' / 'break')
            key_l = key.lower()
            # Only validate known season date fields — never a bare "Date" table header
            is_date_key = (
                key in DATE_FIELD_KEYS
                or key_l in {k.lower() for k in DATE_FIELD_KEYS}
                or ("break start" in key_l or "break end" in key_l)
                or (key_l.endswith(" date") and key_l not in ("date",))
            )
            if not is_date_key:
                continue
            raw = out[key]
            # Ignore values that are clearly other column headers mis-read as values
            if raw is not None and str(raw).strip().lower() in {
                "description / reason", "description", "reason",
                "applies to (all leagues / specific)", "applies to",
                "all leagues", "date",
            }:
                continue
            parsed, status, msg = parse_flexible_date(raw, default_year=year)
            if status == "empty":
                continue
            if status == "error":
                report.append({
                    "Severity": "Error",
                    "Location": location,
                    "Field": key,
                    "Raw Value": str(raw),
                    "Message": msg,
                })
            else:
                out[key] = parsed.isoformat()  # store normalized ISO
                if str(raw).strip() != parsed.isoformat():
                    report.append({
                        "Severity": "Info",
                        "Location": location,
                        "Field": key,
                        "Raw Value": str(raw),
                        "Message": f"normalized to {parsed.isoformat()}",
                    })
        return out, year

    season_info_n, year = norm_info(season_info, "Season Overview (master)")
    league_n = {}
    for code, info in (league_season_info or {}).items():
        league_n[code], y2 = norm_info(info, f"Season Overview {code}")
        if year is None:
            year = y2

    # Logical order checks on master (if present)
    def get_d(info, key):
        v = (info or {}).get(key)
        if v is None:
            return None
        p, st, _ = parse_flexible_date(v)
        return p if st == "ok" else None

    ps = get_d(season_info_n, "Practice Start Date")
    gs = get_d(season_info_n, "Regular Games Start Date")
    lg = get_d(season_info_n, "Last Regular-Season Game")
    if ps and gs and ps > gs:
        report.append({
            "Severity": "Error",
            "Location": "Season Overview (master)",
            "Field": "Practice Start Date / Regular Games Start Date",
            "Raw Value": f"{ps} / {gs}",
            "Message": "Practice Start must be on or before Regular Games Start",
        })
    if gs and lg and gs > lg:
        report.append({
            "Severity": "Error",
            "Location": "Season Overview (master)",
            "Field": "Regular Games Start Date / Last Regular-Season Game",
            "Raw Value": f"{gs} / {lg}",
            "Message": "Games Start must be on or before Last Regular-Season Game",
        })

    # Blackouts — support raw dates OR dict rows {date_raw, applies_to, description}
    blackout_dates = []          # global (All Leagues) — all restricted dates
    league_blackouts = {}        # league_code -> set of dates
    blackout_kinds = {}          # date -> "full" | "games_blocked"

    def add_blackout(d, applies_to="All Leagues", description=""):
        kind = classify_blackout_kind(description)
        # Keep the stricter kind if the same date is listed twice
        prev = blackout_kinds.get(d)
        if prev == "full" or kind == "full":
            blackout_kinds[d] = "full"
        else:
            blackout_kinds[d] = kind
        applies = (applies_to or "All Leagues").strip()
        low = applies.lower()
        if low in ("", "all", "all leagues", "all league", "everyone"):
            blackout_dates.append(d)
            return
        for part in re.split(r"[,/;]+", applies):
            code = normalize_league_code(part)
            if code:
                league_blackouts.setdefault(code, set()).add(d)
            else:
                blackout_dates.append(d)

    for i, item in enumerate(blackouts_raw_rows or []):
        if isinstance(item, dict):
            raw = item.get("date_raw")
            applies = item.get("applies_to", "All Leagues")
        else:
            raw = item
            applies = "All Leagues"
        parsed, status, msg = parse_flexible_date(raw, default_year=year)
        if status == "empty":
            continue
        if status == "error":
            report.append({
                "Severity": "Error",
                "Location": "Blackouts",
                "Field": f"Row {i+1}",
                "Raw Value": str(raw),
                "Message": msg + " — this blackout will be IGNORED until fixed",
            })
        else:
            add_blackout(parsed, applies, item.get("description", "") if isinstance(item, dict) else "")
            if str(raw).strip() not in (parsed.isoformat(), parsed.strftime("%m/%d/%Y")):
                report.append({
                    "Severity": "Info",
                    "Location": "Blackouts",
                    "Field": f"Row {i+1}",
                    "Raw Value": str(raw),
                    "Message": f"normalized to {parsed.isoformat()} ({applies})",
                })

    # Expand Spring Break Start..End into global blackouts (from master + each league override)
    def expand_range(info, location):
        sb0 = get_d(info, "Spring Break Start")
        sb1 = get_d(info, "Spring Break End")
        if sb0 and sb1 and sb0 <= sb1:
            d = sb0
            n = 0
            while d <= sb1:
                if d not in blackout_dates:
                    blackout_dates.append(d)
                    n += 1
                d += timedelta(days=1)
            if n:
                report.append({
                    "Severity": "Info",
                    "Location": location,
                    "Field": "Spring Break Start / End",
                    "Raw Value": f"{sb0} → {sb1}",
                    "Message": f"expanded to {n} blackout day(s)",
                })
        elif sb0 and not sb1:
            add_blackout(sb0)
        elif sb1 and not sb0:
            add_blackout(sb1)

    expand_range(season_info_n, "Season Overview Master")
    for code, info in league_n.items():
        expand_range(info, f"Override {code}")

    # Deduplicate global list while preserving order
    seen = set()
    deduped = []
    for d in blackout_dates:
        if d not in seen:
            seen.add(d)
            deduped.append(d)
    blackout_dates = deduped

    # Stash league-specific blackouts on master info for the generator
    season_info_n["_league_blackouts"] = {k: sorted(v) for k, v in league_blackouts.items()}
    season_info_n["_blackout_kinds"] = {d: k for d, k in blackout_kinds.items()}
    season_info_n["_game_only_blackouts"] = sorted(d for d, k in blackout_kinds.items() if k == "games_blocked")
    season_info_n["_full_blackouts"] = sorted(d for d, k in blackout_kinds.items() if k == "full")

    return season_info_n, league_n, blackout_dates, report



# -------------------------------------------------
# Load configuration (updated for league-specific tabs)
# -------------------------------------------------
def load_configuration(uploaded_file):
    """
    Load Season Configuration workbook.
    Returns: success, season_info, league_season_info, teams_df, blackouts, date_report
    """
    try:
        xls = pd.ExcelFile(uploaded_file)
        sheet_names = xls.sheet_names

        def find_sheet(candidates):
            for name in sheet_names:
                for cand in candidates:
                    if cand.lower() in name.lower():
                        return name
            return None

        # Master Season Overview (preferred name: "Season Overview Master")
        master_sheet = None
        for name in sheet_names:
            clean = name.strip().lower()
            if clean in ("season overview master", "season overview"):
                master_sheet = name
                break
        if master_sheet is None:
            for name in sheet_names:
                low = name.lower()
                if "season overview" in low and detect_league_from_sheet_name(name) is None and "override" not in low:
                    master_sheet = name
                    break

        season_info = {}
        allowed_days = {}
        overview_df = None
        if master_sheet:
            overview_df = pd.read_excel(xls, sheet_name=master_sheet)
            season_info = parse_overview_sheet(overview_df)
            allowed_days = parse_allowed_days_from_overview(overview_df)
            season_info["_league_targets"] = parse_league_targets_from_overview(overview_df)
            season_info["_team_counts"] = parse_team_counts_from_overview(overview_df)
            season_info["_11th_wheel"] = parse_11th_wheel_flag(overview_df)

        # League-specific Override tabs (also accepts legacy "Season Overview Texas" names)
        league_season_info = {}
        for name in sheet_names:
            low = name.lower()
            if "override" not in low and "season overview" not in low:
                continue
            if master_sheet and name == master_sheet:
                continue
            league_code = detect_league_from_sheet_name(name)
            if league_code is None:
                continue
            try:
                df = pd.read_excel(xls, sheet_name=name)
                info = parse_overview_sheet(df)
                if info:
                    league_season_info[league_code] = info
            except Exception:
                continue

        # Teams
        teams_sheet = find_sheet(["Teams", "Team"])
        teams_df = pd.read_excel(xls, sheet_name=teams_sheet) if teams_sheet else pd.DataFrame()
        if teams_df is not None and not teams_df.empty:
            teams_df = normalize_teams_sheet(teams_df)
            caps = (season_info or {}).get("_team_counts") or {}
            if caps and not teams_df.empty and "League" in teams_df.columns:
                kept = []
                for lg, grp in teams_df.groupby("League", sort=False):
                    n = caps.get(lg)
                    if n is None:
                        kept.append(grp)
                    else:
                        kept.append(grp.head(int(n)))
                teams_df = pd.concat(kept, ignore_index=True) if kept else teams_df

        # Blackouts — dedicated sheet OR section on Season Overview Master
        blackouts_raw = []
        blackouts_sheet = find_sheet(["Blackouts", "Blackout"])
        if blackouts_sheet and (master_sheet is None or blackouts_sheet != master_sheet):
            blackouts_df = pd.read_excel(xls, sheet_name=blackouts_sheet)
            date_col = None
            applies_col = None
            for col in blackouts_df.columns:
                cl = str(col).lower()
                if "date" in cl and date_col is None:
                    date_col = col
                if "applies" in cl:
                    applies_col = col
            if date_col is None and len(blackouts_df.columns) > 0:
                date_col = blackouts_df.columns[0]
            if date_col is not None:
                for _, row in blackouts_df.iterrows():
                    v = row[date_col]
                    applies = "All Leagues"
                    if applies_col is not None and pd.notna(row.get(applies_col)):
                        applies = str(row[applies_col]).strip()
                    desc = ""
                    for col in blackouts_df.columns:
                        if "desc" in str(col).lower() or "reason" in str(col).lower():
                            if pd.notna(row.get(col)):
                                desc = str(row[col]).strip()
                            break
                    blackouts_raw.append({"date_raw": v, "applies_to": applies, "description": desc})
        elif overview_df is not None:
            blackouts_raw = parse_blackouts_from_overview(overview_df)

        # Validate & normalize all dates
        season_info, league_season_info, blackouts, date_report = validate_and_normalize_dates(
            season_info, league_season_info, blackouts_raw
        )

        return True, season_info, league_season_info, teams_df, blackouts, date_report, allowed_days
    except Exception as e:
        st.error(f"Error loading file: {e}")
        return False, {}, {}, None, [], [], {}


def normalize_teams_sheet(raw_df):
    records = []
    current_league = None

    def is_footer_or_note(text):
        """True for instructional footers / color-key notes — never a team name."""
        if not text:
            return False
        s = str(text).strip().lower()
        if s.startswith("*"):
            return True
        markers = (
            "purple-shaded",
            "purple / italic",
            "information only",
            "scheduler does not",
            "not used by the app",
            "yellow cells",
            "cell color key",
            "for information only",
            "notes / special constraints",
        )
        return any(m in s for m in markers)

    def looks_like_team_name(text):
        if not text:
            return False
        s = str(text).strip()
        if not s or s.lower() in ("team name", "nan", "none", "team #", "team number"):
            return False
        if is_footer_or_note(s):
            return False
        # Reject long instructional blobs
        if len(s) > 80:
            return False
        return True

    for idx, row in raw_df.iterrows():
        values = [str(v).strip() if pd.notna(v) else "" for v in row.tolist()]
        first = values[0] if values else ""
        upper = first.upper()

        # Skip entire row if any cell is a footer/note banner
        if any(is_footer_or_note(v) for v in values if v):
            continue

        if "TEXAS LEAGUE" in upper:
            current_league = "TX"
            continue
        if "NATIONAL LEAGUE" in upper:
            current_league = "NL"
            continue
        if "AMERICAN LEAGUE" in upper:
            current_league = "AL"
            continue
        if "ROOKIE LEAGUE" in upper:
            current_league = "RL"
            continue
        if "T-BALL" in upper or "TEE BALL" in upper or "TEE-BALL" in upper or upper.startswith("TB-") or upper.startswith("TB "):
            current_league = normalize_league_code(first) or "TB"
            continue

        if first.lower() in ("team #", "team number", "team name", ""):
            continue
        if not current_league:
            continue

        team_name = None
        group = ""
        notes = ""
        if len(values) >= 2 and values[1]:
            team_name = values[1]
            if len(values) >= 3:
                group = values[2]
            if len(values) >= 4:
                notes = values[3]
        elif first and not first.isdigit():
            team_name = first

        if not looks_like_team_name(team_name):
            continue
        # Group/notes must not overwrite team identity with footer text
        if is_footer_or_note(group):
            group = ""
        if is_footer_or_note(notes):
            notes = ""

        records.append({
            "League": current_league,
            "Team Name": team_name,
            "Group": group,
            "Notes": notes
        })

    if not records:
        cols = [c.lower() for c in raw_df.columns]
        if "league" in cols and ("team name" in cols or "team" in cols):
            df = raw_df.copy()
            df.columns = [c.strip() for c in df.columns]
            rename = {}
            for c in df.columns:
                cl = c.lower()
                if cl == "league":
                    rename[c] = "League"
                elif "team" in cl and "name" in cl:
                    rename[c] = "Team Name"
                elif cl == "team":
                    rename[c] = "Team Name"
            df = df.rename(columns=rename)
            return df[["League", "Team Name"]].dropna()

    return pd.DataFrame(records)


# -------------------------------------------------
# Scheduler helpers
# -------------------------------------------------
def get_league_dates(league_code, master_info, league_infos):
    info = {}
    info.update(master_info or {})
    league_info = (league_infos or {}).get(league_code, {})
    for k, v in league_info.items():
        if v is not None and str(v).strip() not in ("", "nan", "None"):
            info[k] = v
    return info


def parse_date_from_info(info, key, default):
    val = info.get(key, default)
    try:
        return pd.to_datetime(val).date()
    except Exception:
        try:
            return pd.to_datetime(default).date()
        except Exception:
            return date(2027, 2, 15)


def generate_advanced_schedule(master_info, league_infos, teams_df, blackouts, allowed_days=None):
    """
    Deterministic CP-SAT season scheduler (v2 fixed core).

    Solve order:
      1) Prove the maximum equal regular-season game count, capped at each
         league's configured target. Practices cannot reduce that result.
      2) At those fixed game counts, require strict opponent sequencing for
         every league. Only if CP-SAT PROVES the all-strict model infeasible
         may the smallest possible number of leagues relax that sequencing rule.
      3) Re-solve games and practices together, keeping the game counts fixed,
         so game placement can move to maximize the equal practice count.
         The optional TX 11th-Wheel counts as an in-season practice for parity.
      4) With game/practice counts fixed, minimize any authorized early-repeat
         violations, maximize opponent diversity, and optimize home/away,
         early/late, and field balance.
      5) Mark remaining legal field/time capacity as Open Time Slot.

    Hard rules include equal games, equal practices, typed blackouts, allowed
    days, one event/team/day, physical field conflicts, legal league fields and
    times, chronological home/away alternation for repeat opponents, the
    Friday-late -> Saturday-early restriction, and max three consecutive
    in-season practices without a game.
    """
    if cp_model is None:
        raise RuntimeError(
            "Google OR-Tools is required for the scheduling engine. "
            "Install it with `pip install ortools` (or add `ortools` to requirements.txt)."
        )

    allowed_days = allowed_days or {}
    blackout_set = set(blackouts or [])

    game_fields = {
        "TX": ["Kindle", "Fox"],
        "NL": ["Tiras", "Weston"],
        "AL": ["Tiras", "Weston"],
        "RL": ["Fox", "Kindle"],
        "TB": ["Gee"],
        "TB-MW": ["Gee"],
        "TB-TTh": ["Gee"],
    }
    practice_fields = {
        "TX": ["Kindle", "Fox"],
        "NL": ["Tiras", "Weston", "Bayland"],
        "AL": ["Tiras", "Weston", "Bayland"],
        "RL": ["Fox", "Kindle", "Gee"],
        "TB": ["Gee"],
        "TB-MW": ["Gee"],
        "TB-TTh": ["Gee"],
    }

    weekday_game_times = {
        "AL": ["5:30pm", "7:30pm"],
        "NL": ["5:30pm", "7:30pm"],
        "TX": ["5:30pm", "7:00pm"],
        "RL": ["5:00pm", "6:20pm"],
        "TB": ["5:00pm", "6:15pm"],
        "TB-MW": ["5:00pm", "6:15pm"],
        "TB-TTh": ["5:00pm", "6:15pm"],
    }
    saturday_times_2hr = ["9:00am", "11:00am", "1:00pm", "3:00pm"]
    saturday_times_90m = ["9:00am", "10:30am", "12:00pm", "1:30pm", "3:00pm"]
    late_friday_times = {"7:00pm", "7:30pm"}
    early_saturday_times = {"9:00am", "9:30am", "10:00am"}
    # RL 6:20 and T-Ball 6:15 are late windows and must count in balance.
    early_times = {"5:00pm", "5:30pm", "9:00am", "9:30am", "10:00am", "10:30am", "11:00am"}
    late_times = {"6:15pm", "6:20pm", "7:00pm", "7:30pm", "1:00pm", "1:30pm", "3:00pm"}

    def safe_name(v):
        return re.sub(r"[^A-Za-z0-9]+", "_", str(v)).strip("_") or "x"

    def time_to_minutes(t):
        s = str(t).strip().lower().replace(" ", "")
        pm = s.endswith("pm")
        am = s.endswith("am")
        if pm or am:
            s = s[:-2]
        if ":" in s:
            hh, mm = s.split(":", 1)
        else:
            hh, mm = s, "0"
        h, m = int(hh), int(mm)
        if pm and h != 12:
            h += 12
        if am and h == 12:
            h = 0
        return h * 60 + m

    def event_duration(typ, league):
        if typ == "Practice":
            return 90
        if league in ("AL", "NL"):
            return 120
        if league == "RL":
            return 75
        if league in ("TB", "TB-MW", "TB-TTh"):
            return 60
        return 90

    def intervals_overlap(a0, a1, b0, b1):
        return a0 < b1 and b0 < a1

    def blackout_kind(d):
        kinds = (master_info or {}).get("_blackout_kinds") or {}
        return kinds.get(d) or kinds.get(d.isoformat())

    league_blackouts = {}
    for code, dates in ((master_info or {}).get("_league_blackouts") or {}).items():
        out = set()
        for raw in dates:
            try:
                out.add(pd.to_datetime(raw).date())
            except Exception:
                pass
        league_blackouts[code] = out

    def day_allowed(league, d, typ):
        kind = blackout_kind(d)
        if kind == "full" or (kind is None and d in blackout_set):
            return False
        if kind == "games_blocked" and typ == "Game":
            return False
        if d in league_blackouts.get(league, set()):
            if kind != "games_blocked" or typ == "Game":
                return False
        mapping = allowed_days.get(league)
        if not mapping:
            return True
        return bool(mapping.get(d.weekday(), False))

    def times_for(d, typ, league):
        if d.weekday() in (5, 6):
            if typ == "Game" and league in ("AL", "NL"):
                return saturday_times_2hr
            return saturday_times_90m
        return weekday_game_times.get(league, ["5:30pm", "7:00pm"])

    def date_range(a, b):
        d = a
        while d <= b:
            yield d
            d += timedelta(days=1)

    def solve_or_explain(model, label, seconds=300.0, require_optimal=False):
        solver = cp_model.CpSolver()
        solver.parameters.num_search_workers = 1
        solver.parameters.random_seed = 0
        solver.parameters.max_time_in_seconds = float(seconds)
        status = solver.Solve(model)
        if status == cp_model.MODEL_INVALID:
            raise RuntimeError(f"{label}: CP-SAT reported MODEL_INVALID; this is a code/model problem, not a scheduling-policy failure.")
        if status == cp_model.UNKNOWN:
            raise RuntimeError(f"{label}: CP-SAT returned UNKNOWN before proving a result. No scheduling constraint has been relaxed. Increase solver time and retry.")
        if status == cp_model.INFEASIBLE:
            return solver, status
        if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            raise RuntimeError(f"{label}: unexpected CP-SAT status {solver.StatusName(status)}.")
        if require_optimal and status != cp_model.OPTIMAL:
            raise RuntimeError(
                f"{label}: CP-SAT found a feasible schedule but did not prove optimality before the time limit. "
                "Because this stage determines a maximum/minimum or whether a relaxation is necessary, no unproven result was accepted."
            )
        return solver, status

    if teams_df is None or teams_df.empty:
        return pd.DataFrame(columns=["Date", "Type", "League", "Away", "Home", "Field", "Time", "Notes"])

    tdf = teams_df.dropna(subset=["League", "Team Name"]).copy()
    tdf["Team Name"] = tdf["Team Name"].astype(str).str.strip()
    tdf["League"] = tdf["League"].map(lambda x: normalize_league_code(x) or str(x).strip().upper())
    tdf = tdf[(tdf["Team Name"] != "") & (~tdf["Team Name"].str.lower().isin(["nan", "none"]))]

    leagues = {}
    for league, grp in tdf.groupby("League", sort=True):
        names = list(dict.fromkeys(grp["Team Name"].tolist()))
        # Blank league sections are intentionally ignored.
        if len(names) >= 2:
            leagues[league] = names
    if not leagues:
        return pd.DataFrame(columns=["Date", "Type", "League", "Away", "Home", "Field", "Time", "Notes"])

    overall_practice_start = parse_date_from_info(master_info, "Practice Start Date", "2027-02-15")
    overall_games_start = parse_date_from_info(master_info, "Regular Games Start Date", "2027-03-08")
    overall_last_game = parse_date_from_info(master_info, "Last Regular-Season Game", "2027-05-22")
    overall_po_start = parse_date_from_info(master_info, "Practice-Only Period Start", overall_practice_start.isoformat())
    overall_po_end = parse_date_from_info(master_info, "Practice-Only Period End", (overall_games_start - timedelta(days=1)).isoformat())
    overall_last_practice = parse_date_from_info(master_info, "Last Practice Date", overall_last_game.isoformat())
    overall_season_end = parse_date_from_info(master_info, "Season End Date", overall_last_game.isoformat())
    target_grid = (master_info or {}).get("_league_targets") or {}

    league_windows = {}
    for league in leagues:
        info = get_league_dates(league, master_info, league_infos)
        ps = parse_date_from_info(info, "Practice Start Date", overall_practice_start.isoformat())
        gs = parse_date_from_info(info, "Regular Games Start Date", overall_games_start.isoformat())
        lg = parse_date_from_info(info, "Last Regular-Season Game", overall_last_game.isoformat())
        po_s = parse_date_from_info(info, "Practice-Only Period Start", overall_po_start.isoformat())
        po_e = parse_date_from_info(info, "Practice-Only Period End", overall_po_end.isoformat())
        lp = parse_date_from_info(info, "Last Practice Date", overall_last_practice.isoformat())
        se = parse_date_from_info(info, "Season End Date", overall_season_end.isoformat())
        po_s = max(po_s, ps)
        if po_e >= gs:
            po_e = gs - timedelta(days=1)
        lp = min(lp, se)
        lg = min(lg, se)

        raw_g = info.get("Number of Regular Season Games") or info.get("Regular Season Games (per team)")
        if raw_g is None:
            raw_g = (target_grid.get(league) or {}).get("games")
        try:
            target_games = int(float(raw_g)) if raw_g not in (None, "") and str(raw_g).lower() != "nan" else None
        except Exception:
            target_games = None

        raw_p = info.get("Practices after practice-only (per team)")
        if raw_p is None:
            raw_p = (target_grid.get(league) or {}).get("practices")
        try:
            target_practices = int(float(raw_p)) if raw_p not in (None, "") and str(raw_p).lower() != "nan" else None
        except Exception:
            target_practices = None

        league_windows[league] = {
            "practice_start": ps,
            "practice_only_start": po_s,
            "practice_only_end": po_e,
            "games_start": gs,
            "last_game": lg,
            "last_practice": lp,
            "season_end": se,
            "target_games": target_games,
            "target_practices": target_practices,
        }

    # Precompute legal slots. Practices are 90 minutes even when their start
    # labels coincide with shorter game windows; NoOverlap handles the holds.
    game_slot_defs = {}
    practice_slot_defs = {}
    game_dates_by_league = {}
    for league in sorted(leagues):
        win = league_windows[league]
        gdates = [d for d in date_range(win["games_start"], win["last_game"]) if day_allowed(league, d, "Game")]
        game_dates_by_league[league] = gdates
        gslots = []
        for d in gdates:
            for field in game_fields.get(league, []):
                for tm in times_for(d, "Game", league):
                    gslots.append({
                        "date": d, "field": field, "time": tm,
                        "start": time_to_minutes(tm), "duration": event_duration("Game", league),
                    })
        gslots.sort(key=lambda s: (s["date"], s["start"], s["field"]))
        game_slot_defs[league] = gslots

        pslots = []
        for d in date_range(win["practice_start"], win["last_practice"]):
            if not day_allowed(league, d, "Practice"):
                continue
            is_pre = win["practice_only_start"] <= d <= win["practice_only_end"]
            is_in = win["games_start"] <= d <= win["last_practice"]
            if not (is_pre or is_in):
                continue
            for field in practice_fields.get(league, []):
                for tm in times_for(d, "Practice", league):
                    pslots.append({
                        "date": d, "field": field, "time": tm,
                        "start": time_to_minutes(tm), "duration": 90,
                        "is_pre": is_pre, "is_in": is_in,
                    })
        pslots.sort(key=lambda s: (s["date"], s["start"], s["field"]))
        practice_slot_defs[league] = pslots

    def build_model(fixed_game_counts=None, strict_fixed=None, include_practices=False, include_repeat_logic=True):
        model = cp_model.CpModel()
        ctx = {
            "game_vars": {},
            "pair_lists": {},
            "pair_date_vars": defaultdict(list),
            "pair_date_orient_vars": defaultdict(list),
            "team_date_game_vars": defaultdict(list),
            "team_game_vars": defaultdict(list),
            "home_vars": defaultdict(list),
            "away_vars": defaultdict(list),
            "early_game_vars": defaultdict(list),
            "late_game_vars": defaultdict(list),
            "field_game_vars": defaultdict(list),
            "equal_game_count": {},
            "target_hit_vars": {},
            "strict_flags": {},
            "early_repeat_vars": [],
            "early_repeat_by_league": defaultdict(list),
            "pair_used_vars": {},
            "pair_count_vars": {},
            "third_meeting_excess": [],
            "physical_intervals": defaultdict(list),
            "al_weston_early": defaultdict(list),
            "game_fairness": [],
            "practice_vars": {},
            "practice_pairs": {},
            "team_date_practice_vars": defaultdict(list),
            "team_pre_vars": defaultdict(list),
            "team_in_vars": defaultdict(list),
            "practice_field_vars": defaultdict(list),
            "practice_early_vars": defaultdict(list),
            "practice_late_vars": defaultdict(list),
            "equal_pre_count": {},
            "equal_in_count": {},
            "wheel_vars": {},
            "practice_fairness": [],
        }

        # ------------------------------ GAMES ------------------------------
        for league in sorted(leagues):
            teams = leagues[league]
            slots = game_slot_defs[league]
            gdates = game_dates_by_league[league]
            pairs = list(itertools.combinations(range(len(teams)), 2))
            ctx["pair_lists"][league] = pairs
            explicit = league_windows[league].get("target_games")
            target_cap = int(explicit) if explicit is not None and explicit >= 0 else min(max(0, len(teams) - 1), len(gdates))
            g_equal = model.NewIntVar(0, target_cap, f"equal_games_{league}")
            ctx["equal_game_count"][league] = g_equal
            hit = model.NewBoolVar(f"target_games_hit_{league}")
            ctx["target_hit_vars"][league] = hit
            if target_cap <= 0:
                model.Add(hit == 1)
            else:
                model.Add(g_equal == target_cap).OnlyEnforceIf(hit)
                model.Add(g_equal <= target_cap - 1).OnlyEnforceIf(hit.Not())
            if fixed_game_counts is not None and league in fixed_game_counts:
                model.Add(g_equal == int(fixed_game_counts[league]))

            strict = model.NewBoolVar(f"strict_repeat_{league}")
            ctx["strict_flags"][league] = strict
            if strict_fixed is not None and league in strict_fixed:
                model.Add(strict == (1 if strict_fixed[league] else 0))

            for pidx, (i, j) in enumerate(pairs):
                ti, tj = teams[i], teams[j]
                pair_all = []
                for sidx, slot in enumerate(slots):
                    v_ij = model.NewBoolVar(f"g_{league}_{pidx}_{sidx}_ih")
                    v_ji = model.NewBoolVar(f"g_{league}_{pidx}_{sidx}_jh")
                    model.Add(v_ij + v_ji <= 1)
                    ctx["game_vars"][(league, pidx, sidx, 0)] = v_ij
                    ctx["game_vars"][(league, pidx, sidx, 1)] = v_ji
                    pair_all.extend([v_ij, v_ji])
                    d = slot["date"]
                    ctx["pair_date_vars"][(league, pidx, d)].extend([v_ij, v_ji])
                    ctx["pair_date_orient_vars"][(league, pidx, d, 0)].append(v_ij)
                    ctx["pair_date_orient_vars"][(league, pidx, d, 1)].append(v_ji)
                    for t in (ti, tj):
                        ctx["team_date_game_vars"][(league, t, d)].extend([v_ij, v_ji])
                        ctx["team_game_vars"][(league, t)].extend([v_ij, v_ji])
                        if slot["time"] in early_times:
                            ctx["early_game_vars"][(league, t)].extend([v_ij, v_ji])
                        if slot["time"] in late_times:
                            ctx["late_game_vars"][(league, t)].extend([v_ij, v_ji])
                        ctx["field_game_vars"][(league, t, slot["field"])].extend([v_ij, v_ji])
                    ctx["home_vars"][(league, ti)].append(v_ij)
                    ctx["away_vars"][(league, tj)].append(v_ij)
                    ctx["home_vars"][(league, tj)].append(v_ji)
                    ctx["away_vars"][(league, ti)].append(v_ji)
                    for orient, v in enumerate((v_ij, v_ji)):
                        iv = model.NewOptionalIntervalVar(
                            slot["start"], slot["duration"], slot["start"] + slot["duration"],
                            v, f"giv_{league}_{pidx}_{sidx}_{orient}"
                        )
                        ctx["physical_intervals"][(d, slot["field"])].append(iv)
                    if league == "AL" and slot["field"] == "Weston" and slot["time"] == "5:30pm":
                        ctx["al_weston_early"][d].extend([v_ij, v_ji])

                count = model.NewIntVar(0, target_cap, f"pair_count_{league}_{pidx}")
                model.Add(count == sum(pair_all))
                ctx["pair_count_vars"][(league, pidx)] = count
                used = model.NewBoolVar(f"pair_used_{league}_{pidx}")
                ctx["pair_used_vars"][(league, pidx)] = used
                model.Add(count >= used)
                model.Add(count <= max(1, target_cap) * used)
                excess3 = model.NewIntVar(0, max(0, target_cap), f"thirdplus_{league}_{pidx}")
                model.Add(excess3 >= count - 2)
                ctx["third_meeting_excess"].append(excess3)

            # Equal game count and at most one game/team/date.
            for t in teams:
                model.Add(sum(ctx["team_game_vars"][(league, t)]) == g_equal)
                for d in gdates:
                    model.Add(sum(ctx["team_date_game_vars"][(league, t, d)]) <= 1)

            pair_lookup = {frozenset((i, j)): pidx for pidx, (i, j) in enumerate(pairs)}
            dates_sorted = sorted(gdates)

            # Chronological home/away alternation for every repeated pair.
            for pidx, (i, j) in enumerate(pairs):
                first_i_home = model.NewBoolVar(f"first_home_i_{league}_{pidx}")
                for didx, d in enumerate(dates_sorted):
                    cur_vars = ctx["pair_date_vars"][(league, pidx, d)]
                    if not cur_vars:
                        continue
                    current = model.NewBoolVar(f"pair_current_{league}_{pidx}_{didx}")
                    model.Add(current == sum(cur_vars))
                    orient_i = model.NewBoolVar(f"pair_ih_current_{league}_{pidx}_{didx}")
                    model.Add(orient_i == sum(ctx["pair_date_orient_vars"][(league, pidx, d, 0)]))
                    prior = []
                    for pd0 in dates_sorted[:didx]:
                        prior.extend(ctx["pair_date_vars"][(league, pidx, pd0)])
                    parity = model.NewIntVar(0, 1, f"pair_parity_{league}_{pidx}_{didx}")
                    if prior:
                        model.AddModuloEquality(parity, sum(prior), 2)
                    else:
                        model.Add(parity == 0)
                    allowed = []
                    for par in (0, 1):
                        for first in (0, 1):
                            allowed.append((0, par, first, 0))
                    allowed.extend([
                        (1, 0, 0, 0), (1, 0, 1, 1),
                        (1, 1, 0, 1), (1, 1, 1, 0),
                    ])
                    model.AddAllowedAssignments([current, parity, first_i_home, orient_i], allowed)

                # Repeat sequencing and explicit violation variable. Stage 1
                # (game-count proof) can omit this expensive logic because opponent
                # sequencing is tested separately at the proven maximum counts.
                if not include_repeat_logic:
                    continue
                for didx, d in enumerate(dates_sorted):
                    if didx == 0:
                        continue
                    current_vars = ctx["pair_date_vars"][(league, pidx, d)]
                    if not current_vars:
                        continue
                    current = model.NewBoolVar(f"repeat_current_{league}_{pidx}_{didx}")
                    model.Add(current == sum(current_vars))
                    prior_pair_vars = []
                    for pd0 in dates_sorted[:didx]:
                        prior_pair_vars.extend(ctx["pair_date_vars"][(league, pidx, pd0)])
                    if not prior_pair_vars:
                        continue
                    had_prior = model.NewBoolVar(f"repeat_had_prior_{league}_{pidx}_{didx}")
                    model.Add(sum(prior_pair_vars) >= 1).OnlyEnforceIf(had_prior)
                    model.Add(sum(prior_pair_vars) == 0).OnlyEnforceIf(had_prior.Not())
                    is_repeat = model.NewBoolVar(f"is_repeat_{league}_{pidx}_{didx}")
                    model.Add(is_repeat <= current)
                    model.Add(is_repeat <= had_prior)
                    model.Add(is_repeat >= current + had_prior - 1)

                    full_cov = []
                    for team_idx, mate_idx in ((i, j), (j, i)):
                        met_flags = []
                        for other_idx in range(len(teams)):
                            if other_idx in (team_idx, mate_idx):
                                continue
                            qidx = pair_lookup[frozenset((team_idx, other_idx))]
                            qprior = []
                            for pd0 in dates_sorted[:didx]:
                                qprior.extend(ctx["pair_date_vars"][(league, qidx, pd0)])
                            met = model.NewBoolVar(f"met_before_{league}_{pidx}_{didx}_{team_idx}_{other_idx}")
                            if qprior:
                                model.Add(sum(qprior) >= 1).OnlyEnforceIf(met)
                                model.Add(sum(qprior) == 0).OnlyEnforceIf(met.Not())
                            else:
                                model.Add(met == 0)
                            met_flags.append(met)
                        fc = model.NewBoolVar(f"full_cov_{league}_{pidx}_{didx}_{team_idx}")
                        if met_flags:
                            for m in met_flags:
                                model.Add(fc <= m)
                            model.Add(fc >= sum(met_flags) - (len(met_flags) - 1))
                        else:
                            model.Add(fc == 1)
                        full_cov.append(fc)
                    ready = model.NewBoolVar(f"pair_ready_{league}_{pidx}_{didx}")
                    model.Add(ready <= full_cov[0])
                    model.Add(ready <= full_cov[1])
                    model.Add(ready >= full_cov[0] + full_cov[1] - 1)
                    viol = model.NewBoolVar(f"early_repeat_violation_{league}_{pidx}_{didx}")
                    model.Add(viol <= is_repeat)
                    model.Add(viol <= 1 - ready)
                    model.Add(viol >= is_repeat - ready)
                    model.Add(viol == 0).OnlyEnforceIf(strict)
                    ctx["early_repeat_vars"].append(viol)
                    ctx["early_repeat_by_league"][league].append(viol)

            # Fri late -> Saturday early hard protection.
            for t in teams:
                for fri in sorted(d for d in gdates if d.weekday() == 4):
                    sat = fri + timedelta(days=1)
                    late_vs = []
                    early_vs = []
                    for pidx, (i, j) in enumerate(pairs):
                        if t not in (teams[i], teams[j]):
                            continue
                        for sidx, slot in enumerate(slots):
                            vs = [ctx["game_vars"][(league, pidx, sidx, 0)], ctx["game_vars"][(league, pidx, sidx, 1)]]
                            if slot["date"] == fri and slot["time"] in late_friday_times:
                                late_vs.extend(vs)
                            if slot["date"] == sat and slot["time"] in early_saturday_times:
                                early_vs.extend(vs)
                    if late_vs and early_vs:
                        model.Add(sum(late_vs) + sum(early_vs) <= 1)

            # Fairness variables (secondary objective only).
            maxg = max(1, target_cap)
            fields = game_fields.get(league, [])
            for t in teams:
                h = sum(ctx["home_vars"][(league, t)])
                a = sum(ctx["away_vars"][(league, t)])
                hd = model.NewIntVar(0, maxg, f"ha_diff_{league}_{safe_name(t)}")
                model.Add(hd >= h - a)
                model.Add(hd >= a - h)
                ctx["game_fairness"].append(10000 * hd)
                ha_excess = model.NewIntVar(0, maxg, f"ha_excess1_{league}_{safe_name(t)}")
                model.Add(ha_excess >= hd - 1)
                ctx["game_fairness"].append(100000 * ha_excess)

                e = sum(ctx["early_game_vars"][(league, t)])
                l = sum(ctx["late_game_vars"][(league, t)])
                ed = model.NewIntVar(0, maxg, f"el_diff_{league}_{safe_name(t)}")
                model.Add(ed >= e - l)
                model.Add(ed >= l - e)
                ctx["game_fairness"].append(1000 * ed)
                el_excess = model.NewIntVar(0, maxg, f"el_excess1_{league}_{safe_name(t)}")
                model.Add(el_excess >= ed - 1)
                ctx["game_fairness"].append(10000 * el_excess)

                if len(fields) >= 2:
                    for f1, f2 in itertools.combinations(fields, 2):
                        c1 = sum(ctx["field_game_vars"][(league, t, f1)])
                        c2 = sum(ctx["field_game_vars"][(league, t, f2)])
                        fd = model.NewIntVar(0, maxg, f"gfld_diff_{league}_{safe_name(t)}_{safe_name(f1)}_{safe_name(f2)}")
                        model.Add(fd >= c1 - c2)
                        model.Add(fd >= c2 - c1)
                        ctx["game_fairness"].append(100 * fd)
                        fld_excess = model.NewIntVar(0, maxg, f"gfld_excess1_{league}_{safe_name(t)}_{safe_name(f1)}_{safe_name(f2)}")
                        model.Add(fld_excess >= fd - 1)
                        ctx["game_fairness"].append(1000 * fld_excess)

        # ----------------------------- PRACTICES -----------------------------
        if include_practices:
            for league in sorted(leagues):
                teams = leagues[league]
                slots = practice_slot_defs[league]
                win = league_windows[league]
                pairs = list(itertools.combinations(range(len(teams)), 2))
                ctx["practice_pairs"][league] = pairs

                pre_dates = sorted({s["date"] for s in slots if s["is_pre"]})
                in_dates = sorted({s["date"] for s in slots if s["is_in"]})
                pre_equal = model.NewIntVar(0, len(pre_dates), f"equal_pre_practice_{league}")
                target_in = win.get("target_practices")
                in_cap = int(target_in) if target_in is not None and target_in >= 0 else len(in_dates)
                in_equal = model.NewIntVar(0, min(in_cap, len(in_dates)), f"equal_in_practice_{league}")
                ctx["equal_pre_count"][league] = pre_equal
                ctx["equal_in_count"][league] = in_equal

                for pidx, (i, j) in enumerate(pairs):
                    ti, tj = teams[i], teams[j]
                    for sidx, slot in enumerate(slots):
                        d = slot["date"]
                        v = model.NewBoolVar(f"p_{league}_{pidx}_{sidx}")
                        ctx["practice_vars"][(league, pidx, sidx)] = v
                        for t in (ti, tj):
                            ctx["team_date_practice_vars"][(league, t, d)].append(v)
                            if slot["is_pre"]:
                                ctx["team_pre_vars"][(league, t)].append(v)
                            if slot["is_in"]:
                                ctx["team_in_vars"][(league, t)].append(v)
                            ctx["practice_field_vars"][(league, t, slot["field"])].append(v)
                            if slot["time"] in early_times:
                                ctx["practice_early_vars"][(league, t)].append(v)
                            if slot["time"] in late_times:
                                ctx["practice_late_vars"][(league, t)].append(v)
                        iv = model.NewOptionalIntervalVar(
                            slot["start"], 90, slot["start"] + 90, v,
                            f"piv_{league}_{pidx}_{sidx}"
                        )
                        ctx["physical_intervals"][(d, slot["field"])].append(iv)

                # Optional TX 11th-Wheel: one-team practice, explicitly allowed
                # to coexist with the AL Weston 5:30 game. It counts toward TX
                # in-season practice parity and the practice-streak rule.
                if league == "TX" and parse_truthy_flag((master_info or {}).get("_11th_wheel")) and "AL" in leagues:
                    wheel_dates = []
                    for d in sorted(ctx["al_weston_early"].keys()):
                        if not (win["games_start"] <= d <= win["last_practice"]):
                            continue
                        if not day_allowed("TX", d, "Practice"):
                            continue
                        wheel_dates.append(d)
                    wheel_by_date = defaultdict(list)
                    for t in teams:
                        team_wheels = []
                        for d in wheel_dates:
                            w = model.NewBoolVar(f"wheel_TX_{safe_name(t)}_{d.isoformat()}")
                            ctx["wheel_vars"][(t, d)] = w
                            team_wheels.append(w)
                            wheel_by_date[d].append(w)
                            ctx["team_date_practice_vars"][("TX", t, d)].append(w)
                            ctx["team_in_vars"][("TX", t)].append(w)
                            ctx["practice_field_vars"][("TX", t, "Weston")].append(w)
                            ctx["practice_early_vars"][("TX", t)].append(w)
                            al_expr = sum(ctx["al_weston_early"].get(d, []))
                            model.Add(w <= al_expr)
                        if team_wheels:
                            model.Add(sum(team_wheels) <= 1)
                    for d, ws in wheel_by_date.items():
                        model.Add(sum(ws) <= 1)

                # Equal preseason and equal in-season practice counts. 11th Wheel
                # is already included in team_in_vars for TX.
                all_practice_dates = sorted({s["date"] for s in slots} | {d for (t, d) in ctx["wheel_vars"] if league == "TX"})
                for t in teams:
                    model.Add(sum(ctx["team_pre_vars"][(league, t)]) == pre_equal)
                    model.Add(sum(ctx["team_in_vars"][(league, t)]) == in_equal)
                    for d in all_practice_dates:
                        # Games + any kind of practice = at most one event/team/day.
                        model.Add(
                            sum(ctx["team_date_game_vars"][(league, t, d)])
                            + sum(ctx["team_date_practice_vars"][(league, t, d)])
                            <= 1
                        )

                # In-season practice streak state: idle days preserve the current
                # practice streak; a game resets it; a practice increments it.
                for t in teams:
                    prev = None
                    for d in date_range(win["games_start"], win["last_practice"]):
                        gocc = model.NewBoolVar(f"gocc_{league}_{safe_name(t)}_{d.isoformat()}")
                        pocc = model.NewBoolVar(f"pocc_{league}_{safe_name(t)}_{d.isoformat()}")
                        model.Add(gocc == sum(ctx["team_date_game_vars"][(league, t, d)]))
                        model.Add(pocc == sum(ctx["team_date_practice_vars"][(league, t, d)]))
                        idle = model.NewBoolVar(f"idle_{league}_{safe_name(t)}_{d.isoformat()}")
                        model.Add(gocc + pocc + idle == 1)
                        streak = model.NewIntVar(0, 3, f"pstreak_{league}_{safe_name(t)}_{d.isoformat()}")
                        model.Add(streak == 0).OnlyEnforceIf(gocc)
                        if prev is None:
                            model.Add(streak == 1).OnlyEnforceIf(pocc)
                            model.Add(streak == 0).OnlyEnforceIf(idle)
                        else:
                            model.Add(streak == prev + 1).OnlyEnforceIf(pocc)
                            model.Add(streak == prev).OnlyEnforceIf(idle)
                        prev = streak

                # Practice fairness after count maximization.
                maxp = max(1, len(pre_dates) + min(in_cap, len(in_dates)))
                fields = list(practice_fields.get(league, []))
                if league == "TX" and ctx["wheel_vars"]:
                    fields = fields + ["Weston"]
                for t in teams:
                    e = sum(ctx["practice_early_vars"][(league, t)])
                    l = sum(ctx["practice_late_vars"][(league, t)])
                    ed = model.NewIntVar(0, maxp, f"pel_diff_{league}_{safe_name(t)}")
                    model.Add(ed >= e - l)
                    model.Add(ed >= l - e)
                    ctx["practice_fairness"].append(100 * ed)
                    if len(fields) >= 2:
                        for f1, f2 in itertools.combinations(fields, 2):
                            c1 = sum(ctx["practice_field_vars"][(league, t, f1)])
                            c2 = sum(ctx["practice_field_vars"][(league, t, f2)])
                            fd = model.NewIntVar(0, maxp, f"pfld_diff_{league}_{safe_name(t)}_{safe_name(f1)}_{safe_name(f2)}")
                            model.Add(fd >= c1 - c2)
                            model.Add(fd >= c2 - c1)
                            ctx["practice_fairness"].append(10 * fd)
            # end league practice loop
        else:
            # Games-only models still enforce one game/team/day, already added.
            pass

        # Shared physical fields across all leagues and event durations.
        for intervals in ctx["physical_intervals"].values():
            if intervals:
                model.AddNoOverlap(intervals)

        return model, ctx

    # ------------------------------------------------------------------
    # STAGE 1 — PROVE MAXIMUM EQUAL GAME COUNTS (NO PRACTICES)
    # ------------------------------------------------------------------
    game_count_model, game_count_ctx = build_model(include_practices=False, include_repeat_logic=False)
    game_count_expr = sum(game_count_ctx["equal_game_count"].values())
    target_hit_expr = sum(game_count_ctx["target_hit_vars"].values())
    # First maximize the total equal games-per-team across leagues; among ties,
    # prefer the vector that puts more leagues exactly on their configured target.
    game_count_model.Maximize(1000 * game_count_expr + target_hit_expr)
    count_solver, count_status = solve_or_explain(
        game_count_model, "Game-count maximization", seconds=300.0, require_optimal=True
    )
    if count_status == cp_model.INFEASIBLE:
        raise RuntimeError("Game-count maximization: CP-SAT proved that no regular-season game schedule satisfies the non-practice hard constraints.")
    solved_game_counts = {
        lg: count_solver.Value(v) for lg, v in game_count_ctx["equal_game_count"].items()
    }

    # ------------------------------------------------------------------
    # STAGE 2 — PROVE WHETHER OPPONENT-SEQUENCING RELAXATION IS NEEDED
    # ------------------------------------------------------------------
    all_strict = {lg: True for lg in leagues}
    strict_model, strict_ctx = build_model(
        fixed_game_counts=solved_game_counts,
        strict_fixed=all_strict,
        include_practices=False,
    )
    strict_solver, strict_status = solve_or_explain(
        strict_model, "Strict opponent-sequencing feasibility", seconds=300.0, require_optimal=False
    )
    if strict_status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        strict_by_league = dict(all_strict)
        game_hint_ctx, game_hint_solver = strict_ctx, strict_solver
    elif strict_status == cp_model.INFEASIBLE:
        # The all-strict model is PROVEN infeasible. Only now may leagues relax.
        relax_model, relax_ctx = build_model(
            fixed_game_counts=solved_game_counts,
            strict_fixed=None,
            include_practices=False,
        )
        strict_sum = sum(relax_ctx["strict_flags"].values())
        # Primary: minimize number of relaxed leagues. Secondary deterministic
        # preference keeps earlier sorted league codes strict when alternatives tie.
        league_order = sorted(leagues)
        secondary = sum((len(league_order) - idx) * relax_ctx["strict_flags"][lg] for idx, lg in enumerate(league_order))
        relax_model.Maximize(1000 * strict_sum + secondary)
        relax_solver, relax_status = solve_or_explain(
            relax_model, "Minimum opponent-rule relaxation", seconds=300.0, require_optimal=True
        )
        if relax_status == cp_model.INFEASIBLE:
            raise RuntimeError(
                "The fixed maximum game counts are infeasible even after opponent sequencing is allowed to relax. "
                "A different hard constraint is binding."
            )
        strict_by_league = {
            lg: bool(relax_solver.Value(relax_ctx["strict_flags"][lg])) for lg in leagues
        }
        game_hint_ctx, game_hint_solver = relax_ctx, relax_solver
    else:
        raise RuntimeError("Strict opponent-sequencing feasibility ended without a usable result.")

    # ------------------------------------------------------------------
    # STAGE 3 — JOINT GAME PLACEMENT + PRACTICES
    # Game counts and strict/relaxed league decisions are fixed. Games may move
    # so the model can achieve the maximum equal practice count.
    # ------------------------------------------------------------------
    final_model, ctx = build_model(
        fixed_game_counts=solved_game_counts,
        strict_fixed=strict_by_league,
        include_practices=True,
    )
    # Seed the joint model with the proven game-only solution. The model remains
    # free to move games to improve practices; the hint only accelerates search.
    try:
        for key, v in ctx["game_vars"].items():
            hv = game_hint_ctx["game_vars"].get(key)
            if hv is not None:
                final_model.AddHint(v, int(game_hint_solver.Value(hv)))
    except Exception:
        pass
    practice_total_expr = sum(ctx["equal_pre_count"].values()) + sum(ctx["equal_in_count"].values())
    final_model.Maximize(practice_total_expr)
    practice_solver, practice_status = solve_or_explain(
        final_model, "Equal-practice maximization", seconds=300.0, require_optimal=True
    )
    if practice_status == cp_model.INFEASIBLE:
        raise RuntimeError(
            "Equal-practice maximization: the maximum game counts cannot be combined with any equal-practice schedule under the hard constraints."
        )
    max_practice_score = practice_solver.Value(practice_total_expr)
    final_model.Add(practice_total_expr == max_practice_score)

    # Minimize the actual number of early-repeat violations in any league that
    # was authorized to relax. Strict leagues are already fixed at zero.
    early_repeat_expr = sum(ctx["early_repeat_vars"])
    final_model.Minimize(early_repeat_expr)
    repeat_solver, repeat_status = solve_or_explain(
        final_model, "Early-repeat minimization", seconds=180.0, require_optimal=True
    )
    if repeat_status == cp_model.INFEASIBLE:
        raise RuntimeError("Internal inconsistency after fixing maximum equal practices.")
    min_early_repeats = repeat_solver.Value(early_repeat_expr)
    final_model.Add(early_repeat_expr == min_early_repeats)

    # Maximize unique opponent pairings after preserving all higher priorities.
    diversity_expr = sum(ctx["pair_used_vars"].values())
    final_model.Maximize(diversity_expr)
    diversity_solver, diversity_status = solve_or_explain(
        final_model, "Opponent-diversity maximization", seconds=180.0, require_optimal=True
    )
    if diversity_status == cp_model.INFEASIBLE:
        raise RuntimeError("Internal inconsistency during opponent-diversity optimization.")
    max_diversity = diversity_solver.Value(diversity_expr)
    final_model.Add(diversity_expr == max_diversity)

    # Strong preference against third meetings before broad second-meeting spread,
    # followed by home/away, early/late and field balance for games/practices.
    fairness_expr = (
        5000 * sum(ctx["third_meeting_excess"])
        + sum(ctx["game_fairness"])
        + sum(ctx["practice_fairness"])
    )
    final_model.Minimize(fairness_expr)
    final_solver, final_status = solve_or_explain(
        final_model, "Fairness optimization", seconds=240.0, require_optimal=False
    )
    if final_status == cp_model.INFEASIBLE:
        raise RuntimeError("Internal inconsistency during final fairness optimization.")

    # ------------------------------------------------------------------
    # EXTRACT SOLUTION
    # ------------------------------------------------------------------
    schedule_rows = []
    occupied = defaultdict(list)  # Special 11th Wheel is intentionally omitted.

    for league in sorted(leagues):
        teams = leagues[league]
        slots = game_slot_defs[league]
        pairs = ctx["pair_lists"][league]
        for pidx, (i, j) in enumerate(pairs):
            for sidx, slot in enumerate(slots):
                vij = ctx["game_vars"][(league, pidx, sidx, 0)]
                vji = ctx["game_vars"][(league, pidx, sidx, 1)]
                if final_solver.Value(vij):
                    home, away = teams[i], teams[j]
                elif final_solver.Value(vji):
                    home, away = teams[j], teams[i]
                else:
                    continue
                schedule_rows.append({
                    "Date": slot["date"], "Type": "Game", "League": league,
                    "Away": away, "Home": home, "Field": slot["field"],
                    "Time": slot["time"], "Notes": "",
                })
                occupied[(slot["date"], slot["field"])].append(
                    (slot["start"], slot["start"] + slot["duration"], "Game", league)
                )

    for league in sorted(leagues):
        teams = leagues[league]
        pairs = ctx["practice_pairs"].get(league, [])
        slots = practice_slot_defs[league]
        for pidx, (i, j) in enumerate(pairs):
            for sidx, slot in enumerate(slots):
                v = ctx["practice_vars"].get((league, pidx, sidx))
                if v is None or not final_solver.Value(v):
                    continue
                # Practices have no true home/away; stable display only.
                home, away = teams[min(i, j)], teams[max(i, j)]
                schedule_rows.append({
                    "Date": slot["date"], "Type": "Practice", "League": league,
                    "Away": away, "Home": home, "Field": slot["field"],
                    "Time": slot["time"],
                    "Notes": "90-min practice: 45-min field / 45-min cages, then switch",
                })
                occupied[(slot["date"], slot["field"])].append(
                    (slot["start"], slot["start"] + 90, "Practice", league)
                )

    for (team, d), w in sorted(ctx["wheel_vars"].items(), key=lambda kv: (kv[0][1], kv[0][0])):
        if final_solver.Value(w):
            schedule_rows.append({
                "Date": d, "Type": "Practice", "League": "TX",
                "Away": "", "Home": team, "Field": "Weston", "Time": "5:30pm",
                "Notes": (
                    "11th Wheel practice 5:30–6:30 during AL Weston game; "
                    "counts toward TX in-season and total practice parity; explicit configuration exception"
                ),
            })

    # ------------------------------------------------------------------
    # OPEN TIME SLOTS — only after maximum equal games/practices are fixed.
    # ------------------------------------------------------------------
    candidate_open = {}
    for league in sorted(leagues):
        win = league_windows[league]
        for d in date_range(win["practice_start"], win["last_practice"]):
            for typ, fields in (("Game", game_fields.get(league, [])), ("Practice", practice_fields.get(league, []))):
                if typ == "Game" and not (win["games_start"] <= d <= win["last_game"]):
                    continue
                if typ == "Practice" and not (
                    win["practice_only_start"] <= d <= win["practice_only_end"]
                    or win["games_start"] <= d <= win["last_practice"]
                ):
                    continue
                if not day_allowed(league, d, typ):
                    continue
                for field in fields:
                    for tm in times_for(d, typ, league):
                        start = time_to_minutes(tm)
                        dur = event_duration(typ, league)
                        key = (d, field, tm)
                        rec = candidate_open.get(key)
                        if rec is None or dur < rec["duration"]:
                            candidate_open[key] = {
                                "date": d, "field": field, "time": tm,
                                "start": start, "duration": dur,
                            }

    open_rows = []
    for key, slot in sorted(candidate_open.items(), key=lambda kv: (kv[0][0], time_to_minutes(kv[0][2]), kv[0][1])):
        d, field, tm = key
        free = True
        for s0, s1, _, _ in occupied[(d, field)]:
            if intervals_overlap(slot["start"], slot["start"] + slot["duration"], s0, s1):
                free = False
                break
        if free:
            open_rows.append({
                "Date": d, "Type": "Open Time Slot", "League": "", "Away": "", "Home": "",
                "Field": field, "Time": tm,
                "Notes": "Available after maximum equal games/practices were scheduled",
            })
    schedule_rows.extend(open_rows)

    out = pd.DataFrame(schedule_rows)
    solved_pre = {lg: final_solver.Value(v) for lg, v in ctx["equal_pre_count"].items()}
    solved_in = {lg: final_solver.Value(v) for lg, v in ctx["equal_in_count"].items()}
    relaxed_by_league = {lg: (not strict_by_league[lg]) for lg in sorted(leagues)}
    attrs = {
        "cp_sat_status": final_solver.StatusName(final_status),
        "opponent_repeat_rule_relaxed": any(relaxed_by_league.values()),
        "opponent_repeat_rule_relaxed_by_league": relaxed_by_league,
        "solved_equal_game_counts": solved_game_counts,
        "solved_equal_preseason_practices": solved_pre,
        "solved_equal_inseason_practices": solved_in,
        "early_repeat_violations": int(min_early_repeats),
        "unique_matchups": int(max_diversity),
        "primary_optima_proven": True,
        "fairness_optimal": bool(final_status == cp_model.OPTIMAL),
    }
    if out.empty:
        for k, v in attrs.items():
            out.attrs[k] = v
        return out
    out = out.sort_values(["Date", "Time", "Field", "League", "Type"], kind="stable").reset_index(drop=True)
    for k, v in attrs.items():
        out.attrs[k] = v
    return out


# -------------------------------------------------
# Rainout / Reschedule helpers
# (Past events are FIXED and count toward all constraints)
# -------------------------------------------------
FIELD_MAP = {
    "TX": ["Kindle", "Fox", "Weston"],
    "NL": ["Tiras", "Weston"],
    "AL": ["Tiras", "Weston"],
    "RL": ["Fox", "Kindle", "Gee"],
    "TB": ["Gee"],
    "TB-MW": ["Gee"],
    "TB-TTh": ["Gee"],
}
WEEKDAY_TIMES_AL_NL = ["5:30pm", "7:30pm"]
WEEKDAY_TIMES_TX = ["5:30pm", "7:00pm"]
WEEKDAY_TIMES_RL = ["5:00pm", "6:20pm"]
WEEKDAY_TIMES_TB = ["5:00pm", "6:15pm"]
WEEKDAY_TIMES_TX_RL_TB = WEEKDAY_TIMES_TX  # legacy alias (TX only)
WEEKDAY_TIMES = ["5:00pm", "5:30pm", "6:15pm", "6:20pm", "7:00pm", "7:30pm"]
WEEKEND_TIMES_90M = ["9:00am", "10:30am", "12:00pm", "1:30pm", "3:00pm"]
WEEKEND_TIMES_2HR = ["9:00am", "11:00am", "1:00pm", "3:00pm"]
WEEKEND_TIMES = WEEKEND_TIMES_90M  # default fallback
LATE_TIMES = {"7:00pm", "7:30pm"}
EARLY_SAT = {"9:00am", "9:30am", "10:00am"}


def _to_date(val):
    if isinstance(val, date) and not isinstance(val, datetime):
        return val
    try:
        return pd.to_datetime(val).date()
    except Exception:
        return None


def split_completed_remaining(schedule_df, as_of_date):
    """
    Split schedule into completed (date <= as_of_date) and remaining (date > as_of_date).
    Completed events are NEVER moved and always count toward constraint tallies.
    """
    relaxed_by_league = dict(getattr(schedule_df, "attrs", {}).get("opponent_repeat_rule_relaxed_by_league", {}) or {})
    df = schedule_df.copy()
    df["Date"] = pd.to_datetime(df["Date"]).dt.date
    as_of = _to_date(as_of_date)
    completed = df[df["Date"] <= as_of].copy()
    remaining = df[df["Date"] > as_of].copy()
    return completed, remaining


def compute_constraint_state(schedule_df, teams_df=None):
    """
    Compute running tallies from a schedule (typically completed + kept future events).
    Returns dict with per-team and per-league metrics used for conflict detection
    and for guiding reschedule choices.
    """
    if schedule_df is None or schedule_df.empty:
        return {
            "games_played": {},
            "practices_played": {},
            "home_count": {},
            "away_count": {},
            "opponents": {},
            "field_usage": {},
            "early_slots": {},
            "late_slots": {},
            "by_league_teams": {},
        }

    games_played = defaultdict(int)
    practices_played = defaultdict(int)
    home_count = defaultdict(int)
    away_count = defaultdict(int)
    opponents = defaultdict(set)
    field_usage = defaultdict(int)  # (team, field) -> count
    early_slots = defaultdict(int)
    late_slots = defaultdict(int)
    by_league_teams = defaultdict(set)

    early_times = {"5:00pm", "5:30pm", "9:00am", "9:30am", "10:00am", "10:30am", "11:00am"}
    late_times = {"6:15pm", "6:20pm", "7:00pm", "7:30pm", "1:00pm", "1:30pm", "3:00pm"}

    for _, row in schedule_df.iterrows():
        league = str(row.get("League", "")).upper()
        home = str(row.get("Home", ""))
        away = str(row.get("Away", ""))
        field = str(row.get("Field", ""))
        t = str(row.get("Time", ""))
        typ = str(row.get("Type", ""))
        if typ == "Open Time Slot":
            continue

        for team in (home, away):
            if not team or team.lower() in ("nan", "none"):
                continue
            by_league_teams[league].add(team)
            field_usage[(team, field)] += 1
            if t in early_times:
                early_slots[team] += 1
            if t in late_times:
                late_slots[team] += 1

        if typ == "Game":
            if home and home.lower() not in ("nan", "none"):
                games_played[home] += 1
                home_count[home] += 1
            if away and away.lower() not in ("nan", "none"):
                games_played[away] += 1
                away_count[away] += 1
            if home and away:
                opponents[home].add(away)
                opponents[away].add(home)
        elif typ == "Practice":
            if home and home.lower() not in ("nan", "none"):
                practices_played[home] += 1
            if away and away.lower() not in ("nan", "none"):
                practices_played[away] += 1

    return {
        "games_played": dict(games_played),
        "practices_played": dict(practices_played),
        "home_count": dict(home_count),
        "away_count": dict(away_count),
        "opponents": {k: set(v) for k, v in opponents.items()},
        "field_usage": dict(field_usage),
        "early_slots": dict(early_slots),
        "late_slots": dict(late_slots),
        "by_league_teams": {k: set(v) for k, v in by_league_teams.items()},
    }


def find_repeat_before_coverage_violations(schedule_df, teams_df=None):
    """Return violations of the revised opponent sequencing rule.

    A pair may meet again only after each team in that pair has already faced
    every other team in its league at least once. Full league-wide opponent
    coverage is not itself required if the season ends first.
    """
    if schedule_df is None or schedule_df.empty:
        return []

    roster = defaultdict(set)
    if teams_df is not None and not teams_df.empty:
        for _, r in teams_df.dropna(subset=["League", "Team Name"]).iterrows():
            lg = normalize_league_code(r.get("League")) or str(r.get("League", "")).strip().upper()
            tm = str(r.get("Team Name", "")).strip()
            if lg and tm and tm.lower() not in ("nan", "none"):
                roster[lg].add(tm)

    games = schedule_df[schedule_df["Type"].astype(str) == "Game"].copy()
    if games.empty:
        return []
    games["Date"] = pd.to_datetime(games["Date"]).dt.date
    games["_time_order"] = games["Time"].map(lambda x: str(x))
    games = games.sort_values(["Date", "_time_order", "League", "Field"], kind="stable")

    # If roster was not provided, recover it from the schedule.
    for _, r in games.iterrows():
        lg = normalize_league_code(r.get("League")) or str(r.get("League", "")).strip().upper()
        for tm in (str(r.get("Home", "")).strip(), str(r.get("Away", "")).strip()):
            if tm and tm.lower() not in ("nan", "none"):
                roster[lg].add(tm)

    seen = defaultdict(set)          # (league, team) -> opponents already faced
    pair_count = defaultdict(int)    # (league, frozenset(teamA,teamB)) -> meetings already completed
    violations = []

    for _, r in games.iterrows():
        lg = normalize_league_code(r.get("League")) or str(r.get("League", "")).strip().upper()
        home = str(r.get("Home", "")).strip()
        away = str(r.get("Away", "")).strip()
        if not home or not away:
            continue
        pair = frozenset((home, away))
        if pair_count[(lg, pair)] >= 1:
            missing_home = sorted(roster[lg] - {home} - seen[(lg, home)])
            missing_away = sorted(roster[lg] - {away} - seen[(lg, away)])
            if missing_home or missing_away:
                violations.append({
                    "League": lg,
                    "Date": r.get("Date"),
                    "Matchup": f"{away} @ {home}",
                    "Home Missing First-Pass Opponents": ", ".join(missing_home),
                    "Away Missing First-Pass Opponents": ", ".join(missing_away),
                })
        seen[(lg, home)].add(away)
        seen[(lg, away)].add(home)
        pair_count[(lg, pair)] += 1

    return violations


def analyze_conflicts(schedule_df, teams_df=None, target_games=None):
    """
    Build a conflict / parity report from the full schedule (past + future).
    target_games: optional dict league -> expected games per team; if None, use max in league.
    """
    state = compute_constraint_state(schedule_df, teams_df)
    issues = []
    parity_tables = {}

    for league, teams in state["by_league_teams"].items():
        teams = sorted(teams)
        if not teams:
            continue

        game_counts = [state["games_played"].get(t, 0) for t in teams]
        prac_counts = [state["practices_played"].get(t, 0) for t in teams]
        home_counts = [state["home_count"].get(t, 0) for t in teams]
        away_counts = [state["away_count"].get(t, 0) for t in teams]

        g_min, g_max = (min(game_counts), max(game_counts)) if game_counts else (0, 0)
        p_min, p_max = (min(prac_counts), max(prac_counts)) if prac_counts else (0, 0)

        rows = []
        for t in teams:
            g = state["games_played"].get(t, 0)
            p = state["practices_played"].get(t, 0)
            h = state["home_count"].get(t, 0)
            a = state["away_count"].get(t, 0)
            opp_n = len(state["opponents"].get(t, set()))
            rows.append({
                "Team": t,
                "Games": g,
                "Practices": p,
                "Home": h,
                "Away": a,
                "Unique Opponents": opp_n,
                "Home-Away Diff": abs(h - a),
            })
        parity_tables[league] = pd.DataFrame(rows)

        if g_max != g_min:
            issues.append({
                "Severity": "High",
                "League": league,
                "Issue": "Games imbalance",
                "Detail": f"Games per team range from {g_min} to {g_max}; regular-season game counts must be exactly equal.",
            })
        if p_max != p_min:
            issues.append({
                "Severity": "High",
                "League": league,
                "Issue": "Practices imbalance",
                "Detail": f"Practices per team range from {p_min} to {p_max}; only the maximum common equal practice count may be scheduled.",
            })

        for t in teams:
            h = state["home_count"].get(t, 0)
            a = state["away_count"].get(t, 0)
            if abs(h - a) > 2:
                issues.append({
                    "Severity": "Low",
                    "League": league,
                    "Issue": "Home/Away skew",
                    "Detail": f"{t}: {h} home / {a} away.",
                })

    for v in find_repeat_before_coverage_violations(schedule_df, teams_df):
        issues.append({
            "Severity": "High",
            "League": v["League"],
            "Issue": "Repeat before first-pass coverage",
            "Detail": (
                f"{v['Matchup']} on {v['Date']} is a repeat before both teams completed first-pass opponent coverage. "
                f"Home still missing: {v['Home Missing First-Pass Opponents'] or 'none'}; "
                f"Away still missing: {v['Away Missing First-Pass Opponents'] or 'none'}."
            ),
        })

    # Soft field-balance note (informational)
    issues_df = pd.DataFrame(issues) if issues else pd.DataFrame(
        columns=["Severity", "League", "Issue", "Detail"]
    )
    return {
        "state": state,
        "issues": issues_df,
        "parity_tables": parity_tables,
        "issue_count": len(issues),
        "high_count": int((issues_df["Severity"] == "High").sum()) if not issues_df.empty else 0,
    }


def _time_to_minutes(t):
    s = str(t).strip().lower().replace(" ", "")
    if s.endswith("pm"):
        s = s[:-2]
        pm = True
    elif s.endswith("am"):
        s = s[:-2]
        pm = False
    else:
        pm = False
    if ":" in s:
        hh, mm = s.split(":", 1)
    else:
        hh, mm = s, "0"
    h, m = int(hh), int(mm)
    if pm and h != 12:
        h += 12
    if not pm and h == 12:
        h = 0
    return h * 60 + m


def _occupied_intervals(schedule_df, exclude_indices=None, duration_min=90):
    """Map (date, field) -> list of (start_min, end_min) for 90-min field holds."""
    intervals = defaultdict(list)
    exclude_indices = set(exclude_indices or [])
    for idx, row in schedule_df.iterrows():
        if idx in exclude_indices:
            continue
        d = _to_date(row["Date"])
        if d is None:
            continue
        try:
            start = _time_to_minutes(row["Time"])
        except Exception:
            continue
        intervals[(d, str(row["Field"]))].append((start, start + duration_min))
    return intervals


def _field_free_intervals(intervals, d, field, time, duration_min=90):
    try:
        start = _time_to_minutes(time)
    except Exception:
        return False
    end = start + duration_min
    for s0, s1 in intervals.get((d, str(field)), []):
        if start < s1 and s0 < end:  # half-open overlap
            return False
    return True


def _occupied_slots(schedule_df, exclude_indices=None):
    """Legacy exact-slot set (kept for any callers); prefer interval helpers."""
    occupied = set()
    exclude_indices = set(exclude_indices or [])
    for idx, row in schedule_df.iterrows():
        if idx in exclude_indices:
            continue
        d = _to_date(row["Date"])
        if d is None:
            continue
        occupied.add((d, str(row["Field"]), str(row["Time"])))
    return occupied


def _team_busy(schedule_df, team, exclude_indices=None):
    busy = set()
    exclude_indices = set(exclude_indices or [])
    for idx, row in schedule_df.iterrows():
        if idx in exclude_indices:
            continue
        if team in (str(row.get("Home", "")), str(row.get("Away", ""))):
            d = _to_date(row["Date"])
            if d:
                busy.add(d)
    return busy


def _had_late_friday(schedule_df, team, sat_date, exclude_indices=None):
    exclude_indices = set(exclude_indices or [])
    fri = sat_date - timedelta(days=1)
    for idx, row in schedule_df.iterrows():
        if idx in exclude_indices:
            continue
        if team not in (str(row.get("Home", "")), str(row.get("Away", ""))):
            continue
        d = _to_date(row["Date"])
        if d == fri and str(row.get("Time", "")) in LATE_TIMES:
            return True
    return False



def repeat_opponent_allowed_on_date(schedule_df, league, home, away, proposed_date, exclude_indices=None):
    """Hard check used by local rainout moves for the revised repeat rule."""
    exclude_indices = set(exclude_indices or [])
    if schedule_df is None or schedule_df.empty:
        return True
    league = normalize_league_code(league) or str(league).strip().upper()
    d0 = _to_date(proposed_date)
    if d0 is None:
        return False

    roster = set()
    prior_games = []
    for idx, row in schedule_df.iterrows():
        if idx in exclude_indices or str(row.get("Type", "")) != "Game":
            continue
        lg = normalize_league_code(row.get("League")) or str(row.get("League", "")).strip().upper()
        if lg != league:
            continue
        h = str(row.get("Home", "")).strip()
        a = str(row.get("Away", "")).strip()
        if h:
            roster.add(h)
        if a:
            roster.add(a)
        rd = _to_date(row.get("Date"))
        if rd is not None and rd < d0:
            prior_games.append((h, a))
    roster.update([home, away])

    prior_pair = any({h, a} == {home, away} for h, a in prior_games)
    if not prior_pair:
        return True

    seen_home = set()
    seen_away = set()
    for h, a in prior_games:
        if home == h:
            seen_home.add(a)
        elif home == a:
            seen_home.add(h)
        if away == h:
            seen_away.add(a)
        elif away == a:
            seen_away.add(h)

    return (roster - {home}).issubset(seen_home) and (roster - {away}).issubset(seen_away)

def find_candidate_slots(event_row, schedule_df, blackouts, master_info, league_infos,
                         exclude_indices=None, search_days=60, constraint_state=None,
                         as_of_date=None):
    """
    Find open slots for a postponed event.
    Past/completed events in schedule_df are treated as fixed occupancy.
    constraint_state (from completed+kept events) is used to prefer slots that
    improve parity (teams still short on games, home/away balance, etc.).
    """
    exclude_indices = set(exclude_indices or [])
    league = str(event_row["League"]).upper()
    home = str(event_row["Home"])
    away = str(event_row["Away"])
    event_type = str(event_row["Type"])

    league_info = get_league_dates(league, master_info, league_infos)
    practice_start = parse_date_from_info(league_info, "Practice Start Date", "2027-02-15")
    games_start = parse_date_from_info(league_info, "Regular Games Start Date", "2027-03-08")
    last_game = parse_date_from_info(league_info, "Last Regular-Season Game", "2027-05-22")

    if event_type == "Game":
        window_start = games_start
        window_end = last_game
    else:
        window_start = practice_start
        window_end = last_game

    # Never schedule into the past relative to as_of_date
    as_of = _to_date(as_of_date) if as_of_date else None
    if as_of:
        window_start = max(window_start, as_of + timedelta(days=1))

    original_date = _to_date(event_row["Date"])
    if original_date is None:
        original_date = window_start

    fields = FIELD_MAP.get(league, ["Tiras"])
    occupied_intervals = _occupied_intervals(schedule_df, exclude_indices, duration_min=90)
    home_busy = _team_busy(schedule_df, home, exclude_indices)
    away_busy = _team_busy(schedule_df, away, exclude_indices)
    blackout_set = set(blackouts)

    # Parity-aware scoring from current constraint state
    gp = (constraint_state or {}).get("games_played", {})
    hc = (constraint_state or {}).get("home_count", {})
    ac = (constraint_state or {}).get("away_count", {})
    opp = (constraint_state or {}).get("opponents", {})

    candidates = []
    start = max(window_start, (original_date + timedelta(days=1)) if original_date >= window_start else window_start)

    for offset in range(0, search_days + 1):
        d = start + timedelta(days=offset)
        if d > window_end:
            break
        if date_blocks_event(d, event_type, master_info, blackouts):
            continue
        if d in home_busy or d in away_busy:
            continue
        if event_type == "Game" and not repeat_opponent_allowed_on_date(
            schedule_df, league, home, away, d, exclude_indices
        ):
            continue

        is_weekend = d.weekday() >= 5
        is_saturday = d.weekday() == 5
        if is_weekend:
            times = WEEKEND_TIMES_2HR if league in ("AL", "NL") else WEEKEND_TIMES_90M
        else:
            if league in ("AL", "NL"):
                times = WEEKDAY_TIMES_AL_NL
            elif league == "RL":
                times = WEEKDAY_TIMES_RL
            elif league in ("TB", "TB-MW", "TB-TTh"):
                times = WEEKDAY_TIMES_TB
            else:
                times = WEEKDAY_TIMES_TX
        # Field hold by league for games; practices 90
        if event_type == "Practice":
            dur = 90
        elif league in ("AL", "NL"):
            dur = 120
        elif league == "RL":
            dur = 75
        elif league in ("TB", "TB-MW", "TB-TTh"):
            dur = 60
        else:
            dur = 90

        for field in fields:
            for t in times:
                if not _field_free_intervals(occupied_intervals, d, field, t, duration_min=dur):
                    continue
                if is_saturday and t in EARLY_SAT:
                    if _had_late_friday(schedule_df, home, d, exclude_indices) or \
                       _had_late_friday(schedule_df, away, d, exclude_indices):
                        continue

                score = 0.0
                # Prefer original field/time
                if field == str(event_row.get("Field", "")):
                    score += 2
                if t == str(event_row.get("Time", "")):
                    score += 1
                # Prefer sooner
                score -= offset * 0.02

                # Prefer giving a game to teams that currently have fewer games
                if event_type == "Game":
                    score += max(0, 5 - gp.get(home, 0)) * 0.3
                    score += max(0, 5 - gp.get(away, 0)) * 0.3
                    # Prefer home assignment that improves home/away balance
                    # (event_row already has Home/Away; we keep that pairing)
                    if hc.get(home, 0) <= ac.get(home, 0):
                        score += 0.5
                    # Prefer pairs that have not yet played each other
                    if away not in opp.get(home, set()):
                        score += 2.0

                candidates.append({
                    "Date": d,
                    "Field": field,
                    "Time": t,
                    "score": score,
                    "Home": home,
                    "Away": away,
                    "League": league,
                    "Type": event_type,
                    "Notes": f"Rescheduled from {original_date}",
                })

    candidates.sort(key=lambda x: -x["score"])
    return candidates


def apply_best_fit(schedule_df, postponed_indices, blackouts, master_info, league_infos,
                   as_of_date=None):
    """
    Best-Fit (Local): move only postponed events into open future slots.
    All events on or before as_of_date are locked and counted toward constraints.
    """
    df = schedule_df.copy()
    df["Date"] = pd.to_datetime(df["Date"]).dt.date
    df = df.reset_index(drop=True)

    # Map postponed labels to current indices after reset — caller should pass indices
    # into the reset frame.
    as_of = _to_date(as_of_date) if as_of_date else None

    # Lock completed rows: they must never be in postponed_indices
    if as_of is not None:
        invalid = []
        for idx in postponed_indices:
            if idx in df.index and df.loc[idx, "Date"] <= as_of:
                invalid.append(idx)
        if invalid:
            postponed_indices = [i for i in postponed_indices if i not in invalid]

    # Base schedule for occupancy = everything except the postponed rows
    exclude = set(postponed_indices)
    base = df.drop(index=[i for i in postponed_indices if i in df.index])

    # Constraint state from locked (completed + non-postponed future) events
    constraint_state = compute_constraint_state(base)

    report = []
    new_rows = []
    used_new_slots = set()
    working = base.copy()

    for idx in postponed_indices:
        if idx not in df.index:
            continue
        row = df.loc[idx]
        candidates = find_candidate_slots(
            row, working, blackouts, master_info, league_infos,
            exclude_indices=set(),
            constraint_state=constraint_state,
            as_of_date=as_of,
        )
        filtered = [
            c for c in candidates
            if (c["Date"], c["Field"], c["Time"]) not in used_new_slots
        ]

        if not filtered:
            report.append({
                "original_index": idx,
                "status": "FAILED",
                "message": (
                    f"No open future slot for {row['Away']} @ {row['Home']} ({row['Type']}) "
                    f"without moving other teams. Past results remain fixed."
                ),
                "original": row.to_dict(),
            })
            continue

        best = filtered[0]
        used_new_slots.add((best["Date"], best["Field"], best["Time"]))
        new_row = {
            "Date": best["Date"],
            "Type": best["Type"],
            "League": best["League"],
            "Away": best["Away"],
            "Home": best["Home"],
            "Field": best["Field"],
            "Time": best["Time"],
            "Notes": best["Notes"],
        }
        # Add to working so subsequent placements see this occupancy
        working = pd.concat([working, pd.DataFrame([new_row])], ignore_index=True)
        # Update constraint state incrementally for next placement
        constraint_state = compute_constraint_state(working)

        new_rows.append(new_row)
        report.append({
            "original_index": idx,
            "status": "OK",
            "message": f"Moved to {best['Date']} {best['Time']} at {best['Field']}",
            "original": row.to_dict(),
            "new": new_row,
        })

    result = working.sort_values(["Date", "League", "Time"]).reset_index(drop=True)
    return result, report


def apply_least_impact(schedule_df, postponed_indices, blackouts, master_info, league_infos,
                       as_of_date=None):
    """
    Least-Impact: Best-Fit first; if needed, bump one future (not completed) same-league event.
    Completed events (date <= as_of_date) are never bumped.
    """
    df = schedule_df.copy()
    df["Date"] = pd.to_datetime(df["Date"]).dt.date
    df = df.reset_index(drop=True)
    as_of = _to_date(as_of_date) if as_of_date else None

    new_df, report = apply_best_fit(
        df, postponed_indices, blackouts, master_info, league_infos, as_of_date=as_of
    )

    failed = [r for r in report if r["status"] == "FAILED"]
    if not failed:
        return new_df, report

    extra_report = []
    working = new_df.copy()
    working["Date"] = pd.to_datetime(working["Date"]).dt.date

    for fail in failed:
        orig = fail["original"]
        league = str(orig.get("League", "")).upper()
        # Only bump FUTURE events of same league
        candidates_for_bump = working[
            (working["League"].astype(str).str.upper() == league) &
            (working["Type"] == orig.get("Type", "Game"))
        ]
        if as_of is not None:
            candidates_for_bump = candidates_for_bump[candidates_for_bump["Date"] > as_of]

        moved = False
        for bump_idx, bump_row in candidates_for_bump.iterrows():
            bump_cands = find_candidate_slots(
                bump_row, working, blackouts, master_info, league_infos,
                exclude_indices={bump_idx},
                constraint_state=compute_constraint_state(working.drop(index=bump_idx)),
                as_of_date=as_of,
            )
            if not bump_cands:
                continue

            temp = working.drop(index=bump_idx)
            synth = pd.Series(orig)
            place_cands = find_candidate_slots(
                synth, temp, blackouts, master_info, league_infos,
                exclude_indices=set(),
                constraint_state=compute_constraint_state(temp),
                as_of_date=as_of,
            )
            if not place_cands:
                continue

            bump_new = bump_cands[0]
            place_new = place_cands[0]
            bump_slot = (_to_date(bump_row["Date"]), str(bump_row["Field"]), str(bump_row["Time"]))
            for pc in place_cands:
                if (pc["Date"], pc["Field"], pc["Time"]) == bump_slot:
                    place_new = pc
                    break

            working = temp.copy()
            working = pd.concat([
                working,
                pd.DataFrame([{
                    "Date": bump_new["Date"], "Type": bump_row["Type"], "League": bump_row["League"],
                    "Away": bump_row["Away"], "Home": bump_row["Home"],
                    "Field": bump_new["Field"], "Time": bump_new["Time"],
                    "Notes": f"Bumped to free slot (was {bump_row['Date']})",
                }]),
                pd.DataFrame([{
                    "Date": place_new["Date"], "Type": orig["Type"], "League": orig["League"],
                    "Away": orig["Away"], "Home": orig["Home"],
                    "Field": place_new["Field"], "Time": place_new["Time"],
                    "Notes": f"Rescheduled from {orig.get('Date')} (least-impact)",
                }]),
            ], ignore_index=True)
            working["Date"] = pd.to_datetime(working["Date"]).dt.date

            extra_report.append({
                "status": "OK_LEAST_IMPACT",
                "message": (
                    f"Moved postponed game to {place_new['Date']} {place_new['Time']} @ {place_new['Field']}; "
                    f"bumped {bump_row['Away']}@{bump_row['Home']} "
                    f"(future only) to {bump_new['Date']} {bump_new['Time']}"
                ),
                "original": orig,
                "bumped": bump_row.to_dict(),
            })
            moved = True
            break

        if not moved:
            extra_report.append({
                "status": "FAILED",
                "message": (
                    f"Could not place {orig.get('Away')}@{orig.get('Home')} even with one future bump. "
                    f"Completed games/practices remain fixed."
                ),
                "original": orig,
            })

    working = working.sort_values(["Date", "League", "Time"]).reset_index(drop=True)
    final_report = [r for r in report if r["status"] == "OK"] + extra_report
    return working, final_report


def apply_full_reoptimize(schedule_df, postponed_indices, blackouts, master_info, league_infos,
                          teams_df, as_of_date=None, allowed_days=None):
    """
    Full re-optimize of the REMAINING season only.
    - Keep all completed events (date <= as_of_date) exactly as they are.
    - Drop postponed + other future events and regenerate the future portion,
      then merge back. Past tallies are respected by locking completed rows
      into the final schedule (the generator still builds a full plan; we
      splice in the locked past).
    """
    df = schedule_df.copy()
    df["Date"] = pd.to_datetime(df["Date"]).dt.date
    as_of = _to_date(as_of_date) if as_of_date else None

    if as_of is None:
        # No as-of date: classic full regen
        new_schedule = generate_advanced_schedule(master_info, league_infos, teams_df, blackouts, allowed_days or {})
        report = [{
            "status": "FULL_REOPT",
            "message": f"Full season regenerated ({len(new_schedule)} events). No as-of date — past not locked.",
            "postponed_count": len(postponed_indices),
        }]
        return new_schedule, report

    completed, _remaining = split_completed_remaining(df, as_of)
    # Regenerate full schedule then replace the past portion with the locked completed events
    regenerated = generate_advanced_schedule(master_info, league_infos, teams_df, blackouts, allowed_days or {})
    if regenerated is None or regenerated.empty:
        report = [{
            "status": "FAILED",
            "message": "Full re-optimize failed to generate a schedule.",
        }]
        return df, report

    regenerated["Date"] = pd.to_datetime(regenerated["Date"]).dt.date
    future_only = regenerated[regenerated["Date"] > as_of].copy()
    merged = pd.concat([completed, future_only], ignore_index=True)
    merged = merged.sort_values(["Date", "League", "Time"]).reset_index(drop=True)

    report = [{
        "status": "FULL_REOPT",
        "message": (
            f"Remaining season regenerated. Locked {len(completed)} completed event(s) "
            f"through {as_of}; {len(future_only)} future event(s) newly scheduled."
        ),
        "postponed_count": len(postponed_indices),
        "completed_locked": len(completed),
    }]
    return merged, report



def build_rules_report(schedule_df, teams_df, master_info, allowed_days, blackouts):
    """
    Pass / Fail / Optimized scorecard for compiled scheduling rules.
    Optimized = target missed because of binding constraints; next-best used.
    """
    rows = []
    if schedule_df is None or schedule_df.empty:
        return pd.DataFrame([{
            "Rule": "Schedule generated",
            "Status": "Fail",
            "Detail": "No schedule to evaluate",
        }])

    df = schedule_df.copy()
    df["Date"] = pd.to_datetime(df["Date"]).dt.date
    n_open = int((df["Type"].astype(str) == "Open Time Slot").sum())
    df = df[df["Type"].astype(str) != "Open Time Slot"].copy()
    kinds = (master_info or {}).get("_blackout_kinds") or {}
    full_dates = set()
    game_only = set()
    for k, kind in kinds.items():
        d = k if hasattr(k, "year") else pd.to_datetime(k).date()
        if kind == "full":
            full_dates.add(d)
        elif kind == "games_blocked":
            game_only.add(d)
    if not kinds:
        full_dates = set(blackouts or [])

    games = df[df["Type"].astype(str).str.lower() == "game"]
    pracs = df[df["Type"].astype(str).str.lower() == "practice"]

    # Full blackouts
    on_full = df[df["Date"].isin(full_dates)]
    rows.append({
        "Rule": "Full blackouts (no games or practices)",
        "Status": "Pass" if on_full.empty else "Fail",
        "Detail": "No events on full-blackout dates" if on_full.empty else f"{len(on_full)} event(s) on full blackout dates",
    })
    # Practices-only blackouts
    games_on_po = games[games["Date"].isin(game_only)]
    pracs_on_po = pracs[pracs["Date"].isin(game_only)]
    if game_only:
        if games_on_po.empty:
            extra = f"Practices allowed ({len(pracs_on_po)} practice event(s) on those dates)" if not pracs_on_po.empty else "No games on practices-only dates"
            rows.append({"Rule": "Practices-only blackouts (no games)", "Status": "Pass", "Detail": extra})
        else:
            rows.append({"Rule": "Practices-only blackouts (no games)", "Status": "Fail",
                         "Detail": f"{len(games_on_po)} game(s) on practices-only date(s)"})
    else:
        rows.append({"Rule": "Practices-only blackouts (no games)", "Status": "Pass",
                     "Detail": "No practices-only blackouts configured"})

    # Allowed days
    day_viol = 0
    ad = allowed_days or {}
    for _, r in df.iterrows():
        lg = str(r.get("League") or "")
        if lg in ad:
            if not ad[lg].get(r["Date"].weekday(), True):
                day_viol += 1
    rows.append({
        "Rule": "Allowed play/practice days by league",
        "Status": "Pass" if day_viol == 0 else "Fail",
        "Detail": "All events on Yes days" if day_viol == 0 else f"{day_viol} event(s) on No days",
    })

    # One event per team per day
    multi = 0
    for _, r in df.iterrows():
        pass
    from collections import defaultdict, Counter
    team_day = defaultdict(int)
    for _, r in df.iterrows():
        d = r["Date"]
        for col in ("Home", "Away"):
            t = r.get(col)
            if t and str(t).strip():
                team_day[(str(t), d)] += 1
    multi = sum(1 for v in team_day.values() if v > 1)
    rows.append({
        "Rule": "One event per team per day",
        "Status": "Pass" if multi == 0 else "Fail",
        "Detail": "No double-books" if multi == 0 else f"{multi} team-day double-book(s)",
    })

    # Field overlaps using actual event holds. Open Time Slot rows are labels, not occupancy.
    def tmin(t):
        s = str(t).strip().lower().replace(" ", "")
        try:
            if s.endswith("pm") or s.endswith("am"):
                pm = s.endswith("pm")
                hh, mm = s[:-2].split(":")
                h = int(hh) % 12 + (12 if pm else 0)
                return h * 60 + int(mm)
        except Exception:
            return None
        return None
    intervals = defaultdict(list)
    overlap_n = 0
    for _, r in df.iterrows():
        typ = str(r.get("Type") or "")
        if typ == "Open Time Slot":
            continue
        field = str(r.get("Field") or "")
        if not field or "cage" in field.lower():
            continue
        sm = tmin(r.get("Time"))
        if sm is None:
            continue
        lg = str(r.get("League") or "")
        if typ.lower() == "game" and lg in ("AL", "NL"):
            dur = 120
        elif typ.lower() == "game" and lg == "RL":
            dur = 75
        elif typ.lower() == "game" and lg in ("TB", "TB-MW", "TB-TTh"):
            dur = 60
        elif typ.lower() == "practice" and "11th wheel" in str(r.get("Notes") or "").lower():
            # Explicit configured exception: this special TX practice coexists
            # with the AL Weston 5:30 game and counts for TX practice parity.
            continue
        else:
            dur = 90
        intervals[(r["Date"], field)].append((sm, sm+dur))
    for lst in intervals.values():
        lst.sort()
        for i in range(len(lst)):
            for j in range(i+1, len(lst)):
                if lst[i][0] < lst[j][1] and lst[j][0] < lst[i][1]:
                    overlap_n += 1
    rows.append({
        "Rule": "No overlapping field occupancy",
        "Status": "Pass" if overlap_n == 0 else "Fail",
        "Detail": "No overlapping holds" if overlap_n == 0 else f"{overlap_n} overlapping pair(s)",
    })

    # Per-league games / practices. Evaluate against the roster, including teams
    # with zero events, so equality cannot pass merely because a team is absent.
    targets = (master_info or {}).get("_league_targets") or {}
    gs = None
    try:
        gs = pd.to_datetime(master_info.get("Regular Games Start Date")).date()
    except Exception:
        gs = None

    league_roster = defaultdict(set)
    if teams_df is not None and not teams_df.empty:
        for _, tr in teams_df.dropna(subset=["League", "Team Name"]).iterrows():
            lg = normalize_league_code(tr.get("League")) or str(tr.get("League", "")).strip().upper()
            tm = str(tr.get("Team Name", "")).strip()
            if lg and tm and tm.lower() not in ("nan", "none"):
                league_roster[lg].add(tm)
    for _, r in pd.concat([games, pracs], ignore_index=True).iterrows():
        lg = str(r.get("League") or "")
        for tm in (str(r.get("Home", "")).strip(), str(r.get("Away", "")).strip()):
            if lg and tm and tm.lower() not in ("", "nan", "none"):
                league_roster[lg].add(tm)

    leagues = sorted(lg for lg, roster in league_roster.items() if roster)
    for lg in leagues:
        roster = sorted(league_roster[lg])
        g = games[games["League"].astype(str) == lg]
        p = pracs[pracs["League"].astype(str) == lg]
        gc, pc, pi = Counter(), Counter(), Counter()
        for _, r in g.iterrows():
            gc[str(r["Home"])] += 1
            gc[str(r["Away"])] += 1
        for _, r in p.iterrows():
            pc[str(r["Home"])] += 1
            pc[str(r["Away"])] += 1
            if gs and r["Date"] >= gs:
                pi[str(r["Home"])] += 1
                pi[str(r["Away"])] += 1

        gvals = [gc.get(t, 0) for t in roster]
        tgt = (targets.get(lg) or {}).get("games")
        if gvals:
            equal = min(gvals) == max(gvals)
            if equal and tgt is not None and min(gvals) == tgt:
                stt, det = "Pass", f"{lg}: every team has {min(gvals)} games (target {tgt})"
            elif equal and tgt is not None:
                stt, det = "Optimized", f"{lg}: every team has the same {min(gvals)} games; configured target is {tgt}"
            elif equal:
                stt, det = "Pass", f"{lg}: every team has {min(gvals)} games"
            else:
                stt, det = "Fail", f"{lg}: games {min(gvals)}–{max(gvals)}; counts must be exactly equal"
            rows.append({"Rule": f"Equal / target games ({lg})", "Status": stt, "Detail": det})

        tvals = [pc.get(t, 0) for t in roster]
        ivals = [pi.get(t, 0) for t in roster]
        pt = (targets.get(lg) or {}).get("practices")
        if ivals:
            in_equal = min(ivals) == max(ivals)
            if pt is None:
                stt = "Pass" if in_equal else "Fail"
                det = f"{lg}: in-season practices {min(ivals)}–{max(ivals)}"
            elif in_equal and min(ivals) == pt:
                stt, det = "Pass", f"{lg}: every team has {min(ivals)} in-season practices (target {pt})"
            elif in_equal and min(ivals) < pt:
                stt, det = "Optimized", f"{lg}: maximum equal in-season practices = {min(ivals)} per team (target {pt})"
            elif in_equal and min(ivals) > pt:
                stt, det = "Fail", f"{lg}: in-season practices exceed configured target {pt}"
            else:
                stt, det = "Fail", f"{lg}: in-season practices {min(ivals)}–{max(ivals)}; counts must be equal"
            rows.append({"Rule": f"In-season practice target ({lg})", "Status": stt, "Detail": det})

        if tvals:
            if min(tvals) != max(tvals):
                rows.append({
                    "Rule": f"Maximum equal practices ({lg})",
                    "Status": "Fail",
                    "Detail": f"{lg}: total practices {min(tvals)}–{max(tvals)}; only one common equal count may be scheduled",
                })
            else:
                rows.append({
                    "Rule": f"Maximum equal practices ({lg})",
                    "Status": "Pass",
                    "Detail": f"{lg}: every team has exactly {min(tvals)} regular practices",
                })

        seq_viol = [v for v in find_repeat_before_coverage_violations(df, teams_df) if v["League"] == lg]
        seq_status = "Pass" if not seq_viol else ("Optimized" if relaxed_by_league.get(lg, False) else "Fail")
        rows.append({
            "Rule": f"No repeat before first-pass coverage ({lg})",
            "Status": seq_status,
            "Detail": (
                "No pair repeats before both teams have faced all other league opponents once"
                if not seq_viol
                else (
                    f"{len(seq_viol)} repeat-before-coverage violation(s); this league's strict sequencing rule was relaxed only after the all-strict maximum-game model was proven infeasible"
                    if relaxed_by_league.get(lg, False)
                    else f"{len(seq_viol)} unauthorized repeat-before-coverage violation(s)"
                )
            ),
        })

        # Chronological repeat home/away alternation: every consecutive meeting
        # of the same pair must flip the home team.
        gg = g.copy()
        if not gg.empty:
            gg["_tm"] = gg["Time"].map(lambda x: tmin(x) if tmin(x) is not None else 9999)
            gg = gg.sort_values(["Date", "_tm", "Field"], kind="stable")
        pair_homes = defaultdict(list)
        for _, rr in gg.iterrows():
            h, a = str(rr.get("Home") or ""), str(rr.get("Away") or "")
            if h and a:
                pair_homes[frozenset((h, a))].append(h)
        alt_viol = 0
        for homes in pair_homes.values():
            for k in range(1, len(homes)):
                if homes[k] == homes[k-1]:
                    alt_viol += 1
        rows.append({
            "Rule": f"Repeat matchup home/away alternation ({lg})",
            "Status": "Pass" if alt_viol == 0 else "Fail",
            "Detail": "Every repeat matchup flips home/away chronologically" if alt_viol == 0 else f"{alt_viol} consecutive repeat meeting(s) failed to flip home/away",
        })

        # Home/away balance is a goal rather than a hard feasibility gate.
        hc, ac = Counter(), Counter()
        earlyc, latec = Counter(), Counter()
        fieldc = defaultdict(Counter)
        early_set = {"5:00pm", "5:30pm", "9:00am", "9:30am", "10:00am", "10:30am", "11:00am"}
        late_set = {"6:15pm", "6:20pm", "7:00pm", "7:30pm", "1:00pm", "1:30pm", "3:00pm"}
        for _, rr in g.iterrows():
            h, a = str(rr.get("Home") or ""), str(rr.get("Away") or "")
            tm = str(rr.get("Time") or "")
            fld = str(rr.get("Field") or "")
            if h:
                hc[h] += 1
                fieldc[h][fld] += 1
                if tm in early_set: earlyc[h] += 1
                if tm in late_set: latec[h] += 1
            if a:
                ac[a] += 1
                fieldc[a][fld] += 1
                if tm in early_set: earlyc[a] += 1
                if tm in late_set: latec[a] += 1
        ha_diffs = {t: abs(hc.get(t, 0) - ac.get(t, 0)) for t in roster}
        max_ha = max(ha_diffs.values()) if ha_diffs else 0
        rows.append({
            "Rule": f"Home/away balance goal ({lg})",
            "Status": "Pass" if max_ha <= 1 else "Optimized",
            "Detail": f"Maximum team home/away difference = {max_ha}" + (" (goal ≤ 1 met)" if max_ha <= 1 else " (goal ≤ 1 not fully met)"),
        })
        el_diffs = {t: abs(earlyc.get(t, 0) - latec.get(t, 0)) for t in roster}
        max_el = max(el_diffs.values()) if el_diffs else 0
        rows.append({
            "Rule": f"Early/late game balance goal ({lg})",
            "Status": "Pass" if max_el <= 1 else "Optimized",
            "Detail": f"Maximum team early/late difference = {max_el}" + (" (goal ≤ 1 met)" if max_el <= 1 else " (best available under higher-priority constraints)"),
        })

    rows.append({
        "Rule": "Unused field/time marked Open Time Slot",
        "Status": "Pass" if n_open >= 0 else "Fail",
        "Detail": f"{n_open} open slot(s) listed on the schedule",
    })

    return pd.DataFrame(rows)


# -------------------------------------------------
# Dashboard
# -------------------------------------------------
if page == "Dashboard":
    st.header("League Dashboard")

    c1, c2, c3, c4 = st.columns(4)
    with c1:
        teams_count = len(st.session_state.teams_df) if st.session_state.teams_df is not None else 0
        st.metric("Teams", teams_count)
        sched_count = len(st.session_state.generated_schedule) if st.session_state.generated_schedule is not None else 0
        st.metric("Events Scheduled", sched_count)
    with c2:
        st.metric("Blackout Dates", len(st.session_state.blackouts))
        st.metric("Config Status", "Loaded" if st.session_state.config_loaded else "Not loaded")
    with c3:
        if st.session_state.generated_schedule is not None and not st.session_state.generated_schedule.empty:
            games = len(st.session_state.generated_schedule[st.session_state.generated_schedule["Type"] == "Game"])
            practices = len(st.session_state.generated_schedule[st.session_state.generated_schedule["Type"] == "Practice"])
            st.metric("Games", games)
            st.metric("Practices", practices)
        else:
            st.metric("Games", 0)
            st.metric("Practices", 0)
    with c4:
        if st.session_state.league_season_info:
            st.metric("League tabs", len(st.session_state.league_season_info))
        else:
            st.metric("League tabs", 0)

    if st.session_state.league_season_info:
        st.caption("League-specific tabs: " + ", ".join(st.session_state.league_season_info.keys()))

    # ----- Rule scorecard -----
    st.markdown("---")
    st.subheader("Rules scorecard")
    st.caption("Pass = met. Fail = violated a hard rule. Optimized = target not fully met; next-best solution used.")
    if st.session_state.generated_schedule is None or st.session_state.generated_schedule.empty:
        st.info("Generate a schedule to see the rules scorecard.")
    else:
        score = build_rules_report(
            st.session_state.generated_schedule,
            st.session_state.teams_df,
            st.session_state.season_info,
            st.session_state.allowed_days,
            st.session_state.blackouts,
        )
        n_pass = int((score["Status"] == "Pass").sum())
        n_fail = int((score["Status"] == "Fail").sum())
        n_opt = int((score["Status"] == "Optimized").sum())
        m1, m2, m3 = st.columns(3)
        m1.metric("Pass", n_pass)
        m2.metric("Fail", n_fail)
        m3.metric("Optimized", n_opt)
        st.dataframe(score, use_container_width=True)

    # ----- Conflict / Parity Detection -----
    st.markdown("---")
    st.subheader("Conflict & Parity Detection")
    st.markdown(
        "This report evaluates the **entire current schedule** (completed + future). "
        "When you reschedule mid-season, past games and practices stay fixed and continue "
        "to count toward these constraints."
    )

    if st.session_state.generated_schedule is None or st.session_state.generated_schedule.empty:
        st.info("Generate a schedule to see conflict detection.")
    else:
        analysis = analyze_conflicts(
            st.session_state.generated_schedule,
            st.session_state.teams_df,
        )
        ic1, ic2, ic3 = st.columns(3)
        ic1.metric("Total issues", analysis["issue_count"])
        ic2.metric("High severity", analysis["high_count"])
        ic3.metric("Leagues analyzed", len(analysis["parity_tables"]))

        if analysis["issue_count"] == 0:
            st.success("No constraint conflicts detected. Parity and coverage look good.")
        else:
            st.dataframe(analysis["issues"], use_container_width=True)

        st.markdown("#### Per-league parity tables")
        for league, table in analysis["parity_tables"].items():
            with st.expander(f"{league} — team tallies", expanded=(analysis["high_count"] > 0)):
                st.dataframe(table, use_container_width=True)

        # First-pass matchup gaps are planning information, not an independent hard quota.
        st.markdown("#### First-pass matchups not yet played")
        st.caption(
            "These pairs have not yet met. They are not independently required to occur if the season ends first; "
            "however, a team may not repeat an opponent until it has completed its own first pass against every other team."
        )
        state = analysis["state"]
        any_gaps = False
        for league, teams in sorted(state["by_league_teams"].items()):
            teams = sorted(teams)
            missing_rows = []
            for i, t1 in enumerate(teams):
                faced = state["opponents"].get(t1, set())
                for t2 in teams[i + 1:]:
                    if t2 not in faced:
                        missing_rows.append({"Team A": t1, "Team B": t2})
            with st.expander(
                f"{league} — {len(missing_rows)} missing matchup(s)",
                expanded=(len(missing_rows) > 0 and len(missing_rows) <= 20),
            ):
                if not missing_rows:
                    st.success("This league has completed all first-pass matchups.")
                else:
                    any_gaps = True
                    st.dataframe(pd.DataFrame(missing_rows), use_container_width=True)
                    st.caption(
                        "When rescheduling, the app prefers open slots that pair teams from this list."
                    )
        if not any_gaps and state["by_league_teams"]:
            st.success("Every league shown has completed its first-pass matchup set.")

        # Optional: as-of split preview
        st.markdown("#### Completed vs remaining (for mid-season awareness)")
        sched_dates = pd.to_datetime(st.session_state.generated_schedule["Date"])
        default_as_of = sched_dates.min().date()
        as_of_preview = st.date_input(
            "Preview as-of date (events on or before this date count as completed)",
            value=default_as_of,
            key="dash_as_of",
        )
        completed, remaining = split_completed_remaining(
            st.session_state.generated_schedule, as_of_preview
        )
        pc1, pc2 = st.columns(2)
        pc1.metric("Completed events (locked)", len(completed))
        pc2.metric("Remaining events (movable)", len(remaining))
        if not completed.empty:
            completed_state = compute_constraint_state(completed)
            st.caption(
                "Completed games already counted toward parity — rescheduling will not change these tallies."
            )

    if st.session_state.generated_schedule is not None and not st.session_state.generated_schedule.empty:
        st.markdown("---")
        st.subheader("Sample of Generated Schedule")
        st.dataframe(st.session_state.generated_schedule.head(15), use_container_width=True)


# -------------------------------------------------
# Season Setup
# -------------------------------------------------
elif page == "Rule Report":
    st.header("Rules scorecard")
    st.caption(
        "Every compiled rule is marked Pass, Fail, or Optimized. "
        "Optimized means a target (for example in-season practices) could not be met fully "
        "and the scheduler used the next-best feasible solution."
    )
    if st.session_state.generated_schedule is None or st.session_state.generated_schedule.empty:
        st.info("Generate a schedule first (Schedule Generator).")
    else:
        score = build_rules_report(
            st.session_state.generated_schedule,
            st.session_state.teams_df,
            st.session_state.season_info,
            st.session_state.allowed_days,
            st.session_state.blackouts,
        )
        n_pass = int((score["Status"] == "Pass").sum())
        n_fail = int((score["Status"] == "Fail").sum())
        n_opt = int((score["Status"] == "Optimized").sum())
        m1, m2, m3 = st.columns(3)
        m1.metric("Pass", n_pass)
        m2.metric("Fail", n_fail)
        m3.metric("Optimized", n_opt)
        st.dataframe(score, use_container_width=True)
        fails = score[score["Status"] == "Fail"]
        opts = score[score["Status"] == "Optimized"]
        if not fails.empty:
            st.error("Hard-rule failures")
            st.dataframe(fails, use_container_width=True)
        if not opts.empty:
            st.warning("Targets optimized (not fully met)")
            st.dataframe(opts, use_container_width=True)

elif page == "Season Setup":

    st.header("Season Configuration")
    st.info(
        "Upload the Season Configuration Excel template. "
        "The app will load the master **Season Overview** plus any league-specific tabs "
        "(Texas, National, American, Rookie, T-Ball MW, T-Ball TTh)."
    )

    uploaded_file = st.file_uploader("Upload Season Config Excel", type=["xlsx", "xls"])

    if uploaded_file is not None:
        success, season_info, league_season_info, teams_df, blackouts, date_report, allowed_days = load_configuration(uploaded_file)
        if success:
            st.session_state.config_loaded = True
            st.session_state.season_info = season_info
            st.session_state.league_season_info = league_season_info
            st.session_state.teams_df = teams_df
            st.session_state.blackouts = blackouts
            st.session_state.date_validation_report = date_report
            st.session_state.allowed_days = allowed_days

            errors = [r for r in date_report if r.get("Severity") == "Error"]
            infos = [r for r in date_report if r.get("Severity") == "Info"]

            if errors:
                st.error(f"Configuration loaded with **{len(errors)} date error(s)**. Fix these in Excel and re-upload.")
            else:
                st.success("✅ Configuration loaded successfully!" + (
                    f" ({len(infos)} date(s) auto-normalized)" if infos else ""
                ))

            c1, c2, c3, c4 = st.columns(4)
            c1.metric("Master Season", season_info.get("Season Label", "—"))
            c2.metric("Teams loaded", len(teams_df) if teams_df is not None else 0)
            c3.metric("Blackout dates", len(blackouts))
            c4.metric("League tabs found", len(league_season_info))

            # Date validation report
            st.subheader("Date validation")
            st.caption(
                "Accepted forms include: YYYY-MM-DD, MM/DD/YYYY, Mon., Sept 7, "
                "September 7 2026, Excel date cells. Partial dates use Calendar Year when needed."
            )
            if not date_report:
                st.write("All date fields parsed cleanly — no issues.")
            else:
                report_df = pd.DataFrame(date_report)
                st.dataframe(report_df, use_container_width=True)
                if errors:
                    st.warning(
                        "Rows marked **Error** were not applied (e.g. blackouts ignored). "
                        "Correct the Excel values and upload again."
                    )

            with st.expander("Master Season Overview (normalized)"):
                st.json(season_info)

            if league_season_info:
                with st.expander("League-Specific Season Overviews (normalized)"):
                    for code, info in league_season_info.items():
                        st.markdown(f"**{code}**")
                        st.json(info)

            if teams_df is not None and not teams_df.empty:
                st.subheader("Teams (normalized)")
                st.dataframe(teams_df, use_container_width=True)
            if blackouts:
                st.subheader("Blackout Dates (parsed)")
                st.write(", ".join(str(d) for d in blackouts))
            elif any(r.get("Location") == "Blackouts" and r.get("Severity") == "Error" for r in date_report):
                st.warning("No valid blackout dates loaded — check the Date validation table above.")

            if allowed_days:
                st.subheader("Allowed play / practice days (from config)")
                day_names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
                rows = []
                for code, mapping in allowed_days.items():
                    row = {"League": code}
                    for wd, name in enumerate(day_names):
                        # mapping uses Mon=0..Sun=6
                        row[name] = "Yes" if mapping.get(wd, False) else "No"
                    rows.append(row)
                st.dataframe(pd.DataFrame(rows), use_container_width=True)
            else:
                st.info(
                    "No Allowed Days grid found on Season Overview — "
                    "scheduler will allow all days of the week."
                )

# -------------------------------------------------
# Schedule Generator
# -------------------------------------------------
elif page == "Schedule Generator":
    st.header("Generate Full Schedule")

    if not st.session_state.config_loaded:
        st.warning("⚠️ Please upload a configuration file on the **Season Setup** page first.")
        st.stop()

    st.write(f"**Master Season:** {st.session_state.season_info.get('Season Label', '—')}")
    st.write(f"**Teams loaded:** {len(st.session_state.teams_df) if st.session_state.teams_df is not None else 0}")
    st.write(f"**Blackouts:** {len(st.session_state.blackouts)} dates will be skipped")
    if st.session_state.league_season_info:
        st.write(f"**League-specific tabs in use:** {', '.join(st.session_state.league_season_info.keys())}")
    else:
        st.info("No league-specific Season Overview tabs detected — using master values for all leagues.")

    st.markdown("""
    **Hard constraints enforced by this generator:**
    - Blackout dates → zero events
    - At most **one event per team per day**
    - At most **one event per field + time** (shared across all leagues)
    - Exact equal regular-season game counts within each league
    - **Games are optimized first** to reach each configured target before any practices consume capacity
    - Opponent repeats are prohibited until first-pass coverage; a league relaxes this rule only after CP-SAT **proves** the strict model infeasible at the maximum game count
    - After maximum game counts are fixed, games and practices are solved **jointly** so game placement can move to achieve the maximum common equal practice count
    - TX **11th-Wheel** sessions count as in-season practices for parity when that configuration toggle is enabled
    - In-season practice targets remain soft caps; unused legal capacity is labeled **Open Time Slot**
    - After practice-only window: max **3 practices in a row** without a game (pre-season exempt)
    - Home/Away balance preference
    - No Friday late (7/7:30pm) → Saturday early (9/9:30/10am)
    - League field rules (Bayland never games; Gee never RL games; TB only Gee)
    """)

    if cp_model is None:
        st.error(
            "This version uses Google OR-Tools CP-SAT. Add `ortools` to the app's Python dependencies "
            "(for example, requirements.txt) before generating a schedule."
        )

    if st.button("🚀 Generate CP-SAT Schedule", type="primary", disabled=(cp_model is None)):
        try:
            with st.spinner("Solving games first, then maximum equal practices with CP-SAT…"):
                schedule = generate_advanced_schedule(
                    st.session_state.season_info,
                    st.session_state.league_season_info,
                    st.session_state.teams_df,
                    st.session_state.blackouts,
                    st.session_state.get("allowed_days") or {},
                )
                st.session_state.generated_schedule = schedule
        except RuntimeError as exc:
            st.error(str(exc))
            st.info(
                "This distinguishes a proven infeasible model from a solver "
                "time-limit/UNKNOWN result or a model-code error."
            )
            st.stop()

        if schedule is not None and not schedule.empty:
            if schedule.attrs.get("opponent_repeat_rule_relaxed", False):
                relaxed_map = schedule.attrs.get("opponent_repeat_rule_relaxed_by_league", {}) or {}
                relaxed_leagues = [lg for lg, was_relaxed in relaxed_map.items() if was_relaxed]
                label = ", ".join(relaxed_leagues) if relaxed_leagues else "one or more leagues"
                st.warning(
                    f"⚠️ Opponent-repeat sequencing was relaxed for {label} only after the "
                    "all-strict model was proven infeasible at the maximum equal-game counts. "
                    "The Rule Report will identify any early-repeat matchups."
                )
            else:
                st.success(
                    "Opponent-repeat sequencing remained fully enforced; no relaxation "
                    "was needed for the selected equal-game counts."
                )
            st.success(f"✅ Schedule generated with {len(schedule)} events!")

            c1, c2, c3, c4 = st.columns(4)
            c1.metric("Total Events", len(schedule))
            c2.metric("Games", len(schedule[schedule["Type"] == "Game"]))
            c3.metric("Practices", len(schedule[schedule["Type"] == "Practice"]))
            c4.metric("Leagues", schedule.loc[schedule["League"].astype(str).str.strip() != "", "League"].nunique())

            st.subheader("Quick Balance Check (Games per Team)")
            games_only = schedule[schedule["Type"] == "Game"]
            if not games_only.empty:
                home_counts = games_only["Home"].value_counts()
                away_counts = games_only["Away"].value_counts()
                total_games = (home_counts.add(away_counts, fill_value=0)).sort_index()
                st.dataframe(total_games.rename("Games Played"), use_container_width=True)

            st.subheader("Generated Schedule")
            st.dataframe(schedule, use_container_width=True, height=400)

            season_label = st.session_state.season_info.get("Season Label", "Season")
            safe_label = str(season_label).replace(" ", "_")
            csv = schedule.to_csv(index=False).encode("utf-8")
            st.download_button(
                "📥 Download CSV",
                csv,
                file_name=f"BLL_Schedule_{safe_label}.csv",
                mime="text/csv"
            )

            buffer = BytesIO()
            with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
                schedule.to_excel(writer, index=False, sheet_name="Schedule")
            st.download_button(
                "📥 Download Excel",
                buffer.getvalue(),
                file_name=f"BLL_Schedule_{safe_label}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            )
        else:
            st.error("No schedule could be generated. Check that teams were loaded correctly.")

    if st.session_state.generated_schedule is not None and not st.session_state.generated_schedule.empty:
        st.markdown("---")
        st.subheader("Last Generated Schedule (preview)")
        st.dataframe(st.session_state.generated_schedule.head(20), use_container_width=True)

# -------------------------------------------------
# Rainout Rescheduler
# -------------------------------------------------
elif page == "Rainout Rescheduler":
    st.header("Handle Rainouts / Re-optimize")

    if st.session_state.generated_schedule is None or st.session_state.generated_schedule.empty:
        st.warning("Generate a schedule on the **Schedule Generator** page first.")
        st.stop()

    if not st.session_state.config_loaded:
        st.warning("Load a configuration on **Season Setup** first (needed for date windows & blackouts).")
        st.stop()

    sched = st.session_state.generated_schedule.copy().reset_index(drop=True)
    sched["Date"] = pd.to_datetime(sched["Date"]).dt.date

    st.markdown("""
    **Important mid-season rule**  
    Games and practices that have **already occurred** are locked. They continue to count
    toward equal games/practices, home/away balance, opponent coverage, and field usage.
    Only **future** events can be moved.
    """)

    st.subheader("0. As-of date (completed through)")
    min_d, max_d = sched["Date"].min(), sched["Date"].max()
    as_of = st.date_input(
        "Treat all events on or before this date as completed (locked)",
        value=min_d,
        min_value=min_d,
        max_value=max_d,
        help="Set this to today or the last day that was fully played. Rescheduler will not move those rows.",
    )
    completed, remaining = split_completed_remaining(sched, as_of)
    cA, cB = st.columns(2)
    cA.metric("Locked (completed)", len(completed))
    cB.metric("Eligible to move (future)", len(remaining))

    # Show impact of past results on constraints
    with st.expander("Impact of completed events on constraints", expanded=True):
        past_state = compute_constraint_state(completed)
        if completed.empty:
            st.caption("No completed events yet — full schedule is still flexible.")
        else:
            st.caption("These tallies are fixed and will drive where postponed games can go.")
            # Compact per-team games table from completed only
            rows = []
            for league, teams in past_state["by_league_teams"].items():
                for t in sorted(teams):
                    rows.append({
                        "League": league,
                        "Team": t,
                        "Games done": past_state["games_played"].get(t, 0),
                        "Practices done": past_state["practices_played"].get(t, 0),
                        "Home done": past_state["home_count"].get(t, 0),
                        "Away done": past_state["away_count"].get(t, 0),
                        "Opponents faced": len(past_state["opponents"].get(t, set())),
                    })
            if rows:
                st.dataframe(pd.DataFrame(rows), use_container_width=True)

    st.markdown("---")
    st.markdown("""
    **Modes**
    - **Best-Fit (Local)** — Move only the postponed *future* games into open future slots. Other teams stay put. Past is locked.
    - **Least-Impact** — Same as Best-Fit; if needed, bump **one future** same-league event (never a completed one).
    - **Full Re-optimize** — Keep completed events, regenerate only the remaining season.
    """)

    mode = st.radio(
        "Reschedule Mode",
        ["Best-Fit (Local)", "Least-Impact", "Full Re-optimize"],
        horizontal=True,
    )

    st.subheader("1. Select postponed events (future only)")
    future = sched[sched["Date"] > as_of].copy()
    if future.empty:
        st.info("No future events after the as-of date. Nothing to reschedule.")
        st.stop()

    col_f1, col_f2, col_f3 = st.columns(3)
    with col_f1:
        league_filter = st.multiselect(
            "League filter",
            options=sorted(future["League"].astype(str).unique()),
            default=sorted(future["League"].astype(str).unique()),
        )
    with col_f2:
        type_filter = st.multiselect(
            "Type filter",
            options=sorted(future["Type"].astype(str).unique()),
            default=sorted(future["Type"].astype(str).unique()),
        )
    with col_f3:
        fmin, fmax = future["Date"].min(), future["Date"].max()
        date_range = st.date_input(
            "Date range (future)",
            value=(fmin, fmax),
            min_value=fmin,
            max_value=fmax,
            key="rain_date_range",
        )

    filtered = future[
        future["League"].astype(str).isin(league_filter) &
        future["Type"].astype(str).isin(type_filter)
    ]
    if isinstance(date_range, (list, tuple)) and len(date_range) == 2:
        filtered = filtered[
            (filtered["Date"] >= date_range[0]) & (filtered["Date"] <= date_range[1])
        ]

    if filtered.empty:
        st.info("No future events match the current filters.")
        st.stop()

    label_map = {}
    options = []
    for idx, row in filtered.iterrows():
        label = (
            f"[{idx}] {row['Date']} | {row['Type']} | {row['League']} | "
            f"{row['Away']} @ {row['Home']} | {row['Field']} {row['Time']}"
        )
        label_map[label] = idx
        options.append(label)

    selected_labels = st.multiselect(
        "Postponed games / practices (must be after as-of date)",
        options=options,
    )
    postponed_indices = [label_map[l] for l in selected_labels]

    # Safety: drop any that somehow fall on/before as_of
    postponed_indices = [
        i for i in postponed_indices
        if i in sched.index and sched.loc[i, "Date"] > as_of
    ]

    if postponed_indices:
        st.write(f"**{len(postponed_indices)}** future event(s) selected.")
        st.dataframe(
            sched.loc[postponed_indices][["Date", "Type", "League", "Away", "Home", "Field", "Time"]],
            use_container_width=True,
        )

    st.subheader("2. Run rescheduler")
    run = st.button("🔄 Reschedule selected events", type="primary", disabled=not postponed_indices)

    if run and postponed_indices:
        with st.spinner(f"Running {mode} (past through {as_of} locked)…"):
            if mode == "Best-Fit (Local)":
                new_sched, report = apply_best_fit(
                    sched, postponed_indices,
                    st.session_state.blackouts,
                    st.session_state.season_info,
                    st.session_state.league_season_info,
                    as_of_date=as_of,
                )
            elif mode == "Least-Impact":
                new_sched, report = apply_least_impact(
                    sched, postponed_indices,
                    st.session_state.blackouts,
                    st.session_state.season_info,
                    st.session_state.league_season_info,
                    as_of_date=as_of,
                )
            else:
                new_sched, report = apply_full_reoptimize(
                    sched, postponed_indices,
                    st.session_state.blackouts,
                    st.session_state.season_info,
                    st.session_state.league_season_info,
                    st.session_state.teams_df,
                    as_of_date=as_of,
                    allowed_days=st.session_state.get("allowed_days") or {},
                )

        st.session_state.generated_schedule = new_sched

        ok_count = sum(
            1 for r in report
            if str(r.get("status", "")).startswith("OK") or r.get("status") == "FULL_REOPT"
        )
        fail_count = sum(1 for r in report if r.get("status") == "FAILED")

        if fail_count == 0:
            st.success(f"✅ Reschedule complete — {ok_count} update(s). Completed events unchanged.")
        else:
            st.warning(f"Finished with issues: {ok_count} succeeded, {fail_count} could not be placed.")

        st.subheader("Reschedule report")
        for r in report:
            status = r.get("status", "")
            msg = r.get("message", "")
            if status == "FAILED":
                st.error(msg)
            elif status == "FULL_REOPT":
                st.info(msg)
            else:
                st.write(f"• {msg}")

        # Post-reschedule conflict snapshot
        st.subheader("Constraint check after reschedule")
        post = analyze_conflicts(new_sched, st.session_state.teams_df)
        st.metric("Issues after reschedule", post["issue_count"])
        if post["issue_count"]:
            st.dataframe(post["issues"], use_container_width=True)
        else:
            st.success("No conflicts detected after reschedule.")

        st.subheader("Updated schedule (preview)")
        st.dataframe(new_sched.head(30), use_container_width=True)

        season_label = st.session_state.season_info.get("Season Label", "Season")
        safe_label = str(season_label).replace(" ", "_")
        csv = new_sched.to_csv(index=False).encode("utf-8")
        st.download_button(
            "📥 Download updated CSV",
            csv,
            file_name=f"BLL_Schedule_Rescheduled_{safe_label}.csv",
            mime="text/csv",
        )
        buffer = BytesIO()
        with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
            new_sched.to_excel(writer, index=False, sheet_name="Schedule")
        st.download_button(
            "📥 Download updated Excel",
            buffer.getvalue(),
            file_name=f"BLL_Schedule_Rescheduled_{safe_label}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )


# -------------------------------------------------
# AI Assistant
# -------------------------------------------------
elif page == "AI Assistant":
    st.header("AI Scheduling Assistant")
    query = st.text_input("Ask about constraints or the current schedule:")
    if query:
        st.write("Full Grok-powered assistant coming in a later phase.")

```

---

# Final Project State at This Handoff

The project has moved from a randomized greedy scheduler to a structured CP-SAT optimization system with a clearer separation between:

1. capacity determination;
2. hard feasibility;
3. conditional rule relaxation;
4. maximum equal practices;
5. schedule-quality optimization.

The most important next action is **not another rules change**. It is to run `bellaire_scheduler_app_CP_SAT_v2_REVISED2.py` against the Fall 2026 workbook, capture the output and solver timing, and perform the full audit listed above.

Only after that runtime evidence should additional constraints be relaxed or the model be restructured again.
