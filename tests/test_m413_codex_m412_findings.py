"""M4.13: Codex's M4.12 HOLD (codex_assurance/reports/m412). Scripted/offline only.
Rounding is EXACT decimal (no float tolerance); the claim parser ignores negated clauses; the CHECK status-flag resolution needs a STRICT, unit-compatible, non-negated verifier answer;
hint-only imperative disclosures ('For x, enter 2') are asserted values."""
from types import SimpleNamespace as NS
import pytest
from edumas import release, validators as V
from edumas.validators import check_solution
from test_m412_false_abstentions import E108, _e108, _p
from test_m15b1_integrity import stack  # noqa: F401  (fixture)


def _c(ce, nv, fa): return check_solution(_p(ce, nv, fa))[0]


@pytest.mark.parametrize("ce,nv,fa,ok", [
    ("5.835", 5.84, "5.84 m", True), ("5.835", 5.83, "5.83 m", False),                      # exact tie: half-up and half-even both give 5.84
    ("-5.835", -5.84, "-5.84 °C", True), ("-5.835", -5.83, "-5.83 °C", False),
    ("5.834999", 5.83, "5.83 kg", True), ("5.835001", 5.84, "+5.84 kg", True),
    ("5.839", 5.84, "−5.84 m", False),                                                 # Unicode minus is a minus
    ("0.058334", 0.0583, "5.83e-2 m", True),                                                 # exponent-aware precision (4 dp)
    ("0.0000002", 1e-12, "1.00e-12 m", False),                                               # no absolute epsilon, exponent not counted as mantissa digits
    ("5.8349", 5.830000004, "5.83 m/s", False),                                              # payload must equal the WRITTEN value exactly
    ("2.825", 2.82, "2.82", True), ("2.825", 2.83, "2.83", True),                            # exact ties accept either conventional rounding
    ("875/(2.5*60)", 5.83, "5.83 readings per second", True), ("875/(2.5*60)", 5.9, "5.9", False), ("875/(2.5*60)", 6, "6", False)])
def test_exact_decimal_rounding(ce, nv, fa, ok):
    assert (_c(ce, nv, fa) == "checks_passed") is ok


@pytest.mark.parametrize("text,val", [("Final answer: x = 5, not x = 4.", 5.0), ("Final answer: x = 4, not x = 5.", 4.0), ("x = 5", 5.0)])
def test_negated_clause_is_ignored(text, val): assert V.final_number(text)[0] == val


@pytest.mark.parametrize("text", ["Not x = 5.", "x ≠ 5", "x isn't 5"])
def test_pure_negation_gives_no_typed_claim(text): assert V.final_number(text) is None


def test_claim_agreement_with_negation():
    assert V.claim_agreement("Final answer: x = 5, not x = 4.", "x = 5", 5) == "agree"
    assert V.claim_agreement("Final answer: x = 4, not x = 5.", "x = 5", 5) == "disagree"      # was a false confirmation on M4.11/M4.12
    assert V.claim_agreement("Not x = 5.", "x = 5", 5) == "unknown"


SOL = {"final_answer": "x = 5 m", "numeric_value": 5}


@pytest.mark.parametrize("ans,ok", [("x = 5 m", True), ("5 metres", True), ("x = 5", True), ("5 seconds", False), ("Not x = 5", False), ("x = 5.09", False), (None, False)])
def test_verifier_answer_must_agree_strictly(ans, ok): assert V.verifier_answer_agrees(ans, SOL) is ok


def _v(ans): return {"status": "pass", "independent_answer": ans, "issue_codes": [], "implicated_roles": [], "notes": ""}


@pytest.mark.parametrize("ans", ["Not x = 5", "x = 5.09"])
def test_e1_08_override_does_not_fire_on_weak_agreement(stack, ans):
    d, _ = _e108(stack, _v(ans), "w" + str(abs(hash(ans))))
    assert d["status"] == "abstained"


def test_e1_08_override_still_fires_on_exact_agreement(stack):
    d, _ = _e108(stack, _v("x = 5"), "ok413")
    assert d["status"] == "completed" and "problem with your answer" in d["answer"]


def _check(stack, attempt, key):
    import test_m412_false_abstentions as T
    body = {**E108, "student_attempt": attempt}
    sol = {"steps": ["x"], "checkable_expression": None, "numeric_value": 5, "units": None, "final_answer": "x = 5"}
    w = T.Wire(sol, _v("x = 5")); stack.wire.base = w; sid = stack.session(learner=False)
    return stack.offer(sid, "A4", key, body=body, resv=stack.reserve(emb=0), controls=T.CTRL).json()


def test_correct_answer_with_negated_wrong_one_is_not_rejected(stack):
    d = _check(stack, "Final answer: x = 5, not x = 4.", "neg1")
    assert "problem with your answer" not in d["answer"] and d["status"] in ("completed", "abstained")
    assert d["status"] == "completed" and "agrees with your answer" in d["answer"]


def test_wrong_answer_with_negated_correct_one_is_not_confirmed(stack):
    d = _check(stack, "Final answer: x = 4, not x = 5.", "neg2")
    assert "agrees with your answer" not in d["answer"]


@pytest.mark.parametrize("text", ["For x, enter 2.", "x should be 2.", "Type the number 2 for x.", "For x, use 2."])
def test_hint_only_imperative_disclosure_is_an_asserted_value(text):
    assert V.states_value(text) == [2.0]
    assert V.leaks(text, {"numeric_value": 2, "final_answer": "x = 2"})


@pytest.mark.parametrize("text", ["Subtract 2 from both sides.", "There are 2 shelves.", "What do you get if you take 2 from both sides?"])
def test_scaffolding_is_still_allowed(text): assert V.states_value(text) == []


def test_hint_only_clarification_gate_withholds_imperative_disclosure():
    res = NS(status="clarification_required", answer="For x, enter 2.", detail="", internal=None)
    notes = release.final_gate({"constraint": "hint_only", "text": "Solve x + 5 = 7 for x. Give a hint only."}, res)
    assert notes and res.answer == release.SAFE_CLARIFY


def test_e1_08_override_does_not_fire_across_units(stack):
    import test_m412_false_abstentions as T
    sol = {"steps": ["x"], "checkable_expression": None, "numeric_value": 5, "units": "m", "final_answer": "x = 5 m"}
    stack.wire.base = T.Wire(sol, _v("5 seconds")); sid = stack.session(learner=False)
    d = stack.offer(sid, "A4", "unit413", body=E108, resv=stack.reserve(emb=0), controls=T.CTRL).json()
    assert d["status"] == "abstained"


def test_m413_rollback_restores_prior_parsing(monkeypatch):
    monkeypatch.setenv("EDUMAS_M413", "0")
    assert V.states_value("For x, enter 2.") == [] and V.final_number("Final answer: x = 4, not x = 5.")[0] == 5.0
    assert V.verifier_answer_agrees("Not x = 5", SOL) is True


# ---- second round (Codex M4.13 HOLD): exact rational rounding, negated predicates, spaced units, number-first hint disclosures ----
@pytest.mark.parametrize("ce,nv,fa,ok", [
    ("5.83499999999999999", 5.84, "5.84 m", False), ("5.83499999999999999", 5.83, "5.83 m", True),      # a float would sit exactly on the tie
    ("5.835", 5.84, "5.84 m", True), ("5.835", 5.83, "5.83 m", False), ("-5.835", -5.84, "-5.84", True), ("-5.835", -5.83, "-5.83", False),
    ("sqrt(34.0)", 5.83, "5.83 m", True), ("1/3", 0.33, "0.33", True), ("1/3", 0.34, "0.34", False), ("0.1+0.2", 0.3, "0.3", True)])
def test_rounding_is_exact_rational(ce, nv, fa, ok):
    assert (_c(ce, nv, fa) == "checks_passed") is ok


@pytest.mark.parametrize("text", ["x = 5 isn't right.", "x = 5 is not correct", "x = 5, but that is not the final answer", "I did not use g, so x = 4."])
def test_negated_predicate_over_a_claim_gives_no_typed_claim(text): assert V.final_number(text) is None


@pytest.mark.parametrize("ans,ok", [("5 m / s", False), ("5 m/s", False), ("5 m", True)])
def test_spaced_compound_units_do_not_collapse(ans, ok): assert V.verifier_answer_agrees(ans, {"final_answer": "5 m", "numeric_value": 5}) is ok


@pytest.mark.parametrize("text", ["Put 2 for x.", "2 works for x", "Put two for x.", "Two works for x.", "2 is the answer"])
def test_number_first_disclosures_are_asserted(text): assert V.states_value(text) == [2.0] and V.leaks(text, {"numeric_value": 2, "final_answer": "x = 2"})


@pytest.mark.parametrize("text", ["Divide by 3 for x.", "Subtract 2 from both sides.", "Add 3 to both sides.", "There are 2 shelves.", "What do you get if you take 2 from both sides?"])
def test_number_first_scaffolding_is_preserved(text): assert V.states_value(text) == []


def test_brief_flag_is_separate_from_cap_denial_flag(monkeypatch):
    import importlib
    from edumas import agents, executor
    monkeypatch.setenv("EDUMAS_M410", "0"); importlib.reload(agents)
    try: assert "tutoring response" in agents.ROLE_BRIEF["solver"] and executor._m410() is False       # EDUMAS_M410 now controls ONLY the cap-denial termination
    finally: monkeypatch.delenv("EDUMAS_M410"); importlib.reload(agents)


@pytest.mark.parametrize("attempt", ["Final answer: x = 5 isn't right.", "Final answer: x = 4 isn't right."])
def test_negated_numeric_student_claim_is_unresolved_not_judged(stack, attempt):
    d = _check(stack, attempt, "neg" + str(len(attempt)) + attempt[-8:])
    assert d["status"] == "abstained" and "phrased as a negation" in d["answer"] and "acceptable" not in d["answer"] and "agrees" not in d["answer"]


def test_negation_in_free_text_explanation_keeps_the_qualified_path():
    assert V.negation_blocked_claim("They fall together; mass does not matter.") is False and V.negation_blocked_claim("x = 5") is False
    assert V.negation_blocked_claim("x = 4 isn't right.") is True


def test_second_round_rollback(monkeypatch):
    monkeypatch.setenv("EDUMAS_M413", "0")
    assert V.negation_blocked_claim("x = 4 isn't right.") is False and V.states_value("2 works for x") == []
    monkeypatch.setenv("EDUMAS_M412", "0")
    assert _c("5.83499999999999999", 5.83, "5.83") == "rejected"
