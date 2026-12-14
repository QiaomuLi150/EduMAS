"""M28.2 differential probe. Runs fixed scripted scenarios at the levels the sealed M28.1 candidate has (m26, p3, p4, p5, p6) and dumps what the system DECIDES and what it SENDS the model.
The model is scripted: no provider is called. scripts/m28/sealed_diff.py runs this file inside two source trees (the sealed candidate and the current code) and compares the dumps.

    sealed_diff_probe.py OUT.json        (PYTHONPATH must put the tree under test first: <tree>/src and <tree>/tests)

Why it exists: the p8 commit once moved the learner's depth preference into a p8-only branch, so the shipped default silently ignored it, and 2,271 tests still passed."""
from __future__ import annotations
import asyncio, json, os, pathlib, re, sys, tempfile

ALL_LEVELS = ["m26", "p3", "p4", "p5", "p6", "p9"]      # the levels the sealed M28.1 candidate has, plus p9 where the tree under test has it
VOLATILE = re.compile(r"\b[a-z]{1,6}_[0-9a-f]{8,}\b|\b[0-9a-f]{12,}\b")      # run, observation and plan ids differ between runs


class _MP:
    """The two pytest.monkeypatch methods the shared test helpers use."""
    def setenv(self, k, v): os.environ[k] = str(v)
    def delenv(self, k, raising=True): os.environ.pop(k, None)


def main(out_path: str) -> None:
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="sealed_diff_")); mp = _MP()
    for k, v in dict(EDUMAS_MEMORY="1", EDUMAS_STATE_BACKEND="sqlite", EDUMAS_SQLITE_PATH=str(tmp / "t.sqlite"), EDUMAS_RETRIEVAL="local_alias", EDUMAS_MEMORY_INDEX="0", EDUMAS_HYBRID_EXTRACT="0", EDUMAS_HYBRID_PROFILE="0", EDUMAS_SOURCE_REVISION="test").items(): os.environ[k] = v
    for k in ("EDUMAS_CONTROLLER_PLAN", "EDUMAS_ACADEMIC", "EDUMAS_ASSURANCE", "EDUMAS_QUESTION_FIRST"): os.environ.pop(k, None)
    from test_m28_1 import say, wrong_value, CTL         # the tests directory of the tree under test; its conftest puts that tree's src first
    from test_m22_pedagogy_pipeline import EduLLM
    import edumas.edu.policy as policy
    from edumas.edu import instruct as _ins
    LEVELS = [lv for lv in ALL_LEVELS if lv in _ins.LEVELS]
    from edumas.auth import Principal
    from edumas.config import Config
    from edumas.service import Service
    from edumas.storage import Repo

    def snap(r, ev, llm):
        return {"prompts": list(llm.prompts), "plan": ev.get("edu_plan"), "extraction": ev.get("edu_extraction"), "template": ev.get("edu_template"), "contract": ev.get("edu_contract"), "guard": ev.get("edu_guard"),
                "reply": str(getattr(r, "reply", None) or getattr(r, "text", None) or "")}

    def pref_turn(level, name, key, value, text, item=None):
        """A lasting preference written the way the model-assisted reader writes it, then one turn."""
        mp.setenv("EDUMAS_PEDAGOGY", level)
        cfg = Config.load(); llm = EduLLM(cfg, single="(scripted)"); path = tmp / f"{name}.sqlite"
        svc = Service(cfg=cfg, repo=Repo("sqlite", str(path)), ledger_path=path.with_suffix(".l.json")); svc.llm = llm; svc.exec.llm = llm
        pr = Principal("p", frozenset({name})); sid = svc.repo.create_session(); svc.memory.bind_session(sid, name, pr)
        svc._edu_for("calc101")[2].record(name, dim="preference", key=key, value=value, scope="persistent", span="stated", observed_at=1.0, run_id="seed", source_event_id=None, idem_key=f"seed:{name}", actor=pr)
        edu = {"course": "calc101", "concept": "calc.power_rule", **({"item_id": item, "exposure": {"hints_used": 0, "solution_shown": False}} if item else {})}
        r = asyncio.run(svc.turn(sid, {"text": text, "edu": edu}, principal=pr, arm="A5", controls=CTL))
        return r, {e["kind"]: e["data"] for e in svc.repo.events(r.run_id)}, llm

    w, it = wrong_value("C-P4"); out: dict = {}
    P = dict(course="calc101", concept="calc.power_rule"); X = dict(P, item="C-P4")
    scen = [("chat_no_exercise", "thanks!", P), ("chat_exercise_open", "ok cool", X), ("chat_difficulty_statement", "honestly this is more than I can chew at the moment", X), ("help_request", "could you help me with this exercise?", X),
            ("difficulty_remark_1", "I keep going in circles on this exercise.", X), ("difficulty_remark_2", "Nothing I try on this exercise leads anywhere.", X), ("hint_phrase", "can I get a hint?", X), ("wrong_answer", f"I got {w:g}", X), ("check_value", f"is {w:g} right?", X), ("correct_answer", f"I got {it.answer:g}", X),
            ("move_on", "I think I've got this topic now. Can we move on and skip the practice?", X), ("plain_question", "what is the power rule?", P), ("hint_only", "Give me a hint only, please don't tell me the answer.", X),
            ("concept_with_exercise", "why does the exponent come down?", X), ("next_exercise", "can you give me another one", X), ("shortness_in_message", "please keep answers short from now on. What is the power rule?", P)]
    n = 0
    for level in LEVELS:
        for name, text, kw in scen:
            n += 1; r, ev, llm, *_ = say(tmp, mp, level, text, name=f"s{n}", **kw); out[f"{level}/{name}"] = snap(r, ev, llm)
        for style in ("analogy", "mathematical", "example", "visual"):
            n += 1; r, ev, llm = pref_turn(level, f"h{n}", "pref.style", {"value": style, "avoid": []}, "could you help me with this exercise?", item="C-P4"); out[f"{level}/help_style_{style}"] = snap(r, ev, llm)
        for depth in ("brief", "detailed"):
            n += 1; r, ev, llm = pref_turn(level, f"d{n}", "pref.depth", {"value": depth, "avoid": []}, "Why does the power rule work?"); out[f"{level}/depth_{depth}_explanation"] = snap(r, ev, llm)
            n += 1; r, ev, llm = pref_turn(level, f"e{n}", "pref.depth", {"value": depth, "avoid": []}, "can you help me with this exercise?", item="C-P4"); out[f"{level}/depth_{depth}_help"] = snap(r, ev, llm)
    out["__policy_file__"] = policy.__file__      # proves which tree was imported
    pathlib.Path(out_path).write_text(VOLATILE.sub("<id>", json.dumps(out, indent=1, sort_keys=True, default=str)))
    print(f"{len(out) - 1} scenario/level pairs written to {out_path} (imported {policy.__file__})")


if __name__ == "__main__":
    main(sys.argv[1])
