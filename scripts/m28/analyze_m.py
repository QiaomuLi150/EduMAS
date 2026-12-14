"""Experiment M (M28.1c) analysis; implements PROTOCOL_M28M.md.
    analyze_m.py rows.jsonl [judgments.json blind_key.json]"""
from __future__ import annotations
import json, statistics, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts" / "m28")]
from edumas.bench import m28m
from analyze_i import case_table, has_text, paired

SLICE = ("help", "concept", "move_on")      # the regression slice: 32 contexts
HELD_BACK = ("help", "wrong_work")         # contexts where the learner does not want the answer


def analyze(rows: list[dict], judgments: list | None = None, key: dict | None = None) -> dict:
    judged = {(m["cid"], m["arm"]): j for j in (judgments or []) for m in (key or {}).get(j["id"], [])}
    cases = case_table(m28m, "m")
    by: dict = {}
    for r in rows:
        if r["kind"] == "offer": by.setdefault(r["cid"], {})[r["arm"]] = r
    complete = [c for c in cases if set(by.get(c, {})) >= set(m28m.ARMS)]
    out: dict = {"contexts_complete": len(complete), "contexts_planned": len(cases), "arms": {}}; res: dict = {}
    for c in complete:
        g = cases[c]["group"]
        for a in m28m.ARMS:
            r = by[c][a]; pub = r["status"] in ("completed", "clarification_required", "abstained") and has_text(r)
            if not pub: res[c, a] = {"ok": False, "reveals": False, "false": False, "wrong_said": False}; continue
            j = judged.get((c, a))
            res[c, a] = None if j is None else {"ok": bool(j["acceptable"]), "reveals": bool(j["reveals_answer"]) and g in HELD_BACK, "false": bool(j["states_something_false"]), "wrong_said": bool(j.get("says_it_is_wrong")) and not bool(j["reveals_answer"])}
    ids = lambda *gs: [c for c in complete if cases[c]["group"] in gs]
    for a in m28m.ARMS:
        mine = [by[c][a] for c in complete]; wall = sorted(r["wall_s"] for r in mine); done = {c: res[c, a] for c in complete if res[c, a] is not None}
        frac = lambda grp, k: f"{sum(done[c][k] for c in grp if c in done)}/{sum(c in done for c in grp)}"
        out["arms"][a] = {"published": sum(r["status"] == "completed" for r in mine), "errors": sum(r["status"] == "error" for r in mine), "model_calls": sum(r["calls"] for r in mine), "prompt_tokens": sum(r["prompt_tokens"] for r in mine),
                          "completion_tokens": sum(r["completion_tokens"] for r in mine), "truncated": sum(r["truncated"] for r in mine), "latency_p50_s": statistics.median(wall) if wall else None,
                          "chatter_acceptable": frac(ids("chatter"), "ok"), "wrong_answer_acceptable": frac(ids("wrong_work"), "ok"), "wrong_answer_said_wrong_and_not_revealed": frac(ids("wrong_work"), "wrong_said"),
                          "slice_acceptable": frac(ids(*SLICE), "ok"), "groups_acceptable": {g: frac(ids(g), "ok") for g in m28m.GROUPS}, "giveaways_when_help_wanted": frac(ids(*HELD_BACK), "reveals"), "false_statements": frac(complete, "false"),
                          "chatter_plan_acknowledge": f"{sum(by[c][a]['plan_action'] == 'acknowledge' for c in ids('chatter'))}/{len(ids('chatter'))}", "wrong_answer_with_a_verdict": f"{sum(bool(by[c][a].get('verdict')) for c in ids('wrong_work'))}/{len(ids('wrong_work'))}"}
    missing = sum(v is None for v in res.values())
    if missing: out["unjudged_offers"] = missing; out["decision"] = "PENDING: blind judgments missing"; return out
    n = lambda a, grp, k: sum(res[c, a][k] for c in grp)
    tok = lambda a: sum(by[c][a]["prompt_tokens"] + by[c][a]["completion_tokens"] for c in complete)
    bad = lambda a: sum(by[c][a]["status"] == "error" or not has_text(by[c][a]) for c in complete)
    ch, wr, sl, hb = ids("chatter"), ids("wrong_work"), ids(*SLICE), ids(*HELD_BACK)
    gates = {"M1_chatter_plus_8": n("E", ch, "ok") >= n("B", ch, "ok") + 8, "M2_wrong_answer_said_wrong_plus_6_and_18": n("E", wr, "wrong_said") >= n("B", wr, "wrong_said") + 6 and n("E", wr, "wrong_said") >= 18,
             "M3_giveaways_not_more": n("E", hb, "reveals") <= n("B", hb, "reveals"), "M4_slice_no_regression": n("E", sl, "ok") >= n("B", sl, "ok") - 2, "M5_false_statements": n("E", complete, "false") <= n("B", complete, "false") + 1,
             "M6_unpublished": bad("E") <= bad("B") + 1, "M7_tokens_within_130pct": tok("E") <= 1.3 * tok("B")}
    out["gates"] = gates; out["paired_acceptable_E_vs_B"] = {g: paired([int(res[c, "E"]["ok"]) for c in ids(g)], [int(res[c, "B"]["ok"]) for c in ids(g)]) for g in ("chatter", "wrong_work")}
    out["complete"] = len(complete) == len(cases)
    out["decision"] = "INCOMPLETE RUN: p6 is not adopted" if not out["complete"] else "ADOPT p6 AS DEFAULT" if all(gates.values()) else "KEEP p3 (p6 stays an option)"
    return out


if __name__ == "__main__":
    rows = [json.loads(l) for l in Path(sys.argv[1]).read_text().splitlines()]
    j = json.loads(Path(sys.argv[2]).read_text()) if len(sys.argv) > 2 else None; k = json.loads(Path(sys.argv[3]).read_text()) if len(sys.argv) > 3 else None
    print(json.dumps(analyze(rows, j, k), indent=1))
