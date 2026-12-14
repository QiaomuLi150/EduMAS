# Owner authorization: M28.2 live confirmation (campaign N)

On 2026-12-12 the owner replied "yes, authorized, go ahead" to: "Do you authorize that live test, with at most 120 offers, 260 generation starts and 400,000 tokens?" — the test being `p7` against `p6` on 40 help messages written by ATG, serial on the shared model server, with `p7` staying off if a gate fails.

| Offers | Scored | Setup | Starts | Token commitments | Encoder requests | Encoder tokens | Interactions |
|---|---|---|---|---|---|---|---|
| 120 | 80 | 40 | 260 | 400,000 | 1,024 | 307,200 | 1,250 |

The encoder and interaction ceilings were not named in the question; they are the M28-I ceilings scaled by 120/480 (the embedding service is local, not the language model).
Conditions as before: local model only; serial under `/tmp/edumas_shared_inference_slot.lock`; no transfers; no ceiling increases; zero external automated grading calls; single-use run; ATG's file `HELDOUT_M282.json` (sha256 `92ab83cb658eeba67d2ec4f0611509a0555361d3771d768b0c1ef23c5849ec95`) loaded by path at run time, not copied into the repository.
