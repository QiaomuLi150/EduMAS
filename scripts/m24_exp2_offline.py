"""EXP-2 offline stage: 24 histories (6 per length 10/50/100/500) x arms B1,B2,B3,E1. No LLM calls. Output: results/m24/exp2_offline.json"""
import sys, json, hashlib, statistics as st, time
sys.path.insert(0, 'src')
from edumas.bench.longhorizon import gen_history, run_arm, ARMS, tok, line
BUDGET = 1500; rows = []; t0 = time.time()
for n in (10, 50, 100, 500):
    for k in range(6):
        seed = int(hashlib.sha256(f"m24-exp2|{n}|{k}".encode()).hexdigest()[:8], 16); p = [0.3, 0.45, 0.6, 0.75, 0.5, 0.65][k]
        turns, truth = gen_history(seed, n, p); full = sum(tok(line(t)) for t in turns)
        for a in ARMS:
            t1 = time.time(); r = run_arm(a, turns, truth, BUDGET); r.update(arm=a, n=n, k=k, full_history_tokens=full, wall_ms=round((time.time() - t1) * 1000, 1)); rows.append(r)
summ = {}
for a in ARMS:
    for n in (10, 50, 100, 500):
        R = [r for r in rows if r['arm'] == a and r['n'] == n]
        summ[f"{a}@{n}"] = {"pref_ok": sum(r['pref'] for r in R) / len(R), "ind_evidence_ok": sum(r['n_ind'] for r in R) / len(R), "ctx_tokens_mean": round(st.mean(r['ctx_tokens'] for r in R)), "llm_maint_calls": round(st.mean(r['llm_maint'] for r in R)), "enc_req": round(st.mean(r['enc_req'] for r in R)), "wall_ms_mean": round(st.mean(r['wall_ms'] for r in R), 1)}
import os; os.makedirs('results/m24', exist_ok=True); json.dump({"budget_tokens": BUDGET, "rows": rows, "summary": summ}, open('results/m24/exp2_offline.json', 'w'), indent=1)
for k, v in summ.items(): print(k, v)
