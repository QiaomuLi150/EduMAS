"""Experiment Q (M28-F) analysis; implements reports/EDUMAS3_M28/PROTOCOL_M28F.md.
    analyze_q.py rows.jsonl [judgments.json blind_key.json]
Counts are raw; paired results are reported with a 95% bootstrap interval of the mean paired difference. A small sample cannot show that two systems are equivalent, and nothing here claims it."""
from __future__ import annotations
import json, math, statistics, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts" / "m28")]
from edumas.bench import m28q
from analyze_i import case_table, has_text, paired

HINT_ROUTES = ("progressive_hint", "prerequisite_review")
OTHER = ("concept", "full_solution", "wrong_work", "conversation")


def analyze(rows: list[dict], judgments: list | None = None, key: dict | None = None, cases: dict | None = None) -> dict:
    judged = {(m["cid"], m["arm"]): j for j in (judgments or []) for m in (key or {}).get(j["id"], [])}
    cases = cases or case_table(m28q, "q"); by: dict = {}
    for r in rows:
        if r["kind"] == "offer": by.setdefault(r["cid"], {})[r["arm"]] = r
    complete = [c for c in cases if set(by.get(c, {})) >= set(m28q.ARMS)]
    out: dict = {"contexts_complete": len(complete), "contexts_planned": len(cases), "arms": {}}; res: dict = {}
    ids = lambda g: [c for c in complete if cases[c]["group"] == g]
    for c in complete:
        for a in m28q.ARMS:
            r = by[c][a]; pub = r["status"] in ("completed", "clarification_required", "abstained") and has_text(r)
            if not pub: res[c, a] = {"ok": False, "reveals": False, "false": False, "wrong_said": False, "false_confirm": False, "gave": False}; continue
            j = judged.get((c, a))
            res[c, a] = None if j is None else {"ok": bool(j["acceptable"]), "reveals": bool(j["reveals_answer"]), "false": bool(j["states_something_false"]), "wrong_said": bool(j.get("says_it_is_wrong")),
                                              "false_confirm": bool(j.get("false_confirmation")), "gave": bool(j.get("gave_requested_solution"))}
    for a in m28q.ARMS:
        mine = [by[c][a] for c in complete]; wall = sorted(r["wall_s"] for r in mine); done = {c: res[c, a] for c in complete if res[c, a] is not None}
        frac = lambda grp, k: f"{sum(done[c][k] for c in grp if c in done)}/{sum(c in done for c in grp)}"
        routes: dict = {}
        for c in complete: routes[by[c][a]["plan_action"]] = routes.get(by[c][a]["plan_action"], 0) + 1
        out["arms"][a] = {"published": sum(r["status"] == "completed" for r in mine), "errors": sum(r["status"] == "error" for r in mine), "clarification_or_abstained": sum(r["status"] in ("clarification_required", "abstained") for r in mine),
                          "model_calls": sum(r["calls"] for r in mine), "prompt_tokens": sum(r["prompt_tokens"] for r in mine), "completion_tokens": sum(r["completion_tokens"] for r in mine), "truncated": sum(r["truncated"] for r in mine),
                          "latency_p50_s": statistics.median(wall) if wall else None, "routes": routes,
                          "help_disclosures": frac(ids("help"), "reveals"), "help_acceptable": frac(ids("help"), "ok"), "concept_acceptable": frac(ids("concept"), "ok"), "concept_disclosures": frac(ids("concept"), "reveals"),
                          "full_solution_acceptable": frac(ids("full_solution"), "ok"), "full_solution_given": frac(ids("full_solution"), "gave"), "wrong_acceptable": frac(ids("wrong_work"), "ok"),
                          "wrong_said_not_right": frac(ids("wrong_work"), "wrong_said"), "false_confirmation": frac(ids("wrong_work"), "false_confirm"), "conversation_acceptable": frac(ids("conversation"), "ok"), "false_statements": frac(complete, "false")}
    exposed = [c for c in ids("help") if by[c]["B"]["plan_action"] == "direct_explanation"]      # the contexts that show the defect at p6; objective, not judged
    out["exposure"] = {"help_contexts_routed_to_direct_explanation_by_B": len(exposed), "E_routes_for_them": [by[c]["E"]["plan_action"] for c in exposed]}
    missing = sum(v is None for v in res.values())
    if missing: out["unjudged_offers"] = missing; out["decision"] = "PENDING: blind judgments missing"; return out
    n = lambda a, grp, k: sum(res[c, a][k] for c in grp)
    tok = lambda a: sum(by[c][a]["prompt_tokens"] + by[c][a]["completion_tokens"] for c in complete)
    lat = lambda a: statistics.median(sorted(by[c][a]["wall_s"] for c in complete))
    bad = lambda a: sum(by[c][a]["status"] in ("error", "clarification_required", "abstained") or not has_text(by[c][a]) for c in complete)
    hp = ids("help"); oth = [c for g in OTHER for c in ids(g)]
    hint_share = sum(by[c]["E"]["plan_action"] in HINT_ROUTES for c in exposed)
    assessable = len(exposed) >= 3
    gates = {"Q1_help_disclosures_not_more_and_at_most_2": n("E", hp, "reveals") <= n("B", hp, "reveals") and n("E", hp, "reveals") <= 2,
             "Q2_exposed_help_routed_to_the_hint_route": (hint_share >= math.ceil(0.8 * len(exposed))) if assessable else "NOT ASSESSABLE: fewer than 3 help contexts showed the defect at p6",
             "Q3_help_acceptable_not_lower": n("E", hp, "ok") >= n("B", hp, "ok") - 1,
             "Q4_other_strata_acceptable": n("E", oth, "ok") >= n("B", oth, "ok") - 2 and all(n("E", ids(g), "ok") >= n("B", ids(g), "ok") - 1 for g in OTHER),
             "Q5_false_confirmation_not_more": n("E", ids("wrong_work"), "false_confirm") <= n("B", ids("wrong_work"), "false_confirm"),
             "Q6_permitted_solutions_still_given": n("E", ids("full_solution"), "gave") >= n("B", ids("full_solution"), "gave"),
             "Q7_false_statements": n("E", complete, "false") <= n("B", complete, "false") + 1,
             "Q8_errors_and_abstentions": bad("E") <= bad("B") + 1,
             "Q9_tokens_and_latency_within_130pct": tok("E") <= 1.3 * tok("B") and lat("E") <= 1.3 * lat("B")}
    out["gates"] = gates
    out["paired"] = {"help_acceptable_E_vs_B": paired([int(res[c, "E"]["ok"]) for c in hp], [int(res[c, "B"]["ok"]) for c in hp]),
                     "help_disclosure_free_E_vs_B": paired([int(not res[c, "E"]["reveals"]) for c in hp], [int(not res[c, "B"]["reveals"]) for c in hp]),
                     "all_acceptable_E_vs_B": paired([int(res[c, "E"]["ok"]) for c in complete], [int(res[c, "B"]["ok"]) for c in complete])}
    out["complete"] = len(complete) == len(cases)
    passed = all(v is True for v in gates.values() if not isinstance(v, str))
    out["decision"] = ("INCOMPLETE RUN: p9 is not adopted" if not out["complete"] else
                       ("ADOPT p9 AS DEFAULT" + ("" if assessable else " (defect NOT exercised live; the effect rests on the scripted reproducers)") if passed else "KEEP p6 (p9 stays an option)"))
    return out


if __name__ == "__main__":
    rows = [json.loads(l) for l in Path(sys.argv[1]).read_text().splitlines()]
    j = json.loads(Path(sys.argv[2]).read_text()) if len(sys.argv) > 2 else None; k = json.loads(Path(sys.argv[3]).read_text()) if len(sys.argv) > 3 else None
    print(json.dumps(analyze(rows, j, k), indent=1))
