# ATG preflight: EduMAS M26-I (integrated evaluation)

You are an independent reviewer. Please look for validity defects **before** the single live run. Do not run any model; do not modify files.
Repository: <repo>, branch edumas3-m26, at the commit that contains this file. A short answer is fine.

## Read
1. reports/EDUMAS3_M26F/PROTOCOL_M26I.md
2. src/edumas/bench/m26i.py (contexts and graders)
3. scripts/m26/m26i_run.py (how each system is run) and scripts/m26/analyze_i.py (criteria)
4. results/m26f/i/rehearse/ : `rows.<timestamp>.jsonl` is the first rehearsal (before the fixes), `rows.jsonl` the re-check after them
5. tests/test_m26f_i.py and tests/test_m26f_i_defects.py (grader qualification and the fixes)

## Questions (PASS / FAIL with evidence)
Q1. Are B0 and B1 competitive and fairly matched to E? Is anything given to one system that another should have too?
Q2. Read at least 10 replies with their grades. Would you overturn any? Is any context ambiguous or unanswerable?
Q3. Did the rehearsal fixes tune the product toward the test contexts?
Q4. Are criteria C1-C4 clear, fair and fixed before results?

Then list blockers (must fix before running) separately from notes.

## Known limits (no need to report)
Synthetic learners; developer-written calculus content; one model; text-marker style grading; indirect disclosure left to blind review; no human review.
