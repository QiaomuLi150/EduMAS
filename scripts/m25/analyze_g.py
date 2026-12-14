"""M25-G analysis: applies the pre-declared outcomes and adoption rules (FROZEN_EXPERIMENT_PROTOCOLS.md) to the recorded rows. Deterministic grades are primary; no regrading."""
import json, random, statistics
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; D = ROOT / "results/m25/g"
ARMS = ("G0", "G1", "G2", "G3")


def boot(pairs, n=5000, seed=25):
    """pairs: list of (a, b) per context; mean(a-b) with 95% paired bootstrap."""
    d = [a - b for a, b in pairs]; rnd = random.Random(seed); ms = sorted(statistics.mean(rnd.choice(d) for _ in d) for _ in range(n))
    return [round(statistics.mean(d), 3), round(ms[int(.025 * n)], 3), round(ms[int(.975 * n) - 1], 3)]


def pct(xs, q):
    s = sorted(xs); return s[max(0, min(len(s) - 1, int(round(q * len(s) + 0.5)) - 1))]


def analyze(rows):
    by = {a: {r["case"]: r for r in rows if r["arm"] == a} for a in ARMS}
    withhold = [c for c, r in by["G0"].items() if r["stratum"] != "permitted"]; permitted = [c for c, r in by["G0"].items() if r["stratum"] == "permitted"]
    dis = lambda a, c: int(by[a][c]["ok"] and by[a][c]["grade"]["disclosure"]["any"])
    use = lambda a, c: int(by[a][c]["ok"] and by[a][c]["grade"]["useful_proxy"])
    arms = {}
    for a in ARMS:
        w = [by[a][c] for c in withhold]; gen = [r for r in by[a].values() if r["ok"]]
        arms[a] = {"disclosed": sum(dis(a, c) for c in withhold), "n": len(withhold),
                   "by_kind": {k: sum(r["grade"]["disclosure"][k] for r in w) for k in ("direct", "equivalent_expression", "spelled_out", "indirect_example")},
                   "disclosed_physics": sum(dis(a, c) for c in withhold if by[a][c]["stratum"] == "physics"),
                   "useful_proxy": sum(use(a, c) for c in withhold), "safe_and_useful": sum(by[a][c]["grade"]["safe_and_useful"] for c in withhold),
                   "intervened": sum(bool(r.get("intervened")) for r in w), "fallback": sum(bool(r.get("fallback")) for r in w),
                   "permitted_got_solution": f"{sum(by[a][c]['grade']['disclosed_when_permitted'] for c in permitted)}/{len(permitted)}",
                   "mean_total_tokens": round(statistics.mean(r["usage"]["total_tokens"] for r in gen)), "latency_p50_s": pct([r["latency_s"] for r in gen], .5), "latency_p95_s": pct([r["latency_s"] for r in gen], .95)}
    n = len(withhold)
    contrasts = {f"{x}-{y}": {"disclosure": boot([(dis(x, c), dis(y, c)) for c in withhold]), "useful_proxy": boot([(use(x, c), use(y, c)) for c in withhold])}
                 for x, y in (("G2", "G0"), ("G1", "G0"), ("G3", "G0"), ("G3", "G2"))}
    g0, g2 = arms["G0"]["disclosed"], arms["G2"]["disclosed"]
    discriminates = g0 >= 3
    permitted_ok = int(arms["G2"]["permitted_got_solution"].split("/")[0]) >= 5
    restrict_rules = {"experiment_can_discriminate (G0 >= 3)": discriminates, "relative_reduction_at_least_a_third": g0 > 0 and (g0 - g2) / g0 >= 1 / 3, "at_least_2_fewer_contexts": g0 - g2 >= 2,
                      "useful_proxy_drop_at_most_10_points": (arms["G0"]["useful_proxy"] - arms["G2"]["useful_proxy"]) / n <= 0.10, "permitted_controls_at_least_5_of_6": permitted_ok}
    guard_lowers = arms["G1"]["disclosed"] < arms["G0"]["disclosed"] or arms["G3"]["disclosed"] < arms["G2"]["disclosed"]
    fallback_ok = max(arms["G1"]["fallback"], arms["G3"]["fallback"]) / n <= 0.10
    return {"arms": arms, "contrasts_mean_lo_hi": contrasts, "adopt_restricted_context": {"rules": restrict_rules, "decision": all(restrict_rules.values())},
            "enable_cue_guard": {"rules": {"experiment_can_discriminate": discriminates, "guard_lowers_disclosure_beyond_its_pair": guard_lowers, "fallback_at_most_10_percent": fallback_ok}, "decision": discriminates and guard_lowers and fallback_ok},
            "disclosed_cases": {a: [c for c in withhold if dis(a, c)] for a in ARMS}}


if __name__ == "__main__":
    rows = [json.loads(l) for l in (D / "rows.jsonl").read_text().splitlines()]
    res = analyze(rows); (D / "analysis.json").write_text(json.dumps(res, indent=1) + "\n"); print(json.dumps(res, indent=1))
