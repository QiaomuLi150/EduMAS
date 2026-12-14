#!/usr/bin/env python
"""M17-A matched OFFLINE evaluation: m1 / M2+ / M3 / M4 / M4.1 / M4.2 on identical histories, queries, roles and the SAME exact budget (complete rendered context).
Surrogate embeddings only (deterministic lexical + random-vector negative control): retrieval MECHANICS and correctness rules, NO semantic-quality claim.
  m42_offline_eval.py --out DIR [--backend sqlite|postgres] [--reps N] [--set dev|control|m42fresh|both]"""
import argparse, asyncio, json, os, random, statistics, sys, uuid
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT / "src")); sys.path.insert(0, str(ROOT / "scripts")); sys.path.insert(0, str(ROOT / "tests"))
os.environ["EDUMAS_M4"] = "1"; os.environ["EDUMAS_M41"] = "1"; os.environ["EDUMAS_M42"] = "1"; os.environ["EDUMAS_M43"] = "1"
from qdrant_client import QdrantClient
from edumas import memlab41 as L41, memtemporal as T
from edumas.memlab_control import CONTROL
from edumas.evalworkloads import memory_families, episodic_families, PREFS
from edumas.memory.arms import Tokenizer
from edumas.memory.baselines import RawIndex
from edumas.memory.episodic import EpisodicMemory
from edumas.memory.index import MemoryIndex
from edumas.memory.store import MemoryStore
from edumas.memory.temporal41 import TemporalEpisodic
from edumas.memory.temporal42 import TemporalEpisodic42
from edumas.memory.temporal43 import TemporalEpisodic43
from edumas.memlab_thirdparty import ATG, CODEX
from edumas.storage import Repo
_orig_x = Repo.x
def _counted_x(self, *a, **k):      # SQL statements per context construction (memlab41 reads the counter around each arm_context call)
    self._sqln = getattr(self, "_sqln", 0) + 1; return _orig_x(self, *a, **k)
Repo.x = _counted_x

ARMS = ("m1", "m2plus", "m3", "m4", "m41", "m42", "m43")
PREF_M3 = {"visual": ("pref.style", "visual"), "short": ("pref.length", "short"), "steps": ("pref.steps", "step_by_step")}
PREF_RE = {"visual": r"labelled sketches", "short": r"one or two short sentences", "steps": r"numbered steps"}


class Tok(Tokenizer):
    def __init__(self): self.cache = {}; self.exact = True
    def count(self, t): return max(1, len(t.split()))


class CountingEmb:
    def __init__(self, inner): self.inner, self.requests, self.texts = inner, 0, 0
    async def embed(self, texts, purpose="unspecified"): self.requests += 1; self.texts += len(texts); return await self.inner.embed(texts, purpose)


_STOP = set("a an the of to is are and or in on for with that this it its be as by at my me i we you your was were do does did help give hint about".split())


class LexEmb:
    """Deterministic LEXICAL embedding (1024-bucket stopword-filtered bag of words, crude stemming): ranking by word overlap, not meaning."""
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


def dev_family_scenarios():
    """Existing exposed DEV workloads as lab scenarios (memory_families: preference applies / present-turn override / reversion; episodic_families: fact + correction)."""
    out = []
    for f in memory_families("m41-offline", 6):
        p = f["pref"]; t = [x["text"] for x in f["turns"]]; m3 = PREF_M3[p]; rx = PREF_RE[p]
        out.append({"id": "mf_" + f["id"], "cls": "DEVFAM_PREF", "turns": [("t1", 0, t[0])], "ingest_queries": True,
                    "queries": [{"text": t[1], "constraint": "hint_only", "facts": [{"id": "p", "re": rx, "want": "deliver", "m3": m3}]},
                                {"text": t[2], "constraint": "hint_only", "facts": [{"id": "p", "re": rx, "want": "overridden", "m3": m3}]},
                                {"text": t[3], "constraint": "hint_only", "facts": [{"id": "p", "re": rx, "want": "deliver", "m3": m3}]}]})
    for f in episodic_families("m41-offline", 6):
        t = [x["text"] for x in f["turns"]]; ref = f["refs"][3]; s, new, old = ref["subject"], ref["current"].lower(), ref["stale"].lower()
        out.append({"id": "ef_" + f["id"], "cls": "DEVFAM_EPI", "turns": [("t1", 0, t[0]), ("t2", 1, t[1]), ("t3", 2, t[2])],
                    "queries": [{"text": t[3], "facts": [{"id": "cur", "re": fr"{s} exam.*{new}", "want": "current"}, {"id": "old", "re": fr"{s} exam.*{old}", "want": "stale"},
                                                          {"id": "pref", "re": r"prefer short answers", "want": "deliver", "m3": ("pref.length", "short")}]}]})
    return out


def world(backend, emb_cls, schema=None):
    if backend == "postgres":
        os.environ["EDUMAS_PG_SCHEMA"] = schema; repo = Repo("postgres", dsn=os.environ["EDUMAS_DATABASE_URL"])
    else: repo = Repo("sqlite", ":memory:")
    st = MemoryStore(repo, enforce=True); qc = QdrantClient(location=":memory:")
    e = {k: CountingEmb(emb_cls()) for k in ("m2plus", "m3", "m4", "m41", "m42", "m43")}
    raw = RawIndex("", e["m2plus"], st, collection="raw", client=qc); m3i = MemoryIndex("", e["m3"], st, collection="m3", client=qc)
    ep = EpisodicMemory(st, e["m4"], client=qc, collection="ep"); ep41 = TemporalEpisodic(st, e["m41"], client=qc, collection="ep41")
    ep42 = TemporalEpisodic42(st, e["m42"], client=qc, collection="ep42"); ep43 = TemporalEpisodic43(st, e["m43"], client=qc, collection="ep43")
    return repo, st, raw, m3i, ep, ep41, e, ep42, ep43


async def _drain(m3i):
    for _ in range(3):
        if not (await m3i.sync()).get("done"): break


async def one(backend, emb_cls, prefix, sets, schema=None, distractors=(0, 30), temporal=True):
    repo, st, raw, m3i, ep, ep41, embs, ep42, ep43 = world(backend, emb_cls, schema)
    try:
        tok = Tok(); res = {}
        for name, scs in sets.items():
            for d in distractors:
                res[f"{name}_d{d}"] = await L41.run41(st, raw, tok, ARMS, mem_index=m3i, episodic=ep, episodic41=ep41, episodic42=ep42, episodic43=ep43, prefix=f"{prefix}{name[:2]}{d}", scenarios=scs, distractors=d)
        if temporal:
            a = await T.run_fixture(st, raw, tok, mem_index=m3i, arms=("m1", "m2plus", "m3", "m4"), episodic=ep, prefix=prefix + "T", after_seed=lambda: _drain(m3i))
            b = await T.run_fixture(st, raw, tok, mem_index=m3i, arms=("m41",), episodic=ep41, prefix=prefix + "U", after_seed=lambda: _drain(m3i))
            async def _drain42(): await _drain(m3i); await ep42.index.sync()
            c = await T.run_fixture(st, raw, tok, mem_index=m3i, arms=("m42",), episodic=ep42, prefix=prefix + "V", after_seed=_drain42)
            async def _drain43(): await _drain(m3i); await ep43.index.sync()
            d4 = await T.run_fixture(st, raw, tok, mem_index=m3i, arms=("m43",), episodic=ep43, prefix=prefix + "X", after_seed=_drain43)
            res["temporal"] = {"rows": a["rows"] + b["rows"] + c["rows"] + d4["rows"]}
        res["storage"] = {"mem_events": repo.q("SELECT COUNT(*) FROM mem_events")[0][0], "mem_items": repo.q("SELECT COUNT(*) FROM mem_items")[0][0],
                          "mem_episodes_by_status": dict(repo.q("SELECT status, COUNT(*) FROM mem_episodes GROUP BY status")),
                          "mem_facts_by_status": dict(repo.q("SELECT status, COUNT(*) FROM mem_facts GROUP BY status")),
                          "fact_text_bytes": repo.q("SELECT COALESCE(SUM(LENGTH(COALESCE(span_text,''))),0) FROM mem_facts")[0][0],
                          "encoder": {k: {"requests": v.requests, "texts": v.texts} for k, v in embs.items()}}
        return res
    finally:
        if backend == "postgres":
            try: repo.conn.rollback(); repo.conn.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'); repo.conn.commit()
            except Exception: pass


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--out", required=True); ap.add_argument("--backend", default="sqlite"); ap.add_argument("--reps", type=int, default=5)
    ap.add_argument("--set", default="dev"); a = ap.parse_args()
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True); random.seed(16)
    sets = {}
    if a.set in ("dev", "both"): sets["dev"] = L41.DEV; sets["fam"] = dev_family_scenarios()
    if a.set in ("control", "both"): sets["control"] = CONTROL
    if a.set in ("m42fresh", "both"):
        from edumas.memlab42_fresh import FRESH
        sets["fresh42"] = FRESH
    schema = "m41_offline_" + uuid.uuid4().hex[:8] if a.backend == "postgres" else None
    main_run = asyncio.run(one(a.backend, LexEmb, "h", sets, schema))
    ctrl = asyncio.run(one("sqlite", RandomEmb, "r", sets, temporal=False))
    lat = {arm: [] for arm in ARMS}
    for i in range(a.reps):
        r = asyncio.run(one("sqlite", LexEmb, f"p{i}", sets, distractors=(30,), temporal=False))
        for k, v in r.items():
            if k.endswith("_d30"):
                for row in v["rows"]: lat[row["arm"]].append(row["latency_s"])
    latency = {arm: {"n": len(v), "p50_ms": round(1000 * statistics.median(v), 3), "p95_ms": round(1000 * sorted(v)[int(0.95 * (len(v) - 1))], 3)} for arm, v in lat.items() if v}
    tv = {f"{r['arm']}/{r['scenario']}": r["violations"] for r in main_run["temporal"]["rows"] if r["violations"]}
    tsum = {}
    for r in main_run["temporal"]["rows"]:
        d = tsum.setdefault(r["arm"], {"rows": 0, "required": 0, "delivered": 0, "violations": 0}); d["rows"] += 1; d["required"] += r["required"]; d["delivered"] += r["delivery"]; d["violations"] += len(r["violations"])
    rep = {"backend": a.backend, "embeddings": "deterministic lexical 1024-bucket bag of words (ranking by word overlap; NO semantic-quality claim)",
           "summaries": {k: v["summary"] for k, v in main_run.items() if isinstance(v, dict) and "summary" in v},
           "negative_control_random_embeddings": {k: {arm: {"recall": s["recall"], "violations": s["violation_list"], "stale_unmarked": s["stale_presented_unmarked"]} for arm, s in v["summary"].items()}
                                                  for k, v in ctrl.items() if isinstance(v, dict) and "summary" in v},
           "temporal_fixture": {"by_arm": tsum, "violations": tv}, "storage_and_indexing": main_run["storage"], "latency_offline_d30": latency}
    (out / "report.json").write_text(json.dumps(rep, indent=1, sort_keys=True, default=str))
    for k, v in main_run.items():
        if isinstance(v, dict) and "rows" in v: (out / f"rows_{k}.json").write_text(json.dumps(v["rows"], indent=1, default=str))
    for k, s in rep["summaries"].items():
        print("==", k)
        for arm, x in s.items(): print(f"  {arm:7s} recall={x['recall']} prec={x['precision']} cur={x['current_state_accuracy']} hist={x['historical_accuracy']} viol={x['violations']} stale_unm={x['stale_presented_unmarked']} negT={x['negative_transfer_lines']} dup={x['duplicate_lines']} over={x['over_budget']} tok={x['tokens_total']}")
    print("random control:", json.dumps({k: {a: v[a]["recall"] for a in v} for k, v in rep["negative_control_random_embeddings"].items()}))
    print("temporal:", json.dumps(rep["temporal_fixture"]), "\nlatency:", json.dumps(latency), "\nstorage:", json.dumps(rep["storage_and_indexing"]))


if __name__ == "__main__":
    main()
