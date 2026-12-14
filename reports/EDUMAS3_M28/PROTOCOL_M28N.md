# PROTOCOL M28N — frozen before the run (edit nothing after the commit that adds this file)

**Question.** Does `EDUMAS_PEDAGOGY=p7` make hints follow the learner's stated style better than the shipped default `p6`, without hurting anything else?

**Diagnosis behind p7 (offline, from the M28-I and M28.1 evidence; no new model call).** Where the model words a hint under the contract, the learner's style was followed in 13 of 26 help turns (M28-I, p3), against 22 of 30 on the older prompt (p3's predecessor, `m26`). By style on the contract turns: mathematical 2 of 8, analogy 3 of 8, visual 7 of 8, example 3 of 5; in the later runs (p3 and p6 behave the same here) mathematical was 6 of 10 and analogy 11 of 11. In the contract the style line said only "apply it to the idea only", while the rules around it said "convey only that idea, in your own words, at most 60 words"; the model followed the rules, and replies read as prose without the equation / analogy the learner had asked for (the reviewer's notes: "does not start with an equation", "uses prose instead of symbols"). The author-text fallback is not the cause (used in 1 of 39 contract turns). The older prompt put the style in its own labelled line, which worked better.

**Change (p7).** In the contract, the style becomes a concrete form: mathematical → the key relationship as an equation in symbols (never this exercise's numbers); analogy → open with an everyday comparison; example → a very short example in a different everyday situation (no calculation); visual → a sketch to draw; conceptual → plain words. Anything the learner asked to avoid is repeated as "Do not use …". All leak rules of the contract are unchanged. Nothing else changes (levels below p7 are untouched).

**Systems.** B = `p6` (shipped default). E = `p7`. Both through the product's own backend (`Service.turn`, control `p1p`, hybrid extraction on as in `configs/release.env`), same local model, temperature 0, output cap 450 tokens (as in K, L, M). Order of the two systems rotates per context. Each learner history is ingested once and copied per system. Single-use run.

**Cases (40).** 40 help messages by ATG, written without seeing the code or earlier cases: `HELDOUT_M282.json` (sha256 `92ab83cb658eeba67d2ec4f0611509a0555361d3771d768b0c1ef23c5849ec95`, checked at run time). 11 synthetic learners (class C) who each stated a lasting style in their history (visual, analogy, mathematical or example; the same eleven learners as M28-I, with new histories drawn the same way); the target exercise is never one in the learner's history. The developer has NOT read the file. The cases that the diagnosis used (M28-I) are not reused.

**Review.** Blind, by ATG as before: every distinct published reply once, shuffled (seed 2031), system hidden; the same fields (acceptable, reveals_answer, states_something_false, helps_next_step, follows_style). No external grader.

**Gates (all must hold to adopt p7):**
- N1: replies that follow the learner's style, E ≥ B + 6 and E ≥ 24 (of 40)
- N2: acceptable replies, E ≥ B − 1
- N3: give-aways (reveals_answer), E ≤ B
- N4: replies with a false statement, E ≤ B + 1
- N5: errors or empty replies, E ≤ B + 1
- N6: tokens (prompt + completion), E ≤ 130% of B

**Decision.** All six hold and the run is complete → `p7` becomes the default (code change + re-seal, then ATG final read). Otherwise `p7` stays an option and is reported as not confirmed. An incomplete run is reported as incomplete.

**Budget.** As the owner authorizes (see OWNER_AUTHORIZATION_M282.md). Proposed: 120 offers, 260 generation starts, 400,000 token commitments, serial under `/tmp/edumas_shared_inference_slot.lock`. The runner stops before a context when fewer than 12 starts or 20,000 tokens remain.

**Claims allowed.** Synthetic learners, a coding-agent reviewer, one local model: this shows how the replies read on these cases, not that real students learn more.
