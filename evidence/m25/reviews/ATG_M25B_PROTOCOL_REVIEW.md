# EduMAS M25-B — Independent Engineering Experiment Protocol Review

**Assessment Provenance**: Independent coding-agent preflight review (**NOT** educator or human learner evaluation). No application source (`src/`, `configs/`) was modified and no live inference was launched.
- **Exact Reviewed Revision**: Branch `edumas3-m25`, commit `9793191` (building on preflight freeze candidate `ab32f4e`, preflight packet `9a54ca8`, and native reliability `3180cde`). Snapshot extracted to [atg_m25b_eval/snapshot](<LOCAL>/EduMAS__Multiple-Agent-System/atg_m25b_eval/snapshot).
- **Verified Offline Tests**: `tests/test_m25_*.py` passed **`41 passed, 2 skipped`** (`37+4` across `test_m25_extract.py`, `test_m25_recovery.py`, `test_m25_arms.py`, `test_m25_evidence.py`); `scripts/m25/g_qualify.py` passed (`22/26` TP, `0` FP on dev; `7/8` TP, `0` FP on holdout).

---

## Experiment-Level Verdicts

| Principal Experiment | Verdict | Key Evidence & Rationale |
|---|---|---|
| **Campaign E** (Adaptive Evidence Extraction) | **`MODIFY`** | Well-structured `X0`/`X0n`/`X1`/`X2`/`X3` arms behind one validator, **but** (1) `extract_hybrid.validate()` accepts problem-restatement spans (verified: `"The problem gives 12."` -> `('accept', 'attempt')`), (2) all `280` labels come from one developer agent without the requested 30-message blind agreement check yet, and (3) one prompt sentence was added post-qualification without live re-test. |
| **Campaign G** (Information Isolation × Output Guard) | **`PASS`** | Deterministic `edu/restrict.py` adds `0` model calls; `G1`/`G3` pair cleanly with `G0`/`G2`; `m25g.py::disclosure` is independent of runtime `leak.py`/`cue.py` (`ast` expression eval + `graders_v2`, `0` FP in `g_qualify.py`); verbal cues are explicitly scoped to post-run blind review. |
| **Campaign L** (Economics of Persistent Personalization) | **`PASS` (exploratory)** | `L1`–`L5s` share `1,500`-token budget, `400` output tokens, `batch=25` for `L3`/`L4`, `L2` incremental embedding cache + `25%` recent window, and `DECISION: MOVE_ON|PRACTICE` skip tag. `L5` vs `L5s` isolates the controller; `L4` is a strong JSON-profile opponent. Explicitly scoped as exploratory (`n=12` histories) and separates `preference_adherence` from `state_decision`. |
| **Investigation D** (Native PG/Qdrant Reliability) | **`PASS` (scoped)** | `216` SIGKILL trials (`R3` `0/27` stale, `54/54` exactly-once), `5/5` PG concurrency rounds, `5/5` SIGSTOP zombie rounds, `4/4` real Qdrant faults. Scoped strictly to scripted provider and **opt-in `R3` (not yet wired into the live app)**. |

---

## 1. Dataset Authenticity & Coverage ([DATASET_QUALIFICATION_REGISTRY.md](<LOCAL>/EduMAS__Multiple-Agent-System/atg_m25b_eval/snapshot/reports/EDUMAS3_M25/DATASET_QUALIFICATION_REGISTRY.md))
- **Verified Separation & Licensing**: `TutorMoments preview` (`CC BY 4.0`, `462` K–12 math sessions, minors, local processing only, student-ID disjoint split); `MathDial` (`CC BY 4.0`, LLM-simulated students, problem-disjoint, M24-X excluded); `MRBench V2` (`CC BY-SA 4.0`, MathDial subset only, no redistribution); `MathTutorBench` (conflicting license) and `LongMemEval` (unverified filler license) properly excluded.
- **No Cognitive-vs-Preference Conflation**: `m25l.py` scores `preference_adherence` (`hint` probe) and `state_decision` (`skip` probe) as separate dimensions, and `TutorMoments` human rapport labels are not misused as extraction ground truth.

## 2. Baseline Competitiveness & Isolation ([COMPETITIVE_BASELINE_SPEC.md](<LOCAL>/EduMAS__Multiple-Agent-System/atg_m25b_eval/snapshot/reports/EDUMAS3_M25/COMPETITIVE_BASELINE_SPEC.md))
- **`L1`–`L5s` (`m25l.py`)**: Fairly matched on budget, prompts, and tools; `L4` (`PROFILE_SYSTEM`) tracks per-concept counts, `last_results`, `source_turns`, and preference updates; `L5s` cleanly isolates the controller plan. Known asymmetry against `L5` (`L1`–`L4` see `platform graded: correct|incorrect` on attempt lines while `L5` parses learner text) is transparently disclosed.
- **`E` (`extract_hybrid.py`)**: **Verified validator gap**: `validate()` checks verbatim span, quote stripping, `INJECTION`, and `_classify_sentence()`, **but** accepts problem-restatement spans (`"The problem gives 12."` -> `('accept', 'attempt')`), proving exact span matching alone is not sufficient semantic validation.
- **`G` (`restrict.py`)**: `verify_progress` advances if any number in `learner_turns` matches `step_result(s)` (even out of context), and `masked` (`LHS = ___`) leaves arithmetic LHS visible—appropriately framed as testing whether the model self-solves.

## 3. Grader Validity ([GRADER_VALIDATION_REPORT.md](<LOCAL>/EduMAS__Multiple-Agent-System/atg_m25b_eval/snapshot/reports/EDUMAS3_M25/GRADER_VALIDATION_REPORT.md))
- `m25g.py::disclosure` (`ast` expression eval + `graders_v2`) is independent of `edu/leak.py` and `edu/cue.py`, achieving `22/26` TP (`0` FP) on dev and `7/8` TP (`0` FP) on holdout; verbal cues (`4` dev, `1` holdout) are covered by post-run blind review.
- `m25l.py::skip_decision` uses an explicit `DECISION: MOVE_ON|PRACTICE` tag (fallback classifier only, `unclear` routed to blind review).

## 4. Experimental & Resource Integrity ([FROZEN_EXPERIMENT_PROTOCOLS.md](<LOCAL>/EduMAS__Multiple-Agent-System/atg_m25b_eval/snapshot/reports/EDUMAS3_M25/FROZEN_EXPERIMENT_PROTOCOLS.md))
- Rehearsed within ceilings (`E`: `164/208` offers, `188k/624k` commitments; `G`: `96/208` offers, `96k/1.248M` commitments; `L`: `404/600` offers, `533k/2.7M` commitments, `130/20,000` encoder requests). Failed offers remain in the denominator; `M24_LIFECYCLE_COST_ANALYSIS.md` reconstructs `M24-L`/`M24-X` maintenance and encoder overhead from receipts.

---

## Top Material Corrections (Distinguishing Blockers vs. Optional Improvements)

### Validity Blockers (Required Before / Alongside Launch)
1. **Campaign E — Problem-Restatement / Operand Guard in `extract_hybrid.validate()`**: Reject problem-restatement frames (e.g., `"The problem gives 12."`, `"It says 12."`) and/or cross-check against problem givens when no learner-ownership verb is present, so verbatim span matching cannot accept restated operands.
2. **Campaign E — Independent Label-Agreement Check**: Complete the requested 30-message blind labeling check on `TutorMoments` (`label_check_sheet.json`) before treating developer-agent `F1` differences as validated.

### Optional Improvements (Non-Blocking)
3. **Campaign D — Wire `learner_version(session_id)`**: Supply `learner_version` from the profile store into `Executor` (`R3` is currently opt-in/unwired in the live app).
4. **Campaign G — Context-Aware `verify_progress`**: Optionally require step numbers in `verify_progress` to appear in a learner turn *after* the preceding step rather than anywhere in `learner_turns`.
5. **Campaign L — Power Framing**: Keep all `n=12` `M25-L` conclusions strictly exploratory when paired bootstrap CIs include `0` (already pre-declared in the protocol).
