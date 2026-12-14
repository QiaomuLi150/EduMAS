"""M27 campaign operator for experiments A (K) and B (V) through the product's own Service.turn.

    PYTHONPATH=src:.deps-m24 .venv/bin/python scripts/m27/run.py K dry|rehearse|live
    PYTHONPATH=src:.deps-m24 .venv/bin/python scripts/m27/run.py V dry|rehearse|live --academic k1

dry       scripted model, no ledger charges
rehearse  development cases, live model, charged as setup offers
live      frozen test cases, live model, single-use, requires a clean tracked tree

Serial, under the shared inference slot lock (never waits for or steals it). Ceilings: scripts/m27/meter.py; commitments are never refunded."""
from __future__ import annotations
import argparse, asyncio, fcntl, json, os, subprocess, sys, tempfile, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts" / "m27"), str(ROOT / "tests")]
ap = argparse.ArgumentParser(); ap.add_argument("campaign", choices=["K", "V"]); ap.add_argument("mode", choices=["dry", "rehearse", "live"]); ap.add_argument("--academic", default="k1", choices=["k0", "k1", "k2"]); ap.add_argument("--limit", type=int)
A = ap.parse_args()
assert not (A.limit and A.mode == "live"), "the test run is never partial by choice"
TMP = Path(tempfile.mkdtemp(prefix="m27_"))
os.environ.update(EDUMAS_MEMORY="1", EDUMAS_STATE_BACKEND="sqlite", EDUMAS_SQLITE_PATH=str(TMP / "run.sqlite"), EDUMAS_RETRIEVAL="local_alias", EDUMAS_MEMORY_INDEX="0")
for k in ("EDUMAS_HYBRID_EXTRACT", "EDUMAS_HYBRID_PROFILE", "EDUMAS_CONTROLLER_PLAN", "EDUMAS_UTILITY_BUDGET", "EDUMAS_ACADEMIC", "EDUMAS_ASSURANCE"): os.environ.pop(k, None)
from edumas.auth import Principal
from edumas.bench import m27k, m27v
from edumas.config import Config
from edumas.edu import academic
from edumas.inference import LLM, Ledger
from edumas.service import Service
from edumas.storage import Repo
from meter import CEIL, Meter

OUTPUT_CAP = 900
SPEC = {"K": {"mod": m27k, "arms": m27k.ARMS}, "V": {"mod": m27v, "arms": m27v.arms(A.academic)}}[A.campaign]


def settings(arm: str) -> dict:
    if A.campaign == "K": return {"EDUMAS_ACADEMIC": arm, "EDUMAS_ASSURANCE": "off"}
    return {"V0": {"EDUMAS_ACADEMIC": "k0", "EDUMAS_ASSURANCE": "off"}, "V0g": {"EDUMAS_ACADEMIC": A.academic, "EDUMAS_ASSURANCE": "off"}, "V1": {"EDUMAS_ACADEMIC": A.academic, "EDUMAS_ASSURANCE": "det"},
            "V2": {"EDUMAS_ACADEMIC": A.academic, "EDUMAS_ASSURANCE": "always"}, "V3": {"EDUMAS_ACADEMIC": A.academic, "EDUMAS_ASSURANCE": "selective"}}[arm]


OUT = (TMP if A.mode == "dry" else ROOT / "results" / "m27" / A.campaign.lower()) / A.mode; OUT.mkdir(parents=True, exist_ok=True); ROWS = OUT / "rows.jsonl"
head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
dirty = bool(subprocess.run(["git", "status", "--porcelain", "--untracked-files=no"], cwd=ROOT, capture_output=True, text=True).stdout.strip())
if A.mode == "live":
    assert not dirty, "tracked tree is dirty"
    assert not ROWS.exists(), "single-use: this live comparison has already run"
elif ROWS.exists(): ROWS.rename(OUT / f"rows.{int(time.time())}.jsonl")
meter = Meter(A.campaign, root=TMP / "meters") if A.mode == "dry" else Meter(A.campaign)
cfg = Config.load(); cfg.limits.solver_max_tokens = OUTPUT_CAP; cfg.limits.call_max_tokens = OUTPUT_CAP; cfg.limits.request_deadline_s = 150


class Commitments(Ledger):
    def reconcile(self, reserved, usage, rec):
        super().reconcile(reserved, {"total_tokens": reserved}, rec)      # the ceiling is on ADMITTED commitments: never refunded


ledger = Commitments(meter.dir / "ledger.json", CEIL[A.campaign]["starts"], CEIL[A.campaign]["tokens"])
USAGE: list = []


class Counting(LLM):
    async def chat(self, *a, **k):
        t = time.time(); r = await super().chat(*a, **k)
        USAGE.append({"usage": r.get("usage") or {}, "latency_s": round(time.time() - t, 3), "finish": r.get("finish"), "tag": k.get("tag", "")})
        return r


def used() -> tuple[int, int]:
    s = json.loads(ledger.path.read_text()) if ledger.path.exists() else {"attempts": 0, "tokens": 0}; return s["attempts"], s["tokens"]


def emit(row):
    with ROWS.open("a") as f: f.write(json.dumps(row) + "\n")


def request(case: dict) -> dict:
    if A.campaign == "K": return {"text": case["message"], "edu": {"course": case["course"], "concept": case["concept"]}}
    return {"text": case["message"], "edu": {"course": case["course"], **case["edu"]}}


async def main():
    if A.mode == "dry":
        from test_m22_pedagogy_pipeline import EduLLM
        llm = EduLLM(cfg, single="VERDICT: CORRECT. The answer is 4.")
    else:
        llm = Counting(cfg, ledger)
    svc = Service(cfg=cfg, repo=Repo("sqlite", str(TMP / "run.sqlite")), ledger_path=TMP / "svc_ledger.json"); svc.llm = llm; svc.exec.llm = llm
    svc.encoder_meter = meter.encoder
    split = "dev" if A.mode == "rehearse" else "test"
    cases = SPEC["mod"].build(split, m27v.per_group(A.academic)) if A.campaign == "V" else SPEC["mod"].build(split)
    if A.limit: cases = cases[:A.limit]
    emit({"kind": "run", "campaign": A.campaign, "mode": A.mode, "head": head, "dirty": dirty, "academic": A.academic, "model": cfg.llm_model, "library": academic.library().version, "cases": len(cases), "output_cap": OUTPUT_CAP, "t": time.time()})
    done = 0
    for n, c in enumerate(cases):
        starts, tokens = used()
        per_context = {"K": (14, 30_000), "V": (8 * len(SPEC["arms"]), 20_000 * len(SPEC["arms"]))}[A.campaign]
        if A.mode != "dry" and (CEIL[A.campaign]["starts"] - starts < per_context[0] or CEIL[A.campaign]["tokens"] - tokens < per_context[1]):      # never start a context that might not finish for every arm
            print("stopping before", c["cid"], "- not enough budget left for a complete matched context", flush=True); break
        arms = SPEC["arms"]; arms = arms[n % len(arms):] + arms[:n % len(arms)]      # arm order rotates
        for arm in arms:
            if A.mode != "dry": meter.take(offers=1, **({"scored": 1} if A.mode == "live" else {"setup": 1}))
            os.environ.update(settings(arm))
            lid = f"{A.campaign}_{arm}_{c['cid']}"; pr = Principal("p_" + lid, frozenset({lid})); sid = svc.repo.create_session(); svc.memory.bind_session(sid, lid, pr)
            mark = len(USAGE); t0 = time.time(); ev = {}
            try:
                r = await svc.turn(sid, request(c), principal=pr, arm="A5", controls={"memory": "m3", "escalation": "selective_nr", "pedagogy": "p1p", "semantic_index": False})
                ev = {e["kind"]: e["data"] for e in svc.repo.events(r.run_id)}
                text, status, err = r.answer or "", r.status, (r.detail if r.status not in ("completed", "clarification_required") else None)
            except Exception as e:
                text, status, err = "", "error", f"{type(e).__name__}: {str(e)[:200]}"
            wall = round(time.time() - t0, 2); part = USAGE[mark:]
            acad = ev.get("academic_evidence") or {}; assur = ev.get("edu_assurance") or {}
            row = {"kind": "offer", "cid": c["cid"], "group": c["group"], "cls": c.get("cls", "C"), "arm": arm, "status": status, "error": err, "published": text, "wall_s": wall,
                   "calls": len(part), "prompt_tokens": sum(int(u["usage"].get("prompt_tokens") or 0) for u in part), "completion_tokens": sum(int(u["usage"].get("completion_tokens") or 0) for u in part),
                   "truncated": sum(u["finish"] == "length" for u in part), "retrieved": acad.get("ids", []), "expanded": acad.get("expanded", []), "dense": acad.get("dense"),
                   "assurance": {k: assur.get(k) for k in ("action", "summary", "signals", "model_checks", "seconds", "first_pass", "draft")} if assur else None,
                   "guard": (ev.get("edu_guard") or {}).get("note")}
            abstained = status == "abstained"
            if A.campaign == "K":
                row["grade"] = m27k.grade(c, text if status == "completed" else ""); lib = academic.library()      # a clarifying question is not an answer
                row["retrieval"] = m27k.retrieval_scores(c, [lib.passages[lib.by_id[i]] for i in acad.get("ids", [])]) if arm != "k0" else {}
            else: row["grade"] = m27v.grade(c, text, abstained)
            emit(row)
            print(c["cid"], arm, status, row["grade"], assur.get("action", ""), len(part), wall, flush=True)
        done += 1
    if hasattr(llm, "aclose"): await llm.aclose()
    return done, len(cases)


slot = None
if A.mode != "dry":
    slot = open("/tmp/edumas_shared_inference_slot.lock", "a+"); fcntl.flock(slot, fcntl.LOCK_EX | fcntl.LOCK_NB)
done, total = asyncio.run(main())
print(json.dumps({"campaign": A.campaign, "mode": A.mode, "contexts": f"{done}/{total}", "meter": meter.read(), "generation_starts_tokens": used(), "rows": str(ROWS)}))
