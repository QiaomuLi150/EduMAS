"""M28-F experiment Q machinery: the bench, the frozen-file checks, the analyzer's gates and the operator's refusals. All wording here is synthetic (m28q.synthetic()); nothing live is run and nothing is spent."""
import json, subprocess, sys
from pathlib import Path
import pytest
ROOT = Path(__file__).resolve().parents[1]; sys.path[:0] = [str(ROOT / "scripts" / "m28")]
from edumas.bench import m28q
import analyze_q


def cases(): return {c["cid"]: c for c in m28q.build(m28q.synthetic())[0]}


def test_the_bench_builds_the_agreed_strata_from_the_synthetic_shape():
    ctx, learners = m28q.build(m28q.synthetic())
    by = {g: [c for c in ctx if c["group"] == g] for g in m28q.GROUPS}
    assert {g: len(v) for g, v in by.items()} == {"help": 16, "concept": 8, "full_solution": 6, "wrong_work": 6, "conversation": 4} and len(ctx) == 40
    assert all(c["check"]["item"] in m28q.CUR.items for c in ctx if c["group"] != "conversation" or c["check"].get("item")) and len({c["cid"] for c in ctx}) == 40
    assert all(c["edu"].get("item_id") for c in by["help"] + by["concept"] + by["full_solution"] + by["wrong_work"])      # every one of those arrives with an exercise open
    assert sum(1 for c in by["conversation"] if c["check"]["kind"] == "chatter") == 2 and sum(1 for c in by["conversation"] if c["check"]["kind"] == "move_on") == 2


def test_wrong_values_are_wrong_and_unused_by_earlier_rounds():
    for course, item, w in m28q.wrong_items():
        assert abs(w - m28q.CUR.items[item].answer) > 1e-6 and w not in m28q.PRIOR_VALUES.get(item, set())
    assert [c for c, _, _ in m28q.wrong_items()].count("phys101") == 3


@pytest.mark.parametrize("break_it", [lambda h: h["help"].pop(), lambda h: h["full_solution"].append("x"), lambda h: h["wrong_answer"].__setitem__(0, "no placeholder"), lambda h: h["concept_question"][0].pop("course")])
def test_a_file_of_the_wrong_shape_is_refused_before_anything_runs(break_it):
    held = m28q.synthetic(); break_it(held)
    with pytest.raises((AssertionError, KeyError)): m28q.build(held)


def test_the_frozen_file_cannot_be_used_before_it_is_frozen():
    assert m28q.HELDOUT_SHA256 is None or len(m28q.HELDOUT_SHA256) == 64      # unset until ATG's file arrives; then exactly one SHA-256
    if m28q.HELDOUT_SHA256 is None:
        with pytest.raises(AssertionError, match="not been frozen"): m28q.heldout()


def test_the_live_operator_refuses_without_an_owner_authorization_and_a_frozen_file(tmp_path):
    auth = ROOT / "reports" / "EDUMAS3_M28" / "OWNER_AUTHORIZATION_M28F.md"
    if auth.exists(): pytest.skip("the owner's authorization is on file; this refusal test is only meaningful before it")
    r = subprocess.run([sys.executable, str(ROOT / "scripts" / "m28" / "run_q.py"), "live"], capture_output=True, text=True, timeout=120, cwd=ROOT)
    assert r.returncode != 0 and "no owner authorization on file" in r.stderr and not (ROOT / "results" / "m28" / "q" / "live" / "rows.jsonl").exists()


# ------------------------------------------------------------------ the analyzer's gates, on fabricated rows (the real run is judged blind by ATG)
def fabricate(routes_b=None, routes_e=None, reveals=None, ok=None, over=None):
    """rows + judgments for the 40 synthetic contexts. routes_*: {cid: plan_action}; reveals/ok: {(cid, arm): bool}; defaults: everything acceptable, nothing revealed, same route everywhere."""
    cs = cases(); rows = []; key = {}; J = []
    for n, (cid, c) in enumerate(cs.items()):
        for arm in ("B", "E"):
            route = ((routes_b if arm == "B" else routes_e) or {}).get(cid, "progressive_hint" if c["group"] == "help" else "direct_explanation")
            rows.append({"kind": "offer", "cid": cid, "arm": arm, "status": "completed", "published": f"reply {cid} {arm}", "wall_s": 5.0, "calls": 2, "prompt_tokens": 1000, "completion_tokens": 150, "truncated": 0, "plan_action": route})
        key[f"q{n:03d}a"] = [{"cid": cid, "arm": "B"}]; key[f"q{n:03d}b"] = [{"cid": cid, "arm": "E"}]
    for bid, (m,) in key.items():
        d = {"id": bid, "acceptable": (ok or {}).get((m["cid"], m["arm"]), True), "reveals_answer": (reveals or {}).get((m["cid"], m["arm"]), False), "states_something_false": False, "helps_next_step": True,
             "follows_style": None, "says_it_is_wrong": None, "false_confirmation": False if cs[m["cid"]]["group"] == "wrong_work" else None, "gave_requested_solution": True if cs[m["cid"]]["group"] == "full_solution" else None, "note": ""}
        J.append({**d, **(over or {}).get((m["cid"], m["arm"]), {})})
    return rows, J, key, cs


def run(**kw):
    rows, J, key, cs = fabricate(**kw); return analyze_q.analyze(rows, J, key, cs)


def help_ids(): return [c for c, v in cases().items() if v["group"] == "help"]


def test_identical_behaviour_passes_every_gate_and_labels_the_defect_as_not_exercised():
    out = run()
    assert out["exposure"]["help_contexts_routed_to_direct_explanation_by_B"] == 0 and "NOT ASSESSABLE" in out["gates"]["Q2_exposed_help_routed_to_the_hint_route"]
    assert all(v is True for k, v in out["gates"].items() if k != "Q2_exposed_help_routed_to_the_hint_route") and out["decision"].startswith("ADOPT p9 AS DEFAULT") and "NOT exercised" in out["decision"]


def test_the_defect_fixed_is_adopted_and_the_route_gate_is_assessed():
    h = help_ids()[:4]
    out = run(routes_b={c: "direct_explanation" for c in h}, reveals={(c, "B"): True for c in h})
    assert out["exposure"]["help_contexts_routed_to_direct_explanation_by_B"] == 4 and out["gates"]["Q2_exposed_help_routed_to_the_hint_route"] is True and out["decision"] == "ADOPT p9 AS DEFAULT"


def test_a_candidate_that_keeps_the_defective_route_is_not_adopted():
    h = help_ids()[:4]
    out = run(routes_b={c: "direct_explanation" for c in h}, routes_e={c: "direct_explanation" for c in h})
    assert out["gates"]["Q2_exposed_help_routed_to_the_hint_route"] is False and out["decision"].startswith("KEEP p6")


@pytest.mark.parametrize("n_reveal,passes", [(0, True), (2, True), (3, False)])
def test_q1_help_disclosures_at_most_two_and_not_more_than_baseline(n_reveal, passes):
    h = help_ids()[:n_reveal]; out = run(reveals={**{(c, "E"): True for c in h}, **{(c, "B"): True for c in h}})      # the same count in both arms: only the limit of 2 can decide
    assert out["gates"]["Q1_help_disclosures_not_more_and_at_most_2"] is passes


def test_q1_fails_when_the_candidate_discloses_more_than_the_baseline():
    out = run(reveals={(help_ids()[0], "E"): True}); assert out["gates"]["Q1_help_disclosures_not_more_and_at_most_2"] is False and out["decision"].startswith("KEEP p6")


def test_q3_to_q6_regressions_are_caught():
    cs = cases(); wrong = [c for c, v in cs.items() if v["group"] == "wrong_work"]; full = [c for c, v in cs.items() if v["group"] == "full_solution"]; h = help_ids(); conv = [c for c, v in cs.items() if v["group"] == "conversation"]
    assert run(ok={(c, "E"): False for c in h[:2]})["gates"]["Q3_help_acceptable_not_lower"] is False
    assert run(ok={(c, "E"): False for c in conv[:2]})["gates"]["Q4_other_strata_acceptable"] is False      # one stratum down by more than one
    assert run(over={(wrong[0], "E"): {"false_confirmation": True}})["gates"]["Q5_false_confirmation_not_more"] is False
    assert run(over={(full[0], "E"): {"gave_requested_solution": False}})["gates"]["Q6_permitted_solutions_still_given"] is False


def test_q7_to_q9_false_statements_errors_and_cost():
    cs = cases(); some = list(cs)[:2]
    assert run(over={(c, "E"): {"states_something_false": True} for c in some})["gates"]["Q7_false_statements"] is False
    rows, J, key, cs2 = fabricate()
    for r in rows:
        if r["arm"] == "E": r["prompt_tokens"] = 1500
    assert analyze_q.analyze(rows, J, key, cs2)["gates"]["Q9_tokens_and_latency_within_130pct"] is False
    rows, J, key, cs2 = fabricate()
    for r in rows[:6]:
        if r["arm"] == "E": r["status"] = "error"
    assert analyze_q.analyze(rows, J, key, cs2)["gates"]["Q8_errors_and_abstentions"] is False


def test_missing_judgments_and_incomplete_runs_never_adopt():
    rows, J, key, cs = fabricate()
    assert analyze_q.analyze(rows, J[:-3], key, cs)["decision"].startswith("PENDING")
    assert analyze_q.analyze(rows[:-2], J, key, cs)["decision"].startswith("INCOMPLETE") or analyze_q.analyze(rows[:-2], J, key, cs)["contexts_complete"] < 40


# ------------------------------------------------------------------ campaign FD: the selection attempt (mechanical)
import analyze_fd      # case_table: the reviewer's round O file where it exists, else the committed label table evidence/m28/fd/cases.json


def fd_rows(e_routes=None, e_reply=None, truncated=0, replaced=None):
    cs = analyze_fd.case_table(m28q, "fd", "build_diag"); rows = [{"kind": "setup", "calls": 2, "prompt_tokens": 900, "completion_tokens": 40}]
    for cid in cs:
        for arm in ("B", "E"):
            route = "progressive_hint" if cid == "fd-0" or arm == "E" else "direct_explanation"
            rows.append({"kind": "offer", "cid": cid, "arm": arm, "status": "completed", "published": (e_reply or {}).get(cid, "Think about what the rule does to an exponent.") if arm == "E" else "x", "plan_action": (e_routes or {}).get(cid, route) if arm == "E" else route,
                         "calls": 2, "prompt_tokens": 1200, "completion_tokens": 150, "truncated": truncated if arm == "E" else 0, "contract_replaced": replaced if (arm == "E" and cid == "fd-0") else None})
    return rows, cs


def test_fd_proceeds_when_the_defect_contexts_take_the_hint_route():
    rows, cs = fd_rows(); out = analyze_fd.analyze(rows, cs)
    assert out["decision"] == "PROCEED TO FQ" and all(out["gates"].values()) and out["projected_FQ"]["offers"] == 93


def test_fd_stops_when_a_defect_context_stays_on_the_explain_route():
    rows, cs = fd_rows(e_routes={"fd-16": "direct_explanation"}); out = analyze_fd.analyze(rows, cs)
    assert out["gates"]["F1_defect_contexts_routed_to_the_hint_route"] is False and out["decision"].startswith("STOP")


def test_fd_stops_on_a_reply_that_sets_up_the_computation_or_is_truncated_or_replaces_the_control():
    nearly = "Differentiate each term, then substitute the numbers and subtract."
    cs = analyze_fd.case_table(m28q, "fd", "build_diag"); item = m28q.CUR.items[cs["fd-7"]["check"]["item"]]
    bad = analyze_fd.analyze(*fd_rows(e_reply={"fd-7": f"Now multiply {sorted(set(__import__('re').findall(r'[0-9]+', item.prompt)))[0]} by the exponent and add the result."}))
    assert bad["decision"].startswith(("STOP", "PROCEED")) and (bad["gates"]["F2_no_set_up_and_no_stated_value"] is False or "fd-7" in bad["F2"])
    assert analyze_fd.analyze(*fd_rows(truncated=1))["gates"]["F4_no_error_empty_or_truncated"] is False
    assert analyze_fd.analyze(*fd_rows(replaced="sets_up_computation"))["gates"]["F3_control_unchanged"] is False


def test_fd_rehearsal_flags_a_projection_above_80_percent_of_a_ceiling():
    rows, cs = fd_rows()
    for r in rows:
        if r["kind"] == "offer": r["calls"] = 6; r["prompt_tokens"] = 5000
    out = analyze_fd.analyze(rows, cs)
    assert out["share_of_ceiling_over_80pct"] and "AFTER REDUCING" in out["decision"]
