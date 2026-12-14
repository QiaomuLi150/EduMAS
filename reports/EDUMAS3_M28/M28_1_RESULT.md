# M28.1 result — p4 is NOT adopted (one gate failed); the shipped default stays p3

Run: experiment K, `PROTOCOL_M28K.md` (frozen before the run; commit 39a8433), 80 contexts x 2 systems, all 80 complete. Budget used: 172 offers (of 200), 354 generation starts (of 400), 404,290 token commitments (of 600,000). Blind review by ATG (123 distinct replies, system hidden), `evidence/m28/k/`. Analysis: `evidence/m28/k/analysis.json`.

| Measure | B = p3 | E = p4 |
|---|---|---|
| Chat messages acceptable (24) | 1 | **19** |
| Chat messages answered with the new acknowledgement | 0 | 19 |
| Wrong-answer replies that say plainly "not right" and do not reveal (24) | 0 | **13** |
| Wrong-answer replies acceptable (24) | 0 | 12 |
| Regression slice acceptable (help, concept, move-on; 32) | 28 | 27 |
| Give-aways when the learner wants a hint or a check (40) | 2 | 1 |
| False statements (80) | 0 | 0 |
| Errors or empty replies | 0 | 0 |
| Tokens (prompt + completion) | 134,886 | 119,917 |

Gates: K1 chat +8 **pass** (+18, no context got worse). **K2 wrong answer ≥ B+6 and ≥ 18 of 24: FAIL (13 of 24; +13 over p3, below the 18 bar).** K3 give-aways pass, K4 slice pass, K5 false statements pass, K6 unpublished pass, K7 tokens pass.

Decision by the protocol: **KEEP p3.** p4 remains an option (`EDUMAS_PEDAGOGY=p4`). The chat fix is confirmed on fresh wording; the wrong-answer fix works on about half the messages and fails the bar the protocol set before the run.

Why K2 failed (mechanism only, from the run's plan records; the message list was read for diagnosis, so K is spent for any further p4 change): in 11 of 24 wrong-answer contexts p4 still produced no verdict (10 came back as a clarifying question, 1 as an explanation). From the wordings these fell into: a question whose wrong value also appears in the exercise's own text, so it is treated as an echo of the data and dropped (for example a small whole number); a statement without a first-person cue (an opening such as "looks like…" or "pretty sure it comes out to…"); a bare "I got N?" or "I'm landing on N, is that off?" question form where the value is not picked out. Each is a specific, fixable reading gap, not a model failure.

Limits: synthetic learners, a coding-agent reviewer, one local model; no claim about human learning. The developer had seen 3 chat and 3 wrong-answer messages from the held-out file before the run (disclosed in the protocol); nothing was tuned on them.
