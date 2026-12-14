# M27 handoff: release assurance only

The architecture is frozen. M27 checks and packages it; it adds no features. Change code only for a critical defect (data loss, cross-learner access, publication of stale or deleted data).

## Candidate
Tag `candidate-edumas3-m26.1` on branch `edumas3-m26`. It is `candidate-edumas3-m26` (identity in `SEAL_MANIFEST.json`, independently assured: `ATG_M26F_FINAL_ASSURANCE.md`) with benchmark files untracked, three test files made to skip cleanly without them, and documents updated; no product code change.

**Do not push this repository: its history contains benchmark files.** Publish from `git archive candidate-edumas3-m26.1` into a new repository.

## Start it
```
docker compose -f deploy/compose.yml --profile stub up --build          # stand-in model
EDUMAS_LLM_BASE_URL=... EDUMAS_LLM_MODEL=... docker compose -f deploy/compose.yml up --build
```
App on http://127.0.0.1:8501, API on :8765. Without containers: the run commands are at the top of `demo/tutor/server.py` and `demo/tutor/streamlit_app.py`.

## Release checks to run
| # | Check | Command | Expected |
|---|---|---|---|
| 1 | Tests with PostgreSQL | `scripts/m25/native_infra.sh up && eval "$(scripts/m25/native_infra.sh env)" && PYTHON=.venv/bin/python PYTHONPATH=.deps-m24:.deps-streamlit scripts/ci.sh` | the counts in `SEAL_MANIFEST.json` |
| 2 | Clean install from `requirements/` in a fresh clone | | same, apart from skips for absent services. Tests in a fresh clone (existing virtualenv): 1,763 passed, 104 skipped on 2026-12-11. A new virtualenv was last built before multi-course: **repeat** |
| 3 | Container stack build and smoke | `scripts/m26/stack_smoke.py` | 10/10. Last done before multi-course: **repeat** |
| 4 | Browser end to end | `scripts/m26/browser_e2e.py` | 19/19 |
| 5 | Browser against the real model | needs a new, owner-approved request limit | not yet done on this candidate |
| 6 | Figures regenerate from evidence | `scripts/m26/figures.py` | no diff |

## Open items
| Item | Owner of the decision |
|---|---|
| Licence file | project owner |
| GitHub remote and CI run | project owner |
| Publication of the three write-ups | project owner |
| Educator review of calculus content | needs a human |
| Real authentication before any multi-user use | required before exposure beyond one machine |

## Known limitations to ship with the release notes
Help replies can solve most of an exercise; some phrasings are not recognised; mastery labels do not predict performance well; numeric answers only; no load test with a real model; fault testing covers processes, not hosts or networks; no human has evaluated it.

## Do not
Delete single-use result files, re-run the frozen comparisons to improve a number, or describe any result as a learning gain.
