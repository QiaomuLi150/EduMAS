# M28-F final assurance

Independent read-only check of the M28-F final candidate. Run no model calls and change no project files.
Project: `<repo>`, tag `candidate-edumas3-m28f` (branch `edumas3-m28-f`; the tags `candidate-edumas3-m28` and `candidate-edumas3-m28.1` are untouched). Paths are relative to the project.
Save your result to `<review-folder>/atg_m28_eval/M28F_FINAL_ASSURANCE.md`.

Please check, in this order:
1. **Identity.** `reports/EDUMAS3_M28/SEAL_MANIFEST_M28F.json` against the tag: code commit, `src` tree, every sha256 entry; the tested commit `58f8037` and the code commit differ only in reports and evidence; `python scripts/m28/verify_seals.py`.
2. **What changed.** `git diff candidate-edumas3-m28.1 candidate-edumas3-m28f -- src demo configs data`. Intended: `EDUMAS_PEDAGOGY` defaults to `p9`; the `p9` level (a no-act remark with an open exercise read as a hint request; the direct-explanation route told not to set up the computation and checked, with the expert explanation as fallback), all gated by `at_least("p9")`. Do `m26`, `p3` and `p6` still behave as in M28.1? Is anything else different in the learner-facing path?
3. **FD and FQ follow the frozen protocol.** `PROTOCOL_M28F.md` was committed before any live run (`a6c7aed`); the gates in `scripts/m28/analyze_q.py` match it; recompute `evidence/m28/q/analysis.json` from `rows.jsonl`, `judgments.json` (your `Q_JUDGMENTS.json`) and `blind_key.json`. Was `HELDOUT_M28Q.json` (sha256 `b5da1e55...747ec`) used unchanged and unread by development? Q2 was not assessable: is the adoption label honest and visible?
4. **Claims.** Do `FINAL_DEFECT_QUALIFICATION_RESULTS.md`, `EXACT_CANDIDATE_APPLICATION_AND_RECOVERY.md`, `M28F_FINAL_OWNER_REPORT.md`, `CLAIM_EVIDENCE_MATRIX.md`, `FINAL_RELEASE_HANDOFF.md` and the three articles overstate anything? Are the weaknesses visible (full solutions 2/6, concept 3 to 4/8, one remaining disclosure, the failed browser check, the flaky SIGKILL test)?
5. **Reliability evidence.** `evidence/m28/f/` (native 2,363 passed 1 failed; clean-room 2,240 passed; container pass) and `evidence/m28/fr/` (recovery 4/4; browser 24/25). Re-run anything you can; say which results you reproduced and which are developer-reported only.
6. **Release safety.** `python scripts/m28/release_export.py <new empty path outside the project> --rev candidate-edumas3-m28f` from a detached worktree with the local benchmark data linked; then look for benchmark text, secrets, personal details and your `HELDOUT_*.json` wording (7 files). No licence is chosen; there must be no history.

Report: PASS / PASS WITH CORRECTIONS / FAIL, with required corrections separate from optional ones.
