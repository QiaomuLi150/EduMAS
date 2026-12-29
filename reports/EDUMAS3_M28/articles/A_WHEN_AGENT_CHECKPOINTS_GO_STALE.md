# When agent checkpoints go stale

*How we reuse an agent's finished work without publishing answers based on things the user has since changed.*

**The claim.** A resumed agent turn can be published exactly once and still be wrong. In 15 of 27 simulated crashes where the student corrected their data during the outage, checkpoint resume published a reply built on the data they had just corrected. Versioning what the plan read brought that to 0 of 27, for 0.39 more redundant model calls on average than resuming blindly.

Our tutoring agent keeps a record of each student: what they answered, how they like things explained, what they have asked us to delete. A turn takes about ten seconds, almost all of it model inference, so when a worker dies mid-turn we would rather resume than start again.

We built the usual machinery: idempotent submission, leases with fencing tokens, hash-checked checkpoints, publication in a single transaction. Under fault injection it did what it promised and published one reply per request. That one reply was sometimes built on data the student had just corrected.

This article is about the gap between *"executed exactly once"* and *"still true when delivered"*, and the version check that closed it. Version codes, run records and reproduction commands are in the appendix at the end.

## The failure

```mermaid
sequenceDiagram
    participant S as Student
    participant W1 as Worker 1
    participant DB as Database
    participant W2 as Worker 2
    S->>DB: "I'm stuck, can I get a hint?"
    W1->>DB: acquire lease (epoch 1)
    W1->>DB: read profile: prefers worked examples
    W1->>DB: checkpoint: diagnosis, teaching plan
    Note over W1: process dies
    S->>DB: correction: "use analogies instead"
    W2->>DB: lease expired, acquire (epoch 2)
    W2->>DB: load checkpoints, hashes verify ✓
    W2->>DB: publish once, under epoch 2 ✓
    DB-->>S: a worked example
```

Every check passes. The checkpoint is intact: nobody tampered with it. The lease is current: worker 1 cannot come back and publish. The reply is published once. All of these protect the **workflow's agreement with itself**. None of them asks whether the world the workflow read is still there.

## The setup, briefly

**Idempotent submission.** The client sends a key; resubmitting returns the same run. This is the pattern in Amazon's Builders' Library article on [idempotent APIs](https://aws.amazon.com/builders-library/making-retries-safe-with-idempotent-APIs/), including its requirement that recording the key and applying the change be atomic. We cannot get one transaction across all our stores, so each step of accepting a turn is separately keyed and a final row is the commit point:

```
1  turn event          keyed by run id + content hash
2  observations        UNIQUE(learner, idempotency key)
3  planned strategy    status = 'planned'
4  accept row          ← commit point
```

A crash before step 4 leaves evidence the student really sent (kept, never duplicated) and no workflow. Resubmitting replays 1–4 as no-ops.

**Leases with fencing.** Each grant of a workflow increments an epoch, and every write checks it inside the writing transaction. This is the [fencing token](https://martin.kleppmann.com/2016/02/08/how-to-do-distributed-locking.html) Kleppmann describes: a paused process cannot be trusted to notice its own lease expired, so storage has to refuse it.

`Durable.fence` in `src/edumas/durable.py`:

<!-- excerpt: src/edumas/durable.py#177-183 -->
```python
    def fence(self, lease: Lease):
        self.lock_timeout()
        rows = self.repo.q("SELECT epoch,owner,status,lease_until,run_id FROM wf_workflows WHERE wf_id=?" + self._fu(),
                           (lease.wf_id,))
        if (not rows or rows[0][:3] != (lease.epoch, lease.owner, "running")
                or rows[0][3] <= self.now() or rows[0][4] != lease.run_id):
            raise FencedOut(f"{lease.wf_id}: epoch {lease.epoch} is no longer current")
```

**Checkpoints.** After each step the output and scheduler state are committed in the same transaction as the fence check.

Inference is at-least-once. A recovered worker may call the model again, and we count that call; we do not claim exactly-once inference or billing.

## Four recovery policies

| | On recovery | Intuition |
|---|---|---|
| **Naive retry** | submit again as a new run | simplest |
| **Full restart** (fenced) | same run, new epoch, redo every step | safe, wasteful |
| **Checkpoint resume** | reuse finished steps | cheap |
| **Version-aware resume** | reuse finished steps **unless what they read has changed** | what we wanted |

Replay-based engines such as [Temporal](https://docs.temporal.io/workflows) reconstruct a workflow from its recorded history and do not re-execute completed activities. That is the right behaviour for the engine, and it is exactly checkpoint resume's property: if an activity's result depended on a database row that later changed, the history will faithfully hand you the old result. Detecting that is the application's job.

## The experiment

216 trials: 9 kill points × 4 policies × (with or without a correction during the outage) × 3 repetitions. Real PostgreSQL 16, real processes killed with `SIGKILL`, a scripted model provider (so the numbers measure the recovery protocol, not a model). The workflow has three model calls and comes from the earlier multi-agent design, not the single-agent path the product ships now (see Limits). The shipped path is covered by the real-model runs below and by the regression tests.

| Policy | Exactly one reply | Duplicate replies | Stale reply after a correction | Redundant model calls (mean) | Recovery P50 / P95 |
|---|---|---|---|---|---|
| Naive retry | 48/54 | **6** | 0/27 | 1.89 | 0.62 / 0.66 s |
| Full restart | 54/54 | 0 | 0/27 | 1.56 | 1.82 / 1.85 s |
| Checkpoint resume | 54/54 | 0 | **15/27** | 0.33 | 1.77 / 1.85 s |
| Version-aware resume | 54/54 | 0 | 0/27 | 0.72 | 1.79 / 1.84 s |

![Figure 1. Replies built from outdated learner data, by recovery policy, after a SIGKILL crash with a mid-turn correction on PostgreSQL. Only checkpoint resume without a version check (R2) publishes stale replies; the versioned resume (R3) removes them.](../../EDUMAS3_M25/figures/r_stale.svg)
![Figure 2. Extra model calls per recovery, by policy, on the same trials. The versioned resume (R3) keeps most of the checkpoint's savings without its stale replies.](../../EDUMAS3_M25/figures/r_calls.svg)

(Naive retry recovers faster, plausibly because it does not wait for the 1-second lease to expire; we did not test that explanation separately.)

The kill point tells the story:

| Killed… | Full restart: redundant calls | Checkpoint resume | Version-aware resume |
|---|---|---|---|
| during the first model call | 1.0 | 1.0 | 1.0 |
| after the diagnosis was checkpointed | 2.0 | 0.0, **stale** | 0.5 |
| after the teaching step was checkpointed | 3.0 | 0.0, **stale** | 1.0 |
| just before publishing | 3.0 | 0.0, **stale** | 1.0 |

**The more work a checkpoint saves, the more likely it is to be wrong.** Checkpoint resume's savings and its staleness come from the same place.

15/27 is not a production probability. It depends on where we chose to kill and on injecting a correction in half the trials. What it shows is that the failure is deterministic whenever the timing lines up.

## The fix: version what the plan read

Each step declares whether it reads learner state. On resume, if the learner's version has moved, those checkpoints and everything downstream are dropped; steps that never read learner data (solving the problem) are kept.

The resume rule in `Executor._resume` (`src/edumas/executor.py`):

<!-- excerpt: src/edumas/executor.py#658-659 -->
```python
            elif learner_changed and (name in self.learner_dependent_nodes or any(p in dropped for p in S.wf.by_name()[name].deps)):
                reason = "learner_state_changed"      # M25: this output (or an input of it) was derived from learner state that has since been corrected or deleted
```

That is version-aware resume: 0.83 fewer redundant calls than restarting, 0.39 more than resuming blindly.

**What the check does and does not guarantee.** The learner-version comparison runs inside the publication transaction (`edu/accept.py: publish_check`, in the same transaction that finishes the run), after the workflow fence. With SQLite, writers are serialized, so a correction cannot slip between the check and the publication. With PostgreSQL at its default isolation level, the check's reads used to lock nothing: a correction on another connection that committed after those reads and before the publication committed was not excluded. That was a real race, and we have now closed it.

**Closing the PostgreSQL race.** Every write to a learner's graded attempts or preferences now takes one row lock for that learner, the same lock erasure already took, and the publication takes it first, before the fence and before the version is recomputed:

```sql
SELECT learner_id FROM mem_index_owners WHERE learner_id = :learner FOR UPDATE;
```

The publication hook, in `src/edumas/edu/accept.py`:

<!-- excerpt: src/edumas/edu/accept.py#102-106 -->
```python
    def hook(status):
        if status in PUBLISHABLE: memory.lock_index_owner(learner_id)
        fence(status)
        if status in PUBLISHABLE: publish_check(memory.r, run_id, learner_id)
    return hook
```

At READ COMMITTED each statement sees a fresh snapshot. So a writer that committed before the lock was granted is visible to the check, and a writer that arrives later waits until the reply is committed. We locked one row per learner rather than the rows the digest reads, because locking those would block a correction or deletion but not an insert, and an inserted preference is exactly what the digest exists to catch. We chose it over a version column because it needs no schema change: only the writers had to take a lock that already existed. The order (learner first, then workflow row) matches erasure, so the two cannot deadlock each other.

**Test.** Two PostgreSQL connections, one publishing and one changing the learner, with each interleaving forced by holding one side inside its open transaction, for four writes: adding a preference, correcting it, removing it, and deleting a graded attempt. All 9 tests pass: in every case the publication either waits and is rejected, or the write waits until the reply is committed. As controls, removing only the publisher's lock publishes the stale reply, and removing the writers' lock makes all 8 interleaving cases fail.

Two limits remain. The publication check, and therefore this lock, applies to durable turns (the path that records each step so another worker can finish it); the ordinary path does not re-check before replying. And the protection holds only for writers that take the lock, so any new path that changes learner state has to take it too.

## The second bug: no crash required

Version-aware resume checks at resume. Wiring this into the product, we found the same staleness with no failure at all: a student changes a preference while their turn waits in a queue or while the model is generating.

Our first publication check re-read **the evidence the plan cited** and refused to publish if any of it had been corrected or deleted. It missed this, reproducibly:

> A preference **added** after the plan was made is cited by nothing.

You cannot detect new information by checking the information you used. The version has to cover everything that *could* have affected the plan:

`learner_version` in `src/edumas/edu/accept.py`:

<!-- excerpt: src/edumas/edu/accept.py#65-75 -->
```python
def learner_version(repo, learner_id: str, run_id: str | None = None) -> str:
    """Content-free digest of every learner row that can change this run's plan: observations and profile rows (id and status). A turn-scoped row of ANOTHER run never applies, so it does not count."""
    from .learner_state import table_exists
    h = hashlib.sha256()
    if table_exists(repo, "edu_observations"):
        for oid, status in repo.q("SELECT obs_id, status FROM edu_observations WHERE learner_id=? ORDER BY obs_id", (learner_id,)): h.update(f"o|{oid}|{status}\n".encode())
    if table_exists(repo, "edu_profile_obs"):
        for oid, status, scope, rid in repo.q("SELECT obs_id, status, scope, run_id FROM edu_profile_obs WHERE learner_id=? ORDER BY obs_id", (learner_id,)):
            if scope == "turn" and rid != run_id: continue
            h.update(f"p|{oid}|{status}\n".encode())
    return h.hexdigest()[:16]
```

Two details matter:

- It is taken **after** the turn's own writes and **before** the first read the plan depends on. A concurrent change then shows up as a mismatch, never as a silent miss. (The reverse order would hide a change made between reading and hashing.)
- It is compared **inside the publication transaction**, after the fence:

`publish_check` in `src/edumas/edu/accept.py`:

<!-- excerpt: src/edumas/edu/accept.py#84-87 -->
```python
    bad = {k: v for k, v in evidence_status(repo, learner_id, json.loads(evj or "[]")).items() if v != "active"}
    if bad: raise StaleEduState(json.dumps(bad, sort_keys=True))
    planned = ((json.loads(payload) if payload else {}).get("edu") or {}).get("learner_version")      # rows accepted before M26 carry none
    if planned and planned != learner_version(repo, learner_id, run_id): raise StaleEduState('{"learner_state": "changed"}')
```

`StaleEduState` rolls everything back. The worker replans from current state and generates again.

```mermaid
flowchart TD
    A[accept turn: keyed writes] --> V[take learner version]
    V --> P[plan] --> G[generate ~10 s]
    G --> T{{publication transaction}}
    T --> F{lease epoch current?}
    F -- no --> X[fenced: nothing happens]
    F -- yes --> E{turn erased?}
    E -- yes --> Y[fail, publish nothing]
    E -- no --> C{cited evidence active<br/>and version unchanged?}
    C -- no --> R[roll back, replan] --> V
    C -- yes --> D[publish reply, mark delivered]
```

## With a real model

Four faults during a real generation (Qwen 3.8 27B), pass criteria fixed beforehand, one run each:

| Fault while generating | Replies published | Model calls | Outcome |
|---|---|---|---|
| worker killed | 1 | 2 | second worker finished |
| student changed their explanation preference | 1 | 3 | replanned once; reply uses the new style |
| student deleted the interaction | **0** | 1 | nothing published |
| worker frozen past its lease, successor finished, then woken | 1 | 2 | the woken worker was fenced |

Four runs demonstrate the path works end to end. They are not a reliability rate. We repeated them at two later versions of the system and got 4 of 4 with the same outcomes each time; the model-call counts changed from run to run (for example, the preference change took 3 calls in the table and 2 in a repeat), which is one more reason to read them as single runs. The versions, call counts and run records are in the appendix.

## Deletion is the hard case

A correction means "regenerate". A deletion means "this must not appear, and the copies must go": the accepted payload and queued request bodies are overwritten with an erased marker in the same operation.

The search index is outside the database, so it cannot join that transaction. A writer can send a vector, die before confirming, and the write can land *after* the deletion. We tested exactly that against a real vector store: the point **was** visible until a late acknowledgement removed it. So the system does not report a deletion complete while any write for that learner might still be in flight. If the writer died, that can mean never, until an operator resolves it. We chose a deletion that is honestly unfinished over one that is falsely finished.

This is logical erasure. We make no claim about disk blocks or backups.

## A crash test that measured its host

One test in our suite starts a worker process, lets the scripted model provider `SIGKILL` it at the third request, waits for the lease to lapse and starts a second worker. It used a one-second lease so the test would be quick. In a full run on a heavily loaded shared machine it failed once: the first worker had not been killed. It had exited normally, reporting that it was fenced.

We did not lengthen a timeout. We ran the first worker alone 24 times: 16 were killed at the third request as intended, and 8 were fenced after zero, one or two requests. The pattern fits CPU starvation delaying the heartbeat past the one-second lease, so storage refused the worker's next write and the worker stopped. That is fencing doing its job, and it meant the test sometimes never reached the fault it was written to inject. It was measuring the scheduler. (One earlier batch had a single first worker exit abnormally; we could not reproduce it in 24 further runs and do not know the cause.)

It raised a fair question about the system: does recovery stay correct when a worker is fenced early instead of killed? In 20 runs that let the second worker recover whatever the first worker did, 19 satisfied every invariant (one reply, audit records written, no reserved budget left, charges equal to logged provider requests). The twentieth charged four attempts for three logged requests, because an interrupted dispatch is charged whether or not the request reached the provider. That errs toward over-counting, never under-counting.

The fix was to make time an input. The first worker now holds a 60-second lease, so no scheduling delay can fence it before the kill; the process is still really killed in the middle of a provider request. The second worker starts with a clock advanced past the dead worker's lease, so expiry needs no sleep. No assertion was weakened and nothing was skipped. Re-run 30 times on both backends at the same load, the test passed 60 of 60 times; the old version failed once in eight.

Two lessons transfer. A test that races a lease against the scheduler measures the host, so inject the clock. And a lease must be long relative to the worst scheduling delay your hosts can produce, or you will fence healthy workers: our early-fenced runs recovered correctly, but each handed the second worker work the first had already started (we did not count the redundant calls).

## What it costs

- A change during generation costs one extra model call, about ten seconds of the student's time at our measured turn latency. An unchanged learner costs nothing extra: there is a test asserting zero replans.
- The digest reads all of the learner's rows: 3 ms at 100 interactions, 33 ms at 10,000. Against a 10-second generation we did not optimise it.
- Digest equality is coarse. A change to an unrelated course also forces a replan. Finer dependency tracking would save calls and add a place to be wrong; at our rate of mid-turn changes it is not worth it.
- A student who edits continuously could keep a turn replanning; the attempt limit ends it as a failure rather than publishing something stale.

## What to take to your own system

If your agent reads mutable user data, takes long enough for that data to change, and publishes a result:

1. **Exactly-once publication is not freshness.** Fencing and idempotency protect the workflow from itself.
2. **Version the inputs, not just the outputs.** Checking the records you cited cannot see new ones.
3. **Check inside the publishing transaction, and know what isolation that gives you.** Checking only at resume leaves the uninterrupted race. Checking inside the transaction closes it only if the check's reads are protected from concurrent writers. At PostgreSQL's default isolation that took one lock per user, held by every writer and by the publication, and a test that forces both orderings.
4. **Declare which steps read user state,** so a change invalidates those and keeps the rest.
5. **Treat external indexes as a separate, slower truth** for deletion, and do not report completion you cannot verify.

It does not apply, or not in this form, if your inputs are immutable snapshots, if your outputs are drafts a human reviews against current data, or if staleness of a few seconds is harmless.

## Where the faults came from

No learner data of any kind was used, and no human has used the system. Every fault was injected: 216 scripted trials (9 kill points, 4 recovery policies, a correction during the outage or not, 3 repetitions) against PostgreSQL 16, and four real-model cases against a local Qwen 3.8 27B model on a calculus turn we wrote. The scripts are named in the appendix.

## Limits

Process faults only (kill, freeze, paused container). No host or disk failure, network partition, database failover or multi-host test. The 216-trial experiment used a scripted model and a multi-step workflow that differs from the product's single-agent path; the product path is covered by the real-model runs and regression tests above. This is a research prototype, not a deployed service. The learner-version check at publication covers durable turns only. Its PostgreSQL interleavings are forced in a test against one server, not under load or across hosts.

**Related.** *The economics of persistent agent intelligence* explains why the agent keeps an explicit record at all, which is what a stale checkpoint can contradict; *Why correct answers don't make good AI tutors* is about teaching quality above this layer.

## Appendix: version codes, run records and reproduction

**Policy names.** The experiment tables use plain names; the project's scripts and evidence files use these codes.

| In this article | Code in scripts and evidence |
|---|---|
| naive retry | R0 |
| full restart (fenced) | R1 |
| checkpoint resume | R2 |
| version-aware resume | R3 |

**Milestone tags.** `M25`, `M26`, `M28` name successive build rounds of the project. They appear in comments inside the code excerpts above, which are exact slices of the source and so keep them. The 216-trial experiment is the M25 campaign; the learner-version check was added in M26; M28 is the last round. `p6` and `p9` are tutoring-behaviour settings of the product (Article C); they matter here only as the versions at which the real-model faults were, or were not, repeated.

**Real-model repeats.** The four-fault run was first made at the M26 behaviour (`evidence/m26f/d/recovery.json`) and repeated at the M28 default (`evidence/m28/d/recovery.json`): 4 of 4 again, with the same outcomes (one reply, replanned once after the preference change, nothing published after the deletion, still one reply after the frozen worker woke). The model-call counts differed in three of the four runs: the killed and the frozen worker took 3 calls there against 2 in the table, and the preference change took 2 against 3. It was not repeated at the `p6` default, where the scripted reliability tests run instead. It was repeated a third time at the final default `p9` (`evidence/m28/fr/recovery.json`): 4 of 4 again with the same outcomes, using 7 generation starts in all, with call counts of 2, 2, 1 and 2 for the kill, the preference change, the deletion and the frozen worker. Each is one run, not a rate.

**Publication race.** `tests/test_publication_freshness_pg.py` (PostgreSQL only; skipped on SQLite).

**Run records.** `evidence/m25/reliability/` (the 216 trials; report `reports/EDUMAS3_M25/NATIVE_RELIABILITY_REPORT.md`); `evidence/m28/m28r_reliability/` (the crash-test diagnosis and the 60 passing runs); the crash test is `tests/test_m14c_process.py` with `tests/m14c_worker.py`. The trials are generated by `scripts/m25/native_faults.py`; the real-model cases by `scripts/m28/recovery_real.py` and `scripts/m28/recovery_final.py`.

**Reproduce.**

```bash
scripts/m25/native_infra.sh up && eval "$(scripts/m25/native_infra.sh env)"
EDUMAS_SOURCE_REVISION=$(git rev-parse HEAD) python scripts/m25/native_faults.py --part all --reps 3   # 216 trials, about 9 minutes
python scripts/m25/reliability_report.py
PYTHONPATH=src python -m pytest -q tests/test_publication_freshness_pg.py                               # needs the PostgreSQL from native_infra.sh
PYTHONPATH=src:tests python -m pytest -q tests/test_m26_stale_learner_state.py tests/test_m26f_reliability.py tests/test_m23_durable.py
PYTHONPATH=src python scripts/m26/d_check_recovery.py --rehearse                                      # the four faults, scripted model
scripts/m25/native_infra.sh down
```

Evidence: `evidence/m25/reliability/`, `evidence/m26f/d/recovery.json`, `evidence/m28/d/recovery.json`.
