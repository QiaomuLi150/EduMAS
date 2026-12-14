# M28 final assurance

Independent read-only check of the sealed candidate. Run no model calls and change no project files.
Project: `<repo>`, tag `candidate-edumas3-m28`. All paths below are relative to it.
Save your result to `<review-folder>/atg_m28_eval/M28_FINAL_ASSURANCE.md`.

Please check, in this order:
1. **Identity.** `reports/EDUMAS3_M28/SEAL_MANIFEST.json` matches the tag (code commit, `src` tree, file hashes).
2. **What changed at the defaults.** `git diff candidate-edumas3-m27 candidate-edumas3-m28 -- src demo configs data`. The intended change is `EDUMAS_PEDAGOGY` defaulting to `p3` (and `EDUMAS_QUESTION_FIRST` following it unless set). Is anything else different in the learner-facing path? Is `EDUMAS_PEDAGOGY=m26` really the previous behaviour?
3. **Decisions follow the preregistered rules.** `PROTOCOL_M28P.md` against `evidence/m28/p/analysis.json`, and `PROTOCOL_M28I.md` against `evidence/m28/i/analysis.json`. Recompute the eight adoption gates from `evidence/m28/i/judgments.json` and `blind_key.json` with `scripts/m28/analyze_i.py` (rows: `evidence/m28/i/rows_redacted.jsonl` has no reply text, so the deterministic columns and routing come from it; the blind columns from your own judgments). Were any case, threshold or code changed after the run began?
4. **Claims.** Does `M28_FINAL_OWNER_REPORT.md`, `CLAIM_EVIDENCE_MATRIX.md`, `FINAL_EDUCATIONAL_EVALUATION.md`, `FINAL_APPLICATION_QUALIFICATION.md`, `FINAL_RELIABILITY_QUALIFICATION.md`, `FINAL_SYSTEM_DESIGN.md`, `FINAL_ENGINEERING_DECISION_REGISTER.md`, `PRODUCTION_CAPACITY_AND_SCALABILITY.md` or any of the three articles in `articles/` say more than the evidence supports? In particular: the comparison with the prompted tutor (B0), the explanation given for the style drop, and every number quoted in the register's D5, D7 and D10.
5. **Reliability.** The reliability test modules now run at both `m26` and `p3` (see `tests/conftest.py`). Does that cover stale publication, duplicates, erasure and course isolation at the new default? Is anything left uncovered?
6. **Release safety.** Run `python scripts/m28/release_export.py <new empty path outside the project>` and inspect the output for benchmark text, secrets, personal details, the held-out message text, or restricted material.

Report: PASS / PASS WITH CORRECTIONS / FAIL, with required corrections listed separately from optional ones. The reports are in `reports/EDUMAS3_M28/`.
