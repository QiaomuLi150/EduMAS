# Blind-grading packets

Human grading packets for the engineering articles, so the agent-graded results can be checked by people. **Nothing here has been graded.** The automatic and agent grades exist only inside each packet's sealed answer key.

| Packet | Article | Contents | Status |
|---|---|---|---|
| `B_experiment1/` | B, experiment 1 (five memory designs) | 40 replies, 8 per design, 4 hint + 3 skip + 1 factual per design | ready to grade |
| (not here) | C, the 100-context comparison | 40 replies, 10 per system | prepared by the owner, not distributed; not graded |

**Why the Article C packet is not here.** It is built from the replies of the 100-context comparison, which are committed only in redacted form (`evidence/m28/i/rows_redacted.jsonl`), so it cannot be rebuilt from this repository. Releasing that text is the owner's decision. Some replies from later rounds are committed (`evidence/m28/{k,n,o,q}/rows.jsonl`); they are not what this packet samples.

**When grades come in.** `python scripts/m28/human_agreement.py --packet B --grades filled_sheet.csv` asks for the passphrase, checks the opened key against the commitment, and prints percent agreement, Cohen's kappa and a confusion table per question. `--write` also puts that text into the article's pending section. For C add `--packet C --packet-dir <folder holding the packet>`. A file with only an `item` and a `score` column (yes or no) is accepted; `score` is read as `acceptable`.

**What the sealed key is.** `B_experiment1/ANSWER_KEY.sealed` is encrypted with a passphrase that is not in the repository. `KEY_COMMITMENT.txt` holds the SHA-256 of the plaintext key, so the opened key can be checked. The key can also be rebuilt from the seed with the script, so a lost passphrase loses nothing. This is a seal against accidental peeking by graders, not a security boundary.

**Limits of the sample.** 40 replies from 12 synthetic learners and one run; it can show whether a person agrees with the agent's grades on these replies, not how good any design is. The replies come from five designs, so per-design agreement rests on 8 items each.
