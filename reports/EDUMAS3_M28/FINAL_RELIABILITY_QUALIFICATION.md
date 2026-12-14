# Reliability qualification (M28)

**Result: PASS for the invariants below, at the M28 default and at the previous behaviour.** One failing test found on the way was a timing assumption in the test, not a product defect.

## 1. Full regression
`scripts/ci.sh`, native PostgreSQL 16 and Qdrant (`scripts/m25/native_infra.sh`), commit `f065a39` (the code freeze), host load average about 115 (shared machine):

| Run | Result | Notes |
|---|---|---|
| Final, `results/m28/ci_final.log` | **1,995 passed, 12 skipped, 2 deselected, 0 failed** (608 s) | the sealed code |
| Before the last comment-only edits, `ci_full3.log` | 1,995 passed, 12 skipped, 2 deselected, 0 failed (649 s) | `src` and `tests` identical |
| First M28 run, `ci_full.log` | 1,954 passed, **1 failed**, 12 skipped, 2 deselected | the failure below |

The two deselected tests (`tests/test_independent_m10_original.py`, two cases) are obsolete: they already fail at the M24 tag and are deselected by name in `scripts/ci.sh`. The 12 skips need a service or data that is deliberately absent.

### The failing test, diagnosed
`tests/test_m14c_runtime.py::test_resume_refused_when_allowance_exhausted_or_lease_expired` failed on this host, on the unchanged M27 tag and on M28. It kills a worker 0.3 s after starting it and expects the worker to have made all three of its generation attempts by then. With the load average at about 115 the worker often had not, so a second worker finished the job and the test saw `completed` instead of `failed`. With a 2 s wait it passed in both tries. The wait is now 1.5 s in the four places the file uses it. The product behaviour it protects, that a resumed workflow with no allowance left or an expired lease makes no provider request, was not in question.

### What the M28 default changed in the tests
Making p3 the default broke 12 older tests that assert M22–M27 wording or ordering (hint-wording format, which exercise is offered next, deflection when `EDUMAS_QUESTION_FIRST=0`). `tests/conftest.py` now:
- pins the tests of milestones M22 to M27 to `EDUMAS_PEDAGOGY=m26`, the behaviour they were written for;
- runs the reliability modules (`test_m23_durable`, `test_m26_stale_learner_state`, `test_m26f_reliability`, `test_m26f_multicourse_app`) at **both** `m26` and `p3`, so each invariant is checked at the new default too (the five stale-preference tests now accept either prompt format);
- leaves M28's own tests (`test_m28_pedagogy`, `test_m28_final`) to set the level they test.

`EDUMAS_QUESTION_FIRST` set explicitly to 0 or 1 now overrides the level; unset, it follows the level.

## 2. Invariants and where they are checked

| Invariant | Scripted-provider tests (both levels) | Real model at the default (`evidence/m28/d/recovery.json`, `scripts/m28/recovery_real.py`) |
|---|---|---|
| No reply built on learner data that changed after the turn was accepted | `test_m26_stale_learner_state.py`, `test_m26f_reliability.py` (preference changed or added while the turn waits or generates; course override kept) | **change**: preference corrected during generation → 1 replan, 1 reply, 2 model calls; the reply uses the new style |
| Exactly one reply and one recorded answer per request, also after a crash or a resumed zombie | `test_m23_durable.py`, `test_m14c_*` (leases, epoch fencing, idempotent submission) | **kill**: worker SIGKILLed mid-generation → second worker finishes; 1 reply, 1 answer, 1 delivered strategy, 2 epochs. **zombie**: worker frozen past its lease and resumed → still 1 reply |
| Nothing is published from an erased interaction | `test_m23_durable.py` (erase while generating) | **delete**: interaction deleted during generation → workflow failed, 0 replies, 0 delivered |
| No contamination across courses | `test_m26f_multicourse_app.py`, `test_m26f_reliability.py` (separate evidence per course, concurrent writes to two courses) | browser run (M28-R): the calculus record is not shown in mechanics; the other course is a clean room |
| The protected answer is not published by the new hint paths | `test_m28_pedagogy.py` (no template states an answer; contract output that sets up the computation is replaced), `test_m28_final.py` (a give-away draft is replaced by the author's hint before the optional checks see it) | blind review in the final comparison: give-aways 4 of 48 help cases for the new default (not zero); the browser hint did not contain the final number |

The real-model recovery check: 4 offers, 9 generation starts, 18,503 committed tokens, one run per case, campaign D ceilings (24 / 96 / 144,000). Pass rules were fixed before the run (they are the M26-D rules).

## 3. What this does not show
- The answer guard is a pattern check and misses some give-aways (4 of 48 in the blind review). No test claims zero.
- One calculus exercise per recovery case, one run each; not a concurrency test and not a soak test.
- The two obsolete tests stay deselected; no hosted CI run exists.
- Behaviour under concurrent real-model load on a quiet host was not measured (see `PRODUCTION_CAPACITY_AND_SCALABILITY.md`).

## 4. Clean-room copy
`scripts/m28/release_export.py` made a copy of commit `64b44f2` without git history; it was made into a new repository and `scripts/ci.sh` was run there with the project's virtual environment and **no databases**: **1,877 passed, 106 skipped, 2 deselected, 0 failed** (343 s). The skips are the tests that need PostgreSQL, Qdrant or the local benchmark files, which the copy does not contain.

The first attempt of this check **failed 3 tests**: the case-builder tests of experiment I read the local benchmark files and crashed in the copy instead of skipping. They now skip when the files are absent (`tests/test_m28_final.py`); the copy was rebuilt and the run repeated. This is the kind of defect only a clean-room run finds.

The full run above (1,995 passed) was made on `f065a39`. The sealed code commit differs from it only in test files (a renamed test and the skip markers) and documents; `git diff f065a39 64b44f2 -- src` is empty.

## 5. M28-F (the final default `p9`); all runs developer-run
Tested revision `58f8037`; its code paths are identical to the revision of the real-model runs (`4eaa483`). Host load average about 180 (shared machine). Logs in `evidence/m28/f/`.

| Run | Result | Notes |
|---|---|---|
| Full suite, native PostgreSQL 16 and Qdrant, `scripts/ci.sh -rs` (`ci_native_58f8037.txt`) | **2,363 passed, 1 failed**, 26 skipped, 2 deselected, 5 expected failures (the defect reproducer at `p6`); 27 min 17 s | the failure is `test_sigkill_midrequest_then_second_process_recovers_and_reads_back[postgres]`, a load-sensitive timing test (the killed process exited 0 instead of by signal). Isolated reruns: **1 failed, 2 passed**. Not reported as green: it is flaky on this host and was not investigated further |
| Full suite on the commit before the docs fixes, `d9dc9e6` (`ci_gate_d9dc9e6.txt`) | 2,363 passed, 1 failed | the failure was a documentation test: the new `p9` docstring moved the lines that article C quotes; ranges fixed in `4eaa483`, all 12 excerpts exact. Run before the real-model runs to catch problems from the default flip |
| Clean-room: sanitized export of `58f8037`, new repository, no databases (`ci_cleanroom_58f8037.txt`) | **2,240 passed, 0 failed**, 125 skipped (no databases, withheld benchmark and reviewer files, no Git history), 2 deselected, 5 expected failures; 14 min 32 s | the export's reviewer-wording scan: 0 unreviewed overlaps with all 7 reviewer files |
| Container build, start, smoke, restart (`container_58f8037/`) | **PASS** | scripted stand-in model; `p9` inside the container |
| Real-model recovery and browser at the final default | recovery 4 of 4; browser 24 of 25 | `EXACT_CANDIDATE_APPLICATION_AND_RECOVERY.md` |

Earlier pre-checks (`evidence/m28/f/precheck/`) are not qualification. Hosted CI has never run. An independent re-run is requested in `ATG_M28F_FINAL_PACKET.md`.
