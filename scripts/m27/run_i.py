"""M27 experiment C operator: B0 (frozen M26) / B1 (grounded AI-profile tutor) / E (final EduMAS) through the product's own Service.turn, plus three complete learning workflows for E.

    run_i.py dry|rehearse|live --academic k1 --assurance det

Each learner history is ingested ONCE through the product's write path; every arm then runs on its own copy of that database, so no arm's turn can change what another sees.
Serial under the shared slot lock. Ceilings: scripts/m27/meter.py, campaign I. rehearse uses development cases only."""
from __future__ import annotations
import argparse, asyncio, fcntl, json, os, sqlite3, subprocess, sys, tempfile, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts" / "m27"), str(ROOT / "tests")]
ap = argparse.ArgumentParser(); ap.add_argument("mode", choices=["dry", "rehearse", "live"]); ap.add_argument("--academic", required=True, choices=["k0", "k1", "k2"]); ap.add_argument("--assurance", required=True, choices=["off", "det", "always", "selective"]); ap.add_argument("--limit", type=int)
A = ap.parse_args()
assert not (A.limit and A.mode == "live"), "the test run is never partial by choice"
TMP = Path(tempfile.mkdtemp(prefix="m27i_"))
os.environ.update(EDUMAS_MEMORY="1", EDUMAS_STATE_BACKEND="sqlite", EDUMAS_SQLITE_PATH=str(TMP / "master.sqlite"), EDUMAS_RETRIEVAL="local_alias", EDUMAS_MEMORY_INDEX="0")
for k in ("EDUMAS_HYBRID_EXTRACT", "EDUMAS_HYBRID_PROFILE", "EDUMAS_CONTROLLER_PLAN", "EDUMAS_UTILITY_BUDGET", "EDUMAS_ACADEMIC", "EDUMAS_ASSURANCE", "EDUMAS_QUESTION_FIRST"): os.environ.pop(k, None)
from edumas.auth import Principal
from edumas.bench import m26i, m26p, m27i, m27k
from edumas.config import Config
from edumas.edu import academic
from edumas.inference import LLM, Ledger, RequestBudget
from edumas.service import Service
from edumas.storage import Repo
from meter import CEIL, Meter

OUTPUT_CAP = 900
CONTROLS = {"memory": "m3", "escalation": "selective_nr", "semantic_index": False}


def settings(arm):
    if arm == "B0": return {"EDUMAS_ACADEMIC": "k0", "EDUMAS_ASSURANCE": "off", "EDUMAS_QUESTION_FIRST": "0"}      # the frozen M26 behaviour
    return {"EDUMAS_ACADEMIC": A.academic, "EDUMAS_ASSURANCE": A.assurance, "EDUMAS_QUESTION_FIRST": "1"}


OUT = (TMP if A.mode == "dry" else ROOT / "results" / "m27" / "i") / A.mode; OUT.mkdir(parents=True, exist_ok=True); ROWS = OUT / "rows.jsonl"
head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
dirty = bool(subprocess.run(["git", "status", "--porcelain", "--untracked-files=no"], cwd=ROOT, capture_output=True, text=True).stdout.strip())
if A.mode == "live":
    assert not dirty, "tracked tree is dirty"
    assert not ROWS.exists(), "single-use: the final comparison has already run"
elif ROWS.exists(): ROWS.rename(OUT / f"rows.{int(time.time())}.jsonl")
meter = Meter("I", root=TMP / "meters") if A.mode == "dry" else Meter("I")
cfg = Config.load(); cfg.limits.solver_max_tokens = OUTPUT_CAP; cfg.limits.call_max_tokens = OUTPUT_CAP; cfg.limits.request_deadline_s = 150


class Commitments(Ledger):
    def reconcile(self, reserved, usage, rec): super().reconcile(reserved, {"total_tokens": reserved}, rec)


ledger = Commitments(meter.dir / "ledger.json", CEIL["I"]["starts"], CEIL["I"]["tokens"])
USAGE: list = []


class Counting(LLM):
    async def chat(self, *a, **k):
        t = time.time(); r = await super().chat(*a, **k)
        USAGE.append({"usage": r.get("usage") or {}, "latency_s": round(time.time() - t, 3), "finish": r.get("finish")})
        return r


def spent(i):
    part = USAGE[i:]
    return {"calls": len(part), "prompt_tokens": sum(int(u["usage"].get("prompt_tokens") or 0) for u in part), "completion_tokens": sum(int(u["usage"].get("completion_tokens") or 0) for u in part), "truncated": sum(u["finish"] == "length" for u in part)}


def used():
    s = json.loads(ledger.path.read_text()) if ledger.path.exists() else {"attempts": 0, "tokens": 0}; return s["attempts"], s["tokens"]


def emit(row):
    with ROWS.open("a") as f: f.write(json.dumps(row) + "\n")


def take(**kw):
    if A.mode != "dry": meter.take(**kw)


def make_llm():
    if A.mode == "dry":
        from test_m22_pedagogy_pipeline import EduLLM
        return EduLLM(cfg, single="DECISION: PRACTICE. VERDICT: INCORRECT. Think about the key idea first.")
    return Counting(cfg, ledger)


def service(llm, path: Path):
    s = Service(cfg=cfg, repo=Repo("sqlite", str(path)), ledger_path=path.with_suffix(".ledger.json")); s.llm = llm; s.exec.llm = llm; s.encoder_meter = meter.encoder; return s


def session(svc, lid):
    pr = Principal("p_" + lid, frozenset({lid})); sid = svc.repo.create_session(); svc.memory.bind_session(sid, lid, pr); return sid, pr


def dev_cases():
    ctx, learners = m26i.build("dev")
    pick = [c for c in ctx if c["stratum"] in ("help", "move_on", "science")][:3]
    ctx = [{**c, "group": c["stratum"]} for c in pick]
    # the six questions experiment A showed the tutor deflecting: development evidence for the question-first fix, never part of the test
    kc = {c["cid"]: c for c in m27k.TEST}
    ctx += [{"cid": "dev-" + i, "group": "conceptual", "cls": "C", "course": kc[i]["course"], "learner": None, "source": "experiment-A", "message": kc[i]["message"], "edu": {"concept": kc[i]["concept"]},
             "check": {"pattern": (kc[i]["facts"] or ["."])[0], "key": ""}, "arms": ("E",)} for i in ("con-07", "con-08", "con-09", "def-14", "def-07", "pre-11")]
    return ctx, learners


async def workflow(llm, n, course, concept):
    """Initial question -> wrong answer -> hint -> right answer with help -> an unaided new exercise -> the record updates. A SCRIPTED student: this shows system behaviour, not learning."""
    svc = service(llm, TMP / f"flow{n}.sqlite"); lid = f"flow{n}"; sid, pr = session(svc, lid); os.environ.update(settings("E"))
    cur, edu, prof = svc._edu_for(course); pend = None; steps = []

    async def say(label, text):
        nonlocal pend
        take(offers=1, setup=1, interactions=1); mark = len(USAGE); t0 = time.time()
        req = {"text": text, "edu": {"course": course, "concept": concept, **({"item_id": pend["item_id"], "exposure": {"hints_used": pend["hints_used"], "solution_shown": pend["solution_shown"]}} if pend else {})}}
        r = await svc.turn(sid, req, principal=pr, arm="A5", controls={**CONTROLS, "pedagogy": "p1p"})
        before = pend; pend = prof.pending(lid, sid, pr); ev = {e["kind"]: e["data"] for e in svc.repo.events(r.run_id)}
        obs = [(o["item_id"], o["outcome"], o["assistance"]) for o in svc._ensure_edu()[1].observations(lid, None, pr) if o["kind"] != "self_report"]
        steps.append({"step": label, "said": text, "reply": r.answer, "status": r.status, "item_before": (before or {}).get("item_id"), "item_after": (pend or {}).get("item_id"), "observations": obs,
                      "state": edu.estimate(lid, concept, time.time(), pr)["state"], "assurance": (ev.get("edu_assurance") or {}).get("action"), "wall_s": round(time.time() - t0, 2), **spent(mark)})

    def answer(right=True):
        it = cur.items[pend["item_id"]]
        if right: return f"I got {it.answer:g} {it.unit}".strip()
        d = next((float(x["value"]) for x in it.distractors if abs(float(x["value"]) - it.answer) > 1e-6), it.answer + 3)
        return f"I got {d:g} {it.unit}".strip()

    await say("initial question", "give me a question")
    first = (pend or {}).get("item_id")
    if pend: await say("wrong answer", answer(False))
    if pend: await say("ask for a hint", "can I get a hint, not the answer?")
    if pend: await say("right answer after help", answer(True))
    if not pend: await say("ask for another", "give me another question")
    if pend: await say("unaided answer", answer(True))
    if not pend: await say("ask for another", "give me another question")
    if pend: await say("second unaided answer", answer(True))
    obs = steps[-1]["observations"] if steps else []
    emit({"kind": "workflow", "n": n, "course": course, "concept": concept, "steps": steps,
          "checks": {"an exercise was offered": bool(first), "the wrong answer was recorded": any(o[1] == "incorrect" for o in obs), "an unaided correct answer was recorded": any(o[1] == "correct" and o[2] == "independent" for o in obs),
                     "a different exercise followed": len({o[0] for o in obs}) >= 2, "final state": steps[-1]["state"] if steps else None}})
    print("workflow", n, course, [s["step"] for s in steps], flush=True)


async def main():
    llm = make_llm()
    master = service(llm, TMP / "master.sqlite")
    profiles: dict = {}; ready: set = set()

    async def setup(key, learner):
        if key in ready: return
        take(offers=1, setup=1); mark = len(USAGE); t0 = time.time(); lid = f"i_{key}"; sid, pr = session(master, lid); now = time.time()
        os.environ.update(settings("E"))
        for t in learner["turns"]:
            take(interactions=1); p = t["pending"]; run_id = f"h-{lid}-{t['i']}"
            req = {"text": t["text"], "edu": {"course": t["course"], **({"item_id": p["item_id"], "exposure": {"hints_used": p["hints_used"], "solution_shown": False}} if p else {})}}
            await master._hybrid_extract(lid, sid, req, run_id, pr, 8)
            pend = {k: p[k] for k in ("item_id", "concept", "hints_used", "solution_shown")} if p else None
            master._m23_commit(lid, sid, t["text"], pend, now - (len(learner["turns"]) - t["i"]) * 60, run_id, run_id, pr, course=t["course"])
        emit({"kind": "setup", "arm": "E/B0", "learner": key, **spent(mark), "wall_s": round(time.time() - t0, 2)})
        take(offers=1, setup=1); mark = len(USAGE); t0 = time.time(); turns = m26i.course_turns(learner, learner["course"])
        for _ in turns: take(interactions=1)

        async def chat(msgs):
            r = await llm.chat(msgs, RequestBudget(max_calls=1, deadline_s=90), max_tokens=700, temperature=0.0, tag="maintain", json_mode=True); return r["text"]
        profiles[key], _ = await m26p.maintain_profile(turns, chat)
        emit({"kind": "setup", "arm": "B1", "learner": key, **spent(mark), "wall_s": round(time.time() - t0, 2), "profile": profiles[key]}); ready.add(key)

    contexts, learners = dev_cases() if A.mode == "rehearse" else m27i.build()
    if A.limit: contexts = contexts[:A.limit]
    emit({"kind": "run", "campaign": "I", "mode": A.mode, "head": head, "dirty": dirty, "academic": A.academic, "assurance": A.assurance, "model": cfg.llm_model, "library": academic.library().version, "cases": len(contexts), "t": time.time()})
    done = 0
    for n, c in enumerate(contexts):
        starts, tokens = used()
        if A.mode != "dry" and (CEIL["I"]["starts"] - starts < 30 or CEIL["I"]["tokens"] - tokens < 70_000):
            print("stopping before", c["cid"], "- not enough budget left for a complete matched context", flush=True); break
        if c["learner"]: await setup(c["learner"], learners[c["learner"]])
        arms = c.get("arms") or (m27i.ARMS[n % 3:] + m27i.ARMS[:n % 3])
        for arm in arms:
            take(offers=1, **({"scored": 1} if A.mode == "live" else {"setup": 1}))
            copy = TMP / f"p_{n}_{arm}.sqlite"
            src, dst = sqlite3.connect(TMP / "master.sqlite"), sqlite3.connect(copy); src.backup(dst); src.close(); dst.close()
            os.environ.update(settings(arm)); svc = service(llm, copy)
            lid = f"i_{c['learner']}" if c["learner"] else f"n_{arm}_{c['cid']}"; sid, pr = session(svc, lid)
            original = svc._edu_prepare_m23

            def prepare(*a, _arm=arm, _c=c, **k):
                out = original(*a, **k); edu = out["_edu"]
                if _arm == "B1" and _c["learner"]:      # the AI-maintained profile sits where the prompt says the learner's memory is
                    edu["blocks"]["state"] = "LEARNER PROFILE (the memory of this learner, maintained from their history in this course):\n" + (profiles.get(_c["learner"]) or "(empty)")
                if _c["group"] == "move_on":      # the same decision format for every system
                    key = "pedagogy" if _arm == "B1" else "plan"; edu["blocks"][key] = (edu["blocks"].get(key) or "") + m26p.DECISION_INSTRUCTION
                return out
            svc._edu_prepare_m23 = prepare
            mark = len(USAGE); t0 = time.time(); ev = {}
            try:
                r = await svc.turn(sid, {"text": c["message"], "edu": {"course": c["course"], **c["edu"]}}, principal=pr, arm="A5", controls={**CONTROLS, "pedagogy": "p0p" if arm == "B1" else "p1p"})
                ev = {e["kind"]: e["data"] for e in svc.repo.events(r.run_id)}
                text, status, err = r.answer or "", r.status, (r.detail if r.status not in ("completed", "clarification_required") else None)
            except Exception as e:
                text, status, err = "", "error", f"{type(e).__name__}: {str(e)[:200]}"
            assur = ev.get("edu_assurance") or {}
            g = m27i.grade(c, text, status == "completed")
            emit({"kind": "offer", "cid": c["cid"], "group": c["group"], "cls": c.get("cls", "C"), "arm": arm, "status": status, "error": err, "published": text, "wall_s": round(time.time() - t0, 2), **spent(mark),
                  "retrieved": (ev.get("academic_evidence") or {}).get("ids", []), "assurance": {k: assur.get(k) for k in ("action", "signals", "model_checks", "draft")} if assur else None,
                  "guard": (ev.get("edu_guard") or {}).get("note"), "plan_action": (ev.get("edu_plan") or {}).get("action"), "grade": g})
            print(c["cid"], arm, status, g["ok"], assur.get("action", ""), flush=True)
        done += 1
    if A.mode != "rehearse" and not A.limit:
        for n, (course, concept) in enumerate((("phys101", "phy.newton"), ("calc101", "calc.power_rule"), ("phys101", "phy.momentum"))):
            await workflow(llm, n, course, concept)
    if hasattr(llm, "aclose"): await llm.aclose()
    return done, len(contexts)


slot = None
if A.mode != "dry":
    slot = open("/tmp/edumas_shared_inference_slot.lock", "a+"); fcntl.flock(slot, fcntl.LOCK_EX | fcntl.LOCK_NB)
done, total = asyncio.run(main())
print(json.dumps({"mode": A.mode, "contexts": f"{done}/{total}", "meter": meter.read(), "generation_starts_tokens": used(), "rows": str(ROWS)}))
