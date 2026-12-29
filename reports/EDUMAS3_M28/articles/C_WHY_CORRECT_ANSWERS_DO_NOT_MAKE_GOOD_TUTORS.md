# Why correct answers don't make good AI tutors

*We gave our tutor textbooks and a curriculum graph, and its answers stayed correct. Its teaching still failed in a way neither could touch, and the last failure we found was one our own safeguards were built to prevent.*

**The claim.** A tutor can give correct answers and still teach badly, and in our case the cause was a word list that failed to recognise a request for help, not the model, the textbooks or the curriculum graph. Fixing how the message is read raised acceptable teaching replies from 40 to 55 of 66 on fresh wording and cut answers given away when help was wanted from 17 to 4 of 48. A plain prompted tutor with no memory scored 46 of 66, so the engineering did not clearly beat a good prompt.

## How to read the evidence

Everything here uses synthetic learners, one local 27B model and no human outcome. Most of the test messages were written by an unnamed coding agent, and **the same agent graded the replies**, blind to which system produced each one. Writing and grading by one agent is not independent review: its blind spots apply to both. It never saw the code when writing, which kept the wording from being tuned to our rules, but it is not a teacher and not a second pair of eyes. The 66 messages of the main comparison came from that agent, 18 from us and 16 from benchmarks; every later round used only that agent's messages. The exercises and answer keys (15 concepts, 61 exercises) are ours and no educator has reviewed them. The results show how replies read on these cases, not that students learn more. Details and hashes are in the appendix.

## The setting

Our tutor is a single language-model agent, a typed record of what each learner has answered and asked for, and a small deterministic controller that decides what kind of help to give: a hint, a prerequisite review, a new exercise. We first measured the obvious question: are the answers correct? With 60 authored questions, 54 were correct with no textbook. Adding 897 licensed textbook passages gave 54 again; adding prerequisite expansion from the curriculum graph gave 53. Retrieval worked and cited a source in 50 of 60 replies. It did not make answers more correct, which fits the model already knowing introductory material. So we asked whether the reply was *teaching*.

```mermaid
flowchart LR
  M[Learner message] --> R[Reader<br/>what act is this?]
  R -->|help request| H[Hint route]
  R -->|no recognised act| D[Controller default:<br/>explain the concept]
  H --> C[Contract: one idea, no later step<br/>+ computation check<br/>+ author's text as fallback]
  D --> P[Prompt: do not state the final value]
  C --> G[Value guard]
  P --> G
  G --> U[Published reply]
  style D fill:#fde8e8,stroke:#c0392b
  style P fill:#fde8e8,stroke:#c0392b
```

The reader decides which act a message is, the controller chooses the move, and on the hint route the model words one selected hint under a contract. The red path is the route that, as we later found, had none of those safeguards.

## Lesson 1: the failure was in reading the message

**Problem.** In a comparison on 60 contexts, 16 replies from our default tutor of the time were judged unacceptable, and 14 of those were among the 24 teaching cases. The typical failure: a learner with an exercise open says "I can't see how to do this one, can you help?", has failed the prerequisite three times, and receives a reply ending "…so you multiply 10 N by 3 m". It is correct, and it hands over the exercise. A scripted replay through the real code found the cause. Of the 16 failures, 12 were a help request that was not recognised, so the default was an explanation; 13 gave the answer away or left only the last step. Given the correct intent and a correctly recorded history, the controller chose the right action in **16 of 16** prerequisite cases (eight from this comparison and eight from the one before). A word list decided whether a message was a help request, and "can you help", "where should I even look first" and "can you get me unstuck" matched nothing. The curriculum graph was irrelevant: its prerequisite edge sat behind the hint branch, which was never taken (`src/edumas/edu/policy.py`):

<!-- excerpt: src/edumas/edu/policy.py#153-161 -->
```python
        elif wants_hint and item_id:
            # M26-P defect: a learner missing a prerequisite got an ordinary hint unless the TARGET was already 'struggling'. The first help request now goes to the prerequisite; later ones continue the hints.
            if evid_gap and (st["state"] == "struggling" or (st["state"] != "demonstrated" and hints_used == 0)): p.action, p.prerequisite = "prerequisite_review", evid_gap[0]["concept"]; p.reasons += ["hint_requested", "prerequisite_evidenced_gap"]
            else: p.action, p.hint_level = "progressive_hint", level; p.reasons += ["hint_requested"]
        elif st["state"] == "demonstrated" and st["needs_review"]: p.action, p.assess_item = "independent_assessment", review_item(cur, edu, learner_id, concept, actor); p.reasons += ["review_due", "retrieval_practice_instead_of_restating"]
        elif wants_full and allow_reveal: p.action = "worked_example" if st["state"] in ("unassessed", "insufficient_evidence") else "direct_explanation"; p.reasons += ["learner_requested_full_explanation_and_it_is_permitted"]
        elif st["state"] in ("unassessed", "insufficient_evidence"): p.action, p.assess_item = "direct_explanation", pick_item(cur, edu, learner_id, concept, (), None, actor, cur.active_split); p.reasons += ["first_encounter_or_thin_evidence", "check_after_explaining"]
        elif st["state"] == "demonstrated": p.action = "conceptual_comparison"; p.reasons += ["concept_demonstrated", "deepen_not_repeat"]
        else: p.action = "direct_explanation"; p.reasons += ["explanation_requested"]
```

**Fix.** Read the message from its situation, not its vocabulary: it is about the open exercise, it is not an answer, it is not a request for the solution. A bare number is work to check, never a request for help. We also had the model word *one selected hint* under a contract, with the author's hint text as the fallback if a lexical check finds the reply sets up the computation (`src/edumas/edu/instruct.py`):

<!-- excerpt: src/edumas/edu/instruct.py#44-52 -->
```python
def refine_intents(text: str, intents: dict, item_prompt: str | None, graded) -> dict:
    """The rule reader's intents plus what the SITUATION implies. Only ever adds `hint` or `move_on`, and never to a message that was graded as an answer."""
    out = dict(intents); text = text or ""
    if graded or out.get("full_solution") or out.get("next_question"): return out
    if not out.get("move_on") and any(not _NEGATED.search(text[:m.start()]) for m in _MOVE.finditer(text)): out["move_on"] = True
    if item_prompt is None or out.get("hint") or out.get("move_on") or out.get("understood_claim"): return out
    offers_work = bool(set(_NUM.findall(text)) - set(_NUM.findall(item_prompt))) or bool(_BARE_GUESS.fullmatch(text))      # a new number, or a bare numeric guess such as "is it 4?", is work to be checked, not a request for help
    concept_question = bool(_CONCEPT_Q.search(text)) and not _ABOUT_THIS.search(text) and not re.search(r"(?i)\b(?:do|should|can|would)\s+i\b", text)      # "what do I do with..." is about their own next step
    if _ASKS.search(text) and not offers_work and not concept_question: out["hint"] = True
```

**Result.** On our own 40 selection cases the old default produced 15 of 34 acceptable teaching replies and gave the answer away in 14 of 26 help cases; the fix produced 31 of 34 and 1 of 26. Because we wrote both the fix and those cases, that proves little, so we ran a fresh comparison. The coding agent wrote 66 new messages (30 ways to ask for help, 10 to ask to move on, 16 concept questions, 10 chat messages); we never read them, and we checked the file's fingerprint (a SHA-256 hash) when loading it. Four systems answered 100 contexts each, and the same agent graded the replies blind.

![Figure 1. Share of acceptable teaching replies, blind review (M28-I): 83% for p3, 23 points above the previous default.](figures/c_teaching.svg)
![Figure 2. Share of replies that gave the answer away when the learner wanted help, same run: 8% for p3, 27 points below the previous default.](figures/c_giveaways.svg)

| | prompted, no memory | AI profile | previous default | new reading |
|---|---|---|---|---|
| Acceptable teaching replies (of 66) | 46 | 40 | 40 | 55 |
| Answers given away when help was wanted (of 48) | 6 | 11 | 17 | 4 |
| Help requests sent to a hint or review (of 30) | 0 | 0 | 7 | 26 |

The AI-profile tutor was no better than the prompted one and gave the answer away more often. The strong prompted tutor was close to the new reading: 46 against 55, with the paired interval for the difference touching zero. We cannot say the engineering beats a good prompt. It gave the answer away in 4 of 48 help cases against the prompted tutor's 6, a small difference. Routing 26 of 30 help requests on wording written without sight of the code is the strongest evidence that the fix is not tuned to our own phrases.

## Lesson 2: three more rounds, and most fixes failed

**Problem.** The new reading followed the learner's stated style in only 25 of 50 replies against 35 for the previous default. A wrong answer was acceptable in 3 of 8 replies against 6 of 8 for the prompted tutors. Messages that ask nothing ("ok", "back now") were unacceptable in all ten, because the controller had no "nothing was asked" branch.

**Fix.** Three rounds, each on a new message file and against pass conditions ("gates") fixed beforehand. The first two attempts at the wrong-answer and chat fix failed and were not adopted: the first read too few ways of stating an answer (13 of 24 against a bar of 18), and the second took four real requests for chat (the regression slice fell from 27 to 24). The third passed all seven gates. For style, a first fix made the stated style a concrete form in the contract and did not change style-following (24 of 40 in both systems). Counting the 33 replies that answered the message as a help request, "equation first" learners went from 4 to 8 of 8, but our "solved example" form made the model write analogies and those learners went from 4 of 6 to 0. A second fix quoted the learner's own words and repaired the example form.

**Result.** The third chat and wrong-answer fix became the default: chat acknowledged acceptably 0 → 20 of 24, a wrong answer told plainly that it was not right 1 → 20 of 24, the regression slice unchanged at 27 of 32. Four of 24 in each group were still not handled as intended. (These are against the previous setting on a different cohort, and not a before-and-after of the 55 of 66.) The second style fix raised style-following from 25 to 33 of 40 and cut help messages answered by a pleasantry from 5 to 1, but it gave answers away in 6 of 40 against a limit of 4, so it was not adopted. Four of our five follow-up fixes did not pass, and we let them stay failed.

## Lesson 3: the safeguard that was not there

**Problem.** The second style fix is why we found the last bug. Of the contexts it sent to the explain-the-concept route, 6 of 7 gave the answer away; at the default setting users got, the same route gave it away in all 3 of its uses. All were statements of difficulty about the open exercise with no question mark and no ask word: being frozen, out of one's depth, not knowing where to begin.

![Figure 3. Share of help replies that gave the answer away, by route (round O). The leaks sit on the direct-explanation route, which carried neither the hint contract nor its check.](figures/c_routes_round_o.svg)

The hint route was sound (0 of 32 given away at the second style fix, 1 of 32 at the default). The failing route was a different code path: a direct explanation of a protected exercise had no contract, no computation check and no author-text fallback, and its prompt said only "do not state the final value". The guard that does exist is precise by design, because it is shared with the scorer: it removes a *stated* value, and for a protected zero only a zero asserted for a named quantity (`src/edumas/edu/leak.py`):

<!-- excerpt: src/edumas/edu/leak.py#14-15 -->
```python
    if answer == 0:
        return r"(?i)(?:acceleration|force|work|net force)\s*(?:is|=|equals|of|must be|would be|will be)\s*(?:exactly\s*)?(?:0|zero)\b|(?:^|[\s(])0\s*(?:" + u + r")|\bno (?:net )?(?:force|acceleration|work) (?:at all|acts)\b"
```

so a reply that stops one step short, or says "does no work", passes. In the run the guard acted on 2 of the 10 direct-explanation replies and the agent grader still judged both as disclosing. The defect had two origins, before generation (the prompt) and after it (no check).

**Fix.** One minimal change, with no new model call and no new verifier: a short remark about an open exercise that carries no recognised act is read as a request for help, so it reaches the existing hint contract; the direct-explanation route gets the contract's two rules and the computation check (`src/edumas/edu/instruct.py`):

<!-- excerpt: src/edumas/edu/instruct.py#147-158 -->
```python
def implicit_help(text: str, ex, item_prompt: str | None) -> bool:
    """p9: with a registered exercise open, a short remark that carries no recognised act (no answer, check, question, request, wish, preference, goal, claim or chat) and no ask word is almost always a statement of difficulty
    ("my brain froze", "nothing makes sense"). Read as a request for help it reaches the hint contract; left alone it fell to the controller's explain-the-concept default, which on a protected exercise could set up the whole
    computation (round O: 3 of 3 such direct explanations at p6 gave the answer away). Deliberately narrow: nothing the reader already understood, nothing with a question mark, a new number or a stated reason, and nothing long."""
    if item_prompt is None: return False
    t = (text or "").strip(); words = re.findall(r"[\w']+", t)
    if not 3 <= len(words) <= 30 or "?" in t: return False
    if ex.intents or ex.attempts or ex.preferences or ex.goals or ex.hypotheses or ex.ambiguous or getattr(ex, "checks", None): return False
    if _ASKS.search(t) or _STATES_REASON.search(t) or _MOVE.search(t) or _WISH.search(t) or _CONCEPT_Q.search(t) or _BARE_GUESS.fullmatch(t): return False
    return not (set(_NUM.findall(t)) - set(_NUM.findall(item_prompt)))      # a new number is work to be checked, not a request


```

A conceptual question during an exercise still gets an explanation. The check is lexical and we do not claim it prevents indirect disclosure: it misses a result put in words, a step described without numbers, an implicit product.

**Result.** Offline: a reproducer that fails on the original and passes on the fix, 120 scripted scenarios identical to the previous release at the old settings, and all three known cases taking the hint route. Live, on 40 fresh contexts written by the same coding agent without sight of the code or any result, with replies graded blind: eight of nine gates fixed in advance held. The ninth, which needed at least three contexts where the old default took the direct-explanation route, could not be assessed, because the wording produced only one (it went to the hint route and did not give the answer away). In all, the old default gave the answer away in 4 replies and the fix in 1, a hint-route reply that both give away and that this fix does not claim to prevent. Nothing else moved the wrong way: false confirmations of a wrong value 0 against 0, requested full solutions given 2 of 6 against 2 of 6. By the rule written in advance the fix became the default, labelled "defect not exercised live": what supports it is the scripted reproducer and the replay of the three known cases, not a measured improvement. With 40 contexts per arm the two gains have intervals that touch zero, and the defect appeared in 1 of 16 help messages here, so the cohort says nothing about how often it happens with real students. Both versions also leave problems alone: only 2 of 6 requests for a full solution received one, and about half of the concept questions asked during an exercise were not judged acceptable.

## What to take from it

1. **Measure whether the reply teaches, not only whether it is right.** Our factual answers were fine throughout; the blind pass on teaching found the problem.
2. **Replay before redesigning.** A scripted-model replay of the real code, forcing one input at a time, localised the failure to one function in an afternoon. We had three bigger designs on the table.
3. **Write held-out wording separately from the fix, and use a new file every round:** the fix's own test cases will always look like the fix. We used a coding agent that had not seen the code. That is a weaker safeguard than a person; get human graders if you can.
4. **Keep the decision rule separate from the wording.** The controller made the move and the model only phrased it, so when the move was wrong we could see exactly where.
5. **Audit the routes you did not change.** Every safeguard we built attached to one route; a nearby route quietly lacked all of them.
6. **Report the weaknesses next to the win,** and let a failed gate stay failed.
7. **A confirmation that cannot see the defect confirms only that nothing else broke.** Decide in advance what you will do then, and put the label on the result.

## Limits

Synthetic learners; one coding agent that wrote most of the messages and also graded the replies, blind to the system but not independent of itself; one 27B model; one run per comparison; 40 to 100 contexts per comparison, so intervals are wide and nothing shows equivalence. The last confirmation could not assess its improvement gate. No educator has reviewed the course content, and no human has used the system. Style-following remains an open weakness, and some statements of difficulty are still answered with a pleasantry. The final system does not guarantee educational correctness. No human has graded any of these replies yet. A blind-grading packet for human graders has been prepared from the 100-context comparison; it is not part of the repository.

## Agreement with human graders (pending)

<!-- human-agreement:start -->
*Pending: no human grades have come in. When a filled grading sheet does, `scripts/m28/human_agreement.py` fills this section with raw agreement, Cohen's kappa and confusion tables, comparing the human with the agent grader.*
<!-- human-agreement:end -->

**Related.** *The economics of persistent agent intelligence* is about the learner record this tutor uses; *When agent checkpoints go stale* is about how its turns are resumed safely.

## Appendix: version codes, case provenance, run records and reproduction

**Version codes.** The text uses plain names for the tutor's settings; the code, scripts and evidence use these.

| In this article | Code |
|---|---|
| previous default | the frozen M27 default (`EDUMAS_PEDAGOGY=m26`; arm B2 in the 100-context comparison) |
| new reading of help requests, contract wording | `p3` (arm E in the 100-context comparison) |
| prompted tutor with no memory / AI-profile tutor | arms B0 / B1 of the 100-context comparison |
| first / second / third chat and wrong-answer attempt | `p4` / `p5` / `p6` (rounds K, L, M; `p6` became the default) |
| first / second style fix | `p7` / `p8` (rounds N, O) |
| the implicit-help fix | `p9` (defect check FD, confirmation FQ) |

Round letters label the evidence directories. Code excerpts keep the source's own comments, including these codes.

**Case provenance.** In the first comparison (100 contexts), 66 learner messages were written by the coding agent, 18 by us, and 16 are benchmark items. In every later round every learner message came from the same agent, written without seeing the code, the earlier cases or any result (in round K the developer had seen six of the 80 before the run, which its protocol discloses). Each file was used for one round and then treated as a development set, never as evidence of confirmation. Their SHA-256 hashes are in `reports/EDUMAS3_M28/DATASET_AND_BASELINE_REGISTRY.md` and checked at run time; the files themselves are not distributed. The learners are synthetic: histories rebuilt deterministically by `src/edumas/bench/m28*.py`. The benchmark items are eight science items from SciBench and eight tutoring-mistake items from MRBench V2's MathDial part (benchmark text stays local; hashes only). Replies were graded by the same agent with arm labels removed and identical replies shown once.

**Run records.** Answer correctness: register D7 in `reports/EDUMAS3_M28/FINAL_ENGINEERING_DECISION_REGISTER.md` and `reports/EDUMAS3_M27/`. The 16-failure decomposition: `reports/EDUMAS3_M28/PEDAGOGICAL_FAILURE_TAXONOMY.md`. The 40 selection cases: `reports/EDUMAS3_M28/PEDAGOGICAL_SELECTION_RESULTS.md`. The 100-context comparison: `evidence/m28/i/`. Rounds K to O: `evidence/m28/{k,l,m,n,o}/` with `M28_1_RESULT.md`, `M28_1B_RESULT.md`, `M28_2_RESULT.md`, `M28_2B_RESULT.md`. The direct-explanation defect: `reports/EDUMAS3_M28/DIRECT_EXPLANATION_DEFECT_REPORT.md`, `evidence/m28/o/`. The fix and its confirmation: `tests/test_m28f_p9.py`, `evidence/m28/fd/`, `evidence/m28/q/`, `reports/EDUMAS3_M28/FINAL_DEFECT_QUALIFICATION_RESULTS.md`.

**Reproduce.**

```bash
python scripts/m28/reproduce_analyses.py      # re-runs every analysis on the committed rows and judgments and compares it with the committed analysis.json
python scripts/m28/figures.py --check          # the three figures above, regenerated from evidence/m28/
python -m pytest -q tests/test_m28f_p9.py tests/test_depth_preference_reaches_the_prompt.py        # the defect reproducer and the fix's behaviour
python scripts/m28/verify_excerpts.py          # every code excerpt in this article is an exact slice of the source
```

`reproduce_analyses.py` prints REPRODUCED, DIFFERENT or SKIPPED (with the reason) for rounds I, K, L, M, N, O, P, the final defect check and the final confirmation. Seven of the nine need only the repository (rounds K to O, the final defect check and the final confirmation; each reads a table of case labels, group and exercise id, instead of the message files, which are not distributed); in the sanitized release copy the rows of rounds L and M are removed (they quote benchmark text), so five reproduce there. The analyses of rounds I and P also need the public MRBench file at `data/raw/mrbench/MRBench_V2.json`, which is not redistributed, and are skipped without it. A test runs the same comparison in CI and shows that changing one recorded judgment makes a round stop reproducing. This shows that the tables follow from the recorded rows and judgments; it does not show that the judgments were right.

Rerunning an experiment against a live model needs a local OpenAI-compatible server and the message files, which are not distributed, and it would give different replies. `docs/REPRODUCING.md` lists, level by level, what can and cannot be repeated. Evidence: `evidence/m28/{i,k,l,m,n,o,fd}/`.
