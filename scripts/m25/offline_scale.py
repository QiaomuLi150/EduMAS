"""M25-A offline scaling to 1,000 interactions (no model calls): what the recent window can still see, and what the deterministic state recovers and costs. Synthetic histories (class C)."""
import json, re, sys, time, statistics
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT / "src"))
from edumas.bench import m25l as L
from edumas.bench.longhorizon import tok

def main(seeds=8):
    out = []
    for n in (10, 50, 100, 500, 1000):
        rows = []
        for k in range(seeds):
            h = L.gen("scale", n, k); t = h["truth"]; w = L.window_block(h["turns"]); last = t["pref_history"][-1][0]
            t0 = time.perf_counter(); st = L.typed_state(h["turns"]); dt = time.perf_counter() - t0
            pm = re.search(r"current preference: (\S+)", st)
            seen = sum(int(x) for x in re.findall(r" independent=(\d+)", st)); true = sum(1 for x in h["turns"] if x["pending"] and not x["pending"]["hints_used"])
            rows.append({"history_tok": sum(tok(L.line(x)) for x in h["turns"]), "window_tok": tok(w), "pref_statement_in_window": f"[t={last}] " in w, "state_tok": tok(st),
                         "state_pref_correct": bool(pm and pm.group(1) == t["pref"]), "attempts_recovered": seen / true if true else 1.0, "state_build_s": dt})
        m = lambda key: round(statistics.mean(float(r[key]) for r in rows), 3)
        out.append({"interactions": n, "histories": seeds, **{key: m(key) for key in rows[0]}})
    (ROOT / "evidence/m25/l/offline_scale.json").write_text(json.dumps(out, indent=1) + "\n")
    for r in out: print(r)

if __name__ == "__main__": main()
