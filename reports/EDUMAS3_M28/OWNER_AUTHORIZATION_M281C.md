# Owner authorization: M28.1c live confirmation (campaign M)

On 2026-12-12 the owner replied "yes, authorized, go ahead with round three" to: "Do you authorize a third round: ATG writes another new message file, I run the same 80-context live test of p6 against p3 on the shared model server, with the same limits as before (200 offers, 400 generation starts and 600,000 tokens)?"

| Offers | Scored | Setup | Starts | Token commitments | Encoder requests | Encoder tokens | Interactions |
|---|---|---|---|---|---|---|---|
| 200 | 160 | 40 | 400 | 600,000 | 1,707 | 512,000 | 2,083 |

Conditions as before: local model only; serial under `/tmp/edumas_shared_inference_slot.lock`; no transfers; no ceiling increases; zero external automated grading calls; single-use run; ATG's file `HELDOUT_M281C.json` (sha256 cfd45adf73e86ff9854deca5ae02c5b735e0121638b1d6f85fd8ecef3ea6fbb3) loaded by path at run time, not copied into the repository.
