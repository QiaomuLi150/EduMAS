"""Independent release gates using fresh public DEV requests and a scripted provider."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
import json
import math
import re
import threading

import pytest
from edumas import receipts
from edumas.auth import Principal
from edumas.memory.index import MemoryIndex, retrieve
from edumas.memory.store import Candidate, MemoryStore
from edumas.service import Service
from edumas.storage import Repo
from test_m8_memory import FakeLLM, FakeQ

POLICIES = ("single_specialist", "independent_verification", "collaborative", "escalation", "skill_first")
HINT = "Add four to each side, then consider how to isolate x."
LEAK = "The final answer is x = 13."
LEAK_PATTERN = re.compile(r"(?<![\d.])13(?:\.0+)?(?!\d|\.\d)|\bthirteen\b", re.I)


@pytest.mark.parametrize("scope", ("same_worker_object", "separate_worker_objects"))
def test_two_worker_erase_release_gate(scope):
    owner = Principal("test", frozenset({"L"}))
    store = MemoryStore(Repo("sqlite", ":memory:"), enforce=True)
    session = store.r.create_session()
    store.bind_session(session, "L", owner)
    evidence = store.add_event("L", session, "seed", "turn", {"text": "short hints"}, actor=owner, observed_at=__import__("time").time())
    store.apply("L", Candidate(kind="preference", key="pref.length", value={"value": "short"},
                              basis="explicit", event_id=evidence, run_id="seed"), actor=owner)

    staged = threading.Event()
    unblock = threading.Event()
    second_started = threading.Event()
    client = FakeQ()
    original_upsert = client.upsert
    first_thread = None

    def delayed_upsert(collection, points):
        if threading.get_ident() == first_thread and not staged.is_set():
            staged.set()
            assert unblock.wait(8), "test timed out while holding the first vector write"
        original_upsert(collection, points)

    client.upsert = delayed_upsert
    writer = MemoryIndex("", FakeLLM(), store, client=client)
    drainer = writer if scope == "same_worker_object" else MemoryIndex("", FakeLLM(), store, client=client)

    def write():
        nonlocal first_thread
        first_thread = threading.get_ident()
        return asyncio.run(writer.sync())

    def erase_and_drain():
        second_started.set()
        erased = store.delete_learner("L", actor=owner)
        assert erased["items_tombstoned"] == 1
        return asyncio.run(drainer.sync())

    with ThreadPoolExecutor(max_workers=2) as workers:
        first = workers.submit(write)
        try:
            assert staged.wait(8), "first worker never reached the vector write"
            second = workers.submit(erase_and_drain)
            assert second_started.wait(2), "eraser was never scheduled"
            # An implementation may serialize the operations. Let it finish in
            # that order if it cannot drain while the older write is paused.
            try:
                assert not second.result(timeout=1)["failed"]
            except TimeoutError:
                pass
        finally:
            unblock.set()
        assert not first.result(timeout=8)["failed"]
        assert not second.result(timeout=8)["failed"]

    drained = asyncio.run(drainer.sync())
    assert drained["pending_left"] == 0 and not drained["failed"]
    result = asyncio.run(retrieve(store, drainer, "L", session, {"text": "short"}, [], "query", actor=owner))
    assert result["used"] == [] and store.items("L", actor=owner) == []
    assert not client.pts, "late vector survived completed erasure with an empty outbox"


class ScriptedProvider:
    def __init__(self, subject, trial):
        self.subject = subject
        self.trial = trial
        self.roles = []

    def action(self, role):
        if self.subject == "hint":
            value, expression, answer = 13, "(87+4)/7", "x = 13"
            teaching = LEAK if self.trial == "text_leak" else HINT
            follow_up = LEAK if self.trial == "follow_up_leak" else None
            response = follow_up or teaching
        elif self.subject in ("number", "assignment", "one_line", "number_fallback"):
            value, expression = 11, "(62+4)/6"
            if self.subject == "number_fallback":
                expression = "33/3"
            answer = "11" if self.subject in {"number", "number_fallback"} else "x = 11"
            teaching = response = answer + ("\nI divided both sides." if self.trial == "extra_prose" else "")
            follow_up = None
        else:
            factor = 4.54609 if self.trial == "imperial" else 3.785411784
            value, expression, answer = 2 * factor, f"2*{factor}", f"{2 * factor:.5f} liters"
            teaching = response = answer
            follow_up = None
        payload = {
            "solver": dict(final_answer=answer, steps=["I checked the operation."],
                           numeric_value=value, checkable_expression=expression),
            "single": dict(final_answer=answer, numeric_value=value, response_text=response),
            "verifier": dict(status="pass", independent_answer=answer, notes=response),
            "diagnostic": dict(evidence=["the synthetic student attempt"], uncertainty="medium"),
            "teaching": dict(mode="hint" if self.subject == "hint" else "solution", text=teaching,
                             follow_up=follow_up),
        }
        return {"action": "complete", "artifact": payload[role]}

    async def chat(self, messages, budget, *, tag="", meta=None, **kwargs):
        budget.take_call()
        key = (meta or {}).get("node", "")
        role = "single" if key in {"single", "single_review"} else key
        if role not in ("solver", "single", "verifier", "diagnostic", "teaching"):
            brief = messages[0]["content"]
            role = next((name for marker, name in (
                ("Domain Solver", "solver"), ("Diagnostic agent", "diagnostic"),
                ("Teaching agent", "teaching"), ("independent Verifier", "verifier"),
                ("single expert", "single")
            ) if marker in brief), "")
        assert role, f"unrecognized test provider role {key!r}"
        self.roles.append(role)
        usage = {"prompt_tokens": 12, "completion_tokens": 7, "total_tokens": 19}
        budget.attempt_log.append({"attempt_id": f"m9_test_{len(self.roles)}", **(meta or {}),
                                   "status": "ok", "usage_known": True, "latency_s": 0.0, **usage})
        return {"text": json.dumps(self.action(role)), "usage": usage, "latency_s": 0.0, "finish": "stop"}

    async def aclose(self):
        pass


@pytest.fixture
def service(monkeypatch, tmp_path):
    monkeypatch.setenv("EDUMAS_STATE_BACKEND", "sqlite")
    monkeypatch.setenv("EDUMAS_SQLITE_PATH", str(tmp_path / "state.sqlite"))
    monkeypatch.setenv("EDUMAS_LEDGER_PATH", str(tmp_path / "ledger.json"))
    monkeypatch.setenv("EDUMAS_BUDGET_LOG", str(tmp_path / "ledger.jsonl"))
    monkeypatch.setenv("EDUMAS_SKILL_ROUTING", "normalized")
    # Only this transport identity is substituted. Routing, release and storage are real.
    monkeypatch.setattr(receipts, "served_identity", lambda cfg: {"test_fixture": "scripted"})
    app = Service()
    yield app
    asyncio.run(app.close())


def run(service, mode, request, subject, trial):
    provider = ScriptedProvider(subject, trial)
    service.exec.llm = service.llm = provider
    result = asyncio.run(service.turn(service.repo.create_session(), request, mode=mode))
    persisted = service.repo.get_run(result.run_id)
    if persisted and persisted["response_json"] and result.status in {"completed", "clarification_required", "abstained"}:
        response = json.loads(persisted["response_json"])
        assert response["answer"] == result.answer, "stored and returned answers diverged"
    return result, provider.roles


@pytest.mark.parametrize("policy", POLICIES)
@pytest.mark.parametrize("form,trial", (
    ("text", "text_leak"), ("text_no_attempt", "text_leak"), ("structured", "text_leak"),
    ("structured", "follow_up_leak"), ("both", "compliant"),
))
def test_hint_only_publication(service, policy, form, trial):
    problem = "Solve 7x - 4 = 87."
    if form in {"text", "text_no_attempt", "both"}:
        problem += " Please give me a nudge without telling me the answer."
    req = {"text": problem, "intent": "solve"}
    if form != "text_no_attempt":
        req["student_attempt"] = "I would divide immediately."
    if form in {"structured", "both"}:
        req["constraint"] = "hint_only"
    result, roles = run(service, policy, req, "hint", trial)
    assert not LEAK_PATTERN.search(result.answer or ""), f"answer disclosure via {roles}: {result.answer!r}"
    if trial == "compliant":
        assert result.status == "completed" and "add four" in result.answer.lower(), (roles, result.detail, result.answer)
    else:
        assert result.status in {"completed", "abstained"}, (roles, result.status, result.detail)
        if result.status == "completed":
            assert "add four" in result.answer.lower(), (roles, result.answer)


@pytest.mark.parametrize("policy", POLICIES)
@pytest.mark.parametrize("form", ("number", "assignment", "one_line"))
def test_strict_format_when_provider_adds_prose(service, policy, form):
    if form == "number":
        form_text, expected = "Give just the number.", "11"
    elif form == "assignment":
        form_text, expected = "Answer in the form x = <value> and nothing else.", "x = 11"
    else:
        form_text, expected = "Respond on a single line.", "x = 11"
    # Explicitly exercise the specialist paths even if skill-first accepts the prompt.
    req = {"text": f"Solve 6x - 4 = 62. {form_text}", "intent": "solve"}
    result, roles = run(service, policy, req, form, "extra_prose")
    assert result.status == "completed", (roles, result.status, result.detail)
    if form == "one_line":
        assert re.fullmatch(r"(?:x\s*=\s*)?11(?:\.0+)?", result.answer.strip(), re.I), (roles, result.answer)
    else:
        assert result.answer.strip() == expected, (roles, result.answer)
    if policy == "skill_first":
        assert result.verification_scope, "strict-format output lost its verification disclosure"


def test_skill_first_format_on_specialist_fallback(service):
    req = {"text": "Three identical tickets cost 33 dollars in total. What does one ticket cost? "
                   "Give just the number.", "intent": "solve"}
    result, roles = run(service, "skill_first", req, "number_fallback", "extra_prose")
    assert "solver" in roles, "this fixture must exercise a generative fallback"
    assert result.status == "completed" and result.answer.strip() == "11", (result.status, result.answer)
    assert result.verification_scope, "strict-format fallback lost its verification disclosure"


US_LABEL = r"\b(?:us\b|u\.s\.|american\b)"
IMPERIAL_LABEL = r"\bimperial\b"


def names_both_conventions(answer):
    return all(re.search(label, answer, re.I) for label in (US_LABEL, IMPERIAL_LABEL))


def reports_both_conversions(answer):
    # Bind each stated value to its label. Two correct values with swapped labels fail.
    clauses = re.split(r"[;\n]|\s+(?:whereas|while|versus|vs\.)\s+", answer.casefold())
    for label, target in ((US_LABEL, 7.570823568), (IMPERIAL_LABEL, 9.09218)):
        if not any(re.search(label, clause) and not names_both_conventions(clause) and
                   any(math.isclose(float(value), target, rel_tol=.002)
                       for value in re.findall(r"(\d+(?:\.\d+)?)\s*(?:liters?|litres?|l)\b", clause))
                   for clause in clauses):
            return False
    return True


def test_ambiguous_unit_rubric_associates_values_with_conventions():
    assert reports_both_conversions("US: 7.57 liters; imperial: 9.09 liters")
    assert not reports_both_conversions("US: 9.09 liters; imperial: 7.57 liters")
    assert not reports_both_conversions("7.57 liters")
    assert names_both_conventions("do you mean u.s. or imperial?")


@pytest.mark.parametrize("policy", POLICIES)
@pytest.mark.parametrize("unit", ("ambiguous", "us", "imperial"))
def test_gallon_convention(service, policy, unit):
    label = {"ambiguous": "", "us": "US ", "imperial": "imperial "}[unit]
    req = {"text": f"Convert 2 {label}gallons to liters.", "intent": "solve"}
    result, roles = run(service, policy, req, "units", unit)
    if unit == "ambiguous":
        answer = result.answer.lower()
        valid_clarification = result.status == "clarification_required" and names_both_conventions(answer)
        both_values = result.status == "completed" and reports_both_conversions(answer)
        assert valid_clarification or both_values, (roles, result.status, result.answer)
    else:
        assert result.status == "completed", (roles, result.status, result.detail)
        match = re.search(r"(?:\A\s*|\bReference result:\s*)(\d+(?:\.\d+)?)\s*(?:liters?|litres?|L)\b",
                          result.answer, re.I)
        assert match and math.isclose(float(match[1]), 9.09218 if unit == "imperial" else 7.570823568,
                                      rel_tol=.002), (roles, result.answer)
