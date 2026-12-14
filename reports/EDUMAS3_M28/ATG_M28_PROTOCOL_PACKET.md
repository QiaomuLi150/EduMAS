# EduMAS M28: protocol review request (before any live run)

You are the independent reviewer. Read-only. No model calls. Write your answer to `atg_m28_eval/ATG_M28_PROTOCOL_REVIEW.md` in the original repository directory.

Worktree: `EduMAS_m24wt`, branch `edumas3-m28`. Preserved reference: tag `candidate-edumas3-m27` (4e9cd13).

## Background in three lines
M27's tutor passed only 10 of 24 teaching cases. Analysis (`reports/EDUMAS3_M28/PEDAGOGICAL_FAILURE_TAXONOMY.md`, replay `scripts/m28/replay.py`) says 12 of its 16 failures come from one cause: a help request is recognised only if it uses a few specific words, so the controller chooses a direct explanation.

## Please review
1. **The diagnosis.** Is "confirmed for routing, strongly supported for the reply" justified? Does the counterfactual replay support it?
2. **The interventions** (`src/edumas/edu/instruct.py`, `_progress` in `edu/policy.py`). Is anything tuned to the M26/M27 wording in a way that will not generalise? Is the default (`EDUMAS_PEDAGOGY` unset) truly unchanged?
3. **Protocol M28-P** (`reports/EDUMAS3_M28/PROTOCOL_M28P.md`, cases `src/edumas/bench/m28p.py`): arms fair and matched? Cases independent of development material? Selection rule attainable and not trivially passable? Anything that would favour P2 or P3 unfairly (note P2's text is the same course content every arm has)?
4. **Blind rubric** (`scripts/m28/p_blind_packet.py`): will it catch indirect disclosure without punishing valid alternative teaching?

## Held-out wording for the final confirmation (please write this too)
The final confirmation must use learner messages the developer has never seen. Please write `atg_m28_eval/HELDOUT_MESSAGES.json`, and **do not describe its contents in your review**:

```json
{"help_on_exercise": ["... 40 ways a college student asks for help on the exercise in front of them, without using the words hint or stuck in more than 4"],
 "move_on": ["... 12 ways to ask to move on or get something new"],
 "concept_question": ["... 20 objects: {\"course\": \"phys101\" or \"calc101\", \"question\": \"...\", \"correct_reply_must_say\": \"...\"} for introductory mechanics and calculus"],
 "not_a_request": ["... 10 messages that are chatter or acknowledgements, not requests"]}
```

## Planned final confirmation (for early comment; frozen separately after selection)
About 100 new contexts, four arms: strong prompted tutor; AI-written-profile tutor; the frozen M27 default; the selected candidate. Same curriculum, exercises and hint ladders for every arm. External items (SciBench, MathDial, MRBench) not used before. Same blind rubric. Primary comparisons: selected vs AI-profile tutor, and selected vs frozen default.

## Return
For each of items 1–4: PASS / MODIFY (with the exact change) / BLOCK. Say plainly if you could not verify something.
