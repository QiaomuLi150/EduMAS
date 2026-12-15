# Blind-grading packets

Human grading packets for the engineering articles, so the agent-graded results can be checked by people. **Nothing here has been graded.** The automatic and agent grades exist only inside each packet's sealed answer key.

| Packet | Article | Contents | Status |
|---|---|---|---|
| `B_experiment1/` | B, experiment 1 (five memory designs) | 40 replies, 8 per design, 4 hint + 3 skip + 1 factual per design | ready to grade |
| (none) | C | | **not possible from this repository** |

**Why there is no packet for Article C.** Its comparisons are scored on replies to messages that were written by a coding agent, and the message files and the reply text are deliberately not distributed (only redacted rows with lengths and grades are committed, and the case files are recorded by hash). A packet needs the reply text. Building one means releasing text the project decided to withhold, so that is the owner's decision. If the owner releases a sample, `scripts/m28/build_blind_packet_b.py` is the template: sample per arm, drop labels and grades, seal the key.

**What the sealed key is.** `B_experiment1/ANSWER_KEY.sealed` is encrypted with a passphrase that is not in the repository. `KEY_COMMITMENT.txt` holds the SHA-256 of the plaintext key, so the opened key can be checked. The key can also be rebuilt from the seed with the script, so a lost passphrase loses nothing. This is a seal against accidental peeking by graders, not a security boundary.

**Limits of the sample.** 40 replies from 12 synthetic learners and one run; it can show whether a person agrees with the agent's grades on these replies, not how good any design is. The replies come from five designs, so per-design agreement rests on 8 items each.
