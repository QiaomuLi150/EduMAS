"""M28.1 (EDUMAS_PEDAGOGY=p4): a message that asks and offers nothing is acknowledged; a wrong answer is called wrong; "is X right?" is answered. Scripted model: these tests check what the system DECIDES and WHAT IT SENDS the model, not how well the model words it.
Every message here is made up for this milestone; none comes from ATG's held-out file or from the M28-I cases."""
import asyncio, json
import pytest
from test_m22_pedagogy_pipeline import EduLLM
from edumas.auth import Principal
from edumas.config import Config
from edumas.edu import instruct, natural
from edumas.edu.curriculum import Curriculum
from edumas.service import Service
from edumas.storage import Repo

CUR = Curriculum.multi(); CTL = {"memory": "m3", "escalation": "selective_nr", "semantic_index": False, "pedagogy": "p1p"}


@pytest.fixture
def env(monkeypatch, tmp_path):
    for k, v in dict(EDUMAS_MEMORY="1", EDUMAS_STATE_BACKEND="sqlite", EDUMAS_SQLITE_PATH=str(tmp_path / "t.sqlite"), EDUMAS_RETRIEVAL="local_alias", EDUMAS_MEMORY_INDEX="0", EDUMAS_HYBRID_EXTRACT="0", EDUMAS_HYBRID_PROFILE="0").items(): monkeypatch.setenv(k, v)
    for k in ("EDUMAS_CONTROLLER_PLAN", "EDUMAS_ACADEMIC", "EDUMAS_ASSURANCE", "EDUMAS_QUESTION_FIRST"): monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("EDUMAS_SOURCE_REVISION", "test")
    return tmp_path


def say(env, monkeypatch, level, text, course="phys101", concept=None, item=None, name="l"):
    monkeypatch.setenv("EDUMAS_PEDAGOGY", level)
    cfg = Config.load(); llm = EduLLM(cfg, single="(scripted)"); path = env / f"{name}.sqlite"
    svc = Service(cfg=cfg, repo=Repo("sqlite", str(path)), ledger_path=path.with_suffix(".l.json")); svc.llm = llm; svc.exec.llm = llm
    pr = Principal("p", frozenset({name})); sid = svc.repo.create_session(); svc.memory.bind_session(sid, name, pr)
    edu = {"course": course, **({"concept": concept} if concept else {}), **({"item_id": item, "exposure": {"hints_used": 0, "solution_shown": False}} if item else {})}
    r = asyncio.run(svc.turn(sid, {"text": text, "edu": edu}, principal=pr, arm="A5", controls=CTL))
    ev = {e["kind"]: e["data"] for e in svc.repo.events(r.run_id)}
    return r, ev, llm, svc, pr


def wrong_value(item_id):
    it = CUR.items[item_id]; return next((float(d["value"]) for d in it.distractors if abs(float(d["value"]) - it.answer) > 1e-6), it.answer + 3), it


CHAT = ["thanks!", "ok cool", "hmm, interesting", "good morning!", "lol that was a long day", "great, see you tomorrow", "wow ok", "nice one"]


@pytest.mark.parametrize("text", CHAT)
def test_p4_acknowledges_a_message_that_asks_nothing(env, monkeypatch, text):
    r, ev, llm, *_ = say(env, monkeypatch, "p4", text, "calc101", "calc.power_rule")
    assert ev["edu_plan"]["action"] == "acknowledge" and ev["edu_extraction"]["intents"] == {"chat": True}
    p = llm.prompts[-1]; assert "passing remark" in p and "Do NOT explain any concept" in p
    assert "Reference answer" not in p and "CURRICULUM" not in p      # nothing to lecture from


@pytest.mark.parametrize("text", CHAT[:3])
def test_p3_is_unchanged_for_the_same_messages(env, monkeypatch, text):
    r, ev, llm, *_ = say(env, monkeypatch, "p3", text, "calc101", "calc.power_rule")
    assert ev["edu_plan"]["action"] != "acknowledge" and "chat" not in ev["edu_extraction"]["intents"]


@pytest.mark.parametrize("text", ["what is a limit?", "can you give me another one", "ok thanks, but why does it work?", "yes because the force doubles", "I got 12", "thanks, I think I get it now", "ok, can we move on", "I like analogies, ok?", "I worked it out to 5, thanks", "so it grows twice as fast then, ok"])
def test_p4_never_calls_a_real_request_chatter(env, monkeypatch, text):
    r, ev, *_ = say(env, monkeypatch, "p4", text, "calc101", "calc.power_rule")
    assert ev["edu_plan"]["action"] != "acknowledge"


def test_chat_with_a_concept_named_is_not_chatter_when_long_enough():
    ex = natural.extract(CUR, "the derivative of x squared is two x", None)
    assert not instruct.is_chat("the derivative of x squared is two x", ex, natural.resolve_concept(CUR, "the derivative of x squared is two x")[1])


@pytest.mark.parametrize("item,tmpl", [("I-N2", "I worked it out to {v} {u}. Where did that go wrong?"), ("P-F2", "I keep landing on {v} {u}, not sure why"), ("I-M2", "I came out with {v} {u}"), ("P-K2", "my result is {v} {u}")])
def test_p4_reads_more_ways_of_stating_an_answer(env, monkeypatch, item, tmpl):
    v, it = wrong_value(item); txt = tmpl.format(v=f"{v:g}", u=it.unit)
    r, ev, *_ = say(env, monkeypatch, "p4", txt, "phys101", it.concept, item)
    assert ev["edu_assessment"]["correct"] is False and ev["edu_assessment"]["item"] == item


def test_p3_did_not_read_the_new_wordings(env, monkeypatch):
    v, it = wrong_value("I-N2"); r, ev, *_ = say(env, monkeypatch, "p3", f"I worked it out to {v:g} {it.unit}. Where did that go wrong?", "phys101", it.concept, "I-N2")
    assert "edu_assessment" not in ev


@pytest.mark.parametrize("item", ["I-N2", "P-F2", "C-D3", "C-R3"])
def test_p4_tells_a_wrong_answer_it_is_wrong_without_giving_the_right_one(env, monkeypatch, item):
    v, it = wrong_value(item); course = "calc101" if item.startswith("C-") else "phys101"
    r, ev, llm, *_ = say(env, monkeypatch, "p4", f"my result is {v:g} {it.unit}, but it feels off", course, it.concept, item)
    p = llm.prompts[-1]
    assert (f"{v:g} is NOT correct" in p and "without stating the correct value" in p) or f"answered {v:g}, which is not correct" in p      # the hint contract already says it in its own words
    assert ev["edu_plan"]["verdict"] == {"how": "graded", "value": v, "correct": False}
    assert ev["edu_plan"]["withhold_answer"] is True


def test_p3_prompt_for_a_wrong_answer_has_no_verdict(env, monkeypatch):
    v, it = wrong_value("P-F2"); r, ev, llm, *_ = say(env, monkeypatch, "p3", f"my result is {v:g} {it.unit}, but it feels off", "phys101", it.concept, "P-F2")
    assert "is NOT correct" not in llm.prompts[-1] and ev["edu_plan"]["verdict"] is None


@pytest.mark.parametrize("item,tmpl", [("P-F2", "does {v} {u} make sense? I'm doubting myself"), ("C-D3", "is {v} right? not sure about my steps")])
def test_p4_answers_is_this_right_and_records_no_evidence(env, monkeypatch, item, tmpl):
    v, it = wrong_value(item); course = "calc101" if item.startswith("C-") else "phys101"
    r, ev, llm, svc, pr = say(env, monkeypatch, "p4", tmpl.format(v=f"{v:g}", u=it.unit), course, it.concept, item)
    assert ev["edu_plan"]["action"] != "clarify" and ev["edu_plan"]["verdict"] == {"how": "asked", "value": v, "correct": False}
    assert "edu_assessment" not in ev and "It is NOT correct" in llm.prompts[-1]      # asked, not answered: never graded, never evidence
    assert svc._edu_for(course)[1].observations("l", it.concept, pr) == [] or all(o["outcome"] is None for o in svc._edu_for(course)[1].observations("l", it.concept, pr))
    assert it.answer != v


def test_p4_confirms_a_correct_value_that_was_only_asked_about(env, monkeypatch):
    it = CUR.items["P-F2"]
    r, ev, llm, svc, pr = say(env, monkeypatch, "p4", f"is {it.answer:g} {it.unit} right?", "phys101", it.concept, "P-F2")
    assert ev["edu_plan"]["verdict"]["correct"] is True and ev["edu_plan"]["withhold_answer"] is False
    assert "It is correct" in llm.prompts[-1] and "not counted as their independent answer" in llm.prompts[-1] and "edu_assessment" not in ev


def test_p3_still_clarifies_the_question_form(env, monkeypatch):
    v, it = wrong_value("C-D3"); r, ev, *_ = say(env, monkeypatch, "p3", f"is {v:g} right? not sure about my steps", "calc101", it.concept, "C-D3")
    assert ev["edu_plan"]["verdict"] is None


def test_the_numbers_of_the_exercise_itself_are_never_the_checked_value():
    it = CUR.items["P-F2"]; nums = [t for t in __import__("re").findall(r"\d+(?:\.\d+)?", it.prompt)][:1]
    s = f"is it right to use {nums[0]} here?"
    assert natural._check_value(CUR, s, "P-F2") is None


def test_the_p4_switch_orders_after_p3(monkeypatch):
    monkeypatch.setenv("EDUMAS_PEDAGOGY", "p3"); assert instruct.at_least("p3") and not instruct.at_least("p4")
    monkeypatch.setenv("EDUMAS_PEDAGOGY", "p4"); assert instruct.at_least("p4") and instruct.corrected()
    monkeypatch.setenv("EDUMAS_PEDAGOGY", "m26"); assert not instruct.at_least("p1")
    monkeypatch.delenv("EDUMAS_PEDAGOGY", raising=False); assert instruct.level() == "p9"      # the M28-F default (campaign FQ); p6 was the sealed M28.1 default (experiment M), p3 the sealed M28 default


# ---------------------------------------------------------------- M28.1b (p5): more of the ways learners write an answer or ask about one. Made-up wordings, different from experiment K's.
def _value(item, wrongly=True):
    v, it = wrong_value(item); return (v if wrongly else it.answer), it


@pytest.mark.parametrize("tmpl", ["Hmm, is {a} right?", "Quick one: does {a} check out?", "Ok so is {a} correct or not?", "Hang on, is {a} wrong?", "Right, is {a} okay?", "Sorry, is about {a} fine?", "Would {a} be the answer here?", "Is {a} right for this one?"])
def test_p5_finds_the_value_in_is_x_right_however_the_sentence_begins(env, monkeypatch, tmpl):
    v, it = _value("P-F2"); a = f"{v:g} {it.unit}"
    r, ev, llm, *_ = say(env, monkeypatch, "p5", tmpl.format(a=a), "phys101", it.concept, "P-F2")
    assert ev["edu_plan"]["verdict"] == {"how": "asked", "value": v, "correct": False} and "edu_assessment" not in ev


def test_p4_did_not_find_it_when_the_sentence_begins_with_a_filler_word(env, monkeypatch):
    v, it = _value("P-F2"); r, ev, *_ = say(env, monkeypatch, "p4", f"Hmm, is {v:g} {it.unit} right?", "phys101", it.concept, "P-F2")
    assert ev["edu_plan"]["verdict"] is None


@pytest.mark.parametrize("tmpl", ["It looks like {v} {u}, though I could be off.", "I jotted down {v} {u}, how does that look?", "I'm landing on {v} {u}, is that wrong?", "Fairly sure the result comes out to {v} {u}.", "I have written down {v} {u}.", "It seems like {v} {u}.", "My answer came out to {v} {u}."])
def test_p5_reads_more_ways_of_stating_an_answer(env, monkeypatch, tmpl):
    v, it = _value("I-N2"); r, ev, llm, *_ = say(env, monkeypatch, "p5", tmpl.format(v=f"{v:g}", u=it.unit), "phys101", it.concept, "I-N2")
    assert ev["edu_assessment"]["correct"] is False and ev["edu_plan"]["verdict"]["value"] == v


@pytest.mark.parametrize("tmpl", ["It looks like {v} {u}, though I could be off.", "I jotted down {v} {u}, how does that look?", "Fairly sure about {v} {u}."])
def test_p4_still_misses_those(env, monkeypatch, tmpl):
    v, it = _value("I-N2"); r, ev, *_ = say(env, monkeypatch, "p4", tmpl.format(v=f"{v:g}", u=it.unit), "phys101", it.concept, "I-N2")
    assert "edu_assessment" not in ev


def test_p5_checks_a_value_the_model_assisted_reader_declined_when_the_learner_asked_about_it(env, monkeypatch):
    monkeypatch.setenv("EDUMAS_PEDAGOGY", "p5")
    v, it = _value("P-F2"); cfg = Config.load(); path = env / "h.sqlite"
    svc = Service(cfg=cfg, repo=Repo("sqlite", str(path)), ledger_path=path.with_suffix(".l.json")); pr = Principal("p", frozenset({"h"})); sid = svc.repo.create_session(); svc.memory.bind_session(sid, "h", pr)
    pend = {"item_id": "P-F2", "concept": it.concept, "hints_used": 0, "solution_shown": False}; text = f"So I got {v:g} {it.unit}, right?"
    svc._hybrid_cache = {"r1": {"attempts": [], "ambiguous": [{"kind": "question_form_not_an_answer", "span": text}]}}
    c = svc._m23_commit("h", sid, text, pend, 1000.0, "r1", "r1", pr, course="phys101")
    assert c["graded"] is None and c["ex"].checks and c["ex"].checks[0]["answer"] == v
    monkeypatch.setenv("EDUMAS_PEDAGOGY", "p4"); svc._hybrid_cache = {"r2": {"attempts": [], "ambiguous": [{"kind": "question_form_not_an_answer", "span": text}]}}
    assert svc._m23_commit("h", sid, text, pend, 1000.0, "r2", "r2", pr, course="phys101")["ex"].checks == []
    monkeypatch.setenv("EDUMAS_PEDAGOGY", "p5"); svc._hybrid_cache = {"r3": {"attempts": [], "ambiguous": []}}
    assert svc._m23_commit("h", sid, f"Last time I got {v:g} {it.unit} on one like it.", pend, 1000.0, "r3", "r3", pr, course="phys101")["ex"].checks == []      # no question: not a check


def test_p5_does_not_turn_a_question_about_the_method_into_a_check(env, monkeypatch):
    for text in ["is it right to use 4 here?", "do I need to square it, is that right?", "can you check whether I should divide?"]:
        r, ev, *_ = say(env, monkeypatch, "p5", text, "phys101", "phy.newton", "P-F2")
        assert (ev.get("edu_plan") or {}).get("verdict") is None, text


def test_p5_still_checks_a_bare_is_it_x(env, monkeypatch):
    v, it = _value("P-F2"); r, ev, *_ = say(env, monkeypatch, "p5", f"so is it {v:g} {it.unit}?", "phys101", it.concept, "P-F2")
    assert ev["edu_plan"]["verdict"] == {"how": "asked", "value": v, "correct": False}


def test_p5_is_ordered_after_p4_and_p9_is_the_default(monkeypatch):
    monkeypatch.setenv("EDUMAS_PEDAGOGY", "p5"); assert instruct.at_least("p4") and instruct.at_least("p5")
    monkeypatch.setenv("EDUMAS_PEDAGOGY", "p4"); assert not instruct.at_least("p5")
    monkeypatch.delenv("EDUMAS_PEDAGOGY", raising=False); assert instruct.level() == "p9"      # the shipped default since M28-F


# ---------------------------------------------------------------- M28.1c (p6): requests that look like chat. Made-up wordings (experiment L's four misrouted messages were read to find this; these are different).
REQUESTS = ["Alright, let's switch to something harder.", "I'm ready for the next part now.", "Can we try a different kind of exercise.", "I'm totally blank on how to start this.", "Good enough here, show me another one.",
            "I'd like more practice with these.", "Let's go back to the last topic.", "Please slow down a bit.", "ok, wrap this up and start the next chapter", "I want an easier exercise", "I really don't know where to start with this."]


@pytest.mark.parametrize("text", REQUESTS)
def test_p5_takes_these_requests_for_chat_and_p6_does_not(env, monkeypatch, text):
    r5, ev5, *_ = say(env, monkeypatch, "p5", text, "calc101", "calc.power_rule", None, name="a")
    r6, ev6, *_ = say(env, monkeypatch, "p6", text, "calc101", "calc.power_rule", None, name="b")
    assert ev6["edu_plan"]["action"] != "acknowledge"
    if ev5["edu_plan"]["action"] != "acknowledge": pytest.skip("p5 already handled this one")


def test_p5_does_misroute_some_of_them():
    from edumas.edu import natural
    import os
    os.environ["EDUMAS_PEDAGOGY"] = "p5"
    try:
        hit = [t for t in REQUESTS if instruct.is_chat(t, natural.extract(CUR, t, None), natural.resolve_concept(CUR, t)[1])]
    finally: os.environ.pop("EDUMAS_PEDAGOGY", None)
    assert len(hit) >= 3      # the defect this level exists to fix


@pytest.mark.parametrize("text", CHAT)
def test_p6_still_acknowledges_chat(env, monkeypatch, text):
    r, ev, *_ = say(env, monkeypatch, "p6", text, "calc101", "calc.power_rule")
    assert ev["edu_plan"]["action"] == "acknowledge"


def test_p6_keeps_p5s_wrong_answer_reading(env, monkeypatch):
    v, it = _value("P-F2"); r, ev, *_ = say(env, monkeypatch, "p6", f"Hmm, is {v:g} {it.unit} right?", "phys101", it.concept, "P-F2")
    assert ev["edu_plan"]["verdict"] == {"how": "asked", "value": v, "correct": False}
