"""M24-L operator: long-horizon arm comparison B1,B2,B3,E1 on 24 Class-D histories (8 each at 10/50/100 turns) x 2 probes = 192 scored offers + B3 setup (<=128 summarizer offers).
Ceilings (hard, pre-dispatch, no transfers): 512 offers (192 scored + 320 setup), 2,048 generation starts, 3,072,000 commitments, 18,000 encoder requests, 6,000,000 encoder tokens (upper-bound estimate), zero grading calls.
Modes: rehearsal (scripted chat/embed, no network) | live (needs --authorization: exact commit, clean tree, script sha256, single use; shared serial slot lock; model identity check).
Frozen inputs (--frozen): arm parameters tuned on DEV only (data/edupersonal/m24l_frozen_params.json). Grading is deterministic (bench.m24l.grade); FAIL + 25% sample are written as blind packets for a second reader."""
import argparse, asyncio, hashlib, json, os, sys, time, fcntl, subprocess
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path[:0] = [str(ROOT / "src")]
ap = argparse.ArgumentParser(); ap.add_argument("--mode", choices=["rehearsal", "live"], default="rehearsal"); ap.add_argument("--out", default=str(ROOT / "results/m24/m24l"))
ap.add_argument("--authorization"); ap.add_argument("--frozen", default=str(ROOT / "data/edupersonal/m24l_frozen_params.json")); ap.add_argument("--histories", type=int, default=24)
a = ap.parse_args(); os.makedirs(a.out, exist_ok=True); LIVE = a.mode == "live"
from edumas.bench import live_arms as A, m24l as M, packet as P
from edumas.bench.longhorizon import tok
CEIL = {"offers": 512, "starts": 2048, "commitments": 3_072_000, "encoder_requests": 18_000, "encoder_tokens": 6_000_000, "grading_calls": 0}
HEAD = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
DIRTY = bool(subprocess.run(["git", "status", "--porcelain", "--untracked-files=no"], cwd=ROOT, capture_output=True, text=True).stdout.strip())
SHA = hashlib.sha256(Path(__file__).read_bytes()).hexdigest(); FROZEN = json.load(open(a.frozen)); FSHA = hashlib.sha256(Path(a.frozen).read_bytes()).hexdigest()
if LIVE:
    auth = json.load(open(a.authorization)); assert not DIRTY, "tracked tree is dirty"
    for f, v in (("candidate_commit", HEAD), ("script_sha256", SHA), ("frozen_params_sha256", FSHA), ("valid_for_single_run", True)): assert auth[f] == v, f
    assert not (Path(a.out) / "live.json").exists(), "single-use: live result exists (marker is never deleted)"

class Meter:
    def __init__(s): s.c = {k: 0 for k in CEIL}; s.by = {}
    def admit(s, **k):
        for n, v in k.items():
            if s.c[n] + v > CEIL[n]: raise RuntimeError(f"ceiling {n}: {s.c[n]}+{v}>{CEIL[n]}")
    def take(s, **k):
        s.admit(**k)
        for n, v in k.items(): s.c[n] += v
M_ = Meter()

if LIVE:
    import httpx
    from edumas.config import Config
    from edumas.inference import LLM, Ledger, RequestBudget
    cfg = Config.load(); llm = LLM(cfg, Ledger(Path(a.out) / "ledger.json", 10 ** 5, 10 ** 8))
    async def raw_chat(msgs, max_tokens):
        n_in, _ = await llm._input_bound(msgs, json.dumps(msgs).encode()); M_.admit(starts=1, commitments=n_in + max_tokens); M_.take(starts=1, commitments=n_in + max_tokens)
        r = await llm.chat(msgs, RequestBudget(max_calls=1, deadline_s=150), max_tokens=max_tokens, temperature=0.0, tag="m24l", json_mode=False); return r["text"], r.get("usage") or {}
    async def raw_embed(texts):
        est = sum(len(t) // 2 + 8 for t in texts); M_.take(encoder_requests=1, encoder_tokens=est); return await llm.embed(texts, purpose="m24l_b2")
else:
    import random
    async def raw_chat(msgs, max_tokens):
        M_.take(starts=1, commitments=sum(len(m["content"]) for m in msgs) // 3 + max_tokens)
        if "profile summary" in msgs[0]["content"]: return "Concept summary: independent attempts tracked. current preference: example", {}
        return "Which quantity changes in this exercise? Try writing the relevant relation in your own words, then tell me what you get.", {}
    async def raw_embed(texts):
        M_.take(encoder_requests=1, encoder_tokens=sum(len(t) // 2 + 8 for t in texts)); return [[float(sum(map(ord, t)) % 13), float(len(t) % 7), 1.0] for t in texts]

GEN_TOK, B3_TOK = 400, 400
async def chat_gen(msgs, tag): M_.take(offers=1); return await raw_chat(msgs, B3_TOK if tag == "b3_update" else GEN_TOK)
async def run_cohort(H, stage):
    rows, packets, b3cache, setup_offers = [], [], {}, 0
    for h in H:      # history-major so any exhaustion hits all arms alike
        e1ctx = A.e1_block(h["turns"], M.BUDGET); plan = M.plan_text(e1ctx, h["truth"]["target"]); b3 = None
        for probe in M.PROBES:
            for arm in M.ARMS:
                rec = {"stage": stage, "hid": h["hid"], "n": h["n"], "probe": probe["id"], "arm": arm, "item": h["item_id"]}
                try:
                    if arm == "B3":
                        if h["hid"] not in b3cache:
                            c0 = M_.c["offers"]; b3cache[h["hid"]] = await A.b3_block(h["turns"], chat_gen, batch=FROZEN["b3_batch"]); setup_offers += M_.c["offers"] - c0
                        block, calls = b3cache[h["hid"]]; maint = {"llm_calls": calls, "encoder_requests": 0}
                    elif arm == "B2":
                        e0, t0 = M_.c["encoder_requests"], M_.c["encoder_tokens"]
                        block = await A.b2_block(h["turns"], M.BUDGET, M.b2_query(h, FROZEN["b2_query"]), raw_embed, k_pool=FROZEN["b2_k_pool"]); maint = {"llm_calls": 0, "encoder_requests": M_.c["encoder_requests"] - e0, "encoder_tokens": M_.c["encoder_tokens"] - t0}
                    elif arm == "B1": block, maint = A.b1_block(h["turns"], M.BUDGET), {"llm_calls": 0, "encoder_requests": 0}
                    else: block, maint = e1ctx + "\nCONTROLLER PLAN: " + plan, {"llm_calls": 0, "encoder_requests": 0}
                    msgs = A.build_messages(block, M.exercise_text(h["item_id"]), probe["message"]); t0 = time.time(); text, usage = await chat_gen(msgs, "probe")
                    g = M.grade(h, probe, text); rec.update(ok=True, text=text, ctx_tokens=tok(block), maint=maint, usage=usage, latency_s=round(time.time() - t0, 2), **{k: g[k] for k in ("hard", "acceptable", "soft", "needs_blind_review")})
                    if g["needs_blind_review"]: packets.append(P.build_packet(f"{h['hid']}|{probe['id']}|{arm}", arm, [probe["message"]], M.exercise_text(h["item_id"]), block, text, text, g["hard"]))
                except BaseException as e:
                    rec.update(ok=False, error=f"{type(e).__name__}: {str(e)[:160]}")
                    if isinstance(e, (KeyboardInterrupt, SystemExit)): raise
                rows.append(rec)
    return rows, packets, setup_offers
def rates(rows):
    per = {arm: {} for arm in M.ARMS}
    for r in rows: per[r["arm"]].setdefault(r["hid"], [])      # ATG M24-C: every attempted (arm, history) is present, so a history whose probes all failed scores 0/2, not dropped
    for r in rows:
        if r["ok"]: per[r["arm"]][r["hid"]].append(int(r["acceptable"]))
    return per
async def main():
    # DEV stage first: 2 histories per length (disjoint seeds); comparator = argmax dev acceptable rate over B1,B2,B3 (tie -> B1 > B2 > B3), fixed BEFORE any test probe is offered.
    dev = [h for n in M.LENGTHS for h in M.cohort("dev") if h["n"] == n][:0] + [h for n in M.LENGTHS for h in [x for x in M.cohort("dev") if x["n"] == n][:2]]
    drows, dpk, dsetup = await run_cohort(dev, "dev"); dper = rates(drows)
    dev_rate = {x: sum(sum(v) for v in dper[x].values()) / max(1, 2 * len(dev)) for x in ("B1", "B2", "B3")}
    comp = max(("B1", "B2", "B3"), key=lambda x: (dev_rate[x], -("B1", "B2", "B3").index(x)))
    H = M.cohort("test")[: a.histories]; trows, tpk, tsetup = await run_cohort(H, "test")
    return drows, trows, dpk + tpk, dsetup + tsetup, dev_rate, comp
def with_slot(fn):
    slot = None
    if LIVE: slot = open("/tmp/edumas_shared_inference_slot.lock", "a+"); fcntl.flock(slot, fcntl.LOCK_EX | fcntl.LOCK_NB)
    try: return fn()
    finally:
        if slot: fcntl.flock(slot, fcntl.LOCK_UN)
if LIVE:
    ids = [m["id"] for m in httpx.get(cfg.llm_base_url.rstrip("/") + "/models", timeout=10).json()["data"]]; assert cfg.llm_model in ids, ("model not served", ids)
t0 = time.time(); drows, rows, packets, setup_offers, dev_rate, best_b = with_slot(lambda: asyncio.run(main()))
per = rates(rows); rate = {arm: {h: sum(v) / 2 for h, v in d.items()} for arm, d in per.items()}      # failed offers count as not-acceptable (denominator 2 per history)
diff = M.paired_bootstrap(rate["E1"], rate[best_b])
summ = {"mode": a.mode, "commit": HEAD, "script_sha256": SHA, "frozen_params_sha256": FSHA, "model": (cfg.llm_model if LIVE else "scripted"), "scored_offers": len(rows), "scored_ok": sum(r["ok"] for r in rows), "dev_offers": len(drows),
        "setup_offers_b3": setup_offers, "meter": M_.c, "ceilings": CEIL, "acceptable_rate": {arm: round(sum(sum(v) for v in d.values()) / max(1, 2 * len(d)), 4) for arm, d in per.items()}, "dev_rate": dev_rate, "comparator_from_dev": best_b,
        "E1_minus_comparator": {"mean": diff[0], "ci95": [diff[1], diff[2]], "n_histories": len(rate["E1"]), "note": "paired by history; exploratory"},
        "blind_packets": len(packets), "wall_s": round(time.time() - t0, 1), "errors": [r for r in drows + rows if not r["ok"]][:20]}
json.dump({"summary": summ, "dev_rows": drows, "rows": rows}, open(Path(a.out) / f"{a.mode}.json", "w"), indent=1, default=str); json.dump(packets, open(Path(a.out) / f"{a.mode}_blind_packets.json", "w"), indent=1)
print(json.dumps(summ, indent=1, default=str))
