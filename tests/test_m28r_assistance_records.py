"""M28-R: the progress record distinguishes an independent from an assisted attempt, correct or not.

The real-browser run of M28-F failed one check, `mechanics_wrong_answer_recorded`, which expected `independent - incorrect` after the script had asked for a nudge on the same exercise. The product had recorded
`hinted - incorrect`, which is right. This offline regression pins all four combinations end to end through Service.turn (scripted model): a hint turn first (or not), the exposure the application sends taken from the
SERVER's pending state, then a correct or a wrong answer; the evidence record and the label the Streamlit panel builds (`item - assistance - outcome`, demo/tutor/streamlit_app.py) are checked."""
import asyncio
import pytest
from test_m22_pedagogy_pipeline import EduLLM
from test_m28_1 import env, CTL, CUR, wrong_value      # noqa: F401  (env is a fixture)
from edumas.auth import Principal
from edumas.config import Config
from edumas.service import Service
from edumas.storage import Repo

ITEM = "C-P4"


def attempt(env, monkeypatch, name, helped: bool, correct: bool):
    monkeypatch.delenv("EDUMAS_PEDAGOGY", raising=False)
    cfg = Config.load(); path = env / f"{name}.sqlite"
    svc = Service(cfg=cfg, repo=Repo("sqlite", str(path)), ledger_path=path.with_suffix(".l.json")); llm = EduLLM(cfg, single="(scripted)"); svc.llm = llm; svc.exec.llm = llm
    pr = Principal("p", frozenset({name})); sid = svc.repo.create_session(); svc.memory.bind_session(sid, name, pr)
    prof = svc._edu_for("calc101")[2]

    def say(text):
        pend = prof.pending(name, sid, pr)      # what the application reads before it sends the next message
        e = {"course": "calc101", "concept": "calc.power_rule", "item_id": ITEM, "exposure": {"hints_used": pend["hints_used"], "solution_shown": pend["solution_shown"]} if pend else {"hints_used": 0, "solution_shown": False}}
        return asyncio.run(svc.turn(sid, {"text": text, "edu": e}, principal=pr, arm="A5", controls=CTL))

    if helped: say("can I get a hint?")
    pend = prof.pending(name, sid, pr); shown = pend["hints_used"] if pend else 0
    value = CUR.items[ITEM].answer if correct else wrong_value(ITEM)[0]
    say(f"I got {value:g}")
    ev = [x for c in prof.profile(name, session_id=sid, actor=pr)["concepts"] for x in c["evidence"] if x["item"] == ITEM and x["kind"] == "attempt"]
    return shown, ev


@pytest.mark.parametrize("helped,correct,assistance,outcome", [(False, False, "independent", "incorrect"), (True, False, "hinted", "incorrect"), (False, True, "independent", "correct"), (True, True, "hinted", "correct")])
def test_the_record_tells_independent_and_assisted_attempts_apart(env, monkeypatch, helped, correct, assistance, outcome):
    shown, ev = attempt(env, monkeypatch, f"a{int(helped)}{int(correct)}", helped, correct)
    assert (shown >= 1) == helped, "the server's pending state must show the hint that was given"
    assert len(ev) == 1, ev
    assert (ev[0]["assistance"], ev[0]["outcome"]) == (assistance, outcome)
    label = f"{ev[0]['item']} - {ev[0]['assistance']} - {ev[0]['outcome']}"      # the caption the Streamlit progress panel shows
    assert label == f"{ITEM} - {assistance} - {outcome}"
