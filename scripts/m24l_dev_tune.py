"""M24-L DEV-only tuning of B2 (query formulation x k_pool) by information availability (pref + independent-evidence recovery via read_raw) on DEV histories with the real encoder.
B1 has no free parameter (shared context budget 1500); B3 batch fixed a priori at 10 (<=10 summarizer calls per 100-turn history). Writes data/edupersonal/m24l_frozen_params.json. Test cohort is never touched."""
import asyncio, json, sys, hashlib, itertools, os
sys.path.insert(0, "src")
from edumas.config import Config
from edumas.inference import LLM, Ledger
from edumas.bench import live_arms as A, m24l as M
from edumas.bench.longhorizon import read_raw
from pathlib import Path
cfg = Config.load(); llm = LLM(cfg, Ledger(Path("/tmp/m24l_tune_ledger.json"), 10 ** 5, 10 ** 8)); calls = [0, 0]
async def embed(t): calls[0] += 1; calls[1] += sum(len(x) // 2 + 8 for x in t); return await llm.embed(t, purpose="m24l_dev_tune")
async def main():
    H = M.cohort("dev"); res = {}
    for qm, kp in itertools.product(("concept_ids", "concept"), (20, 40, 80)):
        s = 0
        for h in H:
            blk = await A.b2_block(h["turns"], M.BUDGET, M.b2_query(h, qm), embed, k_pool=kp); r = read_raw(blk, h["truth"]["target"])
            s += int(r["pref"] == h["truth"]["pref"]) + int(r["n_ind"] == h["truth"]["n_ind"] and r["n_ind_ok"] == h["truth"]["n_ind_ok"])
        res[f"{qm}|{kp}"] = s / (2 * len(H))
    best = max(res, key=lambda k: (res[k], -int(k.split("|")[1]))); qm, kp = best.split("|")
    b1 = sum(int(read_raw(A.b1_block(h["turns"], M.BUDGET), h["truth"]["target"])["pref"] == h["truth"]["pref"]) + int(read_raw(A.b1_block(h["turns"], M.BUDGET), h["truth"]["target"])["n_ind"] == h["truth"]["n_ind"]) for h in H) / (2 * len(H))
    out = {"version": "m24l-params-v1", "status": "FROZEN (dev-tuned)", "context_budget_tokens": M.BUDGET, "b2_query": qm, "b2_k_pool": int(kp), "b3_batch": 10, "dev_histories": len(H), "dev_availability_b2_grid": res, "dev_availability_b1": b1,
           "tuning_encoder_requests": calls[0], "tuning_encoder_tokens_est": calls[1], "note": "tuning encoder use is reported separately from the M24-L execution meter"}
    json.dump(out, open("data/edupersonal/m24l_frozen_params.json", "w"), indent=1); print(json.dumps(out, indent=1))
asyncio.run(main())
