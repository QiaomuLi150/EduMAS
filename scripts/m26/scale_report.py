"""Writes reports/EDUMAS3_M26F/SCALABILITY_BENCHMARK_RESULTS.md from the two native load runs. No measurement here; numbers come from evidence/m26f/scale*.json."""
import json
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
before = json.loads((ROOT / "evidence/m26f/scale.json").read_text()); after = json.loads((ROOT / "evidence/m26f/scale_after_fix.json").read_text())
KEY = lambda r: (r["series"], r["learners"], r["clients"], r["courses"], r["concepts"], r["history_per_learner"])
B = {KEY(r): r for r in before["rows"]}
FIELD = {"clients": ("clients", "Concurrent clients"), "learners": ("learners", "Learners"), "courses": ("courses", "Courses per learner"), "history": ("history_per_learner", "Past interactions per learner"),
         "concepts": ("concepts", "Curriculum concepts")}


def table(series):
    field, label = FIELD[series]
    out = [f"| {label} | Turns/s (before -> after) | Turn P50 ms (before -> after) | After: P95 / P99 ms | Progress read P50 ms (before -> after) | Context tokens (estimate) |", "|---|---|---|---|---|---|"]
    for r in after["rows"]:
        if r["series"] != series: continue
        o = B[KEY(r)]
        out.append(f"| {r[field]:,} | {o['goodput_per_s']} -> **{r['goodput_per_s']}** | {o['turn_ms']['p50']:,.0f} -> **{r['turn_ms']['p50']:,.0f}** | {r['turn_ms']['p95']:,.0f} / {r['turn_ms']['p99']:,.0f} | "
                   f"{o['profile_read_ms']['p50']:,.0f} -> {r['profile_read_ms']['p50']:,.0f} | {r['context_tokens_p50']} |")
    return "\n".join(out)


rows = before["rows"] + after["rows"]
turns = sum(r["turns_ok"] for r in rows); failures = sum(sum(r["failures"].values()) for r in rows); leaks = sum(r["isolation_violations"] for r in rows)
pick = lambda run, **want: next(r for r in run["rows"] if all(r[k] == v for k, v in want.items()))
c10k_b, c10k_a = pick(before, series="concepts", concepts=10000), pick(after, series="concepts", concepts=10000)
peak_b = max(r["goodput_per_s"] for r in before["rows"] if r["series"] == "clients"); peak_a = max(r["goodput_per_s"] for r in after["rows"] if r["series"] == "clients")
c100 = pick(after, series="clients", clients=100)
storage = {r["learners"]: r["observation_table_bytes"] for r in after["rows"] if r["series"] == "learners"}
m = after["meta"]; bp = m["base_point"]

doc = f"""# M26-F scalability: the tutoring data path on PostgreSQL

## In short
- {len(rows)} load runs, {turns:,} tutoring turns: **{failures} failures, {leaks} cross-learner or cross-course leaks**.
- The first run found a defect: progress was read with one query (and one audit commit) per curriculum concept. At 10,000 concepts a turn took **{c10k_b['turn_ms']['p50'] / 1000:.1f} s**. After reading the learner's records once, **{c10k_a['turn_ms']['p50']:.0f} ms**.
- Peak throughput rose from {peak_b} to **{peak_a} turns/s** on a 4-CPU database. Past that, extra clients only wait: at 100 concurrent clients the median turn takes {c100['turn_ms']['p50'] / 1000:.1f} s (P95 {c100['turn_ms']['p95'] / 1000:.1f} s).

## What was measured, and what was not
Real PostgreSQL {m['postgres']['server_version']} in a dedicated container ({m['postgres_container_limits']}; shared_buffers {m['postgres']['shared_buffers']}, synchronous_commit {m['postgres']['synchronous_commit']}, max_connections {m['postgres']['max_connections']}); host with {m['host_cpus']} CPUs.
**The model is scripted and takes no time**, so these numbers are the cost of our own code and database. One operation is a full tutoring turn through `Service.turn` plus one read of the learner's progress.
Offered load: {m['load']}. Each client is its own process with one database connection. 20 s per point, one run per point (expect some run-to-run noise).
One factor varies at a time around a base point of {bp['learners']:,} learners, {bp['clients']} concurrent clients, {bp['courses']} courses and {bp['concepts']} concepts, with {bp['history']} past interactions per learner; this is not a full grid.
Learners, histories, courses and concepts are **synthetic**. 10,000 concepts shows the storage and context path copes; the product itself teaches 2 courses with 15 concepts and 61 exercises.

## Results ("before" = commit `{before['meta']['commit'][:7]}`, "after" = `{m['commit'][:7]}`)

### Concurrent clients
{table('clients')}

### Learners
{table('learners')}

Adding learners costs almost nothing: lookups are indexed by learner. The observations table grows linearly ({storage[100] / 1e6:.0f} MB at 100 learners, {storage[1000] / 1e6:.0f} MB at 1,000, {storage[10000] / 1e6:.0f} MB at 10,000, with 100 interactions each).

### Courses per learner (100 concepts split among them)
{table('courses')}

Before the fix, one large course was the worst case, because cost followed the number of concepts in the course being studied.

### History length
{table('history')}

**Still grows with history**: each turn reads all of the learner's records. At 1,000 interactions it is acceptable; far longer histories would need a summarised or windowed read.

### Curriculum size
{table('concepts')}

## The defect
`EduStore.snapshot()` called `estimate()` for every concept; each call ran one SELECT and, because access is audited, one INSERT with its own commit.
```python
# before: one read (and one audit commit) per concept
snap = {{"states": {{c: self.estimate(learner_id, c, now, actor) for c in cs}}, ...}}
# after: one read, grouped in memory
obs = self.observations(learner_id, None, actor)
for o in obs: ...graded.setdefault(o["concept_id"], []).append(o)
snap = {{"states": {{c: derive_state(c, graded.get(c, []), now) for c in cs}}, ...}}
```
`tests/test_m26f_snapshot.py` checks the output is identical, per course and with records excluded, that the number of reads no longer depends on the number of concepts, and that another learner's principal is still refused. One consequence: the audit log now records one read per snapshot, not one per concept.

## Limits and operating guidance
- Scale out by adding worker processes (one connection each) up to the database's capacity; beyond about {peak_a:.0f} turns/s on this database size, add database CPU rather than workers. Which resource saturates first (CPU, commit latency or client code) was not isolated.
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
"""
(ROOT / "reports/EDUMAS3_M26F/SCALABILITY_BENCHMARK_RESULTS.md").write_text(doc)
print("written", len(doc), "characters;", len(rows), "runs;", turns, "turns;", failures, "failures;", leaks, "leaks")
