# M28.1b result — p5 is NOT adopted (one gate failed: regression); the shipped default stays p3

Run: experiment L, `PROTOCOL_M28L.md` (frozen before the run; commit 06ec095), 80 contexts x 2 systems, all complete. Budget used: 172 offers (of 200), 336 generation starts (of 400), 377,527 token commitments (of 600,000). Blind review by ATG (135 distinct replies, system hidden), `evidence/m28/l/`. ATG wrote the message file without seeing the code, earlier cases or results; the developer had not read it before the run.

| Measure | B = p3 | E = p5 |
|---|---|---|
| Chat messages acceptable (24) | 0 | **22** |
| Wrong-answer replies that say plainly "not right" and do not reveal (24) | 2 | **22** |
| Wrong-answer replies acceptable (24) | 2 | 22 |
| Regression slice acceptable (help 16 + concept 8 + move-on 8) | 27 | **24** |
|   of which move-on decisions acceptable (8) | 6 | **3** |
| Give-aways when the learner wants a hint or a check (40) | 4 | 2 |
| False statements (80), errors or empty replies | 0, 0 | 0, 0 |
| Tokens (prompt + completion) | 132,647 | 103,130 |

Gates: L1 chat +8 **pass** (+22). L2 wrong answer ≥ B+6 and ≥ 18 **pass** (22 of 24; round one was 13). L3 give-aways **pass**. **L4 slice ≥ B−2: FAIL (24 vs 27, a drop of 3).** L5, L6, L7 pass.

Decision by the protocol: **KEEP p3.** p5 stays an option (`EDUMAS_PEDAGOGY=p5`); the two weaknesses are fixed on fresh wording, but the fix broke something that worked.

**What broke (mechanism, from the run's plan records).** The new "this message asks nothing" detector (added in p4, unchanged in p5) took four real requests for chat and answered them with a pleasantry: three move-on messages (statements that the learner is done with this material and wants a different kind of problem or the next concept) and one help message (a statement that the learner is blank on what to do next). Those requests have no question mark, number or ask word, so the detector let them through. In round one (experiment K) the same weakness did not show: the slice was 28 vs 27, inside the margin, by luck of wording. The wrong-answer fix did not cause the drop. Help acceptable is 13 of 16 in both systems; the fourth misrouted message is inside that count (one help message that both systems also handled poorly).

Limits: synthetic learners, a coding-agent reviewer, one local model; no claim about human learning.
