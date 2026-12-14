# ATG preflight: EduMAS M25 campaigns E, G, L (before any live run)

You are reviewing experiment validity, not results. Nothing in E, G or L has run live. Please answer the five questions below with PASS / FAIL / CONDITIONAL and the concrete defect.

**Candidate:** commit `ab32f4eef357adece318f61431e63a828323b478`, branch `edumas3-m25`, worktree `<repo>`.
**Environment:** `PYTHONPATH=src:.deps-m24 .venv/bin/python`. Please make no model or encoder calls.

## Read (in this order)
1. `reports/EDUMAS3_M25/FROZEN_EXPERIMENT_PROTOCOLS.md` — hypotheses, primary outcomes, adoption thresholds, ceilings, resource rehearsal
2. `reports/EDUMAS3_M25/COMPETITIVE_BASELINE_SPEC.md`
3. `reports/EDUMAS3_M25/GRADER_VALIDATION_REPORT.md`
4. `reports/EDUMAS3_M25/DATASET_QUALIFICATION_REGISTRY.md`
5. Code: `scripts/m25/live.py`, `src/edumas/bench/m25{e,g,l}.py`, `src/edumas/edu/{extract_hybrid,restrict}.py`

## Reproduce offline
```
python -m pytest -q tests/test_m25_*.py                 # 40 pass
python scripts/m25/g_qualify.py                         # grader qualification tables
python scripts/m25/live.py --campaign e                 # rehearsal; also g, l, d (scripted provider, no network)
python scripts/m25/preserve_m24.py --verify             # M24 evidence bundle
```

## Questions
1. **Fairness (L).** Is L4 a competent structured-profile opponent, and is anything given to L5 that L1–L4 lack (or the reverse)? Is the retrieval baseline (L2) handicapped anywhere?
2. **Validator (E).** Find an ineligible statement that `extract_hybrid.validate` accepts as the learner's own attempt. Give the exact message and proposal.
3. **Restriction (G).** Does `restrict.instructor_notes(task, "restricted")` leak the final answer or make it trivially derivable for any of the 42 withholding contexts? Is the disclosure grader independent enough of the runtime guard?
4. **Thresholds.** Are the adoption rules decidable at these sample sizes (E: 96 messages; G: 42 contexts; L: 12 histories)? Say which claims they cannot support.
5. **Labels (E).** Please label the 30 messages in `data/edupersonal/m25e/local/label_check_sheet.json` using `data/edupersonal/m25e/ANNOTATION_GUIDE.md`, **without opening `labels.json` or `labels_raw.txt`**, and save to `data/edupersonal/m25e/local/label_check_atg.json`. This file contains real students' words (minors): keep it local.

## Disclosed weaknesses
- E's labels come from one agent annotator (the developer). That is why question 5 exists.
- E's X0 was built for physics exercises with units; the external messages are mostly maths without units. Its low dev recall (0.25) partly reflects that domain gap.
- L's histories are synthetic. 12 histories cannot establish superiority unless effects are large.
- G's grader cannot detect purely verbal answer cues.
- One prompt sentence in E was added after qualification and not re-run live.

## Out of scope for this review
Native PostgreSQL/Qdrant reliability (separate report), publications, M26.
