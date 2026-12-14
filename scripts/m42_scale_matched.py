#!/usr/bin/env python
"""M17-A: Codex's matched scale workload (codex_assurance/reports/m17b/scale_matched.py) re-run for m4 / m41 / m42 on THIS branch.
Workload, sentences, query, 3 warm-ups + 21 samples, SQLite trace counting: transcribed. Difference: for m42 the index path = add_turn + EpisodicIndex.sync
(the vector work moved from add_turn into the durable sync), so its write cost is counted in full.  m42_scale_matched.py ARM [--out FILE]"""
import asyncio, json, os, statistics, sys, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT / "src")); sys.path.insert(0, str(ROOT / "scripts"))
for k in ("EDUMAS_M4", "EDUMAS_M41", "EDUMAS_M42", "EDUMAS_M43"): os.environ[k] = "1"
import m42_offline_eval as h
from edumas.auth import Principal
from edumas.memory.arms import arm_context

stage = sys.argv[1]


def stats(ns):
    o = sorted(ns); return {"p50_ms": round(statistics.median(o) / 1e6, 4), "p95_ms": round(o[int(.95 * (len(o) - 1))] / 1e6, 4)}


async def one(foreign, owned):
    repo, store, _, m3, ep, ep41, embs, ep42, ep43 = h.world("sqlite", h.LexEmb)
    episodes = {"m4": ep, "m41": ep41, "m42": ep42, "m43": ep43}[stage]
    active = Principal("auditor", frozenset({"L", *[f"B{i}" for i in range(20)]})); sessions = {}; writes, verbs = [], []
    repo.conn.set_trace_callback(lambda sql: verbs.append(sql.split(None, 1)[0].upper()))
    async def ingest(who, suffix, timepoint):
        if who not in sessions: sessions[who] = repo.create_session(); store.bind_session(sessions[who], who, active)
        sentence = (f"I finished practice worksheet code {suffix} in the spectroscopy laboratory today." if timepoint % 2 else f"My botany exam is on Friday the {timepoint % 27 + 1}th.")
        e = store.add_event(who, sessions[who], f"seed-{suffix}", "turn", {"text": sentence}, timepoint, actor=active)
        before = len(verbs); start = time.perf_counter_ns()
        await episodes.add_turn(who, e, sentence, timepoint, actor=active)
        if stage in ("m42", "m43"): await episodes.index.sync()
        writes.append(time.perf_counter_ns() - start)
        return sum(x in ("INSERT", "UPDATE", "DELETE") for x in verbs[before:])
    per_turn = []
    for i in range(foreign): per_turn.append(await ingest(f"B{i % 20}", f"g{i}", i + 1))
    for i in range(owned): per_turn.append(await ingest("L", f"l{i}", i + 1))
    hint = "Show my botany exam schedule and recent spectroscopy practice."; sid = sessions["L"]
    getcontext = lambda: arm_context(stage, store, m3, None, h.Tok(), "L", sid, {"text": hint}, [], "sc", active, budget_tokens=600, episodic=episodes)
    getrows = {"m4": lambda: episodes.retrieve("L", hint), "m41": lambda: episodes.retrieve41("L", hint), "m42": lambda: episodes.retrieve42("L", hint), "m43": lambda: episodes.retrieve42("L", hint)}[stage]
    async def timed(fn):
        d, sql = [], []
        for _ in range(3): await fn()
        for _ in range(21):
            b = len(verbs); t = time.perf_counter_ns(); await fn(); d.append(time.perf_counter_ns() - t); sql.append(len(verbs) - b)
        return {**stats(d), "sql_p50": statistics.median(sql), "sql_max": max(sql), "n": 21}
    search = await timed(getrows); context = await timed(getcontext)
    pages = repo.q("PRAGMA page_count")[0][0] * repo.q("PRAGMA page_size")[0][0]
    tables = {t: repo.q("SELECT COUNT(*) FROM " + t)[0][0] for t in ("mem_episodes", "mem_facts", "mem_index_outbox", "mem_index_inflight") if repo.q("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (t,))}
    return {"arm": stage, "foreign_turns": foreign, "learner_turns": owned, "retrieve": search, "rendered_context": context, "index_path": stats(writes),
            "index_sql_write_mean": round(statistics.mean(per_turn), 3), "sqlite_bytes": pages, "rows": tables, "vectors": episodes.c.count(episodes.col, exact=True).count}


async def main():
    out = [await one(g, u) for g, u in ((20, 20), (200, 20), (800, 20), (20, 200), (20, 800))]
    print(json.dumps(out, indent=1))
    if "--out" in sys.argv: p = Path(sys.argv[sys.argv.index("--out") + 1]); p.parent.mkdir(parents=True, exist_ok=True); p.write_text(json.dumps(out, indent=1))

asyncio.run(main())
