# Owner authorization: M28 live inference

On 2026-12-11 the owner replied: "yes, I approve running M28's live tests within those limits".

Approved ceilings (brief section 13; enforced by `scripts/m28/meter.py`):

| Campaign | Offers | Generation starts | Token commitments | Encoder requests | Encoder tokens | Interactions |
|---|---|---|---|---|---|---|
| D diagnostics | 24 | 96 | 144,000 | 128 | 32,000 | 400 |
| P selection | 200 | 800 | 1,200,000 | 2,048 | 614,400 | 1,800 |
| I confirmation | 480 | 1,920 | 2,880,000 | 4,096 | 1,228,800 | 5,000 |
| R browser | 20 | 80 | 120,000 | 128 | 32,000 | 100 |
| Total | 724 | 2,896 | 4,344,000 | 6,400 | 1,907,200 | 7,300 |

Conditions: local model only; serial under `/tmp/edumas_shared_inference_slot.lock`; no transfers between campaigns; no ceiling increases; zero external automated grading calls; single-use runs.
