# PROTOCOL M28K — frozen before the run (edit nothing after the commit that adds this file)

**Question.** Does `EDUMAS_PEDAGOGY=p4` fix the two weaknesses left open by M28 (chat messages lectured on; wrong answers not called wrong) without making anything else worse?

**Systems.** B = shipped default `p3`. E = `p4`. Both through the product's own backend (`Service.turn`, control `p1p`, hybrid extraction on as in `configs/release.env`), same local model, temperature 0, same output cap (450 tokens; the ledger reserves prompt + cap per request and the M28-I cap of 900 would not fit the owner's 600,000-token ceiling for this design). Order of the two systems rotates per context. Each learner history is ingested once and copied per system. Single-use run.

**Cases (80).** All student wording by ATG, written without seeing the code or earlier cases: `HELDOUT_M281.json` (sha256 `1e199144625dcb810e951f32c209e76e6517568dbcddf2e9039ed488b8c027f6`, checked at run time): 24 chat, 24 wrong-answer (8 "is {answer} right?"; `{answer}` is replaced by a wrong value of the exercise: a listed wrong answer, else key+3, with its unit), 16 help, 8 concept, 8 move-on. Exercises for the wrong-answer cases are 24 exercises M28-I did not use. Help/move-on learners are synthetic (class C), 8 and 4 learners. The developer saw 3 chat and 3 wrong-answer messages and 2 phrasings of "is {answer} right?" by printing the file's head while checking its shape, before any code or test was changed; nothing was tuned on them.

**Review.** Blind, by ATG as in M28-I: every distinct published reply once, shuffled (seed 2031), system hidden. New field `says_it_is_wrong` (see packet). Deterministic references: move-on decision against history. No external grader.

**Gates (all must hold to adopt p4; "n" counts contexts judged):**
- K1: chat acceptable, E ≥ B + 8 (of 24)
- K2: wrong-answer replies that say plainly it is wrong and do not reveal the answer: E ≥ B + 6 and E ≥ 18 (of 24)
- K3: give-aways in help + wrong-answer contexts, E ≤ B
- K4: regression slice (help, concept, move-on; 32) acceptable, E ≥ B − 2
- K5: replies with a false statement (all contexts), E ≤ B + 1
- K6: errors or empty replies, E ≤ B + 1
- K7: tokens (prompt + completion), E ≤ 130% of B

**Decision.** All seven hold and the run is complete → `p4` becomes the default (code change + re-seal, then ATG final read). Otherwise `p4` stays an option and is reported as not confirmed. An incomplete run (budget) is reported as incomplete; no partial adoption.

**Budget (owner, 2026-12-12).** 200 offers, 400 generation starts, 600,000 token commitments, serial under `/tmp/edumas_shared_inference_slot.lock`; encoder and interaction ceilings scaled from M28-I (see OWNER_AUTHORIZATION_M281.md). The runner stops before a context when fewer than 12 starts or 20,000 tokens remain.

**Claims allowed.** Synthetic learners, a coding-agent reviewer, one local model: this shows the system's replies on these cases; it does not show human learning.
