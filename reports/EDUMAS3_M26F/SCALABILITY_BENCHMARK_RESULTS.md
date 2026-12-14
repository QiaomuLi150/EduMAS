# M26-F scalability: the tutoring data path on PostgreSQL

## In short
- 38 load runs, 39,813 tutoring turns: **0 failures, 0 cross-learner or cross-course leaks**.
- The first run found a defect: progress was read with one query (and one audit commit) per curriculum concept. At 10,000 concepts a turn took **6.9 s**. After reading the learner's records once, **132 ms**.
- Peak throughput rose from 44.9 to **90.2 turns/s** on a 4-CPU database. Past that, extra clients only wait: at 100 concurrent clients the median turn takes 1.0 s (P95 1.8 s).

## What was measured, and what was not
Real PostgreSQL 16.16 in a dedicated container (4 CPUs, 2 GB; shared_buffers 128MB, synchronous_commit on, max_connections 200); host with 256 CPUs.
**The model is scripted and takes no time**, so these numbers are the cost of our own code and database. One operation is a full tutoring turn through `Service.turn` plus one read of the learner's progress.
Offered load: closed loop: each client issues its next turn when the previous one finishes. Each client is its own process with one database connection. 20 s per point, one run per point (expect some run-to-run noise).
One factor varies at a time around a base point of 1,000 learners, 10 concurrent clients, 3 courses and 100 concepts, with 100 past interactions per learner; this is not a full grid.
Learners, histories, courses and concepts are **synthetic**. 10,000 concepts shows the storage and context path copes; the product itself teaches 2 courses with 15 concepts and 61 exercises.

## Results ("before" = commit `70a3a25`, "after" = `fe60657`)

### Concurrent clients
| Concurrent clients | Turns/s (before -> after) | Turn P50 ms (before -> after) | After: P95 / P99 ms | Progress read P50 ms (before -> after) | Context tokens (estimate) |
|---|---|---|---|---|---|
| 1 | 7.1 -> **12.4** | 73 -> **61** | 81 / 100 | 66 -> 14 | 267 |
| 10 | 44.9 -> **79.5** | 114 -> **94** | 126 / 148 | 100 -> 24 | 265 |
| 25 | 43.8 -> **90.2** | 296 -> **212** | 276 / 524 | 265 -> 53 | 266 |
| 50 | 41.8 -> **76.5** | 617 -> **501** | 764 / 1,054 | 557 -> 110 | 265 |
| 100 | 36.1 -> **76.0** | 1,403 -> **994** | 1,837 / 2,250 | 1,234 -> 217 | 266 |

### Learners
| Learners | Turns/s (before -> after) | Turn P50 ms (before -> after) | After: P95 / P99 ms | Progress read P50 ms (before -> after) | Context tokens (estimate) |
|---|---|---|---|---|---|
| 100 | 33.5 -> **75.7** | 155 -> **99** | 136 / 159 | 137 -> 25 | 275 |
| 1,000 | 36.3 -> **68.1** | 142 -> **109** | 157 / 207 | 125 -> 27 | 265 |
| 10,000 | 31.1 -> **79.3** | 162 -> **96** | 130 / 144 | 143 -> 24 | 263 |

Adding learners costs almost nothing: lookups are indexed by learner. The observations table grows linearly (3 MB at 100 learners, 29 MB at 1,000, 289 MB at 10,000, with 100 interactions each).

### Courses per learner (100 concepts split among them)
| Courses per learner | Turns/s (before -> after) | Turn P50 ms (before -> after) | After: P95 / P99 ms | Progress read P50 ms (before -> after) | Context tokens (estimate) |
|---|---|---|---|---|---|
| 1 | 14.1 -> **80.3** | 314 -> **91** | 126 / 140 | 395 -> 25 | 271 |
| 3 | 33.2 -> **69.0** | 155 -> **109** | 154 / 174 | 136 -> 28 | 265 |
| 5 | 51.9 -> **82.8** | 111 -> **91** | 122 / 136 | 78 -> 23 | 263 |
| 10 | 60.3 -> **80.8** | 105 -> **93** | 124 / 156 | 54 -> 23 | 265 |

Before the fix, one large course was the worst case, because cost followed the number of concepts in the course being studied.

### History length
| Past interactions per learner | Turns/s (before -> after) | Turn P50 ms (before -> after) | After: P95 / P99 ms | Progress read P50 ms (before -> after) | Context tokens (estimate) |
|---|---|---|---|---|---|
| 10 | 49.8 -> **88.9** | 125 -> **85** | 114 / 355 | 73 -> 19 | 254 |
| 100 | 36.9 -> **81.0** | 142 -> **93** | 124 / 148 | 124 -> 24 | 265 |
| 500 | 33.0 -> **60.6** | 145 -> **116** | 167 / 203 | 155 -> 38 | 293 |
| 1,000 | 28.4 -> **52.1** | 163 -> **129** | 178 / 224 | 180 -> 53 | 298 |

**Still grows with history**: each turn reads all of the learner's records. At 1,000 interactions it is acceptable; far longer histories would need a summarised or windowed read.

### Curriculum size
| Curriculum concepts | Turns/s (before -> after) | Turn P50 ms (before -> after) | After: P95 / P99 ms | Progress read P50 ms (before -> after) | Context tokens (estimate) |
|---|---|---|---|---|---|
| 100 | 36.2 -> **86.3** | 142 -> **87** | 120 / 141 | 125 -> 22 | 266 |
| 1,000 | 7.4 -> **79.2** | 694 -> **93** | 120 / 168 | 664 -> 27 | 256 |
| 10,000 | 1.0 -> **45.1** | 6,897 -> **132** | 200 / 393 | 6,374 -> 70 | 258 |

## The defect
`EduStore.snapshot()` called `estimate()` for every concept; each call ran one SELECT and, because access is audited, one INSERT with its own commit.
```python
# before: one read (and one audit commit) per concept
snap = {"states": {c: self.estimate(learner_id, c, now, actor) for c in cs}, ...}
# after: one read, grouped in memory
obs = self.observations(learner_id, None, actor)
for o in obs: ...graded.setdefault(o["concept_id"], []).append(o)
snap = {"states": {c: derive_state(c, graded.get(c, []), now) for c in cs}, ...}
```
`tests/test_m26f_snapshot.py` checks the output is identical, per course and with records excluded, that the number of reads no longer depends on the number of concepts, and that another learner's principal is still refused. One consequence: the audit log now records one read per snapshot, not one per concept.

## Limits and operating guidance
- Scale out by adding worker processes (one connection each) up to the database's capacity; beyond about 90 turns/s on this database size, add database CPU rather than workers. Which resource saturates first (CPU, commit latency or client code) was not isolated.
- **With a real model, the model server is the bottleneck.** Single live turns took 4-7 s (`evidence/m26/live150/app_session.json`), generation is served serially on a shared server, and live concurrency was not tested.
- Not tested: network faults, database failover, several hosts, the vector index at scale (it is off in this path), memory use per worker.
- Recovery time is reported separately (M25 native fault injection; M26 actual-model recovery).

## Reproduce
```
scripts/m25/native_infra.sh up && eval "$(scripts/m25/native_infra.sh env)"
PYTHONPATH=src:tests:.deps-m24 python scripts/m26/scale.py evidence/m26f/scale_new.json      # about 15 minutes
python scripts/m26/scale_report.py
scripts/m25/native_infra.sh down
```
