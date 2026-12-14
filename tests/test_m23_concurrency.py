"""M23 native-PostgreSQL concurrency for the learner state: separate connections (one per thread), authoritative constraints, no process-local lock as the correctness mechanism.
Skipped without EDUMAS_TEST_PG_DSN; also runs on SQLite (serialised by BEGIN IMMEDIATE) for the logical invariants."""
import os, threading, time, uuid, random
import pytest
from edumas.edu.curriculum import Curriculum
from edumas.edu.learner_state import EduStore, derive_state
from edumas.edu.profile import ProfileStore
from edumas.memory.store import MemoryStore
from edumas.storage import Repo

CUR = Curriculum(); DSN = os.environ.get("EDUMAS_TEST_PG_DSN")
BACKENDS = ["sqlite"] + (["postgres"] if DSN else [])


class World:
    def __init__(self, backend, tmp_path):
        self.backend, self.tmp = backend, tmp_path; self.schema = None
        if backend == "postgres": self.schema = "m23c_" + uuid.uuid4().hex[:10]; os.environ["EDUMAS_PG_SCHEMA"] = self.schema; self.main = Repo("postgres", dsn=DSN)
        else: self.path = str(tmp_path / "c.sqlite"); self.main = Repo("sqlite", self.path)
        self.stores()   # create tables

    def conn(self):
        return Repo("postgres", dsn=DSN) if self.backend == "postgres" else Repo("sqlite", self.path)

    def stores(self, repo=None):
        r = repo or self.main; m = MemoryStore(r, enforce=False); e = EduStore(m, CUR); return m, e, ProfileStore(e)

    def close(self):
        if self.schema: self.main.conn.rollback(); self.main.conn.execute(f'DROP SCHEMA "{self.schema}" CASCADE'); self.main.conn.commit(); self.main.conn.close()


@pytest.fixture(params=BACKENDS)
def w(request, tmp_path):
    x = World(request.param, tmp_path); yield x; x.close()


def par(n, fn):
    errs, out = [], [None] * n
    def run(i):
        try: out[i] = fn(i)
        except BaseException as e: errs.append(e)
    ts = [threading.Thread(target=run, args=(i,)) for i in range(n)]; [t.start() for t in ts]; [t.join() for t in ts]
    assert not errs, errs; return out


def attempt(e, item, ans, t, key, **kw):
    mt = CUR.match(item, ans)
    return e.observe("L", concept_id=CUR.items[item].concept, item_id=item, outcome="correct" if mt["correct"] else "incorrect", assistance="independent", misconception_id=mt["candidate_misconception"], error_type=mt["error_type"], answer=ans, observed_at=t, idem_key=key, **kw)


def test_simultaneous_distinct_observations_are_all_recorded_and_the_state_equals_the_serial_reference(w):
    plan = [("I-N2", 4 if i % 3 else 100, 1000.0 + i, f"k{i}") for i in range(48)]; random.Random(1).shuffle(plan)
    def go(i):
        _, e, _ = w.stores(w.conn()); return [attempt(e, *p)["action"] for p in plan[i::8]]
    res = par(8, go); assert sorted(a for r in res for a in r) == ["recorded"] * 48
    _, e, _ = w.stores(); got = e.estimate("L", "phy.newton", 5000.0)
    serial = derive_state("phy.newton", sorted([{"obs_id": f"o{i}", "item_id": it, "outcome": "correct" if CUR.match(it, a)["correct"] else "incorrect", "assistance": "independent", "observed_at": t, "created_at": t} for i, (it, a, t, k) in enumerate(plan)], key=lambda o: o["observed_at"]), 5000.0)
    assert {k: got[k] for k in ("state", "n_eligible", "n_independent", "n_independent_correct")} == {k: serial[k] for k in ("state", "n_eligible", "n_independent", "n_independent_correct")}      # order-independent


def test_duplicate_delivery_of_one_attempt_from_many_workers_leaves_one_row(w):
    def go(i):
        _, e, _ = w.stores(w.conn()); return attempt(e, "I-N2", 4, 1000.0, "same-key")["action"]
    res = par(12, go); assert sorted(res).count("recorded") == 1 and sorted(res).count("duplicate") == 11
    assert w.main.q("SELECT COUNT(*) FROM edu_observations WHERE learner_id='L'")[0][0] == 1


def test_updates_to_different_concepts_do_not_interfere(w):
    items = [("I-N2", 4), ("I-K1", 0), ("I-M1", 6), ("I-W1", 30)]
    def go(i):
        _, e, _ = w.stores(w.conn()); it, a = items[i % 4]; return [attempt(e, it, a, 1000.0 + 10 * i + j, f"c{i}-{j}")["action"] for j in range(6)]
    par(8, go); _, e, _ = w.stores()
    for it, a in items: assert e.estimate("L", CUR.items[it].concept, 9999.0)["n_independent"] == 12


def test_concurrent_corrections_of_one_observation_have_exactly_one_winner(w):
    for rnd in range(20):      # the race is timing-dependent: many rounds, each on a fresh observation
        _, e0, p0 = w.stores(); item = ["I-N2", "I-N5", "I-K1", "I-K2"][rnd % 4]; oid = attempt(e0, item, 100, 1000.0 + rnd, f"orig{rnd}")["obs_id"]
        bar = threading.Barrier(6)
        def go(i):
            _, e, p = w.stores(w.conn()); bar.wait(); r = p.correct_attempt("L", oid, 4 + i, 3000.0 + rnd * 10 + i); return r["action"]
        res = par(6, go); assert res.count("recorded") == 1, (rnd, res)
        rows = w.main.q("SELECT status FROM edu_observations WHERE learner_id='L' AND supersedes=? OR obs_id=?", (oid, oid)); assert sorted(r[0] for r in rows) == ["active", "superseded"], (rnd, rows)      # one active successor, the original kept as history


def test_concurrent_persistent_preference_updates_leave_exactly_one_active_row(w):
    _, _, p0 = w.stores()
    bar = threading.Barrier(8)
    def go(i):
        _, _, p = w.stores(w.conn()); bar.wait(); return p.record("L", dim="preference", key="pref.style", value={"value": ["mathematical", "analogy", "visual", "example"][i % 4], "avoid": []}, span=f"I prefer {i}", observed_at=1000.0 + i, idem_key=f"pref{i}")["action"]
    par(8, go); rows = w.main.q("SELECT status, COUNT(*) FROM edu_profile_obs WHERE learner_id='L' GROUP BY status"); d = dict(rows)
    assert d.get("active") == 1 and d.get("superseded") == 7


def test_reads_during_concurrent_writes_are_consistent(w):
    stop = threading.Event(); seen = []
    def reader(i):
        _, e, _ = w.stores(w.conn()); last = 0
        while not stop.is_set():
            st = e.estimate("L", "phy.newton", 9999.0); assert st["n_eligible"] >= last; last = st["n_eligible"]; seen.append(last)
    rt = [threading.Thread(target=reader, args=(i,)) for i in range(2)]; [t.start() for t in rt]
    deadline = time.time() + 30
    while len(seen) < 2 and time.time() < deadline: time.sleep(0.01)      # both readers have sampled BEFORE the writers start: on a small host the writers could otherwise finish before a reader ran once, and 'reads during writes' would assert nothing
    assert len(seen) >= 2, 'the readers never started'
    try:
        def go(i):
            _, e, _ = w.stores(w.conn()); [attempt(e, "I-N2", 4, 1000.0 + 20 * i + j, f"r{i}-{j}") for j in range(10)]
        par(4, go)
    finally: stop.set(); [t.join() for t in rt]
    _, e, _ = w.stores(); assert e.estimate("L", "phy.newton", 9999.0)["n_eligible"] == 40 and seen and max(seen) <= 40


def test_deletion_racing_with_writes_never_resurrects_or_corrupts(w):
    _, e0, _ = w.stores(); oid = attempt(e0, "I-N2", 100, 1000.0, "victim")["obs_id"]
    def go(i):
        _, e, _ = w.stores(w.conn())
        if i == 0: return e.delete_observation("L", oid)
        return [attempt(e, "I-N2", 4, 2000.0 + 10 * i + j, f"w{i}-{j}")["action"] for j in range(5)]
    par(4, go); assert w.main.q("SELECT status FROM edu_observations WHERE obs_id=?", (oid,))[0][0] == "deleted"
    assert attempt(e0, "I-N2", 100, 1000.0, "victim")["action"] == "duplicate" and w.main.q("SELECT COUNT(*) FROM edu_observations WHERE learner_id='L' AND status='active'")[0][0] == 15
