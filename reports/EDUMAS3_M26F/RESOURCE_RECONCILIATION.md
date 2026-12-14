# Model usage against the M26-F ceilings

All figures are used / ceiling. Tokens are admitted reservations, which are never refunded, so actual use is lower. Nothing was transferred between campaigns and no ceiling was raised. No external automated grading.

| Campaign | Offers | Generation starts | Generation tokens | Ingested interactions | Source |
|---|---|---|---|---|---|
| M26-D (defect and recovery checks) | 32 / 32 | 45 / 128 | 65,157 / 192,000 | not metered (a few seeded records per case) / 400 | `evidence/m26f/d/ledger.json`, `meter.json` |
| M26-P (design comparison) | 160 / 288 | 489 / 768 | 575,449 / 1,152,000 | 1,030 / 8,000 | `evidence/m26f/p/summary.json` |
| M26-I (integrated evaluation) | 231 / 240 (rehearsal included) | 471 / 720 | 885,194 / 1,080,000 | 343 / 1,200 | `evidence/m26f/i/summary.json` |
| **Total** | **423 / 560** | **1,005 / 1,616** | **1,525,800 / 2,424,000** | | |

Encoder requests and tokens: 0 in all three (retrieval ran without an embedding server).

The M26-D offer ceiling is used up, which is why the final browser check uses a stand-in model.

## Outside these ceilings
Before the M26-F brief, M26 ran live checks under separate owner approvals (at most 100, 150 and 40 requests): `../EDUMAS3_M26/`.

## Run discipline
Model `Qwen/Qwen3.8-27B-INT4` on a shared local server, one campaign at a time under a lock file. Each comparison (P, I) ran once on a clean tree. Serving settings were not changed.
