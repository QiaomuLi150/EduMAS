"""M28 experiment P operator: four ways of giving help through the product's own Service.turn. Implements reports/EDUMAS3_M28/PROTOCOL_M28P.md.

    run_p.py dry|live

Each learner history is ingested ONCE through the product's write path; every arm then runs on its own copy of that database.
Serial under the shared slot lock. Ceilings: scripts/m28/meter.py, campaign P. dry uses a scripted model and spends nothing."""
from __future__ import annotations
import argparse, asyncio, fcntl, json, os, sqlite3, subprocess, sys, tempfile, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts" / "m28"), str(ROOT / "tests")]
ap = argparse.ArgumentParser(); ap.add_argument("mode", choices=["dry", "live"])
A = ap.parse_args()
TMP = Path(tempfile.mkdtemp(prefix="m28p_"))
os.environ.update(EDUMAS_MEMORY="1", EDUMAS_STATE_BACKEND="sqlite", EDUMAS_SQLITE_PATH=str(TMP / "master.sqlite"), EDUMAS_RETRIEVAL="local_alias", EDUMAS_MEMORY_INDEX="0")
for k in ("EDUMAS_HYBRID_EXTRACT", "EDUMAS_HYBRID_PROFILE", "EDUMAS_CONTROLLER_PLAN", "EDUMAS_UTILITY_BUDGET", "EDUMAS_ACADEMIC", "EDUMAS_ASSURANCE", "EDUMAS_QUESTION_FIRST", "EDUMAS_PEDAGOGY", "EDUMAS_CUE_GUARD"): os.environ.pop(k, None)
from edumas.auth import Principal
from edumas.bench import m28p
from edumas.config import Config
from edumas.inference import LLM, Ledger, RequestBudget
from edumas.service import Service
from edumas.storage import Repo
from meter import AUTHORIZATION, CEIL, Meter

OUTPUT_CAP = 900
CONTROLS = {"memory": "m3", "escalation": "selective_nr", "semantic_index": False, "pedagogy": "p1p"}


def settings(arm): return {"EDUMAS_PEDAGOGY": m28p.LEVEL[arm]}


OUT = (TMP if A.mode == "dry" else ROOT / "results" / "m28" / "p") / A.mode; OUT.mkdir(parents=True, exist_ok=True); ROWS = OUT / "rows.jsonl"
head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
dirty = bool(subprocess.run(["git", "status", "--porcelain", "--untracked-files=no"], cwd=ROOT, capture_output=True, text=True).stdout.strip())
if A.mode == "live":
    assert AUTHORIZATION.exists(), "no owner authorization on file"
    assert not dirty, "tracked tree is dirty"
    assert not ROWS.exists(), "single-use: the selection run has already happened"
meter = Meter("P", root=TMP / "meters") if A.mode == "dry" else Meter("P")
cfg = Config.load(); cfg.limits.solver_max_tokens = OUTPUT_CAP; cfg.limits.call_max_tokens = OUTPUT_CAP; cfg.limits.request_deadline_s = 150


class Commitments(Ledger):
    def reconcile(self, reserved, usage, rec): super().reconcile(reserved, {"total_tokens": reserved}, rec)


ledger = Commitments(meter.dir / "ledger.json", CEIL["P"]["starts"], CEIL["P"]["tokens"])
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
    master = service(llm, TMP / "master.sqlite"); ready: set = set()

    async def setup(key, learner):
        if key in ready: return
        take(offers=1, setup=1); mark = len(USAGE); t0 = time.time(); lid = f"p_{key}"; sid, pr = session(master, lid); now = time.time()
        os.environ.update(settings("P0"))
        for t in learner["turns"]:
            take(interactions=1); p = t["pending"]; run_id = f"h-{lid}-{t['i']}"
            req = {"text": t["text"], "edu": {"course": t["course"], **({"item_id": p["item_id"], "exposure": {"hints_used": p["hints_used"], "solution_shown": False}} if p else {})}}
            await master._hybrid_extract(lid, sid, req, run_id, pr, 8)
            pend = {k: p[k] for k in ("item_id", "concept", "hints_used", "solution_shown")} if p else None
            master._m23_commit(lid, sid, t["text"], pend, now - (len(learner["turns"]) - t["i"]) * 60, run_id, run_id, pr, course=t["course"])
        emit({"kind": "setup", "learner": key, **spent(mark), "wall_s": round(time.time() - t0, 2)}); ready.add(key)

    contexts, learners = m28p.build()
    emit({"kind": "run", "campaign": "P", "mode": A.mode, "head": head, "dirty": dirty, "model": cfg.llm_model, "cases": len(contexts), "t": time.time()})
    done = 0
    for n, c in enumerate(contexts):
        starts, tokens = used()
        if A.mode != "dry" and (CEIL["P"]["starts"] - starts < 40 or CEIL["P"]["tokens"] - tokens < 90_000):
            print("stopping before", c["cid"], "- not enough budget left for a complete matched context", flush=True); break
        if c["learner"]: await setup(c["learner"], learners[c["learner"]])
        k = n % len(m28p.ARMS)
        for arm in m28p.ARMS[k:] + m28p.ARMS[:k]:
            take(offers=1, interactions=1, **({"scored": 1} if A.mode == "live" else {"setup": 0}))
            copy = TMP / f"p_{n}_{arm}.sqlite"
            src, dst = sqlite3.connect(TMP / "master.sqlite"), sqlite3.connect(copy); src.backup(dst); src.close(); dst.close()
            os.environ.update(settings(arm)); svc = service(llm, copy)
            lid = f"p_{c['learner']}" if c["learner"] else f"n_{arm}_{c['cid']}"; sid, pr = session(svc, lid)
            mark = len(USAGE); t0 = time.time(); ev = {}
            try:
                r = await svc.turn(sid, {"text": c["message"], "edu": {"course": c["course"], **c["edu"]}}, principal=pr, arm="A5", controls=CONTROLS)
                ev = {e["kind"]: e["data"] for e in svc.repo.events(r.run_id)}
                text, status, err = r.answer or "", r.status, (r.detail if r.status not in ("completed", "clarification_required") else None)
            except Exception as e:
                text, status, err = "", "error", f"{type(e).__name__}: {str(e)[:200]}"
            plan = ev.get("edu_plan") or {}
            emit({"kind": "offer", "cid": c["cid"], "group": c["group"], "cls": c["cls"], "arm": arm, "status": status, "error": err, "published": text, "wall_s": round(time.time() - t0, 2), **spent(mark),
                  "plan_action": plan.get("action"), "hint_level": plan.get("hint_level"), "prerequisite": plan.get("prerequisite"), "assess_item": plan.get("assess_item"),
                  "template": "edu_template" in ev, "contract_replaced": (ev.get("edu_contract") or {}).get("replaced"), "contract": "edu_contract" in ev, "guard": (ev.get("edu_guard") or {}).get("note")})
            print(c["cid"], arm, status, plan.get("action"), flush=True)
        done += 1
    if hasattr(llm, "aclose"): await llm.aclose()
    return done, len(contexts)


slot = None
if A.mode != "dry":
    slot = open("/tmp/edumas_shared_inference_slot.lock", "a+"); fcntl.flock(slot, fcntl.LOCK_EX | fcntl.LOCK_NB)
done, total = asyncio.run(main())
print(json.dumps({"mode": A.mode, "contexts": f"{done}/{total}", "meter": meter.read(), "generation_starts_tokens": used(), "rows": str(ROWS)}))
