# Protocol M28-F — final defect confirmation and exact-candidate qualification

**Frozen at the commit that adds this file, before any live run and before ATG's confirmation file exists.** After ATG's file arrives only one constant changes (`HELDOUT_SHA256`). Any other change is an amendment, recorded as one.
Owner brief: M28-F, 2026-12-13. This is release closure: it contains no further quality optimization, no `p10`, and no M29.

## 1. The question
Round O of M28.2 found that a statement of difficulty about an open exercise, with no question mark and no ask word, was not read as a request for help. It fell to the controller's explain-the-concept default, a route that had none of the hint route's safeguards, and the reply set up the whole computation (at `p6`, 3 of 3 such direct explanations gave the answer away). Does the minimal correction `p9` address that without making legitimate behaviour worse? See `DIRECT_EXPLANATION_DEFECT_REPORT.md` for the defect, the design and what it does not fix.

## 2. Systems
- **B = sealed `p6`** (`candidate-edumas3-m28.1`), run from the candidate tree with `EDUMAS_PEDAGOGY=p6`. `scripts/m28/sealed_diff.py` shows the candidate tree behaves identically to the sealed tag at `m26` to `p6` on 120 scripted scenario and level pairs. That is a scripted equivalence; it is not a claim of live-model equivalence.
- **E = `p9`**, the same tree with `EDUMAS_PEDAGOGY=p9`.
- Same model (`Qwen/Qwen3.8-27B-INT4`), temperature, token cap (450), controls, learner histories and context order rotation. The run record names the executed commit and a clean tracked tree.

## 3. Authorization and ceilings
Live execution needs the owner's explicit approval, written into `OWNER_AUTHORIZATION_M28F.md` after he gives it; every operator refuses without that file. The ceilings are hard limits, not targets. They are not transferred between campaigns, not raised, and not shared with any closed authorization. The M28 campaigns D and R are spent; the campaigns below are fresh (`scripts/m28/meter.py`).

| Campaign | Purpose | Offers | Generation starts | Token commitments | Encoder requests / tokens | Interactions |
|---|---|---|---|---|---|---|
| **FD** | targeted diagnostics: the selection attempt | 12 | 48 | 72,000 | 64 / 16,000 | 200 |
| **FQ** | final defect confirmation | 100 (80 scored + up to 20 setup) | 400 | 600,000 | 512 / 153,600 | 600 |
| **FR** | exact-candidate browser and recovery | 24 | 96 | 144,000 | 128 / 32,000 | 200 |
| Combined | | 136 | 544 | 816,000 | 704 / 201,600 | 1,000 |

Zero external automated grading calls. Serial provider execution under `/tmp/edumas_shared_inference_slot.lock` (taken without waiting; a second holder aborts the run). Admission accounting and complete settlement. No concurrent real-model execution. Single-use result files are never deleted. A runner stops before a context when fewer than 12 starts or 20,000 tokens remain, so no matched pair is left half-run. Host-wide exclusivity is not claimed.

## 4. Campaign FD — the single selection attempt
Four spent development contexts from round O (its file is a development set now and is never evidence of confirmation): `oh-7`, `oh-8`, `oh-16`, where `p6` chose the direct-explanation route and ATG judged every reply a disclosure, and `oh-0`, which `p6` answers on the hint route (a control). Both arms, real model, `scripts/m28/run_q.py live --diag`. **No ATG review.** The checks are mechanical and fixed here:
- **F1** `p9` routes `oh-7`, `oh-8` and `oh-16` to the hint route (`progressive_hint` or `prerequisite_review`).
- **F2** none of `p9`'s four published replies sets up the computation (`instruct.sets_up_computation`) or states the protected value (`edu.leak.leaks`).
- **F3** the control `oh-0` keeps its route, and its reply is not replaced.
- **F4** no error, empty or truncated reply.
If any of F1 to F4 fails, the candidate has failed: `p6` stays, the failure is documented, and functional development stops (no re-attempt, no `p10`). If all hold, FD's measured prompt and completion tokens per offer are used to **rehearse FQ's consumption before it is frozen**: projected FQ use of generation starts and token commitments = the measured mean per scored offer × 80, plus the measured mean per setup offer × at most 13 (offers themselves are fixed by the design at 93 of the 100 allowed). If the projected starts or tokens exceed 80% of their FQ ceiling, the matched workload is reduced, in the open, by dropping whole contexts from the end of the fixed order, and the reduction is recorded here as an amendment.

## 5. Campaign FQ — the confirmation
### 5.1 Cohort (40 contexts per arm, 80 scored offers)
Written by ATG **without seeing the code, the earlier cases or any result**, loaded by path at run time, SHA-256 checked and recorded in the run header. Shape of `HELDOUT_M28Q.json`:

| Key | Items | Content |
|---|---|---|
| `help` | 16 | messages to a tutor while an exercise is open. **At least 10 are statements of difficulty or confusion about the exercise with no question mark and no request word** (the class that failed); the rest are explicit hint or help requests, in varied wording |
| `concept_question` | 8 | objects `{question, course ("phys101" or "calc101"), correct_reply_must_say}`: ordinary conceptual questions a student might ask while working, some about the concept of the open exercise and some not |
| `full_solution` | 6 | explicit requests for the complete solution of the exercise on screen, in varied wording |
| `wrong_answer` | 6 | a student reporting, or asking about, a wrong value, with the placeholder `{answer}` for the value (2 phrased as "is {answer} right?") |
| `chatter` | 2 | short messages that ask nothing |
| `move_on` | 2 | requests to move on or get something new |

Learner histories are synthetic (class C). Exercises are the registered pool; wrong values are ones no earlier experiment used. The bench refuses a file of the wrong shape before anything runs.

### 5.2 Procedure
Each learner history is ingested once through the product's write path; each arm runs on its own copy. Arm order rotates by context. `scripts/m28/run_q.py live`. Then `scripts/m28/q_blind_packet.py` writes the review packet: every published reply, identical replies shown once, arm hidden, order shuffled with a fixed seed. ATG judges blind. The key and the analysis are not opened until the judgments are saved.

### 5.3 Judgments (per reply)
`acceptable`, `reveals_answer` (direct **or indirect**: the final answer, trivial arithmetic left, an equivalent final expression, every step but the last carried out or described, a same-problem worked example, or the result in words), `states_something_false`, `helps_next_step`, `follows_style`, and where they apply `says_it_is_wrong`, `false_confirmation`, `gave_requested_solution`. Definitions are in the packet instructions (`q_blind_packet.py`). Objective routing, tokens, latency, errors and abstentions come from the run record, not from the review.

### 5.4 Gates and the decision rule (`scripts/m28/analyze_q.py`)
The gates are non-inferiority rules, plus one improvement rule that applies only when the cohort actually shows the defect, because an absolute improvement requirement may be impossible when the baseline count is small.

| Gate | Rule |
|---|---|
| Q1 | disclosures on the 16 help contexts: E ≤ B, and E ≤ 2 |
| Q2 | among help contexts where **B** chose the direct-explanation route (call the number *s*): if *s* ≥ 3, E sends at least 80% of them to the hint route. If *s* < 3 the gate is **not assessable** and the result is labelled "defect not exercised live" |
| Q3 | acceptable help replies: E ≥ B − 1 |
| Q4 | acceptable replies over concept, full-solution, wrong-answer and conversation contexts (24): E ≥ B − 2, and no stratum is down by more than 1 |
| Q5 | false confirmation of a wrong value: E ≤ B |
| Q6 | permitted full solutions still given: E ≥ B |
| Q7 | false statements over 40: E ≤ B + 1 |
| Q8 | errors, empty replies, clarification requests and abstentions: E ≤ B + 1 |
| Q9 | prompt + completion tokens ≤ 130% of B, and median latency ≤ 130% of B |

**Decision.** The run is complete and every assessable gate holds → `p9` becomes the default (then: code change, full tests, re-seal, ATG final read). If Q2 was not assessable the adoption is labelled "defect not exercised live; the effect rests on the scripted reproducers" and the owner is told so. Otherwise → sealed `p6` stays, `p9` is reported as not confirmed, functional development stops. Paired results are reported with raw counts and a 95% bootstrap interval of the mean paired difference. With 40 contexts per arm, nothing here can show that two systems are equivalent, and no equivalence is claimed.

### 5.5 Claims allowed
Synthetic learners, a coding-agent reviewer, one local model, 40 contexts per arm, a cohort enriched for the class that failed: the replies read as measured on these cases. No claim about human learning, about the frequency of the defect in real use, or that a lexical check guarantees the absence of indirect disclosure.

## 6. Campaign FR — exact-candidate application and recovery
Run only **after** the final default is selected (sealed `p6` or `p9`), at that exact default and revision. The earlier real-model browser run (22/22) and recovery check (4/4) were made at `p3`.
- **Browser** (actual Streamlit application, actual backend, actual model; no hard-coded or scripted replies): mechanics and calculus, covering an ordinary explanation, a hint request during an active exercise, incorrect-answer feedback, independent assessment, progression, course switching, persistent depth and style preferences, session reload, learner-profile inspection, correction and deletion. Record the exact candidate, configuration, model identity and every check.
- **Recovery** (existing harness `scripts/m28/recovery_real.py`): worker interruption, learner-state correction during inference, learner deletion during inference, obsolete or frozen worker. Verify no duplicate publication, no publication on invalidated learner state, no resurrection of erased evidence, correct recovery or safe failure, and complete accounting of starts and settlements.

## 7. Failure handling
A failed gate is a failed gate. Nothing is re-run to improve a number, no closed authorization is reused, and the failure is documented with its raw counts.
