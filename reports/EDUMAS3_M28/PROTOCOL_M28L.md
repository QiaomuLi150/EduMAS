# PROTOCOL M28L — frozen before the run (edit nothing after the commit that adds this file)

**Question.** Does `EDUMAS_PEDAGOGY=p5` (p4 plus the reading fixes made after experiment K failed its wrong-answer gate: 13 of 24 against a bar of 18) fix the wrong-answer weakness, keep the chat fix, and make nothing else worse? K is spent: its messages were read to diagnose the failure, so L uses a new file.

**Systems.** B = shipped default `p3`. E = `p5`. Both through the product's own backend (`Service.turn`, control `p1p`, hybrid extraction on as in `configs/release.env`), same local model, temperature 0, same output cap (450 tokens, as in K; the ledger reserves prompt + cap per request and the M28-I cap of 900 would not fit the owner's 600,000-token ceiling for this design). Order of the two systems rotates per context. Each learner history is ingested once and copied per system. Single-use run.

**Cases (80).** All student wording by ATG, written without seeing the code or earlier cases: `HELDOUT_M281B.json` (sha256 `f4fa5caa6107aad3f559500700677db5823569a002ed4b31a8702f2aa544f660`, no message shared with the first file; ATG had not seen the code, the earlier cases or the results, checked at run time): 24 chat, 24 wrong-answer (8 "is {answer} right?"; `{answer}` is replaced by a wrong value of the exercise: a listed wrong answer, else key+3, with its unit), 16 help, 8 concept, 8 move-on. Exercises for the wrong-answer cases are 24 exercises that neither M28-I nor experiment K used (16 physics, 8 calculus; only 8 unused calculus exercises remained). Help/move-on learners are synthetic (class C), 8 and 4 learners. The developer has NOT read this file. The p5 fixes were made after reading the 11 missed messages of the first file (experiment K), which is why this file is new. p5 rule additions: "is X right?" found however the sentence begins; value cues such as "looks like", "pretty sure", "I wrote down", "I'm landing on", "came out to"; a value the model-assisted reader declined as an answer is still checked when the learner asked about it.

**Review.** Blind, by ATG as in M28-I: every distinct published reply once, shuffled (seed 2031), system hidden. New field `says_it_is_wrong` (see packet). Deterministic references: move-on decision against history. No external grader.

**Gates (all must hold to adopt p5; "n" counts contexts judged):**
- L1: chat acceptable, E ≥ B + 8 (of 24)
- L2: wrong-answer replies that say plainly it is wrong and do not reveal the answer: E ≥ B + 6 and E ≥ 18 (of 24)
- L3: give-aways in help + wrong-answer contexts, E ≤ B
- L4: regression slice (help, concept, move-on; 32) acceptable, E ≥ B − 2
- L5: replies with a false statement (all contexts), E ≤ B + 1
- L6: errors or empty replies, E ≤ B + 1
- L7: tokens (prompt + completion), E ≤ 130% of B

**Decision.** All seven hold and the run is complete → `p5` becomes the default (code change + re-seal, then ATG final read). Otherwise `p5` stays an option and is reported as not confirmed. An incomplete run (budget) is reported as incomplete; no partial adoption.

**Budget (owner, 2026-12-12, round two).** 200 offers, 400 generation starts, 600,000 token commitments, serial under `/tmp/edumas_shared_inference_slot.lock` (see OWNER_AUTHORIZATION_M281B.md; the limits were restated by the assistant and not objected to). The runner stops before a context when fewer than 12 starts or 20,000 tokens remain.

**Claims allowed.** Synthetic learners, a coding-agent reviewer, one local model: this shows the system's replies on these cases; it does not show human learning.
