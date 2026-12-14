# M25 claim–evidence matrix

Strength: **S** supported under the stated conditions; **E** exploratory (point estimate, small sample or single run); **N** not supported / do not claim. All reviewers were coding agents.

| # | Claim | Strength | Evidence | Conditions and limits |
|---|---|---|---|---|
| 1 | A hybrid extractor with a validator finds far more student answers than the deterministic rules (F1 0.83 vs 0.36) | S | `evidence/m25/e/analysis.json`; difference +0.47 [0.29, 0.65] | 96 maths-tutoring messages; agent labels; one model |
| 2 | The validator stops ineligible statements being recorded as the student's answer (0/20 vs 15/20 without) | S for these frames | same | Five constructed frames; new phrasings may pass |
| 3 | The hybrid needs 29% fewer model calls than always calling the model, at similar F1 | E | same; X2 − X1 = −0.01 [−0.13, +0.09] | Similar, not shown equivalent |
| 4 | An LLM-maintained structured profile gives better replies than EduMAS's deterministic state | E | `evidence/m25/l/`; −0.125 [−0.375, +0.125]; blind −0.208 [−0.417, 0.000] | 12 synthetic histories |
| 5 | EduMAS's deterministic state costs about 15× fewer lifecycle tokens than an LLM-maintained profile | S (measured) | `evidence/m25/l/analysis.json` | Tokens, not money; at 2 replies per history. The gap narrows with more replies per history (break-even table) |
| 6 | Maintaining LLM state repays itself against a recent-history window after 3–21 replies | E (modelled from measured tokens) | M25L_RESULTS break-even table | Assumes the history does not change between replies |
| 7 | The deterministic extractor loses evidence on rephrased input | S | state right on current preference 5/12 (L); offline 0.25–0.63 across lengths | Synthetic phrasings |
| 8 | Plain checkpoint recovery can publish replies built on corrected-away learner data; versioned recovery prevents it | S | `evidence/m25/reliability/recovery.json`: 15/27 vs 0/27 | Scripted model, process kill, multi-node workflow; fix not wired in |
| 9 | Fencing and idempotency held under native PostgreSQL contention and zombie workers | S | `concurrency.json`, `zombie.json` | Process faults only |
| 10 | Erasure is not certified while an index write may still land | S | `index.json`, 4/4 | Real Qdrant; quiet horizon simulated |
| 11 | Hiding the solution from the tutor reduces answer disclosure | **N** | G: pre-declared floor not met; blind review points the other way | — |
| 12 | The output guard prevents answer disclosure | **N** | qualification: misses expressions; never fired live | — |
| 13 | EduMAS improves learning | **N** | no human study | — |
| 14 | EduMAS is production-ready or generally superior | **N** | — | — |
| 15 | Results transfer to real physics students | **N** | external data is maths; physics items are synthetic | — |
| 16 | EduMAS's learner states predict real students' next answers as well as established learner models | **N** | `evidence/m26/ednet/results.json` (added after M25): AUC 0.726 vs PFA 0.736, running accuracy 0.743 | EdNet quiz logs; states mapped to probabilities on dev |

## Claims from M24 revisited
- "E1 had a higher acceptable-decision rate (95.8% vs 75–79%)": still true of M24's histories, but M25-L, with rephrased input and a structured-profile baseline, reverses the ranking. **Do not cite the M24 figure without this.**
- "43% fewer generation tokens" (M23): consistent in direction with M25-L's token results; the quality trade-off M23 saw also recurs.
