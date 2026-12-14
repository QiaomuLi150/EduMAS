# M26-F reliability

**Status: PASS within the tested scope** (process crashes, frozen workers, concurrent writes, changes during generation, on one host).

## Required cases
| Case | Result | Evidence (test file, or recorded run) |
|---|---|---|
| Same assessment delivered twice | one record | `test_m23_concurrency.py::test_duplicate_delivery_of_one_attempt_from_many_workers_leaves_one_row` (12 workers); `test_m23_durable.py::test_resubmission_with_the_same_key_never_duplicates_state` |
| Concurrent updates, same learner | all recorded; state equals the one-at-a-time result | `test_m23_concurrency.py` (48 observations; corrections; preferences) |
| Concurrent updates, two courses | each course keeps its own records and one active preference | `test_m26f_reliability.py::test_concurrent_writes_to_two_courses_stay_separate` |
| Correction or deletion in one course | other course unchanged | `test_m26f_multicourse_app.py::test_deleting_in_one_course_leaves_the_other`, `::test_course_preference_overrides_global_only_in_its_course` |
| Global preference changes during a turn | turn replanned; a course preference still wins in its course | `test_m26_stale_learner_state.py`; `test_m26f_reliability.py::test_global_preference_changed_during_generation_keeps_the_course_override` |
| Course preference changes during a turn | stale reply not published | `test_m26f_reliability.py::test_course_preference_changed_during_generation_is_not_published_stale` |
| Worker interrupted, resumed from checkpoint | exactly one reply | `test_m23_durable.py`; M25 fault runs (216 trials, scripted model); M26 real-model crash run 6/6 (`evidence/m26/live150/crash.json`) |
| Stale checkpoint | rejected | `reports/EDUMAS3_M25/NATIVE_RELIABILITY_REPORT.md`; `test_m26_stale_learner_state.py` |
| Frozen ("zombie") worker wakes up late | cannot publish | `test_m23_durable.py::test_a_zombie_worker_cannot_publish_personalization`; M25 5/5 with SIGSTOP |
| Delayed write to the search index after deletion | deletion not reported complete until resolved | M25 fault runs (real Qdrant); `test_m23_m10_replacements.py` |
| Learner and course isolation | no cross-reads; another learner's record cannot be deleted | `test_m26f_multicourse_app.py::test_learners_are_isolated_and_bad_input_is_refused`; scale runs: 0 leaks in 39,813 turns |
| State after restart | progress kept | `test_m26f_multicourse_app.py::test_progress_survives_a_server_restart`; browser run in `STREAMLIT_E2E_QUALIFICATION.md` |

The tests in `test_m26f_reliability.py`, `test_m23_concurrency.py`, `test_m23_durable.py` and `test_m26_stale_learner_state.py` passed together on 2026-12-10 with native PostgreSQL available (36 passed).

## With the real model
Run once on 2026-12-10 at commit `0bd8c82`, rules fixed beforehand: `scripts/m26/d_check_recovery.py`, `evidence/m26f/d/recovery.json`. All four used a durable calculus turn.

| Case | Replies published | Model calls | Result |
|---|---|---|---|
| Worker killed (SIGKILL) while the model was generating; second worker finished | 1 | 2 | PASS |
| Course preference corrected during generation | 1 (replanned once, uses the new style) | 3 | PASS |
| Learner deleted the interaction during generation | 0 | 1 | PASS |
| Worker frozen past its lease, successor finished, first woken | 1 | 2 | PASS |

The two reply fixes carried over from M26 were also checked with the real model (`evidence/m26f/d/qualification.json`, 3/3).

M26-D totals: 32 of 32 offers, 45 of 128 generation starts, 65,157 of 192,000 tokens. The ceiling for offers is now used up.

## Two old tests that are skipped
Both are in `tests/test_independent_m10_original.py`, kept unchanged as history and deselected by name in `scripts/ci.sh`.

| Test | Why it fails | Classification |
|---|---|---|
| `test_expired_index_marker_does_not_delete_newer_point` | looks the entry up under a key format replaced in M10-R | obsolete test |
| `test_sigstop_indexer_beyond_marker_expiry` | adds an undated event (now rejected) and expects an expired lease to certify deletion (the design is now stricter) | obsolete test |

Replacements asserting the same properties under current behaviour: `tests/test_m23_m10_replacements.py`.

## Known limitation
If a writer to the search index dies after sending a write but before confirming it, deletion for that learner is never reported complete. The vector is found and removed, but the system will not claim it. This errs on the safe side and needs an operator to resolve.

## Not tested, not claimed
Host or disk failure, network partition, database failover, backups. No claim of exactly-once model inference, physical erasure, or production readiness. The model is billed again when a crashed call is repeated.

## Reproduce
```
scripts/m25/native_infra.sh up && eval "$(scripts/m25/native_infra.sh env)"
PYTHONPATH=src:.deps-m24 python -m pytest -q tests/test_m26f_reliability.py tests/test_m23_concurrency.py tests/test_m23_durable.py tests/test_m26_stale_learner_state.py tests/test_m26f_multicourse_app.py tests/test_m23_m10_replacements.py
PYTHONPATH=src:.deps-m24 python scripts/m26/d_check_recovery.py --rehearse      # no model
scripts/m25/native_infra.sh down
```
