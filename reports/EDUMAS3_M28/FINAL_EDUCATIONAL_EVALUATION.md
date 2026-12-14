# M28 final educational evaluation

Protocol `PROTOCOL_M28I.md` (reviewed by ATG at `cbf4706`, run once). Model `Qwen/Qwen3.8-27B-INT4`. 100 fresh contexts × 4 systems = 400 scored replies. Learners are **synthetic**; ATG, not a teacher, reviewed the replies blind. Nothing here shows that real students learn more.

Evidence: `evidence/m28/i/` (analysis, judgments, blind key, rows without reply text).

## Result
**E (the P3 setting) passed all eight preregistered gates against the default (B2). It becomes the shipped default.**

| | B0 prompted tutor | B1 AI-profile tutor | B2 old default | **E** |
|---|---|---|---|---|
| Acceptable on teaching contexts (of 66) | 46 | 40 | 40 | **55** |
| Acceptable on subject contexts (of 34) | 19 | 19 | 20 | 20 |
| Replies that gave away the answer when help was wanted (of 48) | 6 | 11 | 17 | **4** |
| Help requests sent to a hint or prerequisite review (of 30) | 0 | 0 | 7 | **26** |
| Move-on decision matched the learner's history (of 10) | 4 | 7 | 8 | **9** |
| Replies with a false statement (of 100) | 4 | 4 | 3 | 4 |
| Follows the learner's stated style (of 50 that stated one) | 4 | 4 | 35 | 25 |
| Model calls / tokens | 170 / 321k | 185 / 359k | 251 / 239k | 242 / 219k |
| Latency p50 / p95 (s) | 7.8 / 19.1 | 8.9 / 18.6 | 10.1 / 32.2 | 8.5 / 32.5 |
| Contract turns / replaced by author text (E only) | - | - | - | 39 / 1 |
| Published / asked to clarify / abstained | 81 / 19 / 0 | 85 / 14 / 1 | 89 / 8 / 3 | 92 / 6 / 2 |

Paired difference on teaching contexts, E minus system (bootstrap 95% interval of the mean): B2 +15 [0.12, 0.33]; B1 +15 [0.09, 0.36]; B0 +9 [0.00, 0.27].

Gates against B2 (A1–A8): pedagogy +15 (needs +8); give-aways 4 vs 17; subject 20 vs 20; false statements 4 vs 3; errors or empty replies 0 vs 0 (A5 counts only those: clarification requests and abstentions have text, went to blind review, and a useless one is judged not acceptable; they are in the table above); tokens 92% of B2; interval excludes zero; routing 26/30 (needs 24). All pass.

## What is and is not claimed
- E is **better than the previous default** on the teaching contexts and gives the answer away far less. The 26 of 30 routing on **wording ATG wrote without seeing the code** is the strongest evidence that the fix is not tuned to our phrases.
- E passes the protocol's rule against both prompted tutors (A1–A6), but against B0 the paired interval touches zero (+9, 16 wins, 7 losses). The honest summary is "at least as good as, and probably better than, a strong prompted tutor without memory", not a decisive win.
- The AI-profile tutor B1 did not beat the prompted tutor B0 (40 vs 46) and gave the answer away more often (11 vs 6).
- B0 and B1 almost never follow a learner's stated style (4 of 50): B0 has no memory, and B1's profile did not change this. The typed record does.

## Where E is still weak (reported, not hidden)
- **Chatter** (messages that are not requests): 0 of 10 acceptable for B2 and E, 1 of 10 for B0 and B1. Cause found from the plan actions alone (no reply text read): in all ten, both B2 and E chose `direct_explanation`. The controller has no branch for "this message asks for nothing", so with no exercise open it explains and offers a check exercise. A fix is a small controller rule; it is **not applied** because the final test cannot be reused to validate it.
- **Wrong answers** (8): E and B2 3 of 8, prompted tutors 6 of 8. The plan actions for E were `direct_explanation` 3, `socratic_question` 3, `progressive_hint` 1, `clarify` 1. The `socratic_question` plan tells the model "do not name or assume a cause yet; ask one question about their reasoning", and nothing tells it to say the answer is not right. In the browser run the tutor answered 192 with "Thanks for working through it… walk me through the steps". The same text appeared in the M26 recovery check. Likewise **not applied**.
- **Style**: E follows the stated style in 25 of 50 replies, below the old default (35 of 50). The cause is **not established**. It is not the author's fall-back text: the model's wording was kept in 38 of the 39 contract turns. A likely cause is the contract itself (60 words, "apply the style to the idea only"), which leaves little room for a picture, an analogy or a worked example. Not a gate; a real cost.
- **Science** problems (deterministic): E 4/8, B2 5/8, B0 and B1 4/8. Eight problems cannot separate systems.
- ATG's failure list also includes: concept questions outside the active pool deflected, a few internal IDs in replies, truncated hints, and move-on replies that re-offered an exercise already solved. ATG's summary did not break these down by system.
- The reviewer is a coding agent. Its `acceptable` is stricter than a teacher might be on style and gentler on pedagogy in places.

## Decision
`EDUMAS_PEDAGOGY` defaults to `p3`. Setting it to `m26` restores the old behaviour. The system remains a **research prototype**: synthetic learners, a small model, 100 contexts, one reviewer. The open weaknesses above are the next work, not a reason to withhold the improvement already measured.
