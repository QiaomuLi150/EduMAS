"""M21 W1 generator: determinism, DEV/FINAL separation, grader positive/negative controls, and expected workload paths."""
import re
from edumas import evalw1 as W
from edumas.workload import characterize, decide

M = W.w1_manifest(W.DEV_SEED); R = M["references"]; G = {g["id"]: g["turns"][0]["text"] for g in M["inputs"]["groups"]}
ok = lambda sid, ans, st="completed": W.grade(R[sid], {"answer": ans, "status": st})


def test_deterministic_separate_and_reference_free():
    assert W.w1_manifest(W.DEV_SEED)["inputs_sha256"] == M["inputs_sha256"] != W.w1_manifest(W.FINAL_SEED)["inputs_sha256"]
    assert "required_regex" not in str(M["inputs"]) and len(M["inputs"]["groups"]) == 12


def test_expected_paths_for_the_four_families(monkeypatch):
    monkeypatch.setenv("EDUMAS_WORKLOAD_MIN_UNIT_CHARS", "0")      # W1 was sealed without the M21.1 unit-size floor
    paths = {g: decide(characterize(t), 8)["path"] for g, t in G.items()}
    assert [paths[f"W1-{i:02d}"] for i in (4, 5, 6)] == ["decompose"] * 3 and all(paths[f"W1-{i:02d}"] == "single" for i in (1, 2, 3, 7, 8, 9, 10, 11, 12))


def test_verdict_ranking_and_value_graders_accept_truth_and_reject_errors():
    v = R["W1-04"]["reference"].split("; ")[1].split(","); good = "Verdicts: " + ", ".join(f"{l}={x}" for l, x in zip("ABCD", v)); bad = "Verdicts: " + ", ".join(f"{l}={'I' if x == 'C' else 'C'}" for l, x in zip("ABCD", v))
    assert ok("W1-04", "Notes.\n" + good)["success"] and not ok("W1-04", bad)["success"] and not ok("W1-04", "A is correct.")["success"]
    rk = R["W1-10"]["reference"]; assert ok("W1-10", f"Ranking: {rk}")["success"] and not ok("W1-10", "Ranking: " + " > ".join(reversed(rk.split(" > "))))["success"]
    assert ok("W1-01", f"The final price is ${R['W1-01']['reference'].strip('$')}.")["success"] and not ok("W1-01", "The final price is $100.00.")["success"]
    v7 = R["W1-07"]["reference"].split(" L")[0]; assert ok("W1-07", f"Liters: {v7}\nClaim: TRUE")["success"] and not ok("W1-07", f"Liters: {v7}\nClaim: FALSE")["success"]
