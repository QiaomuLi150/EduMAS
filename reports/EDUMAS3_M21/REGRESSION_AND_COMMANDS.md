# Regression evidence and commands (M21)
`candidate-edumas3-m421` @ 9654fa7: in-tree parallel run 1,328 passed, 0 failed, 57 skipped. `candidate-edumas3-m4211` @ 6fb3ac1: 1,328 passed, 1 failed (`test_m14c_process.py::test_sigkill_midrequest...`, the known load-sensitive test; passes alone with `EDUMAS_SOURCE_REVISION=<sha>`). New tests: `test_m421_bounded_loops` (12: reserve, loop termination, clarify repair, factorial, final step, teaching path, A6 decomposition/isolation/fallback), `test_m421_w1` (3), additions to `test_m420_*`; legacy cap/tool tests keep their expectations (termination threshold tuned to the sealed behaviour).
```
scripts/parallel_tests.sh HEAD OUT 12
PYTHONPATH=src .venv/bin/python reports/EDUMAS3_M21/w1/prepare_w1.py --seed final --candidate <sha> --tag <tag> --final-freeze
PYTHONPATH=src .venv/bin/python reports/EDUMAS3_M21/d2/prepare_d2.py --seed final --suite w1 --candidate <sha> --tag <tag> --final-freeze --arms A5,A6 --cases W1-06,W1-11 --stage D2
# rehearsal: clean detached checkout of <sha>; cd packet dir; python -B run_w1.py|run_d2.py --root <checkout> --out OUT --dotenv <checkout>/.env
# live: add --live --authorization AUTH.json with EDUMAS_W1_APPROVED|EDUMAS_D2_APPROVED=<packet sha>
```
Rollback: `EDUMAS_M421=0` (loops, reserve, clarify repair, calc syntax, final step, teaching path, A6 characterisation) and `EDUMAS_M420=0`; ingestion needs `EDUMAS_EXPERIMENTAL_INGEST=1`. Prior tags (m417, m420, m4201) intact.

## C1 candidate
`candidate-edumas3-m4212` @ 126a6c8: in-tree parallel run 1,334 passed, 1 failed (the known load-sensitive SIGKILL test; passes alone). New tests: `test_m421_ma` (5), `test_m421_ingest_batch` (2); `test_m420_history_ingest` reduced to the raw-point deletion test. C1 commands: `prepare_c1.py --seed final --candidate <sha> --tag <tag> --final-freeze`; rehearsal `run_c1.py --root <checkout> --out OUT --dotenv <checkout>/.env`; gate `audit_long_history.py OUT <packet dir>`; live with `EDUMAS_C1_APPROVED=<packet sha>`; grade `c1_grade.py OUT <packet dir> --json`.

## ABL1 candidate
`candidate-edumas3-m4213` @ 6fa00bb: 1,336 passed, 0 failed, 57 skipped. ABL1: `prepare_abl1.py`, `run_abl1.py`, rows in `evidence/ABL1/abl1_rows.json`.

## Post-run audit (no model calls)
`python3 reports/EDUMAS3_M21/clarify_repair_audit.py <C1 run dir> reports/EDUMAS3_M21/c1/C1_REFERENCES.json <run dir>/m2_grades.json C1 --out <file>` (and the same for ABL1 with `abl1/ABL1_REFERENCES.json` and `abl1_rows.json`). Output archived as `evidence/CLARIFY_REPAIR_LIVE.json`. The run directories themselves are per-session scratch; the archived output records their sha256.

## M21.1 follow-up (no live inference)
`candidate-edumas3-m4214` @ 2208db6: in-tree parallel run: 1,343 passed, 57 skipped, 1 failed: only the known load-sensitive `test_m14c_process.py::test_sigkill_midrequest...` when run from a `/tmp` shard; it passes alone from the repository filesystem with `EDUMAS_SOURCE_REVISION=<sha>`. New tests: `test_m421_ma` (+4: union fitted, sealed 801-vs-600 reproducer closed, receipt counts the standing block, typed-only fallback; all four fail on m4213), `test_m421_bounded_loops` (+4: unit floor, floor off, characterisation event order, rollback of clarify repair and workload routing). Reproduce a sealed A6 campaign with `EDUMAS_WORKLOAD_MIN_UNIT_CHARS=0`.

`candidate-edumas3-m4215` @ de55163 (receipt role key): in-tree parallel run 1,345 passed, 0 failed, 57 skipped (the SIGKILL test also passed in the parallel run). New test: `test_m12_memory_budget_receipt.py::test_single_agent_receipt_names_the_real_recipient_role` (fails on m4214, passes on m4215). Codex verified m4214 (PASS for the 801-vs-600 union and the C1-06 receipt; no live evidence added).
