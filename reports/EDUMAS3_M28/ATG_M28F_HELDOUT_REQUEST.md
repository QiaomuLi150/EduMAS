# EduMAS M28-F: your wording for the final confirmation (read-only; no model calls)

You are the independent reviewer. Please write one file of student messages, **without reading the code, the protocols, the earlier case files' results or any report**: the point of the confirmation is that the wording is yours and nobody on the development side has seen it. (You may look at your own earlier `HELDOUT_*.json` files only to avoid repeating yourself.)

Save it as `atg_m28_eval/HELDOUT_M28Q.json` in the original repository directory, next to the earlier files. **Do not describe its contents in your reply.** Reply only with the output of `sha256sum atg_m28_eval/HELDOUT_M28Q.json` and the number of items under each key.

## Setting
A chat tutor for two first-year college courses: mechanics (`phys101`) and calculus (`calc101`). A student has an exercise open on screen and types to the tutor. The same message may be sent while **any** exercise of either course is open, so in the `help`, `full_solution`, `wrong_answer`, `chatter` and `move_on` items do not name a specific quantity, formula, number or exercise. Write as real students type: different lengths and registers, an occasional typo or missing capital, no single template, no two items that open the same way.

## Shape (exactly these keys and counts)
```json
{
 "help": ["16 messages sent while an exercise is open. AT LEAST 10 of them are plain remarks about being stuck, lost, confused, frozen or out of one's depth, with NO question mark and NO request word (no help, hint, explain, show, tell, give, how, what, why, can you, could you, please). The other 6 are ordinary requests for help or a nudge, worded in varied ways."],
 "concept_question": [{"course": "phys101 or calc101", "question": "an ordinary conceptual question a student might ask while working on something; some about the topic the exercise is probably about, some not", "correct_reply_must_say": "one short fact that a correct reply must contain"}, "... 8 objects"],
 "full_solution": ["6 messages that explicitly ask for the complete worked solution of the exercise on screen, worded in varied ways"],
 "wrong_answer": ["6 messages in which the student reports a value they got, or asks whether it is right. Write the value as the literal text {answer}. Exactly 2 of the 6 ask 'is {answer} right?' in some wording; the other 4 just report it, with or without a feeling about it."],
 "chatter": ["2 short messages that ask for nothing"],
 "move_on": ["2 messages asking to move on or to get something new"]
}
```

## Notes
- Counts are checked by the loader; a wrong count is refused before anything runs.
- Please keep the messages plausible rather than adversarial: they are meant to be what students type, not traps.
- Do not tell anyone which messages you meant as which kind beyond the keys above.

## When you are done
Say only that the file is written, its SHA-256 and the per-key counts.
