# Final release handoff (M28-F, updated for the M28-R release stage)

> **v0.1.0 note:** this document is the research-stage handoff and says no licence was chosen. The public repository is licensed under Apache-2.0 (`LICENSE`); see `docs/LICENSE_DECISION.md`.

**M28-R update.** The application source is unchanged and identical to `candidate-edumas3-m28f` (tree `d79b8b9444d4c5329811da94b9f5d4076faab145`); the release revision adds a deterministic process-death test, a corrected browser-script expectation with an offline regression, a README and documentation set (`docs/ENGINEERING_EVIDENCE.md`, `INSTALL.md`, `DEMO.md`, `LICENSE_DECISION.md`), hardened hosted-CI configuration and the three articles in their final form. Reliability closure: `RELIABILITY_CLOSURE_REPORT.md`; owner summary: `M28R_FINAL_OWNER_REPORT.md`. Release revision and file hashes: `RELEASE_MANIFEST.json` of the export.

What this is: the EduMAS tutor prototype, its tests, its evaluations and their evidence, as one engineering artifact. The final candidate is the tag `candidate-edumas3-m28f` (identity, commits and file hashes in `SEAL_MANIFEST_M28F.json`), built from the sealed M28.1 candidate (`candidate-edumas3-m28.1`). The two earlier seals, `candidate-edumas3-m28` and `candidate-edumas3-m28.1`, are untouched (`python scripts/m28/verify_seals.py`).

**Behaviour at default settings: `EDUMAS_PEDAGOGY=p9`.** Adopted by the rule fixed before the live run: every assessable gate held on a fresh cohort, but the improvement gate could not be assessed (the defect showed in 1 of 16 help messages), so it is labelled "defect not exercised live; the effect rests on the scripted reproducers". `EDUMAS_PEDAGOGY=p6` restores the sealed M28.1 behaviour.

## Status in one table
| | |
|---|---|
| Final default | `p9` |
| Defect found by round O (a statement of difficulty about an open exercise reached a route with no safeguards) | corrected in scripted tests and on 4 development contexts; fresh cohort: not worse on 8 gates, improvement not assessable (`FINAL_DEFECT_QUALIFICATION_RESULTS.md`) |
| Exact-candidate real-browser run | 24 of 25 checks; the failed check had a wrong expectation (`EXACT_CANDIDATE_APPLICATION_AND_RECOVERY.md`) |
| Exact-candidate recovery with the real model | 4 of 4 cases |
| Full test suite with PostgreSQL and Qdrant, on the M28-R tested revision `20b2f76` | **2,368 passed, 0 failed**, 26 skipped, 2 deselected, 5 expected failures (developer-run; independent re-run: not yet done). At M28-F: 2,363 passed, 1 failed (the flaky SIGKILL test, now fixed) |
| Clean-room copy of the sanitized export (no databases) | 2,244 passed, 0 failed, 125 skipped (existing environment); **2,239 passed, 0 failed, 130 skipped in a fresh virtual environment from `dev.lock`** |
| Container build, start, health and restart at `20b2f76` | pass (stand-in model; `p9` inside) |
| Hosted CI | **not run** (`.github/workflows/ci.yml` has never executed) |

## Make a publishable copy (never push this repository)
```bash
git worktree add --detach ../release_wt <approved revision>          # a detached worktree at the approved revision
cd ../release_wt
# the scanner refuses to run without local reference text: link data/raw and data/corpus from the development machine
python scripts/m28/release_export.py /path/to/new/directory --rev <approved revision>
```
The exporter copies an explicit allow-list of tracked files **without git history**, replaces machine paths, drops any file in which the scanner finds benchmark text, a secret, an e-mail address or a database, and writes `RELEASE_MANIFEST.json` (what it kept, hashes, what it dropped and why). Read the manifest. **Never push the development repository**: its history holds benchmark files and a committed virtual environment. **No licence is chosen** and none may be added before the owner decides and IP clearance is done (`docs/LICENSE_INVENTORY.md`, `reports/EDUMAS3_M27/THIRD_PARTY_NOTICES.md`).

## Clean-room check of an export
```bash
cp -r /path/to/export /path/to/work && cd /path/to/work && git init -q && git add -A && git commit -q -m copy
python3.12 -m venv .venv && .venv/bin/pip install -r requirements/dev.lock      # tests; the app needs requirements/app.txt in a separate environment (pandas pins differ)
PYTHON=.venv/bin/python bash scripts/ci.sh -rs            # tests that need absent services or withheld data skip, with their reason
python scripts/m28/reproduce_analyses.py ; python scripts/m28/verify_excerpts.py ; python scripts/m28/figures.py --check
bash scripts/m28/container_qualify.sh                     # needs Docker
```

## Switches
| Setting | Effect |
|---|---|
| `EDUMAS_PEDAGOGY` | `p9` is the default. `p6` is sealed M28.1; `p3` sealed M28; `m26` the M26/M27 behaviour; `p1` to `p5` intermediate levels; `p7`/`p8` exist only on the experimental branch (not in this release) |
| `EDUMAS_ACADEMIC=k1` | textbook passages with sources (off) |
| `EDUMAS_ASSURANCE=det` | reply checks without extra model calls (off) |
| `EDUMAS_COURSES_REGISTRY=data/courses_experimental.json` | adds the draft linear-algebra module (off) |

## Not verified
Hosted CI; concurrent real-model load on a quiet host; any multi-host, failover or network-partition behaviour; real authentication; any real-student outcome; educator review of the course content.

## Production prerequisites (the system is a local prototype)
Real authentication and per-learner authorization (browser learner ids are not authentication); server-side exposure accounting (client-reported exposure cannot be trusted); an educator review of the exercises, hints and keys; a model-serving plan with measured capacity (`PRODUCTION_CAPACITY_AND_SCALABILITY.md`; no claim is made for 1,000, 10,000 or 100,000 learners); backups and restore for PostgreSQL and the vector store; monitoring of the unfinished-deletion state; a data-protection review before any real student data.

## Open decisions (owner)
Licence and IP clearance; remote and publication of the sanitized copy and the articles; educator review; real authentication; whether to take on the weaknesses that remain (following the learner's stated style; statements of difficulty answered with a pleasantry); a study with real students before any learning claim.

## Do not
Expose the server beyond one machine. Delete single-use result files. Re-run frozen comparisons to improve a number. Describe any result as a learning gain. Treat browser-supplied learner ids as authentication. Publish before the owner decides.

## Known issues
- *Resolved in M28-R:* `test_sigkill_midrequest_then_second_process_recovers_and_reads_back` was flaky under load; now deterministic (60 of 60). The browser-script check expectation is corrected; the original 24 of 25 evidence is unchanged. One unexplained exit-code-1 of a diagnostic worker (once in about 70 runs).
- `p7`/`p8` (M28.2) were not imported.
