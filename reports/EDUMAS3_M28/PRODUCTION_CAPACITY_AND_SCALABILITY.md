# Capacity and scalability: what would it take to serve 1,000, 10,000 or 100,000 learners?

**Short answer.** Our code and database are not the limit until tens of thousands of active learners. The language model is the limit from the first few hundred. We have **not** measured the real model under concurrent load, so every figure about serving hardware below is a requirement, not a demonstrated capability.

**What this document claims.** **No number of learners is claimed to be supported.** Section 3 turns stated workload assumptions into *requirements* (serving slots, tokens per second); it is a model built from measured per-turn costs, not a demonstration. Nothing here was measured with more than one real-model turn in flight.

**What each measurement does and does not tell you.**

| Measurement | What it tells you | What it does not |
|---|---|---|
| 90.2 turns/s, P95 276 ms (scripted model, 25 clients, 4-CPU PostgreSQL) | the data path of our software is not the limit until tens of thousands of active learners | anything about GPUs or model serving: the model took no time |
| 39,813 turns, 0 failures, 0 isolation violations (scripted model) | learner and course isolation in the data path | isolation under real-model concurrency |
| real model, one turn at a time: median 8.5 s, P95 32.5 s, 2.42 calls, 1,864 prompt + 321 completion tokens (`p3`, M28-I, host load average above 100) | the per-turn cost the capacity model is built from | the speed of dedicated hardware; any concurrent behaviour; the cost at `p6` or `p9` (not re-measured at turn level; `FINAL_DEFECT_QUALIFICATION_RESULTS.md` reports latency and tokens for both) |
| 216 fault trials, 4 real-model fault cases | recovery correctness for process faults | host, disk, network or database failure |

## The five questions, kept apart (M28-R)
Capacity is five separate questions. A measurement answers one of them and none of the others.

| # | Question | Measured | Not measured |
|---|---|---|---|
| 1 | Application and database throughput | 90.2 turns/s, P95 276 ms at 25 clients; 39,813 turns, 0 failures (**scripted** model, class D) | a different database size or hardware |
| 2 | Actual model-serving throughput | one turn at a time only: `p3` median 8.5 s, P95 32.5 s; at the final default `p9`, 11 browser turns median 11.8 s, maximum 21.5 s; confirmation run (40 contexts per arm): median 17.36 s at `p9` vs 14.82 s at `p6`, 73 model calls in each arm | **any concurrent real-model load**; the serving hardware's own limits |
| 3 | Long-history state management | state derived on read: 2.4 / 8.7 / 239 ms at 100 / 1,000 / 10,000 interactions; per-turn throughput 88.9 → 52.1 turns/s from 10 to 1,000 interactions | beyond 10,000 interactions |
| 4 | Curriculum preparation and qualification | 15 concepts and 61 exercises written by the project; the compiler gets concepts P 0.82 / R 0.75 but prerequisite links only P 0.50 / R 0.25 | educator review; the cost of preparing a course |
| 5 | Public multi-user security | none: the demo identity is a server-issued token | authentication, authorisation, rate limits, server-authoritative help tracking |

**Assumptions behind section 3** (registered is not active): the share of registered learners active per day (10 / 20 / 50%), turns per active learner per day (10 / 20 / 40), the share of a day's turns in the peak hour (10 / 15 / 20%), 13.6 s and 2.3 model calls per turn, mean 1.9k prompt tokens (P95 3.5k) and about 390 completion tokens per turn, a 70% target utilisation of each serving slot. Queueing, burst traffic, tail latency and *correct* goodput are discussed in section 3 and are not measured. **A scripted-provider throughput is never turned into a number of supported students.** The deployment in section 4 is a proposal built from existing components; the unbuilt parts are marked.

## 1. What was measured

| Measurement | Value | Conditions | Source |
|---|---|---|---|
| Data-path turns | 39,813, 0 failures, 0 cross-learner or cross-course leaks | scripted model, PostgreSQL 16 on 4 CPUs / 2 GB, synthetic data | `../EDUMAS3_M26F/SCALABILITY_BENCHMARK_RESULTS.md` |
| Peak data-path throughput | 90.2 turns/s at 25 clients; P95 276 ms | same | same |
| Adding learners (100 → 10,000) | no throughput change | 100 interactions each | same |
| Long histories (10 → 1,000 interactions) | 88.9 → 52.1 turns/s | each turn reads all of a learner's records | same |
| Large curriculum (10,000 concepts) | 132 ms per turn after a fix (was 6.9 s) | synthetic curriculum | same |
| Real model, one turn at a time | mean 13.6 s, median 9.9 s, P95 27.9 s; 2.33 calls; 1,886 prompt + 394 completion tokens | 60 turns, shared server | `evidence/m28/capacity.json` |
| Real model at the **M28 default (p3)**, one turn at a time | mean 11.5 s, median 8.5 s, P95 32.5 s; 2.42 calls; 1,864 prompt + 321 completion tokens | 100 turns of the final comparison, shared server, host load average above 100 | `evidence/m28/i/analysis.json`, `rows_redacted.jsonl` |
| Same run, the previous default (m26) | mean 12.5 s, median 10.1 s, P95 32.2 s; 2.51 calls; 2,035 prompt + 352 completion tokens | same contexts | same |

The M28 default costs about the same per turn as the old one (fewer prompt tokens, about the same calls), so the capacity tables below stand. The latencies above were taken on a host shared with many other jobs and say nothing about the speed of dedicated hardware.

90.2 turns/s is the throughput of **our software with a model that takes no time**. It says nothing about how many students can be served.

## 2. The scaling dimensions, one at a time

| Dimension | Behaviour | First limit | What would be done |
|---|---|---|---|
| Registered learners | flat; storage about 29 KB per 100 interactions per learner | disk, far away (about 3 GB at 100,000) | nothing yet |
| Concurrent active learners | model time dominates | model serving slots | batched inference replicas |
| Courses per learner | flat after the M26 fix | none observed to 10 | |
| Curriculum size | flat to 1,000 concepts; 132 ms at 10,000 | context selection | already bounded (about 265 tokens in the load test) |
| History per learner | cost grows linearly | about 1,000s of interactions | stored projection (built, verified equivalent in 300 random checks, deliberately not enabled: saves under 10 ms of a 10 s turn at realistic sizes) |
| Prompt length | mean 1.9k, P95 3.5k tokens | model throughput | prefix caching in the serving layer |
| Model calls per turn | mean 2.3, P95 4 | model throughput | fewer escalations; fixed-text hints where qualified |
| Content preparation | a course needs concepts, exercises, keys and hint ladders written and reviewed | **people, not machines** | the curriculum compiler drafts; an educator must still review. This is the slowest dimension to scale and was not measured |

## 3. Capacity model

Assumptions (all adjustable in `scripts/m28/capacity.py`): a registered learner is not an active one.

| Scenario | Active per day | Turns per active learner per day | Share of the day's turns in the peak hour |
|---|---|---|---|
| light | 10% | 10 | 10% |
| expected | 20% | 20 | 15% |
| exam week | 50% | 40 | 20% |

Slots needed = peak turns/s × 13.6 s ÷ 0.7 target utilisation. A "slot" is one turn being generated at the speed we measured.

| Registered | Scenario | Peak turns/s | Concurrent generation slots needed | Peak completion tokens/s | Database load (share of measured peak) |
|---|---|---|---|---|---|
| 1,000 | light | 0.03 | 0.5 | 10 | <1% |
| 1,000 | expected | 0.17 | 3 | 65 | <1% |
| 1,000 | exam week | 1.1 | 22 | 440 | 1% |
| 10,000 | light | 0.28 | 5 | 110 | <1% |
| 10,000 | expected | 1.7 | 32 | 660 | 2% |
| 10,000 | exam week | 11 | 216 | 4,400 | 12% |
| 100,000 | light | 2.8 | 54 | 1,100 | 3% |
| 100,000 | expected | 17 | 324 | 6,600 | 19% |
| 100,000 | exam week | 111 | 2,162 | 44,000 | **123%** |

Reading it:
- **Today's setup (one turn at a time)** covers a light 1,000-learner deployment and nothing larger.
- The slot counts assume each concurrent turn runs as fast as a lone one. A batching server trades per-turn latency for throughput; by how much on this model and hardware is **unmeasured**. The tokens/s column is the hardware-independent requirement to take to a serving benchmark.
- Only the 100,000-learner exam week exceeds the single small database measured; that is a bigger database or read replicas, not a redesign.
- **Bursts (derived arithmetic, not measured).** On one serial model slot at the measured mean of 13.6 s a turn, a class of 30 students who all ask at once is served at 0.073 turns/s: the last waits about 6.6 minutes. Bounded admission refuses work beyond its queue with a 429 rather than letting that wait grow, which is the intended behaviour and also the visible limit of a single slot.
- **Goodput is not throughput.** A turn that is fast but gives the answer away, or is replaced by a fallback, is not a good turn. The qualification counts acceptable replies (blind review), not completed ones; a serving benchmark must report *correct* goodput and P95 latency together, not tokens per second alone.
- Not modelled: retries, history-ingestion jobs, embedding load (80 ms per query, only when textbook search is on, which it is not by default).

## 4. A feasible deployment

```mermaid
flowchart LR
  S[Student browser] --> G[Gateway<br/>real login, rate limits<br/><i>proposed</i>]
  G --> A[Bounded admission<br/>queue + deadline, 429 when full<br/><b>built</b>]
  A --> W1[App worker<br/><b>built</b>]
  A --> W2[App worker × N<br/><i>proposed</i>]
  W1 --> P[(PostgreSQL<br/>learner state, runs, leases<br/><b>built</b>)]
  W2 --> P
  W1 --> C[Versioned course files<br/>shared, read-only<br/><b>built</b>]
  W1 --> Q[(Qdrant<br/>optional retrieval<br/><b>built</b>)]
  W1 --> I[Batched inference service × M<br/><i>proposed: today one shared server, used serially</i>]
  W2 --> I
  W1 --> M[Metrics<br/><b>built</b>; dashboards and alerts <i>proposed</i>]
```

Why this shape works with the existing code: workers hold no learner state between turns; every write is keyed and idempotent; durable turns are protected by leases with fencing, so a second worker can take over a dead one's turn without publishing twice; admission refuses work instead of queueing without bound.

What must exist before any network exposure: real authentication and authorisation (a demo token stands for a learner today), rate limiting on session creation, server-side tracking of how much help was shown (the client reports it today), TLS, backups.

## 5. What production would additionally need
None of this is built, and none of it is claimed.
1. **Real authentication and authorisation.** Today a demo token and a browser-supplied learner id stand for a user; **a browser learner id is not authentication.** Bind a learner to a principal server-side (the service already refuses cross-principal reads; the principal itself is not authenticated).
2. **Server-authoritative help tracking.** The client reports how much help was shown (`exposure`); a modified client could mislabel a helped answer as unaided. **Unauthenticated, client-reported exposure must not be treated as trustworthy evidence of independent performance in production.** The server must record what it showed.
3. **Protected assessment information.** The reference answer is in the model's prompt by design; production needs it out of any channel a learner or a log reader can reach, and keys never returned by an API (the learner API does not return them today).
4. **Privacy and deletion controls.** Logical erasure exists; physical erasure, backups, retention limits and a data-processing basis do not.
5. **Overload management.** Bounded admission with refusal exists; per-learner rate limits, session-creation limits and abuse controls do not.
6. **Batched inference and capacity provisioning.** Requirements are in section 3; a serving benchmark replaying the measured prompt lengths at 1, 4, 16 and 32 concurrent turns is the missing measurement.
7. **Operational monitoring.** Metrics exist (`GET /metrics`); dashboards, alerts, on-call and backup/restore drills do not.
8. **Educator-reviewed curricula.** Content is developer-authored; preparing and reviewing a course is the slowest dimension to scale and was not measured.

## 6. Not qualified
Concurrent serving of the real model (needs an isolated server and operator authorisation; neither available), several hosts, database failover, network faults, soak tests. **The measurement that would matter most next**: goodput, P95 latency and time-to-first-token on a batched server at 1, 4, 16 and 32 concurrent turns, replaying the real prompt lengths above.

## Reproduce
```
python scripts/m28/capacity.py                    # capacity tables
scripts/m25/native_infra.sh up && eval "$(scripts/m25/native_infra.sh env)"
PYTHONPATH=src:tests:.deps-m24 python scripts/m26/scale.py evidence/m26f/scale_new.json     # data path, about 15 minutes
```
