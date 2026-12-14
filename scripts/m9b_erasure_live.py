"""Real PostgreSQL + real Qdrant erasure validation in isolated namespaces (schema edumas_m9bfix, Qdrant collection prefix m9bfix_). Embeddings use the real encoder; no generative calls.
Schedules: A same worker object, B separate worker objects (Codex two-worker interleavings), C erase after upsert before acknowledgment, D worker killed after upsert + restart, E duplicate delivery,
F obsolete-version validation (worker validated v1; learner re-created/updated; erased). Success = completed erasure semantics (complete_erasure) AND zero residual points via an actual Qdrant scroll."""
import asyncio, json, os, sys, tempfile, threading, time, uuid
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
ROOT = Path(".").resolve(); sys.path.insert(0, str(ROOT / "src"))
os.environ.update(EDUMAS_PG_SCHEMA="edumas_m9bfix", EDUMAS_STATE_BACKEND="postgres")
from qdrant_client import QdrantClient
from edumas.auth import Principal
from edumas.config import Config
from edumas.inference import LLM, Ledger
from edumas.memory.index import MemoryIndex
from edumas.memory.store import Candidate, MemoryStore
from edumas.storage import Repo
cfg = Config.load(); tmp = Path(tempfile.mkdtemp()); llm = LLM(cfg, Ledger(tmp / "l.json", 10, 1000, log_path=tmp / "b.jsonl")); q = QdrantClient(url=cfg.qdrant_url, timeout=20); COL = "m9bfix_edumas3_memory_v1"
repo = Repo("postgres", dsn=cfg.postgres_dsn); store = MemoryStore(repo, enforce=True); OUT = ROOT / "reports/EDUMAS3_M9B_FIX"; OUT.mkdir(parents=True, exist_ok=True); results = {}


def residual(lid):
    from qdrant_client.models import Filter, FieldCondition, MatchValue
    if COL not in {c.name for c in q.get_collections().collections}: return 0
    pts, _ = q.scroll(COL, scroll_filter=Filter(must=[FieldCondition(key="learner_id", match=MatchValue(value=lid))]), limit=1000, with_payload=True); return len(pts)


def seed(n=3):
    lid = "lv_" + uuid.uuid4().hex[:10]; pr = Principal("live", frozenset({lid})); sid = repo.create_session(); store.bind_session(sid, lid, pr)
    for i, (k, v) in enumerate([("pref.length", "short"), ("pref.style", "visual"), ("pref.steps", "summary")][:n]):
        e = store.add_event(lid, sid, f"s{i}", "turn", {"t": i}, observed_at=__import__("time").time(), actor=pr); store.apply(lid, Candidate(kind="preference", key=k, value={"value": v}, basis="explicit", event_id=e, run_id=f"s{i}"), actor=pr)
    return lid, pr, sid


class FreshEmbedder:
    """The harness calls asyncio.run() repeatedly from several threads, so it must not share one long-lived HTTP client across event loops (the application itself runs a single loop)."""
    async def embed(self, texts, purpose="unspecified"):
        import httpx
        async with httpx.AsyncClient() as c:
            r = await c.post(f"{cfg.embed_base_url}/embeddings", json={"model": cfg.embed_model, "input": texts}, timeout=60); r.raise_for_status(); return [x["embedding"] for x in r.json()["data"]]


def idx(): return MemoryIndex(cfg.qdrant_url, FreshEmbedder(), store, collection=COL, client=q)


def hold_upsert(index):
    staged, unblock = threading.Event(), threading.Event(); real = q.upsert; first = {"t": None}
    def delayed(collection_name=None, points=None, **kw):
        if threading.get_ident() == first["t"] and not staged.is_set():
            staged.set(); assert unblock.wait(20)
        return real(collection_name=collection_name, points=points, **kw)
    return staged, unblock, delayed, first, real


def two_worker(separate: bool):
    lid, pr, sid = seed(); a = idx(); b = idx() if separate else a; staged, unblock, delayed, first, real = hold_upsert(a); q.upsert = delayed
    def write(): first["t"] = threading.get_ident(); return asyncio.run(a.sync())
    def erase(): store.delete_learner(lid, actor=pr); return asyncio.run(b.sync())
    try:
        with ThreadPoolExecutor(2) as ex:
            f1 = ex.submit(write); assert staged.wait(20); f2 = ex.submit(erase)
            try: f2.result(timeout=2)
            except Exception: pass
            unblock.set(); f1.result(30); f2.result(30)
    finally: q.upsert = real; unblock.set()
    out = asyncio.run(b.complete_erasure(lid)); return {"complete": out["complete"], "residual_scroll": residual(lid), "erasure_state": store.erasure_state(lid)["state"], "pending_outbox": out["pending_outbox"]}


def after_upsert_before_ack():
    lid, pr, sid = seed(1); a = idx(); real_x = repo.x
    def ack(sql, args=()):
        if sql.startswith("UPDATE mem_index_outbox SET status='done'") and not getattr(ack, "d", False): ack.d = True; store.delete_learner(lid, actor=pr)
        return real_x(sql, args)
    repo.x = ack
    try: asyncio.run(a.sync())
    finally: repo.x = real_x
    out = asyncio.run(a.complete_erasure(lid)); return {"complete": out["complete"], "residual_scroll": residual(lid)}


def killed_after_upsert_then_restart():
    lid, pr, sid = seed(2); a = idx(); real_x = repo.x; n = {"c": 0}
    def crash(sql, args=()):
        if sql.startswith("UPDATE mem_index_outbox SET status='done'"):
            n["c"] += 1
            if n["c"] == 1: raise KeyboardInterrupt("worker killed")
        return real_x(sql, args)
    repo.x = crash
    try: asyncio.run(a.sync())
    except KeyboardInterrupt: pass
    finally: repo.x = real_x
    before = residual(lid); store.delete_learner(lid, actor=pr); b = idx(); out = asyncio.run(b.complete_erasure(lid))        # a NEW worker object = restart
    return {"vectors_present_after_crash": before, "complete": out["complete"], "residual_scroll": residual(lid)}


def duplicate_delivery():
    lid, pr, sid = seed(3); a, b = idx(), idx(); errs = []
    def w(x):
        try: asyncio.run(x.sync())
        except Exception as e: errs.append(repr(e))
    ts = [threading.Thread(target=w, args=(x,)) for x in (a, b)]; [t.start() for t in ts]; [t.join(60) for t in ts]
    present = residual(lid); out = asyncio.run(a.complete_erasure(lid)) if False else None; store.delete_learner(lid, actor=pr); out = asyncio.run(b.complete_erasure(lid))
    return {"errors": errs, "vectors_after_two_concurrent_workers": present, "complete": out["complete"], "residual_scroll": residual(lid)}


def obsolete_version_validated_then_erased():
    lid, pr, sid = seed(1); a = idx(); staged, unblock, delayed, first, real = hold_upsert(a); q.upsert = delayed
    def write(): first["t"] = threading.get_ident(); return asyncio.run(a.sync())
    try:
        with ThreadPoolExecutor(1) as ex:
            f = ex.submit(write); assert staged.wait(20)                                   # worker validated v1 and is about to write it
            e = store.add_event(lid, sid, "upd", "turn", {"t": "upd"}, observed_at=__import__("time").time(), actor=pr); store.apply(lid, Candidate(kind="preference", key="pref.length", value={"value": "detailed"}, basis="explicit", event_id=e, run_id="upd"), actor=pr)   # v1 obsolete
            store.delete_learner(lid, actor=pr); unblock.set(); f.result(30)
    finally: q.upsert = real; unblock.set()
    out = asyncio.run(a.complete_erasure(lid)); return {"complete": out["complete"], "residual_scroll": residual(lid)}


for name, fn in (("A_two_workers_same_object", lambda: two_worker(False)), ("B_two_workers_separate_objects", lambda: two_worker(True)), ("C_erase_after_upsert_before_ack", after_upsert_before_ack),
                 ("D_worker_killed_after_upsert_restart", killed_after_upsert_then_restart), ("E_duplicate_delivery_concurrent", duplicate_delivery), ("F_obsolete_version_validated_then_erased", obsolete_version_validated_then_erased)):
    reps = []
    for rep in range(3):   # repeated: schedules are timing-sensitive
        try: reps.append(fn())
        except Exception as e: reps.append({"error": f"{type(e).__name__}: {str(e)[:200]}"})
    ok = all(r.get("complete") and r.get("residual_scroll") == 0 and not r.get("error") for r in reps); results[name] = {"pass": ok, "repetitions": reps}
    print(name, "PASS" if ok else "FAIL", flush=True)
results["all_pass"] = all(v["pass"] for v in results.values()); results["namespaces"] = {"pg_schema": "edumas_m9bfix", "qdrant_collection": COL, "backend": "real PostgreSQL + real Qdrant (localhost)"}
results["embedding_requests_note"] = "real encoder; no generative calls"; (OUT / "erasure_live_results.json").write_text(json.dumps(results, indent=1, default=str)); print("all_pass", results["all_pass"])
