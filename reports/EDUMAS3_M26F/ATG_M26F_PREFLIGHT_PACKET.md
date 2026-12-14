# ATG preflight: EduMAS M26-F (campaigns P and I)

You are an independent reviewer. Please look for validity defects BEFORE live execution. Do not run any model; do not modify files. Repository: <repo>, branch edumas3-m26, at the commit that contains this file.

## Read
1. reports/EDUMAS3_M26F/PROTOCOL_M26P.md (arms, workload, metrics, decision rule, resources)
2. src/edumas/bench/m26p.py (cohort generator, instructions, grader)
3. scripts/m26/m26p_run.py (operator, ceilings, how each arm's prompt is built)
4. results/m26f/p/rehearse/rows.jsonl (dev rehearsal: replies, grades, extraction traces)
5. Multi-course invariants: tests/test_m26f_courses.py, tests/test_m26f_multicourse_app.py, src/edumas/edu/{curriculum,profile,learner_state}.py (search "for_course")
6. Extraction grounding: src/edumas/edu/profile_extract.py, tests/test_m26f_profile_extract.py

## Questions (answer each PASS / FAIL with evidence)
Q1. Is F0 a competitive baseline, or is it handicapped anywhere (instructions, information, budget, context)?
Q2. Do F1/F2/F0 differ only in what the protocol says they differ in?
Q3. Is the grader fair across arms? Please read at least 10 rehearsal replies and report any grade you would overturn.
Q4. Does the workload let style cases dominate claims about cognitive personalization?
Q5. Is the decision rule unambiguous and fixed before the results?
Q6. Any path by which one course's or one learner's information reaches another's prompt?
Q7. Review the M26-I selection rule below.

## M26-I (integrated evaluation; runs after P; candidate not yet known)
Arms: B0 strong pedagogically prompted tutor with the same tools and curriculum, no personalization; B1 AI-profile tutor, history filtered to the course; E the configuration selected by P's decision rule, through the actual backend.
Up to 60 fresh matched contexts, 180 scored replies. Strata: college science and mathematics reasoning (public benchmark problems where licences permit, scored against their references), multi-step questions, misconception remediation, prerequisite-sensitive instruction, hints, independent assessment, cross-course and temporal context, and requests needing no personalization. Classes (authentic / external benchmark / controlled / synthetic) are reported separately and never pooled.
Candidate-selection rule (fixed now): E is whatever PROTOCOL_M26P's decision rule outputs. No change to E between P and I except defect fixes, which are listed and re-tested.
The context set and its grader will be committed before I runs; a short follow-up check of them is welcome if quota allows.

## Known limitations (no need to report these)
Synthetic histories; developer-authored calculus module (answers checked symbolically, not educator-reviewed); one model; marker-based style grading; no human review.

## Output
A short verdict per question, then blockers (must fix before running) versus notes.
