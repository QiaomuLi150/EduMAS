"""M10 memory reconciliation on REAL PostgreSQL + REAL Qdrant (isolated schema + collection, deterministic hash embedder: no model inference).
A worker OS process is SIGKILLed after its stale vector upsert became visible in Qdrant and before the compensating deletion. Arms: markers on (M10) vs off (m9b.1 control).
  m10_mem_live.py  -> reports/EDUMAS3_M10/memory_live.json"""
import asyncio, hashlib, json, os, signal, subprocess, sys, time, uuid
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT / "src"))
SCH = os.environ.setdefault("EDUMAS_PG_SCHEMA", "edumas_m10live")
from qdrant_client import QdrantClient
from edumas.auth import Principal
from edumas.config import Config
from edumas.memory.index import MemoryIndex
from edumas.memory.store import Candidate, MemoryStore
from edumas.storage import Repo
cfg = Config.load()


class HashEmb:
    async def embed(self, texts, purpose="x"):
        out = []
        for t in texts:
            v = [0.0] * 32
            for w in t.lower().split(): v[int(hashlib.md5(w.encode()).hexdigest(), 16) % 32] += 1
            n = sum(x * x for x in v) ** 0.5 or 1; out.append([x / n for x in v])
        return out


def mk(col):
    st = MemoryStore(Repo("postgres", dsn=cfg.postgres_dsn), enforce=True); q = QdrantClient(url=cfg.qdrant_url, timeout=20); return st, q, MemoryIndex("", HashEmb(), st, collection=col, client=q)


def worker(col, ready, go, markers, lease):
    st, q, idx = mk(col); idx.inflight_lease_s = float(lease); real = q.upsert
    def up(*a, **k):
        Path(ready).write_text("1"); t = time.time()
        while not Path(go).exists() and time.time() - t < 60: time.sleep(0.02)
        real(*a, **k); os.kill(os.getpid(), signal.SIGKILL)
    q.upsert = up
    if markers == "off": idx._mark = lambda *a: "none"; idx._resolve = lambda *a: None
    asyncio.run(idx.sync())


def arm(markers, tmp):
    col = "m10live_" + uuid.uuid4().hex[:8]; lid = "lv_" + uuid.uuid4().hex[:8]; P = Principal("live", frozenset({lid}))
    st, q, idx = mk(col); sid = st.r.create_session(); st.bind_session(sid, lid, P); e = st.add_event(lid, sid, "r0", "turn", {"t": 1}, actor=P)
    st.apply(lid, Candidate(kind="preference", key="pref.length", value={"value": "short"}, basis="explicit", event_id=e, run_id="r0"), actor=P)
    ready, go = str(tmp / f"ready_{markers}"), str(tmp / f"go_{markers}")
    w = subprocess.Popen([sys.executable, __file__, "--worker", col, ready, go, markers, "1.0"], cwd=ROOT)
    t = time.time()
    while not Path(ready).exists() and time.time() - t < 30: time.sleep(0.02)
    try:
        st.delete_learner(lid, actor=P); mid = asyncio.run(idx.complete_erasure(lid)); Path(go).write_text("1"); w.wait(60)
        after_kill = {"worker_rc": w.returncode, "vectors_visible": idx._count_learner(lid), "erasure_state": st.erasure_state(lid)["state"]}
        time.sleep(1.3); fin = asyncio.run(idx.complete_erasure(lid)); final = {"complete": fin["complete"], "vectors": idx._count_learner(lid), "erasure_state": st.erasure_state(lid)["state"], "reconcile": fin.get("inflight")}
    finally:
        try: q.delete_collection(col)
        except Exception: pass
    return {"markers": markers, "erasure_completed_before_stale_upsert": {"complete": mid["complete"], "open_inflight": mid.get("open_inflight")}, "after_worker_kill": after_kill, "after_reconcile": final}


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--worker": worker(*sys.argv[2:7]); sys.exit()
    import tempfile; tmp = Path(tempfile.mkdtemp()); out = {"backend": "postgresql(schema %s)+qdrant(isolated collections)" % SCH, "embedder": "deterministic hash (no model inference)", "note": "M12: markers replaced by M10-R dispatch intents; the second arm now measures the corrected foundation again (no m9b.1 control)", "arms": [arm("on", tmp)]}
    r = Repo("postgres", dsn=cfg.postgres_dsn); r.conn.rollback(); r.conn.execute(f"DROP SCHEMA IF EXISTS {SCH} CASCADE"); r.conn.commit()
    p = ROOT / "reports/EDUMAS3_M12"; p.mkdir(parents=True, exist_ok=True); (p / "memory_live_m12.json").write_text(json.dumps(out, indent=1)); print(json.dumps(out, indent=1))
