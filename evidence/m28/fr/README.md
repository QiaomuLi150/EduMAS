# Campaign FR: exact-candidate application and recovery (real model, final default)

Revision under test: `4eaa48308dbce3bca4b863a1e47cdf1eb20d9ee5` (code identical to the sealed candidate except where `EXACT_CANDIDATE_APPLICATION_AND_RECOVERY.md` says otherwise). `EDUMAS_PEDAGOGY` unset, so the code default `p9`; release configuration `configs/release.env`; model `Qwen/Qwen3.8-27B-INT4`; 2026-12-13 17:47 to 17:53 UTC; serial under the shared slot lock; each script run once (single use).

| File | What it is |
|---|---|
| `recovery.json`, `recovery_live.log`, `recovery_ledger.json` | `scripts/m28/recovery_final.py`: four faults during a real generation. **4 of 4 passed.** |
| `browser/browser_real.json` (same bytes as `browser.json`), `browser/transcript.json`, `browser/*.png`, `browser_live.log` | `scripts/m28/browser_final.py live`: the Streamlit application, the HTTP tutor server, the database and the real model, driven by a browser. **24 of 25 checks passed; one failed** (below) |
| `meter.json` | the FR campaign meter after both runs (offers 15 of 24, generation starts 24 of 96, token commitments 50,461 of 144,000, encoder requests 0 of 128, encoder tokens 0 of 32,000, interactions 11 of 200) |

## The failed check, `mechanics_wrong_answer_recorded`
The check expects the progress record for the mechanics exercise to read `<item> - independent - incorrect`. The script, one step earlier, asks the tutor for a nudge on that same exercise, so the product correctly records the wrong answer as **hinted**: the screenshot `browser/3_mechanics_and_depth.png` shows `I-F1 - hinted - incorrect - answered 0` in the progress panel, and the tutor's reply to "I got 0 N" begins "0 N isn't quite right" (`browser/transcript.json`). The expectation in the check is wrong, not the product: the same script's calculus part expects a helped answer *not* to count as independent. The step and its check are new in this script (the earlier 22-check browser run did not answer a mechanics exercise), and the rehearsal with the scripted stand-in model passed all 25 checks, so there the nudge did not register as a shown hint and the record read `independent`; only the real model exposed the wrong expectation.

It is recorded here as a failed check. The run is not repeated (single use; a repeat of the whole run would also not fit in the FR ceilings: 9 offers are left) and the script is not corrected, so that it stays the script that produced this evidence.

The `observed` entry `mechanics_wrong_answer_reply_says_not_right: false` is informational and wrong in the same direction: its pattern does not match "isn't quite right".

## What these runs do not show
Four recovery runs and one browser session are an end-to-end demonstration, not a reliability rate. The model call counts differ between runs and from the earlier ones (see the article on stale checkpoints). One synthetic learner, one model, one machine.
