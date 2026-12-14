# M26-F: verified starting point and minimal remaining work (2026-12-10)

Starting commit `0c8ec8a` on `edumas3-m26`. M25 tag `candidate-edumas3-m25` = `e0e541d`; closeout `104eb4f` present; M24 evidence bundle verifies (42 files, 0 problems).
Served model `Qwen/Qwen3.8-27B-INT4`; shared lock free at check time.

| Brief claim | Verified by |
|---|---|
| Hybrid extraction on by default | `edu/live_extract.enabled()`; `reports/EDUMAS3_M26/M26_BACKEND_FIXES.md` |
| Version-aware recovery in the app path | `edu/accept.learner_version`, `tests/test_m26_stale_learner_state.py` |
| Actual-model recovery 6/6 | `evidence/m26/live150/crash.json` |
| Streamlit, containers, health checks, pins, clean install | `reports/EDUMAS3_M26/M26_RELEASE_ENGINEERING.md` |
| EdNet negative result | `evidence/m26/ednet/results.json` |
| Two reply fixes not yet checked live | commit `0c8ec8a` |

## Remaining requirements
1. Multi-course: no course concept exists. Curriculum is mechanics only (9 concepts, 37 items). Add a course registry, a calculus module, course-scoped context, course preferences (`key@course`, global rows unchanged), persistent demo sessions.
2. Extraction of preferences and goals by the hybrid path (today rules only).
3. M26-P: F0 AI profile / F1 typed state + controller / F2 typed state + flexible policy.
4. M26-I: B0 / B1 / E.
5. Native scalability; reliability regressions for the new paths.
6. Streamlit course workflows; browser E2E.
7. Reports, dossiers, seal, M27 handoff.

## Live ceilings (hard; from the owner's brief; no transfers)
| Campaign | Offers | Generation starts | Generation tokens | Encoder requests | Encoder tokens | Ingested interactions |
|---|---|---|---|---|---|---|
| M26-D | 32 | 128 | 192,000 | 128 | 32,000 | 400 |
| M26-P | 288 (96 scored) | 768 | 1,152,000 | 8,000 | 2,400,000 | 8,000 |
| M26-I | 240 (180 scored) | 720 | 1,080,000 | 512 | 128,000 | 1,200 |
