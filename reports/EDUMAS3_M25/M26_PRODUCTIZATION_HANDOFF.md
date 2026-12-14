# M26 productization handoff

## Starting point
Branch `edumas3-m25` (see `SEAL_MANIFEST.json`). The application behaves as at the M24 candidate: M25 added experiment code, an opt-in recovery hook and an unused extractor, and changed no default.

## Do first (evidence-backed backend changes, in order)
1. **Remove the controller plan from the tutor prompt** (`bench` arm L5s ≥ L5). Smallest change, no new cost.
2. **Wire hybrid extraction** (`edu/extract_hybrid.py`) behind a flag at the `natural.extract` call in `service.py`. Required with it: run the validator over the deterministic results too; keep intents deterministic; count the extra model call in the turn budget; add the timeout/failure path (a failed extraction call must fall back to the deterministic result, never block the turn). Re-measure on `data/edupersonal/m25e` before enabling by default.
3. **Wire `Executor.learner_version`** from the profile store (latest observation/erasure generation) and add the stale-recovery case to the regression suite.
4. **Then decide the personalization default** with one comparison: typed state fed by X2, against the LLM profile (L4), on fresh histories. Do not choose before that.

## Interfaces the Streamlit Learning Studio can use today
FastAPI demo (`demo/tutor/server.py`); learner identity comes from a server-issued token, never from the request body.

| Need | Endpoint | Smoke-tested |
|---|---|---|
| Start a session (synthetic learner) | `POST /api/session/new` | yes |
| Tutor turn, with decision reasons and measured tokens/latency | `POST /api/turn` | not with a live model in M25 |
| Learner profile and progress | `GET /api/profile` | yes |
| Why a decision was made (structured, no model reasoning) | `GET /api/explain/{run_id}` | no |
| Correct a preference | `PUT /api/preference` | yes |
| Correct an attempt / delete an observation | `POST /api/correct/{obs_id}`, `DELETE /api/observation/{obs_id}` | no |

Gaps: no independent-assessment endpoint as such (attempts arrive as turns); sessions live in server memory, so a restart drops demo tokens; no health or readiness endpoint on the demo server.

## Release engineering still to do
Streamlit app against the FastAPI runtime; container image and compose file (reuse `scripts/m25/native_infra.sh` settings for PostgreSQL and Qdrant); CI running the SQLite suite plus the PostgreSQL suite; clean-room install from a fresh clone (**not yet attempted**: tests currently use a local virtualenv plus `.deps-m24/`, and need `EDUMAS_SOURCE_REVISION`); dependency lock; licence file and dataset notices; remove the two obsolete failing tests or mark them as superseded; replace FastAPI `on_event`.

## Publication
Three dossiers in `dossiers/` are evidence drafts, not posts. Before publishing: have a person check every claim against `CLAIM_EVIDENCE_MATRIX.md`; do not redistribute TutorMoments records (minors) or raw E replies; MRBench-derived text is CC BY-SA; MathDial CC BY 4.0; strip the internal review packets (`ATG_*.md`), which contain local filesystem paths. **Nothing has been published.**

## Open risks to carry
No human educator or learner has evaluated anything. No authentication beyond demo tokens: no public deployment and no real student data.
