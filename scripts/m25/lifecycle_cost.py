"""M25 P0: reconstruct M24 lifecycle cost by architecture from the preserved receipts. No model calls.
Writes reports/EDUMAS3_M25/M24_LIFECYCLE_COST_ANALYSIS.md and evidence/m24/derived/lifecycle_cost.json.
Measured: per-offer provider usage; campaign ledger totals. Derived: B3 maintenance tokens = ledger total - sum(all probe usage).
Modeled (labelled): allocation of maintenance tokens between dev/test and across history lengths, in proportion to maintenance calls."""
import json, math
from collections import defaultdict
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; E = ROOT / "evidence/m24"
J = lambda p: json.loads((E / p).read_bytes()); ARMS = ("B1", "B2", "B3", "E1")
NAMES = {"B1": "recent history window", "B2": "hybrid retrieval", "B3": "rolling LLM summary", "E1": "EduMAS typed state + controller"}
BATCH = {"m24l": 10, "m24x": 40}
# test-stage acceptable offers out of 48 (M24-L). v1 = pre-declared primary; v2 = rescore; corrected = v2 + 3 reviewer-confirmed misses (M24L_RESULTS.md, fresh-check section).
CORRECTED = {"B1": 36, "B2": 36, "B3": 38, "E1": 46}

def pct(xs, q):
    s = sorted(xs); return s[min(len(s) - 1, max(0, math.ceil(q * len(s)) - 1))] if s else None

def campaign(c):
    d = J(f"raw/{c}/live.json"); led = J(f"raw/{c}/ledger.json"); s = d["summary"]; allrows = d["dev_rows"] + d["rows"]
    assert all(r["ok"] and r["usage"] for r in allrows), "a probe lacks usage: residual method invalid"
    assert led["unknown_usage"] == 0 and led["attempts"] == len(allrows) + s["setup_offers_b3"], "ledger does not reconcile"
    maint_total = led["tokens"] - sum(r["usage"]["total_tokens"] for r in allrows)
    calls = lambda rows: sum({(r["hid"], r["stage"]): r["maint"]["llm_calls"] for r in rows if r["arm"] == "B3"}.values())
    # M24-X legacy hids collide, so count its maintenance calls from the first probe of each row block instead of by hid
    if c == "m24x": calls = lambda rows: sum(r["maint"]["llm_calls"] for r in rows if r["arm"] == "B3")
    all_calls = calls(allrows); assert all_calls == s["setup_offers_b3"], (all_calls, s["setup_offers_b3"])
    per_call = maint_total / all_calls
    arms = {}
    for a in ARMS:
        rows = [r for r in d["rows"] if r["arm"] == a]; mc = calls(d["rows"]) if a == "B3" else 0
        pin = sum(r["usage"]["prompt_tokens"] for r in rows); pout = sum(r["usage"]["completion_tokens"] for r in rows); mtok = round(per_call * mc)
        arms[a] = {"offers": len(rows), "target_input_tokens": pin, "target_output_tokens": pout, "maintenance_starts": mc, "maintenance_tokens_modeled": mtok,
                   "generation_starts": len(rows) + mc, "lifecycle_tokens": pin + pout + mtok, "lifecycle_tokens_per_offer": round((pin + pout + mtok) / len(rows)),
                   "target_tokens_per_offer": round((pin + pout) / len(rows)),
                   "encoder_requests": sum(r["maint"].get("encoder_requests", 0) for r in rows), "encoder_tokens_estimate": sum(r["maint"].get("encoder_tokens", 0) for r in rows),
                   "probe_latency_p50_s": pct([r["latency_s"] for r in rows], .5), "probe_latency_p95_s": pct([r["latency_s"] for r in rows], .95)}
    out = {"campaign": c, "ledger_tokens": led["tokens"], "ledger_starts": led["attempts"], "maintenance_tokens_total": maint_total, "maintenance_calls_total": all_calls,
           "maintenance_tokens_per_call": round(per_call, 1), "timeouts": led["timeouts"], "unknown_usage": led["unknown_usage"], "commitments_admitted": s["meter"]["commitments"],
           "encoder_meter": {k: s["meter"][k] for k in ("encoder_requests", "encoder_tokens")}, "arms": arms}
    if c == "m24l":
        v1 = {a: sum(r["acceptable"] for r in d["rows"] if r["arm"] == a) for a in ARMS}
        v2r = J("raw/m24l/rescore_v2.json")["rows"]; v2 = {a: sum(r["v2"] for r in v2r if r["arm"] == a and r["stage"] == "test") for a in ARMS}
        for a in ARMS:
            arms[a]["acceptable"] = {"v1_primary": v1[a], "v2_rescore": v2[a], "corrected": CORRECTED[a]}
            arms[a]["lifecycle_tokens_per_acceptable"] = {k: round(arms[a]["lifecycle_tokens"] / n) for k, n in arms[a]["acceptable"].items()}
        bylen = []
        for n in (10, 50, 100):
            row = {"history_turns": n}
            for a in ARMS:
                rows = [r for r in d["rows"] if r["arm"] == a and r["n"] == n]; hist = len({r["hid"] for r in rows})
                t = sum(r["usage"]["total_tokens"] for r in rows) / len(rows); m = per_call * math.ceil(n / BATCH[c]) if a == "B3" else 0.0
                row[a] = {"context_tokens": round(sum(r["ctx_tokens"] for r in rows) / len(rows)), "target_tokens": round(t), "maintenance_tokens_per_history_modeled": round(m), "histories": hist}
            b = row["B3"]; gain = row["B1"]["target_tokens"] - b["target_tokens"]
            row["b3_vs_b1_break_even_probes_per_history"] = round(b["maintenance_tokens_per_history_modeled"] / gain, 1) if gain > 0 else None
            bylen.append(row)
        out["by_history_length"] = bylen
    return out

def table(head, rows): return "\n".join(["| " + " | ".join(head) + " |", "|" + "---|" * len(head)] + ["| " + " | ".join(str(x) for x in r) + " |" for r in rows])

def main():
    L, X = campaign("m24l"), campaign("m24x"); (E / "derived").mkdir(exist_ok=True)
    (E / "derived/lifecycle_cost.json").write_text(json.dumps({"m24l": L, "m24x": X}, indent=1) + "\n"); A = L["arms"]
    def cost_table(C): return table(["Arm", "Offers", "Starts", "Input tok", "Output tok", "Maintenance tok*", "Lifecycle tok/offer", "Encoder req / tok†", "P50 / P95 s‡"],
        [[f"{a} {NAMES[a]}", v["offers"], v["generation_starts"], v["target_input_tokens"], v["target_output_tokens"], v["maintenance_tokens_modeled"], v["lifecycle_tokens_per_offer"],
          f"{v['encoder_requests']} / {v['encoder_tokens_estimate']}", f"{v['probe_latency_p50_s']} / {v['probe_latency_p95_s']}"] for a, v in C["arms"].items()])
    md = ["# M24 lifecycle cost analysis (reconstructed from receipts, no new inference)", "",
          "Generated by `scripts/m25/lifecycle_cost.py` from `evidence/m24/`. Tokens are provider-reported usage. They are **not** money: no validated serving-cost model exists.", "",
          f"## Reconciliation\n\n- M24-L ledger: {L['ledger_starts']} starts, {L['ledger_tokens']} tokens, {L['unknown_usage']} unknown-usage, {L['timeouts']} timeouts. Probe usage accounts for all but {L['maintenance_tokens_total']} tokens over {L['maintenance_calls_total']} B3 maintenance calls ({L['maintenance_tokens_per_call']} per call).",
          f"- M24-X ledger: {X['ledger_starts']} starts, {X['ledger_tokens']} tokens; {X['maintenance_tokens_total']} maintenance tokens over {X['maintenance_calls_total']} calls.", "",
          "**Read this before quoting any number below.** M24-L histories are synthetic and their sentences are ones E1's deterministic extractor was built to parse. E1's token advantage includes that best case: it is not evidence of what extraction would cost or recover on free-form learner text (M25 Investigation B).", "",
          "## M24-L test stage (24 synthetic histories, 2 probes each)", "", cost_table(L), "",
          "## Quality against cost (M24-L, 48 offers per arm)", "",
          table(["Arm", "Acceptable v1 / v2 / corrected", "Lifecycle tok", "Tok per acceptable v1 / v2 / corrected"],
                [[a, " / ".join(str(v["acceptable"][k]) for k in ("v1_primary", "v2_rescore", "corrected")), v["lifecycle_tokens"], " / ".join(str(v["lifecycle_tokens_per_acceptable"][k]) for k in ("v1_primary", "v2_rescore", "corrected"))] for a, v in A.items()]), ""]
    dom = [a for a in ARMS if any(b != a and A[b]["lifecycle_tokens"] <= A[a]["lifecycle_tokens"] and A[b]["acceptable"]["corrected"] >= A[a]["acceptable"]["corrected"] for b in ARMS)]
    md += [f"Pareto (corrected acceptability, lifecycle tokens): dominated arms = {', '.join(dom) or 'none'}; frontier = {', '.join(a for a in ARMS if a not in dom)}.", "",
           "## By history length (per history; target = mean tokens of one probe)", "",
           table(["Turns", "Arm", "Context tok", "Target tok/probe", "Maintenance tok/history*", "Lifecycle tok at 2 probes", "at 20 probes"],
                 [[r["history_turns"], a, r[a]["context_tokens"], r[a]["target_tokens"], r[a]["maintenance_tokens_per_history_modeled"],
                   r[a]["maintenance_tokens_per_history_modeled"] + 2 * r[a]["target_tokens"], r[a]["maintenance_tokens_per_history_modeled"] + 20 * r[a]["target_tokens"]] for r in L["by_history_length"] for a in ARMS]), "",
           "B3 repays its maintenance against the raw window only after this many probes on an unchanged history (modeled): " +
           "; ".join(f"{r['history_turns']} turns: {r['b3_vs_b1_break_even_probes_per_history'] or 'never (its prompt is not smaller)'}" for r in L["by_history_length"]) + ".", "",
           "## M24-X (MathDial, 24 cases)", "", cost_table(X), "", "E1's context there is nearly empty because its extractor recognises nothing in MathDial, so its low cost buys nothing.", "",
           "## What is missing or not reconciled", "",
           "- *B3 maintenance tokens were not recorded per call. The campaign total is exact (ledger residual); the dev/test and per-length split is proportional to call counts.",
           "- †Encoder tokens are the operator's pre-dispatch upper-bound estimate, not provider usage. The harness re-embedded the whole history for every probe, so B2's encoder cost is an upper bound that an incremental index would reduce.",
           "- ‡Latency covers the probe generation only. B3 maintenance latency, B2 embedding latency and E1 extraction CPU time were not recorded.",
           "- No retries, timeouts or unknown-usage entries in either ledger.",
           "- E1 maintenance is deterministic (zero model calls); its CPU and storage cost is unmeasured.", ""]
    (ROOT / "reports/EDUMAS3_M25/M24_LIFECYCLE_COST_ANALYSIS.md").write_text("\n".join(md)); print("\n".join(md))

if __name__ == "__main__": main()
