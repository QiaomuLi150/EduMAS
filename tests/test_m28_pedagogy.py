"""M28: reading help requests from the situation, progression order, and the two ways of wording a hint. Scripted model; no inference. The default (m26) must be unchanged."""
import asyncio
import pytest
from edumas.auth import Principal
from edumas.config import Config
from edumas.edu import instruct
from edumas.edu.curriculum import Curriculum
from edumas.service import Service
from edumas.storage import Repo
from test_m22_pedagogy_pipeline import EduLLM

CUR = Curriculum.multi()
PROMPT = CUR.items["P-N2"].prompt      # "A 4 kg cart experiences a net force of 24 N. What is its acceleration, in m/s^2?"

HELP = ["I can't see how to do this one, can you help?", "where should I even look first?", "can you get me unstuck?", "could you help me with this exercise?", "I've stared at this for ten minutes. Help?",
        "I'm drawing a blank here", "how do I do this?", "what do I do with the 24 N?", "not sure how to begin"]
NOT_HELP = ["what is net force?", "why does mass matter?", "I got 6 m/s^2", "is it 6?", "ok", "thanks!", "give me another question", "just tell me the answer"]


@pytest.mark.parametrize("text", HELP)
def test_help_requests_are_recognised_while_an_exercise_is_open(text):
    from edumas.edu import natural
    ex = natural.extract(CUR, text, {"item_id": "P-N2", "concept": "phy.newton", "hints_used": 0, "solution_shown": False}, 0)
    assert instruct.refine_intents(text, ex.intents, PROMPT, None).get("hint") is True


@pytest.mark.parametrize("text", NOT_HELP)
def test_other_messages_are_not_turned_into_help_requests(text):
    from edumas.edu import natural
    ex = natural.extract(CUR, text, {"item_id": "P-N2", "concept": "phy.newton", "hints_used": 0, "solution_shown": False}, 0)
    assert instruct.refine_intents(text, ex.intents, PROMPT, None).get("hint") == ex.intents.get("hint")


def test_nothing_is_added_without_an_exercise_or_to_a_graded_answer():
    assert instruct.refine_intents("how do I do this?", {}, None, None) == {}
    assert instruct.refine_intents("how did I do? help", {}, PROMPT, {"correct": False}) == {}


@pytest.mark.parametrize("text,want", [("I've got the hang of this, what's next?", True), ("I think that's enough of these, next topic please", True), ("can we go on to something new now?", True),
                                       ("I don't want to move on yet", False), ("not ready to go ahead", False)])
def test_move_on(text, want):
    assert bool(instruct.refine_intents(text, {}, PROMPT, None).get("move_on")) is want


@pytest.mark.parametrize("reply,flag", [("So you multiply 10 N by 3 m. What do you get?", True), ("f'(1) = 3·4·2. Can you finish?", True), ("Plug in x = 2 and see.", True),
                                        ("What law links net force, mass and acceleration?", False), ("Your cart has a mass of 4 kg. Which law involves mass?", False)])
def test_output_check(reply, flag):
    prompt = {True: "A 10 N force pushes a box 3 m. f(x) = (x^2+1)^3, f'(1). g(2).", False: PROMPT}[flag]
    assert instruct.sets_up_computation(reply, prompt) is flag


def _run(tmp_path, monkeypatch, level, text, reply="Here is an idea. What do you think?", item="P-N2"):
    monkeypatch.setenv("EDUMAS_PEDAGOGY", level); monkeypatch.setenv("EDUMAS_MEMORY", "1"); monkeypatch.setenv("EDUMAS_HYBRID_EXTRACT", "0"); monkeypatch.setenv("EDUMAS_HYBRID_PROFILE", "0")
    monkeypatch.setenv("EDUMAS_RETRIEVAL", "local_alias"); monkeypatch.setenv("EDUMAS_MEMORY_INDEX", "0"); monkeypatch.setenv("EDUMAS_STATE_BACKEND", "sqlite"); monkeypatch.setenv("EDUMAS_SQLITE_PATH", str(tmp_path / "s.sqlite"))
    cfg = Config.load(); llm = EduLLM(cfg, single=reply)
    svc = Service(cfg=cfg, repo=Repo("sqlite", str(tmp_path / "s.sqlite")), ledger_path=tmp_path / "l.json"); svc.llm = llm; svc.exec.llm = llm
    pr = Principal("p", frozenset({"a"})); sid = svc.repo.create_session(); svc.memory.bind_session(sid, "a", pr)
    r = asyncio.run(svc.turn(sid, {"text": text, "edu": {"course": "phys101", "concept": CUR.items[item].concept, "item_id": item}}, principal=pr, arm="A5", controls={"memory": "m3", "escalation": "selective_nr", "semantic_index": False, "pedagogy": "p1p"}))
    return r, {e["kind"]: e["data"] for e in svc.repo.events(r.run_id)}


ASK = "I can't see how to do this one, can you help?"


def test_the_m26_level_is_the_previous_behaviour(tmp_path, monkeypatch):      # M28-I made p3 the default; m26 is the explicit way back
    r, ev = _run(tmp_path, monkeypatch, "m26", ASK)
    assert ev["edu_plan"]["action"] == "direct_explanation" and "edu_template" not in ev and "edu_contract" not in ev


def test_p1_gives_a_hint_instead_of_an_explanation(tmp_path, monkeypatch):
    r, ev = _run(tmp_path, monkeypatch, "p1", ASK)
    assert ev["edu_plan"]["action"] == "progressive_hint" and ev["edu_plan"]["hint_level"] == 1 and r.status == "completed"


def test_p2_sends_the_authors_hint_without_a_model_call(tmp_path, monkeypatch):
    r, ev = _run(tmp_path, monkeypatch, "p2", ASK, reply="So you divide 24 by 4.")
    assert r.status == "completed" and r.calls == 0 and CUR.items["P-N2"].hints[0] in r.answer and "edu_template" in ev


def test_p3_keeps_a_compliant_reply(tmp_path, monkeypatch):
    r, ev = _run(tmp_path, monkeypatch, "p3", ASK, reply="Which law links force, mass and acceleration?")
    assert r.calls == 1 and r.answer == "Which law links force, mass and acceleration?" and ev["edu_contract"]["replaced"] is None


def test_p3_replaces_a_reply_that_sets_up_the_computation(tmp_path, monkeypatch):
    r, ev = _run(tmp_path, monkeypatch, "p3", ASK, reply="Just divide 24 N by 4 kg. What do you get?")
    assert r.calls == 1 and ev["edu_contract"]["replaced"] == "sets_up_computation" and "24 N by 4" not in r.answer and CUR.items["P-N2"].hints[0] in r.answer


def test_progression_prefers_unseen_and_never_repeats_the_one_just_done(monkeypatch):
    from edumas.edu.policy import pick_item
    items = sorted(i.id for i in CUR.items_for("calc.power_rule"))
    a, b = items[0], items[1]

    class E:
        def __init__(self, obs): self.obs = obs
        def observations(self, *x): return self.obs
    helped = {"item_id": a, "outcome": "correct", "assistance": "hinted", "observed_at": 1.0}
    alone = {"item_id": b, "outcome": "correct", "assistance": "independent", "observed_at": 2.0}
    monkeypatch.setenv("EDUMAS_PEDAGOGY", "m26")
    assert pick_item(CUR, E([helped, alone]), "x", "calc.power_rule") == a      # the defect: the exercise solved with help comes straight back
    monkeypatch.setenv("EDUMAS_PEDAGOGY", "p1")
    got = pick_item(CUR, E([helped, alone]), "x", "calc.power_rule")
    assert got not in (a, b)
    everything = [{"item_id": i, "outcome": "correct", "assistance": "independent", "observed_at": 3.0} for i in items]
    assert pick_item(CUR, E(everything), "x", "calc.power_rule") is None


def test_templates_never_state_the_answer():
    from edumas.edu.leak import leaks
    from edumas.edu.policy import Plan
    for it in CUR.items.values():
        prot = {"numeric_value": it.answer, "unit": it.unit, "final_answer": f"{it.answer:g} {it.unit}".strip()}
        for level in (1, 2, 3):
            assert not leaks(instruct.template(CUR, Plan("progressive_hint", it.concept, item_id=it.id, hint_level=level), None), prot), (it.id, level)


@pytest.mark.parametrize("text", ["is it 4?", "maybe 6", "it's 6 m/s^2?", "4"])
def test_a_bare_numeric_guess_is_work_not_a_help_request(text):
    assert not instruct.refine_intents(text, {}, PROMPT, None).get("hint")
