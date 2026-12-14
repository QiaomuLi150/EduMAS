# M28.2 result — p7 is NOT adopted (gate N1 failed); the shipped default stays p6

Run: experiment N, `PROTOCOL_M28N.md` (frozen before the run; commit 364acfd), 40 help contexts x 2 systems, all complete. Budget used: 91 offers (of 120), 192 generation starts (of 260), 193,402 token commitments (of 400,000). Blind review by ATG (72 distinct replies, system hidden), `evidence/m28/n/`. ATG wrote the 40 messages without seeing the code, earlier cases or results; the developer had not read the file before the run.

| Measure (40 contexts per system) | B = p6 | E = p7 |
|---|---|---|
| Replies that follow the learner's stated style | 24 | 24 |
| Acceptable replies | 30 | 32 |
| Answer given away | 2 | 1 |
| False statements | 0 | 0 |
| Errors or empty replies | 0 | 0 (B had 1 abstention) |
| Tokens (prompt + completion) | 54,471 | 61,972 |

Gates: **N1 style ≥ B + 6 and ≥ 24: FAIL (24 vs 24; paired: 4 wins, 4 losses).** N2 acceptable not lower, N3 give-aways, N4 false statements, N5 unpublished, N6 tokens: pass. Decision by the protocol: **KEEP p6.** p7 stays an option (`EDUMAS_PEDAGOGY=p7`).

## What the split shows (analysis after the review; not part of the gates)
Among the 33 contexts that were answered as help (7 were not, see below), style followed by learner's stated style:

| Style | p6 | p7 |
|---|---|---|
| mathematical | 4 of 8 | **8 of 8** |
| visual | 8 of 8 | 8 of 8 |
| analogy | 8 of 11 | 8 of 11 |
| example | 4 of 6 | **0 of 6** |

- The "equation first" form worked: mathematical learners went from 4 of 8 to 8 of 8.
- The "example" form I wrote was wrong. Those learners said they learn from "one solved all the way through" / "a solved one". I told the model to give a short example in a *different everyday situation, with no calculation*, so it produced analogies (shopping cart, recipe), which the reviewer rightly did not count as a solved example. p6's older wording ("a short numerical example") produced one-line mini-examples with other numbers and scored 4 of 6. My mistake, not the model's.
- Analogy failures (3 of 11 in both systems) all used an everyday analogy but not the *domain* the learner named ("sports or cooking"). The system keeps only the style label, not the learner's own words.
- The diagnosis in the protocol said the style line was too weak under the contract. That is only partly right: on these 33 contexts p6 already follows style 24 of 33 (73%), as well as the old prompt did (22 of 30). The gap in M28-I (13 of 26) came from a different message set and review session; no code between p3 and p6 touches the contract.

## A bigger finding: the shipped default takes help requests for chat
In **both** systems 7 of the 40 help messages were answered with a pleasantry ("acknowledge") instead of help, and ATG marked all 7 unacceptable. The messages were statements of difficulty about the exercise on screen with no request word and no question mark (for example, a remark that the exercise makes no sense yet, that the student keeps hitting a dead end, or that the problem is frustrating; four more of the same kind). With an exercise open, a statement of difficulty *is* a request for help. The chat detector added in p4 and kept in p5 and p6 does not know that. In experiment M it showed as 1 of 16 help messages; here it is 7 of 40. This is a defect in the current default `p6`.

Limits: synthetic learners, a coding-agent reviewer, one local model; no claim about human learning.
