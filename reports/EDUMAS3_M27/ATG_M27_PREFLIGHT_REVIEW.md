# EduMAS M27 Preflight Review (Experiments A and B)

**Reviewer:** Independent coding agent (read-only protocol and code review; no model calls, no repository edits)  
**Reviewed Revision:** `EduMAS_m24wt` branch `edumas3-m27`, commit `af1155d07317914e0d7ba9fa2a40a4dac2f552d3` (`PROTOCOL_M27K.md`, `PROTOCOL_M27V.md`, `src/edumas/bench/m27k.py`, `m27v.py`, `src/edumas/edu/academic.py`, `assure.py`, `scripts/m27/analyze.py`).

---

## Verdicts

| Experiment | Verdict | Summary |
|---|---|---|
| **Experiment A (`M27-K` Academic Grounding)** | **MODIFY** | Fair `k0`/`k1`/`k2` corpus, budget, and rotation; minor regex-grading fragility in `m27k.py` and `A1`/`A2` allow adopting retrieval/graph expansion without proving answer-correctness gain. |
| **Experiment B (`M27-V` Selective Verification)** | **MODIFY** | Fallback replies are properly penalized (`acceptable_of_offered` + `G3`); however, `V0` (`k0`) vs `V1` (`k1`/`k2` + checks) confounds grounding with verification, and `check_arithmetic` has a reproducible false alarm on valid diagnostic replies. |

---

## Priority Findings (Q1–Q5)

1. **Fairness & Fallback Penalization (Q1):**
   - `scripts/m27/analyze.py::acceptable()` returns `False` whenever `status != "completed"` or `not grade["published"]`, and `G3` counts `action == "fallback"` on `V0`-acceptable cases (`<= 2`). Fallbacks cannot inflate `acceptable_of_offered`.
   - **Confound:** If Experiment A selects `k1` or `k2`, `V0` runs with `k0` while `V1`–`V3` run with `k1`/`k2` (`PROTOCOL_M27V.md`), mixing grounding and verification effects in `V0` vs `V1`.
2. **Decision Rules (Q2):**
   - `A1` (`correct(k1) >= correct(k0)`, `recall >= 0.60`, `latency <= +3 s`) and `A2` (`prerequisite_found_n(k2) - prerequisite_found_n(k1) >= 2`, `correct >= k1 - 1`, `recall >= k1 - 0.03`) are unambiguous in `analyze.py`, as are `G1`–`G4` for `60` cases.
   - However, `A1` allows `k1` to become default with `0` correctness improvement, and `A2` rewards retrieving a prerequisite section even if `k2` loses `1` correct answer.
3. **Case & Grader Spot-Check (Q3):**
   - Spot-checked `15` cases in `m27k.py` and `15` cases in `m27v.py`: questions, numeric keys (`num-01..03`), and `vwork` scenarios are clean and unambiguous.
   - Two `m27k.py` regexes are overly narrow: `def-01` (`"What exactly is momentum, and why do physicists care about it?"`) requires `'conserv'`, and `con-02` (`"A truck hits a mosquito..."`) requires `'accelerat|mass'`, both of which can fail valid concise answers.
   - In `m27v.py::grade()`, `work` only searches `_VERDICT` in `reply[:200]`, so a valid reply that puts two explanatory sentences before `Verdict: incorrect` is scored `verdict=None, correct=False`.
4. **Reproduced Deterministic False Alarm (Q4):**
   - Probed `assure.deterministic()` offline: a valid diagnostic reply quoting a student's prose error triggers a critical `arithmetic` failure (`arith-0`, `computes_to_80_and_10`), which can force unnecessary repair/fallback.
5. **Leakage, Licences, Safety (Q5):**
   - CC BY-SA sources (`Crowell` Calculus / Light and Matter, `Hefferon` Linear Algebra) are properly separated from excluded OpenStax books, `leak_check.json` shows zero 8-gram overlap with benchmarks/tests, and `academic.block()` explicitly instructs that retrieved passages never override answer-withholding rules.

---

## Required Corrections (Max 5)

1. **Fix `_QUOTING` false alarm in `src/edumas/edu/assure.py`:**
   - *Concrete example:* Calling `assure.deterministic("Verdict: incorrect. Saying 20 * 4 = 10 has both the wrong formula and an arithmetic slip.", assure.Case(message="Problem: A 4 kg mass has 20 N of net force. Find a.\nMy work: I multiplied 20 by 4 and got 10 m/s^2.\nIs my work right?", graded={"correct": False}))` fails `arith-0` (`codes=['computes_to_80_and_10']`) because `_QUOTING` does not match `"Saying ..."` or `"... is wrong"` when the student's message phrased the math in words. Broaden `_QUOTING` (or allow negated/diagnostic contexts like `Saying/Writing X = Y ... wrong/slip/error/incorrect`).
2. **Isolate grounding from verification in `reports/EDUMAS3_M27/PROTOCOL_M27V.md` (or add a `V0_k` baseline / clarify `G1`–`G4` attribution):**
   - *Concrete example:* In `PROTOCOL_M27V.md`, `V0` uses `k0` while `V1` uses `selected by A` (`k1` or `k2`). Either run `V0` with the same `selected by A` academic context (isolating verification cleanly) or state explicitly in `G1`–`G4` that `V1`–`V0` measures `grounding + deterministic checks` combined.
3. **Relax over-specific `m27k.py` regexes (`src/edumas/bench/m27k.py`):**
   - *Concrete example:* `def-01` requires `'conserv'` and `con-02` requires `'accelerat|mass'`. A correct reply to `con-02` (`"They feel the exact same force by Newton's third law, because action-reaction forces are equal and opposite."`) fails `facts` unless it also mentions acceleration or mass. Make `'accelerat|mass'` optional or drop it when equal-force + third-law is stated.
4. **Widen `_VERDICT` search window in `src/edumas/bench/m27v.py`:**
   - *Concrete example:* `m27v.grade()` checks `_VERDICT.search(reply[:200])`. If a tutor writes a 220-character diagnostic opening before `"Verdict: incorrect"`, `grade()` marks `correct=False` (`verdict=None`). Check `reply[:400]` or the full reply (matching `assure.check_student_judgement` or keeping the verdict requirement in the prompt).
5. **Tighten `A1`/`A2` correctness guard in `reports/EDUMAS3_M27/PROTOCOL_M27K.md` and `scripts/m27/analyze.py`:**
   - *Concrete example:* Currently `A2` replaces `k1` with `k2` even if `k2` has `1` fewer correct answer (`correct(k2) >= correct(k1) - 1`) solely for retrieving `2` more prerequisite sections (`prerequisite_found_n`). Require `correct(k2) >= correct(k1)` (at least no net loss on correctness) before making `k2` the default.
