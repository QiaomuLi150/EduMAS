#!/usr/bin/env python
"""Matched OFFLINE evaluation: m1 / M2+ / M3 / experimental M4 on identical histories, queries, roles and exact budgets.
Deterministic hash embeddings (and a random-embedding negative control): retrieval MECHANICS and information loss only - no semantic-quality claim.
  m4_offline_eval.py --out DIR [--backend sqlite|postgres] [--reps 20]"""
import argparse, asyncio, json, os, random, statistics, sys, time, uuid
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT / "src")); sys.path.insert(0, str(ROOT / "tests"))
os.environ["EDUMAS_M4"] = "1"
from qdrant_client import QdrantClient
from edumas import memlab as LAB, memtemporal as T
from edumas.auth import Principal
from edumas.evalworkloads import memory_families, PREFS
from edumas.memory.arms import Tokenizer, arm_context, _render
from edumas.memory.baselines import RawIndex
from edumas.memory.episodic import EpisodicMemory
from edumas.memory.extract import candidates_from_run
from edumas.memory.index import MemoryIndex
from edumas.memory.store import MemoryStore
from edumas.storage import Repo
from test_m8_memory import FakeLLM as HashEmb

ARMS = ("m1", "m2plus", "m3", "m4")
PREF_M3 = {"visual": ("pref.style", "visual"), "short": ("pref.length", "short"), "steps": ("pref.steps", "step_by_step")}


class Tok(Tokenizer):
    def __init__(self): self.cache = {}; self.exact = True
    def count(self, t): return max(1, len(t.split()))


class CountingEmb:
    def __init__(self, inner): self.inner, self.requests, self.texts = inner, 0, 0
    async def embed(self, texts, purpose="unspecified"): self.requests += 1; self.texts += len(texts); return await self.inner.embed(texts, purpose)


_STOP = set("a an the of to is are and or in on for with that this it its be as by at my me i we you your was were do does did help give hint about".split())


class LexEmb:
    """Deterministic LEXICAL embedding: 1024-bucket stopword-filtered bag of words (crude stemming). Ranking by word overlap - not semantic."""
    async def embed(self, texts, purpose="unspecified"):
        import hashlib, re
        out = []
        for t in texts:
            v = [0.0] * 1024
            for w in re.findall(r"[a-z0-9]+", t.lower()):
                if w in _STOP: continue
                w = w[:-1] if len(w) > 4 and w.endswith("s") else w
                v[int(hashlib.md5(w.encode()).hexdigest(), 16) % 1024] += 1.0
            n = sum(x * x for x in v) ** 0.5 or 1.0; out.append([x / n for x in v])
        return out


class RandomEmb:
    async def embed(self, texts, purpose="unspecified"):
        out = []
        for _ in texts:
            v = [random.random() - 0.5 for _ in range(32)]; n = sum(x * x for x in v) ** 0.5; out.append([x / n for x in v])
        return out


def world(backend, emb_cls=HashEmb, schema=None):
    if backend == "postgres":
        os.environ["EDUMAS_PG_SCHEMA"] = schema; repo = Repo("postgres", dsn=os.environ["EDUMAS_DATABASE_URL"])
    else: repo = Repo("sqlite", ":memory:")
    st = MemoryStore(repo, enforce=True); qc = QdrantClient(location=":memory:")
    e_raw, e_m3, e_ep = CountingEmb(emb_cls()), CountingEmb(emb_cls()), CountingEmb(emb_cls())
    raw = RawIndex("", e_raw, st, collection="raw", client=qc); m3i = MemoryIndex("", e_m3, st, collection="m3", client=qc); ep = EpisodicMemory(st, e_ep, client=qc, collection="ep")
    return repo, st, raw, m3i, ep, {"m2plus": e_raw, "m3": e_m3, "m4": e_ep}


async def dev_families(st, raw, m3i, ep, tok, prefix):
    """DEV memory workload (evalworkloads.memory_families, exposed DEV): turn 2 should carry the turn-1 preference; turn 3's present-turn override should NOT be contradicted."""
    fams = memory_families("m4-offline", 6); rows = []
    learners = [f"{prefix}_{f['id']}" for f in fams]; P = Principal("dev", frozenset(learners))
    for f in fams:
        L = f"{prefix}_{f['id']}"; sid = st.r.create_session(); st.bind_session(sid, L, P); key = PREF_M3[f["pref"]]; phrase = PREFS[f["pref"]][0]
        async def ingest(text, day):
            ts = T.T0 + day * 86400; e = st.add_event(L, sid, f"{L}-{day}", "turn", {"text": text, "attempt": ""}, ts, actor=P)
            for c in candidates_from_run({"text": text}, {}, "completed", e, f"{L}-{day}", ts): st.apply(L, c, now=ts, actor=P)
            await raw.add_turn(L, e, "student", text, ts, sid); await ep.add_turn(L, e, text, ts, actor=P)
            for _ in range(3):
                if not (await m3i.sync()).get("done"): break
        await ingest(f["turns"][0]["text"], 0)
        for arm in ARMS:
            for ti, kind in ((1, "pref_applies"), (2, "override_wins")):
                out = await arm_context(arm, st, m3i, raw, tok, L, sid, {"text": f["turns"][ti]["text"]}, [], f"{L}-{arm}-{ti}", P, budget_tokens=600, episodic=ep)
                text = _render(out["blocks"]).lower(); vals = []
                for u in out.get("used", []):
                    it = None if (u.get("raw") or u.get("episode")) else st._item(L, u["item_id"])
                    if it and it["subtype"] == "preference": vals.append((it["key"], it["value"].get("value")))
                present = LAB._norm(phrase)[:40] in LAB._norm(text) or tuple(key) in vals
                rows.append({"family": f["id"], "pref": f["pref"], "arm": arm, "kind": kind, "pref_evidence_delivered": present, "tokens": out["stats"].get("tokens_exact")})
    agg = {}
    for arm in ARMS:
        a = [r for r in rows if r["arm"] == arm]
        agg[arm] = {"pref_applies_delivered": sum(r["pref_evidence_delivered"] for r in a if r["kind"] == "pref_applies"), "pref_applies_n": sum(1 for r in a if r["kind"] == "pref_applies"),
                    "override_turn_stored_pref_delivered": sum(r["pref_evidence_delivered"] for r in a if r["kind"] == "override_wins"), "override_n": sum(1 for r in a if r["kind"] == "override_wins")}
    return {"rows": rows, "summary": agg}


async def one(backend, emb_cls, prefix, schema=None, distractors=0):
    repo, st, raw, m3i, ep, embs = world(backend, emb_cls, schema)
    try:
        tok = Tok()
        lab = await LAB.run_lab(st, raw, tok, ARMS, mem_index=m3i, episodic=ep, prefix=prefix + "L")
        lab30 = await LAB.run_lab(st, raw, tok, ARMS, mem_index=m3i, episodic=ep, prefix=prefix + "X", distractors=30)
        tmp = await T.run_fixture(st, raw, tok, mem_index=m3i, arms=ARMS, episodic=ep, prefix=prefix + "T",
                                  after_seed=lambda: _drain(m3i))
        dev = await dev_families(st, raw, m3i, ep, tok, prefix + "D")
        storage = {"mem_events": repo.q("SELECT COUNT(*) FROM mem_events")[0][0], "mem_items": repo.q("SELECT COUNT(*) FROM mem_items")[0][0], "mem_episodes": ep.counts(),
                   "encoder": {k: {"requests": v.requests, "texts": v.texts} for k, v in embs.items()}}
        return {"lab": lab, "lab30": lab30, "temporal": tmp, "dev": dev, "storage": storage}
    finally:
        if backend == "postgres":
            try: repo.conn.rollback(); repo.conn.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'); repo.conn.commit()
            except Exception: pass


async def _drain(m3i):
    for _ in range(3):
        if not (await m3i.sync()).get("done"): break


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--out", required=True); ap.add_argument("--backend", default="sqlite"); ap.add_argument("--reps", type=int, default=20); a = ap.parse_args()
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True); random.seed(15)
    schema = "m4_offline_" + uuid.uuid4().hex[:8] if a.backend == "postgres" else None
    main_run = asyncio.run(one(a.backend, LexEmb, "h", schema))
    ctrl = asyncio.run(one("sqlite", RandomEmb, "r"))      # negative control: retrieval-dependent coverage must drop with uninformative vectors
    lat = {arm: [] for arm in ARMS}
    for i in range(a.reps):                                  # latency: repeated lab runs (in-process, offline; relative only)
        r = asyncio.run(one("sqlite", LexEmb, f"p{i}"))
        for row in r["lab"]["rows"]: lat[row["arm"]].append(row["latency_s"])
    latency = {arm: {"n": len(v), "p50_ms": round(1000 * statistics.median(v), 3), "p95_ms": round(1000 * sorted(v)[int(0.95 * (len(v) - 1))], 3)} for arm, v in lat.items()}
    rep = {"backend": a.backend, "embeddings": "deterministic lexical 1024-bucket bag of words (ranking by word overlap; NO semantic-quality claim)", "lab_summary": main_run["lab"]["summary"], "temporal_summary": main_run["temporal"]["summary"],
           "temporal_violations": {f"{r['arm']}/{r['scenario']}": r["violations"] for r in main_run["temporal"]["rows"] if r["violations"]},
           "dev_families": main_run["dev"]["summary"], "storage_and_indexing": main_run["storage"], "latency_offline": latency,
           "lab30_summary": main_run["lab30"]["summary"],
           "negative_control_random_embeddings": {"lab_coverage": {k: v["coverage"] for k, v in ctrl["lab"]["summary"].items()}, "lab30_coverage": {k: v["coverage"] for k, v in ctrl["lab30"]["summary"].items()},
                                                  "lab30_violations": {k: v["violation_list"] for k, v in ctrl["lab30"]["summary"].items()}, "lab_violations": {k: v["violation_list"] for k, v in ctrl["lab"]["summary"].items()}}}
    (out / "report.json").write_text(json.dumps(rep, indent=1, sort_keys=True, default=str))
    (out / "lab_rows.json").write_text(json.dumps(main_run["lab"]["rows"], indent=1, default=str)); (out / "temporal_rows.json").write_text(json.dumps(main_run["temporal"]["rows"], indent=1, default=str))
    (out / "dev_rows.json").write_text(json.dumps(main_run["dev"]["rows"], indent=1, default=str))
    print(json.dumps({k: rep[k] for k in ("temporal_violations", "dev_families", "latency_offline", "negative_control_random_embeddings")}, indent=1))
    for arm, s in rep["lab30_summary"].items(): print("lab30", arm, {k: s[k] for k in ("coverage", "violations", "violation_list", "duplicate_lines", "over_budget", "tokens_total")})
    for arm, s in rep["lab_summary"].items(): print(arm, {k: s[k] for k in ("coverage", "violations", "duplicate_lines", "over_budget", "tokens_total", "tokens_per_delivered_fact")})
    print(json.dumps(rep["storage_and_indexing"], indent=0))


main()
