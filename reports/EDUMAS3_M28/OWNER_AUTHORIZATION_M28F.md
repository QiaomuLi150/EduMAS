# Owner authorization: M28-F live inference (campaigns FD, FQ, FR)

Recorded 2026-12-13. The owner's words, in reply to a request that listed the ceilings below and the three campaigns: **"yes, authorized, go ahead with FD, FQ and FR"**.

## What is authorized
Three fresh campaigns (the M28 campaigns D and R are spent and are not continued). The ceilings are hard limits, not targets; nothing is transferred between campaigns, raised or reused; zero external automated grading calls; serial provider execution under `/tmp/edumas_shared_inference_slot.lock`; no concurrent real-model execution.

| Campaign | Purpose | Offers | Generation starts | Token commitments | Encoder requests / tokens | Interactions |
|---|---|---|---|---|---|---|
| FD | targeted diagnostics (the single selection attempt, `PROTOCOL_M28F.md` section 4) | 12 | 48 | 72,000 | 64 / 16,000 | 200 |
| FQ | final defect confirmation (section 5); needs ATG's fresh message file | 100 (80 scored + up to 20 setup) | 400 | 600,000 | 512 / 153,600 | 600 |
| FR | exact-candidate browser and recovery at the final default (section 6) | 24 | 96 | 144,000 | 128 / 32,000 | 200 |
| Combined | | 136 | 544 | 816,000 | 704 / 201,600 | 1,000 |

## Order
FD first. FQ only if FD proceeds and ATG's file is frozen. FR only after the final default is selected.

## Added the same day
The owner then wrote: **"btw, try to finish the whole stage, i approve all"**. That answers the second question of the same request, so it also authorizes **downloading packages from PyPI for a container build from scratch** (`pip install` of `requirements/runtime.lock` and `requirements/app.txt` inside the image build), and nothing else: no model is downloaded, no shared service reconfigured.
FQ still needs ATG's fresh message file, which the protocol requires to be written independently of the developer; it cannot be substituted.

## Not authorized
Any publication, push, or licence choice. Any change to shared serving configuration. Downloading anything other than the packages above.
