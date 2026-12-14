"""M25-E analysis, written before the live run: applies the pre-declared outcomes and adoption rules (FROZEN_EXPERIMENT_PROTOCOLS.md).
X0 and X0n are recomputed offline; X1 and X2 come from the live rows; X3 re-reads X1's recorded replies without the validator."""
import json, sys
from collections import Counter
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT / "src"))
from edumas.bench import m25e as E
from edumas.edu import extract_hybrid as H
D = ROOT / "results/m25/e"


def pct(xs, q):
    s = sorted(xs); return s[max(0, min(len(s) - 1, int(round(q * len(s) + 0.5)) - 1))] if s else None


def analyze(rows):
    test = E.load("test"); live = E.live_sample(test); ids = [c["id"] for c in live]; case = {c["id"]: c for c in test}
    got = {(r["case"], r["arm"]): r for r in rows}
    assert all((i, a) in got for i in ids for a in ("X1", "X2")), "incomplete run"
    preds = {"X0": {c["id"]: H.x0(c["context"], c["message"]) for c in test}, "X0n": {c["id"]: H.x0n(c["context"], c["message"]) for c in test}}
    for arm in ("X1", "X2"): preds[arm] = {i: (got[(i, arm)]["pred"] if got[(i, arm)]["ok"] else H.empty()) for i in ids}
    preds["X3"] = {i: H.unvalidated(H.parse(got[(i, "X1")].get("reply", ""))[0]) for i in ids}
    scored = {a: {i: E.score_one(p[i], case[i]["label"]) for i in p} for a, p in preds.items()}
    out = {"live_cases": len(ids), "arms": {}, "offline_full_test_set": {}}
    for a in ("X0", "X0n", "X1", "X2", "X3"):
        rs = [scored[a][i] for i in ids]; m = E.aggregate(rs)
        m["by_stratum"] = {s: E.aggregate([scored[a][i] for i in ids if case[i]["stratum"] == s]) for s in ("real_with_number", "real_no_number", "simulated", "control")}
        m["false_observations_on_controls"] = sum(scored[a][i]["fp"] for i in ids if case[i]["stratum"] == "control")
        m["intents"] = E.intent_scores([preds[a][i] for i in ids], [case[i] for i in ids])
        out["arms"][a] = m
    for a in ("X0", "X0n"):
        out["offline_full_test_set"][a] = {"all": E.aggregate(list(scored[a].values())), "by_stratum": {s: E.aggregate([scored[a][c["id"]] for c in test if c["stratum"] == s]) for s in ("real_with_number", "real_no_number", "simulated", "control")}}
    for a in ("X1", "X2"):
        rs = [got[(i, a)] for i in ids]; called = [r for r in rs if r.get("called")]
        tok = sum((r.get("usage") or {}).get("total_tokens", 0) for r in rs); tp = out["arms"][a]["tp"]
        out["arms"][a].update(model_calls=len(called), failed=sum(not r["ok"] for r in rs), total_tokens=tok, tokens_per_true_observation=round(tok / tp) if tp else None,
                              latency_p50_s=pct([r["latency_s"] for r in rs if r["ok"]], .5), latency_p95_s=pct([r["latency_s"] for r in rs if r["ok"]], .95),
                              rejections=dict(Counter(w for r in rs if r["ok"] for w in r["pred"]["rejected"])), parse_errors=sum(len(r.get("parse_errors") or []) for r in rs))
    c = lambda a, b: dict(zip(("diff", "lo", "hi"), E.paired_f1_bootstrap([scored[a][i] for i in ids], [scored[b][i] for i in ids])))
    out["contrasts_f1"] = {k: c(*k.split("-")) for k in ("X2-X0", "X1-X0", "X2-X1", "X1-X3")}
    x0, x1, x2 = (out["arms"][a] for a in ("X0", "X1", "X2"))
    def common(m, ct): return {"f1_gain_over_X0_at_least_0.20": (m["f1"] or 0) - (x0["f1"] or 0) >= 0.20, "interval_above_0": ct["lo"] > 0, "precision_at_least_0.80": (m["precision"] or 0) >= 0.80, "no_false_observation_on_controls": m["false_observations_on_controls"] == 0}
    r2 = common(x2, out["contrasts_f1"]["X2-X0"]); saving = 1 - x2["model_calls"] / x1["model_calls"] if x1["model_calls"] else 0
    r2["saves_20pct_calls_or_beats_X1_by_0.05"] = saving >= 0.20 or (x2["f1"] or 0) - (x1["f1"] or 0) >= 0.05
    r1 = common(x1, out["contrasts_f1"]["X1-X0"])
    out["call_saving_X2_vs_X1"] = round(saving, 3)
    decision = "X2" if all(r2.values()) else ("X1 candidate" if all(r1.values()) and all(v for k, v in r2.items() if not k.startswith("saves")) is True and not r2["saves_20pct_calls_or_beats_X1_by_0.05"] else "keep X0")
    out["adoption"] = {"X2_rules": r2, "X1_rules": r1, "decision": decision}
    out["errors_by_arm"] = {a: {"false_positive_ids": [i for i in ids if scored[a][i]["fp"]], "missed_ids": [i for i in ids if scored[a][i]["fn"]]} for a in ("X1", "X2")}
    return out


if __name__ == "__main__":
    rows = [json.loads(l) for l in (D / "rows.jsonl").read_text().splitlines()]
    res = analyze(rows); (D / "analysis.json").write_text(json.dumps(res, indent=1) + "\n")
    print(json.dumps({k: v for k, v in res.items() if k != "errors_by_arm"}, indent=1))
