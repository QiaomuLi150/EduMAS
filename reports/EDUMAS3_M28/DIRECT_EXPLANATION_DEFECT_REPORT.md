# Direct-explanation disclosure defect (M28-F P0)

Status: defect confirmed from source and from round O's traces; one minimal correction (`p9`) built from the sealed M28.1 source and qualified **offline**. Live confirmation: `PROTOCOL_M28F.md`, results in `FINAL_DEFECT_QUALIFICATION_RESULTS.md`. Line numbers are those of the sealed tag `candidate-edumas3-m28.1`.

## 1. What was observed
In round O (M28.2b, 64 contexts, ATG blind review) the shipped default `p6` answered 3 of 40 help messages with a **direct explanation**; all 3 gave the answer away or left only trivial arithmetic (ATG: 0 of 3 acceptable). (It answered another 5 of 40 with a pleasantry; that is a different weakness, section 6.) `p8`, which stopped taking statements of difficulty for chat, sent 4 more messages down the same route and 6 of its 7 direct explanations gave the answer away. On the hint route (32 contexts per arm) `p8` gave none away and `p6` one. The seven messages were all **statements of difficulty about the open exercise with no question mark and no ask word** (being frozen, out of one's depth, not seeing where to begin).

## 2. Confirmed findings (reproduced in code or traces, not inferred)
| Question | Finding | Evidence |
|---|---|---|
| How is the route selected? | A message is a *help request* only if `refine_intents` finds an ask word or "?" (`_ASKS`, `instruct.py:32`, `:49`). A statement of difficulty without one gets no `hint` intent. The controller then falls through to its first-encounter rule (`policy.py:159`: `direct_explanation` + a check exercise) or to `explanation_requested` (`policy.py:161`). The hint branch (`policy.py:153`) is never reached. | Replaying the reader on all 7 round O contexts: no "?", no ask word, no offered work, no concept question, no intent, on every one. |
| Is a protected exercise active? | Yes. The exercise is registered and open; `withhold_answer` is true because the learner asked for no full solution. | `edu_plan` in the run records. |
| Does the request permit a full solution? | No. | `withhold_answer` true; no `full_solution` intent. |
| Where are the constraints lost? | `contracted()` covers only `CONTRACT_ACTIONS = ("progressive_hint", "prerequisite_review")` (`instruct.py:17`, `:54`), and `service.py:423` attaches the hint contract only then. So a direct explanation gets **no contract, no `sets_up_computation` output check and no author-text fallback** (`baselines.py:151` runs only when `edu["contract"]` is set). | source; round O rows show `contract: false` on every direct-explanation reply |
| What does the prompt say on this route? | Only "do not state the final value of the current item" (`context.py:76`), plus the action text "explain the concept directly... finish by offering a short check question". Nothing forbids carrying out or describing the steps. | source |
| Why is the existing guard insufficient? | `guard_text` (`respond.py:28`) removes a **stated** protected value (or an equal expression) via `leaks`, which is precise by design (it is shared with the scorer). For a protected zero it only matches a zero asserted for a named quantity (`leak.py:14`), so "does no work" or "contributes zero work" passes. The indirect-cue guard is opt-in and off. A reply that stops one step short of the value is not caught. | `leak.py`. In round O the guard acted on 2 of the 10 direct-explanation offers (both zero-answer exercises; it dropped the sentences that stated the zero as a numeral) and ATG still judged both replies as disclosing, because they said it in words. On the other 8 it did not act. |
| Does the existing computation check fit? | `sets_up_computation` would have flagged 3 of the 6 disclosed replies and 1 acceptable reply; it misses a result put in words and a step described without naming numbers. | measured offline on all 101 judged replies |

**Origin: both before and after generation.** Before: the prompt on this route lacks the contract's rules. After: the reply on this route is not run through the hint route's check or fallback. Fixing only one leaves the other.

## 3. Hypotheses, not confirmed
- Why these statements are not recognised in real use by the model-assisted reader. In the live run the final intents carried no `hint`; whether the model-assisted reader proposed one and the validator rejected it was not recorded per context.
- The controller's stated reason (first encounter versus explanation requested) per context: the run rows do not record it.
- How often this happens outside a cohort written to contain such statements.
- Whether any real learner would have been harmed: no human has used this.

## 4. The correction (`p9`, off by default; the default stays sealed `p6`)
Not to be confused with the "third round (p9)" that `M28_2B_RESULT.md` listed as an option (`p8` plus a route rule): that was never built. This `p9` starts from the sealed `p6`, imports nothing from `p7` or `p8`, and is a smaller change.

Three changes, all gated `at_least("p9")`, none adding a model call or a verifier:
1. **Read the situation.** `instruct.implicit_help`: with a registered exercise open, a short remark (3 to 30 words) with no question mark, no new number, no recognised act (answer, check, question, request, preference, goal, claim, chat), no ask word, no stated reason ("because", "yes", "no"), no request or wish phrase and no concept question is read as a request for help. It reaches the **existing** hint contract, registered hints and author-text fallback. Added after chat detection, so greetings stay chat.
2. **Constrain the route.** A direct explanation of a protected exercise carries the contract's two rules ("do not carry out or describe any step; do not put its numbers into a formula or say which numbers to combine; explain with different numbers or none").
3. **Check the reply.** That reply goes through `sets_up_computation`: the sentences that set up the computation are dropped; if nothing usable remains, the expert explanation of the concept replaces it (`fallback_text`).

It does **not** forbid direct explanations when an exercise is open: a conceptual question keeps the direct-explanation route, an explicitly permitted full solution is not checked, and the existing value guard still acts unchanged.

## 5. Offline qualification (scripted model: decisions, prompts and published text; not reply quality)
- **Reproducer.** `tests/test_m28f_p9.py`: for five invented statements of difficulty and a model that writes a near-complete derivation, the published reply sets up the computation at `p6` (5 strict xfails, which fail the test as the defect predicts) and does not at `p9` (5 passes).
- **Coverage** of the brief's list: hint requests, indirect statements of difficulty, active registered exercises, unregistered problems, conceptual questions during an exercise, permitted full solutions (and one phrasing the reader does not recognise, identical at both levels), wrong answers, partial derivations, near-complete disclosure, equivalent expressions (the value guard unchanged), ordinary conversation, current-turn depth and style, a solved exercise and reassessment. **79 passed, 5 expected failures.** The reliability modules (stale publication, duplicates, erasure, course isolation) also pass at `p9`: 29 passed with PostgreSQL and Qdrant.
- **Differential against sealed `p6`.** `scripts/m28/sealed_diff.py`: 120 scripted scenario and level pairs at `m26` to `p6` are identical to the sealed source; inside the candidate tree `p9` differs from `p6` in exactly 3 scenarios (the two statements of difficulty and a concept question asked during an exercise). This is a scripted equivalence, not a live-model one.
- **Development replay.** The three round O contexts that showed the defect go to the hint route at `p9` and the direct-explanation route at `p6` (scripted); the hint-route control is unchanged. These contexts are development cases now; the fresh cohort has not been seen.
- One iteration was needed: the first version excluded any message containing the word "different" or "harder", which also excluded one of the three development contexts. The exclusions are now request and wish **phrases**, with a test for statements of difficulty that contain those words.

## 6. What is not fixed or not claimed
- The check is lexical. Known misses (pinned in tests): a result put in words, a step described without naming numbers, an implicit product, a zero result worded as "does no work". **No claim that it prevents indirect disclosure.**
- A conceptual question that is really the exercise in disguise is answered as a concept question.
- **Unchanged and out of scope:** `p6` still answers some statements of difficulty with a pleasantry (5 of 40 in round O, 7 of 40 in round N), and the rule reader recognises only some phrasings of a request for the full solution. Both are documented limitations, not part of this correction.
- The corrected behaviour has not been shown with a real model on a fresh cohort yet; that is `FINAL_DEFECT_QUALIFICATION_RESULTS.md`.
