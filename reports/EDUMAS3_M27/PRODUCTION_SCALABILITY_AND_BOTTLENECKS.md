# Production scalability, bottlenecks and security

**Status: PARTIAL.** The data path was profiled. Concurrent serving with the real model was not measured: it needs an isolated environment and operator authorisation, and neither was available.

## Where the time goes (one request, real model)
| Step | Time |
|---|---|
| Model generation, whole turn | median about 10 s (experiment C, M26 arm: 9.9 s; p95 27.9 s) |
| Query embedding (only with textbooks on) | 80 ms |
| Reply checks, long reply (only with checks on) | 18 ms |
| Lexical search | 1.4 ms |
| Library load, once per process | 5.8 s |
| Learner-state snapshot at 1,000 stored interactions | 9 ms |

Evidence: `evidence/m27/retrieval_latency.json`, `state_profile.json`, `i/analysis_final.json`.

**The bottleneck is model generation.** Nothing in the application is within an order of magnitude of it.

## Incremental learner state: considered, not adopted
| Stored interactions | Recompute | Stored projection, read |
|---|---|---|
| 100 | 2.4 ms | 0.7 ms |
| 1,000 | 8.7 ms | 0.7 ms |
| 10,000 | 239 ms | 1.0 ms |

0 mismatches in 300 randomised add/correct/delete checks. Not adopted: at realistic history sizes the saving is under 10 ms of a 10 s turn, and it adds a second copy of the truth that correction and deletion must keep right. Revisit if learners reach thousands of interactions.

## Overload and recovery
Bounded admission, per-request deadlines and a serial slot exist since M13; 93 admission and overload tests pass. Data-path load figures are from M26 (`../EDUMAS3_M26F/SCALABILITY_BENCHMARK_RESULTS.md`) with model time excluded.

## Security review (reading the code; not a penetration test)
| Finding | Severity if exposed to a network | State |
|---|---|---|
| No real authentication: a demo token stands for a learner, with no expiry | high | by design; the server binds 127.0.0.1 |
| Creating sessions needs no credential and is not rate limited | medium | open |
| The browser sends how much help was shown (`exposure`) with an answer, so a modified client can have a helped answer counted as unaided | medium | open |
| `POST /api/correct` without an `answer` field returns a server error rather than a validation error | low | open |
| Learner IDs are never taken from the browser; each operation re-checks the principal; tokens are stored hashed | | in place |
| The textbook library is refused if its hash does not match the committed manifest | | in place |
| Evaluation answers do not appear in the textbook library (0 shared 8-word runs) | | checked, `leak_check.json` |

**Do not expose this prototype beyond one machine.**

## Not done
Real-model concurrency, soak testing, network or host failure, dependency vulnerability scan, external security review.
