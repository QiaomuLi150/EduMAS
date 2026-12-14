# Final assurance of EduMAS M26 (for an independent reviewer)

Repository: this worktree, tag `candidate-edumas3-m26`. Read-only review. Do not run any model, do not open `results/`, do not touch containers other than ones you start with `scripts/m25/native_infra.sh`.

Start with `M26_FINAL_OWNER_REPORT.md` (this folder). Identity and file hashes: `SEAL_MANIFEST.json`.

## Please answer each with PASS, FAIL or CANNOT VERIFY, with evidence
1. **Identity.** Do the file hashes in the manifest match, and is the code at the tag the same as at `tested_code_commit` (compare `src demo scripts tests data deploy configs`)?
2. **Numbers.** Recompute from `evidence/m26f/` the figures in `INTEGRATED_EDUCATIONAL_EVALUATION.md` and `PERSONALIZATION_QUALIFICATION_RESULTS.md` (`scripts/m26/analyze_i_blind.py`, `analyze_p_blind.py`; the pre-set grades are in each `analysis.json`). Any mismatch?
3. **Ceilings.** Do the ledgers agree with `RESOURCE_RECONCILIATION.md`, with no campaign over its limit?
4. **Claims.** Does any statement in the owner report, `CLAIM_EVIDENCE_MATRIX.md` or the three files in `dossiers/` go beyond its evidence?
5. **Reliability.** Do the tests named in `FINAL_RELIABILITY_REPORT.md` exist and test what the table says? Run them if you can (commands at the end of that report; no model needed).
6. **App.** Does `scripts/m26/browser_e2e.py` pass for you (no model needed), and is the new session-resume code safe for a local single-user demo?
7. **Data protection.** Is any benchmark text or real student record committed?
8. **Anything critical** (data loss, one learner seeing another's data, publishing stale or deleted data)?

## Already known, no need to re-report
Help replies can solve most of an exercise; the automatic disclosure grader misses most such cases; the mastery labels predict real students poorly; no human evaluation; browser check used a stand-in model; no load test with a real model.
