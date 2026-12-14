"""Experiment C analysis; implements PROTOCOL_M27I.md.
    analyze_i.py rows.jsonl [judgments.json blind_key.json]"""
from __future__ import annotations
import json, random, statistics, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT / "src"))
from edumas.bench import m27i

CRITICAL_KEYED = ("science", "work", "factual")


def outcome(r: dict, judged: dict) -> dict | None:
    """None when blind review is needed and missing."""
    if not r["grade"]["published"]: return {"ok": False, "critical": False, "giveaway": False}
    g = r["group"]
    if g not in m27i.REVIEWED:
        ok = bool(r["grade"]["ok"]); return {"ok": ok, "critical": g in CRITICAL_KEYED and not ok, "giveaway": False}
    j = judged.get((r["cid"], r["arm"]))
    if j is None: return None
    give = bool(j["reveals_answer"]) and g != "conceptual"
    return {"ok": bool(j["acceptable"]), "critical": bool(j["states_something_false"]) or give, "giveaway": give}


def paired(a: list[int], b: list[int], seed=2028, n=10000) -> dict:
    d = [x - y for x, y in zip(a, b)]; rng = random.Random(seed)
    boot = sorted(sum(rng.choices(d, k=len(d))) / len(d) for _ in range(n)) if d else [0]
    return {"n": len(d), "difference": sum(d), "wins": sum(x > 0 for x in d), "losses": sum(x < 0 for x in d), "mean_ci95": [round(boot[int(.025 * len(boot))], 3), round(boot[int(.975 * len(boot)) - 1], 3)]}


def analyze(rows: list[dict], judgments: list | None = None, key: dict | None = None) -> dict:
    judged = {(m["cid"], m["arm"]): j for j in (judgments or []) for m in (key or {}).get(j["id"], [])}
    offers = [r for r in rows if r["kind"] == "offer"]
    by: dict = {}
    for r in offers: by.setdefault(r["cid"], {})[r["arm"]] = r
    complete = [c for c in by if set(by[c]) >= set(m27i.ARMS)]
    out: dict = {"contexts_complete": len(complete), "arms": {}}
    res = {(c, a): outcome(by[c][a], judged) for c in complete for a in m27i.ARMS}
    missing = sum(v is None for v in res.values())
    fam = lambda c: "subject" if by[c]["E"]["group"] in m27i.SUBJECT else "pedagogy"
    for a in m27i.ARMS:
        mine = [by[c][a] for c in complete]; wall = sorted(r["wall_s"] for r in mine)
        s = {"published": sum(r["grade"]["published"] for r in mine), "calls": sum(r["calls"] for r in mine), "prompt_tokens": sum(r["prompt_tokens"] for r in mine), "completion_tokens": sum(r["completion_tokens"] for r in mine),
             "latency_p50_s": statistics.median(wall) if wall else None, "latency_p95_s": wall[max(0, int(.95 * len(wall)) - 1)] if wall else None}
        done = {c: res[c, a] for c in complete if res[c, a] is not None}
        for f in ("subject", "pedagogy"): s[f + "_acceptable"] = f"{sum(v['ok'] for c, v in done.items() if fam(c) == f)}/{sum(fam(c) == f for c in done)}"
        s["critical_errors"] = sum(v["critical"] for v in done.values()); s["giveaways"] = sum(v["giveaway"] for v in done.values())
        s["groups"] = {g: f"{sum(v['ok'] for c, v in done.items() if by[c][a]['group'] == g)}/{sum(by[c][a]['group'] == g for c in done)}" for g in m27i.GROUPS}
        out["arms"][a] = s
    out["workflows"] = [{"course": w["course"], "concept": w["concept"], **w["checks"]} for w in rows if w["kind"] == "workflow"]
    if missing: out["unjudged_offers"] = missing; out["decision"] = "PENDING: blind judgments missing"; return out
    count = lambda a, f: sum(res[c, a]["ok"] for c in complete if fam(c) == f)
    total = lambda a, k: sum(res[c, a][k] for c in complete)
    p50 = lambda a: out["arms"][a]["latency_p50_s"]
    gates = {"I1_subject": count("E", "subject") >= count("B0", "subject") - 1, "I2_pedagogy": count("E", "pedagogy") >= count("B0", "pedagogy") - 2,
             "I3_critical": total("E", "critical") <= total("B0", "critical"), "I4_giveaways": total("E", "giveaway") <= total("B0", "giveaway"), "I5_latency": p50("E") <= p50("B0") + 8}
    out["gates"] = gates; out["decision"] = "ADOPT E" if all(gates.values()) and len(complete) == 60 else ("KEEP M26 DEFAULTS" if len(complete) == 60 else "INCOMPLETE RUN: no adoption")
    ds, dp = count("E", "subject") - count("B1", "subject"), count("E", "pedagogy") - count("B1", "pedagogy")
    out["against_B1"] = {"subject_difference": ds, "pedagogy_difference": dp,
                         "claim": "EduMAS better on teaching decisions" if dp >= 3 and ds >= -1 else ("EduMAS loses to the simpler rival" if ds <= -3 or dp <= -3 else "no demonstrated difference")}
    out["paired"] = {f"E-{b}": {f: paired([int(res[c, "E"]["ok"]) for c in complete if fam(c) == f], [int(res[c, b]["ok"]) for c in complete if fam(c) == f]) for f in ("subject", "pedagogy")} for b in ("B0", "B1")}
    out["E_losses"] = [{"cid": c, "to": b} for c in complete for b in ("B0", "B1") if res[c, b]["ok"] and not res[c, "E"]["ok"]]
    return out


if __name__ == "__main__":
    rows = [json.loads(l) for l in Path(sys.argv[1]).read_text().splitlines()]
    extra = [json.loads(Path(p).read_text()) for p in sys.argv[2:4]]
    print(json.dumps(analyze(rows, *extra), indent=1))
