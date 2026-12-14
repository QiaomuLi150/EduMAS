# M27 final assurance

Independent read-only check of the sealed candidate. Run no model calls and change no project files.
Project: `<repo>`, tag `candidate-edumas3-m27`. All paths below are relative to it.
Save your result to `<review-folder>/atg_m27_eval/M27_FINAL_ASSURANCE.md`.

Please check, in this order:
1. **Identity.** `reports/EDUMAS3_M27/SEAL_MANIFEST.json` matches the tag (commit, `src` tree, file hashes).
2. **Defaults are M26 behaviour.** With no M27 switch set, is anything in the learner-facing path different from `candidate-edumas3-m26.1`? Look at `git diff candidate-edumas3-m26.1 candidate-edumas3-m27 -- src demo configs data`.
3. **Decisions follow the preregistered rules.** `PROTOCOL_M27{K,V,I}.md` against `evidence/m27/{k,v,i}/analysis*.json`. Recompute experiment C's gates from the judgments if you can.
4. **Claims.** Does `M27_OWNER_REPORT.md`, `CLAIM_EVIDENCE_MATRIX.md` or any file in `dossiers/` say more than the evidence supports?
5. **Release safety.** Run `python scripts/m27/release_export.py <new empty path outside the project>` and inspect the output for benchmark text, secrets, personal details or restricted material.

Report: PASS / PASS WITH CORRECTIONS / FAIL, with required corrections listed separately from optional ones. The reports are in `reports/EDUMAS3_M27/`.
