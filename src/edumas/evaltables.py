"""M15-C reproducible quality-latency-cost tables from per-offer records + grading inputs (synthetic here; independent blinded grades live). Deterministic: sorted inputs, seeded group bootstrap, no clock.
Tasks are (group, arm): a six-turn episode passes only if every mandated turn passes (grade input is already at task level). Failed, timed-out and unknown outcomes stay in the denominator as failures.
Bounds are percentile group-bootstrap approximations of the registered one-sided bounds (97.5% quality, 98.75% efficiency); they are DRY-RUN machinery, not registered inference."""
from __future__ import annotations
import csv, io, json, random, statistics
from .evalharness import ARMS, sha

DEADLINE_S = 150.0


def pct(xs, q):
    if not xs: return None
    s = sorted(xs); k = (len(s) - 1) * q; f = int(k); c = min(f + 1, len(s) - 1); return s[f] + (s[c] - s[f]) * (k - f)


def build(records: list[dict], grades: list[dict], price: dict, seed: str = "m15c", boot: int = 2000, cells: tuple = ARMS, contrasts: tuple = (("A4", "A2"), ("A4", "A3"))) -> dict:
    gr = {(g["group_id"], g["arm"]): g for g in grades}; by = {}
    for r in records: by.setdefault((r["group_id"], r["arm"]), []).append(r)
    tasks = {}
    for (gid, arm), rs in by.items():
        g = gr.get((gid, arm)); done = all(r["status"] == "done" for r in rs); ok = bool(g and g.get("task_success") and done)
        gen_tok = sum(r["dispatches"]["tokens"] for r in rs); enc = sum(r["dispatches"]["encoder"] + r["dispatches"]["maintenance_encoder"] for r in rs); maint = sum(r["dispatches"]["maintenance_encoder"] for r in rs)
        cost = gen_tok / 1000.0 * price["generation_per_1k_tokens"] + enc * price["encoder_per_request"]
        lat = [r["client_latency_s"] if (r["status"] == "done" and r["client_latency_s"] is not None) else DEADLINE_S for r in rs]
        tasks[(gid, arm)] = {"group_id": gid, "arm": arm, "stratum": rs[0].get("stratum"), "offers": len(rs), "success": int(ok), "critical": int(bool(g and g.get("critical"))), "quality": (g or {}).get("quality"), "graded": g is not None,
                             "gen_tokens": gen_tok, "encoder": enc, "maintenance_encoder": maint, "cost": cost, "latencies": lat, "raw_latencies": [r["client_latency_s"] for r in rs if r["client_latency_s"] is not None], "n_failed": sum(1 for r in rs if r["status"] != "done")}
    groups = sorted({g for g, _ in tasks}); complete = [g for g in groups if all((g, a) in tasks for a in cells)]; expected = {}
    for r in records: expected[(r["group_id"], r["arm"])] = max(expected.get((r["group_id"], r["arm"]), 0), r["turn"])
    per_arm = {}
    for a in cells:
        ts = [t for (g, x), t in tasks.items() if x == a]; lat = [x for t in ts for x in t["latencies"]]; rl = [x for t in ts for x in t["raw_latencies"]]
        succ = sum(t["success"] for t in ts); cost = sum(t["cost"] for t in ts)
        per_arm[a] = {"tasks": len(ts), "offers": sum(t["offers"] for t in ts), "success": succ, "success_rate": round(succ / len(ts), 4) if ts else None, "critical_failures": sum(t["critical"] for t in ts), "failed_offers": sum(t["n_failed"] for t in ts),
                      "ungraded_tasks": sum(1 for t in ts if not t["graded"]), "gen_tokens": sum(t["gen_tokens"] for t in ts), "encoder_requests": sum(t["encoder"] for t in ts), "maintenance_encoder": sum(t["maintenance_encoder"] for t in ts), "cost": round(cost, 4),
                      "cost_per_success": round(cost / succ, 4) if succ else None, "latency_p50_s": round(pct(rl, .5), 4) if rl else None, "latency_p95_s": round(pct(rl, .95), 4) if rl else None, "deadline_penalized_p95_s": round(pct(lat, .95), 4) if lat else None}
    strata = {}
    for (g, a), t in tasks.items(): strata.setdefault((t["stratum"], a), []).append(t["success"])
    strata_tab = {f"{s}|{a}": {"tasks": len(v), "success_rate": round(sum(v) / len(v), 4)} for (s, a), v in sorted(strata.items(), key=lambda x: (str(x[0][0]), x[0][1]))}
    rng = random.Random(sha([seed, groups]))
    def contrast(a, b):
        gs = complete
        if not gs: return {"complete_groups": 0}
        d = {g: tasks[(g, a)]["success"] - tasks[(g, b)]["success"] for g in gs}; cs = {g: (tasks[(g, a)]["cost"], tasks[(g, a)]["success"], tasks[(g, b)]["cost"], tasks[(g, b)]["success"]) for g in gs}
        lat = {g: (tasks[(g, a)]["latencies"], tasks[(g, b)]["latencies"]) for g in gs}; diffs, cratio, lratio = [], [], []
        for _ in range(boot):
            s = [gs[rng.randrange(len(gs))] for _ in gs]; diffs.append(sum(d[g] for g in s) / len(s))
            ca, sa, cb, sb = (sum(cs[g][i] for g in s) for i in range(4)); cratio.append((ca / sa) / (cb / sb) if sa and sb and cb else float("nan"))
            la = [x for g in s for x in lat[g][0]]; lb = [x for g in s for x in lat[g][1]]; pa, pb = pct(la, .95), pct(lb, .95); lratio.append(pa / pb if pb else float("nan"))
        ok = lambda xs: [x for x in xs if x == x]
        return {"complete_groups": len(gs), "success_diff": round(sum(d.values()) / len(gs), 4), "success_diff_one_sided_lower_97.5": round(pct(diffs, 0.025), 4), "cost_per_success_ratio": round(statistics.fmean(ok(cratio)), 4) if ok(cratio) else None,
                "cost_per_success_ratio_upper_98.75": round(pct(ok(cratio), 0.9875), 4) if ok(cratio) else None, "deadline_penalized_p95_ratio": round(statistics.fmean(ok(lratio)), 4) if ok(lratio) else None, "deadline_penalized_p95_ratio_upper_98.75": round(pct(ok(lratio), 0.9875), 4) if ok(lratio) else None}
    contrasts_out = {f"{a}-{b}": contrast(a, b) for a, b in contrasts if a in cells and b in cells}
    pos = {a: {} for a in ARMS}
    for r in records:
        pass
    incomplete = [g for g in groups if g not in complete]
    return {"price_assumptions": price, "seed": seed, "bootstrap_resamples": boot, "groups_total": len(groups), "groups_complete": len(complete), "groups_incomplete": incomplete, "per_arm": per_arm, "strata": strata_tab, "contrasts": contrasts_out,
            "ungraded_note": "ungraded or non-'done' tasks count as failures (inclusive denominator)", "records_sha256": sha(sorted((r["offer_key"], r["status"], r["run_id"]) for r in records)), "grades_sha256": sha(sorted((g["group_id"], g["arm"], g.get("task_success"), g.get("critical")) for g in grades))}


def order_balance(state_groups: list[dict]) -> dict:
    tab = {a: [0] * 5 for a in ARMS}
    for g in state_groups:
        for pos, a in enumerate(g["order"]): tab[a][pos] += 1
    return tab


def to_markdown(t: dict) -> str:
    L = ["# Quality–latency–cost table (dry-run machinery; inputs are synthetic unless stated)", "", f"groups total {t['groups_total']}, complete {t['groups_complete']}, incomplete {t['groups_incomplete']}", "",
         "| Arm | tasks | offers | success | rate | critical | failed offers | cost | cost/success | P50 s | P95 s | deadline-pen. P95 s | maintenance enc. |", "|---|--:|--:|--:|--:|--:|--:|--:|--:|--:|--:|--:|--:|"]
    for a, v in t["per_arm"].items(): L.append(f"| {a} | {v['tasks']} | {v['offers']} | {v['success']} | {v['success_rate']} | {v['critical_failures']} | {v['failed_offers']} | {v['cost']} | {v['cost_per_success']} | {v['latency_p50_s']} | {v['latency_p95_s']} | {v['deadline_penalized_p95_s']} | {v['maintenance_encoder']} |")
    L += ["", "| Contrast | complete groups | Δ success | one-sided lower 97.5% | cost/success ratio | upper 98.75% | deadline-pen. P95 ratio | upper 98.75% |", "|---|--:|--:|--:|--:|--:|--:|--:|"]
    for k, v in t["contrasts"].items(): L.append(f"| {k} | {v.get('complete_groups')} | {v.get('success_diff')} | {v.get('success_diff_one_sided_lower_97.5')} | {v.get('cost_per_success_ratio')} | {v.get('cost_per_success_ratio_upper_98.75')} | {v.get('deadline_penalized_p95_ratio')} | {v.get('deadline_penalized_p95_ratio_upper_98.75')} |")
    L += ["", "| Stratum | arm | tasks | success rate |", "|---|---|--:|--:|"] + [f"| {k.split('|')[0]} | {k.split('|')[1]} | {v['tasks']} | {v['success_rate']} |" for k, v in t["strata"].items()]
    return "\n".join(L) + "\n"


def to_csv(t: dict) -> str:
    b = io.StringIO(); w = csv.writer(b); keys = list(next(iter(t["per_arm"].values())).keys()); w.writerow(["arm"] + keys)
    for a, v in t["per_arm"].items(): w.writerow([a] + [v[k] for k in keys])
    return b.getvalue()
