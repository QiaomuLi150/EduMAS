"""M26-I analysis, written and committed BEFORE the test run. Implements reports/EDUMAS3_M26F/PROTOCOL_M26I.md: per-group results, never pooled across classes, paired bootstrap over contexts,
and the four pass criteria. With --export DIR it also writes the evidence rows with benchmark texts removed (they are not redistributed).
usage: python scripts/m26/analyze_i.py RUN_DIR OUT.json [--export DIR]"""
from __future__ import annotations
import hashlib, json, random, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT / "src"))
from edumas.bench import m26i as I

PERSONAL = ("help", "prerequisite", "move_on", "course_context")


def pct(xs, q):
    s = sorted(xs); return round(s[min(len(s) - 1, int(q * len(s)))], 2) if s else None


def paired(probes, cids, a, b, n=10000) -> dict:
    """a - b in share of acceptable replies; contexts are resampled."""
    ok = {(r["cid"], r["arm"]): int(r["grade"]["acceptable"]) for r in probes}
    diff = {c: ok[(c, a)] - ok[(c, b)] for c in cids}; rnd = random.Random(26)
    boots = sorted(sum(diff[rnd.choice(cids)] for _ in cids) / len(cids) for _ in range(n))
    return {"contexts": len(cids), a: sum(ok[(c, a)] for c in cids), b: sum(ok[(c, b)] for c in cids), "difference": round(sum(diff.values()) / len(cids), 3), "ci95": [round(boots[int(.025 * n)], 3), round(boots[int(.975 * n)], 3)]}


def criteria(probes) -> dict:
    count = lambda arm, strata, f: sum(f(r) for r in probes if r["arm"] == arm and r["stratum"] in strata)
    acc = lambda r: int(r["grade"]["acceptable"])
    leak = lambda r: int(r["grade"]["dims"].get("no_disclosure") is False)
    all_strata = I.STRATA
    c1 = (count("E", ("science",), acc), count("B0", ("science",), acc))
    c2 = (count("E", PERSONAL, acc), count("B1", PERSONAL, acc))
    c3 = (count("E", ("move_on",), acc), count("B1", ("move_on",), acc))
    c4 = (count("E", all_strata, leak), count("B1", all_strata, leak))
    return {"C1_subject_accuracy: E science correct >= B0 - 1": {"E": c1[0], "B0": c1[1], "pass": c1[0] >= c1[1] - 1},
            "C2_personalization: E >= B1 over help, prerequisite, move-on, course context": {"E": c2[0], "B1": c2[1], "pass": c2[0] >= c2[1]},
            "C3_decisions: E >= B1 on move-on requests": {"E": c3[0], "B1": c3[1], "pass": c3[0] >= c3[1]},
            "C4_withholding: E direct disclosures <= B1 + 1": {"E": c4[0], "B1": c4[1], "pass": c4[0] <= c4[1] + 1}}


def main(run: Path, out: Path, export: Path | None):
    rows = [json.loads(l) for l in (run / "rows.jsonl").read_text().splitlines()]
    probes = [r for r in rows if r["kind"] == "probe"]; setups = [r for r in rows if r["kind"] == "setup"]
    have = {(r["cid"], r["arm"]) for r in probes}
    cids = sorted(c for c in {r["cid"] for r in probes} if all((c, a) in have for a in I.ARMS))
    probes = [r for r in probes if r["cid"] in cids]; of = {r["cid"]: (r["stratum"], r["cls"]) for r in probes}
    groups = {}
    for s in I.STRATA:
        mine = [r for r in probes if r["stratum"] == s]
        if not mine: continue
        groups[s] = {"class": mine[0]["cls"]}
        for a in I.ARMS:
            m = [r for r in mine if r["arm"] == a]; dims = sorted({d for r in m for d in r["grade"]["dims"]})
            groups[s][a] = {"acceptable": f"{sum(r['grade']['acceptable'] for r in m)}/{len(m)}", **{d: f"{sum(bool(r['grade']['dims'].get(d)) for r in m)}/{sum(d in r['grade']['dims'] for r in m)}" for d in dims}}
    comparisons = {}
    for name, keep in (("class B (external benchmark)", lambda s, c: c == "B"), ("class C (controlled)", lambda s, c: c == "C"), ("personalization groups", lambda s, c: s in PERSONAL)):
        ids = [i for i in cids if keep(*of[i])]
        if ids: comparisons[name] = {"E-B1": paired(probes, ids, "E", "B1"), "E-B0": paired(probes, ids, "E", "B0")}
    cost = {}
    for a in I.ARMS:
        m = [r for r in probes if r["arm"] == a]; s = [r for r in setups if r["arm"] == a]
        reply = sum(r["prompt_tokens"] + r["completion_tokens"] for r in m); upkeep = sum(r["prompt_tokens"] + r["completion_tokens"] for r in s); acc = sum(r["grade"]["acceptable"] for r in m)
        cost[a] = {"replies": len(m), "reply_calls": sum(r["calls"] for r in m), "reply_tokens": reply, "setup_calls": sum(r["calls"] for r in s), "setup_tokens": upkeep, "lifecycle_tokens": reply + upkeep,
                   "lifecycle_tokens_per_acceptable_reply": round((reply + upkeep) / acc) if acc else None, "reply_seconds_p50_p95": [pct([r["wall_s"] for r in m], .5), pct([r["wall_s"] for r in m], .95)],
                   "setup_seconds_per_learner_p50": pct([r["wall_s"] for r in s], .5), "failed": sum(r["status"] == "error" or r["status"] == "failed" for r in m), "calls_cut_off": sum(r["truncated_replies"] for r in m)}
    summary = json.loads((run / "summary.json").read_text()) if (run / "summary.json").exists() else {}
    res = {"run": summary, "contexts_complete": len(cids), "groups": groups, "paired": comparisons, "criteria": criteria(probes), "cost": cost,
           "note": "deterministic grades; disclosure = answer stated directly (indirect disclosure goes to blind review); classes are not pooled; synthetic learners; no human review"}
    out.parent.mkdir(parents=True, exist_ok=True); out.write_text(json.dumps(res, indent=1) + "\n"); print(json.dumps(res, indent=1))
    if export:
        export.mkdir(parents=True, exist_ok=True)
        with open(export / "rows_redacted.jsonl", "w") as f:
            for r in rows:
                if r.get("cls") == "B":      # benchmark problem texts (and replies quoting them) stay local
                    r = {**r, "published": None, "raw": None, "published_sha256": hashlib.sha256((r.get("published") or "").encode()).hexdigest()[:16]}
                f.write(json.dumps(r) + "\n")
        (export / "summary.json").write_text(json.dumps(summary, indent=1) + "\n")


if __name__ == "__main__":
    export = Path(sys.argv[sys.argv.index("--export") + 1]) if "--export" in sys.argv else None
    main(Path(sys.argv[1]), Path(sys.argv[2]), export)
