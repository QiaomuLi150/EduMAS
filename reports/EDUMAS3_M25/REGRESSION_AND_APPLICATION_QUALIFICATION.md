# M25 regression and application qualification

Code commit `feed7c7` (later commits add documents only). Python environment: project virtualenv plus `.deps-m24/`; `EDUMAS_SOURCE_REVISION` set (two sealed tests require it).

## Test suite
| Backend | Passed | Failed | Skipped |
|---|---|---|---|
| SQLite | 1,591 | 2 | 57 |
| Native PostgreSQL 16 (dedicated container) | 1,643 | 2 | 12 |

The two failures are the same on both: `tests/test_independent_m10_original.py::test_expired_index_marker_does_not_delete_newer_point` and `::test_sigstop_indexer_beyond_marker_expiry`. Both also fail at the M24 tag `candidate-edumas3-m24-final`: they assert M10-era index-marker behaviour that was deliberately changed later.

Found and fixed during M25: the settings-registry drift test caught two unregistered harness variables, and a wrong variable name in the new browser-smoke script.

## Application
Real headless Chromium against the FastAPI demo with a throwaway database; no chat turn sent, so no model call. **10/10** (`evidence/m25/app/browser_smoke.json`): page loads with no console errors; session starts; profile panel updates; profile readable with a token; forged and missing tokens get 401; unknown synthetic profile gets 422; preference correction accepted; invalid preference gets 422.

## Native reliability
See `NATIVE_RELIABILITY_REPORT.md`.

## Not qualified
A chat turn with a live model through the application; the Streamlit front end; clean-room install; containers; CI; load.
