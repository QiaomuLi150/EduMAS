# M28-R final owner report: release, reproducibility and publication qualification

## Status, reported separately
| | |
|---|---|
| **PASS** | final architecture preserved (application source identical to `candidate-edumas3-m28f`; three seals intact); SIGKILL defect resolved (test-harness cause, 60 of 60); browser expectation corrected offline with a four-case regression (original 24 of 25 kept); native suite 2,368 passed 0 failed; clean-room copy 2,244 passed 0 failed, and again in a **fresh virtual environment** built from `requirements/dev.lock` with a minimal environment (2,239 passed 0 failed, 130 skipped); container pass; sanitized export 851 files, scan 0 unreviewed; engineering evidence index, README, install, demo and licence-decision documents; three articles with an evidence index and an owner-review package; reproduction commands checked |
| **PARTIAL** | reproduction of the earlier analyses: of the five checked, three reproduce from committed evidence (M25 experiment 1, the two M26 comparisons) and two cannot run here (the M25 reader needs a local case file; M27 experiment 4's rows are not distributed); both are classified in `docs/ENGINEERING_EVIDENCE.md`, not hidden |
| **FAIL** | none |
| **BLOCKED** (owner or external) | licence selection and IP clearance; any push or publication; hosted GitHub Actions CI (never run, needs a remote); independent assurance of the M28-R revision (ATG packet prepared); educator review; real authentication; real-student study |

## The bottom line
The system is unchanged. What this stage did is make it **trustworthy to inspect**: it removed the one intermittent test failure (a test racing a 1 s lease against the scheduler), corrected the one failed browser expectation without rewriting history, wrote the documents an outside engineer needs, and qualified the sanitized artifact. **Release readiness is not claimed**: licence, IP clearance, hosted CI and independent qualification are pending.

## What changed
| Kind | Detail |
|---|---|
| Application source | **none** (tree `d79b8b9444d4c5329811da94b9f5d4076faab145`) |
| Tests and scripts | deterministic process-death test; `--clock-skew` worker hook; four-combination assistance-record regression; one browser-script expectation; hosted-CI workflow hardened (never run) |
| Documentation | `README.md` rewritten; `docs/ENGINEERING_EVIDENCE.md`, `INSTALL.md`, `DEMO.md`, `LICENSE_DECISION.md`, `REPRODUCING.md` (verified commands); capacity document (five questions kept apart); articles A, B, C refined; `ARTICLE_EVIDENCE_INDEX.md`; reliability closure report; matrix, register and design updated |

## Results
| Check | Result |
|---|---|
| SIGKILL test | old version failed 1 of 8 at load ~185; first worker fenced early in 8 of 24 runs; early-fenced runs still recovered (19 of 20 invariant-clean, 1 conservative over-charge); fixed version **60 of 60** |
| Native suite (PostgreSQL + Qdrant), tested revision `20b2f76` | **2,368 passed, 0 failed**, 26 skipped, 2 deselected, 5 expected failures |
| Clean-room copy | 2,244 passed, 0 failed, 125 skipped |
| `p9` differential vs sealed M28.1 | 120 pairs identical; `p9` differs from `p6` in exactly 3 scenarios |
| Container | build, start, smoke, restart pass; `p9` inside |
| Export scan | 851 files; 0 unreviewed overlaps with 7 reviewer files; benchmark-text files dropped as before |
| Articles | 12 of 12 code excerpts exact; 3 of 3 figures regenerate identically |

## The scanner finding on the native CI log
The release scanner dropped the sealed log `evidence/m28/f/ci_native_58f8037.txt` (kept in the development repository, not in the public copy) for a "secret". I checked privately: it is the fixed password of the disposable, loopback-only test PostgreSQL container, printed inside a pytest environment dump (the dump listed four variables, none sensitive). `scripts/m25/native_infra.sh` declares it "not a secret". **Judged a false positive for credential exposure; no rotation or repository clean-up is needed.** No credential is reproduced in any report. The sealed original is untouched; a redacted copy ships in the release.

## Fresh-environment clean-room (after your PyPI authorization)
New copy of the export of `98b64e1`, new virtual environment from `requirements/dev.lock` only, run with `env -i`: **2,239 passed, 0 failed**, 130 skipped, 2 deselected, 5 expected failures (`evidence/m28/m28r_reliability/ci_cleanroom_fresh_venv_98b64e1.txt`). **Finding:** `requirements/dev.lock` and `requirements/app.txt` pin different pandas versions (3.1.1 and 3.1.2), so installing both into one environment fails; install them separately as the README and `docs/INSTALL.md` say. The five extra skips are tests that need the app packages.

## Not changed or claimed
No new live inference; no closed authorization reused; no shared service touched; no feature work; no M29 or `p10`. The `p9` label stands: **"defect not exercised live; the effect rests on the scripted reproducers"**; the confirmation did not establish live superiority or equivalence. Results keep their attribution (`p3` 55/66, 4/48 and 218,526 tokens; `p6` 20/24 and 20/24; `p9` 40 contexts per arm with Q2 not assessable).

## Where things are
Release artifact: the export directory named in the handoff (`RELEASE_MANIFEST.json`: revision, inventory, checksums, exclusions). Owner-review articles: `M28R_OWNER_REVIEW_ARTICLES/` and `.tar.gz`. Reports in `reports/EDUMAS3_M28/`; evidence in `evidence/m28/m28r_reliability/` and `evidence/m28/`. ATG packet: `ATG_M28R_FINAL_PACKET.md`.

## Decisions for you
1. Pass the ATG packet to the independent reviewer (recommended before any publication).
2. (Done after your authorization) fresh-virtualenv clean-room run passed; see below.
3. Choose a licence and complete IP clearance (`docs/LICENSE_DECISION.md`); then, and only then, authorize a remote so hosted CI can run.
4. Give the three articles to your editorial reviewer.
