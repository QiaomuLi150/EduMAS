"""M13-C native PostgreSQL + native Qdrant retrieval evaluation (hash embeddings: NO model/embedding requests). Isolated PG schema + Qdrant collection, removed afterwards.
  M13C_SRC=<src> m13c_qdrant_eval.py --learners 2000 --items 10 --probe 150 --out file.jsonl
Compares per-probe delivered memory between the revision's retrieve() and (when both trees are run) across revisions via a digest of the delivered blocks."""
import argparse, asyncio, hashlib, json, os, random, resource, sys, time, uuid
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; SRC = os.environ.get("M13C_SRC") or str(ROOT / "src"); sys.path.insert(0, SRC); sys.path.insert(0, str(ROOT / "tests"))
ap = argparse.ArgumentParser(); ap.add_argument("--learners", type=int, default=2000); ap.add_argument("--items", type=int, default=10); ap.add_argument("--probe", type=int, default=150); ap.add_argument("--out", required=True); a = ap.parse_args()
pgs = "m13q_" + uuid.uuid4().hex[:8]; os.environ.update(EDUMAS_STATE_BACKEND="postgres", EDUMAS_PG_SCHEMA=pgs, EDUMAS_RETRIEVE_PUSHDOWN=os.environ.get("EDUMAS_RETRIEVE_PUSHDOWN", "1"))
from edumas.config import Config
from edumas.storage import Repo
from edumas.memory.store import MemoryStore
from edumas.memory.index import MemoryIndex, pid
from edumas.memory.arms import arm_context
from qdrant_client import QdrantClient
from qdrant_client.models import PointStruct, Distance, VectorParams, PayloadSchemaType
cfg = Config.load(); col = "m13c_" + uuid.uuid4().hex[:8]
class Emb:
    async def embed(self, texts, purpose="x"):
        out = []
        for t in texts:
            v = [0.0] * 32
            for w in t.lower().split(): v[int(hashlib.md5(w.encode()).hexdigest(), 16) % 32] += 1
            n = sum(x * x for x in v) ** 0.5 or 1; out.append([x / n for x in v])
        return out
class Tok: exact = True; count = staticmethod(lambda t: len(t) // 4)
def pct(v, q): v = sorted(v); return round(v[min(len(v) - 1, int(q * (len(v) - 1)))] * 1000, 3)
async def main():
    repo = Repo("postgres", dsn=cfg.postgres_dsn); st = MemoryStore(repo, enforce=False); q = QdrantClient(url=cfg.qdrant_url, timeout=60); emb = Emb(); rnd = random.Random(5); now = time.time()
    q.create_collection(col, vectors_config=VectorParams(size=32, distance=Distance.COSINE)); q.create_payload_index(col, "learner_id", PayloadSchemaType.KEYWORD)
    cols = "item_id,learner_id,mtype,subtype,key,value_json,basis,status,version,supports,concept_ids_json,created_at,observed_at,valid_from,valid_until,superseded_by,contradicts_json"; subs = ["preference", "misconception", "concept_outcome", "concept_outcome", "resolved_question"]; rows = []; pts = []
    lids = [f"L{i}" for i in range(a.learners)] + ["HEAVY"]
    for lid in lids:
        for k in range(1000 if lid == "HEAVY" else a.items):
            sub = subs[k % 5]; iid = f"{lid}_{k}"; rows.append((iid, lid, "semantic", sub, f"{sub}.{k}", json.dumps({"value": "short"} if sub == "preference" else {"state": "struggling"}), "observed", "active", 1, 2, json.dumps([f"c{k % 40}"]), now, now - k * 600, now, None, None, None))
    t0 = time.time()
    for i in range(0, len(rows), 5000):
        with repo.conn.cursor() as cur: cur.executemany(f"INSERT INTO mem_items({cols}) VALUES({','.join(['%s'] * 17)})", rows[i:i + 5000])
        repo.conn.commit()
    vecs = await emb.embed([f"{r[3]} {r[4]} c{int(r[0].rsplit('_', 1)[1]) % 40}" for r in rows])
    for i in range(0, len(rows), 1000): q.upsert(col, points=[PointStruct(id=pid(r[0], 1), vector=v, payload={"learner_id": r[1], "item_id": r[0], "version": 1, "subtype": r[3]}) for r, v in zip(rows[i:i + 1000], vecs[i:i + 1000])])
    build_s = round(time.time() - t0, 1); idx = MemoryIndex(cfg.qdrant_url, emb, st, collection=col, client=q); idx._ready = True; res = {}; digests = []
    for label, pick, n in (("typical_learner", lambda: rnd.choice(lids[:-1]), a.probe), ("heavy_learner_1000_items", lambda: "HEAVY", max(30, a.probe // 5))):
        lat = []
        for _ in range(n):
            lid = pick(); st.learner_of = (lambda s, _l=lid: _l); sid = repo.create_session(); cids = [f"c{rnd.randrange(40)}", f"c{rnd.randrange(40)}"]
            t = time.perf_counter(); r = await arm_context("m3", st, idx, None, Tok(), lid, sid, {"text": f"help with fractions c{cids[0]}", "intent": "hint"}, cids, "r", None, budget_tokens=600); lat.append(time.perf_counter() - t)
            digests.append(hashlib.sha256(json.dumps([lid, sorted(r["blocks"].items()), sorted((u["item_id"], tuple(u["roles"])) for u in r["used"])], sort_keys=True).encode()).hexdigest()[:16])
        res[label] = {"p50_ms": pct(lat, .5), "p95_ms": pct(lat, .95), "n": len(lat)}
    row = {"revision_src": SRC, "pushdown": os.environ["EDUMAS_RETRIEVE_PUSHDOWN"], "native": "PostgreSQL + Qdrant", "learners": a.learners, "items_per_learner": a.items, "points": len(rows), "build_s": build_s, "retrieval": res,
           "delivery_digest": hashlib.sha256("".join(digests).encode()).hexdigest()[:16], "peak_rss_mb": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1)}
    print(json.dumps(row)); open(a.out, "a").write(json.dumps(row) + "\n")
    q.delete_collection(col); repo.conn.rollback(); repo.conn.execute(f'DROP SCHEMA "{pgs}" CASCADE'); repo.conn.commit()
asyncio.run(main())
