# Pre-checks before the final qualification (not the exact-candidate runs)

Two full test runs made before the final revision existed, kept because the second one found a real problem. **Neither counts as the qualification of the final candidate**; those runs are recorded in `FINAL_RELIABILITY_QUALIFICATION.md` (section M28-F) and are made on the revision that is sealed.

| File | Revision and place | Environment | Result |
|---|---|---|---|
| `ci_precheck_dfcbec2.txt` | `dfcbec2`, a detached release worktree | native PostgreSQL 16 and Qdrant; developer-run | 2,330 passed, 26 skipped, 2 deselected, 5 expected failures (the defect reproducer at `p6`), 0 failed; 29 min 40 s |
| `ci_cleanroom_rehearsal_eee6212.txt` | a history-free copy (`git init`) of the sanitized export of `eee6212` | no databases; developer-run | **4 failed**, 2,222 passed, 124 skipped, 2 deselected, 5 expected failures; 17 min 35 s |

What the rehearsal found: four tests of the final defect check (`tests/test_m28q.py::test_fd_*`) read the independent reviewer's round O file, which a sanitized copy does not have, so they failed instead of using the committed table of case labels. Fixed in `206d496`; the same file passes in the development tree and in the history-free copy. The same rehearsal showed that four analyses that the documentation said needed only the repository also read the reviewer's files; that was fixed in `3e9a85b` and the documentation corrected.

Skip reasons in the clean-room run (all legitimate for a copy without databases or withheld data): no PostgreSQL or Qdrant, no embedding server, benchmark files that are local only, the reviewer's message files, an isolated Streamlit install, tests that need the project's Git history.
