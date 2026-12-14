# Resource reconciliation (M27)

Used / ceiling. Counters: `results/m27/meters/`. Every request was booked before it was sent; nothing was refunded or moved between campaigns.

| Campaign | Offers | Model requests | Tokens | Encoder requests | Encoder tokens | Interactions |
|---|---|---|---|---|---|---|
| D development (fault model check) | 40 / 40 | 40 / 160 | 30,058 / 240,000 | 32 / 128 | 1,581 / 32,000 | 0 / 400 |
| K experiment A | 192 / 210 (180 scored, 12 setup) | 365 / 630 | 673,783 / 945,000 | 188 / 4,096 | 337,718 / 1,228,800 | 0 / 600 |
| V experiment B | 274 / 360 (250 scored, 24 setup) | 747 / 1,440 | 1,457,810 / 2,160,000 | 218 / 2,048 | 32,663 / 614,400 | 0 / 800 |
| I experiment C | 265 / 270 (180 scored, 85 setup) | 518 / 1,080 | 1,053,638 / 1,620,000 | 150 / 4,096 | 14,675 / 1,228,800 | 289 / 4,000 |
| R browser | 11 / 20 | 19 / 80 | 49,595 / 120,000 (booked estimate) | 3 / 128 | 295 / 32,000 | 11 / 100 |
| **Total** | **782 / 900** | 1,689 | 3,264,884 | 591 | 386,932 | 300 |

- All generation ran one request at a time under `/tmp/edumas_shared_inference_slot.lock`. This is not a claim of exclusive use of the host.
- No shared service configuration was changed. No model was downloaded.
- No external automated grading calls. Blind reviews were done by an independent coding agent, relayed by the owner.
