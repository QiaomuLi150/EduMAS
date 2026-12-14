# EduMAS M27-B — Independent Educational Assurance Protocol Review

**Reviewer:** Independent coding agent (read-only protocol and code review; **not** educator or human-learner validation)  
**Exact Reviewed Commits & Artifacts:**  
- `EduMAS_m24wt` branch `edumas3-m27`, preflight packet at `af1155d07317914e0d7ba9fa2a40a4dac2f552d3` and latest protocol/provenance additions at `96a73fa3a9e478a710571b55fcd7b3b3e9e5eeb3` (`PROTOCOL_M27K.md`, `PROTOCOL_M27V.md`, `PROTOCOL_M27I.md`, `KG_ARCHITECTURE_AND_PROVENANCE.md`, `CURRICULUM_COMPILER_AND_ONBOARDING_REPORT.md`, `VERIFICATION_ARCHITECTURE.md`, `data/corpus_manifest_v1.json`, `evidence/m27/leak_check.json`, `evidence/m27/manifests.json`, `src/edumas/edu/{academic,assure,assure_turn}.py`, `src/edumas/bench/{m27k,m27v}.py`, `scripts/m27/analyze.py`).

---

## Summary Verdicts

| Experiment / Track | Verdict | Rationale |
|---|---|---|
| **M27 Knowledge & Curriculum Integrity** | **PASS** | Honest provenance (`KG_ARCHITECTURE_AND_PROVENANCE.md`: hand-authored, not educator-reviewed), clean CC BY-SA corpus (OpenStax excluded), hash verification, and `0` 8-gram leakage (`leak_check.json`). |
| **Experiment A (`M27-K`: `K0` / `K1` / `K2`)** | **MODIFY** | Shared corpus/budget/policy and graph-independent labels; `A2` allows adopting `K2` with `-1` correctness purely for retrieving prerequisite sections, and two `m27k.py` regexes are overly narrow. |
| **Experiment B (`M27-V`: `V0` / `V1` / `V2` / `V3`)** | **MODIFY** | Fallbacks properly penalized (`acceptable_of_offered` + `G3`), honest non-independence labels; `V0` (`k0`) vs `V1` (`k1`/`k2` + checks) confounds grounding with verification, `check_arithmetic` has a reproducible quoting false alarm, and `m27v.grade()` truncates `_VERDICT` search at `200` chars. |
| **Experiment C (`M27-I`: `B0` / `B1` / `E`)** | **PASS** | Cleanly isolates `E` vs `B1` with matched textbooks (`k1`) and M27 checks, separates subject vs pedagogy families, and uses blind review for open-ended/disclosures (`PROTOCOL_M27I.md` at `96a73fa`). |

---

## 1. Academic Knowledge & Curriculum Integrity

- **Provenance & educator boundary:** `KG_ARCHITECTURE_AND_PROVENANCE.md` explicitly states the `15`-concept / `14`-`REQUIRES` / `61`-exercise curriculum (`phys101`, `calc101`) is hand-authored by developers and **not educator-reviewed** (calculus keys symbolically checked; 9 mechanics misconceptions cite FCI codes). The experimental `linalg` compiler (`CURRICULUM_COMPILER_AND_ONBOARDING_REPORT.md`) reports prerequisite recovery of only `0.25` recall / `0.50` precision, keeps `linalg` opt-in (`EDUMAS_COURSES_REGISTRY`), and explicitly states structural validation does not establish educational correctness.
- **Reference corpus & leakage:** `data/corpus_manifest_v1.json` (`897` passages) uses CC BY-SA sources (`Crowell`, `Hefferon`), excludes OpenStax (no-AI clause), strips exercises/solutions, and `evidence/m27/leak_check.json` verifies `0` shared 8-grams against SciBench (`90`), MRBench (`93`), Experiment A (`60`), Experiment B (`60`), and the exercise bank (`61`).
- **Answer-key protection:** `assure_turn.py::_where()` protects `item_id` separately from retrieval, and `academic.block()` instructs that retrieved passages never override answer-withholding rules.

---

## 2. Retrieval Experiment (`PROTOCOL_M27K.md`, `m27k.py`, `analyze.py`)

- `K1` and `K2` share the same 897-passage corpus, `3`-passage / `130`-word budget, BM25 + dense RRF, model, and learner policy; evidence and prerequisite patterns were authored before retrieval ran, independent of the curriculum graph.
- **Weaknesses:** `A1` adopts `K1` with `0` correctness gain (`correct(k1) >= correct(k0)`), and `A2` adopts `K2` even if `correct(k2) == correct(k1) - 1` solely for `>= 2` more `prerequisite_found_n`. Also, `m27k.py` `def-01` requires `'conserv'` and `con-02` requires `'accelerat|mass'`, risking false negatives on valid concise answers.

---

## 3. Verification Experiment (`PROTOCOL_M27V.md`, `assure.py`, `m27v.py`, `analyze.py`)

- **Matched settings & fallback discipline:** All arms use `Qwen/Qwen3.8-27B-INT4` (`temp=0`, `cap=900`), `V2` and `V3` share the same checker prompt, and `analyze.py::acceptable()` scores unpublished/abstained fallbacks as `False` while `G3` caps withdrawn `V0`-acceptable replies at `<= 2`.
- **Epistemic honesty:** `VERIFICATION_ARCHITECTURE.md` explicitly states there is no blanket `"verified"` badge: arithmetic checks do not validate setup, citation overlap (`>= 0.25`) checks topic rather than entailment, and the same-model check is labelled as non-independent.
- **Weaknesses:**
  1. `V0` (`k0`) vs `V1` (`selected by A` + checks) confounds textbook grounding with deterministic verification in `G1`–`G4`.
  2. Offline probe of `assure.deterministic()` reproduced a false alarm on `"Verdict: incorrect. Saying 20 * 4 = 10 has both the wrong formula and an arithmetic slip."` (`arith-0`, `computes_to_80_and_10`) because `_QUOTING` misses prose-quoted student equations (`"multiplied 20 by 4 and got 10"`).
  3. `m27v.grade()` searches `_VERDICT` only in `reply[:200]`, penalizing valid multi-sentence openings before `Verdict: incorrect`.

---

## 4. Educational & Production Qualification

- **Educational coverage:** `PROTOCOL_M27V.md` and `PROTOCOL_M27I.md` use unused SciBench and MRBench V2/MathDial items, pair deterministic keys (`science`, `work`) with blind coding-agent review (`hint`, `premise`, `remediation`, `conceptual`, `style`), and report abstentions and coverage alongside escaped errors.
- **Production controls:** `assure_turn.py::build_case()` binds `curriculum_version` (`cur.version | library`), `academic.library()` keys cache by file `mtime_ns` and refuses altered library hashes (`5d59378`), `accept.py::publish_check()` enforces `learner_version` freshness in the publishing transaction, and serving throughput is not extrapolated from scripted-model runs.

---

## Material Required Corrections (Max 5)

### Validity Blockers (before live Experiment A / B runs)
1. **Fix `_QUOTING` false alarm in `src/edumas/edu/assure.py`:** Exempt diagnostic phrasing such as `"Saying 20 * 4 = 10 ... wrong/slip/incorrect"` when the student's message states the wrong calculation in words, preventing spurious `arith-0` repair/fallback triggers.
2. **De-confound `V0` vs `V1` in `reports/EDUMAS3_M27/PROTOCOL_M27V.md`:** Either run `V0` with the same `selected by A` academic context (isolating verification cleanly) or explicitly scope `G1`–`G4` as `grounding + verification` combined rather than verification alone.
3. **Require non-negative correctness in `A2` (`reports/EDUMAS3_M27/PROTOCOL_M27K.md`, `scripts/m27/analyze.py`):** Change `correct(k2) >= correct(k1) - 1` to `correct(k2) >= correct(k1)` so graph expansion cannot become default by trading away answer correctness for section-title hits.

### Optional Improvements (non-blocking)
4. **Widen `_VERDICT` search window in `src/edumas/bench/m27v.py`:** Search beyond `reply[:200]` (e.g., `reply[:400]`) so valid explanations preceding `Verdict: ...` are not mis-scored as `verdict=None`.
5. **Relax narrow `m27k.py` regexes (`src/edumas/bench/m27k.py`):** Make `'conserv'` in `def-01` and `'accelerat|mass'` in `con-02` optional so valid concise answers pass deterministic grading.
