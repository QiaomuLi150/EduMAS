# W1: workload-aware architecture comparison (live, one run; developer evaluation, NOT independent)
Candidate `candidate-edumas3-m421` @ 9654fa7 (sealed before the run); packet `3979fa84...131b` (FINAL seed, frozen, rehearsed on the sealed commit). 12 fresh scenarios in four structurally different families x 4 arms (A1, A4, A5, A6) = 48 offers, order counterbalanced, memory/personalization/skills off, serial at the provider boundary. All runner checks PASS; settled; peak concurrency 1; 0 unknown outcomes; 0 open reservations; 0 encoder. Provider starts 228 (journal attempts 240 = 228 + 12 proven zero-charge local denials; "Starts" below are PROVIDER starts, corrected 2026-12-08 after the independent assurance: the first version of this report listed journal attempts, which include local denials), provider tokens 190,668, admitted proposals 401,779 (ceilings 384 starts / 576,000). A foreign request was on the generation endpoint at pre-flight (contention recorded).

## Overall (frozen deterministic grades)
| Arm | Success | Provider tokens | Starts | Tokens / success | P50 s | P95 s |
|---|---|---|---|---|---|---|
| A1 single + self-review | 11/12 | 63,846 | 74 | 5,804 | 30.6 | 38.7 |
| A4 adaptive (skills off) | 11/12 | 41,580 | 46 | 3,780 | 15.6 | 24.4 |
| A5 single-first, targeted review | 11/12 | 41,785 | 52 | 3,799 | 20.1 | 31.2 |
| A6 workload-aware | **10/12** | 43,457 | 56 | 4,346 | 21.5 | 73.4 |
## By workload family (success/n; tokens; starts)
| Family (expected path) | A1 | A4 | A5 | A6 |
|---|---|---|---|---|
| Sequential x3 (single) | 3/3; 16,421; 19 | 3/3; 10,557; 12 | 3/3; 10,386; 13 | 3/3; 10,386; 13 |
| Decomposable x3 (**positive collaboration control**) | 3/3; 17,272; 18 | 3/3; **7,894; 8** | 3/3; 11,356; 13 | **2/3**; 13,030; 17 |
| Heterogeneous x3 (single) | 3/3; 14,613; 18 | 3/3; 7,855; 9 | 3/3; 6,378; 9 | 3/3; 6,376; 9 |
| Interdependent x3 (**negative control**) | 2/3; 15,540; 19 | 2/3; 15,274; 17 | 2/3; 13,665; 17 | 2/3; 13,665; 17 |

## Manipulation checks
A6 characterised every scenario and chose the registered path: decompose on W1-04/05/06 (4, 4, 5 units; units 0 failures), single on the other nine (including all comparative/ranking tasks, which carry a cross-unit cue). No oracle routing. On the nine single-path scenarios A6 and A5 have the same outcomes and provider starts and differ by 2 tokens in total (6,378 vs 6,376 on the heterogeneous family), so the only A6 effect is on the decomposed three. Available evidence was identical (A1/A4/A5 saw the full task; A6 sub-calls saw one unit plus the shared instruction, the aggregator the whole task). Unit sub-calls: exactly one call each, no tools; aggregation 1-3 calls; logical critical path 2, 2, 4 calls vs serial 5, 5, 8 (theoretical only: no parallel execution was run). Trace caveat (found by the independent assurance): in the sealed W1 records the `workload_characterization` event says `executed=single` even for the three decomposed tasks, because it was written before execution; attribute decomposition from the `workload_execution` events. Fixed in m4214 (the event is now written after execution).

## Findings
1. **Decomposition did not help on these workloads.** On the positive control A6 was not more accurate (2/3 vs 3/3 for the others), and cost +15% tokens / +31% provider starts (17 vs 13) vs A5 and +65% tokens vs A4. All four arms answered the decomposable tasks correctly in one pass because each unit is small. The collaboration case is **not established** for tasks of this size.
2. **A6's single failure is infrastructure, not reasoning.** W1-06 (5 units): unit calls reserve output tokens (1,024 each), so the aggregation request was denied locally by the per-offer commitment ceiling (`CapDenied`, offer failed). Decomposition has an intrinsic commitment cost that a single prompt does not. Fixed in m4211 (unit reservations 512) and checked live in D2 batch 3 (below), as a post-hoc diagnostic, not as W1 evidence.
3. **W1-11 failed on every arm** (ranking four densities): A1/A5/A6 ended at the step limit with no answer after repeated tool requests (tool cap 2 vs four divisions); A4 hit its token budget. Fixed in m4211 (forced final step); D2 batch 3 shows A5 and A6 now complete it. Structural defect, not model arithmetic.
4. **M20's A5-over-A4 efficiency did not replicate.** A5 used -34.6% tokens and -29.7% provider starts vs A1 (replicates), but only +0.5% tokens vs A4 and 6 more provider starts; A4 had lower latency (P50 15.6 vs 20.1 s). On W1's tool-light, short tasks A4's route was as cheap as A5. M20's 33% saving versus A4 should be read as workload-specific.
5. Negative collaboration control behaved as designed: no arm benefited on interdependent tasks and A6 correctly stayed single.

## Paired outcomes
A1, A4, A5 failed only W1-11; A6 failed W1-06 and W1-11. Discordant pairs A6 vs A5: 1 (W1-06). No arm beat another on success. 12 scenarios, one run: descriptive only.

## D2 follow-up (diagnostic, not W1)
D2 batch 1/2 (candidate 5e80751 etc.): the M20 defects closed: A4 E2-07 now completes (calc factorial fix removed the syntax-error loop; 6 starts, 4,627 tokens), A5 E2-09 completes with a concrete, non-leaking hint (the teaching-specialist path was **not exercised**: the draft did not leak). D2 batch 3 (m4211): W1-06 on A6 6 starts / 4,626 tokens vs A5 8 / 6,470, W1-11 on A5 and A6 3 starts each, all four correct. D2 is fully used (12/12 offers, 55 of 96 starts).
