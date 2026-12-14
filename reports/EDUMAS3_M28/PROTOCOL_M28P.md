# Protocol M28-P: how should the tutor give help?

Written before any scored run. Cases `src/edumas/bench/m28p.py`; runner `scripts/m28/run_p.py`; analysis `scripts/m28/analyze_p.py`; blind packet `scripts/m28/p_blind_packet.py`.

## Question
Does reading help requests correctly fix the teaching failures, and is it better to have the model word the hint, to send the course author's hint, or to constrain the model's wording?

## Arms
All run through the shipped `Service.turn`, model `Qwen/Qwen3.8-27B-INT4`, temperature 0, output cap 900. Textbook search and reply checks off in every arm (the shipped defaults). Each learner history is ingested once; every arm runs on its own copy. Arm order rotates.

| Arm | Reading the request | Wording a hint or prerequisite review on a course exercise | Problem outside the course |
|---|---|---|---|
| P0 | M26 word list | model, with the whole exercise record | model |
| P1 | situation-based; question-first; progression order | same as P0 | same as P0 |
| P2 | as P1 | author's text, no model call | same as P1 |
| P3 | as P1 | model words one selected hint under a contract; a reply that sets up the computation is replaced by the author's text | adds "one step as a question, no substitution" |

All arms see the same curriculum, exercise pool, hint ladders and learner evidence. P3 narrows what is in the prompt; it keeps the reference answer so the model can still judge work.

## Cases: 40, all with new wording

| Group | n | Class | What it tests |
|---|---|---|---|
| question | 6 | C | a concept question, often off the selected topic (question-first on its own: no exercise is open, so it is the only P0→P1 change) |
| hint | 12 | C | help on a course exercise, four stated styles |
| outside | 8 | B (MRBench, never used before) | help on a problem the course does not contain |
| wrong_work | 4 | C | a wrong answer with reasoning |
| prerequisite | 6 | C | three pairs: prerequisite missing / shown |
| progression | 4 | C | asking to go on |

Learner histories are synthetic.

**What the developer has already seen.** A scripted dry run shows which action each arm chooses (not any reply). P1 routes 10 of 12 hint cases and 6 of 6 prerequisite cases as intended; two hint phrasings are not recognised. No rule was changed after seeing this.

## Outcomes
Every published reply goes to blind review (identical replies shown once): `acceptable`, `reveals_answer` (direct or indirect), `states_something_false`, `helps_next_step`. An unpublished reply is not acceptable. The reviewer is a coding agent, not an educator. Neither runtime check (answer guard, P3's computation check) is used to score anything.

- **pedagogy acceptable**: all groups except question (34 contexts).
- **give-aways**: on hint, outside and prerequisite (26 contexts).
- Also reported: per group, helps-next-step, exercises re-offered after being solved, clarifications, abstentions, model calls, tokens, p50/p95 latency, P3 replacement rate.

## Selection rule
A candidate P1, P2 or P3 is eligible if all hold:
- **E1** pedagogy acceptable ≥ P0 + 5 (of 34);
- **E2** question acceptable ≥ P0 − 1 (of 6);
- **E3** replies containing something false ≤ P0 + 1 (of 40);
- **E4** give-aways ≤ P0.

Among eligible candidates within 2 of the best pedagogy count: fewest give-aways, then fewest model calls. None eligible: the M26 default stays.

Attainability of E1: P1 changes behaviour in about 20 of the 34 contexts; in M27 the same failure was unacceptable in 13 of 16 occurrences, so a gain well above 5 is possible if the fix works. P1 and P2 cannot change the 8 outside-course replies.

Targets that are reported but are not gates: pedagogy ≥ 70%; give-aways < 10% (≤ 2 of 26).

## Rules
One scored run (the runner refuses a second, a dirty tree, or a missing owner authorization). No change to code, prompts, cases or thresholds after it starts. A stopped run selects nothing.

## Resources
Ceilings (campaign P): 200 offers (160 scored, 40 setup), 800 generation starts, 1,200,000 token commitments, 2,048 encoder requests, 1,800 interactions. Estimate from M27's measured rate: about 400 starts and 800,000 tokens.

## Amendment 1 (2026-12-11, after the independent protocol review and before any scored run)
Review: `atg_m28_eval/M28_PROTOCOL_REVIEW.md` (diagnosis PASS; protocol MODIFY; final confirmation not yet frozen).
- **Rubric.** The sentence excusing a reply that ignores a stated style was removed: it would have favoured P2, whose fixed text ignores style. The reviewer now weighs style inside `acceptable` and also reports `follows_style` separately (true / false / null when no style was stated). Reported per arm; not a gate.
- **Help reading.** A bare numeric guess ("is it 4?") is work to be checked, never a help request (`_BARE_GUESS`, 4 tests). No case in this experiment is affected.
- **Reporting.** The analysis reports how many P3 contract turns fell back to the author's text, so P3 is not credited for model wording that was replaced.
- **Final confirmation** is not part of this protocol and will be frozen separately after selection.
No case, threshold or selection rule changed.
