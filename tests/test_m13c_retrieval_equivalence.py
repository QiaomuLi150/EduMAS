"""M13-C: SQL pushdown / bounded candidate selection must be RESULT-EQUIVALENT to the original full-load implementation (same blocks, used items, eligible list, overrides, quotas, budget compliance)."""
import asyncio, json, os, random, time
import pytest
from test_m8_memory import FakeQ, FakeLLM
from edumas.auth import Principal
from edumas.memory.arms import arm_context
from edumas.memory.extract import problem_hash
from edumas.memory.index import MemoryIndex, MISC_TTL_S, retrieve
from edumas.memory.store import MemoryStore
from edumas.storage import Repo


def seed(st, learner, rnd, n, now):
    cols = "item_id,learner_id,mtype,subtype,key,value_json,basis,status,version,supports,concept_ids_json,created_at,observed_at,valid_from,valid_until,superseded_by,contradicts_json"
    concepts = [f"c{k}" for k in range(12)]; rows = []
    for i in range(n):
        sub = rnd.choice(["preference", "misconception", "concept_outcome", "concept_outcome", "resolved_question"])
        cs = rnd.sample(concepts, rnd.choice([0, 1, 1, 2])); status = rnd.choice(["active", "active", "active", "hypothesis", "superseded"])
        val = {"value": rnd.choice(["short", "visual", "detailed"])} if sub == "preference" else ({"problem_hash": rnd.choice([problem_hash("help with fractions"), "deadbeef00"]), "answer": 1} if sub == "resolved_question" else {"state": rnd.choice(["struggling", "likely_proficient"])})
        key = f"pref.k{i}" if sub == "preference" else f"{sub}.{i}"
        obs = now - rnd.choice([1, 5, 50, 200]) * 86400 * (1 if sub != "misconception" else rnd.choice([0.1, 1, 2]))
        vu = rnd.choice([None, None, None, now - 100, now + 1000])
        rows.append((f"it_{learner}_{i}", learner, "semantic", sub, key, json.dumps(val), rnd.choice(["explicit", "observed"]), status, rnd.randint(1, 3), rnd.randint(1, 5), json.dumps(cs), obs, obs, obs, vu, None, None))
    with st.r.tx():
        for r in rows: st.r.x(f"INSERT INTO mem_items({cols}) VALUES({','.join('?' * 17)})", r)
    return rows


def run(st, idx, learner, sid, req, cids, pr, pushdown):
    os.environ["EDUMAS_RETRIEVE_PUSHDOWN"] = "1" if pushdown else "0"
    try: return asyncio.run(retrieve(st, idx, learner, sid, req, cids, "r", actor=pr))
    finally: os.environ.pop("EDUMAS_RETRIEVE_PUSHDOWN", None)


def norm(out):
    return {"blocks": out["blocks"], "used": sorted((u["item_id"], u["version"], tuple(sorted(u["roles"]))) for u in out["used"]), "eligible": sorted((e["item_id"], e["version"], e["selected"], e["relevance"]) for e in out["eligible"]),
            "overrides": out["current_overrides"], "dropped": sorted((d["item_id"], d["why"]) for d in out["dropped"] if d["why"] != "stale"), "candidates": None}


@pytest.mark.parametrize("seed_", range(12))
def test_pushdown_is_result_equivalent_to_the_original(seed_):
    rnd = random.Random(seed_); st = MemoryStore(Repo("sqlite", ":memory:"), enforce=False); q = FakeQ(); idx = MemoryIndex("", FakeLLM(), st, client=q); now = time.time()
    lid = "L"; pr = Principal("p", frozenset({lid})); sid = st.r.create_session(); st.bind_session(sid, lid, pr); rows = seed(st, lid, rnd, rnd.choice([5, 40, 200]), now); seed(st, "OTHER", rnd, 30, now)
    # semantic-index hits for a few items (valid and stale versions) to exercise the hit path
    from qdrant_client.models import PointStruct
    from edumas.memory.index import pid
    for r in rnd.sample(rows, min(6, len(rows))):
        if r[7] == "active": q.upsert("c", [PointStruct(id=pid(r[0], r[8]), vector=[1.0] * 32, payload={"learner_id": lid, "item_id": r[0], "version": r[8]})])
    q.cols["edumas3_memory_v1"] = 1; idx._ready = True
    async def fake_search(learner_id, query, k=8):
        hs = [(r[0], r[8] if rnd.random() > .2 else r[8] + 1, round(rnd.uniform(.4, 1.0), 2)) for r in rnd.sample(rows, min(4, len(rows))) if r[1] == learner_id]; return hs
    hits_cache = {}
    async def cached(learner_id, query, k=8):
        key = (learner_id, query); hits_cache.setdefault(key, await fake_search(learner_id, query, k)); return hits_cache[key]
    idx.search = cached
    for text, cids in (("help with fractions", ["c1", "c2"]), ("tell me about decimals and prefer short hints", ["c3"]), ("x", []), ("I prefer visual explanations", ["c0", "c5", "c7"])):
        a = run(st, idx, lid, sid, {"text": text, "constraint": rnd.choice([None, "hint_only"])}, cids, pr, False); b = run(st, idx, lid, sid, {"text": text, "constraint": None}, cids, pr, True) if False else None
        req = {"text": text, "constraint": rnd.choice([None, "hint_only"])}
        a = run(st, idx, lid, sid, req, cids, pr, False); b = run(st, idx, lid, sid, req, cids, pr, True)
        assert norm(a) == norm(b), (seed_, text)
        assert not a["blocks"] or all(len(v) < 4000 for v in a["blocks"].values())


def test_equivalence_through_the_budgeted_arm_and_isolation():
    rnd = random.Random(99); st = MemoryStore(Repo("sqlite", ":memory:"), enforce=True); now = time.time(); pr = Principal("p", frozenset({"L"})); sid = st.r.create_session(); st.bind_session(sid, "L", pr); seed(st, "L", rnd, 150, now); seed(st, "M", rnd, 150, now)
    class Tok: exact = True; count = staticmethod(len)
    outs = []
    for pd in (False, True):
        os.environ["EDUMAS_RETRIEVE_PUSHDOWN"] = "1" if pd else "0"
        try: outs.append(asyncio.run(arm_context("m3", st, None, None, Tok(), "L", sid, {"text": "help with fractions", "intent": "hint"}, ["c1", "c2"], "r", pr, budget_tokens=600)))
        finally: os.environ.pop("EDUMAS_RETRIEVE_PUSHDOWN", None)
    assert outs[0]["blocks"] == outs[1]["blocks"] and outs[1]["stats"]["m3_budget_certified"] and len(arm_blocks := "\n\n".join(outs[1]["blocks"].values())) <= 600
    assert all(u["item_id"].startswith("it_L_") for u in outs[1]["used"])          # no other learner's item can be selected
