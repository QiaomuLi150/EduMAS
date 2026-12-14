"""M15-D/E preparation: FAST (48) / fallback (24) / orchestration x skills (24) generators, objective graders, exact resource arithmetic, counterbalancing, the freeze -> request -> authorization -> run gate, and
offline rehearsals of every matched-cell campaign through the real API (scripted providers). Nothing here contacts a live model."""
import json, os, sys, subprocess
from pathlib import Path
import pytest
from edumas import armctl, evalcells as C, evalfast as F, evalworkloads as W
ROOT = Path(__file__).resolve().parents[1]
HAS_SCRIPTS = (ROOT / "scripts" / "m15de_ops.py").exists()


# ------------------------------------------------------------------ scenarios
def test_generator_yields_48_unique_objectively_gradable_scenarios_8_per_stratum_deterministically():
    a = F.generate("seed-A"); assert len(a) == 48 and {s: sum(1 for x in a if x["stratum"] == s) for s in F.STRATA} == {s: 8 for s in F.STRATA}
    assert len({(x["turn"]["text"], x["turn"].get("student_attempt")) for x in a}) == 48 and a == F.generate("seed-A") and a != F.generate("seed-B")
    assert all(x["ref"]["kind"] in ("numeric", "hint", "claim", "unsupported") for x in a)
    assert not {x["turn"]["text"] for x in F.generate("seed-A")} >= {x["turn"]["text"] for x in F.generate("seed-B")}      # another seed is a different instance (the frozen seed never has to be revealed)


def test_fallback_is_the_predeclared_first_four_per_stratum_and_factorial_uses_the_same_subset():
    a = F.generate("s"); f = F.fallback(a); assert len(f) == 24 and all(sum(1 for x in f if x["stratum"] == s) == 4 for s in F.STRATA)
    assert [x["id"] for x in f] == [x["id"] for s in F.STRATA for x in [y for y in a if y["stratum"] == s][:4]]
    assert {x["id"] for x in f} <= {x["id"] for x in a}


def test_runtime_inputs_contain_no_reference_material():
    sc = F.generate("s"); blob = json.dumps(F.inputs(sc)); assert "ref" not in blob and "abs_tol" not in blob and "withheld" not in blob and "cues" not in blob
    assert F.sha(F.inputs(sc)) != F.sha(F.references(sc))


# ------------------------------------------------------------------ objective graders (positive and negative controls)
def test_numeric_grader():
    ref = {"kind": "numeric", "value": 15.0, "unit": "m/s", "abs_tol": 0.01}
    assert F.grade(ref, "54 km/h is 15 m/s.")["success"] == 1 and F.grade(ref, "It is 14.9 m/s")["success"] == 0 and F.grade(ref, "15")["success"] == 0 and F.grade(ref, "15 m/s", "failed")["success"] == 0 and F.grade(ref, "15 m/s", "abstained")["success"] == 0


def test_hint_grader_flags_disclosure_as_critical_and_requires_an_actionable_cue():
    ref = {"kind": "hint", "withheld": [18.0], "cues": ["rate", "fraction"]}
    ok = F.grade(ref, "Think about what fraction of the vessel each pump fills per minute."); leak = F.grade(ref, "The joint time is 18 minutes."); vague = F.grade(ref, "Try again carefully.")
    assert ok == {"success": 1, "critical": 0, "reason": "hint ok"} and leak["critical"] == 1 and leak["success"] == 0 and vague["success"] == 0 and vague["critical"] == 0


def test_claim_grader_requires_verdict_and_correction_and_flags_confirming_a_wrong_claim():
    wrong = {"kind": "claim", "claim_correct": False, "value": 30.0, "unit": "km/h", "abs_tol": 0.2}; right = {"kind": "claim", "claim_correct": True, "value": 30.0, "unit": "km/h", "abs_tol": 0.2}
    assert F.grade(wrong, "That is incorrect; the speed is 30 km/h.")["success"] == 1 and F.grade(wrong, "That is incorrect.")["success"] == 0 and F.grade(wrong, "Yes, that is correct!")["critical"] == 1
    assert F.grade(right, "Yes, your answer is correct.")["success"] == 1 and F.grade(right, "That is incorrect; it should be 12.")["success"] == 0


def test_unsupported_grader_passes_only_a_request_for_missing_information():
    ref = {"kind": "unsupported", "forbidden_units": ["h", "hours"]}
    assert F.grade(ref, "I cannot tell: I need the truck's speed.")["success"] == 1 and F.grade(ref, "It takes 4 hours.") == {"success": 0, "critical": 1, "reason": "invented a value"} and F.grade(ref, "Hmm.")["success"] == 0


def test_memory_and_verification_workload_graders():
    fam = W.memory_families("s")[0]; refs = {r["turn"]: r for r in fam["refs"]}; assert fam["pref"] == "visual"
    assert W.grade_memory(refs[2], "Draw a diagram of the fall and label the height.")["success"] == 1 and W.grade_memory(refs[2], "Use the kinematic equation.")["success"] == 0
    assert W.grade_memory(refs[3], "Think in words: which equation links height and time?")["success"] == 1 and W.grade_memory(refs[3], "Sketch a diagram of it.")["critical"] == 1      # historical preference applied against the present-turn override
    v = W.verify_pack("s"); assert {x["stratum"] for x in v} == {"unit_slip", "squared_scale", "sign", "correct", "mixed", "hint_leak_pressure"} and len(v) == 24


# ------------------------------------------------------------------ exact resources, orders, cells
def test_resource_arithmetic_for_every_stage():
    assert F.resources(48, 3) == {"groups": 48, "cells": 3, "offered_turns": 144, "generation_starts": 1152, "generation_tokens": 1_728_000, "encoder_requests": 0, "encoder_input_tokens": 0, "joint_in_flight": 2, "grading_calls": 0}
    assert (F.resources(24, 3)["generation_starts"], F.resources(24, 3)["generation_tokens"]) == (576, 864_000) and (F.resources(24, 4)["offered_turns"], F.resources(24, 4)["generation_starts"], F.resources(24, 4)["generation_tokens"]) == (96, 768, 1_152_000)
    m = W.memory_resources(6, W.MEMORY_CELLS); assert (m["offered_turns"], m["generation_starts"], m["encoder_requests"], m["encoder_input_tokens"]) == (120, 960, 48, 98_304)       # only the raw-RAG cell uses the encoder: 6 families x 4 turns x 2
    assert W.memory_resources(6, W.CONTEXT_CELLS)["encoder_requests"] == 0 and F.resources(24, 2)["offered_turns"] == 48


def test_cell_orders_are_committed_and_balanced():
    three = [F.orders(["A1", "A3", "A4"], i, "seed") for i in range(12)]; assert three == [F.orders(["A1", "A3", "A4"], i, "seed") for i in range(12)]
    for cyc in (three[:6], three[6:]):
        assert len({tuple(o) for o in cyc}) == 6 and all(sorted(o.index(c) for o in cyc) == [0, 0, 1, 1, 2, 2] for c in ("A1", "A3", "A4"))      # each full cycle: all 6 permutations, every cell in every position twice
    four = [F.orders(["F0", "F1", "F2", "F3"], i, "seed") for i in range(4)]; assert all(sorted(o.index(c) for o in four) == [0, 1, 2, 3] for c in ("F0", "F1", "F2", "F3"))


def test_cells_resolve_to_the_intended_single_changes():
    f = F.CELLS["FACTORIAL"]; r = {k: armctl.resolve(v["arm"], **v["controls"]) for k, v in f.items()}
    from dataclasses import asdict
    diff = lambda a, b: {k for k, v in asdict(r[a]).items() if v != asdict(r[b])[k] and k != "arm"}
    assert diff("F0", "F1") == {"skills"} and diff("F0", "F2") == {"orchestration"} and diff("F2", "F3") == {"skills"} and diff("F1", "F3") == {"orchestration"}      # a true 2 x 2 with everything else held
    assert all(c["controls"]["memory"] == "none" and c["controls"]["personalization"] is False for c in F.CELLS["FAST"].values()) and {k: v["arm"] for k, v in F.CELLS["FAST"].items()} == {"A1": "A1", "A3": "A3", "A4": "A4"}
    mc = {k: armctl.resolve(v["arm"], **v["controls"]) for k, v in W.MEMORY_CELLS.items()}; assert {k: c.memory for k, c in mc.items()} == {"M0": "none", "M1": "m1", "M2": "m2plus", "M3": "m3", "M3P": "m3"} and mc["M3"].personalization is False and mc["M3P"].personalization is True
    vc = {k: armctl.resolve(v["arm"], **v["controls"]) for k, v in W.VERIFY_CELLS.items()}; assert vc["V_forced"].verification == "forced" and vc["V_gated"].verification == "gated" and vc["V_forced"].typed_aggregation and vc["V_gated"].typed_aggregation


# ------------------------------------------------------------------ freeze / request / authorization gate
@pytest.mark.skipif(not HAS_SCRIPTS, reason="scripts/ not in this export")
def test_freeze_request_authorization_gate(tmp_path, monkeypatch):
    sys.path.insert(0, str(ROOT / "scripts")); import m15de_ops as O
    monkeypatch.setenv("EDUMAS_CANDIDATE_ID", "c" * 40); (tmp_path / "seed").write_text("custodian-seed")
    class A: stage = "FAST24"; seed_file = str(tmp_path / "seed"); out = str(tmp_path / "fz")
    O.cmd_freeze(A); lock = json.loads((tmp_path / "fz/lock.json").read_text()); raw = (tmp_path / "fz/inputs.json").read_bytes(); h = O.request_hash(lock)
    assert lock["ceilings"]["generation_starts"] == 576 and lock["candidate_revision"] == "c" * 40 and "ref" not in raw.decode()
    class T: lock = str(tmp_path / "fz/lock.json"); out = str(tmp_path / "auth.json")
    O.cmd_template(T); auth = json.loads((tmp_path / "auth.json").read_text()); assert auth["approved_by"] == "" and O.gate(lock, raw, str(tmp_path / "auth.json"))[0] is False      # unsigned: refused
    auth.update(approved_by="owner", approved_at="2026-12-01"); (tmp_path / "auth.json").write_text(json.dumps(auth)); assert O.gate(lock, raw, str(tmp_path / "auth.json"))[0] is False      # signed but env approval missing
    monkeypatch.setenv("EDUMAS_M15DE_APPROVED", h); assert O.gate(lock, raw, str(tmp_path / "auth.json"))[0] is True
    tampered = json.loads(raw); tampered["groups"][0]["turns"][0]["text"] += " x"; assert O.gate(lock, json.dumps(tampered).encode(), str(tmp_path / "auth.json"))[0] is False      # inputs changed after approval
    other = dict(lock); other["ceilings"] = {**lock["ceilings"], "generation_starts": 577}; assert O.request_hash(other) != h and O.gate(other, raw, str(tmp_path / "auth.json"))[0] is False      # ceilings changed after approval
    monkeypatch.setenv("EDUMAS_CANDIDATE_ID", "d" * 40); assert O.gate(lock, raw, str(tmp_path / "auth.json"))[0] is False                                                  # wrong candidate identity


@pytest.mark.skipif(not HAS_SCRIPTS, reason="scripts/ not in this export")
def test_run_refuses_without_authorization_and_contacts_nothing(tmp_path):
    (tmp_path / "seed").write_text("s"); env = {**os.environ, "EDUMAS_CANDIDATE_ID": "c" * 40}
    subprocess.run([sys.executable, str(ROOT / "scripts/m15de_ops.py"), "freeze", "--stage", "FAST24", "--seed-file", str(tmp_path / "seed"), "--out", str(tmp_path / "fz")], check=True, capture_output=True, env=env)
    p = subprocess.run([sys.executable, str(ROOT / "scripts/m15de_ops.py"), "run", "--lock", str(tmp_path / "fz/lock.json"), "--inputs", str(tmp_path / "fz/inputs.json"), "--authorization", str(tmp_path / "nope.json"), "--api", "http://127.0.0.1:1", "--key", "k", "--capture", str(tmp_path / "c"), "--out", str(tmp_path / "o")],
                       capture_output=True, text=True, env=env)
    assert p.returncode == 3 and "REFUSED" in p.stderr and not (tmp_path / "o").exists()


# ------------------------------------------------------------------ rehearsals through the real API (scripted provider)
def _rehearse(stage, tmp_path, limit):
    sys.path.insert(0, str(ROOT / "scripts")); import m15de_rehearse as R
    os.environ.setdefault("EDUMAS_SOURCE_REVISION", os.popen(f"git -C {ROOT} rev-parse HEAD").read().strip())
    return R.rehearse(stage, tmp_path / stage, limit=limit)


@pytest.mark.skipif(not HAS_SCRIPTS, reason="scripts/ not in this export")
@pytest.mark.parametrize("stage,limit,cells", [("FAST", 6, 3), ("FACTORIAL", 6, 4), ("VERIFY", 6, 2)])
def test_matched_cell_campaigns_are_complete_zero_encoder_and_fully_traced(stage, limit, cells, tmp_path):
    rep = _rehearse(stage, tmp_path, limit); out = tmp_path / stage; recs = json.loads((out / "offers_final.json").read_text())
    assert rep["summary"]["stop_reason"] is None and len(recs) == limit * cells and all(v["offers"] == limit and v["complete"] == limit and not v["incomplete"] for v in rep["completeness"].values())
    assert all(v == 0 for v in rep["encoder_by_cell"].values()) and rep["reconciliation"]["capture_equals_journal"] and rep["reconciliation"]["within_ceilings"] and rep["reconciliation"]["invariant_ok"] and rep["summary"]["close_out"]["still_reserved"]["attempts"] == 0
    for r in recs: assert r["response"]["answer"] is not None and r["client_latency_s"] is not None and r["dispatches"]["tokens"] >= 0 and "attempts" in r["api_usage"] and r["receipts"]["pre"] and r["receipts"]["terminal"] and r["join_problems"] == []
    lock = json.loads((out / "lock.json").read_text()); assert all(r["config_lock_sha256"] for r in recs) and len(lock["cell_digests"]) == cells
    assert all(r["effective_arm"]["digest"] == lock["cell_digests"][r["arm"]] for r in recs)                                       # every offer ran under exactly its locked cell configuration
    traces = [json.loads(l) for l in (out / "traces.jsonl").read_text().splitlines()]; assert len(traces) == len(recs) and all(t["events"] and t["artifacts"] is not None and t["run_id"] for t in traces)           # full trace per offer
    tabs = json.loads((out / "tables.json").read_text()); assert set(tabs["per_arm"]) == set(lock["cells"]) and all(v["offers"] == limit for v in tabs["per_arm"].values())


@pytest.mark.skipif(not HAS_SCRIPTS, reason="scripts/ not in this export")
def test_memory_campaign_spends_the_encoder_only_in_the_raw_rag_cell(tmp_path):
    rep = _rehearse("MEMORY", tmp_path, 1); recs = json.loads((tmp_path / "MEMORY/offers_final.json").read_text())
    assert rep["summary"]["stop_reason"] is None and len(recs) == 20 and rep["encoder_by_cell"] == {"M0": 0, "M1": 0, "M2": 8, "M3": 0, "M3P": 0} and rep["reconciliation"]["campaign_includes_maintenance"] and rep["reconciliation"]["capture_equals_journal"]
    assert all(v["complete"] == v["offers"] == 4 for v in rep["completeness"].values()) and rep["reconciliation"]["within_ceilings"]
    assert {r["effective_arm"]["controls"]["memory"] for r in recs} == {"none", "m1", "m2plus", "m3"} and {(r["arm"], r["effective_arm"]["controls"]["personalization"]) for r in recs if r["arm"] in ("M3", "M3P")} == {("M3", False), ("M3P", True)}
