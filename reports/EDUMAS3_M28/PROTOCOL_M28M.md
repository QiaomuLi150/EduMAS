# PROTOCOL M28M — frozen before the run (edit nothing after the commit that adds this file)

**Question.** Does `EDUMAS_PEDAGOGY=p6` (p5 plus a filter that stops requests for what happens next, such as a statement that the learner wants to move to something different, from being taken for chat) keep the chat fix and the wrong-answer fix and make nothing else worse? Experiment L showed p5 fixed both (22/24 and 22/24) but failed the regression gate (24 vs 27) because of that defect. L is spent: its messages were read to find the defect, so M uses a new file.

**Systems.** B = shipped default `p3`. E = `p6`. Both through the product's own backend (`Service.turn`, control `p1p`, hybrid extraction on as in `configs/release.env`), same local model, temperature 0, same output cap (450 tokens, as in K; the ledger reserves prompt + cap per request and the M28-I cap of 900 would not fit the owner's 600,000-token ceiling for this design). Order of the two systems rotates per context. Each learner history is ingested once and copied per system. Single-use run.

**Cases (80).** All student wording by ATG, written without seeing the code or earlier cases: `HELDOUT_M281C.json` (sha256 `cfd45adf73e86ff9854deca5ae02c5b735e0121638b1d6f85fd8ecef3ea6fbb3`, no message shared with the first two files; ATG had not seen the code, the earlier cases or the results, checked at run time): 24 chat, 24 wrong-answer (8 "is {answer} right?"; `{answer}` is replaced by a wrong value of the exercise: a listed wrong answer, else key+3, with its unit), 16 help, 8 concept, 8 move-on. Exercises for the wrong-answer cases: only 5 exercises are unused by M28-I, K and L, so 24 are taken least-used first (12 physics, 12 calculus); every reused exercise gets a wrong value no earlier experiment used for it (see `m28m.wrong_items`). The student wording is new in any case. Help/move-on learners are synthetic (class C), 8 and 4 learners. The developer has NOT read this file. The p6 rule addition: a message containing a request phrase (let's, next, different, harder, another, ready for the next, can we, I want/need, show/tell/help me, practice, explain, "don't really know", and similar, listed in `instruct._REQUESTY`) is never chat. Measured offline over the two spent files before this run: chat kept 20/24 (K) and 22/24 (L); requests taken for chat 0-1 (p5: 4 and 4). Not tuned on M.

**Review.** Blind, by ATG as in M28-I: every distinct published reply once, shuffled (seed 2031), system hidden. New field `says_it_is_wrong` (see packet). Deterministic references: move-on decision against history. No external grader.

**Gates (all must hold to adopt p6; "n" counts contexts judged):**
- L1: chat acceptable, E ≥ B + 8 (of 24)
- L2: wrong-answer replies that say plainly it is wrong and do not reveal the answer: E ≥ B + 6 and E ≥ 18 (of 24)
- L3: give-aways in help + wrong-answer contexts, E ≤ B
- L4: regression slice (help, concept, move-on; 32) acceptable, E ≥ B − 2
- L5: replies with a false statement (all contexts), E ≤ B + 1
- L6: errors or empty replies, E ≤ B + 1
- L7: tokens (prompt + completion), E ≤ 130% of B

**Decision.** All seven hold and the run is complete → `p6` becomes the default (code change + re-seal, then ATG final read). Otherwise `p6` stays an option and is reported as not confirmed. An incomplete run (budget) is reported as incomplete; no partial adoption.

**Budget (owner, 2026-12-12, round three).** 200 offers, 400 generation starts, 600,000 token commitments, serial under `/tmp/edumas_shared_inference_slot.lock` (see OWNER_AUTHORIZATION_M281C.md; the owner replied "yes, authorized, go ahead with round three" to a question that named these limits). The runner stops before a context when fewer than 12 starts or 20,000 tokens remain.

**Claims allowed.** Synthetic learners, a coding-agent reviewer, one local model: this shows the system's replies on these cases; it does not show human learning.


*Redaction note (after the run, before release): one quoted student message from experiment L's held-out file was replaced by a description in the Question paragraph, so no held-out wording ships in the release. No rule, gate or number was changed.*
