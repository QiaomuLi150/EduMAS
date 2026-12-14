"""Where a long learner history costs time, and whether a materialized per-concept projection is worth its complexity. PostgreSQL (EDUMAS_TEST_PG_DSN), no model.

    bash scripts/m25/native_infra.sh up && eval "$(bash scripts/m25/native_infra.sh env)"
    PYTHONPATH=src:.deps-m24 .venv/bin/python scripts/m27/profile_state.py

Part 1 times the pieces of one turn's preparation. Part 2 compares full reconstruction with a PROTOTYPE projection (this file only; not product code): read, update, rebuild,
storage and agreement with full recomputation across random additions, corrections and deletions."""
from __future__ import annotations
import json, os, random, statistics, sys, time, uuid
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT / "src"))
from edumas.auth import Principal
from edumas.edu.accept import learner_version
from edumas.edu.curriculum import Curriculum
from edumas.edu.learner_state import EduStore, derive_misconceptions, derive_state
from edumas.edu.profile import ProfileStore
from edumas.memory.store import MemoryStore
from edumas.storage import Repo

CUR = Curriculum.multi(); R = random.Random(27)
ITEMS = sorted(CUR.items)


def fresh():
    schema = "m27p_" + uuid.uuid4().hex[:8]; os.environ["EDUMAS_PG_SCHEMA"] = schema
    repo = Repo("postgres", dsn=os.environ["EDUMAS_TEST_PG_DSN"])
    mem = MemoryStore(repo, enforce=False); e = EduStore(mem, CUR); return repo, e, ProfileStore(e), schema


def seed(e, learner, n):
    ids = []
    for i in range(n):
        it = CUR.items[R.choice(ITEMS)]; ok = R.random() < 0.6
        ids.append(e.observe(learner, concept_id=it.concept, item_id=it.id, outcome="correct" if ok else "incorrect", assistance="independent" if R.random() < 0.8 else "hinted",
                             answer=it.answer if ok else it.answer + 1, observed_at=1000.0 + i, idem_key=f"s{i}")["obs_id"])
    return ids


def timed(fn, reps=15):
    xs = []
    for _ in range(reps):
        t = time.perf_counter(); fn(); xs.append((time.perf_counter() - t) * 1000)
    return round(statistics.median(xs), 2)


# ------------------------------------------------------------------ prototype projection
class Projection:
    """One row per (learner, concept): the derived state without the time-dependent review flag. Refreshed for the touched concept after every write."""
    def __init__(self, e):
        self.e = e; self.r = e.r
        with self.r.tx(): self.r.x("CREATE TABLE IF NOT EXISTS edu_projection(learner_id TEXT, concept_id TEXT, state_json TEXT, PRIMARY KEY(learner_id, concept_id))")

    def refresh(self, learner, concept):
        obs = [o for o in self.e.observations(learner, concept) if o["kind"] in ("attempt", "correction") and o["outcome"] in ("correct", "incorrect")]
        st = derive_state(concept, obs, None); mcs = derive_misconceptions(self.e.cur, obs, concept)
        with self.r.tx():
            self.r.x("DELETE FROM edu_projection WHERE learner_id=? AND concept_id=?", (learner, concept))
            self.r.x("INSERT INTO edu_projection VALUES(?,?,?)", (learner, concept, json.dumps({"state": st, "misconceptions": mcs})))

    def rebuild(self, learner):
        for c in self.e.cur.scope: self.refresh(learner, c)

    def read(self, learner):
        rows = {c: json.loads(s) for c, s in self.r.q("SELECT concept_id, state_json FROM edu_projection WHERE learner_id=?", (learner,))}
        return {"states": {c: rows[c]["state"] if c in rows else derive_state(c, [], None) for c in self.e.cur.scope},
                "misconceptions": sorted((m for v in rows.values() for m in v["misconceptions"]), key=lambda m: m["id"])}


def same(a, full):
    return a["states"] == full["states"] and a["misconceptions"] == sorted(full["misconceptions"], key=lambda m: m["id"])


def main():
    out = {"history": [], "consistency": None}
    for n in (100, 1000, 10000):
        repo, e, prof, schema = fresh(); L = "L"
        t0 = time.perf_counter(); ids = seed(e, L, n); seed_s = round(time.perf_counter() - t0, 1)
        concept = "phy.newton"
        row = {"interactions": n, "seed_s": seed_s,
               "read_all_observations_ms": timed(lambda: e.observations(L)),
               "snapshot_ms": timed(lambda: e.snapshot(L, None, 2e5)),
               "estimate_one_concept_ms": timed(lambda: e.estimate(L, concept, 2e5)),
               "prerequisite_gaps_ms": timed(lambda: e.prerequisite_gaps(L, concept, 2e5)),
               "learner_version_ms": timed(lambda: learner_version(repo, L)),
               "preferences_ms": timed(lambda: prof.preferences(L, 2e5, None))}
        p = Projection(e)
        row["projection_rebuild_ms"] = timed(lambda: p.rebuild(L), 3)
        row["projection_read_ms"] = timed(lambda: p.read(L))
        row["projection_update_one_concept_ms"] = timed(lambda: p.refresh(L, concept))
        row["projection_bytes"] = int(repo.q("SELECT COALESCE(SUM(LENGTH(state_json)),0) FROM edu_projection WHERE learner_id=?", (L,))[0][0])
        full = e.snapshot(L, None, None); row["projection_matches_full"] = same(p.read(L), full)
        out["history"].append(row); print(json.dumps(row), flush=True)
        if n == 1000:
            bad = 0; ops = {"add": 0, "correct": 0, "delete": 0}
            live = list(ids)
            for k in range(300):
                kind = R.choice(["add", "correct", "delete"]); it = CUR.items[R.choice(ITEMS)]
                if kind == "add" or not live:
                    r = e.observe(L, concept_id=it.concept, item_id=it.id, outcome=R.choice(["correct", "incorrect"]), observed_at=5000.0 + k, idem_key=f"a{k}"); live.append(r["obs_id"]); touched = it.concept; kind = "add"
                else:
                    oid = R.choice(live); target = repo.q("SELECT concept_id, item_id FROM edu_observations WHERE obs_id=?", (oid,))[0]; touched = target[0]
                    if kind == "delete": e.delete_observation(L, oid); live.remove(oid)
                    else:
                        r = e.observe(L, concept_id=target[0], item_id=target[1], kind="correction", outcome="correct", supersedes=oid, observed_at=5000.0 + k, idem_key=f"c{k}")
                        live.remove(oid)
                        if r.get("obs_id"): live.append(r["obs_id"])
                ops[kind] += 1; p.refresh(L, touched)
                bad += not same(p.read(L), e.snapshot(L, None, None))
            out["consistency"] = {"operations": ops, "checks": 300, "mismatches": bad}; print(json.dumps(out["consistency"]), flush=True)
        repo.conn.rollback(); repo.conn.execute(f'DROP SCHEMA "{schema}" CASCADE'); repo.conn.commit(); repo.conn.close()
    dest = ROOT / "evidence" / "m27"; (dest / "state_profile.json").write_text(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
