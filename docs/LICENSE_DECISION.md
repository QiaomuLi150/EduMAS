# Licence and IP clearance: decision document for the owner

**Decision (v0.1.0): the owner selected Apache-2.0 for the repository and stated that EduMAS is an independently developed personal project over which the owner's university claims no intellectual-property rights.** The text below is the comparison that informed the choice. This document compares the two permissive options the project considered and lists what must be cleared first. It is engineering input, **not legal advice**; the university, funder or employer may impose terms that override a preference expressed here.

## 1. What a software licence does and does not cover
A licence on the code does **not** automatically license anything else in the repository, and it cannot license what the owner does not hold. Three groups of material need separate answers:
| Group | Examples | Who decides |
|---|---|---|
| Code written for the project | `src/`, `scripts/`, `tests/`, `demo/`, `deploy/` | the owner, after IP clearance |
| Authored educational content | `data/` (15 concepts, 61 exercises, hint ladders, keys), the three articles, the reports | the owner; may take a different licence from the code (for example a Creative Commons licence for prose), and has **not** been reviewed by an educator |
| Third-party material | Python dependencies, textbook text, benchmarks, model weights | their own licences; see section 4 |

## 2. MIT or Apache-2.0
| | MIT | Apache-2.0 |
|---|---|---|
| Length and clarity | very short | longer, more explicit |
| Attribution | keep the copyright notice and licence text | keep the licence and notices; ship a `NOTICE` file if one exists; mark files you changed |
| **Patents** | no express grant | **express patent grant** from each contributor, ended for a licensee who sues over patents in the work |
| Redistribution and derivative works | allowed, including closed source | allowed, including closed source, with the conditions above |
| Contributions | no clause (inbound = outbound by convention) | contributions are under the licence unless stated otherwise |
| Trademarks | not mentioned | not licensed (explicitly) |
| Compatibility | compatible with nearly everything | compatible with GPL-3.0, **not** with GPL-2.0-only |
| Fit with this project's dependencies (permissive MIT/BSD/Apache, plus LGPL and MPL used unmodified) | yes | yes |

**Recommendation for consideration: Apache-2.0**, because of its express patent grant and its explicit handling of contributions and notices; **MIT remains an acceptable alternative** if simplicity matters more. Neither is applied. **Engineering view.** Both fit the dependency set. Apache-2.0 gives users and contributors an express patent position and is common for infrastructure-style research code; MIT is the lightest and easiest to adopt. The practical difference for this project is the patent grant against simplicity. The owner, with the university's counsel if applicable, should choose. A weak-copyleft or non-commercial licence would conflict with part of the dependency set or reduce reuse and was not considered.

**Keep the licences separate.** Code, the engineering articles, the authored course content and any research materials can carry different licences (for example Apache-2.0 for code and a Creative Commons licence for the articles and content); third-party textbooks, external datasets and model weights keep their own terms and are not covered by anything the project applies. Do not assume the project owner is the sole rightsholder of everything in the repository.

## 3. IP clearance checklist (before any publication or push)
1. **Ownership.** Who owns the code and the authored content: the owner, the university, a funding body? Is a university technology-transfer or open-source release approval needed?
2. **Contributions.** Large parts of the code and text were produced with AI coding assistance and reviewed by AI coding agents. Confirm what the institution's policy and the applicable law say about ownership and disclosure of AI-assisted work, and whether the repository should state it.
3. **Third-party code.** `docs/LICENSE_INVENTORY.md` lists dependencies by declared licence. Confirm that no copied third-party source is in the tree (none is known; the development repository contains folders that are **not** in the release copy).
4. **Names.** "EduMAS" as a name or mark: check for conflicts.
5. **Personal and institutional data.** The release holds no student data; all learners are synthetic. The export scanner checks for e-mail addresses, credentials, database files and machine paths. The owner should still read `RELEASE_MANIFEST.json`.
6. **Funder and publication terms.** Open-access, data-sharing or embargo conditions.

## 4. What must stay outside the public artifact
| Material | Why |
|---|---|
| MRBench V2 and SciBench text, MathDial material | benchmark licences (MRBench V2 MathDial part: CC BY-SA 4.0; SciBench: textbook origin unclear); read locally, never redistributed. The scanner drops the files that quote them |
| EdNet | CC BY-NC 4.0, non-commercial research use |
| Textbook passages (897) | CC BY-SA text is not stored in the repository; OpenStax forbids ingestion into generative AI and is excluded everywhere |
| The reviewing coding agent's held-out message files and the blind keys of live rounds that contain benchmark text | restricted evaluation material (hashes are recorded; the export scan checks for their wording) |
| Model weights (`Qwen/Qwen3.8-27B-INT4`, `Qwen/Qwen3-VL-Embedding-2B`) | each model's own licence; not distributed; check before deployment |
| The development repository history | holds benchmark files and a committed virtual environment; **never push it**: publish only the revision-pinned sanitized export |

Dependencies that need a note: **psycopg and psycopg-binary (LGPL-3.0)** are used unmodified as installed libraries (keep their licence text and let users replace them); **certifi and tqdm (MPL-2.0)** are unmodified.

## 5. What the owner decides
- [x] Licence for the code: MIT / Apache-2.0 / other. Decided: Apache-2.0 (`LICENSE`, `NOTICE`).
- [x] Licence for authored content (course data, articles, reports): same as code, or a separate licence. Decided: the same licence unless a file says otherwise (`NOTICE`).
- [ ] Copyright holder line and institutional approvals obtained.
- [ ] Whether the course content may be published before educator review.
- [x] Remote, repository name and visibility; hosted CI enabled. Done: public repository `QiaomuLi150/EduMAS`; `.github/workflows/ci.yml` runs on GitHub Actions.

Once decided: add `LICENSE` (and `NOTICE` for Apache-2.0), add the notice to the README, regenerate `docs/LICENSE_INVENTORY.md`, re-run the export from a pinned revision and the clean-room check.
