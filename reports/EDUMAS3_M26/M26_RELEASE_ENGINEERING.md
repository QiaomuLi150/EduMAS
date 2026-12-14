# M26 release engineering (2026-12-10)

## Added
- Streamlit app talks to the FastAPI server over HTTP (`EDUMAS_API_URL`); it can also still run in-process. Adds answer correction, preference editing and readable error messages.
- `/healthz` and `/readyz` on the demo server. Readiness lists models; it sends no generation request.
- Pinned dependencies (`requirements/`), release settings (`configs/release.env`), `deploy/Dockerfile`, `deploy/compose.yml`.
- `scripts/ci.sh` and `.github/workflows/ci.yml`. The two obsolete tests are deselected by name.

## Verified (scripted stand-in model; no real model requests)
| Check | Result |
|---|---|
| Compose stack, API and real browser (`scripts/m26/stack_smoke.py`) | 10/10 |
| Fresh clone, new virtualenv, SQLite | 1,610 passed, 70 skipped, 1 failed (unregistered `EDUMAS_API_URL`, since fixed) |
| Working tree after the fix, with PostgreSQL | 1,679 passed, 12 skipped |

## Not done or not verified
- The CI workflow has never run on GitHub (the repository has no remote).
- No licence file: choosing one is the owner's decision. EdNet is CC BY-NC (non-commercial); see the M25 handoff for other dataset terms.
- No real authentication; sessions do not survive a server restart.
- FastAPI `on_event` deprecation not addressed.

## Real-model checks (owner budget: at most 150 requests; 116 used)
Model `Qwen/Qwen3.8-27B-INT4`, every request through `scripts/m26/capped_proxy.py`. Evidence: `evidence/m26/live150/`.

| Check | Result |
|---|---|
| Crash recovery: worker killed at 5 stages plus 1 uncrashed control | 6/6: one reply, session advanced once, no committed step recomputed |
| Extraction after the rule fix, 67 test messages never sent to a model (41 requests) | passed pre-set rules. Rules only: 6/21 answers captured, 2 false. Hybrid: 13/21, 1 false (from the rules); 0 false on 21 controls |
| App in containers, scripted-learner session, then browser check | found 3 defects (below), fixed; browser check 10/10 |

Defects found by reading the replies, all in deterministic code, each now with a regression test:
1. The demo server sent no learning objective, so a session with no current exercise could only ask "which problem?". The app now has a topic selector (default: free-body diagrams).
2. "I prefer maths over analogies" was stored as preferring analogies.
3. "give me a question", the phrase the app suggests, was not recognised as asking for an exercise.

The fix for 3 was made after the full session; it was confirmed live by two short sessions in which a typed and a spoken-style answer were each recorded as correct.

Observed, not fixed: after a correct answer the reply moves to the next exercise without telling the learner they were right.

After all fixes: 1,687 passed, 12 skipped with PostgreSQL.
