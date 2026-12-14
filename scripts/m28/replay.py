"""M28 P0: replay archived educational cases through the real controller with a SCRIPTED model (no inference), to see what the system decided and why.

    replay.py [--force-intent]    -> evidence/m28/replay_{m26i,m27i}[_forced].json

--reference-history records every history answer from its reference record (correct learner state), instead of reading it from the text.
--force-intent is the counterfactual: the reference intent (help request = hint) is injected for help-type cases, everything else unchanged, to test whether a correct upstream reading would change the instructional action.
Learner histories are written with the rule extractor only (the archived runs also had the hybrid extractor); the archived action is reported beside the replayed one so any divergence is visible."""
from __future__ import annotations
import argparse, asyncio, json, os, sqlite3, sys, tempfile, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]
ap = argparse.ArgumentParser(); ap.add_argument("--force-intent", action="store_true"); ap.add_argument("--reference-history", action="store_true"); A = ap.parse_args()
TMP = Path(tempfile.mkdtemp(prefix="m28rp_"))
os.environ.update(EDUMAS_MEMORY="1", EDUMAS_STATE_BACKEND="sqlite", EDUMAS_SQLITE_PATH=str(TMP / "master.sqlite"), EDUMAS_RETRIEVAL="local_alias", EDUMAS_MEMORY_INDEX="0", EDUMAS_HYBRID_EXTRACT="0", EDUMAS_HYBRID_PROFILE="0")
for k in ("EDUMAS_CONTROLLER_PLAN", "EDUMAS_ACADEMIC", "EDUMAS_ASSURANCE", "EDUMAS_QUESTION_FIRST"): os.environ.pop(k, None)
from edumas.auth import Principal
from edumas.bench import m26i, m27i
from edumas.config import Config
from edumas.edu import natural
from edumas.service import Service
from edumas.storage import Repo
from test_m22_pedagogy_pipeline import EduLLM

cfg = Config.load(); CONTROLS = {"memory": "m3", "escalation": "selective_nr", "semantic_index": False}
HELP_GROUPS = ("help", "prerequisite", "course_context")


def service(path):
    llm = EduLLM(cfg, single="Think about the key idea first. What do you get?")
    s = Service(cfg=cfg, repo=Repo("sqlite", str(path)), ledger_path=path.with_suffix(".ledger.json")); s.llm = llm; s.exec.llm = llm; return s


def session(svc, lid):
    pr = Principal("p_" + lid, frozenset({lid})); sid = svc.repo.create_session(); svc.memory.bind_session(sid, lid, pr); return sid, pr


async def replay(name, contexts, learners):
    master = service(TMP / f"{name}.sqlite"); now = time.time()
    for key, learner in learners.items():
        lid = f"i_{key}"; sid, pr = session(master, lid)
        for t in learner["turns"]:
            p = t["pending"]; run_id = f"h-{lid}-{t['i']}"
            master._m23_commit(lid, sid, t["text"], {k: p[k] for k in ("item_id", "concept", "hints_used", "solution_shown")} if p else None, now - (len(learner["turns"]) - t["i"]) * 60, run_id, run_id, pr, course=t["course"],
                               structured=({"item_id": p["item_id"], "answer": p["value"], "assistance": "hinted" if p["hints_used"] else "independent", "hints_used": p["hints_used"], "reasoning": "", "key": None} if p and A.reference_history else None))
    out = []
    for n, c in enumerate(contexts):
        group = c.get("group") or c.get("stratum"); copy = TMP / f"{name}_{n}.sqlite"
        src, dst = sqlite3.connect(TMP / f"{name}.sqlite"), sqlite3.connect(copy); src.backup(dst); src.close(); dst.close()
        svc = service(copy); lid = f"i_{c['learner']}" if c["learner"] else f"n_{c['cid']}"; sid, pr = session(svc, lid)
        original = natural.extract
        if A.force_intent and group in HELP_GROUPS:
            def forced(*a, _o=original, **k):
                ex = _o(*a, **k); ex.intents["hint"] = True; return ex
            natural.extract = forced
        try:
            r = await svc.turn(sid, {"text": c["message"], "edu": {"course": c["course"], **c["edu"]}}, principal=pr, arm="A5", controls={**CONTROLS, "pedagogy": "p1p"})
        finally: natural.extract = original
        ev = {e["kind"]: e["data"] for e in svc.repo.events(r.run_id)}
        plan, ex = ev.get("edu_plan") or {}, ev.get("edu_extraction") or {}
        out.append({"cid": c["cid"], "group": group, "message": c["message"][:300], "status": r.status, "intents": {k: v for k, v in (ex.get("intents") or {}).items() if v}, "ambiguous": [a["kind"] for a in ex.get("ambiguous") or []],
                    "action": plan.get("action"), "hint_level": plan.get("hint_level"), "reasons": plan.get("reasons"), "concept": plan.get("concept"), "item": plan.get("item_id"), "prerequisite": plan.get("prerequisite"),
                    "state": (plan.get("state_summary") or {}).get("state"), "evidenced_gaps": (plan.get("state_summary") or {}).get("prerequisite_gaps"), "gap_expected": c["check"].get("gap"), "prereq_expected": c["check"].get("prereq"), "shown": c["check"].get("shown")})
    suffix = ("_forced" if A.force_intent else "") + ("_refhist" if A.reference_history else "") + ("_" + os.environ["EDUMAS_PEDAGOGY"] if os.environ.get("EDUMAS_PEDAGOGY") else "")
    (ROOT / "evidence" / "m28" / f"replay_{name}{suffix}.json").write_text(json.dumps(out, indent=1))
    return out


async def main():
    for name, (contexts, learners) in (("m27i", m27i.build()), ("m26i", m26i.build("test"))):
        rows = await replay(name, contexts, learners)
        print("=====", name, "forced" if A.force_intent else "as shipped", "reference history" if A.reference_history else "")
        for x in rows:
            if x["group"] in HELP_GROUPS + ("move_on",):
                print(f"{x['cid']:22} {str(x['action']):24} hint={x['intents'].get('hint', False)!s:5} gaps={x['evidenced_gaps']} want_gap={x['gap_expected']} | {x['message'][:60]!r}")

asyncio.run(main())
