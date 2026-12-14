# Reliability closure report (M28-R)

## Verdicts
| Item | Verdict |
|---|---|
| Intermittent SIGKILL test | **PASS (resolved).** A wall-clock coupling in the test, not a recovery defect. Fixed in the test harness; 60 of 60 repetitions pass. |
| Browser check expectation | **PASS (corrected offline).** The original actual-model result stays **24 of 25**; a four-combination regression pins the record semantics. No new live run. |
| Native reliability qualification | **PASS** at the tested revision: 2,368 passed, 0 failed (details below). |
| One unexplained event | **Open, minor.** A first worker exited with code 1 once in about 70 diagnostic runs; not reproduced in 24 further runs; cause unknown. |

## What changed, by kind
| Kind | Files |
|---|---|
| **Application source** | none. `src/` is identical to the sealed M28-F candidate (tree `d79b8b9444d4c5329811da94b9f5d4076faab145`), so that seal still describes the application |
| Test harness | `tests/test_m14c_process.py`, `tests/m14c_worker.py` (a `--clock-skew` hook), new `tests/test_m28r_assistance_records.py` |
| Scripts | `scripts/m28/browser_final.py` (one expectation), `scripts/m28/reproduce_analyses.py` unchanged |
| Release and CI files | `.github/workflows/ci.yml` (permissions, timeouts, `-rs`, article checks; **never run**) |
| Documentation | README, `docs/`, reports, articles, evidence notes |

Because tests, scripts and release files differ from the M28-F seal, the M28-R revision has its own identity (`SEAL`-style manifest in `RELEASE_MANIFEST.json`); the M28-F tag is untouched.

## 1. The SIGKILL test
Full detail and raw tallies: `evidence/m28/m28r_reliability/sigkill_diagnosis.md`.
- **Failure.** The first worker exited 0 with status `fenced` instead of being killed (`assert p1.returncode == -9`).
- **Timeline evidence.** First worker alone, 24 runs: 16 killed at the third provider request; **8 fenced after 0 to 2 requests**. Its one-second lease was not renewed in time under CPU starvation (host load about 180), storage refused the next write, and the worker stopped: the designed fencing behaviour.
- **Is recovery correct when a worker is fenced early?** 20 runs where the second worker recovered whatever happened first: 19 satisfied every invariant; 1 charged 4 attempts for 3 logged requests (an interrupted dispatch is charged whether or not it reached the provider: conservative, never an undercharge).
- **Fix.** Long first-worker lease (60 s) so it cannot be fenced before the kill; the real `SIGKILL` by the scripted provider stays; the second worker starts with a clock advanced past the dead worker's lease and ticket TTL (no sleeping). All recovery assertions are unchanged.
- **Not done.** No timeout lengthened, no assertion weakened, nothing skipped, no failed repetition hidden.
- **Qualification.** 30 repetitions of both backends (60 executions) at load about 188: **60 passed, 0 failed**. The old test failed once in eight under similar load.
- **Limits.** One host; the test no longer exercises real-time lease expiry (other tests with a fake clock and the 216-trial native experiment do); the unexplained exit-code-1 event.

## 2. The browser expectation
The M28-F actual-model run recorded 24 of 25; the failed check expected `independent - incorrect` after a nudge on the same exercise, and the product correctly recorded `hinted - incorrect` (screenshot and transcript in `evidence/m28/fr/`, unchanged). `tests/test_m28r_assistance_records.py` runs all four combinations (independent or assisted, correct or incorrect) through `Service.turn` with the exposure the application sends taken from the server's pending state, and checks the evidence record and the label the progress panel builds. The script's expectation is corrected with a comment pointing to the original result. The original result is **not** rewritten as 25 of 25.

## 3. Regression at the tested revision `20b2f76`
Host load average about 185 (shared). Developer-run.
| Run | Result |
|---|---|
| Full suite, native PostgreSQL 16 and Qdrant, `scripts/ci.sh -rs` | **2,368 passed, 0 failed**, 26 skipped, 2 deselected, 5 expected failures (the defect reproducer at `p6`); 24 min 51 s |
| Named modules, native (`evidence/m28/m28r_reliability/`) | worker interruption and recovery `test_m14c_process` 2 passed; durable execution, lease fencing and transactional publication `test_m23_durable` 78; stale learner state `test_m26_stale_learner_state` 30; correction, deletion and isolation `test_m26f_reliability` 30; multi-course isolation `test_m26f_multicourse_app` 36; depth-preference contracts 24; `p9` behaviour 90 passed + 5 expected failures; record semantics 4; `p6` behaviour 77 passed, 5 skipped |
| `p9` differential (`scripts/m28/sealed_diff.py`) | 120 scenario/level pairs identical to `candidate-edumas3-m28.1`; `p9` differs from `p6` in exactly 3 scenarios, none unintended |
| Actual-model recovery at `p9` (existing evidence) | 4 of 4 (`evidence/m28/fr/recovery.json`); not repeated |

Skips in the full run are for absent services, withheld benchmark and reviewer files, and opt-in native runs; `-rs` lists each reason in the log.

## 4. Not qualified
Hosted CI (never run); concurrent real-model load; multi-host or failover behaviour; an independent re-run of M28-R.
