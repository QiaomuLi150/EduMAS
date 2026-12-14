# Owner authorization: M28.1b live confirmation (campaign L)

On 2026-12-12 the owner replied "yes, authorized, go ahead with round two" to: "Do you want me to do a second round that fixes the three wrong-answer reading gaps offline, then asks you for a new authorization for a fresh live test with a new message file from ATG?"

The reply did not name limits. The assistant stated them in its next message ("the same ceilings as the first round: 200 offers, 400 generation starts and 600,000 tokens, serial on the shared model server. If you meant different limits, tell me before I start the live run") and the owner did not object before the run. They are therefore recorded as the ceilings; the run stops before exceeding them.

| Offers | Scored | Setup | Starts | Token commitments | Encoder requests | Encoder tokens | Interactions |
|---|---|---|---|---|---|---|---|
| 200 | 160 | 40 | 400 | 600,000 | 1,707 | 512,000 | 2,083 |

Conditions as for M28 and M28.1: local model only; serial under `/tmp/edumas_shared_inference_slot.lock`; no transfers; no ceiling increases; zero external automated grading calls; single-use run; ATG's file `HELDOUT_M281B.json` (sha256 `f4fa5caa6107aad3f559500700677db5823569a002ed4b31a8702f2aa544f660`) loaded by path at run time, not copied into the repository.
