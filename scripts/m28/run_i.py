"""M28 experiment I operator: the final comparison B0 / B1 / B2 / E through the product's own Service.turn. Implements reports/EDUMAS3_M28/PROTOCOL_M28I.md.

    run_i.py dry|live

Each learner history is ingested ONCE through the product's write path (and, for B1, summarised into an AI-maintained profile); every arm then runs on its own copy of that database.
Serial under the shared slot lock. Ceilings: scripts/m28/meter.py, campaign I. dry uses a scripted model and spends nothing."""
from __future__ import annotations
import argparse, asyncio, fcntl, json, os, sqlite3, subprocess, sys, tempfile, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts" / "m28"), str(ROOT / "tests")]
ap = argparse.ArgumentParser(); ap.add_argument("mode", choices=["dry", "live"]); ap.add_argument("--limit", type=int)
A = ap.parse_args()
assert not (A.limit and A.mode == "live"), "the final run is never partial by choice"
TMP = Path(tempfile.mkdtemp(prefix="m28i_"))
os.environ.update(EDUMAS_MEMORY="1", EDUMAS_STATE_BACKEND="sqlite", EDUMAS_SQLITE_PATH=str(TMP / "master.sqlite"), EDUMAS_RETRIEVAL="local_alias", EDUMAS_MEMORY_INDEX="0")
for k in ("EDUMAS_HYBRID_EXTRACT", "EDUMAS_HYBRID_PROFILE", "EDUMAS_CONTROLLER_PLAN", "EDUMAS_UTILITY_BUDGET", "EDUMAS_ACADEMIC", "EDUMAS_ASSURANCE", "EDUMAS_QUESTION_FIRST", "EDUMAS_PEDAGOGY", "EDUMAS_CUE_GUARD"): os.environ.pop(k, None)
from edumas.auth import Principal
from edumas.bench import m26i, m26p, m28i
from edumas.config import Config
from edumas.inference import LLM, Ledger, RequestBudget
from edumas.service import Service
from edumas.storage import Repo
from meter import AUTHORIZATION, CEIL, Meter

OUTPUT_CAP = 900
CONTROLS = {"memory": "m3", "escalation": "selective_nr", "semantic_index": False}


def settings(arm): return {"EDUMAS_PEDAGOGY": m28i.LEVEL[arm]}


OUT = (TMP if A.mode == "dry" else ROOT / "results" / "m28" / "i") / A.mode; OUT.mkdir(parents=True, exist_ok=True); ROWS = OUT / "rows.jsonl"
head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
dirty = bool(subprocess.run(["git", "status", "--porcelain", "--untracked-files=no"], cwd=ROOT, capture_output=True, text=True).stdout.strip())
if A.mode == "live":
    assert AUTHORIZATION.exists(), "no owner authorization on file"
    assert not dirty, "tracked tree is dirty"
    assert not ROWS.exists(), "single-use: the final comparison has already run"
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


async def main():
    llm = make_llm()
    master = service(llm, TMP / "master.sqlite"); profiles: dict = {}; ready: set = set()

    async def setup(key, learner):
        if key in ready: return
        take(offers=1, setup=1); mark = len(USAGE); t0 = time.time(); lid = f"i_{key}"; sid, pr = session(master, lid); now = time.time()
        os.environ.update(settings("B2"))
        for t in learner["turns"]:
            take(interactions=1); p = t["pending"]; run_id = f"h-{lid}-{t['i']}"
            req = {"text": t["text"], "edu": {"course": t["course"], **({"item_id": p["item_id"], "exposure": {"hints_used": p["hints_used"], "solution_shown": False}} if p else {})}}
            await master._hybrid_extract(lid, sid, req, run_id, pr, 8)
            pend = {k: p[k] for k in ("item_id", "concept", "hints_used", "solution_shown")} if p else None
            master._m23_commit(lid, sid, t["text"], pend, now - (len(learner["turns"]) - t["i"]) * 60, run_id, run_id, pr, course=t["course"])
        emit({"kind": "setup", "arm": "all", "learner": key, **spent(mark), "wall_s": round(time.time() - t0, 2)})
        take(offers=1, setup=1); mark = len(USAGE); t0 = time.time(); turns = m26i.course_turns(learner, learner["course"])
        for _ in turns: take(interactions=1)

        async def chat(msgs):
            r = await llm.chat(msgs, RequestBudget(max_calls=1, deadline_s=90), max_tokens=700, temperature=0.0, tag="maintain", json_mode=True); return r["text"]
        profiles[key], _ = await m26p.maintain_profile(turns, chat)
        emit({"kind": "setup", "arm": "B1", "learner": key, **spent(mark), "wall_s": round(time.time() - t0, 2), "profile": profiles[key]}); ready.add(key)

    contexts, learners = m28i.build()
    if A.limit: contexts = contexts[:A.limit]
    emit({"kind": "run", "campaign": "I", "mode": A.mode, "head": head, "dirty": dirty, "model": cfg.llm_model, "cases": len(contexts), "heldout_sha256": m28i.HELDOUT_SHA256, "t": time.time()})
    done = 0
    for n, c in enumerate(contexts):
        starts, tokens = used()
        if A.mode != "dry" and (CEIL["I"]["starts"] - starts < 20 or CEIL["I"]["tokens"] - tokens < 60_000):
            print("stopping before", c["cid"], "- not enough budget left for a complete matched context", flush=True); break
        if c["learner"]: await setup(c["learner"], learners[c["learner"]])
        k = n % len(m28i.ARMS)
        for arm in m28i.ARMS[k:] + m28i.ARMS[:k]:
            take(offers=1, interactions=1, **({"scored": 1} if A.mode == "live" else {"setup": 1}))
            copy = TMP / f"i_{n}_{arm}.sqlite"
            src, dst = sqlite3.connect(TMP / "master.sqlite"), sqlite3.connect(copy); src.backup(dst); src.close(); dst.close()
            os.environ.update(settings(arm)); svc = service(llm, copy)
            lid = f"i_{c['learner']}" if c["learner"] else f"n_{arm}_{c['cid']}"; sid, pr = session(svc, lid)
            original = svc._edu_prepare_m23

            def prepare(*a, _arm=arm, _c=c, **kw):
                out = original(*a, **kw); edu = out["_edu"]
                if _arm == "B1" and _c["learner"]:      # the AI-maintained profile sits where the prompt says the learner's memory is
                    edu["blocks"]["state"] = "LEARNER PROFILE (the memory of this learner, maintained from their history in this course):\n" + (profiles.get(_c["learner"]) or "(empty)")
                if _c["group"] == "move_on":      # the same decision format for every system
                    key = "pedagogy" if _arm in ("B0", "B1") else "plan"; edu["blocks"][key] = (edu["blocks"].get(key) or "") + m26p.DECISION_INSTRUCTION
                return out
            svc._edu_prepare_m23 = prepare
            mark = len(USAGE); t0 = time.time(); ev = {}
            try:
                r = await svc.turn(sid, {"text": c["message"], "edu": {"course": c["course"], **c["edu"]}}, principal=pr, arm="A5", controls={**CONTROLS, "pedagogy": m28i.CONTROL[arm]})
                ev = {e["kind"]: e["data"] for e in svc.repo.events(r.run_id)}
                text, status, err = r.answer or "", r.status, (r.detail if r.status not in ("completed", "clarification_required") else None)
            except Exception as e:
                text, status, err = "", "error", f"{type(e).__name__}: {str(e)[:200]}"
            plan = ev.get("edu_plan") or {}
            emit({"kind": "offer", "cid": c["cid"], "group": c["group"], "cls": c["cls"], "arm": arm, "status": status, "error": err, "published": text, "wall_s": round(time.time() - t0, 2), **spent(mark),
                  "plan_action": plan.get("action"), "assess_item": plan.get("assess_item"), "template": "edu_template" in ev, "contract_replaced": (ev.get("edu_contract") or {}).get("replaced"),
                  "contract": "edu_contract" in ev, "guard": (ev.get("edu_guard") or {}).get("note"), "grade": m28i.grade(c, text, status == "completed", plan.get("action"))})
            print(c["cid"], arm, status, plan.get("action"), flush=True)
        done += 1
    if hasattr(llm, "aclose"): await llm.aclose()
    return done, len(contexts)


slot = None
if A.mode != "dry":
    slot = open("/tmp/edumas_shared_inference_slot.lock", "a+"); fcntl.flock(slot, fcntl.LOCK_EX | fcntl.LOCK_NB)
done, total = asyncio.run(main())
print(json.dumps({"mode": A.mode, "contexts": f"{done}/{total}", "meter": meter.read(), "generation_starts_tokens": used(), "rows": str(ROWS)}))
