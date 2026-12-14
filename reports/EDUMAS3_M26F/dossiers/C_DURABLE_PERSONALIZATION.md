# Dossier C — Durable personalization: "exactly once" can still be wrong

Follows the M25 dossier of the same name with the fix wired into the product and tested against a real model.

## Observed failure
Recovery had leases, fencing, idempotent publication and hash-checked checkpoints, and still published replies built on data the learner had already corrected (15 of 27 crashes with a correction, M25). Then M26 found the same without any crash: a preference **added** while a turn waited was ignored, because nothing the plan cited had changed.

## Competitive alternatives
Retry as a new request (duplicates replies) · restart from scratch (safe, repeats all work) · resume from checkpoint (cheap, stale) · resume with a learner-data version check.

## Implementation
Take a content-free digest of every learner row that could change the plan, and compare it inside the publishing transaction:
```python
# src/edumas/edu/accept.py, publish_check()
planned = (... .get("edu") or {}).get("learner_version")
if planned and planned != learner_version(repo, learner_id, run_id): raise StaleEduState('{"learner_state": "changed"}')
```
Checking cited record ids is not enough: it cannot see new data.

## Controlled experiment and measured result
M25, 216 real process kills, scripted model:

![Stale replies](../../EDUMAS3_M25/figures/r_stale.svg)
![Rework](../../EDUMAS3_M25/figures/r_calls.svg)

M26-F, real model, a calculus turn:

| Fault during generation | Replies published | Model calls |
|---|---|---|
| worker killed | 1 | 2 |
| preference corrected | 1, replanned with the new preference | 3 |
| interaction deleted | 0 | 1 |
| worker frozen, then woken after a successor finished | 1 | 2 |

## The other durability problem: reading it all back
Progress was read with one query, and one audit commit, **per concept in the curriculum**:

![Before](../figures/scale_concepts_before.svg)
![After](../figures/scale_concepts_after.svg)

One read grouped in memory took a 10,000-concept turn from 6.9 s to 132 ms. Small curricula had hidden it completely.

## Trade-off
- A change during generation costs another model call. You pay inference twice to avoid one wrong reply.
- The audit log now records one read per snapshot instead of one per concept.
- Deletion is not reported complete while a write to the search index might still land, even if that writer is dead. Safe, but someone has to resolve it.

## Operational guidance
1. "Exactly once" protects the workflow, not its agreement with the user's data. Version the data too.
2. Check at publication, in the same transaction, not only when resuming.
3. Include additions, not just changes to what you cited.
4. Test with your data shape ten times larger than today's.

## Reproduce
```
PYTHONPATH=src:.deps-m24 python scripts/m26/d_check_recovery.py --rehearse      # no model
scripts/m25/native_infra.sh up && eval "$(scripts/m25/native_infra.sh env)"
PYTHONPATH=src:tests:.deps-m24 python scripts/m26/scale.py /tmp/scale.json
python scripts/m26/figures.py
```
Not claimed: exactly-once inference, erasure from backups, host or network fault tolerance.
