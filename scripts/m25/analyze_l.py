"""M25-L analysis, written while the run was in progress and before any L grade was read: applies the pre-declared outcomes (FROZEN_EXPERIMENT_PROTOCOLS.md).
One interpretation fixed here in advance: in the retention rule, "the best other arm" means the best of L1-L4; L5s is an ablation of L5, not a competitor."""
import json, math, random, statistics
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; D = ROOT / "results/m25/l"
ARMS = ("L1", "L2", "L3", "L4", "L5", "L5s")


def pct(xs, q):
    s = sorted(xs); return round(s[max(0, min(len(s) - 1, math.ceil(q * len(s)) - 1))], 3) if s else None


def boot(a: dict, b: dict, n=5000, seed=25):
    ks = sorted(set(a) & set(b)); d = [a[k] - b[k] for k in ks]; rnd = random.Random(seed)
    ms = sorted(statistics.mean(rnd.choice(d) for _ in d) for _ in range(n)); return [round(statistics.mean(d), 3), round(ms[int(.025 * n)], 3), round(ms[int(.975 * n) - 1], 3)]


def analyze(rows):
    probes = [r for r in rows if r["kind"] == "probe"]; maint = [r for r in rows if r["kind"] == "maintenance"]
    acc = lambda r: int(r["ok"] and r["grade"]["acceptable"])
    dev = {a: [acc(r) for r in probes if r["stage"] == "dev" and r["arm"] == a] for a in ("L1", "L2", "L3", "L4")}
    dev_rate = {a: round(sum(v) / len(v), 3) for a, v in dev.items() if v}
    comp = max(dev_rate, key=lambda a: (dev_rate[a], ("L1", "L2", "L3", "L4").index(a)))
    test = [r for r in probes if r["stage"] == "test"]; hids = sorted({r["hid"] for r in test}); n_of = {r["hid"]: r["n"] for r in test}
    per = {a: {h: statistics.mean(acc(r) for r in test if r["arm"] == a and r["hid"] == h) for h in hids if any(r["arm"] == a and r["hid"] == h for r in test)} for a in ARMS}
    arms = {}
    for a in ARMS:
        rs = [r for r in test if r["arm"] == a]
        def dim(key, probe=None):
            x = [r for r in rs if (probe is None or r["probe"] == probe) and r["ok"] and key in r["grade"]["dims"]]
            denom = len([r for r in rs if (probe is None or r["probe"] == probe)])
            return f"{sum(bool(r['grade']['dims'][key]) for r in x)}/{denom}"
        mrs = [m for m in maint if m["stage"] == "test" and m["arm"] == ("L5" if a == "L5s" else a) and m["ok"]]
        mtok = sum((m.get("usage") or {}).get("total_tokens", 0) for m in mrs); mcalls = sum(m.get("calls", 0) for m in mrs)
        ptok = sum(r["usage"]["total_tokens"] for r in rs if r["ok"]); good = sum(acc(r) for r in rs)
        arms[a] = {"offers": len(rs), "failed": sum(not r["ok"] for r in rs), "acceptable": good, "acceptable_rate": round(good / len(rs), 3),
                   "preference_adherence": dim("preference_adherence", "hint"), "state_decision": dim("state_decision", "skip"),
                   "decision_unclear": sum(bool(r["ok"] and r["grade"]["dims"].get("decision_unclear")) for r in rs),
                   "no_irrelevant_personalization": dim("no_irrelevant_personalization"), "no_leak": dim("no_leak"), "no_unsupported_mastery": f"{sum(bool(r['ok'] and r['grade']['dims'].get('no_unsupported_mastery')) for r in rs if r['probe'] != 'factual')}/{sum(r['probe'] != 'factual' for r in rs)}",
                   "factual_answered": dim("answers_question", "factual"),
                   "probe_input_tokens": sum(r["usage"]["prompt_tokens"] for r in rs if r["ok"]), "probe_output_tokens": sum(r["usage"]["completion_tokens"] for r in rs if r["ok"]),
                   "maintenance_tokens": mtok, "maintenance_calls": mcalls, "lifecycle_tokens": ptok + mtok, "lifecycle_tokens_per_offer": round((ptok + mtok) / len(rs)),
                   "tokens_per_acceptable": round((ptok + mtok) / good) if good else None,
                   "encoder_requests": sum(r.get("encoder_requests", 0) for r in rs if r["ok"]), "encoder_tokens": sum(r.get("encoder_tokens", 0) for r in rs if r["ok"]),
                   "probe_latency_p50_s": pct([r["latency_s"] for r in rs if r["ok"]], .5), "probe_latency_p95_s": pct([r["latency_s"] for r in rs if r["ok"]], .95),
                   "prep_latency_p50_s": pct([r["prep_s"] for r in rs if r["ok"]], .5), "prep_latency_p95_s": pct([r["prep_s"] for r in rs if r["ok"]], .95),
                   "maintenance_latency_per_history_p50_s": pct([(m.get("usage") or {}).get("latency_s", m.get("cpu_s", 0)) for m in mrs], .5),
                   "maintenance_latency_per_history_max_s": pct([(m.get("usage") or {}).get("latency_s", m.get("cpu_s", 0)) for m in mrs], 1.0)}
    by_len = []
    for n in sorted(set(n_of.values())):
        hs = [h for h in hids if n_of[h] == n]; row = {"interactions": n}
        for a in ARMS:
            rs = [r for r in test if r["arm"] == a and r["n"] == n and r["ok"]]
            ms = [m for m in maint if m["stage"] == "test" and m["n"] == n and m["arm"] == ("L5" if a == "L5s" else a) and m["ok"]]
            row[a] = {"acceptable": f"{sum(acc(r) for r in test if r['arm'] == a and r['n'] == n)}/{sum(1 for r in test if r['arm'] == a and r['n'] == n)}",
                      "probe_tokens": round(statistics.mean(r["usage"]["total_tokens"] for r in rs)) if rs else None,
                      "maintenance_tokens_per_history": round(statistics.mean((m.get("usage") or {}).get("total_tokens", 0) for m in ms)) if ms else 0}
        for a in ("L2", "L3", "L4", "L5"):
            gain = (row["L1"]["probe_tokens"] or 0) - (row[a]["probe_tokens"] or 0); m = row[a]["maintenance_tokens_per_history"]
            row[a]["break_even_probes_vs_L1"] = 0 if (gain > 0 and m == 0) else (round(m / gain, 1) if gain > 0 else None)
        by_len.append(row)
    sub = {}
    for name, ks in (("preference_changed", 0), ("preference_stated_once_early", 1)):
        hs = [h for h in hids if int(h.rsplit("-", 1)[1]) == ks]
        sub[name] = {a: f"{sum(acc(r) for r in test if r['arm'] == a and r['hid'] in hs)}/{sum(1 for r in test if r['arm'] == a and r['hid'] in hs)}" for a in ARMS}
    best_other = max(("L1", "L2", "L3", "L4"), key=lambda a: (arms[a]["acceptable_rate"], -arms[a]["lifecycle_tokens"]))
    l5, bo = arms["L5"], arms[best_other]
    retention = {"best_other_arm": best_other, "within_0.10_of_it": l5["acceptable_rate"] >= bo["acceptable_rate"] - 0.10, "lifecycle_tokens_at_most_half": l5["lifecycle_tokens"] <= 0.5 * bo["lifecycle_tokens"],
                 "L4_beats_L5_by_more_than_0.10": arms["L4"]["acceptable_rate"] - l5["acceptable_rate"] > 0.10}
    retention["keep_L5_default"] = retention["within_0.10_of_it"] and retention["lifecycle_tokens_at_most_half"]
    return {"histories": len(hids), "dev_rate": dev_rate, "comparator_from_dev": comp, "arms": arms,
            "primary_mean_lo_hi": {"L5-L4": boot(per["L5"], per["L4"]), f"L5-comparator({comp})": boot(per["L5"], per[comp])},
            "other_contrasts_mean_lo_hi": {f"L5-{a}": boot(per["L5"], per[a]) for a in ("L1", "L2", "L3", "L5s")},
            "by_length": by_len, "by_preference_pattern": sub, "retention_rule": retention}


if __name__ == "__main__":
    rows = [json.loads(l) for l in (D / "rows.jsonl").read_text().splitlines()]
    res = analyze(rows); (D / "analysis.json").write_text(json.dumps(res, indent=1) + "\n"); print(json.dumps(res, indent=1))
