# Documentation

Start with the [project README](../README.md). Then pick the path that fits what you want to know.

## By question

| You want to know | Read | Length |
|---|---|---|
| how to install and run it | [`INSTALL.md`](INSTALL.md), then [`DEMO.md`](DEMO.md) for the tutoring workflows | short |
| how the system works, in one page and then in detail | [`FINAL_SYSTEM_DESIGN.md`](../reports/EDUMAS3_M28/FINAL_SYSTEM_DESIGN.md) | long |
| every result, organised by engineering question, and how to check it | [`ENGINEERING_EVIDENCE.md`](ENGINEERING_EVIDENCE.md) | medium |
| why each design choice was made, with the alternatives that lost | [`FINAL_ENGINEERING_DECISION_REGISTER.md`](../reports/EDUMAS3_M28/FINAL_ENGINEERING_DECISION_REGISTER.md) (20 decisions) | long |
| which claims the evidence supports, and how strongly | [`CLAIM_EVIDENCE_MATRIX.md`](../reports/EDUMAS3_M28/CLAIM_EVIDENCE_MATRIX.md) | medium |
| which numbers you can recompute yourself | [`REPRODUCING.md`](REPRODUCING.md) | short |
| datasets, baselines and data classes | [`DATASET_AND_BASELINE_REGISTRY.md`](../reports/EDUMAS3_M28/DATASET_AND_BASELINE_REGISTRY.md) | medium |
| capacity, and what production would still need | [`PRODUCTION_CAPACITY_AND_SCALABILITY.md`](../reports/EDUMAS3_M28/PRODUCTION_CAPACITY_AND_SCALABILITY.md) | medium |
| the story behind each contribution, in prose | the three [engineering articles](https://qiaomuli150.github.io/EduMAS/) ([Markdown](../reports/EDUMAS3_M28/articles/)) | about 15 min each |
| licence and third-party material | [`LICENSE_DECISION.md`](LICENSE_DECISION.md), [`LICENSE_INVENTORY.md`](LICENSE_INVENTORY.md) | short |
| what changed in each release | [`../CHANGELOG.md`](../CHANGELOG.md), [`RELEASE_NOTES_v0.1.0.md`](RELEASE_NOTES_v0.1.0.md) | short |

## Reports

[`../reports/`](../reports/README.md) holds the evaluation record. `EDUMAS3_M28/` is current: the documents above, plus a protocol (`PROTOCOL_*.md`, fixed before the run) and a result (`*_RESULT*.md`, written after it) for each evaluation round. The other `EDUMAS3_M2*/` folders are the earlier rounds, kept as evidence for the decisions that cite them.

## Historical

These describe earlier architectures and may no longer match the code. They are kept for provenance:
[`EDUMAS3_ARCHITECTURE.md`](EDUMAS3_ARCHITECTURE.md), [`EDUMAS3_API_CONTRACTS.md`](EDUMAS3_API_CONTRACTS.md), [`EDUMAS3_PLAN.md`](EDUMAS3_PLAN.md), [`M10_DURABLE_EXECUTION.md`](M10_DURABLE_EXECUTION.md).

## Figures

Every chart is plain SVG regenerated from the files under `evidence/` (`scripts/m25/figures.py`, `scripts/m26/figures.py`, `scripts/m28/figures.py`; CI checks the article figures byte for byte). The architecture diagram is drawn by [`assets/make_architecture_svg.py`](assets/make_architecture_svg.py) in a light and a dark variant.
