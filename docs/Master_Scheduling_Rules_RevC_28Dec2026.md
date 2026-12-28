# Master scheduling rules — Revision C (28 December 2026)

## Revision History

| Revision | Date | Guidelines version | Status |
| --- | --- | --- | --- |
| Revision A | 4 September 2026 | v001 — Fall 2026 RevA | Baseline. All September 4, 2026 rules are retained below, unchanged. |
| Revision B | 28 December 2026 | v002 — RevB — Dec 28, 2026 | Archived. Adds the Revision B Addendum. Where the addendum refines a Revision A statement, the addendum controls. |
| Revision C | 28 December 2026 | v003 — RevC — Dec 28, 2026 | Current. Retains Revision A and Revision B in full and adds the Revision C Addendum — Intra-League & Inter-League Game Spacing Matrix. |

Revision B refinements, in brief (full text in the Revision B Addendum):

1. End-of-season game preference is soft and relaxable.
2. Ordered flex rules activate one by one, in priority order, only as a fallback.
3. Multi-team coach conflict avoidance is a soft, relaxable preference.
4. Minimal-disruption rainout rescheduling locks completed events and prefers shifting practices over moving games.
5. Generic multi-season architecture supports Fall, Spring, or any custom BLL season.

Revision C addition, in brief (full text in the Revision C Addendum):

6. Records the Fall 2026 same-field, start-to-start game spacing for every ordered league pair (AL, NL, TX, RL, TB) as a configurable 5×5 matrix, enforced by the scheduler and the independent validator.


Machine-readable transcription; original Word document in docs is authoritative. Tables are transcribed in document order.

BELLAIRE LITTLE LEAGUE

Master Scheduling Reference

Authoritative rules for Texas (TX) · National (NL) · American (AL) · Rookie (RL) · T-Ball MW · T-Ball TTh

Version: Revision C — 28 December 2026

Baseline: 4 September 2026 — Revision A (preserved in full below and archived as guidelines version v001)

This is the single authoritative scheduling rules document as of 4 September 2026, Revision A. It supersedes Bellaire_Little_League_Master_Scheduling_Reference_22August2026.docx and earlier drafts. Season configuration workbooks and the scheduling application must follow these rules. Season-specific numbers (team counts, dates, allowed days, game/practice targets, blackouts and enabled special features) live in the Season Configuration workbook and should not be hard-coded unless expressly identified as a structural rule.

PART 1 — Common Rules Across All Leagues

These rules apply to every league. League-specific rules in Part 2 supplement — not override — these rules except where a league section expressly creates a special exception.

1 · Parity, Priority & Optimization Hierarchy

Equal games (hard)

- Every team finishes with the same number of regular-season games as every other team in its league.

- The Season Configuration game target is the goal. If the target cannot be given equally to every team, use the highest lower parity-valid equal number that is feasible. Do not leave leftover games on only some teams.

- Game count has priority over practice count. The scheduler first establishes the maximum feasible equal regular-season game count for each league before optimizing in-season practices.

- After game counts are fixed, game dates/times/opponents may still move during the joint scheduling solve so that practice parity, practice distribution and other higher-priority rules can be satisfied. Game count is not reduced merely to improve practice placement or fairness.

- Unused legal field/time capacity is listed as Open Time Slot after maximum equal games and maximum equal practices are determined. Unused game capacity does not automatically become practice capacity.

Equal practices (hard count; configured target is soft)

- Every team in a league finishes with the same number of counted practices.

- In-season practice targets on the configuration sheet are goals, not hard quotas. If the target cannot be given equally to every team, schedule the maximum lower common equal practice count.

- A team never receives an extra practice merely because a legal slot remains open. Excess capacity is left as Open Time Slot.

Optimization order

- The intended solve priority is: (1) hard structural rules, (2) maximum equal games, (3) strict third-meeting sequencing, (4) maximum equal practices, (5) practice distribution and fairness quality, and (6) Open Time Slot labeling.

- A mathematically unique schedule is not required. The objective is a deterministic, highest-quality feasible schedule for the same inputs and rules.

2 · Opponent Coverage & Repeat Sequencing

- A second regular-season meeting between the same two teams is allowed before either team has played every other opponent once.

- A third (or later) regular-season meeting between the same two teams is not allowed until BOTH teams in that matchup have played every other team in their league at least once.

- Opponent diversity is a strong preference: after required game counts are fixed, the scheduler should maximize the number of distinct opponents and avoid unnecessary third, fourth or later meetings.

- Scrimmages do not count toward regular-season opponent coverage or standings.

- Conditional relaxation: if CP-SAT proves that the strict third-meeting rule is infeasible at the already-established maximum equal game counts, the rule may be relaxed only to the minimum extent necessary. The scheduler should minimize the number of leagues requiring relaxation and then minimize the actual number of premature third-or-later meetings. Any such relaxation must be reported explicitly; it may not occur silently.

3 · Home / Away, Field & Time Balance

- Home and away totals should be as equal as possible; |home − away| ≤ 1 is the goal.

- For repeated matchups, home/away orientation must alternate chronologically. The second meeting reverses the first; the third reverses the second; and so on.

- Balance games and practices across each league’s available fields as evenly as practical.

- Practice-only fields (for example, Bayland for AL/NL and Gee for Rookie) are never used for games.

- Balance early versus late game assignments for each team as evenly as practical.

4 · Time Slots — Weekday Game Windows

Weekday regular-season game start and end times by league:

- American League and National League: start 5:30 pm or 7:30 pm (games hold 2 hours).

- Texas League: start 5:30 pm or 7:00 pm (games hold 90 minutes).

- Rookie League: early window start 5:00 pm / end 6:15 pm, or late window start 6:20 pm / end 7:35 pm. Both windows are acceptable. Field hold is 75 minutes.

- T-Ball MW and T-Ball TTh: early window start 5:00 pm / end 6:00 pm, or late window start 6:15 pm / end 7:15 pm. Both windows are acceptable. Field hold is 60 minutes.

The two Rookie windows do not overlap (5:00–6:15 then 6:20–7:35). T-Ball windows do not overlap (5:00–6:00 then 6:15–7:15).

Saturday (when the allowed-days grid is Yes): earliest start 9:00 am. AL/NL successive games on Tiras/Weston start 2 hours after the previous start. TX / Rookie / T-Ball successive games on Kindle / Fox / Gee start 90 minutes after the previous start unless a league section says otherwise.

Hard constraint: no Friday late game (7:00 / 7:30 pm) followed by a Saturday early game (9:00 / 9:30 / 10:00 am) for the same team.

5 · Blackouts

- Read Description on each blackout row.

- Full blackout (for example, “No games or practices”): zero events for the leagues listed.

- Practices-only blackout (for example, “Practices only — no games”): practices may be scheduled; games may not.

- Applies To may be All Leagues or a specific league.

- Fall 2026 examples: Monday 7 September 2026 full blackout (Labor Day); Monday 21 September 2026 practices only.

6 · Season Structure

- Seasons are labeled by type and year (for example, Fall 2026 or Spring 2027).

- Practice-only period: Practice Start through Practice-Only Period End (or the day before Regular Games Start).

- Regular games: Regular Games Start through Last Regular-Season Game.

- Allowed play/practice nights come from the Yes/No grid on Season Overview Master and are not hard-coded weekdays.

- T-Ball is two leagues: T-Ball MW and T-Ball TTh. They are rostered and scheduled separately.

7 · Practice Session Structure & In-Season Distribution

Ordinary practice structure

- Every ordinary practice is 90 minutes.

- Two teams share the ordinary practice slot: 45 minutes on the field and 45 minutes in cages, then switch.

- The Texas 11th-Wheel practice is a specific exception to the ordinary two-team / 90-minute structure and is governed by the Texas League section below.

In-season practice distribution

- Hard end-of-season rule: a team’s final regular-season event must be a GAME. No in-season practice may be scheduled after that team’s final regular-season game.

- Practices after the practice-only period should be spread throughout each team’s regular-season calendar rather than clustered at the beginning or end.

- The scheduler should strongly prefer practices in different portions of the season (early, middle and late) when the practice count and available dates permit.

- Practice-streak preference by season phase: during the first one-third of the in-season period, consecutive practices are allowed without a spacing penalty. During the middle and final two-thirds of the in-season period, prefer zero consecutive practices for a team; two consecutive practices may be used when needed. Three consecutive in-season practices without a game remains the hard maximum.

- Hard cap: no team may have more than three consecutive in-season practices without a game at any point in the in-season period. This restriction does not apply during the practice-only period.

- Among schedules with the same higher-priority game and practice counts, minimize practice clustering and excessively long gaps between a team’s practices.

- A configured Last Practice Date is an outer calendar boundary, not permission to schedule a practice after that team’s final regular-season game.

Rule type | Treatment
HARD | Equal counted practice totals within each league.
HARD | No practice after a team’s final regular-season game; final regular-season event must be a game.
HARD | No more than 3 consecutive in-season practices without a game.
STRONG PREFERENCE | During the first third of the in-season period, consecutive practices are allowed without penalty. During the final two-thirds, prefer no consecutive practices; allow two when needed. Continue to spread practices across the season.
PREFERENCE | Minimize clustering and large gaps, subject to higher-priority game and parity rules.

8 · Scrimmages

- Pre-season only. Scrimmages do not count toward regular-season game totals, opponent coverage or standings.

- Count per league is configurable (0–3) on Scrimmages & Special.

- As of 4 September 2026 the app does not schedule scrimmages; this remains deferred functionality.

9 · Rice University Exhibition (Spring, AL only)

- No Rice Day in Fall.

- Every AL team plays that day, sequenced from the configured first-game start with the configured gap between games.

- That calendar date is a full blackout for all other leagues and fields.

- Must be schedulable stand-alone without reshuffling the main season; capability remains outstanding in the app.

10 · Mid-Season Re-optimization

- Completed events stay fixed and continue to count toward all parity and fairness rules.

- Modes: Best-Fit (local), Least-Impact, Full Re-optimize of remaining events only.

- Any re-optimization must continue to honor the current third-meeting rule and the no-practice-after-final-game rule for the remaining schedule.

11 · Configuration Inputs & Blank Values

- Season Overview Master + league Override tabs.

- Teams sheet, including separate T-Ball MW and T-Ball TTh sections.

- Scrimmages & Special (reference until scrimmages are scheduled by the app).

- Blackouts on Season Overview Master.

- Fields & Rules is human reference; field maps and times are also encoded in the app.

- Blank, non-applicable or season-inapplicable optional inputs are ignored. The scheduler must not invent teams or activate Spring-only/special features solely because a related field exists elsewhere in the workbook.

PART 2 — League-Specific Rules

Texas League (TX)

- Primary game fields: Kindle and Fox. Weston remains restricted except for specifically authorized uses.

- Weekday game times: 5:30 pm and 7:00 pm.

- Allowed days come from the configuration grid (Fall 2026 default Mon/Wed; Saturday No).

- Team count is whatever is populated on the Teams sheet (Fall 2026 working count: 11).

Texas 11th-Wheel practice

- When the Season Configuration 11th-Wheel toggle is Yes, a TX team may be assigned the configured Weston 11th-Wheel practice opportunity in conjunction with the authorized AL Weston early game exception.

- The 11th-Wheel session is a counted TX practice and is included in equal-practice parity.

- A TX team may receive at most one 11th-Wheel session per season unless the Master Reference is later changed.

- The 11th-Wheel may be used only when total TX practice equality is preserved; it is not an extra bonus practice for selected teams.

- The 11th-Wheel counts for one-event-per-team-per-day and in-season practice-streak rules.

- The configured Fall 2026 11th-Wheel is a one-team 5:30–6:30 pm Weston practice and is an explicit exception to the ordinary two-team / 90-minute practice structure.

National League (NL)

- Primary game fields: Tiras and Weston. Bayland is practice-only.

- Weekday game times: 5:30 pm and 7:30 pm.

- Allowed days from the grid (Fall 2026 default Tue/Thu).

American League (AL)

- Primary game fields: Tiras and Weston. Bayland is practice-only.

- Weekday game times: 5:30 pm and 7:30 pm.

- Rice Exhibition is Spring-only (see Part 1).

Rookie League (RL)

- Primary game fields: Fox and Kindle. Gee is overflow for practice only and is never used for Rookie games.

- Weekday game times (both acceptable): 5:00 pm–6:15 pm or 6:20 pm–7:35 pm.

- Allowed days from the grid (Fall 2026 default Tue/Thu).

- Teams sheet Group column (Tue/Sat vs Thu/Sat) is the intended weekday grouping when Saturday play is on; the solver does not yet lock weekday opponents to group.

- Saturday field switch (all Kindle until a date, then all Fox) remains a future configuration + enforcement item if Saturday is enabled.

T-Ball MW and T-Ball TTh

- Treated as two distinct leagues because they play on different days.

- All events at Gee only.

- Weekday game times (both acceptable): 5:00 pm–6:00 pm or 6:15 pm–7:15 pm.

- T-Ball MW typically Mon/Wed and T-Ball TTh typically Tue/Thu; exact nights come from the allowed-days grid.

- Fixed time-slot notes on the Teams sheet are not yet enforced by the solver.

- If a T-Ball roster section is blank, it is ignored rather than populated with placeholder teams by the scheduler.

PART 3 — Solver & App Workflow

1 · Optimization Solver

- The primary schedule generator uses Google OR-Tools CP-SAT rather than the former randomized greedy scheduling core.

- The solver is intended to distinguish a proven infeasible model from a timeout/unknown result or a model-code error. The app must not describe UNKNOWN as proof that the baseball rules are impossible.

- No hard or conditional rule may be silently relaxed. Any authorized relaxation must be surfaced in the app/report.

2 · Staged Solve Architecture

- Stage 1 — Game-count capacity/feasibility: calculate arithmetic upper bounds (target, legal dates, field/time capacity and parity), then test only candidate equal game-count vectors using a stripped-down games-only feasibility model.

- Stage 1 intentionally omits opponent-repeat sequencing, home/away orientation, practices and fairness objectives; those details are not needed merely to establish maximum equal game counts.

- Stage 2 — Third-meeting rule: with game counts fixed, attempt strict third-meeting sequencing. Relax only after strict infeasibility is proven, and then minimize the extent of relaxation.

- Stage 3 — Joint game/practice placement: game counts stay fixed, but game placement may move while the solver maximizes equal practices and enforces practice timing/distribution rules.

- Stage 4 — Quality optimization: maximize opponent diversity; avoid unnecessary later meetings; improve home/away, early/late, field balance and practice distribution without sacrificing higher-priority rules.

- Stage 5 — Open Time Slot: label remaining legal unused capacity only after game and practice totals are fixed.

3 · App Pages / Workflow

- Dashboard: snapshot, parity, conflict detection, missing/opponent-coverage issues and Rules scorecard.

- Rule Report: dedicated rule-compliance and optimization-status view.

- Season Setup: upload the Season Configuration workbook.

- Schedule Generator: builds the season under this Master Reference.

- Rainout Rescheduler: Best-Fit, Least-Impact and Full Re-optimize modes with completed events locked.

- Future diagnostic goal: when a target is reduced or a conditional constraint must relax, identify the binding rule/capacity issue and provide a practical remediation path rather than only reporting a generic failure.

PART 4 — Deferred / Future Functionality

- Preseason scrimmage generation remains deferred.

- Rice University Exhibition stand-alone scheduling remains outstanding for Spring seasons.

- Rookie weekday grouping and Saturday field-switch enforcement remain future items when Saturday play is enabled.

- T-Ball fixed time-slot notes remain future enforcement functionality.

- Constraint-remediation diagnostics should eventually be merged into the current solver core after runtime validation of the latest staged architecture.

Document Control

File name for this revision: Bellaire_Little_League_Master_Scheduling_Reference_04September2026_RevA.docx

Prior file Bellaire_Little_League_Master_Scheduling_Reference_22August2026.docx is superseded.

Material changes in this revision:

- Replaces prior opponent-coverage language with the current rule allowing second meetings while restricting third-or-later meetings until both teams have completed first-pass opponent coverage.

- Documents the conditional, explicitly reported relaxation process for the third-meeting rule.

- Clarifies game-count priority over practice count while allowing game placement to move during joint optimization.

- Adds hard and preference rules for spreading in-season practices throughout the regular season.

- Refines in-season practice spacing: consecutive practices are allowed without penalty during the first third of the in-season period; during the final two-thirds, prefer no consecutive practices, allow two when needed, and retain three as the hard cap.

- Adds the hard rule that a team’s final regular-season event must be a game and prohibits practices after that team’s final regular-season game.

- Documents the Texas 11th-Wheel as a counted practice for TX parity and as a specific practice-structure exception.

- Documents blank/non-applicable input handling and the staged CP-SAT solver architecture.

— End of Master Scheduling Reference —

---

## Revision B Addendum (December 28, 2026)

This addendum records five refinements approved on December 28, 2026. Every September 4, 2026 Revision A rule above remains part of these guidelines. Where this addendum refines a Revision A statement, this addendum controls. Revision A remains archived, unchanged, as guidelines version v001 (Fall 2026 RevA).

### B1 · End-of-Season Game Preference (Soft)

- "Last event must be a game" is explicitly a **soft, relaxable preference**. It is never a hard constraint that blocks a feasible schedule.
- The scheduler prefers that every team's final regular-season event is a game, and prefers zero teams ending on a practice whenever that is feasible.
- If ending every team on a game cannot be achieved without violating a hard rule or reducing required equal game or practice counts, the schedule is still produced. Any team whose final regular-season event is a practice is reported rather than treated as a failure that blocks the schedule.
- This refines the Revision A statements in Part 1, Section 7 that describe the final regular-season event as a hard end-of-season rule, and the related Revision A references in Section 10. Those statements remain visible above as the September 4, 2026 baseline.

### B2 · Ordered Flex Rules (Fallback Only)

- Strict rules are always tried first.
- Flex rules — overflow slots, shortened practice durations, home/away alternation, third-meeting sequencing, and back-to-back limits — activate one by one, in priority order, **only** when the strict rules cannot mathematically produce a feasible schedule.
- A flex rule is not used merely to improve a schedule that the strict rules can already produce.
- Every activated flex rule is reported in the Rules Report. No flex rule may be applied silently.

### B3 · Multi-Team Coach Conflict Avoidance (Soft)

- Coaches who manage two or more teams, including coaches whose teams are in different divisions, can be entered in the Season Inputs tab.
- The solver minimizes same-day overlapping events for those coaches strictly as a **soft, relaxable preference**. Coach conflicts never make a schedule infeasible and never override hard rules or equal game and practice counts.
- Any unavoidable overlap for a multi-team coach is reported as a soft warning.

### B4 · Minimal-Disruption Rainout Rescheduling (Practices Before Games)

- A rainout re-solve permanently locks all completed games and practices on or before the cutoff date. Locked events are not moved.
- The re-solve disturbs the fewest possible bystander teams — teams that were not themselves rained out.
- The re-solve strongly prefers shifting practices rather than moving scheduled games. A rained-out game is absorbed by moving practices whenever that is feasible.
- The rainout result reports how many games moved and how many practices moved, along with the teams affected.

### B5 · Generic Multi-Season Architecture

- The scheduler supports Fall, Spring, or any custom BLL season.
- A season is configured either by uploading the Excel Season Configuration workbook or by editing the season directly in the in-app **Season Inputs** tab.
- Schedule Explorer supports filtered exports of the current view to calendar files (.ics for Google, Outlook, and Apple Calendar) and to .csv and .xlsx.
- Umpire and crew **Daily Field Sheets** provide chronological, field-by-field sheets with start and end times, durations, and turnaround gaps.
- A one-click **BLL Website JSON** export produces the schedule file for bellairell.org/schedule/.

### Revision B Document Control

- File name for this revision: Master_Scheduling_Rules_RevB_28Dec2026.md
- Guidelines version label: RevB — Dec 28, 2026 (v002)
- Baseline retained: Fall 2026 RevA (v001), transcribed from Bellaire_Little_League_Master_Scheduling_Reference_04September2026_RevA.docx

— End of Master Scheduling Reference, Revision B —

---

## Revision C Addendum — Intra-League & Inter-League Game Spacing Matrix

This addendum records the same-field game time gaps measured from the published Fall 2026 schedule, approved for inclusion on December 28, 2026. Summary of the minimum start-to-start game spacing: AL -> AL 120 min, NL -> NL 120 min, TX -> TX 90 min, RL -> RL 80 min, TB -> TB 75 min; inter-league TX -> AL 120 min and AL -> TX 90 min (observed); other inter-league pairs use the first league's spacing (AL 120, NL 120, TX 90, RL 80, TB 75). The full 5×5 matrix is in section C2. Every September 4, 2026 Revision A rule and every Revision B refinement above remains part of these guidelines. Revision A remains archived, unchanged, as guidelines version v001 (Fall 2026 RevA), and Revision B remains archived, unchanged, as guidelines version v002 (RevB — Dec 28, 2026).

### C1 · What the game spacing and turnaround gap measures

- **Game spacing** (the turnaround gap between games) is the **start-to-start** time, in minutes, between two games played on the **same field** on the **same day**, measured from the earlier game (the *first league*) to the next game (the *second league*).
- The minimum depends on the ordered pair *(first league, second league)*, because the first league's game length and the normal turnaround after it set the next start time.
- Leagues: **AL** (American League), **NL** (National League), **TX** (Texas League), **RL** (Rookie Ball), and **TB** (Tee Ball). Tee Ball divisions **TB-MW** and **TB-TTh** use the **TB** row and column.
- The matrix is configurable in the scheduler (SeasonConfig.game_spacing_minutes) and is stored on the app's persistent data disk as game_spacing_rules.json, seeded automatically with these defaults.

### C2 · Full 5×5 game spacing matrix (minimum start-to-start minutes)

Rows are the first (earlier) game's league; columns are the second (later) game's league.

| First game \ Second game | AL | NL | TX | RL | TB |
| --- | --- | --- | --- | --- | --- |
| **AL** | 120 (observed) | 120 (derived) | 90 (observed) | 120 (derived) | 120 (derived) |
| **NL** | 120 (derived) | 120 (observed) | 120 (derived) | 120 (derived) | 120 (derived) |
| **TX** | 120 (observed) | 90 (derived) | 90 (observed) | 90 (derived) | 90 (derived) |
| **RL** | 80 (derived) | 80 (derived) | 80 (derived) | 80 (observed) | 80 (derived) |
| **TB** | 75 (derived) | 75 (derived) | 75 (derived) | 75 (derived) | 75 (observed) |

### C3 · Pairs directly observed in the published Fall 2026 schedule

Intra-league games (same field, same day):

| First game -> Second game | Fall 2026 start times | Start-to-start gap | Occurrences |
| --- | --- | --- | --- |
| AL -> AL | 5:30 PM -> 7:30 PM | 120 min | 15 |
| NL -> NL | 5:30 PM -> 7:30 PM | 120 min | 23 (plus 1 at 105 min: 5:30 PM -> 7:15 PM) |
| TX -> TX | 5:30 PM -> 7:00 PM | 90 min | 21 (plus 4 at 105 min: 5:30 PM -> 7:15 PM) |
| RL -> RL | 5:00 PM -> 6:20 PM | 80 min | 10 |
| TB -> TB | 5:00 PM -> 6:15 PM | 75 min | 10 |

Inter-league games (same field, same day). Only 2 of the 20 ordered inter-league game pairs shared a field on the same day in Fall 2026:

| First game -> Second game | Field | Fall 2026 start times | Start-to-start gap | Occurrences |
| --- | --- | --- | --- | --- |
| TX -> AL | Tiras Field | 5:30 PM -> 7:30 PM | 120 min | 6 |
| AL -> TX | Tiras Field | 5:30 PM -> 7:00 PM | 90 min | 3 in the final schedule (5 in the Sept 11 snapshot) |

Observed inter-league mixed game/practice handoffs (recorded for reference; the game spacing check applies to game -> game pairs):

| First event -> Second event | Field | Fall 2026 start times | Start-to-start gap |
| --- | --- | --- | --- |
| TB (Game or Practice) -> TX Practice | Gee Field | 6:15 PM -> 7:30 PM | 75 min |
| AL Practice <-> TX Practice | Tiras Field | 5:30 PM -> 7:00 PM | 90 min |

### C4 · Derived values for pairs not observed in Fall 2026

- The other 18 ordered inter-league game pairs never shared a field on the same day in Fall 2026. Each is filled with the **first league's default game slot spacing**: AL 120 min, NL 120 min, TX 90 min, RL 80 min, TB 75 min.
- The two observed inter-league overrides are stored explicitly: **AL -> TX = 90 min** and **TX -> AL = 120 min**. Every one of the 25 ordered pairs therefore has an explicit, configurable value in minutes.
- A custom division that is not in the matrix falls back to that division's configured game length.

### C5 · How the scheduler applies the matrix

- The CP-SAT solver does not place two games on the same field and date when their start-to-start gap is below the matrix minimum for *(first league, second league)*. This applies in schedule generation and in rainout re-solves, in addition to the existing zero-physical-overlap rule.
- The independent validator checks consecutive games on the same field and date and flags any pair whose start-to-start gap is strictly less than the configured minimum. Results appear in the Rules Compliance Report as "Same-Field Game Spacing (Start-to-Start)".
- The published Fall 2026 schedule meets every value in this matrix.

### Revision C Document Control

- File name for this revision: Master_Scheduling_Rules_RevC_28Dec2026.md
- Guidelines version label: RevC — Dec 28, 2026 (v003)
- Prior revisions retained: Fall 2026 RevA (v001) and RevB — Dec 28, 2026 (v002)

— End of Master Scheduling Reference, Revision C —
