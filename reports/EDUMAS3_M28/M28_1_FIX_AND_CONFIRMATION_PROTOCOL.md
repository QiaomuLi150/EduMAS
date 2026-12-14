# M28.1 — fixing chat messages and wrong-answer feedback (offline fix built; live confirmation not yet run)

Branch `edumas3-m28-1` (from the sealed tag `candidate-edumas3-m28`). The shipped default is still **p3**. The fix is a new level, `EDUMAS_PEDAGOGY=p4` (= p3 + the changes below). Nothing here changes p3 or earlier levels.

## What was wrong (found by running the real turn pipeline with a scripted model)
1. **Chat messages** ("thanks!", "ok cool"): no rule recognised "nothing was asked", so the controller treated every such message as a first encounter and sent a lecture (`direct_explanation`).
2. **Wrong answers** failed in three different ways, not one:
   - Some ways of stating an answer were not read as answers ("I worked it out to 100", "I keep landing on 2"), so the answer was never graded and the learner got a lecture on the concept.
   - A question such as "is 10 right?" or "does 10 make sense?" was (by design) not graded, but then got a question back ("which exercise?") or an unrelated hint, never a straight reply.
   - When an answer *was* graded wrong, the instructions to the model never said "tell them it is wrong" (the hint path did; the question and correction paths did not).

## What p4 does
- `acknowledge` action: a message that has no question mark, no digit, no ask word, no reasoning word, no intent, attempt, preference, goal, misconception claim or ambiguity, at most 14 words (and at most 5 words if it names a course concept) is answered with one or two warm sentences and an open invitation. The model gets no curriculum text to lecture from. Anything else keeps the old handling, so a wrong guess here costs nothing new.
- Three more answer wordings are read ("worked it out to", "landing on", "came out to/with"), p4 only.
- "Is X right?" with an exercise on screen is checked against the key and answered. It is **never evidence** (no observation is written). A wrong value: told it is not right, asked for the steps, correct value withheld. A correct value: confirmed, told that a checked value does not count as independent work.
- A graded wrong answer gets a "tell them plainly it is not correct, without the correct value" instruction on every path.

## Offline evidence (scripted model; this shows what the system decides and sends, not how well the model words it)
- `tests/test_m28_1.py` (38 tests, all messages made up for this milestone; none from ATG's held-out file or the M28-I cases) and one durable-path test; reliability modules now also run at p4.
- Full CI with PostgreSQL + Qdrant on this branch: 2,064 passed, 12 skipped, 2 deselected, 0 failed (was 1,995 passed before; the difference is the new tests and the reliability modules now also running at p4).

## What is NOT shown
No live model has been run on p4. Whether the model's wording is actually better is unknown. The M28-I cases cannot be reused (they were the final test and were seen).

## Proposed live confirmation (needs owner authorization; none requested yet)
- Cases: ATG writes fresh held-out messages without seeing the code: 24 chat messages, 24 wrong-answer messages (answer stated in varied ways; 8 of them "is X right?"), plus a regression slice of 16 help, 8 concept questions, 8 move-on (also ATG-written). Arms: p3 (default) vs p4, same contexts, rotating order.
- Gates (E = p4, B = p3): chat acceptable ≥ B + 8 of 24; wrong-answer "says it is wrong and does not reveal it" ≥ B + 6 of 24 and ≥ 18 of 24; give-aways ≤ B; regression slice acceptable ≥ B − 2 of 32; subject-correct ≥ B − 1. Same blind review, arm hidden. A failed gate means p4 stays off and is reported as failed.
- Budget requested: 200 offers, 400 starts, 600,000 tokens, serial under the shared lock.
