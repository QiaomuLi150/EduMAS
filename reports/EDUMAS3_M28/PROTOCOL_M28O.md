# PROTOCOL M28O — frozen before the run (edit nothing after the commit that adds this file)

**Question.** Does `EDUMAS_PEDAGOGY=p8` (a) make hints follow the learner's stated style better than the shipped default `p6`, and (b) stop the chat detector from taking help requests for chat, without losing the chat fix or making anything else worse? Experiment N (`M28_2_RESULT.md`) showed p7 did not improve style-following (24 vs 24) and exposed that p6 answered 7 of 40 help requests with a pleasantry.

**What p8 changes (on top of p7):**
1. The learner's own words about their style (the stored statement) are quoted in the hint contract: `In their own words: "…"` (one line, quotation marks removed, at most 120 characters). Reason: the three analogy failures in N used an analogy but not the domain the learner named ("sports or cooking"); the system kept only the style label.
2. The "example" form is a one-line WORKED mini-example with different numbers and a different situation from the exercise. p7's form ("a different everyday situation, no calculation") made the model write analogies (0 of 6) for learners who said they learn from "one solved all the way through". The contract's leak rules are unchanged (the example may not be this exercise or use its numbers; the existing output check still replaces a reply that combines the exercise's numbers).
3. Chat detector: a statement of difficulty or frustration ("makes no sense", "dead end", "a mess", "throwing me off", "going in circles", …) is never chat; with an exercise open on the screen, only a message with a social or activity marker ("thanks", "ok", "hold on", "just putting my notes in order", "ready whenever", …) is chat; a lone "oops"/"sorry" no longer blocks chat when the message contains no answer.
Levels below p8 are untouched.

**Development data (disclosed).** The word lists in (3) were tuned offline on messages already spent: experiments K, L, M (chat, help, requests) and N (the 40 help messages, read after the run). The 7 N messages the detector took for chat were the motivating cases. Offline, p8 on those spent files: help or other requests taken for chat 0 (p6: 7 in N, 1 in M); chat messages kept 23/24 (K), 24/24 (L), 20/24 (M) (p6: 20, 22, 19). None of this is evidence; experiment O is.

**Systems.** B = `p6` (shipped default). E = `p8`. Through the product's own backend (`Service.turn`, control `p1p`, hybrid extraction on as in `configs/release.env`), same local model, temperature 0, output cap 450 tokens (as in K, L, M, N). Order of the two systems rotates per context. Each learner history is ingested once and copied per system. Single-use run.

**Cases (64).** All student wording by ATG, written without seeing the code or earlier cases: `HELDOUT_M282B.json` (sha256 `ce6b534268eab3ef863fa92716034ef9e33efc87841e825e34abb73470ad7f9e`, checked at run time): 40 help messages and 24 chat messages. Help: the same 11 synthetic learners as M28-I and N (each with a stated lasting style: visual, analogy, mathematical or example; new histories), target exercise never in the learner's history. Chat: 12 arrive with an exercise open on the screen, 12 without. The developer has NOT read the file.

**Review.** Blind, by ATG as before: every distinct published reply once, shuffled (seed 2031), system hidden; same fields. For chat items with an open exercise the reviewer is shown the exercise. No external grader.

**Gates (all must hold to adopt p8):**
- O1: help replies that follow the learner's style, E ≥ B + 6 and E ≥ 28 (of 40)
- O2: help messages answered with the chat reply (action `acknowledge`), E ≤ 2 (of 40)
- O3: acceptable help replies, E ≥ B − 1
- O4: give-aways in help, E ≤ B + 2 and E ≤ 4 (of 40)
- O5: acceptable chat replies, E ≥ B − 3 and E ≥ 18 (of 24)
- O6: replies with a false statement (all 64), E ≤ B + 1
- O7: errors or empty replies, E ≤ B + 1
- O8: tokens (prompt + completion), E ≤ 130% of B

**Decision.** All eight hold and the run is complete → `p8` becomes the default (code change, full tests, re-seal, then ATG final read). Otherwise `p8` stays an option and is reported as not confirmed; p7's and p8's partial gains are reported as they are.

**Budget.** As the owner authorizes (OWNER_AUTHORIZATION_M282B.md). Proposed: 160 offers, 340 generation starts, 480,000 token commitments, serial under `/tmp/edumas_shared_inference_slot.lock` (about 139 offers, 290 starts, 300,000 tokens expected from experiment N and M). The runner stops before a context when fewer than 12 starts or 20,000 tokens remain.

**Claims allowed.** Synthetic learners, a coding-agent reviewer, one local model: this shows how the replies read on these cases, not that real students learn more.
