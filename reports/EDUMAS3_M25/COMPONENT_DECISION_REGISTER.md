# M25 component decision register

"Wired" says whether the application behaves this way today. Decisions recorded here are recommendations backed by the cited evidence; M25 changed no application default.

| Component | Decision | Wired today? | Evidence | M26 action |
|---|---|---|---|---|
| Hybrid extraction X2 (deterministic first, model when triggered, validator) | **Adopt** for attempt extraction | No | E: F1 0.83 vs 0.36; 0 false observations on 20 controls; 29% fewer calls than X1 | Wire behind a flag; apply the validator to the deterministic results too; re-measure |
| Evidence validator | **Retain, mandatory** for any model-proposed observation | n/a (ships with X2) | E: without it 15/20 planted statements accepted | Keep restated-data rule; add new attack frames as found |
| Spoken-number normalisation (X0n) | **Adopt** (free) | No | E offline: recall 0.27 → 0.43 on 300 messages | Apply before the deterministic pass |
| Model-extracted intents (confusion, "I get it") | **Reject** for learner state | No | E: over-reports "understood" | Keep deterministic |
| Deterministic extractor X0 alone | **Replace** | Yes | E: finds 1 in 4 answers | Superseded by X2 |
| Deterministic typed state as the personalization default (L5) | **Do not retain as default** | Yes (current design) | L: 16/24 vs 19/24 (blind 17 vs 22) against the LLM profile | Compare "typed state fed by X2" against L4 before changing the default either way |
| Pedagogical controller plan in the prompt | **Remove** | Yes | L: L5s ≥ L5 on every measure; move-on decisions 7/8 vs 5/8 | Remove from the prompt block; keep the decision logic only where tested |
| LLM-maintained structured profile (L4) | **Recommended on quality**, optional on cost | No | L: best arm; ~15× the tokens of L5; up to 3 min to rebuild a 500-turn history | Offer as a configuration; maintain asynchronously |
| Hybrid retrieval memory (L2) | **Do not use** for preferences/state | No | L: worst arm (13/24); cannot tell current from superseded statements | — |
| Restricted instructional context | **Reject** | No | G: floor not met; blind review 10 vs 6 disclosures; 1 false confirmation | If revisited, mask the operation too and keep verification on full context |
| Experimental cue guard | **Keep off** | Off (`EDUMAS_CUE_GUARD`) | G: never fired; qualification: misses expressions | No change |
| Output leak guard | **Retain**, known weak | Yes | Qualification: catches 0/6 expression disclosures | Rubric should target "does the whole last step for the student" |
| Learner-state versioned recovery (R3) | **Adopt** where a multi-node workflow reads learner state | No (opt-in hook) | D: stale replies 15/27 → 0/27 for +0.39 calls | Supply `learner_version` from the profile store |
| Checkpoint recovery | **Retain** | Yes | D: 0 duplicates, 0 lost, least rework | Pair with R3 |
| Naive retry | **Never** | No | D: duplicate replies | — |
| Index intents + settle | **Retain** | Yes | D: 4/4 native Qdrant faults | — |
| Epoch fencing, idempotent submission | **Retain** | Yes | D: zombie 5/5; 12-process contention 20/20 | — |
| Specialist agents | **Stay experimental** | Off by default | M20/M21 arms tied; M25 found no role that information isolation justified (G); Google's scaling study reports coordination cost on sequential tasks | No new work without a concrete failure that needs a second role |

## Investigation E (selective collaboration)
No live experiment was run, by design: it was conditional on Investigation C showing a reason for specialised roles, and C did not. One lead remains from C: a verifier that sees the full solution and a hint writer that does not. It is a hypothesis, not a finding.
