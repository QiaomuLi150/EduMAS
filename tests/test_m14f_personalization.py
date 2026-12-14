"""M14-F: context-to-generation interface for learner preferences. A correct, delivered preference (`pref.style=visual`) was not used by the teaching agent in live F5b because it reached the agent as an
abstract key=value. Now every applicable preference also yields an explicit, generic directive in a separate PERSONALIZATION REQUIREMENTS section that never outranks a REQ line or the learner's current
instruction. Offline: scripted model, real retrieval/delivery path. No hardcoded case; directives are keyed on preference type, not on any task."""
import asyncio
from memtext import has, gloss
import pytest
from conftest import FakeLLM, REQ
from edumas.auth import Principal
from edumas.memory.index import DIRECTIVES, directives
from edumas.memory.store import Candidate

P = Principal("pT", frozenset({"LT"})); Q = Principal("pU", frozenset({"LU"}))


@pytest.fixture
def svc(monkeypatch, tmp_path):
    for k, v in dict(EDUMAS_MEMORY="1", EDUMAS_MEMORY_INDEX="0", EDUMAS_STATE_BACKEND="sqlite", EDUMAS_SQLITE_PATH=str(tmp_path / "t.sqlite"), EDUMAS_LEDGER_PATH=str(tmp_path / "l.json"),
                     EDUMAS_BUDGET_LOG=str(tmp_path / "b.jsonl"), EDUMAS_RETRIEVAL="local_alias").items(): monkeypatch.setenv(k, v)
    from edumas.service import Service
    s = Service(); s.exec.llm = FakeLLM(s.cfg); s._tok = type("T", (), {"exact": True, "count": lambda self, x: max(1, len(x) // 4)})(); s.exec.node_timeout = 5.0; s.seen = []
    orig = s.exec.llm.chat
    async def spy(messages, budget, **kw):
        s.seen.append((messages[0]["content"][:40], messages[-1]["content"])); return await orig(messages, budget, **kw)
    s.exec.llm.chat = spy; return s


def put(svc, learner, principal, key, value, n=0):
    sid = svc.repo.create_session(); svc.memory.bind_session(sid, learner, principal)
    e = svc.memory.add_event(learner, sid, f"seed{n}{key}", "turn", {"text": f"{key}={value}"}, actor=principal, observed_at=__import__("time").time())
    svc.memory.apply(learner, Candidate(kind="preference", key=key, value={"value": value}, basis="explicit", event_id=e, run_id=f"seed{n}{key}"), actor=principal)


def teach_prompt(svc, req=REQ, learner="LT", principal=P):
    sid = svc.repo.create_session(); svc.memory.bind_session(sid, learner, principal); svc.seen.clear()
    r = asyncio.run(svc.turn(sid, req, mode="E2", principal=principal))
    return r, [m for sysm, m in svc.seen if "Teaching agent" in sysm][0]


def section(prompt):
    return prompt.split("PERSONALIZATION REQUIREMENTS", 1)[1] if "PERSONALIZATION REQUIREMENTS" in prompt else ""


def test_visual_preference_becomes_an_explicit_directive_bound_to_its_provenance(svc):
    put(svc, "LT", P, "pref.style", "visual"); r, t = teach_prompt(svc)
    sec = section(t); assert "sketch or picture" in sec and "[M:mi_" in sec                                   # operational directive, tagged with the item marker (provenance + version)
    assert t.index("[REQ-4 constraint] HINT ONLY") < t.index("PERSONALIZATION REQUIREMENTS")                    # mandatory constraint precedes the preferences
    assert "never overriding any REQ line" in sec and "never a reason to state the answer" in sec
    inj = [e for e in svc.repo.events(r.run_id) if e["kind"] == "memory_injection"][0]["data"]["items"]; assert inj[0]["key"] == "pref.style" and all(inj[0]["checks"].values())
    assert "3.03" not in r.answer and r.status == "completed"                                                   # hint withholding intact


@pytest.mark.parametrize("key,value,needle", [("pref.length", "short", "brief"), ("pref.steps", "step_by_step", "numbered steps"), ("pref.style", "no_analogy", "Do not use analogies"),
                                              ("pref.guidance", "direct", "plainly"), ("pref.numeric", "exact_expression", "exact expressions")])
def test_other_preference_types_get_their_own_directive(svc, key, value, needle):
    put(svc, "LT", P, key, value); _, t = teach_prompt(svc, {**REQ, "constraint": None} if False else REQ)
    if (key, value) == ("pref.steps", "step_by_step"): assert section(t) == ""                                  # completeness preference is withheld under HINT ONLY (M8.3 rule retained)
    else: assert needle in section(t)


def test_step_by_step_directive_applies_when_not_hint_only(svc):
    put(svc, "LT", P, "pref.steps", "step_by_step"); put(svc, "LT", P, "pref.length", "short", 1)
    _, t = teach_prompt(svc, {"text": "Explain how to solve 2x+3=11.", "intent": "explain"})
    assert "brief numbered steps" in section(t)                                                               # compatible length x steps preferences are merged, not both applied literally


def test_current_instruction_overrides_the_stored_preference(svc):
    put(svc, "LT", P, "pref.style", "visual")
    r, t = teach_prompt(svc, {**REQ, "text": REQ["text"] + " Please be formal and precise."})
    assert "sketch or picture" not in t and not has(t, "pref.style=visual")                                      # the learner's CURRENT explicit style wins over history
    ret = [e for e in svc.repo.events(r.run_id) if e["kind"] == "memory_retrieval"][0]["data"]; assert any(d["why"] == "current_instruction_overrides" for d in ret["dropped"])


def test_conflicting_stored_preferences_resolve_to_the_newer_one():
    mk = lambda key, val, t: {"item_id": f"mi_{key[-3:]}", "version": 1, "subtype": "preference", "key": key, "value": {"value": val}, "observed_at": t}
    lines, dropped = directives([mk("pref.length", "detailed", 1.0), mk("pref.steps", "summary", 2.0)])
    assert len(lines) == 1 and "summary" in lines[0] and dropped[0]["why"] == "conflicts_with_newer_preference"
    lines, dropped = directives([mk("pref.length", "detailed", 3.0), mk("pref.steps", "summary", 2.0)]); assert "fuller" in lines[0] and len(lines) == 1


def test_hint_only_conflicts_never_reach_the_directives(svc):
    put(svc, "LT", P, "pref.answer_policy", "reveal"); put(svc, "LT", P, "pref.length", "detailed", 1)
    r, t = teach_prompt(svc)
    assert "pref.answer_policy" not in t and "fuller explanation" not in t and section(t) == ""                           # reveal / detailed are dropped under HINT ONLY before directives are built


def test_directives_do_not_cross_learners(svc):
    put(svc, "LT", P, "pref.style", "visual"); put(svc, "LU", Q, "pref.style", "formal")
    _, t = teach_prompt(svc, learner="LU", principal=Q)
    assert "precise, formal" in section(t) and "sketch or picture" not in t and "mi_" in t
    _, t2 = teach_prompt(svc, learner="LT", principal=P); assert "formal wording" not in t2


def test_no_preference_means_no_section_and_original_header_stays_byte_identical(svc, monkeypatch):
    _, t = teach_prompt(svc); assert "PERSONALIZATION REQUIREMENTS" not in t and "LEARNER MEMORY" not in t
    put(svc, "LT", P, "pref.style", "visual"); monkeypatch.setenv("EDUMAS_MEMORY_HEADER", "original"); _, t = teach_prompt(svc)
    assert "PERSONALIZATION REQUIREMENTS" not in t and has(t, "pref.style=visual")                               # E81-B control arm unchanged


def test_only_teaching_role_receives_directives(svc):
    put(svc, "LT", P, "pref.style", "visual"); teach_prompt(svc)
    assert not [m for sysm, m in svc.seen if "Teaching agent" not in sysm and "PERSONALIZATION REQUIREMENTS" in m]


def test_utilization_trace_does_not_claim_semantic_use_from_a_keyword():
    from edumas.memory.trace import utilization
    it = {"item_id": "mi_x", "version": 1, "key": "pref.style", "value": "visual", "roles": ["teaching"], "subtype": "preference"}
    u = utilization("Draw a picture of the situation.", [it])[0]
    assert u["status"] == "observed" and u["evidence"] == "lexical_or_length_cue" and u["semantic_utilization"] == "not_established"
    assert utilization("Think about the equation.", [it])[0]["status"] == "not_observed"


def test_every_validated_preference_value_has_a_directive():
    from edumas.memory.store import PREF_VALUES
    missing = [(k, v) for k, vs in PREF_VALUES.items() for v in vs if (k, v) not in DIRECTIVES]; assert missing == [("pref.answer_policy", "reveal")]      # 'reveal' deliberately has no directive: answer-giving is never induced by memory
