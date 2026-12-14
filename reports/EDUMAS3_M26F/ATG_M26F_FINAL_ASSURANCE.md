# Independent assurance of `candidate-edumas3-m26`: result

Reviewer: ATG, an independent coding agent (not a human). Reviewed 2026-12-10/11 at tag `candidate-edumas3-m26` (`2499da5`) against `ATG_M26F_FINAL_PACKET.md`. Summary of its report:

| # | Question | Verdict | Reviewer's evidence |
|---|---|---|---|
| 1 | Identity | PASS | 31/31 file hashes and 7/7 code tree hashes match |
| 2 | Numbers | PASS | both comparisons recomputed, no mismatch |
| 3 | Usage ceilings | PASS | ledgers match; none exceeded |
| 4 | Claims | PASS | stay within evidence; negative results disclosed |
| 5 | Reliability | PASS | 44 tests passed on native PostgreSQL and Qdrant; recovery rehearsal 4/4 |
| 6 | App | PASS | browser check 19/19; session resume acceptable for a local single-user demo |
| 7 | Data protection | **FAIL** | benchmark files tracked in git under `data/raw/scibench/` and `data/raw/mathdial/`. No student records committed |
| 8 | Critical defects | PASS | none observed |

## Response to question 7
Confirmed. The files entered git in commit `74ae172` (2026-11-26). The repository has no remote and has not been pushed, so nothing was distributed.

- **Fixed in the current version** (`4f613db`, tag `candidate-edumas3-m26.1`): the files are no longer tracked; local copies are unchanged. No product code changed; three test files now skip cleanly when their inputs are absent. A fresh copy without benchmark files, history or local settings: 1,763 passed, 104 skipped, 0 failed (2026-12-11). The reviewer has not re-checked this change.
- **Not fixed in history:** earlier commits, branches and tags still contain them. **Do not push this repository as it is.** To publish, export the current version into a new repository with no history (`git archive candidate-edumas3-m26.1`). Rewriting history instead would change every sealed commit id and was not done.
- To obtain the files in a fresh copy, see `data/raw/*/README.md`; tests that need them are skipped without them.
