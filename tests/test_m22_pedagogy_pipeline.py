"""M22 pipeline: structured attempt -> deterministic grade -> observation -> plan -> context -> response guard, for P0/P1/P2 with a scripted model (no inference)."""
import asyncio, json, uuid, time
import pytest
from conftest import FakeLLM
from edumas.auth import Principal
from test_m12_memory_budget_receipt import make

LEARNER = "L_edu"; PR = Principal("p", frozenset({LEARNER, "L_other"}))


class EduLLM(FakeLLM):
    """Scripted roles: single (Solution), teaching (Intervention), diagnostic (Diagnosis). Records every prompt."""
    def __init__(self, cfg, single="Think about what is changing.", teaching=("Look at how the velocity changes.",), diag=None):
        super().__init__(cfg); self.single, self.teaching, self.diag, self.prompts, self.roles, self.tn = single, list(teaching), diag, [], [], 0
    async def chat(self, messages, budget, **kw):
        sysm = messages[0]["content"]; user = " ".join(m["content"] for m in messages[1:])
        role = "teaching" if "Teaching agent" in sysm else ("diagnostic" if "Diagnostic agent" in sysm else ("single" if "single expert" in sysm else "other"))
        if role == "other": return await super().chat(messages, budget, **kw)
        budget.take_call(); budget.attempt_log.append({"attempt_id": "e_" + uuid.uuid4().hex[:10], **(kw.get("meta") or {}), "status": "ok", "usage_known": True, "prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15, "latency_s": 0.0, "t_start": time.time(), "t_end": time.time()})
        self.prompts.append(user); self.roles.append(role)
        if role == "single": art = {"steps": [], "checkable_expression": None, "numeric_value": None, "units": None, "final_answer": "", "diagnosis": None, "response_text": self.single}
        elif role == "teaching": art = {"mode": "hint", "text": self.teaching[min(self.tn, len(self.teaching) - 1)], "concept_refs": [], "follow_up": None}; self.tn += 1
        else: art = self.diag or {"evidence": [], "misconception": None, "predicted_error": None, "uncertainty": "high", "needs_clarification": True}
        return {"text": json.dumps({"action": "complete", "artifact": art}), "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}, "latency": 0.0, "finish": "stop"}


def start(monkeypatch, tmp_path, llm_kw=None, arm="p1"):
    svc = make(monkeypatch, tmp_path); svc.llm = svc.exec.llm = EduLLM(svc.cfg, **(llm_kw or {}))
    sid = svc.repo.create_session(); svc.memory.bind_session(sid, LEARNER, PR)
    return svc, sid, {"memory": "m3", "escalation": "selective_nr", "pedagogy": arm}


def turn(svc, sid, ctl, text, attempt=None, **extra):
    req = {"text": text, "intent": "check", **extra}
    if attempt is not None: req["edu"] = {"attempt": attempt}
    return asyncio.run(svc.turn(sid, req, principal=PR, arm="A5", controls=ctl))


def obs(svc): return svc.repo.q("SELECT item_id, outcome, assistance, misconception_id, source_event_id FROM edu_observations WHERE learner_id=? ORDER BY observed_at", (LEARNER,))


def test_p1_records_observation_plans_and_links_the_turn_event(monkeypatch, tmp_path):
    svc, sid, ctl = start(monkeypatch, tmp_path)
    r = turn(svc, sid, ctl, "My answer to the cart question is 3 m/s^2.", {"item_id": "I-K1", "answer": 3, "assistance": "independent", "key": "t1"})
    assert r.status == "completed" and obs(svc)[0][:4] == ("I-K1", "incorrect", "independent", "mc.vel_accel") and obs(svc)[0][4] is not None
    ev = {e["kind"]: e["data"] for e in svc.repo.events(r.run_id)}
    assert ev["edu_plan"]["action"] == "socratic_question" and ev["edu_plan"]["ambiguity"] == "single_observation" and ev["edu_assessment"]["candidate_misconception"] == "mc.vel_accel"
    p = svc.llm.prompts[0]; assert "LEARNER STATE" in p and "INSTRUCTIONAL PLAN" in p and "CURRICULUM" in p and "Reference answer (PRIVATE" in p


def test_p0_gets_curriculum_and_pedagogy_but_no_state_plan_or_observation(monkeypatch, tmp_path):
    svc, sid, ctl = start(monkeypatch, tmp_path, arm="p0")
    turn(svc, sid, ctl, "My answer to the cart question is 3 m/s^2.", {"item_id": "I-K1", "answer": 3, "key": "t1"})
    p = svc.llm.prompts[0]; assert "CURRICULUM" in p and "[PEDAGOGY]" in p and "LEARNER STATE" not in p and "INSTRUCTIONAL PLAN" not in p and obs(svc) == []


def test_duplicate_delivery_does_not_double_count(monkeypatch, tmp_path):
    svc, sid, ctl = start(monkeypatch, tmp_path)
    a = {"item_id": "I-K1", "answer": 3, "assistance": "independent", "key": "same"}
    turn(svc, sid, ctl, "First delivery of my answer 3.", a); turn(svc, sid, ctl, "Retry delivery of my answer 3.", a)
    assert len(obs(svc)) == 1


def test_p1_guard_removes_a_leaked_final_value(monkeypatch, tmp_path):
    leak = "Think about what changes. The acceleration is 0 m/s^2 because the velocity is constant. Which quantity is actually changing?"
    svc, sid, ctl = start(monkeypatch, tmp_path, {"single": leak})
    r = turn(svc, sid, ctl, "My answer to the cart question is 3 m/s^2.", {"item_id": "I-K1", "answer": 3, "key": "t1"})
    assert "0 m/s" not in r.answer and any(e["kind"] == "edu_guard" for e in svc.repo.events(r.run_id))


def test_p2_teaching_leak_is_retried_then_replaced_by_expert_text(monkeypatch, tmp_path):
    svc, sid, ctl = start(monkeypatch, tmp_path, {"teaching": ("So the answer is 0 m/s^2.", "It is zero, 0 m/s^2.")}, arm="p2")
    turn(svc, sid, ctl, "I got 20 m/s^2 for the car question.", {"item_id": "I-K2", "answer": 20, "key": "a"}); n0 = svc.llm.roles.count("teaching")
    r = turn(svc, sid, ctl, "My answer to the cart question is 3.", {"item_id": "I-K1", "answer": 3, "key": "b"})
    info = next(e["data"] for e in svc.repo.events(r.run_id) if e["kind"] == "edu_specialists")
    assert info["teaching_attempts"] == 2 and info["teaching_accepted"] is False and info["guard"] == "expert_fallback" and "walk me through" in r.answer.lower() and svc.llm.roles.count("teaching") - n0 == 2


def test_p2_accepts_a_clean_teaching_draft_and_skips_the_single_call(monkeypatch, tmp_path):
    svc, sid, ctl = start(monkeypatch, tmp_path, {"teaching": ("Compare the velocity at two different moments: does it change?",)}, arm="p2")
    r = turn(svc, sid, ctl, "I got 20 m/s^2 for the car question.", {"item_id": "I-K2", "answer": 20, "key": "a"})
    assert "Compare the velocity" in r.answer and svc.llm.roles == ["teaching"] and next(e["data"] for e in svc.repo.events(r.run_id) if e["kind"] == "edu_specialists")["teaching_accepted"] is True


def test_p2_does_not_activate_specialists_for_an_assessment_action(monkeypatch, tmp_path):
    svc, sid, ctl = start(monkeypatch, tmp_path, {"single": "Thanks. Please try this one on your own: a ball moves steadily."}, arm="p2")
    r = turn(svc, sid, ctl, "I answered 4 m/s^2 for the car question.", {"item_id": "I-K2", "answer": 4, "key": "a"})
    plan = next(e["data"] for e in svc.repo.events(r.run_id) if e["kind"] == "edu_plan")
    assert plan["action"] == "independent_assessment" and "teaching" in plan["not_activated"] and svc.llm.roles == ["single"]


def test_learners_do_not_share_state(monkeypatch, tmp_path):
    svc, sid, ctl = start(monkeypatch, tmp_path); other = svc.repo.create_session(); svc.memory.bind_session(other, "L_other", PR)
    turn(svc, sid, ctl, "My answer to the cart question is 3.", {"item_id": "I-K1", "answer": 3, "key": "x"})
    cur, edu = svc._ensure_edu(); assert edu.estimate("L_other", "phy.kinematics", actor=PR)["state"] == "unassessed" and edu.estimate(LEARNER, "phy.kinematics", actor=PR)["state"] == "insufficient_evidence"


def test_assessment_with_no_unused_item_never_asks_the_model_to_invent_one(monkeypatch, tmp_path):
    """EDU-D1 finding: with no unused item the plan must say 'check again later', never '(none available)'."""
    svc, sid, ctl = start(monkeypatch, tmp_path, {"single": "Nice work. I will check this again with you next time."}, arm="p1")
    turn(svc, sid, ctl, "My answer is 48 for the cart question.", {"item_id": "I-N5", "answer": 48, "key": "a"})
    r = turn(svc, sid, ctl, "I got there after the tutor's help: 3.", {"item_id": "I-N5", "answer": 3, "assistance": "hinted", "hints_used": 1, "key": "b"})
    p = svc.llm.prompts[-1]; assert "(none available)" not in p and "Do NOT give a new problem" in p and "check this again independently later" in p
    plan = next(e["data"] for e in svc.repo.events(r.run_id) if e["kind"] == "edu_plan"); assert plan["action"] == "independent_assessment" and plan["followup"] == "retest_same_item_later"


def test_p2_teaching_follow_up_that_repeats_the_text_is_not_appended(monkeypatch, tmp_path):
    svc, sid, ctl = start(monkeypatch, tmp_path, {"teaching": ("Which law relates net force, mass and acceleration?",)}, arm="p2")
    llm = svc.llm; orig = llm.chat
    async def chat(messages, budget, **kw):
        out = await orig(messages, budget, **kw)
        if "Teaching agent" in messages[0]["content"]:
            d = json.loads(out["text"]); d["artifact"]["follow_up"] = "Which law relates net force, mass and acceleration?"; out["text"] = json.dumps(d)
        return out
    llm.chat = chat
    r = turn(svc, sid, ctl, "My answer is 48.", {"item_id": "I-N5", "answer": 48, "key": "a"})
    assert r.answer.lower().count("which law relates") == 1
