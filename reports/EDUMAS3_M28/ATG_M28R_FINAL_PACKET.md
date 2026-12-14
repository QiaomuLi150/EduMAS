# M28-R final assurance

Independent read-only check of the M28-R release, as an external engineer would see it. Run no model calls and change no project files. Do not repeat the historical evaluation.
Release revision and files: `RELEASE_MANIFEST.json` of the sanitized export `<home>/My___Proj/EduMAS_M28R_release_export`; development branch `edumas3-m28-r` in `<home>/My___Proj/EduMAS_m28r_wt` (tested revision `20b2f76`). The M28-F tag `candidate-edumas3-m28f` is untouched.
Save your result to `<review-folder>/atg_m28_eval/M28R_FINAL_ASSURANCE.md`.

Please check, in this order:
1. **Identity.** `python scripts/m28/verify_seals.py` (three seals intact); `git diff candidate-edumas3-m28f 20b2f76 -- src` is empty (application source unchanged, tree `d79b8b9444d4c5329811da94b9f5d4076faab145`); the export's `RELEASE_MANIFEST.json` names the release revision and its checksums match the files.
2. **SIGKILL disposition.** Read `evidence/m28/m28r_reliability/sigkill_diagnosis.md` and `reports/EDUMAS3_M28/RELIABILITY_CLOSURE_REPORT.md`. Is the cause (a 1 s lease racing the scheduler in the test) supported by the tallies? Does the changed test still really kill a process mid-request and still assert recovery, charging and receipts? Was anything weakened? Re-run `tests/test_m14c_process.py` several times if you can.
3. **Browser expectation.** `tests/test_m28r_assistance_records.py` (four combinations) and the one-line change in `scripts/m28/browser_final.py`; the original 24 of 25 in `evidence/m28/fr/` must be unchanged and not described as 25 of 25 anywhere.
4. **Test results.** `evidence/m28/m28r_reliability/` (native 2,368 passed 0 failed; clean-room 2,244 passed 0 failed; container pass). Which did you reproduce, which are developer-reported only? Note: a second clean-room run used a fresh virtual environment from `dev.lock` (2,239 passed).
5. **The export as an external engineer.** In a fresh directory: install per `docs/INSTALL.md`, start the stand-in demo per `docs/DEMO.md`, run `python scripts/m28/reproduce_analyses.py`, `verify_excerpts.py`, `figures.py --check`. Do the README, install and demo steps work as written? Any machine paths, credentials, benchmark text, reviewer wording (7 `HELDOUT_*.json` files), databases or history? The native CI log was redacted (`evidence/m28/f/ci_native_58f8037.redacted.txt`): agree that the scanner hit was a false positive?
6. **Documentation and claims.** `docs/ENGINEERING_EVIDENCE.md` (attribution of `p3`, `p6`, `p9` results; reproduction classes), `docs/REPRODUCING.md` (the verified-commands table), the capacity document, `docs/LICENSE_DECISION.md`, the three articles and `articles/ARTICLE_EVIDENCE_INDEX.md`. Anything overstated? The `p9` label "defect not exercised live; the effect rests on the scripted reproducers" must be visible.
7. **Limitations stated and open items.** Hosted CI never run; licence and IP clearance pending; no human or educator evidence.

Report: PASS / PASS WITH CORRECTIONS / FAIL, with required corrections separate from optional ones.
