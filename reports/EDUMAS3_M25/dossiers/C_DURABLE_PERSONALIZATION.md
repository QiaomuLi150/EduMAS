# Dossier C — Durable personalization: exactly-once is not enough

## The failure
Our recovery was "correct" by every usual measure: leases, epoch fencing, idempotent publication, hash-checked checkpoints. It still published replies built on data the learner had already corrected.

Timeline:
```
t0  worker A: diagnosis from profile v1 ............ checkpoint committed
t1  worker A: SIGKILL
t2  learner corrects an answer ..................... profile v2
t3  lease expires; worker B acquires epoch 2
t4  worker B restores the v1 diagnosis (hash OK, epoch OK), writes the reply, publishes exactly once
```
Nothing was duplicated, lost or corrupted. The reply was wrong.

## Boundaries
- A node's artifact and its checkpoint row commit in one transaction that first re-reads the epoch; a stale worker's write rolls back.
- Publication and the workflow's terminal marker commit together.
- External index writes go through intents: prepare → dispatch (re-authorised under a per-learner lock) → acknowledge; a dead writer's intent is settled only after a quiet horizon and a verified read.

## Alternatives
R0 retry as a new request · R1 fenced full restart · R2 checkpoint resume · R3 resume, but discard outputs derived from learner state if its version changed.

```python
# src/edumas/executor.py
elif learner_changed and (name in self.learner_dependent_nodes or any(p in dropped for p in S.wf.by_name()[name].deps)):
    reason = "learner_state_changed"
```
The solver does not read learner state, so its checkpoint survives; diagnosis and everything downstream is recomputed.

## Measured (native PostgreSQL, 216 real SIGKILLs)
![Stale replies](../figures/r_stale.svg)
![Rework](../figures/r_calls.svg)

| | Duplicates | Stale (of 27) | Extra calls | 
|---|---|---|---|
| R0 | 6 | 0 | 1.89 |
| R1 | 0 | 0 | 1.56 |
| R2 | 0 | 15 | 0.33 |
| R3 | 0 | 0 | 0.72 |

Full restart is also correct, at twice R3's rework.

## Also verified natively
12 processes delivering the same assessment: one row, 5/5 rounds. 12 submitting the same request: one workflow. 12 acquiring: one winner. A SIGSTOPped worker waking after its successor published: fenced, 5/5. Qdrant: writer dies mid-write, write lands after erasure, writer dies before dispatch, index frozen during erasure; erasure was never certified early.

One caveat worth stating: in the delayed-write case the erased vector **was visible in the index** until the late acknowledgement removed it. Certification is what is guaranteed, not instant invisibility; reads must re-authorise against the database (ours do).

## Not covered
Host loss, disk failure, partitions, failover; a correction during an uninterrupted run; physical erasure from backups; exactly-once inference (nobody gets that). R3 is built and opt-in; the application does not yet supply the version.

## Reproduce
```
scripts/m25/native_infra.sh up && eval "$(scripts/m25/native_infra.sh env)"
EDUMAS_SOURCE_REVISION=$(git rev-parse HEAD) python scripts/m25/native_faults.py --part all --reps 3
python scripts/m25/reliability_report.py && python scripts/m25/figures.py
scripts/m25/native_infra.sh down
```
These are standard techniques (idempotency keys, fencing tokens, outbox, versioned invalidation). The contribution is the measurement of where they were not enough.
