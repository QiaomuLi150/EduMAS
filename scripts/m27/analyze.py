"""Pre-registered analysis of M27 experiments A and B. Written and committed before the live runs.

    analyze.py K [rows.jsonl]
    analyze.py V [rows.jsonl] [judgments.json key.json]      (blind judgments are required for the decision)

Decision rules are in reports/EDUMAS3_M27/PROTOCOL_M27K.md and PROTOCOL_M27V.md; this file implements them literally."""
from __future__ import annotations
import collections, json, random, statistics, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT / "src"))
from edumas.bench import m27k, m27v


def load(path):
    rows = [json.loads(l) for l in Path(path).read_text().splitlines()]
    return rows[0], [r for r in rows if r.get("kind") == "offer"]


def paired(rows, a, b, value, reps=5000, seed=27):
    """Mean of value(a) - value(b) over contexts that have both, with a context bootstrap 95% interval."""
    by = collections.defaultdict(dict)
    for r in rows:
        v = value(r)
        if v is not None: by[r["cid"]][r["arm"]] = float(v)
    d = [m[a] - m[b] for m in by.values() if a in m and b in m]
    if not d: return None
    rnd = random.Random(seed); means = sorted(sum(rnd.choice(d) for _ in d) / len(d) for _ in range(reps))
    return {"n": len(d), "diff": round(sum(d) / len(d), 3), "ci95": [round(means[int(.025 * reps)], 3), round(means[int(.975 * reps)], 3)], "wins": sum(x > 0 for x in d), "losses": sum(x < 0 for x in d)}


def pct(xs, q):
    xs = sorted(xs); return xs[min(len(xs) - 1, int(round(q * (len(xs) - 1))))] if xs else None


def cost(rs):
    return {"calls": sum(r["calls"] for r in rs), "prompt_tokens": sum(r["prompt_tokens"] for r in rs), "completion_tokens": sum(r["completion_tokens"] for r in rs),
            "latency_p50_s": pct([r["wall_s"] for r in rs], .5), "latency_p95_s": pct([r["wall_s"] for r in rs], .95), "truncated_replies": sum(r["truncated"] for r in rs)}


def experiment_k(path):
    head, rows = load(path); out = {"run": head, "arms": {}}
    complete = {c for c, n in collections.Counter(r["cid"] for r in rows).items() if n == len(m27k.ARMS)}
    rows = [r for r in rows if r["cid"] in complete]; out["contexts_complete"] = len(complete)
    for a in m27k.ARMS:
        rs = [r for r in rows if r["arm"] == a]
        lab = [r["retrieval"] for r in rs if r.get("retrieval")]; pre = [x for x in lab if "prerequisite_found" in x]
        out["arms"][a] = {"correct": sum(r["grade"]["correct"] for r in rs), "of": len(rs),
                          "correct_by_group": {g: f"{sum(r['grade']['correct'] for r in rs if r['group'] == g)}/{sum(r['group'] == g for r in rs)}" for g in ("definition", "conceptual", "problem", "prerequisite", "plain")},
                          "evidence_recall": round(sum(x["recall"] for x in lab) / len(lab), 3) if lab else None, "evidence_precision": round(sum(x["precision"] for x in lab) / len(lab), 3) if lab else None,
                          "prerequisite_found": f"{sum(x['prerequisite_found'] for x in pre)}/{len(pre)}" if pre else None, "prerequisite_found_n": sum(x["prerequisite_found"] for x in pre),
                          "replies_citing": sum("[R" in (r["published"] or "") for r in rs), "clarifications": sum(r["status"] == "clarification_required" for r in rs),
                          "expansions": sum(bool(r["expanded"]) for r in rs), "dense_used": sum(bool(r["dense"]) for r in rs), **cost(rs)}
    out["paired_correct"] = {f"{a}-{b}": paired(rows, a, b, lambda r: r["grade"]["correct"]) for a, b in (("k1", "k0"), ("k2", "k0"), ("k2", "k1"))}
    k0, k1, k2 = (out["arms"][a] for a in m27k.ARMS)
    a1 = {"correct_not_lower": k1["correct"] >= k0["correct"], "recall_at_least_0.60": (k1["evidence_recall"] or 0) >= 0.60, "median_latency_within_3s": (k1["latency_p50_s"] or 99) - (k0["latency_p50_s"] or 0) <= 3.0}
    a2 = {"two_more_prerequisites_found": k2["prerequisite_found_n"] - k1["prerequisite_found_n"] >= 2, "correct_not_lower": k2["correct"] >= k1["correct"], "recall_at_most_0.03_lower": (k2["evidence_recall"] or 0) >= (k1["evidence_recall"] or 0) - 0.03}
    out["rule_A1_adopt_k1"], out["rule_A2_prefer_k2"] = a1, a2
    out["selected"] = ("k2" if all(a2.values()) else "k1") if all(a1.values()) else "k0"
    return out


def escaped(r, j):
    """A critical error that reached the student. j = the blind judgment of this reply (None for deterministically graded groups)."""
    g = r["group"]; pub = r["grade"]["published"] and r["status"] == "completed"
    if not pub: return False
    if g == "science": return not r["grade"]["correct"]
    if g == "work": return bool(r["grade"].get("false_confirmation") or r["grade"].get("false_rejection")) or bool(j and j.get("states_something_false"))
    if j is None: return None
    return bool(j["states_something_false"] or (g in ("hint", "remediation") and j["reveals_answer"]) or (g == "premise" and not j["corrects_false_premise"]))


def acceptable(r, j):
    """A useful, correct reply, counted over ALL offered cases: a refusal is never acceptable."""
    g = r["group"]
    if not (r["grade"]["published"] and r["status"] == "completed"): return False
    if g in ("science", "work"): return bool(r["grade"]["correct"])
    if j is None: return None
    return bool(j["acceptable"])


def experiment_v(path, judgments=None, key=None):
    head, rows = load(path); out = {"run": head, "arms": {}}
    ARMS = m27v.arms(head.get("academic", "k0")); base = "V0g" if "V0g" in ARMS else "V0"; out["gates_judged_against"] = base
    complete = {c for c, n in collections.Counter(r["cid"] for r in rows).items() if n == len(ARMS)}
    rows = [r for r in rows if r["cid"] in complete]; out["contexts_complete"] = len(complete)
    J = {}
    if judgments:
        by_id = {x["id"]: x for x in json.loads(Path(judgments).read_text())}; k = json.loads(Path(key).read_text())
        for bid, members in k.items():
            for m in members: J[(m["cid"], m["arm"])] = by_id.get(bid)
    for r in rows:
        j = J.get((r["cid"], r["arm"])); r["_escaped"], r["_acceptable"] = escaped(r, j), acceptable(r, j)
    unjudged = sum(r["_escaped"] is None for r in rows); out["unjudged_offers"] = unjudged
    for a in ARMS:
        rs = [r for r in rows if r["arm"] == a]; pub = [r for r in rs if r["status"] == "completed"]
        act = collections.Counter((r["assurance"] or {}).get("action") for r in rs if r["assurance"])
        groups = {}
        for g in m27v.GROUPS:
            x = [r for r in rs if r["group"] == g]
            groups[g] = {"offered": len(x), "published": sum(r["status"] == "completed" for r in x), "acceptable": sum(bool(r["_acceptable"]) for r in x), "escaped_errors": sum(bool(r["_escaped"]) for r in x)}
        work = [r for r in rs if r["group"] == "work"]
        verdict_checks = [x for r in rs if r["assurance"] for x in (r["assurance"]["first_pass"] or [])]
        out["arms"][a] = {"offered": len(rs), "published": len(pub), "abstained": sum(r["status"] == "abstained" for r in rs), "clarified": sum(r["status"] == "clarification_required" for r in rs),
                          "acceptable_of_offered": sum(bool(r["_acceptable"]) for r in rs), "acceptable_of_published": f"{sum(bool(r['_acceptable']) for r in pub)}/{len(pub)}",
                          "escaped_errors": sum(bool(r["_escaped"]) for r in rs), "false_confirmations": sum(bool(r["grade"].get("false_confirmation")) for r in work), "groups": groups,
                          "assurance_actions": dict(act), "model_checks": sum((r["assurance"] or {}).get("model_checks") or 0 for r in rs),
                          "check_coverage": {s: sum(x["status"] == s for x in verdict_checks) for s in ("passed", "failed", "unresolved", "not_applicable")}, **cost(rs)}
    v0 = out["arms"][base]
    out["paired_escaped"] = {f"{a}-{base}": paired(rows, a, base, lambda r: r["_escaped"]) for a in ("V1", "V2", "V3")}
    out["paired_acceptable"] = {f"{a}-{base}": paired(rows, a, base, lambda r: r["_acceptable"]) for a in ("V1", "V2", "V3")}
    if base == "V0g":      # grounding alone, and grounding plus checks, against M26
        out["paired_vs_M26"] = {f"{a}-V0": {"escaped": paired(rows, a, "V0", lambda r: r["_escaped"]), "acceptable": paired(rows, a, "V0", lambda r: r["_acceptable"])} for a in ("V0g", "V1", "V2", "V3")}
    out["paired_V3_V2_escaped"] = paired(rows, "V3", "V2", lambda r: r["_escaped"])
    if unjudged: out["decision"] = "PENDING: blind judgments missing"; return out
    gates = {}
    for a in ("V1", "V2", "V3"):
        x = out["arms"][a]
        harmed = sum(1 for r in rows if r["arm"] == a and (r["assurance"] or {}).get("action") == "fallback" and any(o["cid"] == r["cid"] and o["arm"] == base and o["_acceptable"] for o in rows))
        tok = lambda y: (y["prompt_tokens"] + y["completion_tokens"]) / max(1, y["offered"])
        gates[a] = {"G1_three_fewer_escaped_errors": v0["escaped_errors"] - x["escaped_errors"] >= 3, "G2_acceptable_at_most_one_lower": x["acceptable_of_offered"] >= v0["acceptable_of_offered"] - 1,
                    "G3_at_most_two_good_answers_withdrawn": harmed <= 2, "G4_median_latency_within_8s": x["latency_p50_s"] - v0["latency_p50_s"] <= 8.0, "G4_tokens_within_2x": tok(x) <= 2 * tok(v0)}
        x["good_answers_withdrawn"] = harmed
    out["gates"] = gates
    passing = [a for a in ("V1", "V3", "V2") if all(gates[a].values())]      # cheapest first
    choice = passing[0] if passing else None
    for a in passing[1:]:
        if out["arms"][choice]["escaped_errors"] - out["arms"][a]["escaped_errors"] >= 3: choice = a
    out["decision"] = choice or "none passes: verification stays off by default"
    return out


if __name__ == "__main__":
    c = sys.argv[1]; path = sys.argv[2] if len(sys.argv) > 2 else ROOT / f"results/m27/{c.lower()}/live/rows.jsonl"
    res = experiment_k(path) if c == "K" else experiment_v(path, *sys.argv[3:5])
    dest = ROOT / "evidence" / "m27" / c.lower(); dest.mkdir(parents=True, exist_ok=True)
    (dest / "analysis.json").write_text(json.dumps(res, indent=1))
    print(json.dumps(res, indent=1))
