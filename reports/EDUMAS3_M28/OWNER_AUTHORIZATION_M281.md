# Owner authorization: M28.1 live confirmation (campaign K)

On 2026-12-12 the owner replied "yes, authorized, go ahead" to: "Do you authorize that live run on the shared model server, with exactly those limits, once ATG's file is ready?" — limits stated in that question: up to **200 offers, 400 generation starts and 600,000 tokens**, serial.

Ceilings enforced by `scripts/m28/meter.py` (campaign K):

| Offers | Scored | Setup | Starts | Token commitments | Encoder requests | Encoder tokens | Interactions |
|---|---|---|---|---|---|---|---|
| 200 | 160 | 40 | 400 | 600,000 | 1,707 | 512,000 | 2,083 |

The encoder and interaction ceilings were not named in the owner's question; they are the M28-I ceilings scaled by 200/480 (the embedding service is local, not the language model).
Conditions as for M28: local model only; serial under `/tmp/edumas_shared_inference_slot.lock`; no transfers; no ceiling increases; zero external automated grading calls; single-use run; ATG's file `HELDOUT_M281.json` (sha256 `1e199144625dcb810e951f32c209e76e6517568dbcddf2e9039ed488b8c027f6`) is loaded by path at run time and not copied into the repository.
