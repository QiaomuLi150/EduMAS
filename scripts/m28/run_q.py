"""M28-F experiment Q operator: p6 (B) against p9 (E) through the product's own Service.turn. Implements reports/EDUMAS3_M28/PROTOCOL_M28F.md (campaign FQ).

    run_q.py dry|live [--diag]

Each learner history is ingested ONCE through the product's write path; every arm then runs on its own copy of that database.
Serial under the shared slot lock. Ceilings: scripts/m28/meter.py, campaign FQ (a fresh campaign: the M28 campaigns D and R are spent). dry uses a scripted model and spends nothing."""
from __future__ import annotations
import argparse, asyncio, fcntl, json, os, sqlite3, subprocess, sys, tempfile, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts" / "m28"), str(ROOT / "tests")]
ap = argparse.ArgumentParser(); ap.add_argument("mode", choices=["dry", "live"]); ap.add_argument("--limit", type=int); ap.add_argument("--diag", action="store_true", help="campaign FD: replay four spent development contexts instead of the fresh confirmation cohort")
A = ap.parse_args()
CAMP = "FD" if A.diag else "FQ"
assert not (A.limit and A.mode == "live"), "the final run is never partial by choice"
TMP = Path(tempfile.mkdtemp(prefix="m28q_"))
os.environ.update(EDUMAS_MEMORY="1", EDUMAS_STATE_BACKEND="sqlite", EDUMAS_SQLITE_PATH=str(TMP / "master.sqlite"), EDUMAS_RETRIEVAL="local_alias", EDUMAS_MEMORY_INDEX="0")
for k in ("EDUMAS_HYBRID_EXTRACT", "EDUMAS_HYBRID_PROFILE", "EDUMAS_CONTROLLER_PLAN", "EDUMAS_UTILITY_BUDGET", "EDUMAS_ACADEMIC", "EDUMAS_ASSURANCE", "EDUMAS_QUESTION_FIRST", "EDUMAS_PEDAGOGY", "EDUMAS_CUE_GUARD"): os.environ.pop(k, None)
from edumas.auth import Principal
from edumas.bench import m26i, m26p, m28q
from edumas.config import Config
from edumas.inference import LLM, Ledger, RequestBudget
from edumas.service import Service
from edumas.storage import Repo
from meter import AUTHORIZATION_F as AUTHORIZATION, CEIL, Meter

OUTPUT_CAP = 450      # the ledger reserves prompt + this per request; the M28-I cap (900) would not fit 600,000 tokens for 160 offers. Same cap for both systems; replies are limited to 40-120 words.
CONTROLS = {"memory": "m3", "escalation": "selective_nr", "semantic_index": False}


def settings(arm): return {"EDUMAS_PEDAGOGY": m28q.LEVEL[arm]}


OUT = (TMP if A.mode == "dry" else ROOT / "results" / "m28" / ("fd" if A.diag else "q")) / A.mode; OUT.mkdir(parents=True, exist_ok=True); ROWS = OUT / "rows.jsonl"
head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
dirty = bool(subprocess.run(["git", "status", "--porcelain", "--untracked-files=no"], cwd=ROOT, capture_output=True, text=True).stdout.strip())
if A.mode == "live":
    assert AUTHORIZATION.exists(), "no owner authorization on file"
    assert (m28q.DIAG_SHA256 if A.diag else m28q.HELDOUT_SHA256), "the held-out message file has not been frozen (HELDOUT_SHA256 is unset)"
    assert not dirty, "tracked tree is dirty"
    assert not ROWS.exists(), "single-use: the confirmation run has already run"
meter = Meter(CAMP, root=TMP / "meters") if A.mode == "dry" else Meter(CAMP)
cfg = Config.load(); cfg.limits.solver_max_tokens = OUTPUT_CAP; cfg.limits.call_max_tokens = OUTPUT_CAP; cfg.limits.request_deadline_s = 150


class Commitments(Ledger):
    def reconcile(self, reserved, usage, rec): super().reconcile(reserved, {"total_tokens": reserved}, rec)


ledger = Commitments(meter.dir / "ledger.json", CEIL[CAMP]["starts"], CEIL[CAMP]["tokens"])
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
        take(offers=1, setup=1); mark = len(USAGE); t0 = time.time(); lid = f"i_{key}"; sid, pr = session(master, lid); now = time.time()
        os.environ.update(settings("B"))
        for t in learner["turns"]:
            take(interactions=1); p = t["pending"]; run_id = f"h-{lid}-{t['i']}"
            req = {"text": t["text"], "edu": {"course": t["course"], **({"item_id": p["item_id"], "exposure": {"hints_used": p["hints_used"], "solution_shown": False}} if p else {})}}
            await master._hybrid_extract(lid, sid, req, run_id, pr, 8)
            pend = {k: p[k] for k in ("item_id", "concept", "hints_used", "solution_shown")} if p else None
            master._m23_commit(lid, sid, t["text"], pend, now - (len(learner["turns"]) - t["i"]) * 60, run_id, run_id, pr, course=t["course"])
        emit({"kind": "setup", "arm": "all", "learner": key, **spent(mark), "wall_s": round(time.time() - t0, 2)})
        ready.add(key)

    contexts, learners = m28q.build_diag() if A.diag else m28q.build(m28q.synthetic() if A.mode == "dry" else None)      # dry runs of Q use clearly synthetic placeholder wording, never the frozen file
    if A.limit: contexts = contexts[:A.limit]
    emit({"kind": "run", "campaign": CAMP, "mode": A.mode, "head": head, "dirty": dirty, "model": cfg.llm_model, "cases": len(contexts), "heldout_sha256": m28q.DIAG_SHA256 if A.diag else m28q.HELDOUT_SHA256, "t": time.time()})
    done = 0
    for n, c in enumerate(contexts):
        starts, tokens = used()
        if A.mode != "dry" and (CEIL[CAMP]["starts"] - starts < 12 or CEIL[CAMP]["tokens"] - tokens < 20_000):
            print("stopping before", c["cid"], "- not enough budget left for a complete matched context", flush=True); break
        if c["learner"]: await setup(c["learner"], learners[c["learner"]])
        k = n % len(m28q.ARMS)
        for arm in m28q.ARMS[k:] + m28q.ARMS[:k]:
            take(offers=1, interactions=1, **({"scored": 1} if A.mode == "live" else {"setup": 1}))
            copy = TMP / f"i_{n}_{arm}.sqlite"
            src, dst = sqlite3.connect(TMP / "master.sqlite"), sqlite3.connect(copy); src.backup(dst); src.close(); dst.close()
            os.environ.update(settings(arm)); svc = service(llm, copy)
            lid = f"i_{c['learner']}" if c["learner"] else f"n_{arm}_{c['cid']}"; sid, pr = session(svc, lid)
            mark = len(USAGE); t0 = time.time(); ev = {}
            try:
                r = await svc.turn(sid, {"text": c["message"], "edu": {"course": c["course"], **c["edu"]}}, principal=pr, arm="A5", controls={**CONTROLS, "pedagogy": m28q.CONTROL[arm]})
                ev = {e["kind"]: e["data"] for e in svc.repo.events(r.run_id)}
                text, status, err = r.answer or "", r.status, (r.detail if r.status not in ("completed", "clarification_required") else None)
            except Exception as e:
                text, status, err = "", "error", f"{type(e).__name__}: {str(e)[:200]}"
            plan = ev.get("edu_plan") or {}
            emit({"kind": "offer", "cid": c["cid"], "group": c["group"], "cls": c["cls"], "arm": arm, "status": status, "error": err, "published": text, "wall_s": round(time.time() - t0, 2), **spent(mark),
                  "plan_action": plan.get("action"), "assess_item": plan.get("assess_item"), "template": "edu_template" in ev, "contract_replaced": (ev.get("edu_contract") or {}).get("replaced"), "verdict": plan.get("verdict"),
                  "contract": "edu_contract" in ev, "guard": (ev.get("edu_guard") or {}).get("note"), "implicit_help": "edu_implicit_help" in ev, "setup_check": (ev.get("edu_setup_check") or {}).get("action"), "grade": m28q.grade(c, text, status == "completed", plan.get("action"))})
            print(c["cid"], arm, status, plan.get("action"), flush=True)
        done += 1
    if hasattr(llm, "aclose"): await llm.aclose()
    return done, len(contexts)


slot = None
if A.mode != "dry":
    slot = open("/tmp/edumas_shared_inference_slot.lock", "a+"); fcntl.flock(slot, fcntl.LOCK_EX | fcntl.LOCK_NB)
done, total = asyncio.run(main())
print(json.dumps({"mode": A.mode, "contexts": f"{done}/{total}", "meter": meter.read(), "generation_starts_tokens": used(), "rows": str(ROWS)}))
