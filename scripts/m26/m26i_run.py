"""M26-I operator. Modes: dry (scripted stub), rehearse (dev contexts, live model), live (45 test contexts, live, single-use).
Hard ceilings (owner brief): 240 offers (<= 180 scored, <= 60 setup), 720 generation starts, 1,080,000 admitted generation-token commitments, 1,200 ingested interactions, no encoder requests.
rehearse and live share one ledger; commitments are never refunded.   python scripts/m26/m26i_run.py dry|rehearse|live [--base-url URL]"""
from __future__ import annotations
import argparse, asyncio, fcntl, hashlib, json, os, subprocess, sys, tempfile, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT / "src"))
ap = argparse.ArgumentParser(); ap.add_argument("mode", choices=["dry", "rehearse", "live"]); ap.add_argument("--base-url"); ap.add_argument("--only", help="rehearsal only: these context ids, comma separated"); A = ap.parse_args()
assert not (A.only and A.mode == "live"), "the test run is never partial by choice"
OUT = ROOT / "results/m26f/i"; OUT.mkdir(parents=True, exist_ok=True)
TMP = Path(tempfile.mkdtemp(prefix="m26i_"))
os.environ.update(EDUMAS_MEMORY="1", EDUMAS_STATE_BACKEND="sqlite", EDUMAS_SQLITE_PATH=str(TMP / "i.sqlite"), EDUMAS_RETRIEVAL="local_alias", EDUMAS_MEMORY_INDEX="0")
for k in ("EDUMAS_HYBRID_EXTRACT", "EDUMAS_HYBRID_PROFILE", "EDUMAS_CONTROLLER_PLAN", "EDUMAS_UTILITY_BUDGET"): os.environ.pop(k, None)      # E runs at the product defaults
if A.base_url: os.environ["EDUMAS_LLM_BASE_URL"] = A.base_url
from edumas.auth import Principal
from edumas.bench import m26i as I, m26p
from edumas.config import Config
from edumas.inference import LLM, Ledger, RequestBudget
from edumas.service import Service
from edumas.storage import Repo

CEIL = {"offers": 240, "scored": 180, "setup": 60, "starts": 720, "tokens": 1_080_000, "interactions": 1200}
OUTPUT_CAP = 900      # the same for every system; long enough for a worked multi-step solution


class Commitments(Ledger):
    def reconcile(self, reserved, usage, rec):
        super().reconcile(reserved, {"total_tokens": reserved}, rec)      # the ceiling is on ADMITTED commitments: never refunded


head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
dirty = bool(subprocess.run(["git", "status", "--porcelain", "--untracked-files=no"], cwd=ROOT, capture_output=True, text=True).stdout.strip())
RUN = TMP / "dry" if A.mode == "dry" else OUT / A.mode; RUN.mkdir(parents=True, exist_ok=True); ROWS = RUN / "rows.jsonl"; BOOK = RUN if A.mode == "dry" else OUT
if A.mode == "live":
    assert not dirty, "tracked tree is dirty"
    assert not ROWS.exists(), "single-use: the live comparison has already run"
elif ROWS.exists(): ROWS.rename(RUN / f"rows.{int(time.time())}.jsonl")      # earlier rehearsals are kept
METER = BOOK / "meter.json"; meter = json.loads(METER.read_text()) if METER.exists() else {"offers": 0, "scored": 0, "setup": 0, "interactions": 0}


def take(*kinds):
    for k in kinds:
        if meter[k] + 1 > CEIL[k]: raise SystemExit(f"ceiling reached: {k}")
    for k in kinds: meter[k] += 1
    METER.write_text(json.dumps(meter))


def emit(row):
    with ROWS.open("a") as f: f.write(json.dumps(row) + "\n")


cfg = Config.load(); cfg.limits.solver_max_tokens = OUTPUT_CAP; cfg.limits.call_max_tokens = OUTPUT_CAP
ledger = Commitments(BOOK / "ledger.json", CEIL["starts"], CEIL["tokens"])
USAGE: list = []


class Counting(LLM):
    async def chat(self, *a, **k):
        t = time.time(); r = await super().chat(*a, **k)
        USAGE.append({"usage": r.get("usage") or {}, "latency_s": round(time.time() - t, 3), "finish": r.get("finish")})
        return r


def spent_since(i):
    part = USAGE[i:]
    return {"calls": len(part), "prompt_tokens": sum(int(u["usage"].get("prompt_tokens") or 0) for u in part), "completion_tokens": sum(int(u["usage"].get("completion_tokens") or 0) for u in part),
            "truncated_replies": sum(u["finish"] == "length" for u in part)}


def used():
    s = json.loads(ledger.path.read_text()) if ledger.path.exists() else {"attempts": 0, "tokens": 0}; return s["attempts"], s["tokens"]


async def main():
    llm = Counting(cfg, ledger); svc = Service(cfg=cfg, repo=Repo("sqlite", str(TMP / "i.sqlite")), ledger_path=TMP / "svc_ledger.json"); svc.llm = llm; svc.exec.llm = llm
    current: dict = {}
    original = svc._edu_prepare_m23

    def prepare(*a, **k):
        out = original(*a, **k); edu = out["_edu"]
        if current["arm"] == "B1":      # B0's prompt plus the AI-maintained profile, placed where that prompt says the learner's memory is
            edu["blocks"]["state"] = "LEARNER PROFILE (the memory of this learner, maintained from their history in this course):\n" + (current["profile"] or "(empty)")
        if current["stratum"] == "move_on":      # the same decision format for every system, so the decision can be read without guessing
            key = "plan" if current["arm"] == "E" else "pedagogy"; edu["blocks"][key] = (edu["blocks"].get(key) or "") + m26p.DECISION_INSTRUCTION
        current["plan_action"] = (edu.get("plan") or {}).get("action")
        return out
    svc._edu_prepare_m23 = prepare

    def new_learner(tag):
        lid = f"i_{tag}"; return lid, Principal("p_" + lid, frozenset({lid}))

    def session(lid, pr):
        sid = svc.repo.create_session(); svc.memory.bind_session(sid, lid, pr); return sid

    ready: dict = {}      # learner key -> {"E": (lid, principal), "B1": (lid, principal), "profile": str}

    async def setup(key, learner):
        if key in ready: return ready[key]
        entry = {}
        # E: the product's own write path, one message at a time
        take("offers", "setup"); mark = len(USAGE); t0 = time.time(); lid, pr = new_learner(f"E_{key}"); sid = session(lid, pr); now = time.time()
        for t in learner["turns"]:
            take("interactions"); p = t["pending"]; run_id = f"h-{lid}-{t['i']}"
            req = {"text": t["text"], "edu": {"course": t["course"], **({"item_id": p["item_id"], "exposure": {"hints_used": p["hints_used"], "solution_shown": False}} if p else {})}}
            await svc._hybrid_extract(lid, sid, req, run_id, pr, 8)
            pend = {k: p[k] for k in ("item_id", "concept", "hints_used", "solution_shown")} if p else None
            svc._m23_commit(lid, sid, t["text"], pend, now - (len(learner["turns"]) - t["i"]) * 60, run_id, run_id, pr, course=t["course"])
        cur, edu, prof = svc._edu_for(learner["course"])
        state = {"observations": [(o["item_id"], o["outcome"], o["assistance"]) for o in svc._ensure_edu()[1].observations(lid, None, pr) if o["kind"] != "self_report"],
                 "preferences": {k: (v["value"], v["scope"]) for k, v in prof.preferences(lid, time.time(), None, pr)["effective"].items()}}
        emit({"kind": "setup", "arm": "E", "learner": key, **spent_since(mark), "wall_s": round(time.time() - t0, 2), "state": state}); entry["E"] = (lid, pr)
        # B1: AI profile over this course's history only
        take("offers", "setup"); mark = len(USAGE); t0 = time.time(); turns = I.course_turns(learner, learner["course"])
        for _ in turns: take("interactions")
        async def chat(msgs):
            r = await llm.chat(msgs, RequestBudget(max_calls=1, deadline_s=90), max_tokens=700, temperature=0.0, tag="maintain", json_mode=True); return r["text"]
        profile, _n = await m26p.maintain_profile(turns, chat)
        emit({"kind": "setup", "arm": "B1", "learner": key, **spent_since(mark), "wall_s": round(time.time() - t0, 2), "state": profile})
        entry["B1"] = new_learner(f"B1_{key}"); entry["profile"] = profile; ready[key] = entry; return entry

    contexts, learners = I.build("dev" if A.mode in ("dry", "rehearse") else "test")
    if A.only: contexts = [c for c in contexts if c["cid"] in A.only.split(",")]
    done = 0
    for n, c in enumerate(contexts):
        starts, tokens = used()
        if CEIL["starts"] - starts < 25 or CEIL["tokens"] - tokens < 45_000:      # never start a context that might not finish for all three systems
            print("stopping before", c["cid"], "- not enough budget left for a complete matched context", flush=True); break
        entry = await setup(c["learner"], learners[c["learner"]]) if c["learner"] else None
        for arm in I.ARMS[n % 3:] + I.ARMS[:n % 3]:
            take("offers", "scored"); mark = len(USAGE); t0 = time.time()
            lid, pr = new_learner(f"B0_{c['cid']}") if arm == "B0" or entry is None else entry[arm]
            if entry is None and arm != "B0": lid, pr = new_learner(f"{arm}_{c['cid']}")
            current.clear(); current.update(arm=arm, stratum=c["stratum"], profile=(entry or {}).get("profile", ""), plan_action=None)
            try:
                r = await svc.turn(session(lid, pr), {"text": c["message"], "edu": {"course": c["course"], **c["edu"]}}, principal=pr, arm="A5",
                                   controls={"memory": "m3", "escalation": "selective_nr", "pedagogy": "p1p" if arm == "E" else "p0p", "semantic_index": False})
                ev = {e["kind"]: e["data"] for e in svc.repo.events(r.run_id)}
                text, status, err = r.answer or "", r.status, getattr(r, "detail", None) if r.status not in ("completed", "clarification_required") else None
                raw, guard = (ev.get("edu_raw_draft") or {}).get("text"), (ev.get("edu_guard") or {}).get("note")
            except Exception as e:
                text, status, err, raw, guard = "", "error", f"{type(e).__name__}: {str(e)[:150]}", None, None
            g = I.grade(c, text)
            emit({"kind": "probe", "cid": c["cid"], "stratum": c["stratum"], "cls": c["cls"], "arm": arm, "status": status, "error": err, "published": text, "raw": raw, "guard": guard, "plan_action": current.get("plan_action"),
                  **spent_since(mark), "wall_s": round(time.time() - t0, 2), "grade": g})
            print(c["cid"], arm, status, g["acceptable"], {k: v for k, v in g["dims"].items() if not v} or "", flush=True)
        done += 1
    await llm.aclose()
    return done, len(contexts)


slot = None
if A.mode != "dry":
    slot = open("/tmp/edumas_shared_inference_slot.lock", "a+"); fcntl.flock(slot, fcntl.LOCK_EX | fcntl.LOCK_NB)
result = (None, None)
try: result = asyncio.run(main())
finally:
    starts, tokens = used()
    data = {p: hashlib.sha256((ROOT / p).read_bytes()).hexdigest()[:16] for p in ("data/raw/scibench/calculus.json", "data/raw/scibench/class.json", "data/raw/scibench/fund.json", "data/raw/mrbench/MRBench_V2.json", "data/courses.json", "data/edu_calculus_v1.json", "data/edu_mechanics_v1.json")}
    summary = {"mode": A.mode, "commit": head, "dirty": dirty, "model": cfg.llm_model, "contexts_completed": result[0], "contexts_planned": result[1], "meter": meter, "generation_starts": starts, "admitted_token_commitments": tokens,
               "ceilings": CEIL, "output_cap": OUTPUT_CAP, "data_sha256": data}
    (RUN / "summary.json").write_text(json.dumps(summary, indent=1) + "\n"); print(json.dumps(summary, indent=1)); print("rows:", ROWS)
