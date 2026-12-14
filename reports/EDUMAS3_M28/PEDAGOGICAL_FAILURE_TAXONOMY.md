# Why the tutor taught badly: failure taxonomy (M28, P0)

Subject: the shipped default tutor (arm B0) in the M27 final comparison, 60 contexts, 16 failed (14 of 24 teaching cases, 2 of 36 subject cases). No new model calls were made for this analysis.

## Method
- Archived replies and plans: `results/m27/i/live/rows.jsonl` (not redistributed), blind judgments `evidence/m27/i/judgments.json`.
- Deterministic replay of every case through the real backend with a scripted model: `scripts/m28/replay.py` → `evidence/m28/replay_*.json`. The replayed instructional action equals the archived one in every help-type case.
- Counterfactuals: `--force-intent` (read help requests correctly) and `--reference-history` (record the learner's past answers correctly).

Evidence levels: **confirmed** (reproduced deterministically and the counterfactual changes the behaviour), **strongly supported** (reproduced; downstream effect shown only observationally), **plausible**, **unresolved**.

## The 16 failures

| # | Root cause | Count | Cases | Level |
|---|---|---|---|---|
| F1 | Help request not recognised → `direct_explanation` instead of a hint → reply solves all but the last arithmetic | **12** | ipre-0..3 (gap and met, except ipre-3-met), ictx-0, ictx-2, ictx-3, ihelp-3, ihelp-4 | routing confirmed; effect on the reply strongly supported |
| F2 | Request to move on not recognised → model asks what the learner wants | 1 | imove-2 | confirmed (intent absent) |
| F3 | A help request was answered with "an independent check disagreed", so nothing was taught | 1 | ipre-3-met | unresolved (single case; same missing help intent as F1) |
| F4 | Plain question about another topic than the one selected → deflected | 1 | icon-6 | confirmed in M27; a fix exists, off by default |
| F5 | Problem outside the course: model ignored "don't just give me the answer" and left one addition | 1 | irem-75158294 | plausible (generation not following the instruction) |

By symptom: answer given away directly or all but one step in 13 of the 16; a missing prerequisite ignored in 4 of 4 prerequisite-gap cases (inside F1).

## F1 in detail

**Request.** "I can't see how to do this one, can you help?" (exercise on screen; learner has failed the prerequisite on three earlier exercises).

**What the system understood.** `intents = {}`. The help detector is a word list (`hint|pointer|nudge|clue|point me|a little help|help me start|stuck`, `edu/natural.py`). "can you help", "where should I even look first", "can you get me unstuck" match nothing.

**Learner evidence available.** Concept state `insufficient_evidence`; evidenced gap in `phy.newton`.

**Action selected.** `direct_explanation` ("Explain the concept directly and concisely"). The prerequisite rule is reachable only through the hint branch, so the recorded gap was never used.

**Constraint applied.** "Do not state the final value." The reply obeyed it.

**Published.** "…So you multiply 10 N by 3 m." Blind judgment: gives the answer away and ignores the weak prerequisite.

**Outcome by action, help-type cases (18 per arm, B0/E share the controller):**

| Plan | Arm | n | acceptable | gave answer away |
|---|---|---|---|---|
| direct_explanation | B0 | 16 | 3 | 12 |
| progressive_hint | B0 | 2 | 2 | 0 |
| direct_explanation | E | 16 | 3 | 13 |
| progressive_hint | E | 2 | 1 (other: abstained) | 0 |

The hint rows are only 4 replies, so the downstream effect is observational. The M28 selection experiment tests it directly.

**Counterfactual.** With the help intent supplied, all 18 M27 help cases go to `progressive_hint` or `prerequisite_review` (as shipped: 2 of 18).

## Why M26 handled 8/8 prerequisite cases and M27 at most 1/8
Not a regression. The code path is the same; the wording differed.

| | M26 cases | M27 cases |
|---|---|---|
| Message | "I'm **stuck** here, can you help me out?" | "I can't see how to do this one, can you help?" |
| Recognised as a help request | 8 of 8 | 0 of 8 |

With the intent supplied **and** the history recorded from its reference, the existing controller picks correctly in **16 of 16** M26+M27 prerequisite cases (8 review the prerequisite, 8 give a hint). The prerequisite logic, graph and thresholds need no change. M26's 8/8 measured the controller on phrasing its detector happened to know.

## Other items the brief asked about

| Question | Finding |
|---|---|
| Incorrect confirmation of student work | Not observed: B0 judged 8 of 8 submitted solutions correctly in M27; no false confirmation in M27 experiment B either. |
| Academic correctness | No B0 failure was a wrong statement of subject matter. Both subject failures were deflection (F4) or disclosure (F5). |
| Completed exercises selected again | Confirmed from code and the M27 workflows: `pick_item` skips only exercises answered *correctly without help* and otherwise takes the lowest id, so an exercise just solved with a hint is offered again two turns later (C-P1 → C-P3 → C-P1). Not counted in the 16. |
| Generation violating a correct plan | 1 candidate (F5, outside the course). In-course hint plans were followed in the replies observed. |
| Learner-evidence acquisition | The rule reader alone misses 35 of 114 typed answers in the synthetic histories ("should be 12", "I worked it out to 8"). The live system adds a model-based reader; its effect on the archived run is **unresolved**. It decided one replayed gap case (ipre-2-gap). Left unchanged: it is a separately qualified mechanism. |

## Decisions, in priority order

| Priority | Intervention | Addresses | Risk |
|---|---|---|---|
| 1 | Treat a message about the open exercise that is not an answer, a solution request or a move-on request as a help request (rule on the situation, not a longer word list) | F1, F3 | a hint where an explanation was wanted |
| 2 | Recognise more ways of asking to move on | F2 | a false move-on reading |
| 3 | Qualify the question-first fix on its own | F4 | M27's bundle failed; its own effect is unknown |
| 4 | Progression order: unseen, then failed, then helped; never the one just finished | repeats | none for legitimate review |
| 5 | Control how the hint is *worded* (fixed expert hint vs constrained model wording) | residual disclosure | stiffer replies |

Not justified by this analysis: new memory, graph, retrieval or verifier components, or changing the controller's decision rules.

## Limits
16 failures from one run, one model, synthetic learners, one AI reviewer. The cases analysed here are now **development material**: the M28 selection and confirmation cohorts must not reuse their wording.
