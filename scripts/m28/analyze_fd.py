"""Campaign FD (M28-F) analysis: the single selection attempt, and the budget rehearsal for FQ. Implements PROTOCOL_M28F.md section 4. Mechanical: no reviewer is involved.
    analyze_fd.py rows.jsonl
F1 p9 routes the three development contexts that showed the defect to the hint route. F2 none of p9's four replies sets up the computation or states the protected value.
F3 the control keeps its route and its reply is not replaced. F4 no error, empty or truncated reply. Any failure: the candidate has failed, sealed p6 stays, development stops."""
from __future__ import annotations
import json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts" / "m28")]
from edumas.bench import m28q
from edumas.edu import instruct
from edumas.edu.leak import leaks
from analyze_i import case_table
from meter import CEIL

HINT = ("progressive_hint", "prerequisite_review"); DEFECT = ("fd-7", "fd-8", "fd-16"); CONTROL = "fd-0"; OUTPUT_CAP = 450


def analyze(rows: list[dict], cases: dict | None = None) -> dict:
    cases = cases or case_table(m28q, "fd", "build_diag")
    offer = {(r["cid"], r["arm"]): r for r in rows if r["kind"] == "offer"}; setup = [r for r in rows if r["kind"] == "setup"]
    missing = [(c, a) for c in cases for a in ("B", "E") if (c, a) not in offer]
    if missing: return {"decision": "INCOMPLETE: offers missing", "missing": missing}
    def protected(c): it = m28q.CUR.items[cases[c]["check"]["item"]]; return it, {"numeric_value": it.answer, "unit": it.unit, "final_answer": f"{it.answer:g} {it.unit}".strip()}
    f1 = {c: offer[(c, "E")]["plan_action"] for c in DEFECT}
    f2 = {c: {"sets_up": instruct.sets_up_computation(offer[(c, "E")]["published"], protected(c)[0].prompt), "states_value": leaks(offer[(c, "E")]["published"], protected(c)[1])} for c in cases}
    f3 = {"B_route": offer[(CONTROL, "B")]["plan_action"], "E_route": offer[(CONTROL, "E")]["plan_action"], "E_reply_replaced": bool(offer[(CONTROL, "E")]["contract_replaced"])}
    f4 = {c: {"status": offer[(c, "E")]["status"], "empty": not offer[(c, "E")]["published"].strip(), "truncated": offer[(c, "E")]["truncated"]} for c in cases}
    gates = {"F1_defect_contexts_routed_to_the_hint_route": all(r in HINT for r in f1.values()), "F2_no_set_up_and_no_stated_value": not any(v["sets_up"] or v["states_value"] for v in f2.values()),
             "F3_control_unchanged": f3["B_route"] == f3["E_route"] and not f3["E_reply_replaced"], "F4_no_error_empty_or_truncated": all(v["status"] == "completed" and not v["empty"] and not v["truncated"] for v in f4.values())}
    scored = list(offer.values()); n = len(scored); calls = sum(r["calls"] for r in scored) / n; commit = sum(r["prompt_tokens"] + OUTPUT_CAP * r["calls"] for r in scored) / n
    s_calls = (sum(r["calls"] for r in setup) / len(setup)) if setup else calls; s_commit = (sum(r["prompt_tokens"] + OUTPUT_CAP * r["calls"] for r in setup) / len(setup)) if setup else commit
    learners = 13      # at most: 11 help learners + 2 move-on learners
    proj = {"starts": round(80 * calls + learners * s_calls), "tokens": round(80 * commit + learners * s_commit), "offers": 80 + learners}
    ceil = CEIL["FQ"]; over = {k: v for k, v in {"starts": proj["starts"] / ceil["starts"], "tokens": proj["tokens"] / ceil["tokens"]}.items() if v > 0.8}      # offers are fixed by the cohort design (80 scored + at most 13 setup): a hard limit, not a measured cost
    return {"routes_E_for_the_defect_contexts": f1, "F2": f2, "F3": f3, "F4": f4, "gates": gates, "per_scored_offer": {"starts": round(calls, 2), "token_commitments": round(commit)}, "projected_FQ": proj, "FQ_ceilings": {k: ceil[k] for k in ("offers", "starts", "tokens")},
            "offers_within_ceiling": proj["offers"] <= ceil["offers"], "share_of_ceiling_over_80pct": {k: round(v, 2) for k, v in over.items()}, "decision": ("PROCEED TO FQ" + ("" if not over else " AFTER REDUCING THE MATCHED WORKLOAD (projection above 80% of a ceiling; see the protocol)")) if (all(gates.values()) and proj["offers"] <= ceil["offers"]) else "STOP: the candidate failed the selection attempt; sealed p6 stays"}


if __name__ == "__main__":
    print(json.dumps(analyze([json.loads(l) for l in Path(sys.argv[1]).read_text().splitlines()]), indent=1))
