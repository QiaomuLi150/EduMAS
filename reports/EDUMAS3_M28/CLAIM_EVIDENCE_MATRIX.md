# Claims and evidence (M28 additions; M27 matrix applies except where noted)

**S** supported under the stated conditions · **E** exploratory · **N** not supported, do not claim.

| # | Claim | Strength | Evidence | Limits |
|---|---|---|---|---|
| 1 | The M27 teaching failures were mainly a help request not being recognised, not a weak model, graph or prompt | S | replay: 16/16 right action with correct intent and history; failure taxonomy | one model; 16 failures |
| 2 | The M28 default reads help requests better and gives the answer away less than the M27 default | S for synthetic learners | final test: acceptable teaching 55/66 vs 40/66; give-aways 4/48 vs 17/48; help routing 26/30 vs 7/30; paired interval of the gain [0.12, 0.33] | coding-agent reviewer; 100 contexts; synthetic learners |
| 3 | It works on phrasing the developer never saw | S | 66 messages written by ATG without reading the code; routing 26/30 | one author of the wording |
| 4 | It beats a strong prompted tutor | **E** | +9 acceptable teaching (46 vs 55); paired interval touches 0 | do not claim |
| 5 | An AI-written profile helps over a prompt | **N** | B1 40/66 vs B0 46/66; more give-aways | |
| 6 | The tutor follows the learner's stated style | **E, worse than M27** | 25/50 vs 35/50 | cause not established; the fall-back was used in 1 of 39 contract turns, so the contract wording is the likely cause |
| 7 | The tutor handles chat and wrong answers well | **N** | chat 0/10; wrong answers 3/8 acceptable | known, unfixed |
| 8 | The calculus path works in a real browser with the real model | S for one scripted session | 22/22, `evidence/m28/r/` | one session, one user |
| 9 | A worker killed or frozen mid-turn, a preference corrected mid-turn, or an erased interaction never produces a duplicate, stale or erased reply at the new default | S for the four real-model cases | `evidence/m28/d/recovery.json` 4/4 (kill, change, delete, zombie); the reliability tests run at both pedagogy levels | one calculus exercise, one run per case |
| 10 | Students learn more | **N** | no human study | |
| 11 | Production-ready | **N** | no authentication; load not tested with the real model on a quiet host | |
| 12 | On the program-scored cases of experiment 4, the AI profile's lead over a tutor with no memory came only from move-on decisions | W (post hoc) | `evidence/m27/i/no_memory_arm.json`: 23 vs 20 of 28; all 3 are move-on cases | added after the frozen run; 32 of 60 cases not graded; paired interval reaches zero |

**Changes to earlier matrices.** M27 claim 2 ("the tutor teaches well", N) is partly superseded: acceptable teaching replies rose from 40/66 to 55/66 in M28's fresh test, which is still not a claim of good teaching in general.

## M28.1 additions
| Claim | Evidence | Limit |
|---|---|---|
| p6 acknowledges messages that ask nothing instead of lecturing (0 → 20 of 24 acceptable) | `evidence/m28/m/` (experiment M, `PROTOCOL_M28M.md`) | synthetic contexts, coding-agent reviewer, one model |
| p6 tells a wrong answer plainly it is not right without revealing it (1 → 20 of 24) | same | same; 4 of 24 still not handled as intended |
| p6 does not regress help, concept and move-on replies (27 → 27 of 32) | same | 8 move-on items, 16 help, 8 concept |
| p4 and p5 were not adopted | `M28_1_RESULT.md`, `M28_1B_RESULT.md`, `evidence/m28/{k,l}/` | each failed a preregistered gate |
| No claim that real students learn more | n/a | none made |

## M28.2 additions (branch `edumas3-m28-2`; nothing adopted, the default is still p6)
| Claim | Evidence | Limit |
|---|---|---|
| p7 and p8 were not adopted | `M28_2_RESULT.md`, `M28_2B_RESULT.md`, `evidence/m28/{n,o}/` | each failed a preregistered gate (N1: style 24 vs 24; O4: give-aways 6 of 40 against a limit of 4) |
| p8 follows the learner's stated style more often than p6 on one fresh set (25 → 33 of 40) | `evidence/m28/o/` | one set of 40 help messages; not shipped because it failed the give-away gate |
| At p6, some help requests worded as statements of difficulty are taken for chat (7 of 40 in round N, 5 of 40 in round O) | `M28_2_RESULT.md`, `M28_2B_RESULT.md` | two sets of 40; unfixed |
| At p6, the direct-explanation route can state the open exercise's answer (3 of 3 such replies in one sample, none acceptable) | `M28_2B_RESULT.md` | three replies; unfixed |
| No claim that real students learn more | n/a | none made |

## M28-F additions (branch `edumas3-m28-f`, built from the sealed M28.1 tag; the default is `p9` since the confirmation)
The rows for the confirmation on a fresh cohort (campaign FQ) are below; the rows for the exact-candidate application and recovery run (FR), the native CI, the clean-room CI and the container are added when those have run. **No claim may be made that `p9` fixes the defect in general or improves replies: the improvement gate (Q2) could not be assessed.**

| Claim | Strength | Evidence | Limit |
|---|---|---|---|
| At `p6` a statement of difficulty about the open exercise, with no question mark and no request word, is not read as a request for help and reaches the direct-explanation route, which has no hint contract, no computation check and no fallback | S (code and traces) | `DIRECT_EXPLANATION_DEFECT_REPORT.md` section 2; round O rows (`evidence/m28/o/`) | seven contexts from one cohort; why the model-assisted reader did not propose a hint intent in those contexts was not recorded (a stated hypothesis) |
| `p9` sends such statements to the hint route, constrains the direct-explanation route and checks its reply, in a scripted model | S for decisions, prompts and published text | `tests/test_m28f_p9.py` (79 passed, 5 expected failures that are the defect at `p6`) | a scripted model says nothing about the quality of a real reply; the check is lexical and misses a result put in words, a step described without numbers and an implicit product |
| With `EDUMAS_PEDAGOGY` at `p6` the candidate tree behaves like the sealed M28.1 source | S for 120 scripted scenario and level pairs | `scripts/m28/sealed_diff.py` (identical; the same script finds 42 differences in the commit with the depth-preference regression) | scripted equivalence: not a claim about live replies |
| On the three round O contexts that showed the defect, the real model at `p9` goes to the hint route and the four published replies do not set up the computation or state the value | E (mechanism check) | `evidence/m28/fd/` (F1 to F4 passed) | the contexts were used to find the defect; four replies; mechanical, lexical check; **not** evidence that the defect is fixed |
| On a fresh cohort written by the independent reviewer (40 contexts per arm, blind review), `p9` is not worse than `p6` on help disclosures, acceptable replies, false confirmation, permitted full solutions, false statements, errors, tokens and latency | E (non-inferiority, small n) | `evidence/m28/q/` (Q1, Q3 to Q9 hold); `FINAL_DEFECT_QUALIFICATION_RESULTS.md` section 3 | 40 contexts per arm cannot show equivalence; the paired gains (+1 help, +2 all) have intervals that touch 0; synthetic learners, a coding-agent reviewer, one model, sampling variation between the arms |
| In that cohort `p9` moved the one help context that showed the defect at `p6` to the hint route without a disclosure, and the setup check removed two further direct-explanation disclosures (a concept question, a wrong-answer message) | E (3 contexts) | `evidence/m28/q/` rows and judgments (qh-5, qq-7, qw-5) | three contexts; **the improvement gate Q2 was not assessable** (1 of 16 help contexts showed the defect), so no rate and no general fix is claimed; the adoption is labelled "defect not exercised live; the effect rests on the scripted reproducers" |
| `p9` is the shipped default, and the unset default behaves exactly like an explicit `p9` | S (scripted scenarios, static check) | `src/edumas/edu/instruct.py`; `tests/test_m28f_p9.py` (eight scenarios compared; nothing else reads the variable; negative control: with the default put back to `p6` four of the new tests fail) | what FQ qualified is an explicit `p9`; the flip changes only the default |
| After the flip one hint-route reply still discloses the answer, and in FQ both arms gave the permitted full solution in 2 of 6 requests and answered 3 to 4 of 8 concept questions acceptably | E (weaknesses, inherited from `p6`) | `FINAL_DEFECT_QUALIFICATION_RESULTS.md` section 3.4 | the lexical check is not claimed to prevent indirect disclosure; no `p10` |
| At the final default `p9`, with the real model, four faults during generation leave one reply (kill, change, frozen worker) or none (deletion) | E (4 runs) | `evidence/m28/fr/recovery.json` | one run per case, SQLite, not a rate |
| At the final default the real application works end to end in 24 of 25 browser checks | E (one session) | `evidence/m28/fr/` | the failed check had a wrong expectation (helped answer is correctly `hinted`); not repeated; one learner, one model |
| The suite passes at the tested revision: 2,363 passed with PostgreSQL and Qdrant (1 flaky timing failure), 2,240 passed in a clean-room copy, the container passes | S (developer-run) | `evidence/m28/f/`, `FINAL_RELIABILITY_QUALIFICATION.md` section 5 | not independently re-run; hosted CI never run; the SIGKILL test is flaky under load |
| Seven of the nine M28 analyses reproduce from the committed rows and judgments (K, L, M, N, O, the final defect check, the final confirmation); I and P also need the public MRBench file | S for the arithmetic, nothing for the judgments | `scripts/m28/reproduce_analyses.py`, `tests/test_m28_analyses_reproduce.py` (with a negative control) | says nothing about whether the judgments were right; the reviewer cannot be re-run |
| A depth-preference regression introduced on the M28.2 experimental branch was found, fixed and shown not to have affected the two rounds that ran after it | S | `M28_2B_RESULT.md` (regression section), `evidence/m28/f/ci_189dc31.txt` | experimental branch only; the sealed M28.1 source never had it |
| No claim that real students learn more, that the lexical check prevents indirect disclosure, or that the system is production-ready | n/a | none made | |


## M28-R additions (release revision on branch `edumas3-m28-r`; application source identical to `candidate-edumas3-m28f`)
| Claim | Strength | Evidence | Limit |
|---|---|---|---|
| The intermittent process-death test failed because of a wall-clock coupling in the test (a 1 s lease under heavy load), not a recovery defect: when the first worker fenced itself early, the second worker still recovered with the invariants intact (19 of 20 runs; the 20th over-charged one attempt, the conservative direction) | E (diagnostic runs, raw tallies) | `evidence/m28/m28r_reliability/sigkill_diagnosis.md` | one host, one load level; one worker exit with code 1 was seen once and is unexplained |
| With a long lease and an injected clock the test passed 60 of 60 times at load about 188 (the old version failed 1 of 8) | E (bounded repetition) | `evidence/m28/m28r_reliability/sigkill_deterministic_60_runs.txt`, `tests/test_m14c_process.py` | the real `SIGKILL` and the recovery assertions are unchanged; real-time lease expiry is covered by other tests |
| The progress record tells independent from assisted attempts, correct or incorrect, apart; the M28-F browser check that failed (24 of 25) had a wrong expectation | S (offline regression of four combinations) | `tests/test_m28r_assistance_records.py`; the original run is unchanged in `evidence/m28/fr/` | the original actual-model result stays 24 of 25; no new live browser run was made |
| An external engineer can find every principal result, its alternatives, evidence and reproduction class | documentation | `docs/ENGINEERING_EVIDENCE.md`, `reports/EDUMAS3_M28/articles/ARTICLE_EVIDENCE_INDEX.md` | an index, not new experiments |
| Reproduction commands for the earlier analyses were checked: M25 experiment 1, the two M26 comparisons and the M25 figures reproduce; the M25 reader, M27 experiment 4 and the long-history timings do not (inputs not distributed, or a re-measurement) | S | `docs/REPRODUCING.md` (verified table) | the article B commands were corrected because the originals pointed at run outputs, not committed evidence |
| No claim of production readiness, public deployment readiness, hosted CI success, or independent qualification of the M28-R revision | n/a | none made | |

## v0.1.0 additions
| Claim | Strength | Evidence | Limit |
|---|---|---|---|
| A durable turn cannot publish a reply planned on learner state that a concurrent write is changing (SQLite, and PostgreSQL at READ COMMITTED) | S / E | `tests/test_publication_freshness_pg.py` (four writes, both orderings, with controls), `tests/test_m26_stale_learner_state.py`, 216 scripted-provider trials | durable turns only; writes that take the learner lock; one server, not under load; the non-durable path does not re-check |
| Extraction: 68 vs 96 calls at F1 0.830 vs 0.842 | E | register D1, D2 | the interval of the difference includes zero: no equivalence claim |
| Articles: cost is model tokens and calls, not money | documentation | Article B | |
