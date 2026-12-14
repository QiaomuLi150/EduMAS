# M26 step 1: connecting the two M25 fixes to the application

Branch `edumas3-m26`, from the audited M25 state.

## Fix 1 — stale learner data after a delay or crash (on by default; it is a bug fix)
**Correction to the M25 handoff.** It said to wire `Executor.learner_version`. That hook covers multi-node workflows, and the application refuses learner-bound sessions for those (`durable_memory_sessions_unsupported`), so wiring it would have changed nothing.

The same failure exists in the path the product does use, the durable single-agent tutor, and was reproduced before changing anything: a preference corrected while a turn waited for a worker was ignored, with zero replans, and the reply was published. Cause: replanning only looked at evidence the plan had **cited**; newly added data is cited by nothing.

Fix: the plan records a digest of the learner's rows, taken before it reads them. It is checked when a worker loads the turn (replan; no model cost) and inside the publication transaction (reject and regenerate). `edu/accept.py::learner_version`; tests `tests/test_m26_stale_learner_state.py` (3 failed before the fix; 2 guard against over-triggering).

Cost: none when nothing changed. If the learner changes data during generation, the reply is generated again (bounded at three attempts).

Not covered: the non-durable synchronous turn (a change during one request); the multi-node hook remains opt-in and unused.

## Fix 2 — hybrid answer extraction (**on by default**; `EDUMAS_HYBRID_EXTRACT=0` turns it off)
Rules first (also with spoken numbers rewritten as digits); one model call only when they find no eligible answer and the message contains a number. Both sources pass the validator. Only the learner's answer is affected; intents and preferences stay with the rules. The call comes out of the turn's call allowance; a failure or timeout (20 s) falls back to the rules; disabled under strict campaign accounting; durable turns still use the rules only.

Offline replay of M25-E's recorded model replies through the production function (`scripts/m26/replay_extractor.py`, `evidence/m26/extractor_replay.json`):

| 96 messages | Answers captured (of 31) | Messages with a wrong answer | Precision | F1 | Model calls |
|---|---|---|---|---|---|
| Current default | 8 | 4 | 0.67 | 0.36 | 0 |
| New rules only | 13 | 1 | 0.93 | 0.57 | 0 |
| Production hybrid | 20 | 2 | 0.91 | 0.74 | 59 |
| (without the echo check) | 24 | 2 | 0.92 | 0.83 | 59 |

No false answers on the 20 planted controls in any row. The production code adds one check the experiment did not have: a model-found value that also appears in the exercise text is asked about instead of graded. In this replay it cost four captures and prevented nothing; the replay uses long conversation context as the "exercise", which likely inflates that. Kept, because asking is recoverable and a wrong grade is not.

## Live check of the production extractor (passed)
Owner-authorised, at most 100 requests; used 85 (80 extractions + 5 in two application turns). `Qwen/Qwen3.8-27B-INT4`, commit `e4ec912`, 137 test messages never previously sent to a model, 39 of them planted controls. Pass rules fixed in the script before the run. `scripts/m26/extract_check.py`, `evidence/m26/extract_check.json`.

| 137 fresh messages | Answers captured (of 50) | Messages with a wrong answer | Precision | F1 |
|---|---|---|---|---|
| Current default | 15 | 6 | 0.71 | 0.41 |
| New rules only | 25 | 8 | 0.76 | 0.59 |
| **Production hybrid** | **37** | 8 | **0.82** | **0.76** |

F1 gain over the default +0.35 [0.22, 0.49]; no false answer on any control; 0 errors; extraction latency P50 0.76 s, P95 1.35 s. In the real application, "landed on 4 after dividing" was recorded and graded correct, and "my friend landed on 4" was rejected as not the student's own.

**All 8 wrong answers come from the deterministic rules; the model added none.** Three are new, from the spoken-number rewrite: "thirty-two over forty" is read as 32, and an expression read aloud ("eight hundred two minus one hundred twenty-three", "three times six is...") is taken as an answer. Precision clears the 0.80 rule narrowly.

### Fix for those cases (`live_extract.settle_value`)
A fraction is recorded as its quotient; in a sentence with a calculation the stated result is the answer ("three plus three is six" → 6); a calculation with no result is not an answer. Applied to rule and model values. M25 experiment code is unchanged.

| Rules only | Correct answers | Wrong answers | Precision |
|---|---|---|---|
| 127 messages **not** used to find the bug, before → after | 18 → 19 | 5 → 3 | 0.78 → 0.86 |
| the 137 it was found on (not independent), before → after | 25 → 27 | 8 → 2 | 0.76 → 0.93 |

`scripts/m26/rules_fix_check.py`, `evidence/m26/rules_fix_check.json`. Small counts. The live figures above predate this fix. SQLite suite: 1,620 passed, the two old failures; PostgreSQL not rerun (no storage code changed). 

## Regression (commit `7fcbf80`)
SQLite 1,608 passed; native PostgreSQL 1,660 passed; the same two M10-era tests fail on both, as before M26. Browser smoke 10/10. No live model call was made in that regression.

## Switched on by default (owner decision, 2026-12-10)
After the live check and the rule fix. Unchanged limits: durable turns still use the rules only; disabled under strict campaign accounting; needs at least two calls left in the turn. The rule fix itself has not been re-run with the live model. SQLite suite: 1,621 passed, the two old failures.

## Controller plan removed from the tutor prompt (owner decision, 2026-12-10)
M25-L: the same typed state without the controller's verdict scored no worse (blind review 18/24 vs 16/24) and cost fewer tokens.
The default prompt on the p1p/p3 path now carries reply requirements only (grading result, the exercise to give, answer withholding, learner preferences, length), not the chosen teaching move, its reasons or the expert hint text. `EDUMAS_CONTROLLER_PLAN=1` restores the old block. The policy still runs: it picks the pending exercise and drives the answer guard.

**Limit:** the M25 ablation removed a one-line verdict in a benchmark prompt, not this production block. The new prompt has passed offline tests only (1,692 passed with PostgreSQL); its replies have not been checked with the real model.

### Live comparison, old vs new prompt (25 of at most 40 requests; `evidence/m26/prompt40/`)
8 situations, one reply per prompt, read by the author (not blind). Too small for a quality claim.
- No reply tripped the automatic answer-leak check; prompt size about the same.
- 7 situations: broadly equivalent; new replies tend to be longer.
- Wrong answer ("3 N"): **new prompt worse.** It all but gave the answer ("What is 3 kg times 10 m/s^2? That's the force the table must supply"); the old one asked the learner to explain their reasoning. The leak check does not catch a spelled-out final calculation.
- Defect, both prompts: after a correct answer (30 N) the next exercise's answer is also 30 N, so the guard drops the sentence confirming the learner was right.
- Defect, both prompts: on an unclear answer ("maybe 20 N? not sure") the learner is shown text written about them ("The learner's ... Confirm which quantity they are estimating").

### Outcome (owner decision, 2026-12-10)
The old prompt is the default again (`EDUMAS_CONTROLLER_PLAN=0` selects the experimental one). Both defects are fixed in code, so they apply to either prompt: a correct answer is re-acknowledged ("That's correct.") when the guard has edited the reply, and a clarification that is a note about the learner is replaced by a question to them. Tested with scripted models, not re-run live.
