"""M26: a durable educational turn must never publish a reply built on learner data that changed after the turn was accepted, even when the change ADDS data the plan never cited
(reproduced 2026-12-10: a preference corrected while the turn waited for a worker was ignored, with zero replans). Real app path, scripted provider."""
import asyncio, json, time
from test_m23_durable import estack, submit, run, q, LEARNER, PR, Provider      # noqa: F401


class Spy(Provider):
    def __init__(self, **kw): super().__init__(**kw); self.prompts = []
    async def __call__(self, request):
        if not request.url.path.endswith("embeddings"): self.prompts.append(" ".join(m["content"] for m in json.loads(request.content)["messages"]))
        return await super().__call__(request)


def says(text, style):
    """The prompt names the learner's style: 'style = X' in the M26 context, 'LEARNER'S PREFERRED STYLE: <words>' in the M28 contract."""
    from edumas.edu.context import STYLE_TEXT
    return f"style = {style}" in text or f"PREFERRED STYLE: {STYLE_TEXT[style]}" in text


def prefer(st, value, ago=0.0):
    return st.svc._ensure_profile().correct_preference(LEARNER, "pref.style", value, time.time() - ago, PR)


def replans(st, w): return q(st, "SELECT replans FROM edu_accept WHERE run_id=?", w["run_id"])[0][0]


def test_new_preference_added_while_the_turn_waits_is_used(estack):
    p = Spy(); st = estack(p); w = submit(st, "I'm stuck, can I get a hint?", item="I-N2", key="k1")
    prefer(st, "analogy")
    assert run(st, w)["status"] == "completed" and replans(st, w) == 1
    assert says(p.prompts[0], "analogy")


def test_changed_preference_while_the_turn_waits_replaces_the_old_one(estack):
    p = Spy(); st = estack(p); prefer(st, "example", ago=10); w = submit(st, "I'm stuck, can I get a hint?", item="I-N2", key="k1")
    prefer(st, "analogy")
    assert run(st, w)["status"] == "completed"
    assert says(p.prompts[0], "analogy") and not says(p.prompts[0], "example")


def test_preference_changed_during_generation_is_not_published_stale(estack):
    p = Spy(block_at=1); st = estack(p); prefer(st, "example", ago=10); w = submit(st, "I'm stuck, can I get a hint?", item="I-N2", key="k1")
    async def go():
        t = asyncio.ensure_future(st.rt.execute(st.rt.acquire("w1", w["wf_id"]))); await asyncio.sleep(0.3); assert len(p.calls) == 1
        prefer(st, "analogy"); p.gate.set(); return await t
    r = asyncio.run(go())
    assert r["status"] == "completed" and replans(st, w) == 1      # the stale generation was rejected and regenerated (its calls stay counted)
    assert says(p.prompts[0], "example") and any(says(x, "analogy") for x in p.prompts[1:]) and not says(p.prompts[-1], "example")
    assert q(st, "SELECT COUNT(*) FROM edu_strategy WHERE status='delivered'")[0][0] == 1


def test_unchanged_learner_state_costs_nothing(estack):
    p = Spy(); st = estack(p); prefer(st, "analogy", ago=10); w = submit(st, "I'm stuck, can I get a hint?", item="I-N2", key="k1")
    assert run(st, w)["status"] == "completed" and replans(st, w) == 0      # one generation pass; no extra model work


def test_another_learners_change_does_not_trigger_a_replan(estack):
    from edumas.auth import Principal
    p = Spy(); st = estack(p); w = submit(st, "I'm stuck, can I get a hint?", item="I-N2", key="k1")
    other = Principal("o", frozenset({"L_other"})); sid = st.repo.create_session(); st.svc.memory.bind_session(sid, "L_other", other)
    st.svc._ensure_profile().correct_preference("L_other", "pref.style", "analogy", time.time(), other)
    assert run(st, w)["status"] == "completed" and replans(st, w) == 0
