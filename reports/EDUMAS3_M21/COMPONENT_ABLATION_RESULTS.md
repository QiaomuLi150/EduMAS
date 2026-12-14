# ABL1: focused component ablations (live, one run; developer evaluation, NOT independent)
Candidate `candidate-edumas3-m4213` @ 6fa00bb (sealed; regression 1,336 passed, 0 failed); packet `0b0d1fc1...1071` (FINAL seed, frozen, rehearsed). One campaign, three registered sub-experiments, each executed once; 23 offers (20 scored + 3 accounted ingestion batches of 10 interactions), 55 provider starts (journal 56, 1 proven local denial), 60,084 provider tokens, 42 encoder requests (journal = capture), 0 unknown outcomes, peak concurrency 1, all checks PASS. Manipulation checks were verified in both rehearsals and the live traces (skill dispatch events, A6 decomposition events, review decisions). n is tiny (3-4 tasks per sub-experiment): these are attributions, not significance.
## R: memory self-review on vs off (A5, hybrid memory, SAME learner and ingested history, same delivered evidence)
| Treatment | Success | Starts | Tokens | Mean latency s | Reviews | Answers changed by review |
|---|---|---|---|---|---|---|
| review on (A5) | 3/3 | 7 | 8,452 | 13.3 | 3 (all `numeric_claim_not_machine_checked`) | 0 |
| review off for conceptual answers (`escalation=selective_nr`) | 3/3 | 4 | 4,373 | 7.0 | 0 | - |
Finding: on recall answers the review restated the answer every time; skipping it halved tokens and latency at equal correctness. Caveat (independent assurance, confirmed by a prompt diff): the paired prompts carry the same answer-bearing evidence but different distractor lines, so the token and latency gap is not purely the review; the call-count difference (7 vs 4 starts) is the three reviews. Consistent with M20 (3 of 24 reviews changed anything). Recommendation: do not review conceptual/recall answers for that reason alone (keep every other trigger: rejected checks, hint-only, disclosure, untyped student claims). Not yet the default.
Post-run audit: in both arms the ABL-R3p success came from the clarify repair. The first action asked for a calendar date for "the original deadline", and the repair produced the correct answer. Without the repair each arm is 2/3. The review comparison is unaffected: the same rescue happened in both arms, and the review left the repaired answer unchanged (`evidence/CLARIFY_REPAIR_LIVE.json`).
## S: deterministic skills on vs off (A4; S1 skill-first vs E2)
| Treatment | Success | Starts | Tokens | Mean latency s | Skill dispatches |
|---|---|---|---|---|---|
| skills on, supported tasks (km/h -> m/s; linear equation) | 2/2 | **0** | **0** | 1.5 | unit_conversion applied, symbolic_equation_solve applied |
| skills off, same tasks | 2/2 | 6 | 4,787 | 10.9 | - |
| negative control ("convert kg to litres"), both arms | clarification 2/2 | 1 each | 751 each | 3.9 / 5.1 | skills on: `solver_general` fell back to the agent (no inappropriate dispatch) |
Finding: skills deliver an independent computational benefit on supported tasks (no model call, ~7x faster) with equal correctness, and did not misfire on the negative control.
## D: decomposition on LONG evidence units (A5 single pass vs A6 unit-scoped decomposition; identical evidence)
| Treatment | Success | Starts | Tokens | Mean latency s |
|---|---|---|---|---|
| A5 | 4/4 | 16 | 19,168 | 34.6 |
| A6 (decomposed all four; 0 unit failures) | 4/4 | 20 | 21,802 | **105.5** |
Units were ~350-450 characters with 3-5 checks each (four units per task). Finding: still no accuracy benefit; +14% tokens and ~3x serial latency (four unit calls plus aggregation; the logical critical path would be 2 calls, but parallel execution was not run or authorised). Together with W1 this is a consistent negative result for decomposition at these unit sizes.
