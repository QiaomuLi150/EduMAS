"""Two defects the M26-P run exposed in the selected design (F1): lasting preferences stored as one-offs, and a missing prerequisite ignored when the learner asks for help."""
import asyncio, json
import httpx
import pytest
from edumas.auth import Principal
from edumas.edu import natural, profile_extract as P
from edumas.edu.policy import decide
from test_m12_memory_budget_receipt import make
from test_m23_durable import estack, LEARNER, PR, CTL, Provider      # noqa: F401


# ---------------------------------------------------------------- lasting preferences
@pytest.mark.parametrize("text,value", [("from here on, lead with a finished example please", "example"), ("can we go formula-first from here on", "mathematical"), ("from this point on keep the diagrams coming", "visual")])
def test_from_here_on_is_a_lasting_wish(text, value):
    p = {x["key"]: x for x in natural._preferences(text)}["pref.style"]
    assert (p["value"], p["scope"]) == (value, "persistent")


def pref(value="visual", scope="turn", span="diagrams are what make it click for me", key="pref.style"): return {"key": key, "value": value, "avoid": [], "scope": scope, "span": span}


def test_only_a_wish_with_no_cue_either_way_is_unclear():
    assert P.scope_unclear(pref())
    assert not P.scope_unclear(pref(span="draw it for me this time"))
    assert not P.scope_unclear(pref(scope="persistent"))
    assert not P.scope_unclear(pref(key="pref.answer_policy", value="hint_only", span="can I get a hint, not the answer?"))      # a hint request must never become a standing rule


def test_the_model_decides_only_what_the_rules_could_not():
    assert P.merge([pref()], [pref(scope="persistent")])[0]["scope"] == "persistent"
    assert P.merge([pref()], [pref(scope="turn")])[0]["scope"] == "turn"
    assert P.merge([pref()], [pref(value="example", scope="persistent")]) == [pref()]      # a different reading: the rules' stands
    sure = pref(span="just this once, draw it")
    assert P.merge([sure], [pref(scope="persistent")]) == [sure]
    assert [p["key"] for p in P.merge([pref()], [pref(key="pref.depth", value="brief", scope="persistent")])] == ["pref.style", "pref.depth"]


class Reading(Provider):
    def __init__(self, items): super().__init__(); self.items = items; self.reads = 0
    async def __call__(self, request):
        if not request.url.path.endswith("embeddings") and "You read ONE message from a student" in json.loads(request.content)["messages"][0]["content"]:
            self.reads += 1
            return httpx.Response(200, json={"id": "x", "choices": [{"message": {"content": json.dumps({"items": self.items})}, "finish_reason": "stop"}], "usage": {"prompt_tokens": 40, "completion_tokens": 10, "total_tokens": 50}})
        return await super().__call__(request)


def test_in_a_real_turn_a_paraphrased_lasting_wish_is_kept(estack, monkeypatch):
    monkeypatch.delenv(P.FLAG, raising=False)
    text = "I follow it way better when you write it out as equations"
    prov = Reading([{"kind": "style", "value": "mathematical", "span": "I follow it way better when you write it out as equations", "lasting": True, "speaker": "self"}]); st = estack(prov)
    asyncio.run(st.svc.turn(st.sid, {"text": text, "edu": {"item_id": "I-N2"}}, "E2", principal=PR, arm="A5", controls=CTL))
    eff = st.svc._ensure_profile().preferences(LEARNER, None, None, PR)["effective"]
    assert prov.reads == 1 and (eff["pref.style"]["value"], eff["pref.style"]["scope"]) == ("mathematical", "persistent")


# ---------------------------------------------------------------- a missing prerequisite on a help request
def plan_for(monkeypatch, tmp_path, attempts, hints_used=0):
    svc = make(monkeypatch, tmp_path); cur, edu, _ = svc._edu_for("calc101"); pr = Principal("p", frozenset({"L"}))
    for n, (item, ok) in enumerate(attempts):
        edu.observe("L", concept_id=cur.items[item].concept, item_id=item, outcome="correct" if ok else "incorrect", assistance="independent", observed_at=1000.0 + n, idem_key=f"k{n}", actor=pr)
    req = {"text": "can I get a hint?", "edu": {"concept": "calc.chain_rule", "item_id": "C-C4", "intents": {"hint": True}, "hints_used": hints_used}}
    return decide(cur, edu, "L", req, None, 2000.0, None, pr, prefs={}, goals=[], strategies=[], experience=True, hypotheses=[])


GAP = [("C-P1", False), ("C-P2", False), ("C-P3", False), ("C-C1", False)]
MET = [("C-P1", True), ("C-P2", True), ("C-C1", True), ("C-C2", True)]


def test_two_learners_asking_the_same_thing_are_treated_differently(monkeypatch, tmp_path):
    missing = plan_for(monkeypatch, tmp_path / "a", GAP); ready = plan_for(monkeypatch, tmp_path / "b", MET)
    assert (missing.action, missing.prerequisite) == ("prerequisite_review", "calc.power_rule")
    assert ready.action == "progressive_hint" and ready.prerequisite is None


def test_the_review_is_not_repeated_forever_but_a_struggling_learner_still_gets_it(monkeypatch, tmp_path):
    assert plan_for(monkeypatch, tmp_path / "a", GAP, hints_used=1).action == "progressive_hint"
    assert plan_for(monkeypatch, tmp_path / "b", GAP + [("C-C2", False)], hints_used=2).action == "prerequisite_review"


def test_no_evidence_means_no_prerequisite_claim(monkeypatch, tmp_path):
    assert plan_for(monkeypatch, tmp_path, []).action == "progressive_hint"
