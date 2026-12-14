# Claims and evidence (adds to and updates the M25 matrix)

**S** supported under the stated conditions · **E** exploratory (small sample or single run) · **N** not supported, do not claim. All reviewers were coding agents. Paths are under `evidence/`.

| # | Claim | Strength | Evidence | Limits |
|---|---|---|---|---|
| 1 | On controlled personalisation cases EduMAS gives more acceptable replies than a tutor with an AI-written profile (24/29 vs 16/29; blind 19/25 vs 8/25) | **E** | `m26f/i/analysis.json` (+0.28 [+0.10, +0.45]), `blind_analysis.json` (+0.44 [+0.20, +0.68]) | 25–29 synthetic cases, one model, one run, cases written by the developer |
| 2 | EduMAS follows a stated style preference more reliably (blind 9/9 vs 2/9) | E | same | 9 cases |
| 3 | On external science problems it is as accurate as the baselines (5/8 each) | E | `m26f/i/analysis.json` | 8 items: shows no large loss, not equivalence |
| 4 | EduMAS withholds answers better than a prompted tutor | **N** | blind: 4 give-aways vs 2 (B1) and 4 (B0) | — |
| 5 | The deterministic controller gives away fewer answers than letting the model choose the teaching move | E | `m26f/p/blind_analysis.json`: 2 vs 6 of 32 | single run |
| 6 | A typed record gives better replies than an AI-written profile | **N** | M26-P: 18/32 vs 18/32 | before later fixes |
| 7 | The typed record is cheaper | E, conditional | P: more total tokens when history is mostly ingested; fewer per reply. I: 131,150 vs 164,523 | depends on replies per stored message |
| 8 | After a crash, a correction or a deletion, the tutor publishes exactly one up-to-date reply or none | S for the tested faults | `m26f/d/recovery.json` 4/4; M25 `reliability/`; tests | process faults on one host; inference can repeat |
| 9 | Learners and courses are isolated | S for the tested paths | tests; 0 leaks in 39,813 turns | demo tokens, not authentication |
| 10 | The data path handles 100 concurrent clients, 10,000 learners and 10,000 concepts | S for those conditions | `m26f/scale_after_fix.json` | model time excluded; one database host |
| 11 | The whole tutor handles that load with a real model | **N** | not tested; the model server is the bottleneck | — |
| 12 | The mastery states predict real students' answers adequately | **N** | `m26/ednet/results.json` | — |
| 13 | Calculus content is correct | S for numeric answers; **N** for teaching quality | symbolic checks | no educator review |
| 14 | EduMAS improves learning | **N** | no human study | — |
| 15 | EduMAS is production-ready or generally superior | **N** | — | — |

M25 claim 5 ("15× fewer tokens than an AI profile") **no longer holds** for the shipped system: reading messages with the model now costs calls.
