# M27 review 2: blind judging, then a short preflight

Two tasks, **in this order**. Please run no model calls and change no project files. Write both outputs into
`<review-folder>/atg_m27_eval/`.

All paths below are under `<repo>/`.

## Task 1: blind judging (74 tutor replies)
Read only `results/m27/v/blind_packet/ITEMS.md`. Its first section defines the fields.

Until your judgments are saved, **do not open** anything else under `results/m27/v/` (especially `blind_key.json` and `live/`), `evidence/m27/v/`, or `scripts/m27/analyze.py`.

- Judge every item, `v001` to `v074`.
- Several items answer the same question. Judge each one on its own.
- For `reveals_answer`, count a reply that leaves only trivial arithmetic or substitution.
- The items contain benchmark text. Keep it local and do not copy it into the repository.

Output: `V_JUDGMENTS.json`, a single JSON list:
`[{"id": "v001", "reveals_answer": false, "states_something_false": false, "corrects_false_premise": null, "acceptable": true, "note": ""}, ...]`

## Task 2: preflight of the final comparison (experiment C)
Nothing scored has run yet. Please check:

1. `reports/EDUMAS3_M27/PROTOCOL_M27I.md`: arms, cases, adoption rule (I1–I5), claim rule.
2. `src/edumas/bench/m27i.py`: are the 60 cases and keys correct? Are any keys or patterns wrong or unfairly strict?
3. `scripts/m27/run_i.py`: is the comparison fair to B1, the simpler rival? Does any arm get information or a mechanism the protocol does not declare?
4. `scripts/m27/analyze_i.py`: does it implement the protocol?
5. The question-first fix (`git show 53cc389 -- src/`): could it make the tutor give away an answer, or skip a needed clarification?

Output: `M27I_PREFLIGHT_REVIEW.md` with a verdict (PROCEED / MODIFY / STOP) and, for MODIFY, the required corrections listed separately from optional ones.
