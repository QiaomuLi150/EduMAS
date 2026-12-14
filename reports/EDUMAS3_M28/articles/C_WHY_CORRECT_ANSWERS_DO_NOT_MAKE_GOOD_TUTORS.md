# Why correct answers don't make good AI tutors

*We gave our tutor textbooks and a curriculum graph, and its answers stayed correct. Its teaching still failed in a way neither could touch, and the last failure we found was one our own safeguards were built to prevent.*

Written for: engineers building tutoring or coaching agents.

Our tutor is a single language-model agent, a typed record of what each learner has answered and asked for, and a small deterministic controller that decides what kind of help to give: a hint, a prerequisite review, a new exercise. In an earlier round we measured the obvious quality question: are the answers correct? With 60 authored questions and a local 27B model, 54 were correct without any textbook. Adding licensed textbook passages (897 of them, lexical plus dense search, sources shown) gave 54 again; adding prerequisite expansion from the curriculum graph gave 53. Retrieval worked and cited a source in 50 of 60 replies. It did not make answers more correct, because the model already knew introductory material.

So we stopped asking whether the answer was right and asked whether the reply was *teaching*. Everything below is synthetic learners, a coding-agent reviewer, one local model, and no human outcome. It shows how replies read on these cases, not that students learn more.

## One turn, and where it broke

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

The reader decides which act a message is. The controller chooses the move. On the hint route the model words *one selected hint* under a contract, a computation check replaces a reply that sets up the arithmetic with the course author's text, and a value guard removes a stated answer. The red path is the route that, as we later found, had none of those safeguards.

## The failure was in the first step

In a comparison on 60 contexts, 16 failed blind review, and 14 of those were among the 24 cases where a learner needed help. The typical failure: a learner with an exercise open says "I can't see how to do this one, can you help?", has failed the prerequisite three times, and receives a reply ending "…so you multiply 10 N by 3 m". It is correct, and it hands over the exercise.

We expected a weakness in the model, the graph or the prompt. A deterministic replay through the real code with a scripted model found something smaller. We decomposed the 16 failures:

| Cause | Count |
|---|---|
| a help request not recognised, so the default was an explanation | 12 |
| a request to move on not recognised | 1 |
| a help request answered with "an independent check disagreed" | 1 |
| a plain question about another topic deflected | 1 |
| a problem outside the course, "don't just give me the answer" ignored | 1 |

Thirteen of the 16 gave the answer away or left only the last step. Replaying with the correct intent supplied and the history recorded from its reference, the controller chose the right action in **16 of 16** prerequisite cases. The rules were right; the input was wrong. A word list decided whether a message was a help request, and "can you help", "where should I even look first" and "can you get me unstuck" matched nothing:

Controller rule: the hint branch is reached only through the hint intent, and the default is an explanation (`src/edumas/edu/policy.py`):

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

The knowledge graph was irrelevant: its prerequisite edge sat behind the hint branch, which was never taken. Better retrieval, a better graph or a stronger model would not have changed the outcome. Fixing only the reading of the message did.

## Reading the situation, not the vocabulary

We read a message from its situation: it is about the open exercise, it is not an answer, it is not a request for the solution. A bare number is work to check, never a request for help. Plain concept questions are answered before anything else. Unseen exercises come before a re-offered one (`src/edumas/edu/instruct.py`):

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

Then we compared three ways of wording the help the controller selected: the model words it as before; the author's hint text sent as written; or the model words *one selected hint* under a contract, with the author's text as the fall-back when a check finds the reply sets up the computation. The contract applies only to a hint or prerequisite review on a registered exercise whose answer is withheld:

<!-- excerpt: src/edumas/edu/instruct.py#57-59 -->
```python
def contracted(cur, plan) -> bool:
    """A turn whose content is fully determined by the curriculum: a hint or a prerequisite review on a registered exercise."""
    return plan.action in CONTRACT_ACTIONS and plan.item_id in cur.items and bool(plan.withhold_answer) and "learner_asks_to_move_on" not in plan.reasons      # a move-on decision has its own wording
```

and its output check is deliberately simple and lexical:

<!-- excerpt: src/edumas/edu/instruct.py#102-111 -->
```python
def sets_up_computation(reply: str, item_prompt: str) -> bool:
    """P3's output check: does the reply combine numbers, or tell the learner to operate on the exercise's numbers? Quoting the exercise is allowed. A runtime check only; the evaluation uses blind review, never this."""
    givens = set(_NUM.findall(item_prompt)); flat_prompt = _flat(item_prompt)
    for sentence in re.split(r"(?<=[.!?:])\s+|\n+", reply or ""):
        for m in _BINARY.finditer(sentence):
            if _flat(m.group(0)) not in flat_prompt: return True
        if _OPERATE.search(sentence):
            used = [n for n in _NUM.findall(sentence) if n in givens]
            if used: return True
    return False
```

On 40 selection cases the old default produced 15 of 34 acceptable teaching replies and gave the answer away in 14 of 26 help cases. The situational reading with contract wording produced 31 of 34 and 1 of 26. Author text alone was safe but ignored the learner's stated style in 16 of 18 cases, which is why we did not ship it.

## The test we should have run first

Selection on our own cases proves little, because we wrote both the fix and the cases. For the final comparison, an independent reviewer who had not read the code wrote 66 messages: 30 ways to ask for help, 10 to ask to move on, 16 concept questions, 10 chat messages. We never read them, and the loader checked their hash. Four systems answered 100 contexts each: a strong prompted tutor with no memory, the same prompt with an AI-written learner profile, the previous default, and the new setting (`p3`). Another blind pass scored the replies.

![Acceptable teaching replies](figures/c_teaching.svg)
![Answers given away](figures/c_giveaways.svg)

| | prompted | AI profile | old default | `p3` |
|---|---|---|---|---|
| Acceptable teaching replies (of 66) | 46 | 40 | 40 | 55 |
| Answers given away when help was wanted (of 48) | 6 | 11 | 17 | 4 |
| Help requests sent to a hint or review (of 30) | 0 | 0 | 7 | 26 |

Two results we did not expect. The AI-profile tutor was no better than the prompted one and gave the answer away more often. And the strong prompted tutor was close to the new setting: 46 against 55, with the paired interval for the difference touching zero. We cannot say the engineering beats a good prompt. We can say it gave the answer away less and followed the stated structure more reliably. The 26 of 30 routing on wording written without seeing the code is the strongest evidence that the fix is not tuned to our own phrases.

## What was still wrong, and the next three rounds

The `p3` setting followed the learner's stated style in 25 of 50 replies against 35 for the old default; a wrong answer was acceptable in 3 of 8 against 6 of 8 for the prompted tutors; and messages that ask nothing ("ok", "back now") were unacceptable in all ten, because the controller had no "nothing was asked" branch. We fixed the last two in three rounds, each on a new message file written by the same reviewer and each against gates fixed beforehand. The first two failed and were not adopted: the wrong-answer fix (`p4`) read too few ways of stating an answer (13 of 24 against a bar of 18), and then the next version (`p5`) took four real requests for chat (the regression slice fell from 27 to 24). The third (`p6`, which became the default) passed all seven gates: chat acknowledged acceptably 0 → 20 of 24, a wrong answer told plainly that it was not right 1 → 20 of 24, the regression slice unchanged at 27 of 32. Four of 24 in each group were still not handled as intended. These numbers are against `p3`, on a different cohort from the table above, and are not a before-and-after of the 55 of 66.

Style was a different story. A first fix (`p7`, round N) made the learner's stated style a concrete form in the contract and did not change style-following at all (24 of 40 in both systems): on "equation first" learners it went from 4 to 8 of 8, but our "solved example" form made the model write analogies, and those learners went from 4 of 6 to 0. A second fix (`p8`, round O) quoted the learner's own words and repaired the example form, and raised style-following from 25 to 33 of 40, with help messages answered by a pleasantry falling from 5 to 1. It failed its give-away gate (6 of 40 against a limit of 4) and was not adopted.

## The last defect: the safeguard that was not there

The second style fix is why we found the last bug. Of the contexts it sent to the explain-the-concept route, 6 of 7 gave the answer away; at the shipped default the same route gave it away in all 3 of its uses. All were statements of difficulty about the open exercise with no question mark and no ask word: being frozen, out of one's depth, not knowing where to begin.

![Where the answer was given away, by route](figures/c_routes_round_o.svg)

The hint route was sound (0 of 32 given away at the second fix, 1 of 32 at the default). The failing route was a different code path. A direct explanation of a protected exercise had no contract, no computation check and no author-text fallback; its prompt said only "do not state the final value". And the guard that does exist is precise by design, because it is shared with the scorer: it removes a *stated* value, and for a protected zero only a zero asserted for a named quantity (`src/edumas/edu/leak.py`):

<!-- excerpt: src/edumas/edu/leak.py#14-15 -->
```python
    if answer == 0:
        return r"(?i)(?:acceleration|force|work|net force)\s*(?:is|=|equals|of|must be|would be|will be)\s*(?:exactly\s*)?(?:0|zero)\b|(?:^|[\s(])0\s*(?:" + u + r")|\bno (?:net )?(?:force|acceleration|work) (?:at all|acts)\b"
```

so a reply that stops one step short, or says "does no work", passes. In the run it acted on 2 of the 10 direct-explanation replies and a reviewer still judged both as disclosing. The defect had two origins, before generation (the prompt) and after it (no check), and fixing one would have left the other.

We built one minimal candidate (`p9`) from the sealed baseline, reusing the existing contract, hints and fallback, with no new model call and no new verifier. A remark about an open exercise that carries no recognised act is read as a request for help:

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

and the direct-explanation route gets the contract's two rules and the computation check. A conceptual question during an exercise still gets an explanation. Offline, a reproducer that fails on the original and passes on the candidate, a differential run showing identical behaviour to the sealed source on 120 scripted scenarios at the old levels, and a development replay in which all three known cases take the hint route. The check is lexical and we do not claim it prevents indirect disclosure: it misses a result put in words, a step described without numbers, an implicit product.

## What the fresh cohort showed

We then ran the candidate against the shipped default on 40 fresh contexts, written by the independent reviewer without sight of the code or any result, with the replies judged blind. Eight of the nine gates we had fixed in advance held. The ninth could not be assessed. It asked, of the help contexts where the shipped default took the direct-explanation route, whether the candidate sent at least 80% of them to the hint route, and it needs at least three such contexts. The reviewer's wording produced one. That one went to the hint route and its reply did not give the answer away. Two further direct-explanation replies, one to a conceptual question and one to a wrong-answer message, lost the sentences that set up the computation and stopped disclosing. In all, the shipped default gave the answer away in 4 replies and the candidate in 1, a hint-route reply that both versions give away and that this fix does not claim to prevent. Nothing else moved the wrong way: false confirmations of a wrong value 0 against 0, requested full solutions given 2 of 6 against 2 of 6, tokens 99% and median latency 117% of the default's.

By the rule written in advance, the candidate became the default, and we labelled it "defect not exercised live". What supports it is the scripted reproducer, the replay of the three known cases and one fresh context, not a measured improvement. With 40 contexts per arm the two gains (one more acceptable help reply, two more acceptable replies overall) have intervals that touch zero, and the cohort says nothing about how often the defect happens with real students: it appeared in 1 of 16 help messages here. Both versions also leave problems alone: only 2 of 6 requests for a full solution received one, and about half of the concept questions asked during an exercise were not judged acceptable.

## What to take from it

1. **Measure whether the reply teaches, not only whether it is right.** Our factual answers were fine throughout; the blind pass on teaching found the problem.
2. **Replay before redesigning.** A scripted-model replay of the real code, forcing one input at a time, localised the failure to one function in an afternoon. We had three bigger designs on the table.
3. **Put held-out wording in someone else's hands**, and use a new file every round: the fix's own test cases will always look like the fix.
4. **Keep the decision rule separate from the wording.** The controller made the move and the model only phrased it, so when the move was wrong we could see exactly where.
5. **Audit the routes you did not change.** Every safeguard we built attached to one route; a nearby route quietly lacked all of them. List what protects each path.
6. **Report the weaknesses next to the win,** and let a failed gate stay failed. Four of our five follow-up fixes did not pass.
7. **A confirmation that cannot see the defect confirms only that nothing else broke.** Our fresh cohort showed the defect once in 16 help messages, so the gate that asks for an improvement could not run. Decide in advance what you will do then, and put the label on the result.

## Where the cases came from

In the first comparison (100 contexts), 66 learner messages were written by an independent reviewer (a coding agent called ATG) who had not seen the code, 18 by us, and 16 are benchmark items. In every later round every learner message came from the reviewer, written without seeing the code, the earlier cases or any result (in round K the developer had seen six of the 80 before the run, which its protocol discloses). Each file was used for one round and then treated as a development set, never as evidence of confirmation. Their SHA-256 hashes are recorded in `reports/EDUMAS3_M28/DATASET_AND_BASELINE_REGISTRY.md` and checked at run time, and the files themselves are not distributed. The learners are synthetic: histories rebuilt deterministically by `src/edumas/bench/m28*.py`. The exercises, hint ladders and keys (15 concepts, 61 exercises) are ours and have not been reviewed by an educator. The benchmark items are eight science items from SciBench and eight tutoring-mistake items from MRBench V2's MathDial part (benchmark text stays local; hashes only). Replies were judged blind by the same reviewer, with arm labels removed and identical replies shown once. No human has used the system.

## Limits

Synthetic learners, a coding-agent reviewer, one 27B model, one run per comparison, and 40 to 100 contexts per comparison: intervals are wide and nothing shows equivalence. The last confirmation could not assess its improvement gate. No educator has reviewed the course content. Style-following remains an open weakness, and some statements of difficulty are still answered with a pleasantry. The final system does not guarantee educational correctness.

**Related.** Article B (`B_THE_ECONOMICS_OF_PERSISTENT_AGENT_INTELLIGENCE.md`) is the economics of the learner record this tutor uses; Article A (`A_WHEN_AGENT_CHECKPOINTS_GO_STALE.md`) is how its turns are resumed safely.

## Reproduce

```bash
python scripts/m28/reproduce_analyses.py      # re-runs every analysis on the committed rows and judgments and compares it with the committed analysis.json
python scripts/m28/figures.py --check          # the three figures above, regenerated from evidence/m28/
python -m pytest -q tests/test_m28f_p9.py tests/test_depth_preference_reaches_the_prompt.py        # the defect reproducer and the candidate's behaviour
python scripts/m28/verify_excerpts.py          # every code excerpt in this article is an exact slice of the source
```

`reproduce_analyses.py` prints REPRODUCED, DIFFERENT or SKIPPED (with the reason) for rounds I, K, L, M, N, O, P, the final defect check and the final confirmation. Seven of the nine need only the repository (rounds K to O, the final defect check and the final confirmation; each reads a table of case labels, group and exercise id, instead of the reviewer's message files, which are not distributed); in the sanitized release copy the rows of rounds L and M are removed (they quote benchmark text), so five reproduce there. The analyses of rounds I and P also need the public MRBench file at `data/raw/mrbench/MRBench_V2.json`, which is not redistributed, and are skipped without it. A test runs the same comparison in CI and shows that changing one recorded judgment makes a round stop reproducing. This shows that the tables follow from the recorded rows and judgments; it does not show that the judgments were right.

Rerunning an experiment against a live model needs a local OpenAI-compatible server and the reviewer's message files, which are not distributed (their hashes are in `reports/EDUMAS3_M28/DATASET_AND_BASELINE_REGISTRY.md`), and it would give different replies. `docs/REPRODUCING.md` lists, level by level, what can and cannot be repeated. Evidence: `evidence/m28/{i,k,l,m,n,o,fd}/`.
