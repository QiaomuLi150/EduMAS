#!/usr/bin/env python
"""M17-A: run the third-party (ATG M16-C + Codex M16-A) memory counterexamples through every memory arm (deterministic lexical embeddings; no semantic claim).
  m42_thirdparty.py [--arms m3,m4,m41,m42] [--out FILE]"""
import argparse, asyncio, json, os, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT / "src")); sys.path.insert(0, str(ROOT / "scripts")); sys.path.insert(0, str(ROOT / "tests"))
for k in ("EDUMAS_M4", "EDUMAS_M41", "EDUMAS_M42", "EDUMAS_M43"): os.environ[k] = "1"
from edumas.auth import Principal
from edumas.memlab_thirdparty import ATG, CODEX, NOW
from edumas.memory.arms import arm_context, _render
from edumas.memory.extract import candidates_from_run


def _world():
    from m41_offline_eval import world, LexEmb
    return world("sqlite", LexEmb)


async def run_case(case, arm, W, tok):
    repo, st, raw, m3i, ep, ep41, embs = W[:7]; ep42 = W[7] if len(W) > 7 else None; ep43 = W[8] if len(W) > 8 else None
    L = f"tp_{case['id']}_{arm}"; P = Principal("tp", frozenset({L})); sid = st.r.create_session(); st.bind_session(sid, L, P)
    epi = {"m4": ep, "m41": ep41, "m42": ep42, "m43": ep43}.get(arm)
    async def ingest(tag, ago, text, fail=False):
        ts = NOW - ago; e = st.add_event(L, sid, f"{L}-{tag}", "turn", {"text": text, "attempt": ""}, ts, actor=P)
        if epi is not None:
            if fail and arm in ("m4", "m41"):
                good = epi.c.upsert
                def boom(*a, **k): raise RuntimeError("scripted external write failure")
                epi.c.upsert = boom
                try: await epi.add_turn(L, e, text, ts, actor=P)
                except RuntimeError: pass
                finally: epi.c.upsert = good
                await epi.add_turn(L, e, text, ts, actor=P)      # the idempotent retry of the same turn
            else: await epi.add_turn(L, e, text, ts, actor=P)
        for c in candidates_from_run({"text": text}, {}, "completed", e, f"{L}-{tag}", ts): st.apply(L, c, now=ts, actor=P, ordered=(arm in ("m42", "m43")))
        if arm == "m2plus": await raw.add_turn(L, e, "student", text, ts, sid)
        return e
    for tag, ago, text in case["turns"]: await ingest(tag, ago, text)
    act = case.get("action")
    if act == "fail_index_then_retry":
        if arm in ("m42", "m43"):
            await ingest("f", 150, case["fail_text"])
            await epi.index.sync(fail_once=True); await epi.index.sync()      # dispatch failure, then the durable retry
        else: await ingest("f", 150, case["fail_text"], fail=True)
    if arm in ("m42", "m43"): await epi.index.sync()
    for _ in range(3):
        if not (await m3i.sync()).get("done"): break
    if act == "delete_all_episodes_keep_vectors":
        st.r.x("UPDATE mem_episodes SET status='deleted' WHERE learner_id=?", (L,))      # ATG's action: authoritative rows deleted, vectors kept
        if st.r.q("SELECT 1 FROM schema_migrations_app WHERE version='021_m41_facts'"): st.r.x("UPDATE mem_facts SET status='deleted' WHERE learner_id=?", (L,))      # adaptation: ALL authoritative units of the turn
    vectors_left = None
    if act == "erase_learner":
        if arm in ("m42", "m43"):
            from edumas.memory.lifecycle import MemoryLifecycle
            lc = MemoryLifecycle(st, episodic=epi); lc.delete_learner(L, actor=P); await lc.complete_index_erasure(L, mem_index=m3i)
            vectors_left = epi.index.count_learner(L)
        else:
            st.delete_learner(L, actor=P)
            if epi is not None:
                from qdrant_client.models import Filter, FieldCondition, MatchValue
                vectors_left = epi.c.count(epi.col, count_filter=Filter(must=[FieldCondition(key="learner_id", match=MatchValue(value=L))]), exact=True).count
    try:
        out = await arm_context(arm, st, m3i, raw if arm == "m2plus" else None, tok, L, sid, dict(case["query"]), [], f"{L}-q", P, budget_tokens=600, roles=("teaching", "diagnostic"), episodic=epi)
        text = _render(out["blocks"]) if arm in ("m3", "m4", "m41", "m42", "m43") else "\n\n".join(b for b in out["blocks"].values() if b)
    except Exception as e:      # an erased learner's session is no longer owned
        text = f"<refused: {type(e).__name__}>"
    ok = bool(case["check"](text)) and (not case.get("check_vectors_zero") or vectors_left in (0, None) and (vectors_left == 0 or epi is None))
    return {"case": case["id"], "arm": arm, "pass": ok, "vectors_left": vectors_left, "text": text[-1200:]}


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--arms", default="m3,m4,m41"); ap.add_argument("--out"); a = ap.parse_args()
    from m41_offline_eval import Tok
    arms = a.arms.split(","); rows = []
    for case in ATG + CODEX:
        for arm in arms:
            W = _world()
            if "m42" in arms or "m43" in arms:
                from edumas.memory.temporal42 import TemporalEpisodic42
                from edumas.memory.temporal43 import TemporalEpisodic43
                W = (*W, TemporalEpisodic42(W[1], W[6]["m41"], client=W[2].c, collection="ep42"), TemporalEpisodic43(W[1], W[6]["m41"], client=W[2].c, collection="ep43"))
            rows.append(asyncio.run(run_case(case, arm, W, Tok())))
    summ = {arm: {"atg": f"{sum(r['pass'] for r in rows if r['arm'] == arm and r['case'][0] == 'C')}/{len(ATG)}",
                  "codex": f"{sum(r['pass'] for r in rows if r['arm'] == arm and r['case'][0] == 'X')}/{len(CODEX)}",
                  "failed": [r["case"] for r in rows if r["arm"] == arm and not r["pass"]]} for arm in arms}
    print(json.dumps(summ, indent=1))
    if a.out: Path(a.out).parent.mkdir(parents=True, exist_ok=True); Path(a.out).write_text(json.dumps({"summary": summ, "rows": rows}, indent=1, default=str))


if __name__ == "__main__":
    main()
