"""M6.2: selective recovery must not hand the independent verifier (or a non-rejected dependent) a 'previous attempt rejected' message."""
import asyncio
from conftest import REQ
from edumas.faults import FaultPlan
from edumas.workflows import build


def _run(env, policy):
    rec = []
    orig = env.llm.chat
    async def spy(messages, budget, **kw):
        sysm = messages[0]["content"]
        role = "solver" if "Domain Solver" in sysm else "diagnostic" if "Diagnostic" in sysm else "teaching" if "Teaching agent" in sysm else "verifier" if "Verifier" in sysm else "x"
        rec.append((role, messages[-1]["content"], kw.get("temperature"), (kw.get("meta") or {}).get("purpose")))
        return await orig(messages, budget, **kw)
    env.llm.chat = spy
    sid = env.repo.create_session()
    res = asyncio.run(env.make(FaultPlan("late_invalidation", "solver")).run(build("TUTOR"), REQ, sid, policy, "compiled", max_calls=14))
    return res, rec


def test_selective_dependents_get_neutral_note_and_verifier_none(env):
    res, rec = _run(env, "selective")
    assert res.status == "completed" and res.recoveries[0]["mode"] == "selective"
    ver = [r for r in rec if r[0] == "verifier"]
    assert ver and all("REJECTED" not in r[1] and "UPSTREAM" not in r[1] and "upstream input" not in r[1] and r[2] == 0.0 for r in ver)
    teach = [r for r in rec if r[0] == "teaching"]
    assert len(teach) == 2 and "upstream input was replaced" in teach[1][1] and "REJECTED" not in teach[1][1] and teach[1][2] == 0.0 and teach[1][3] == "upstream_regen"
    assert "final numeric result" not in teach[1][1]
    sol = [r for r in rec if r[0] == "solver"]
    assert "PREVIOUS ATTEMPT REJECTED" in sol[-1][1] and sol[-1][2] == 0.2   # culprit still gets the specific rejection feedback


def test_full_restart_unchanged(env):
    res, rec = _run(env, "full")
    assert res.status == "completed" and res.recoveries[0]["mode"] == "full_restart"
    assert all("upstream input was replaced" not in r[1] for r in rec)


def test_executor_never_replays_another_sessions_run(env):
    """Release-blocking: a duplicate idempotency key owned by ANOTHER session must not return that session's answer (race window / non-API callers)."""
    sa, sb = env.repo.create_session(), env.repo.create_session()
    ra = asyncio.run(env.make().run(build("TUTOR"), {**REQ, "text": REQ["text"] + " SECRET-A"}, sa, key="k-iso"))
    assert ra.status == "completed" and ra.answer
    rb = asyncio.run(env.make().run(build("TUTOR"), REQ, sb, key="k-iso"))
    assert rb.status == "failed" and rb.answer == "" and rb.run_id != ra.run_id and "another session" in rb.detail
    assert env.repo.session_version(sb) == 0 and env.repo.history(sb) == []
    ra2 = asyncio.run(env.make().run(build("TUTOR"), REQ, sa, key="k-iso"))   # same session still replays
    assert ra2.run_id == ra.run_id and ra2.answer == ra.answer


def test_executor_duplicate_in_flight_has_no_answer(env):
    s = env.repo.create_session()
    env.repo.start_run("run_inflight", s, "TUTOR", "p", "k-fl")
    r = asyncio.run(env.make().run(build("TUTOR"), REQ, s, key="k-fl"))
    assert r.status == "failed" and r.answer == "" and "in flight" in r.detail
