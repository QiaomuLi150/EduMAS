# M27 Final Assurance Report

**Verdict: PASS**  
**Reviewer:** Independent coding agent (read-only assurance; no model calls, no project file modifications)  
**Target:** `<repo>`, tag `candidate-edumas3-m27` (commit `4e9cd13b214e6c98b05e55c2e927f1d0edd3ac21`, annotated tag object `1efe9078a6a634d9b6fbb7694000f92658f09137`).

---

## 1. Identity — PASS
- `reports/EDUMAS3_M27/SEAL_MANIFEST.json` records `code_commit: 013532a2559acd66e08b070cc24b8027e7b542be` and `src_tree: cee89fe5ea5802efed9a157192b58a68631e3207`.
- Verified `git rev-parse candidate-edumas3-m27:src` and `013532a2559acd66e08b070cc24b8027e7b542be:src` both equal `cee89fe5ea5802efed9a157192b58a68631e3207`.
- Verified all `9/9` `files_sha256` entries in `SEAL_MANIFEST.json` on disk (`0` mismatches).

## 2. Defaults Are M26 Behaviour — PASS
- Ran `PYTHONPATH=src:.deps-m24 .venv/bin/python -m pytest -q tests/test_m27_assurance.py -k "defaults"`: **`1 passed`** (`43 deselected`).
- Inspected `git diff candidate-edumas3-m26.1 candidate-edumas3-m27 -- src demo configs data` (`21` files): all M27 mechanisms (`EDUMAS_ACADEMIC=k0`, `EDUMAS_ASSURANCE=off`, `EDUMAS_QUESTION_FIRST=off`, `EDUMAS_COURSES_REGISTRY` default) are off/inert by default in `service.py`, `baselines.py`, and `settings.py`; `demo/tutor/` only adds optional provenance/check-result display when present.

## 3. Decisions Follow Preregistered Rules — PASS
- **Experiment A (`PROTOCOL_M27K.md`, `evidence/m27/k/analysis.json`):** `A1` passed (`k1=54 >= k0=54`, `evidence_recall >= 0.60`, median latency `+0.17 s <= 3.0 s`), `A2` failed `correct_not_lower` (`k2=53 < k1=54`) → **`selected: "k1"`**.
- **Experiment B (`PROTOCOL_M27V.md`, `evidence/m27/v/analysis_final.json`):** `V1`, `V2`, and `V3` all failed `G1_three_fewer_escaped_errors` (`V0g=2`, `V1=V2=V3=1`, reduction `1 < 3`) → **`"none passes: verification stays off by default"`**.
- **Experiment C (`PROTOCOL_M27I.md`, `evidence/m27/i/analysis_final.json`):** Recomputed `I1`–`I5` directly from `analysis_final.json`:
  - `I1_subject`: `32 >= 33` (`False`)
  - `I2_pedagogy`: `7 >= 8` (`False`)
  - `I3_critical`: `17 <= 13` (`False`)
  - `I4_giveaways`: `14 <= 13` (`False`)
  - `I5_latency`: `11.37 <= 17.93` (`True`)
  - Result: **`KEEP M26 DEFAULTS`** (`k1`, `assure`, and `QUESTION_FIRST` remain off by default). Against `B1`: `subject 32 vs 28 (+4)`, `pedagogy 7 vs 6 (+1)` → **`no demonstrated difference`**.

## 4. Claims — PASS
- `M27_OWNER_REPORT.md`, `CLAIM_EVIDENCE_MATRIX.md`, and all four `dossiers/` files (`A_ECONOMICS_OF_PERSONALIZATION.md`, `B_WHEN_SHOULD_AN_AI_TUTOR_TRUST_ITS_OWN_ANSWER.md`, `C_DURABLE_PERSONALIZATION.md`, `D_FROM_KNOWLEDGE_TO_INSTRUCTION.md`) stay strictly within measured evidence, report every negative/inconclusive result, retract M26's personalization superiority claim (`24/29 vs 16/29` not reproduced on new cases), and disclose single-model, synthetic-student, coding-agent-reviewer, and no-human-study limits.

## 5. Release Safety — PASS
- Ran `python3 scripts/m27/release_export.py` to an external temp directory (`/tmp/atg_m27_release_check`, removed after inspection): exported `642` files (`5,558,110` bytes), automatically dropped `scripts/m25/g_grader_cases.py` (`mathdial_mrbench:11`), and found `0` benchmark/textbook/secret leaks.
- The `3` `machine_path` scanner hits (`scripts/m25/preserve_m24.py:9`, `scripts/m27/release_scan.py:35`, `scripts/m27/release_export.py:17`) are path-matching regex patterns in the sanitizer/scanner scripts themselves, not actual machine paths.

---

## Corrections
- **Required Corrections:** None.
- **Optional / Owner Actions Before Public Distribution:** Add an owner-selected `LICENSE` file to the exported release copy (`release_export.py` notes `NOT CHOSEN: the owner must add one before any publication`).
