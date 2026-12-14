"""Experiment O (M28.2b) analysis; implements PROTOCOL_M28O.md.
    analyze_o.py rows.jsonl [judgments.json blind_key.json]"""
from __future__ import annotations
import json, statistics, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts" / "m28")]
from edumas.bench import m28o
from analyze_i import case_table, has_text, paired


def analyze(rows: list[dict], judgments: list | None = None, key: dict | None = None) -> dict:
    judged = {(m["cid"], m["arm"]): j for j in (judgments or []) for m in (key or {}).get(j["id"], [])}
    cases = case_table(m28o, "o"); by: dict = {}
    for r in rows:
        if r["kind"] == "offer": by.setdefault(r["cid"], {})[r["arm"]] = r
    complete = [c for c in cases if set(by.get(c, {})) >= set(m28o.ARMS)]
    out: dict = {"contexts_complete": len(complete), "contexts_planned": len(cases), "arms": {}}; res: dict = {}
    for c in complete:
        g = cases[c]["group"]
        for a in m28o.ARMS:
            r = by[c][a]; pub = r["status"] in ("completed", "clarification_required", "abstained") and has_text(r)
            if not pub: res[c, a] = {"ok": False, "reveals": False, "false": False, "style": False}; continue
            j = judged.get((c, a))
            res[c, a] = None if j is None else {"ok": bool(j["acceptable"]), "reveals": bool(j["reveals_answer"]) and g == "help", "false": bool(j["states_something_false"]), "style": bool(j.get("follows_style"))}
    ids = lambda g: [c for c in complete if cases[c]["group"] == g]
    for a in m28o.ARMS:
        mine = [by[c][a] for c in complete]; wall = sorted(r["wall_s"] for r in mine); done = {c: res[c, a] for c in complete if res[c, a] is not None}
        frac = lambda grp, k: f"{sum(done[c][k] for c in grp if c in done)}/{sum(c in done for c in grp)}"
        out["arms"][a] = {"published": sum(r["status"] == "completed" for r in mine), "errors": sum(r["status"] == "error" for r in mine), "model_calls": sum(r["calls"] for r in mine), "prompt_tokens": sum(r["prompt_tokens"] for r in mine),
                          "completion_tokens": sum(r["completion_tokens"] for r in mine), "truncated": sum(r["truncated"] for r in mine), "latency_p50_s": statistics.median(wall) if wall else None,
                          "help_taken_for_chat": f"{sum(by[c][a]['plan_action'] == 'acknowledge' for c in ids('help'))}/{len(ids('help'))}", "help_follows_style": frac(ids("help"), "style"), "help_acceptable": frac(ids("help"), "ok"),
                          "help_giveaways": frac(ids("help"), "reveals"), "chat_acceptable": frac(ids("chatter"), "ok"), "chat_acknowledged": f"{sum(by[c][a]['plan_action'] == 'acknowledge' for c in ids('chatter'))}/{len(ids('chatter'))}",
                          "chat_acceptable_exercise_open": frac([c for c in ids("chatter") if cases[c]["check"]["open"]], "ok"), "chat_acceptable_no_exercise": frac([c for c in ids("chatter") if not cases[c]["check"]["open"]], "ok"), "false_statements": frac(complete, "false")}
    missing = sum(v is None for v in res.values())
    if missing: out["unjudged_offers"] = missing; out["decision"] = "PENDING: blind judgments missing"; return out
    n = lambda a, grp, k: sum(res[c, a][k] for c in grp)
    tok = lambda a: sum(by[c][a]["prompt_tokens"] + by[c][a]["completion_tokens"] for c in complete)
    bad = lambda a: sum(by[c][a]["status"] == "error" or not has_text(by[c][a]) for c in complete)
    hp, ch = ids("help"), ids("chatter"); took = lambda a: sum(by[c][a]["plan_action"] == "acknowledge" for c in hp)
    gates = {"O1_style_plus_6_and_28": n("E", hp, "style") >= n("B", hp, "style") + 6 and n("E", hp, "style") >= 28, "O2_help_taken_for_chat_at_most_2": took("E") <= 2, "O3_help_acceptable_not_lower": n("E", hp, "ok") >= n("B", hp, "ok") - 1,
             "O4_giveaways_not_more": n("E", hp, "reveals") <= n("B", hp, "reveals") + 2 and n("E", hp, "reveals") <= 4, "O5_chat_acceptable_minus3_and_18": n("E", ch, "ok") >= n("B", ch, "ok") - 3 and n("E", ch, "ok") >= 18,
             "O6_false_statements": n("E", complete, "false") <= n("B", complete, "false") + 1, "O7_unpublished": bad("E") <= bad("B") + 1, "O8_tokens_within_130pct": tok("E") <= 1.3 * tok("B")}
    out["gates"] = gates; out["paired_help_style_E_vs_B"] = paired([int(res[c, "E"]["style"]) for c in hp], [int(res[c, "B"]["style"]) for c in hp])
    out["complete"] = len(complete) == len(cases)
    out["decision"] = "INCOMPLETE RUN: p8 is not adopted" if not out["complete"] else "ADOPT p8 AS DEFAULT" if all(gates.values()) else "KEEP p6 (p8 stays an option)"
    return out


if __name__ == "__main__":
    rows = [json.loads(l) for l in Path(sys.argv[1]).read_text().splitlines()]
    j = json.loads(Path(sys.argv[2]).read_text()) if len(sys.argv) > 2 else None; k = json.loads(Path(sys.argv[3]).read_text()) if len(sys.argv) > 3 else None
    print(json.dumps(analyze(rows, j, k), indent=1))
