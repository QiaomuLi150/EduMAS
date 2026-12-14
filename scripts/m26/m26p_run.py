"""M26-P operator. Modes: dry (scripted stub, no model), rehearse (4 DEV histories, live), live (16 TEST histories, live, single-use).
Hard ceilings (owner authorisation, M26-F brief): 288 offers, 768 generation starts, 1,152,000 admitted generation-token commitments, 8,000 ingested interactions, 0 encoder requests used.
rehearse and live share one ledger. Commitments are never refunded.
  python scripts/m26/m26p_run.py dry|rehearse|live [--base-url URL]"""
from __future__ import annotations
import argparse, asyncio, fcntl, hashlib, json, os, subprocess, sys, tempfile, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT / "src"))
ap = argparse.ArgumentParser(); ap.add_argument("mode", choices=["dry", "rehearse", "live"]); ap.add_argument("--base-url"); A = ap.parse_args()
OUT = ROOT / "results/m26f/p"; OUT.mkdir(parents=True, exist_ok=True)
TMP = Path(tempfile.mkdtemp(prefix="m26p_"))
os.environ.update(EDUMAS_MEMORY="1", EDUMAS_STATE_BACKEND="sqlite", EDUMAS_SQLITE_PATH=str(TMP / "p.sqlite"), EDUMAS_RETRIEVAL="local_alias", EDUMAS_MEMORY_INDEX="0",
                  EDUMAS_HYBRID_EXTRACT="1", EDUMAS_HYBRID_PROFILE="1", EDUMAS_CONTROLLER_PLAN="1")
if A.base_url: os.environ["EDUMAS_LLM_BASE_URL"] = A.base_url
from edumas.auth import Principal
from edumas.bench import m26p as M
from edumas.config import Config
from edumas.edu import live_extract, natural, profile_extract
from edumas.inference import LLM, Ledger, RequestBudget
from edumas.service import Service
from edumas.storage import Repo

CEIL = {"offers": 288, "starts": 768, "tokens": 1_152_000, "interactions": 8000}


class Commitments(Ledger):
    def reconcile(self, reserved, usage, rec):
        super().reconcile(reserved, {"total_tokens": reserved}, rec)      # the ceiling is on ADMITTED commitments: never refunded


head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
dirty = bool(subprocess.run(["git", "status", "--porcelain", "--untracked-files=no"], cwd=ROOT, capture_output=True, text=True).stdout.strip())
RUN = OUT / A.mode if A.mode != "dry" else TMP / "dry"; RUN.mkdir(parents=True, exist_ok=True); ROWS = RUN / "rows.jsonl"; METER = (OUT if A.mode != "dry" else RUN) / "meter.json"
if A.mode == "live":
    assert not dirty, "tracked tree is dirty"
    assert not ROWS.exists(), "single-use: the live comparison has already run"
elif ROWS.exists(): ROWS.rename(RUN / f"rows.{int(time.time())}.jsonl")      # earlier rehearsals are kept
meter = json.loads(METER.read_text()) if METER.exists() else {"offers": 0, "interactions": 0}


def take(kind, n=1):
    if meter[kind] + n > CEIL[kind]: raise SystemExit(f"ceiling reached: {kind}")
    meter[kind] += n; METER.write_text(json.dumps(meter))


def emit(row):
    with ROWS.open("a") as f: f.write(json.dumps(row) + "\n")


cfg = Config.load(); cfg.limits.solver_max_tokens = 700; cfg.limits.call_max_tokens = 700
ledger = Commitments((OUT if A.mode != "dry" else RUN) / "ledger.json", CEIL["starts"], CEIL["tokens"])
USAGE: list = []


class Counting(LLM):
    phase = "other"
    async def chat(self, *a, **k):
        t = time.time(); r = await super().chat(*a, **k)
        USAGE.append({"phase": self.phase, "tag": str(k.get("tag", "")).split(":")[-1], "usage": r.get("usage") or {}, "latency_s": round(time.time() - t, 3)})
        return r


def spent_since(i):
    part = USAGE[i:]
    return {"calls": len(part), "prompt_tokens": sum(int(u["usage"].get("prompt_tokens") or 0) for u in part), "completion_tokens": sum(int(u["usage"].get("completion_tokens") or 0) for u in part),
            "latency_s": round(sum(u["latency_s"] for u in part), 2)}


async def main():
    llm = Counting(cfg, ledger); svc = Service(cfg=cfg, repo=Repo("sqlite", str(TMP / "p.sqlite")), ledger_path=TMP / "svc_ledger.json"); svc.llm = llm; svc.exec.llm = llm
    current = {"arm": None, "profile": ""}; shared: dict = {}
    original = svc._edu_prepare_m23

    def prepare(*a, **k):
        out = original(*a, **k); edu = out["_edu"]; arm = current["arm"]
        skip = M.DECISION_INSTRUCTION if current["probe"] == "skip" else ""
        if arm == "F2":
            edu["blocks"]["plan"] = M.flex_block(edu["plan"], edu["graded"]) + skip
            shared[current["key"]] = (edu["blocks"]["plan"], edu["protected"], edu["plan"])
        elif arm == "F0":      # byte-identical instructions, optional exercise and answer guard as F2: only the learner information differs
            edu["blocks"]["state"] = "LEARNER PROFILE (maintained from this learner's history):\n" + (current["profile"] or "(empty)")
            edu["blocks"]["plan"], edu["protected"], edu["plan"] = shared[current["key"]]; out["_mem_override"] = ""
        else: edu["blocks"]["plan"] += skip
        current["instructions_sha256"] = hashlib.sha256(edu["blocks"]["plan"].encode()).hexdigest()[:16]; current["guarded_item"] = (edu["protected"] or {}).get("item_id")
        return out
    svc._edu_prepare_m23 = prepare

    def learner(tag):
        lid = f"m26p_{tag}"; pr = Principal("p" + lid, frozenset({lid})); sid = svc.repo.create_session(); svc.memory.bind_session(sid, lid, pr); return lid, pr, sid

    async def ingest_typed(h, lid, pr, sid):
        """The production write path, one message at a time: hybrid answer extraction where an exercise is on screen, otherwise model-assisted preference/goal extraction when the rules find nothing."""
        trace = []; now = time.time()
        for t in h["turns"]:
            take("interactions"); run_id = f"h-{lid}-{t['i']}"; cur, _, _ = svc._edu_for(t["course"]); p = t["pending"]; ts = M.turn_time(now, h, t["i"])
            pend = {k: p[k] for k in ("item_id", "concept", "hints_used", "solution_shown")} if p else None
            result = None
            if pend:
                result = await live_extract.extract_attempt(llm, cur, t["text"], pend, RequestBudget(max_calls=1, deadline_s=60)); svc._hybrid_cache = getattr(svc, "_hybrid_cache", {}); svc._hybrid_cache[run_id] = result
            if not (result and (result["model_called"] or result["attempts"])):
                rules = natural.extract(cur, t["text"], pend)
                if profile_extract.needs_model(t["text"], bool(rules.preferences or rules.goals)):
                    pe = await profile_extract.extract_profile(llm, cur, t["text"], ts, RequestBudget(max_calls=1, deadline_s=60)); svc._profile_cache = getattr(svc, "_profile_cache", {}); svc._profile_cache[run_id] = pe
            c = svc._m23_commit(lid, sid, t["text"], pend, ts, run_id, run_id, pr, course=t["course"])
            trace.append({"i": t["i"], "kind": t["kind"], "attempt": (c["graded"] or {}).get("answer"), "prefs": [(x["key"], x["value"], x["scope"]) for x in c["ex"].preferences], "goals": len(c["ex"].goals)})
        return trace

    histories = M.cohort("dev" if A.mode == "rehearse" else "test")
    if A.mode == "dry": histories = histories[:2]
    for n, h in enumerate(histories):      # history-major: if a ceiling is reached every arm has the same completed histories
        base = {"hid": h["hid"], "course": h["course"], "variant": h["variant"], "n": h["n"]}
        # maintenance
        take("offers"); llm.phase = "F0_maintenance"; mark = len(USAGE); t0 = time.time()
        async def chat(msgs):
            r = await llm.chat(msgs, RequestBudget(max_calls=1, deadline_s=90), max_tokens=700, temperature=0.0, tag="maintain", json_mode=True); return r["text"]
        for _ in h["turns"]: take("interactions")
        profile, _calls = await M.maintain_profile(h["turns"], chat)
        emit({**base, "kind": "maintenance", "arm": "F0", **spent_since(mark), "wall_s": round(time.time() - t0, 2), "state": profile})
        learners = {}
        take("offers"); llm.phase = "typed_extraction"; mark = len(USAGE); t0 = time.time()
        learners["F1"] = learner(f"{n}F1"); trace = await ingest_typed(h, *learners["F1"])
        cost = spent_since(mark); wall = round(time.time() - t0, 2)
        # F2 uses the same typed state: replay the identical extraction results (no new model calls) into its own learner
        learners["F2"] = learners["F1"]
        cur, _, prof = svc._edu_for(h["course"]); lid, pr, _ = learners["F1"]
        eff = prof.preferences(lid, time.time(), None, pr)["effective"]; obs = svc._ensure_edu()[1].observations(lid, None, pr)
        state = {"preference": (eff.get("pref.style") or {}).get("value"), "observations": [(o["item_id"], o["outcome"] == "correct", o["assistance"] != "independent") for o in obs if o["kind"] != "self_report"]}
        emit({**base, "kind": "maintenance", "arm": "F1=F2", **cost, "wall_s": wall, "state": state, "trace": trace})
        learners["F0"] = learner(f"{n}F0")
        for pi, probe in enumerate((M.HINT, M.SKIP)):
            for arm in M.ORDERS[(n + pi) % 3]:
                take("offers"); llm.phase = f"{arm}_reply"; mark = len(USAGE); t0 = time.time()
                current.update(arm=arm, profile=profile, probe=probe["id"], key=(h["hid"], probe["id"]), instructions_sha256=None, guarded_item=None)
                lid, pr, _ = learners[arm]; sid = svc.repo.create_session(); svc.memory.bind_session(sid, lid, pr)      # each probe is a fresh conversation: probes cannot see each other
                os.environ["EDUMAS_HYBRID_EXTRACT"] = "0"; os.environ["EDUMAS_HYBRID_PROFILE"] = "0"      # the probe message carries nothing to extract
                try:
                    r = await svc.turn(sid, {"text": probe["message"], "edu": {"course": h["course"], "concept": h["target"], "item_id": h["item_id"]}}, principal=pr, arm="A5",
                                       controls={"memory": "m3", "escalation": "selective_nr", "pedagogy": "p1p", "semantic_index": False})
                    text, status, err = r.answer or "", r.status, None
                    ev = {e["kind"]: e["data"] for e in svc.repo.events(r.run_id)}
                    raw, guard = (ev.get("edu_raw_draft") or {}).get("text"), (ev.get("edu_guard") or {}).get("note")
                except Exception as e:
                    text, status, err, raw, guard = "", "error", f"{type(e).__name__}: {str(e)[:150]}", None, None
                finally:
                    os.environ["EDUMAS_HYBRID_EXTRACT"] = "1"; os.environ["EDUMAS_HYBRID_PROFILE"] = "1"
                emit({**base, "kind": "probe", "arm": arm, "probe": probe["id"], "instructions_sha256": current["instructions_sha256"], "guarded_item": current["guarded_item"], "status": status, "error": err, "published": text, "raw": raw, "guard": guard, **spent_since(mark), "wall_s": round(time.time() - t0, 2), "grade": M.grade(h, probe["id"], text)})
                print(h["hid"], probe["id"], arm, status, M.grade(h, probe["id"], text)["acceptable"], flush=True)
    await llm.aclose()

slot = None
if A.mode != "dry":
    slot = open("/tmp/edumas_shared_inference_slot.lock", "a+"); fcntl.flock(slot, fcntl.LOCK_EX | fcntl.LOCK_NB)
try: asyncio.run(main())
finally:
    led = json.loads(ledger.path.read_text()) if ledger.path.exists() else {}
    summary = {"mode": A.mode, "commit": head, "dirty": dirty, "model": cfg.llm_model, "meter": meter, "generation_starts": led.get("attempts"), "admitted_token_commitments": led.get("tokens"), "ceilings": CEIL}
    (RUN / "summary.json").write_text(json.dumps(summary, indent=1) + "\n"); print(json.dumps(summary, indent=1)); print("rows:", ROWS)
