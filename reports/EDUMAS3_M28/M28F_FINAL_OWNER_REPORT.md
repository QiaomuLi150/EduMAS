# M28-F final owner report

## Bottom line
- **The final candidate ships `p9` as the default.** It corrects the defect found in M28.2 round O: a statement of difficulty about an open exercise ("my brain froze") reached a route with no safeguards and often got the answer set up for the learner.
- **It was adopted by the rule fixed before any live run, with a label you should keep: "defect not exercised live; the effect rests on the scripted reproducers".** On the fresh cohort written by the independent reviewer, eight of nine gates held and the ninth, the improvement gate, could not be assessed: only 1 of 16 help messages showed the defect at `p6`. FQ shows `p9` is not worse; it does not show that it is better, how often the defect occurs, or that it is fixed in general.
- **One real-browser check failed (24 of 25).** The cause is a wrong expectation in my new check, not the product (a helped answer is correctly recorded as "hinted"). I did not repeat or alter the run.
- **Tests:** full suite with PostgreSQL and Qdrant 2,363 passed, 1 failed (a load-sensitive SIGKILL timing test, flaky: 1 of 3 isolated reruns failed too); clean-room copy 2,240 passed, 0 failed; container build, start, smoke test and restart pass. All developer-run.
- **Not done, because they are yours:** licence and IP clearance, publication or any push, educator review, real authentication, a study with real students. Nothing was pushed or published.
- **Rollback:** set `EDUMAS_PEDAGOGY=p6` (the sealed M28.1 behaviour), or use the tag `candidate-edumas3-m28.1`.

## What was done
1. Defect confirmed and reported (`DIRECT_EXPLANATION_DEFECT_REPORT.md`); `p9` built from sealed M28.1 (read a no-act remark as a hint request; constrain and check the direct-explanation route). Offline: reproducer fixed 5 of 5, 79 coverage cases, 120 scripted pairs identical to the sealed source.
2. Protocol frozen before any live run (`PROTOCOL_M28F.md`). FD (4 development contexts): passed. FQ: fresh file from the independent reviewer (not read by me), 40 contexts per arm, blind review.
3. Default flipped to `p9`; real-model recovery and browser at that default; final tests; seal; sanitized export.

## Results
| Check | Result |
|---|---|
| FD, mechanism check on 4 development contexts | F1 to F4 pass |
| FQ gates | Q1, Q3 to Q9 hold; **Q2 not assessable** |
| FQ counts, `p6` → `p9` | help disclosures 2 → 1 of 16; acceptable help 11 → 12; all acceptable +2 of 40 (intervals touch 0); false confirmations 0 = 0; permitted full solutions 2 = 2 of 6; tokens 99%; median latency 117% |
| Recovery, real model, final default | 4 of 4 |
| Browser, real model, final default | 24 of 25 (the failed check explained above) |
| Native suite / clean-room / container | 2,363 passed 1 failed (flaky) / 2,240 passed 0 failed / pass |

## What to know before relying on it
- Both versions are weak in places `p9` does not touch: in FQ only 2 of 6 requested full solutions were given; 3 to 4 of 8 concept questions asked during an exercise were judged acceptable; one hint-route reply still gave the answer away; one wrong-answer message produced no reply in either version (the model's output could not be parsed). The guard is lexical and is not claimed to prevent indirect disclosure.
- Synthetic learners, a coding-agent reviewer, one local model, 40 contexts per arm. No claim about human learning, universal correctness or production readiness.
- The median latency under `p9` was 17% higher with the same number of model calls; not investigated.
- The SIGKILL test is flaky under load; it should be looked at before any hosted CI.

## Budgets (hard ceilings; zero external grading calls)
| Campaign | Offers | Starts | Token commitments | Encoder | Interactions |
|---|---|---|---|---|---|
| FD | 12 of 12 | 26 of 48 | 25,426 of 72,000 | 0 | 30 of 200 |
| FQ | 93 of 100 | 176 of 400 | 188,907 of 600,000 | 0 | 146 of 600 |
| FR | 15 of 24 | 24 of 96 | 50,461 of 144,000 | 0 | 11 of 200 |

## Where things are
`FINAL_DEFECT_QUALIFICATION_RESULTS.md`, `EXACT_CANDIDATE_APPLICATION_AND_RECOVERY.md`, `FINAL_RELIABILITY_QUALIFICATION.md` (section 5), `FINAL_SYSTEM_DESIGN.md`, `FINAL_ENGINEERING_DECISION_REGISTER.md` (D10), `CLAIM_EVIDENCE_MATRIX.md`, `PRODUCTION_CAPACITY_AND_SCALABILITY.md`, three articles in `articles/`, `FINAL_RELEASE_HANDOFF.md`, `SEAL_MANIFEST_M28F.json`, evidence in `evidence/m28/{fd,q,fr,f}/`.

## Decisions for you
1. Accept the labelled adoption of `p9`, or keep `p6`.
2. Pass `ATG_M28F_FINAL_PACKET.md` to the independent reviewer for a re-run and release check (recommended).
3. Licence, IP clearance, any publication or push (not authorized so far).
4. Educator review, real authentication, a real-student study before any learning claim.
