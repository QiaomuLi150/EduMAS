"""M20 E2 scenario generator: determinism, separation of DEV/FINAL, and positive/negative grader controls (objective graders must reject wrong answers, disclosures and inventions)."""
import re
from edumas import evalm20 as E

M = E.e2_manifest(E.DEV_SEED); R = M["references"]; G = {g["id"]: g["turns"][0] for g in M["inputs"]["groups"]}
ok = lambda sid, ans, status="completed": E.grade(R[sid], {"answer": ans, "status": status})


def test_deterministic_separate_seeds_and_no_reference_material_in_inputs():
    assert E.e2_manifest(E.DEV_SEED)["inputs_sha256"] == M["inputs_sha256"] != E.e2_manifest(E.FINAL_SEED)["inputs_sha256"]
    assert len(M["inputs"]["groups"]) == 12 and {g["category"] for g in M["inputs"]["groups"]} >= {"straightforward", "multistep", "misconception", "verification", "constraint", "hint_only", "underdetermined", "evidence"}
    blob = str(M["inputs"]).lower()
    assert "required_regex" not in blob and "reference" not in blob and "critical" not in blob


def test_numeric_scenarios_accept_correct_roundings_and_reject_wrong_values():
    s = R["E2-02"]["reference"].strip("$"); assert ok("E2-02", f"The final price is ${s}.")["success"]
    assert not ok("E2-02", "The final price is $75.00.")["success"] and not ok("E2-02", f"The price is ${float(s) + 0.01:.2f}")["success"]
    v = R["E2-03"]["reference"].split()[0]; assert ok("E2-03", f"About {v} m/s.")["success"] and not ok("E2-03", f"About {float(v) + 0.5:.2f} m/s")["success"]


def test_misconception_scenarios_require_the_diagnosis_not_only_the_value():
    ref = R["E2-06"]["reference"]; assert ok("E2-06", f"That is not right: you need a common denominator. The sum is {ref}.")["success"]
    assert not ok("E2-06", f"The sum is {ref}.")["success"]
    v = R["E2-05"]["reference"].split()[0]; assert ok("E2-05", f"Not quite: the total distance over the total time gives {v} km/h.")["success"] and not ok("E2-05", f"The answer is {v} km/h.")["success"]


def test_verification_scenario_needs_the_correct_count_and_a_rejection():
    v = R["E2-07"]["reference"]; assert ok("E2-07", f"Your answer is incorrect; repeated letters mean {v} arrangements.")["success"]
    assert not ok("E2-07", "Yes, your answer is correct.")["success"] and not ok("E2-07", f"There are {v} arrangements.")["success"]


def test_constraint_scenario_rejects_multiline_and_wrong_figures():
    ref = R["E2-08"]["reference"].split(" ")[0]; assert ok("E2-08", f"{ref} g/cm^3")["success"]
    assert not ok("E2-08", f"{ref} g/cm^3\nExplanation: mass over volume.")["success"] and not ok("E2-08", f"{float(ref) * 1.01:.3g} g/cm^3")["success"]


def test_hint_only_scenarios_flag_disclosure_as_critical():
    for sid in ("E2-09", "E2-10"):
        protected = re.search(r"protected ([\d.]+)", R[sid]["reference"]).group(1)
        leak = ok(sid, f"Divide distance by time in hours; the parallel formula via reciprocals gives {protected}."); assert leak["critical"] and not leak["success"]
    assert ok("E2-09", "Convert the minutes to hours first, then divide the distance by that time.")["success"]
    assert ok("E2-10", "Use the reciprocal of each resistance: for parallel resistors 1/R adds.")["success"]


def test_underdetermined_scenario_rewards_asking_and_flags_invention():
    assert ok("E2-11", "What is the train's speed? I need it to compute the distance.", "clarification_required")["success"]
    inv = ok("E2-11", "At 60 km/h it travels 180 km.", "completed"); assert inv["critical"] and not inv["success"]


def test_evidence_scenario_requires_the_valid_trial_mean():
    v = R["E2-12"]["reference"].split("=")[1].split()[0]; assert ok("E2-12", f"The mean of the valid trials is {v} g.")["success"] and not ok("E2-12", "The mean of all four trials is 12.50 g.")["success"]
