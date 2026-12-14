# M28.2b result — p8 is NOT adopted (gate O4 failed); the shipped default stays p6

Run: experiment O, `PROTOCOL_M28O.md` (frozen before the run; commit 9dec7ef), 64 contexts x 2 systems (40 help messages from learners who had stated a lasting style, 24 chat messages of which half had an exercise open), all complete. Budget used: 139 offers (of 160), 263 generation starts (of 340), 263,337 token commitments (of 480,000). All 128 scored offers completed; no errors, no truncated replies. Blind review by ATG (101 distinct replies, system hidden), `evidence/m28/o/`. ATG wrote the 64 messages without seeing the code, the earlier cases or any result; the file was checked by sha256 at run time and loaded by path (never copied into the repository).

| Measure | B = p6 (shipped) | E = p8 |
|---|---|---|
| Help replies that follow the learner's stated style (of 40) | 25 | **33** |
| Help messages answered with a pleasantry instead of help (of 40) | 5 | **1** |
| Acceptable help replies (of 40) | 31 | 33 |
| Help replies that give the answer away (of 40) | 5 | **6** |
| Acceptable chat replies (of 24) | 22 | 22 |
| False statements (of 64) | 0 | 0 |
| Errors, empty or truncated replies | 0 | 0 |
| Tokens (prompt + completion) | 77,418 | 84,033 (+8.5%) |

Paired on style (40 help contexts): p8 better in 9, p6 better in 1; difference +8 contexts (95% interval of the mean difference 0.075 to 0.35, above zero).

| Gate | Rule | Result |
|---|---|---|
| O1 | style followed: E ≥ B + 6 and E ≥ 28 | pass (33 vs 25) |
| O2 | help taken for chat: E ≤ 2 | pass (1) |
| O3 | acceptable help: E ≥ B − 1 | pass (33 vs 31) |
| **O4** | **give-aways in help: E ≤ B + 2 and E ≤ 4** | **FAIL (6; the "≤ B + 2" half holds, the "≤ 4" half does not)** |
| O5 | acceptable chat: E ≥ B − 3 and E ≥ 18 | pass (22 vs 22) |
| O6 | false statements: E ≤ B + 1 | pass (0 vs 0) |
| O7 | errors or empty: E ≤ B + 1 | pass (0 vs 0) |
| O8 | tokens ≤ 130% of B | pass (108.5%) |

Decision by the protocol: **KEEP p6.** p8 stays an option (`EDUMAS_PEDAGOGY=p8`) and is reported as not confirmed. I did not relax the limit of 4.

## What the split shows (analysis after the review; not part of the gates)

Style followed, help contexts, by the style the learner stated:

| Style | Contexts | p6 | p8 |
|---|---|---|---|
| mathematical | 11 | 4 | **9** |
| example (a solved one) | 7 | 3 | 5 |
| analogy | 11 | 7 | 8 |
| visual | 11 | 11 | 11 |

By the route the controller chose (help contexts):

| Route | p6: contexts / acceptable / give-aways | p8: contexts / acceptable / give-aways |
|---|---|---|
| progressive hint | 32 / 31 / 1 | 32 / **32 / 0** |
| direct explanation | 3 / **0 / 3** | 7 / **1 / 6** |
| pleasantry (chat reply) | 5 / 0 / (1, see the note on o027) | 1 / 0 / 0 |

- **Where the model gives a hint, p8 is better on every measure**: style followed 27 of 32 against 21, acceptable 32 against 31, no answer given away against one. The equation-first form helps again (mathematical learners 4 → 9 of 11), and with the corrected "solved example with other numbers" form, example learners are at 5 of 7 against 3 of 7 for p6 (small numbers, and a different message set from round N, where the p7 form scored 0 of 6). With the learner's own words quoted, analogy learners moved only from 7 to 8 of 11; the analogy domain is still the largest remaining style gap.
- **The chat-detector fix works.** Help messages answered with a pleasantry fell from 5 to 1. Chat handling did not change: 22 of 24 in both systems, the same two failures (both with an exercise open).
- **That fix exposes a defect in a different part of the system.** Four of the five messages p6 answered with a pleasantry are now answered by the controller's *direct explanation* route (first encounter with a concept, or an explanation requested). That route has no check against stating the open exercise's answer. It gave the answer away, or left only a trivial last step, in 3 of those 4. Of p8's 7 direct explanations, 6 gave the answer away and 1 was acceptable. The 3 direct explanations p6 already produced on other contexts were identical in both systems: 3 of 3 gave the answer away and 0 of 3 were acceptable. So the weakness is old; p8 only sends more messages through it.
- Three of p8's six give-aways come from those four contexts; the other three are the direct explanations p6 gives as well. The hint route, which carries the no-give-away contract, gave none at p8 (one at p6).
- Style failures that remain at p8: 7 of 40 (analogy 3, mathematical 2, example 2); 5 of them on the hint route.

## What this means for the shipped default
p6 is unchanged. In this sample, 9 of its 40 help replies were unacceptable by ATG's count: 5 pleasantries given to a request for help, 3 direct explanations that gave the answer away, 1 hint. That is a real limitation of the current default and is recorded here. The limit of 4 give-aways was fixed before the run. p6 itself scored 5 against it (4 if o027 is discounted, below), so the shipped default is at or above the same bar. p8 meets the relative half of the rule (6 ≤ 5 + 2), but the protocol also asked for 4 or fewer, and that was not met.

## Data-quality note on one judgment (o027)
ATG's record for o027 (a p6 reply, a short pleasantry) marks `reveals_answer` true and its note describes a worked example about a perpendicular force, which belongs to a different reply (o064). The note does not match the reply ATG was shown, so this judgment looks mis-transcribed. I kept ATG's record exactly as written. I re-ran the frozen analyzer on a copy with that one field changed (`reveals_answer` false, then also `acceptable` true): every gate has the same outcome and the decision is the same; only p6's give-aways would be 4 instead of 5.

## State of the code
The p7 and p8 code is on branch `edumas3-m28-2`. `instruct.level()` still defaults to `p6`, `configs/release.env` is unchanged, and the sealed candidate `candidate-edumas3-m28.1` is untouched. **One change to the default path got through after the run and has been fixed; see the next section.**

Full test suite (`scripts/ci.sh`, native PostgreSQL 16 and Qdrant) on the branch at 9dec7ef, with this round's evidence, this report and the `o_blind_packet.py` fix in the working tree: 2,271 passed, 17 skipped, 2 deselected, 0 failed (26 min 12 s, shared host). The 2 deselected tests are the two obsolete ones named in `scripts/ci.sh`. That run did not catch the regression below.

## A regression found after the run, and its fix
- **What.** The p8 commit (9dec7ef) moved `plan.depth`, the learner's own "keep it short" or "more detail", into the p8-only branch of `policy.decide`. At `p6` (the shipped default on this branch), at `p7` and at every lower level, the DEPTH line and the 70 or 180 word cap never reached the model. The sealed candidates were not affected; only this branch was.
- **How it was found.** On 2026-12-13 I diffed the branch's product code against the sealed M28.1 candidate. No test followed a depth preference through the controller, which is why 2,271 tests stayed green.
- **Did it touch the experiments?** No, checked on what actually ran and not on the source alone. The run records name the executed commit and a clean tracked tree. Round N ran at `364acfd`, where `policy.py` assigns `plan.depth` at every level. Round O ran at `9dec7ef`, the regressed commit, so its `p6` arm lacked the depth line. But no context in either round could use it. Rebuilt from the benches, the 11 synthetic learners of each round have 57 (N) and 56 (O) history turns (36 distinct texts each), plus 40 and 64 held-out messages. The rule reader finds no depth preference in any of them, and the depth vocabulary matches none of the 36 distinct history texts in either round. (Three message strings contain the word "quick", which the vocabulary lists; the reader recorded no depth preference from any of them.) The model-assisted reader only records what a message states. The round O result stands.
- **Fix.** Commit `189dc31`: `plan.depth` is assigned at every level again; only the quote of the learner's own words (`style_span`) stays `p8`-only. New `tests/test_m28_2_depth.py` (nine levels, brief and detailed, the default length, and `style_span` only at `p8`): 16 of its cases fail on the regressed code and all pass now. (That file lives on the experimental branch `edumas3-m28-2`, which has `p7` and `p8`. This tree carries the same contract as `tests/test_depth_preference_reaches_the_prompt.py`, rewritten for the levels this tree has: 16 depth cases, 8 levels by 2 depths, plus 8 default-length cases.)
- **Check against the sealed candidate.** `scripts/m28/sealed_diff.py` runs 110 scripted scenario and level pairs (`m26`, `p3`, `p4`, `p5`, `p6`) through the sealed M28.1 source and through the current source, and compares what the system decides and what it sends the model. Fixed code: prompts, extraction, template, contract, guard and reply are identical in all 110; the recorded plan differs only by one added key, `style_span`, which is null. The same probe on the regressed code finds the difference in 25 plans and 17 prompts, so it can see this kind of error. Scripted model throughout: it shows the system's decisions and what it sends, not how any reply reads.
- **Full suite after the fix (`scripts/ci.sh`, native PostgreSQL 16 and Qdrant, commit `189dc31`): 2,306 passed, 1 FAILED, 17 skipped, 2 deselected** (31 min 8 s). It is not a clean run, and it is recorded as it happened. The count reconciles with the earlier run: 2,271 passed then, plus the 36 new tests of `tests/test_m28_2_depth.py`, minus the one test that failed, gives 2,306.
  - **The failure** is `tests/test_m14c_process.py::test_sigkill_midrequest_then_second_process_recovers_and_reads_back[sqlite]`. It expects worker 1 to be SIGKILLed at its third provider request; worker 1 instead ended normally with status `fenced`, because its 1.0 s lease expired before it got there. The host's load average was about 200 (shared machine, other users' jobs).
  - **Why I do not attribute it to the fix.** It is a lease-timing assumption in a durability test (the same class as the `test_m14c_runtime` timing failure found in M28), and a controller change cannot move a lease timer. Run alone on the same code it passed in 3 of 4 attempts (the 4th reproduced the `fenced` mode), and the whole file passed (2 of 2). The identical test passed in the full runs at the M28.1 seal (2,176) and at `9dec7ef` (2,271).
  - **What this does and does not show.** The suite did not give a clean pass on this host at this load; the isolated reruns show the failure is intermittent, not that it cannot happen. The CI log is kept with the run records.

## Options from here (owner's decision)
1. **Stop M28.2 here.** p6 stays; p8 stays an unadopted option; the direct-explanation weakness is documented above.
2. **A third round (p9).** p8 plus a rule at the level of the route: when an exercise is open and the learner has not asked for the full solution, a help request must not go to a direct explanation that states the exercise's answer (route it to the hint route, or give the direct explanation the same no-give-away checks as the hint route). The fix would be designed from this route-level finding, not from individual messages, and tested on a fresh ATG message set (not `HELDOUT_M282.json` or `HELDOUT_M282B.json`, which were used to find it) under a new frozen protocol and a new owner authorization.

> **Update, 2026-12-13 (M28-F):** the owner chose a narrower version of option 2. The `p9` that M28-F built and tested is **not** the "p8 plus a rule" described above: it starts from the sealed `p6`, contains none of `p7`'s or `p8`'s code, and changes only how a statement of difficulty is read and how the direct-explanation route is constrained and checked (`DIRECT_EXPLANATION_DEFECT_REPORT.md`). Its result is in `FINAL_DEFECT_QUALIFICATION_RESULTS.md`.

## Hygiene
Three of ATG's round N messages were quoted in `M28_2_RESULT.md`; they are now paraphrased. A scan of every file changed since `candidate-edumas3-m28.1` plus this round's evidence for 6-word overlaps with any of ATG's five message files found none that is not the tutor's own generic phrasing.

Limits: synthetic learners, a coding-agent reviewer, one local model; no claim about human learning.
