# Exact-candidate application, recovery and container (M28-F)

**Result: recovery with the real model 4 of 4; real-browser run 24 of 25 checks (one failed check, explained below, not repeated); container build, start, smoke test and restart PASS.** All runs are developer-run; none has been independently re-run yet.

## 1. What was tested
- **Revision.** FR ran at `4eaa483`; the container and the full test runs at `58f8037`. Their code paths (`src`, `tests`, `scripts`, `configs`, `deploy`, `requirements`, `data`, `.github`) are identical: `58f8037` only adds the FR evidence. The default level was `p9` (variable unset): the container reports `p9` from inside.
- **Configuration.** `configs/release.env`; SQLite state for the browser and recovery runs; model `Qwen/Qwen3.8-27B-INT4` on the shared local server, serial under the shared slot lock, no change to any shared endpoint.
- **Budget (FR ceilings, hard).** 15 of 24 offers, 24 of 96 generation starts, 50,461 of 144,000 token commitments (an estimate booked before each browser request), 0 of 128 encoder requests, 0 of 32,000 encoder tokens, 11 of 200 interactions. Zero external automated grading calls.

## 2. Recovery with the real model (`evidence/m28/fr/recovery.json`)
Pass rules fixed before the run; one run per case.

| Fault during generation | Result | Replies / delivered | Model calls |
|---|---|---|---|
| worker killed (`SIGKILL`) | second worker finished: **pass** | 1 / 1 | 2 |
| course preference corrected | replanned once, one reply: **pass** | 1 / 1 | 2 |
| learner deletes the interaction | nothing published: **pass** | 0 / 0 | 1 |
| worker frozen past its lease, successor finished, first woken | still one reply, the woken worker fenced: **pass** | 1 / 1 | 2 |

Same outcomes as the earlier runs at `m26` and `p3` (call counts differ between runs). 4 runs show the path works end to end at the final default; they are not a reliability rate. The harness uses SQLite; PostgreSQL durability is exercised by the test suite and the earlier native fault experiment, not by this run.

## 3. Real browser (`evidence/m28/fr/browser/`, `browser_live.log`)
The Streamlit application, the HTTP tutor server, the database and the real model, driven by a browser: calculus and mechanics, wrong answer, hint request, helped versus unaided answer, explanation, global and per-course style preference, course switching, depth preference, server restart with session resume, answer correction and record removal. 11 turns, median 11.8 s, maximum 21.5 s per turn on a shared host.

**24 of 25 checks passed. The failed check is `mechanics_wrong_answer_recorded`.** It expects the record `independent - incorrect`, but the script asks for a nudge on the same exercise one step earlier, so the product correctly records the wrong answer as **hinted**: the saved screenshot shows `I-F1 - hinted - incorrect - answered 0` and the tutor's reply begins "0 N isn't quite right". The expectation is wrong, not the product. The check is new in this script; the rehearsal with the scripted stand-in model passed it because there the nudge did not register as a shown hint. The failure is kept: the run is single use and a repeat would not fit the FR ceilings (9 offers left), and the script is left unchanged so that it remains the one that produced this evidence. Details: `evidence/m28/fr/README.md`.

## 4. Container (`evidence/m28/f/container_58f8037/`, scripted stand-in model, not inference evidence)
`scripts/m28/container_qualify.sh` at `58f8037`: three images built (PyPI downloads, as authorized), stack started in its own compose project on 127.0.0.1, smoke test over HTTP, api restarted, state checked after the restart, only this stack removed. **PASS**: api and UI healthy, run as the non-root `edumas` user, api image 345 MB, UI image 730 MB, `p9` inside the container.

## 5. What this does not show
Reliability rates, concurrent load, multi-host or failover behaviour, real authentication, real students. The container run uses a stand-in model.
