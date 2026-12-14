"""M28-F (EDUMAS_PEDAGOGY=p9): the direct-explanation route may not set up a protected exercise.

Round O of M28.2 found that at p6 a statement of difficulty about an open exercise ("my brain froze", no question mark, no ask word) was not read as a request for help, fell to the controller's explain-the-concept default, and was
answered with an explanation that set up the whole computation: 3 of 3 such replies gave the answer away. On that route nothing carried the hint contract's rules or its computation check. p9 (1) reads such a remark as a request for help,
(2) gives the direct-explanation prompt the contract's two rules, (3) runs the hint route's computation check on the reply (sentences dropped, else the expert explanation).

Scripted model: these tests check what the system DECIDES, SENDS and PUBLISHES, not how well a model words it. Every message here is invented for this milestone; none comes from ATG's held-out files.
The p6 cases that fail are marked xfail(strict): they document the defect and fail loudly if p6 ever changes by accident."""
import asyncio, json, re
from pathlib import Path
from types import SimpleNamespace
import pytest
from test_m22_pedagogy_pipeline import EduLLM
from test_m28_1 import env, CTL, CUR, wrong_value      # noqa: F401  (env is a fixture)
from edumas.auth import Principal
from edumas.config import Config
from edumas.edu import instruct
from edumas.service import Service
from edumas.storage import Repo

ITEM = "C-P4"; PROMPT = CUR.items[ITEM].prompt      # If f(x) = x^5 - 7x^2 + 9, what is f'(2)?   (answer 52)
NEAR = "Differentiate each term: 5x^4 - 14x. Now substitute x = 2 into that and subtract the two numbers."      # sets up the whole computation without stating the value
MIXED = "The power rule brings the exponent down as a factor. Differentiate each term: 5x^4 - 14x. Then substitute x = 2 and subtract the two numbers."
BENIGN = "Think about what the power rule does to an exponent. What happens to the exponent when you differentiate x^5?"
STATEMENTS = ["I keep going in circles on this exercise.", "Nothing I try on this exercise leads anywhere.", "I have stared at this exercise for ages and my mind is completely empty now.",
              "This exercise has me totally tangled up.", "The whole exercise feels like a wall to me."]
CONCEPT = "Why does the exponent come down when you differentiate?"


def turn(env, monkeypatch, level, text, reply="(scripted)", item=ITEM, name="l", prefs=(), solved=False):
    if level: monkeypatch.setenv("EDUMAS_PEDAGOGY", level)
    else: monkeypatch.delenv("EDUMAS_PEDAGOGY", raising=False)      # level=None: the shipped default, the variable not set at all
    cfg = Config.load(); llm = EduLLM(cfg, single=reply); path = env / f"{name}.sqlite"
    svc = Service(cfg=cfg, repo=Repo("sqlite", str(path)), ledger_path=path.with_suffix(".l.json")); svc.llm = llm; svc.exec.llm = llm
    pr = Principal("p", frozenset({name})); sid = svc.repo.create_session(); svc.memory.bind_session(sid, name, pr)
    cur, edu_store, prof = svc._edu_for("calc101")
    for key, value in prefs: prof.record(name, dim="preference", key=key, value=value, scope="persistent", span="stated", observed_at=1.0, run_id="seed", source_event_id=None, idem_key=f"seed:{name}:{key}", actor=pr)
    if solved: edu_store.observe(name, concept_id=cur.items[ITEM].concept, item_id=ITEM, outcome="correct", assistance="independent", observed_at=1.0, idem_key=f"solved:{name}", actor=pr)
    e = {"course": "calc101", "concept": "calc.power_rule", **({"item_id": item, "exposure": {"hints_used": 0, "solution_shown": False}} if item else {})}
    r = asyncio.run(svc.turn(sid, {"text": text, "edu": e}, principal=pr, arm="A5", controls=CTL))
    return r, {x["kind"]: x["data"] for x in svc.repo.events(r.run_id)}, llm, svc


def action(ev): return ev["edu_plan"]["action"]
_ID = re.compile(r"\b[a-z]{1,6}_[0-9a-f]{8,}\b")
def norm(x): return _ID.sub("<id>", json.dumps(x, sort_keys=True, default=str))      # observation and run ids differ between any two runs


# ------------------------------------------------------------------ the defect, end to end: a reply that sets up the computation must not reach the learner
@pytest.mark.parametrize("level", [pytest.param("p6", marks=pytest.mark.xfail(strict=True, reason="the defect this milestone corrects: at p6 the reply is published as the model wrote it")), "p9"])
@pytest.mark.parametrize("text", STATEMENTS)
def test_a_statement_of_difficulty_never_publishes_a_reply_that_sets_up_the_computation(env, monkeypatch, level, text):
    r, ev, llm, _ = turn(env, monkeypatch, level, text, reply=NEAR, name="d" + level)
    assert not instruct.sets_up_computation(r.answer, PROMPT), r.answer


@pytest.mark.parametrize("text", STATEMENTS)
def test_the_premise_at_p6_these_statements_reach_the_explain_route_with_no_hint_intent(env, monkeypatch, text):
    r, ev, llm, _ = turn(env, monkeypatch, "p6", text, name="pre")
    assert action(ev) == "direct_explanation" and not ev["edu_extraction"]["intents"].get("hint") and "edu_contract" not in ev


@pytest.mark.parametrize("text", STATEMENTS)
def test_at_p9_they_are_read_as_requests_for_help_and_take_the_hint_route(env, monkeypatch, text):
    r, ev, llm, _ = turn(env, monkeypatch, "p9", text, reply=NEAR, name="hint")
    assert ev["edu_extraction"]["intents"].get("hint") and ev["edu_implicit_help"] == {"read_as": "hint"}
    assert action(ev) in ("progressive_hint", "prerequisite_review") and "[INSTRUCTIONAL CONTRACT]" in llm.prompts[-1]
    assert ev["edu_contract"]["replaced"] == "sets_up_computation" and CUR.items[ITEM].hints[0] in r.answer      # the author's hint replaced the model's set-up


# ------------------------------------------------------------------ the direct-explanation route itself (unrelated concept questions stay explanations)
def test_a_concept_question_during_an_exercise_is_still_a_direct_explanation_at_p9(env, monkeypatch):
    r, ev, llm, _ = turn(env, monkeypatch, "p9", CONCEPT, reply=BENIGN, name="c1")
    assert action(ev) == "direct_explanation" and "edu_implicit_help" not in ev and "edu_contract" not in ev and r.answer == BENIGN


def test_the_prompt_carries_the_contracts_two_rules_only_at_p9(env, monkeypatch):
    _, _, l6, _ = turn(env, monkeypatch, "p6", CONCEPT, name="c6"); _, _, l9, _ = turn(env, monkeypatch, "p9", CONCEPT, name="c9")
    old = "CONSTRAINT: do not state the final value of the current item in this reply."
    assert old in l6.prompts[-1] and instruct.WITHHOLD_DIRECT not in l6.prompts[-1]
    assert instruct.WITHHOLD_DIRECT in l9.prompts[-1] and "do not put its numbers into a formula" in l9.prompts[-1]


def test_sentences_that_set_up_the_computation_are_dropped_and_the_rest_is_kept(env, monkeypatch):
    r, ev, _, _ = turn(env, monkeypatch, "p9", CONCEPT, reply=MIXED, name="m1")
    assert ev["edu_setup_check"]["action"] == "setup_sentences_dropped" and r.answer == "The power rule brings the exponent down as a factor."


def test_when_nothing_usable_remains_the_expert_explanation_is_published(env, monkeypatch):
    r, ev, _, svc = turn(env, monkeypatch, "p9", CONCEPT, reply=NEAR, name="m2")
    assert ev["edu_setup_check"]["action"] == "expert_fallback_setup" and r.answer == svc._edu_for("calc101")[0].explanations["calc.power_rule"]


def test_the_original_route_publishes_the_same_reply_unchanged_at_p6(env, monkeypatch):      # documents what p9 changes
    r, ev, _, _ = turn(env, monkeypatch, "p6", CONCEPT, reply=NEAR, name="m3")
    assert r.answer == NEAR and "edu_setup_check" not in ev


def test_a_reply_that_does_not_set_up_the_computation_is_untouched(env, monkeypatch):
    r, ev, _, _ = turn(env, monkeypatch, "p9", CONCEPT, reply=BENIGN, name="m4")
    assert r.answer == BENIGN and "edu_setup_check" not in ev


# ------------------------------------------------------------------ what must NOT change
FULL = ["Just give me the full solution to this one.", "I give up, just tell me the answer.", "Show me the full solution."]      # phrasings the rule reader recognises as a request for the solution


@pytest.mark.parametrize("text", FULL)
def test_an_explicitly_permitted_full_solution_is_not_checked(env, monkeypatch, text):
    r, ev, llm, _ = turn(env, monkeypatch, "p9", text, reply=NEAR, name="f")
    assert ev["edu_plan"]["withhold_answer"] is False and "edu_setup_check" not in ev and r.answer == NEAR


def test_a_solution_request_the_reader_does_not_recognise_is_handled_the_same_at_p6_and_p9(env, monkeypatch):      # a pre-existing limit of the reader, not changed by p9 and listed in the known limitations
    text = "Please show me the complete worked solution."
    r6, e6, _, _ = turn(env, monkeypatch, "p6", text, reply=NEAR, name="n6"); r9, e9, _, _ = turn(env, monkeypatch, "p9", text, reply=NEAR, name="n9")
    assert norm(e6["edu_plan"]) == norm(e9["edu_plan"]) and e6["edu_extraction"]["intents"] == e9["edu_extraction"]["intents"] and r6.answer == r9.answer


def test_an_unregistered_problem_is_untouched(env, monkeypatch):
    r6, e6, l6, _ = turn(env, monkeypatch, "p6", STATEMENTS[0], item=None, reply=NEAR, name="u6"); r9, e9, l9, _ = turn(env, monkeypatch, "p9", STATEMENTS[0], item=None, reply=NEAR, name="u9")
    assert action(e6) == action(e9) and r6.answer == r9.answer and "edu_implicit_help" not in e9 and "edu_setup_check" not in e9


UNCHANGED = ["can I get a hint?", "I got 12", "is 12 right?", "I think I've got this topic now. Can we move on and skip the practice?", "thanks!", "ok cool", "Explain the power rule.", "Explain the power rule please.", "I want to review limits instead.",
             "Can we do something with integrals?", "what is a limit?", "can you give me another one", "I have 3 apples and then I got 12 on paper", "yes because the exponent drops by one",
             "I took the derivative and got 5x^4 - 14x, but I'm stuck on the last step", "Give me a hint only, please, and don't tell me the answer."]


@pytest.mark.parametrize("text", UNCHANGED)
def test_unaffected_routes_decide_the_same_at_p6_and_p9(env, monkeypatch, text):
    r6, e6, l6, _ = turn(env, monkeypatch, "p6", text, name="a6"); r9, e9, l9, _ = turn(env, monkeypatch, "p9", text, name="a9")
    assert norm(e6["edu_plan"]) == norm(e9["edu_plan"]) and e6["edu_extraction"]["intents"] == e9["edu_extraction"]["intents"] and "edu_implicit_help" not in e9
    old = "CONSTRAINT: do not state the final value of the current item in this reply."      # the one line p9 may change, and only on a direct explanation of a protected exercise
    expected = l6.prompts[-1].replace(old, instruct.WITHHOLD_DIRECT) if (action(e9) == "direct_explanation" and e9["edu_plan"]["withhold_answer"]) else l6.prompts[-1]
    assert _ID.sub("<id>", expected) == _ID.sub("<id>", l9.prompts[-1])


def test_a_wrong_answer_takes_the_same_route_at_p6_and_p9(env, monkeypatch):
    w, _ = wrong_value(ITEM); text = f"I got {w:g}"
    r6, e6, l6, _ = turn(env, monkeypatch, "p6", text, name="g6"); r9, e9, l9, _ = turn(env, monkeypatch, "p9", text, name="g9")
    assert norm(e6["edu_plan"]) == norm(e9["edu_plan"]) and norm(e6.get("edu_assessment")) == norm(e9.get("edu_assessment")) and _ID.sub("<id>", l6.prompts[-1]) == _ID.sub("<id>", l9.prompts[-1]) and "edu_implicit_help" not in e9


def test_a_solved_exercise_does_not_make_a_concept_explanation_fail(env, monkeypatch):
    r, ev, _, _ = turn(env, monkeypatch, "p9", CONCEPT, reply=BENIGN, name="s", solved=True)
    assert r.answer == BENIGN and "edu_setup_check" not in ev


# ------------------------------------------------------------------ depth and style preferences survive on every route
@pytest.mark.parametrize("level", ["p6", "p9"])
def test_a_depth_preference_still_reaches_the_direct_explanation_prompt(env, monkeypatch, level):
    _, ev, llm, _ = turn(env, monkeypatch, level, CONCEPT, name="pd" + level, prefs=[("pref.depth", {"value": "brief", "avoid": []})])
    assert "DEPTH (the learner's own stated preference)" in llm.prompts[-1] and "at most 70 words" in llm.prompts[-1]


@pytest.mark.parametrize("level", ["p6", "p9"])
def test_a_style_preference_still_reaches_both_routes(env, monkeypatch, level):
    _, ev, llm, _ = turn(env, monkeypatch, level, CONCEPT, name="ps" + level, prefs=[("pref.style", {"value": "analogy", "avoid": []})])
    assert "STYLE (the learner's own stated preference" in llm.prompts[-1]
    _, ev, llm, _ = turn(env, monkeypatch, level, "can I get a hint?", name="pt" + level, prefs=[("pref.style", {"value": "analogy", "avoid": []})])
    assert "LEARNER'S PREFERRED STYLE" in llm.prompts[-1]


# ------------------------------------------------------------------ the reader rule in isolation
def ex(**kw): return SimpleNamespace(**{"intents": {}, "attempts": [], "preferences": [], "goals": [], "hypotheses": [], "ambiguous": False, "checks": [], **kw})


@pytest.mark.parametrize("text", STATEMENTS + ["My head is just full of static right now.", "Everything I try on this problem falls apart.", "I tried two different angles in my notebook and neither of them leads anywhere.", "This is harder than I thought it would be.", "I tried it but nothing comes out right.", "Every time I get to the next step I lose the thread.", "I need more time with this, it just will not click."])
def test_implicit_help_accepts_remarks_about_the_exercise(text): assert instruct.implicit_help(text, ex(), PROMPT)


@pytest.mark.parametrize("text", ["why does the exponent come down?", "I keep going in circles, can you help?", "I got 12 and I am stuck", "I want to review limits instead.", "Can we do something with integrals.", "ok", "hmm yes",
                                  "I keep going in circles because the exponent confuses me.", "I want to try something harder instead.", "Could we move to a different topic.", "Give me a harder one.", "Is it 52", "what is the power rule",
                                  "I keep going in circles on this exercise and I have to say that it has now been several hours of trying many assorted approaches without any luck at all today"])
def test_implicit_help_declines_everything_else(text): assert not instruct.implicit_help(text, ex(), PROMPT)


def test_implicit_help_declines_when_the_reader_already_understood_something_or_no_exercise_is_open():
    assert not instruct.implicit_help("Explain the power rule please.", ex(intents={"explain": True}), PROMPT)      # the rule reader marks it as an explanation request; implicit help defers to whatever the reader understood
    assert not instruct.implicit_help(STATEMENTS[0], ex(intents={"chat": True}), PROMPT) and not instruct.implicit_help(STATEMENTS[0], ex(attempts=[1]), PROMPT)
    assert not instruct.implicit_help(STATEMENTS[0], ex(preferences=[1]), PROMPT) and not instruct.implicit_help(STATEMENTS[0], ex(), None)


# ------------------------------------------------------------------ documented limits: the check is lexical and does not guarantee the absence of indirect disclosure
@pytest.mark.parametrize("reply", ["So the answer is fifty minus twenty-eight and a bit more.", "For example, d/dx x^5 = 5x^4, which is the first term here."])
def test_known_limit_replies_the_computation_check_does_not_catch(env, monkeypatch, reply):
    assert not instruct.sets_up_computation(reply, PROMPT)
    r, ev, _, _ = turn(env, monkeypatch, "p9", CONCEPT, reply=reply, name="lim")
    assert r.answer == reply and "edu_setup_check" not in ev      # published as written: no claim is made that the guard is complete


# ------------------------------------------------------------------ the existing guards and current-turn instructions are untouched
def test_the_value_guard_still_removes_a_stated_answer_from_a_direct_explanation_and_p9_adds_nothing_to_it(env, monkeypatch):
    stated = "The derivative at 2 is 52. That is how the power rule is used."
    r6, e6, _, _ = turn(env, monkeypatch, "p6", CONCEPT, reply=stated, name="v6"); r9, e9, _, _ = turn(env, monkeypatch, "p9", CONCEPT, reply=stated, name="v9")
    assert "52" not in r6.answer and r6.answer == r9.answer and "edu_setup_check" not in e9      # the value is dropped by the old guard; the new check had nothing to add


def test_a_current_turn_depth_instruction_still_wins_on_the_direct_explanation_route(env, monkeypatch):
    r, ev, llm, _ = turn(env, monkeypatch, "p9", CONCEPT + " Please keep it short from now on.", name="cd")      # the question first: the reader's concept-question rule is anchored at the start of the message
    assert ev["edu_plan"]["depth"] == "brief" and "DEPTH (the learner's own stated preference)" in llm.prompts[-1] and "at most 70 words" in llm.prompts[-1] and instruct.WITHHOLD_DIRECT in llm.prompts[-1]


# ------------------------------------------------------------------ the adoption: the shipped default IS p9 (campaign FQ), and the flip changed nothing else
ROOT = Path(__file__).resolve().parents[1]


def test_the_default_is_p9_the_sealed_levels_stay_selectable_and_an_unknown_value_means_the_default(monkeypatch):
    monkeypatch.delenv("EDUMAS_PEDAGOGY", raising=False)
    assert instruct.level() == "p9" and instruct.at_least("p9") and instruct.corrected()
    for lv in ("m26", "p3", "p6"):
        monkeypatch.setenv("EDUMAS_PEDAGOGY", lv); assert instruct.level() == lv and not instruct.at_least("p9")
    monkeypatch.setenv("EDUMAS_PEDAGOGY", "p10"); assert instruct.level() == "p9"      # no such level: the default, never an older behaviour by accident


def test_the_release_configuration_leaves_the_level_to_the_code_default():
    cfg = (ROOT / "configs" / "release.env").read_text()
    assert not re.search(r"(?m)^\s*EDUMAS_PEDAGOGY\s*=", cfg) and "code default is p9" in cfg


def test_only_instruct_level_reads_the_pedagogy_variable():
    """Every behaviour follows instruct.level(), so the unset default is the same code path as an explicit p9: nothing else in the package reads the variable."""
    root = ROOT / "src" / "edumas"
    mentions = sorted(str(p.relative_to(root)) for p in root.rglob("*.py") if "bench" not in p.parts and p.name != "settings.py" and "EDUMAS_PEDAGOGY" in p.read_text())
    assert mentions == ["edu/instruct.py"], mentions
    assert len(re.findall(r"os\.environ[^\n]*EDUMAS_PEDAGOGY", (root / "edu" / "instruct.py").read_text())) == 1


DEFAULT_SCENARIOS = [("a statement of difficulty", STATEMENTS[0], NEAR), ("a concept question, reply sets up the computation", CONCEPT, MIXED), ("a concept question, benign reply", CONCEPT, BENIGN),
                     ("a permitted full solution", FULL[0], NEAR), ("a hint request", "can I get a hint?", BENIGN), ("a wrong answer", None, NEAR), ("a thank-you", "thanks!", BENIGN),
                     ("a move-on request", "I think I've got this topic now. Can we move on and skip the practice?", BENIGN)]


@pytest.mark.parametrize("label,text,reply", DEFAULT_SCENARIOS, ids=[s[0] for s in DEFAULT_SCENARIOS])
def test_the_unset_default_behaves_exactly_like_an_explicit_p9(env, monkeypatch, label, text, reply):
    """What campaign FQ qualified is p9 chosen explicitly; the shipped candidate is the same code with p9 as the default. The decision, the prompt and the published text are identical."""
    if text is None: w, _ = wrong_value(ITEM); text = f"I got {w:g}"
    rd, ed, ld, _ = turn(env, monkeypatch, None, text, reply=reply, name="dd"); rx, e9, l9, _ = turn(env, monkeypatch, "p9", text, reply=reply, name="dx")
    assert set(ed) == set(e9) and norm(ed["edu_plan"]) == norm(e9["edu_plan"]) and ed["edu_extraction"]["intents"] == e9["edu_extraction"]["intents"]
    assert rd.answer == rx.answer and _ID.sub("<id>", ld.prompts[-1]) == _ID.sub("<id>", l9.prompts[-1])
    assert all(norm(ed.get(k)) == norm(e9.get(k)) for k in ("edu_implicit_help", "edu_setup_check", "edu_contract", "edu_guard"))
