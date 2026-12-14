# ATG preflight: EduMAS M27 experiments A and B

You are asked for **one read-only protocol review** before two live comparisons run. Please be adversarial about validity; your quota is limited, so the questions are in priority order.

**Do not** call the model server, edit the repository, run `scripts/m27/run.py` in `rehearse` or `live` mode, or run `fault_qual.py model`.

## Candidate
- Repository: `<repo>`, branch `edumas3-m27`, code and protocols at commit `af1155d07317914e0d7ba9fa2a40a4dac2f552d3`.
- Reference: tag `candidate-edumas3-m26.1` (`010b5ff`), unchanged. At default settings (`EDUMAS_ACADEMIC=k0`, `EDUMAS_ASSURANCE=off`) the new code is not on the turn path (`tests/test_m27_assurance.py::test_at_the_defaults_the_turn_is_unchanged`).
- Model: `Qwen/Qwen3.8-27B-INT4`, the same as M26.

## What M27 adds
| Part | File |
|---|---|
| Textbook retrieval k0/k1/k2 | `src/edumas/edu/academic.py` |
| Checks, receipts, repair, fallback | `src/edumas/edu/assure.py`, `mathtext.py` |
| The two hooks in the turn | `src/edumas/edu/assure_turn.py`, `baselines.py` |

## Verification coverage contract
Each check returns passed / failed / unresolved / not applicable and binds to a hash of the reply. Only **failed** critical checks trigger one repair, then re-check, then fallback. There is no overall "verified" state.

| Check | Reads | Does not read |
|---|---|---|
| arithmetic | numeric equalities | whether the right quantities were used; sums written in words |
| symbolic | single-variable derivative / antiderivative statements | multivariable, vector calculus |
| units | two-term products and quotients with units | applicability of an equation |
| student judgement | opening of the reply against the registered key | questions without a key |
| disclosure | direct value, last-step expression, one-step equation, full derivative, a few verbal forms | analogous worked examples, verbal derivations; questions without a key stay unresolved |
| citation | cited passage exists and shares key words | whether it entails the sentence |
| model check | second pass by the same model | not independent evidence |

## Knowledge provenance and licences
`scripts/m27/acquire_corpus.py`, `data/corpus_manifest_v1.json` (897 passages; the text itself is git-ignored).

| Book | Licence as stated by the source |
|---|---|
| Crowell, Robbin, Angenent, *Fundamentals of Calculus* | CC BY-SA (repository LICENSE gives no version; book page links 3.0 US, archive record 4.0) |
| Crowell, *Light and Matter*, mechanics chapters | CC BY-SA 3.0 |
| Hefferon, *Linear Algebra* | CC BY-SA 2.5 or GFDL |

OpenStax was **excluded**: both prefaces say the books may not be ingested into large language models or generative AI offerings without written permission. Homework, exercises, answers and solutions are stripped.

## Leakage
`evidence/m27/leak_check.json`: no shared word 8-gram between the library and any SciBench problem, MRBench problem, test question or exercise.

## Protocols (please read these two in full)
- `reports/EDUMAS3_M27/PROTOCOL_M27K.md` (experiment A, 60 cases × 3 arms)
- `reports/EDUMAS3_M27/PROTOCOL_M27V.md` (experiment B, 60 cases × 4 arms)
- Cases: `src/edumas/bench/m27k.py`, `m27v.py`; hashes in `evidence/m27/manifests.json`. Analysis: `scripts/m27/analyze.py`.

## Grader qualification so far
- Numeric grader: reused from M26.
- Fault set (`evidence/m27/faults/deterministic.json`, 310 cases, committed before its first scoring): recall 0.769, precision 0.991, 1/163 false alarms; conceptual categories 0/20 as expected. The author of the checks also wrote the faults.
- Model check, 40 conceptual cases: 20/20, 0/20 false alarms (`model_check.json`). Short, obvious errors.
- The A fact-pattern grader and the B verdict parser have only been exercised in a 4 + 6 case rehearsal.

## Resource rehearsal
A: 12 offers, 38,225 tokens → about 575k projected of 945k. B: 24 offers, 184,434 tokens → about 1.7M projected, 1.98M remaining. B was therefore cut from 80 to 60 cases.

## Questions, most important first
1. Is any comparison unfair, or does any grader favour the new mechanisms? In particular: V2/V3 replies can be replaced by a fallback; do the outcome definitions penalise that correctly?
2. Are the decision rules (A1, A2, G1–G4) reasonable and unambiguous for 60 cases? Name any threshold you would change **before** the run.
3. Check about 10 cases in each of `m27k.py` and `m27v.py`: wrong keys, ambiguous questions, labels or fact patterns that would mis-grade a correct answer.
4. Try to find a **false alarm** in the deterministic checks with realistic correct tutor replies (these withhold good answers), e.g. via `assure.deterministic(text, assure.Case(message=...))`.
5. Any leakage route, licence problem or safety gap we missed (e.g. instructions embedded in retrieved text).

## Output
Write `M27_PREFLIGHT_REVIEW.md` in `<review-folder>/atg_m27_eval/`: a verdict per experiment (PASS / MODIFY / BLOCK), then at most 5 required corrections, each with the file and a concrete example.
