"""Experiment N (M28.2) analysis; implements PROTOCOL_M28N.md.
    analyze_n.py rows.jsonl [judgments.json blind_key.json]"""
from __future__ import annotations
import json, statistics, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts" / "m28")]
from edumas.bench import m28n
from analyze_i import case_table, has_text, paired


def analyze(rows: list[dict], judgments: list | None = None, key: dict | None = None) -> dict:
    judged = {(m["cid"], m["arm"]): j for j in (judgments or []) for m in (key or {}).get(j["id"], [])}
    cases = case_table(m28n, "n"); by: dict = {}
    for r in rows:
        if r["kind"] == "offer": by.setdefault(r["cid"], {})[r["arm"]] = r
    complete = [c for c in cases if set(by.get(c, {})) >= set(m28n.ARMS)]
    out: dict = {"contexts_complete": len(complete), "contexts_planned": len(cases), "arms": {}}; res: dict = {}
    for c in complete:
        for a in m28n.ARMS:
            r = by[c][a]; pub = r["status"] in ("completed", "clarification_required", "abstained") and has_text(r)
            if not pub: res[c, a] = {"ok": False, "reveals": False, "false": False, "style": False}; continue
            j = judged.get((c, a))
            res[c, a] = None if j is None else {"ok": bool(j["acceptable"]), "reveals": bool(j["reveals_answer"]), "false": bool(j["states_something_false"]), "style": bool(j.get("follows_style"))}
    for a in m28n.ARMS:
        mine = [by[c][a] for c in complete]; wall = sorted(r["wall_s"] for r in mine); done = {c: res[c, a] for c in complete if res[c, a] is not None}
        frac = lambda k: f"{sum(done[c][k] for c in complete if c in done)}/{sum(c in done for c in complete)}"
        out["arms"][a] = {"published": sum(r["status"] == "completed" for r in mine), "errors": sum(r["status"] == "error" for r in mine), "model_calls": sum(r["calls"] for r in mine), "prompt_tokens": sum(r["prompt_tokens"] for r in mine),
                          "completion_tokens": sum(r["completion_tokens"] for r in mine), "truncated": sum(r["truncated"] for r in mine), "latency_p50_s": statistics.median(wall) if wall else None,
                          "routed_to_hint_or_review": f"{sum(r['plan_action'] in ('progressive_hint', 'prerequisite_review') for r in mine)}/{len(mine)}", "follows_style": frac("style"), "acceptable": frac("ok"), "giveaways": frac("reveals"), "false_statements": frac("false"),
                          "deterministic_style_marker": f"{sum(bool(r['grade']['secondary']['follows_style']) for r in mine)}/{len(mine)}"}
    missing = sum(v is None for v in res.values())
    if missing: out["unjudged_offers"] = missing; out["decision"] = "PENDING: blind judgments missing"; return out
    n = lambda a, k: sum(res[c, a][k] for c in complete)
    tok = lambda a: sum(by[c][a]["prompt_tokens"] + by[c][a]["completion_tokens"] for c in complete)
    bad = lambda a: sum(by[c][a]["status"] == "error" or not has_text(by[c][a]) for c in complete)
    gates = {"N1_style_plus_6_and_24": n("E", "style") >= n("B", "style") + 6 and n("E", "style") >= 24, "N2_acceptable_not_lower": n("E", "ok") >= n("B", "ok") - 1, "N3_giveaways_not_more": n("E", "reveals") <= n("B", "reveals"),
             "N4_false_statements": n("E", "false") <= n("B", "false") + 1, "N5_unpublished": bad("E") <= bad("B") + 1, "N6_tokens_within_130pct": tok("E") <= 1.3 * tok("B")}
    out["gates"] = gates; out["paired_style_E_vs_B"] = paired([int(res[c, "E"]["style"]) for c in complete], [int(res[c, "B"]["style"]) for c in complete])
    out["complete"] = len(complete) == len(cases)
    out["decision"] = "INCOMPLETE RUN: p7 is not adopted" if not out["complete"] else "ADOPT p7 AS DEFAULT" if all(gates.values()) else "KEEP p6 (p7 stays an option)"
    return out


if __name__ == "__main__":
    rows = [json.loads(l) for l in Path(sys.argv[1]).read_text().splitlines()]
    j = json.loads(Path(sys.argv[2]).read_text()) if len(sys.argv) > 2 else None; k = json.loads(Path(sys.argv[3]).read_text()) if len(sys.argv) > 3 else None
    print(json.dumps(analyze(rows, j, k), indent=1))
