# Owner authorization: M28.2b live confirmation (campaign O)

On 2026-12-12 the owner replied "yes, authorized, go ahead" to: "Do you authorize that live test, with at most 160 offers, 340 generation starts and 480,000 tokens?" — the test being `p8` against `p6` on 64 messages written by ATG (40 help, 24 chat), serial on the shared model server, with `p8` staying off if a gate fails. (The same question had been asked once before; the owner's intervening message was ATG's output and was not treated as authorization.)

| Offers | Scored | Setup | Starts | Token commitments | Encoder requests | Encoder tokens | Interactions |
|---|---|---|---|---|---|---|---|
| 160 | 128 | 32 | 340 | 480,000 | 1,365 | 409,600 | 1,667 |

The encoder and interaction ceilings were not named in the question; they are the M28-I ceilings scaled by 160/480 (the embedding service is local, not the language model).
Conditions as before: local model only; serial under `/tmp/edumas_shared_inference_slot.lock`; no transfers; no ceiling increases; zero external automated grading calls; single-use run; ATG's file `HELDOUT_M282B.json` (sha256 `ce6b534268eab3ef863fa92716034ef9e33efc87841e825e34abb73470ad7f9e`) loaded by path at run time, not copied into the repository.
