#!/usr/bin/env python
"""M17-A Phase 6: SQL statements and latency per context construction vs per-learner history length (10/100/1000 turns), m2plus/m3/m4/m41/m42.
In-process Qdrant + deterministic lexical embeddings; SQLite or dedicated PostgreSQL. Relative numbers only.  m42_profile.py --out DIR [--backend sqlite|postgres] [--n 30]"""
import argparse, asyncio, cProfile, io, json, os, pstats, statistics, sys, time, uuid
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT / "src")); sys.path.insert(0, str(ROOT / "scripts"))
for k in ("EDUMAS_M4", "EDUMAS_M41", "EDUMAS_M42", "EDUMAS_M43"): os.environ[k] = "1"
from m42_offline_eval import world, LexEmb, Tok      # installs the SQL counter on Repo.x
from edumas.auth import Principal
from edumas.memory.arms import arm_context
from edumas.memory.extract import candidates_from_run
from edumas.memlab import distractor

ARMS = ("m2plus", "m3", "m4", "m41", "m42", "m43")
FACTS = ["My chemistry exam is on Friday the 12th.", "I prefer short answers.", "My lab partner is Bob for physics.", "Update: my chemistry exam moved to Monday the 15th."]


async def run(backend, H, n, schema=None, profile=False):
    repo, st, raw, m3i, ep, ep41, embs, ep42, ep43 = world(backend, LexEmb, schema); tok = Tok(); out = {}
    try:
        for arm in ARMS:
            L = f"pf_{arm}_{H}"; P = Principal("pf", frozenset({L})); sid = st.r.create_session(); st.bind_session(sid, L, P)
            epi = {"m4": ep, "m41": ep41, "m42": ep42, "m43": ep43}.get(arm)
            texts = [distractor(j) for j in range(H)] + FACTS; w0 = repo._sqln if hasattr(repo, "_sqln") else 0; t0 = time.perf_counter()
            for i, t in enumerate(texts):
                ts = 1_780_000_000 + i * 3600; e = st.add_event(L, sid, f"{L}-{i}", "turn", {"text": t, "attempt": ""}, ts, actor=P)
                if epi is not None: await epi.add_turn(L, e, t, ts, actor=P)
                for c in candidates_from_run({"text": t}, {}, "completed", e, f"{L}-{i}", ts): st.apply(L, c, now=ts, actor=P, ordered=(arm in ("m42", "m43")))
                if arm == "m2plus": await raw.add_turn(L, e, "student", t, ts, sid)
            if arm in ("m42", "m43"): await epi.index.sync(max_batch=10**6)
            for _ in range(5):
                if not (await m3i.sync(max_batch=500)).get("done"): break
            write_sql = repo._sqln - w0; write_s = time.perf_counter() - t0
            lat, sql = [], []
            pr = cProfile.Profile() if (profile and arm == "m42") else None
            for q in range(n):
                n0 = repo._sqln; a = time.perf_counter()
                if pr: pr.enable()
                await arm_context(arm, st, m3i, raw if arm == "m2plus" else None, tok, L, sid, {"text": "When is my chemistry exam and who is my lab partner?"}, [], f"q{q}", P, budget_tokens=600, episodic=epi)
                if pr: pr.disable()
                lat.append(time.perf_counter() - a); sql.append(repo._sqln - n0)
            lat.sort()
            out[arm] = {"turns": H, "p50_ms": round(1000 * statistics.median(lat), 3), "p95_ms": round(1000 * lat[int(0.95 * (len(lat) - 1))], 3), "sql_per_context": statistics.mean(sql),
                        "write_sql_per_turn": round(write_sql / len(texts), 2), "write_ms_per_turn": round(1000 * write_s / len(texts), 3)}
            if pr:
                s = io.StringIO(); pstats.Stats(pr, stream=s).sort_stats("cumulative").print_stats(18); out[arm]["profile_top"] = s.getvalue()[-4000:]
        out["storage"] = {"mem_episodes": repo.q("SELECT COUNT(*) FROM mem_episodes")[0][0], "mem_facts": repo.q("SELECT COUNT(*) FROM mem_facts")[0][0],
                          "outbox_rows": repo.q("SELECT COUNT(*) FROM mem_index_outbox")[0][0], "inflight_rows": repo.q("SELECT COUNT(*) FROM mem_index_inflight")[0][0]}
        return out
    finally:
        if backend == "postgres":
            try: repo.conn.rollback(); repo.conn.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'); repo.conn.commit()
            except Exception: pass


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--out", required=True); ap.add_argument("--backend", default="sqlite"); ap.add_argument("--n", type=int, default=30)
    ap.add_argument("--sizes", default="10,100,1000"); ap.add_argument("--profile", action="store_true"); a = ap.parse_args()
    res = {}
    for H in map(int, a.sizes.split(",")):
        res[H] = asyncio.run(run(a.backend, H, a.n, "m42pf_" + uuid.uuid4().hex[:8] if a.backend == "postgres" else None, profile=a.profile and H == max(map(int, a.sizes.split(",")))))
        for arm in ARMS: print(H, arm, {k: v for k, v in res[H][arm].items() if k != "profile_top"})
    Path(a.out).mkdir(parents=True, exist_ok=True); (Path(a.out) / f"profile_{a.backend}.json").write_text(json.dumps(res, indent=1, default=str))
    top = res[max(res)].get("m42", {}).get("profile_top")
    if top: print(top)


main()
