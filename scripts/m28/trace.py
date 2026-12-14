"""M28: worked execution traces through the real Service.turn (control and data flow). The MODEL IS SCRIPTED, so replies are placeholders: these traces show what the system decides and records, not how well it teaches.

    trace.py [--level m26|p1|p2|p3]  -> evidence/m28/traces_<level>.json and a readable summary on stdout
Scenarios: ordinary explanation; prerequisite-sensitive help; wrong answer; hint only; independent assessment and progression; switching course."""
from __future__ import annotations
import argparse, asyncio, json, os, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]
ap = argparse.ArgumentParser(); ap.add_argument("--level", default="m26", choices=["m26", "p1", "p2", "p3", "p4"]); A = ap.parse_args()
TMP = Path(tempfile.mkdtemp(prefix="m28tr_"))
os.environ.update(EDUMAS_MEMORY="1", EDUMAS_STATE_BACKEND="sqlite", EDUMAS_SQLITE_PATH=str(TMP / "t.sqlite"), EDUMAS_RETRIEVAL="local_alias", EDUMAS_MEMORY_INDEX="0", EDUMAS_HYBRID_EXTRACT="0", EDUMAS_HYBRID_PROFILE="0", EDUMAS_PEDAGOGY=A.level)
for k in ("EDUMAS_CONTROLLER_PLAN", "EDUMAS_ACADEMIC", "EDUMAS_ASSURANCE", "EDUMAS_QUESTION_FIRST"): os.environ.pop(k, None)
from edumas.auth import Principal
from edumas.config import Config
from edumas.edu.curriculum import Curriculum
from edumas.service import Service
from edumas.storage import Repo
from test_m22_pedagogy_pipeline import EduLLM

CUR = Curriculum.multi(); cfg = Config.load(); CONTROLS = {"memory": "m3", "escalation": "selective_nr", "semantic_index": False, "pedagogy": "p1p"}
KEEP = {"edu_extraction": ("intents", "ambiguous", "committed"), "edu_assessment": ("item", "correct", "assistance", "candidate_misconception"), "edu_plan": ("action", "hint_level", "prerequisite", "assess_item", "reasons", "withhold_answer"),
        "edu_state": ("states", "misconceptions"), "edu_template": ("action",), "edu_contract": ("replaced",), "edu_guard": ("note",)}


class Scenario:
    def __init__(self, name):
        llm = EduLLM(cfg, single="(scripted reply)"); path = TMP / f"{name}.sqlite"
        self.svc = Service(cfg=cfg, repo=Repo("sqlite", str(path)), ledger_path=path.with_suffix(".l.json")); self.svc.llm = llm; self.svc.exec.llm = llm
        self.pr = Principal("p", frozenset({name})); self.sid = self.svc.repo.create_session(); self.svc.memory.bind_session(self.sid, name, self.pr); self.name, self.turns = name, []

    async def say(self, text, course, concept=None, item=None, hints=0):
        edu = {"course": course, **({"concept": concept} if concept else {}), **({"item_id": item, "exposure": {"hints_used": hints, "solution_shown": False}} if item else {})}
        r = await self.svc.turn(self.sid, {"text": text, "edu": edu}, principal=self.pr, arm="A5", controls=CONTROLS)
        ev = {e["kind"]: e["data"] for e in self.svc.repo.events(r.run_id)}
        self.turns.append({"student": text, "course": course, "exercise_on_screen": item, "status": r.status, "model_calls": r.calls,
                           "events": {k: {f: ev[k].get(f) for f in fs} for k, fs in KEEP.items() if k in ev}, "reply": (r.answer or "")[:400]}); return r


async def main():
    out = {}
    s = Scenario("ordinary"); await s.say("Why does a heavier object not fall faster in a vacuum?", "phys101", "phy.kinematics"); out["1 ordinary explanation"] = s.turns
    s = Scenario("prereq"); lid = s.name
    for i, (it, ok) in enumerate((("I-N2", False), ("I-N3", False), ("I-N5", False))):      # three wrong answers on the prerequisite concept
        await s.say(f"I got {CUR.items[it].answer + 7:g}", "phys101", "phy.newton", it)
    await s.say("I can't see how to do this one, can you help?", "phys101", "phy.momentum", "I-M1"); out["2 prerequisite-sensitive help"] = s.turns[3:]
    s = Scenario("wrong"); await s.say("my answer is 96 m/s^2 because I multiplied the mass by the force", "phys101", "phy.newton", "P-N2"); out["3 wrong answer"] = s.turns
    s = Scenario("hintonly"); await s.say("Give me a hint only, please don't tell me the answer", "calc101", "calc.power_rule", "C-P1"); out["4 hint only"] = s.turns
    s = Scenario("progress")
    it = "C-P1"; await s.say("can I get a hint?", "calc101", "calc.power_rule", it); await s.say(f"I got {CUR.items[it].answer:g}", "calc101", "calc.power_rule", it, hints=1)
    await s.say("another one please", "calc101", "calc.power_rule"); out["5 assessment and progression"] = s.turns
    s = Scenario("courses"); await s.say("in calculus I like analogies from everyday life", "calc101", "calc.power_rule"); await s.say("could you help me with this exercise?", "phys101", "phy.newton", "P-N2")
    await s.say("could you help me with this exercise?", "calc101", "calc.power_rule", "C-P1"); out["6 switching course"] = s.turns
    (ROOT / "evidence" / "m28" / f"traces_{A.level}.json").write_text(json.dumps(out, indent=1, default=str))
    for name, turns in out.items():
        print("\n###", name)
        for t in turns:
            p = t["events"].get("edu_plan", {}); print(f"  student: {t['student']!r} [{t['course']}, exercise={t['exercise_on_screen']}]\n    intents={t['events'].get('edu_extraction', {}).get('intents')} -> action={p.get('action')} level={p.get('hint_level')} prereq={p.get('prerequisite')} offer={p.get('assess_item')} reasons={p.get('reasons')}\n    calls={t['model_calls']} status={t['status']}")

asyncio.run(main())
