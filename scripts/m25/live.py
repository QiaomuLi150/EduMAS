"""M25 governed operator for campaigns d (qualification), e (extraction), g (information isolation), l (personalization economics).

  rehearsal: scripted model and encoder, no network.     python scripts/m25/live.py --campaign e
  live:      needs --authorization <record>              python scripts/m25/live.py --campaign e --mode live --authorization results/m25/e/AUTHORIZATION_RECORD.json
  record:    write an UNSIGNED template for the owner    python scripts/m25/live.py --campaign e --prepare-record

Ceilings are hard and checked BEFORE dispatch; no transfers between campaigns. A live output directory is single-use: the marker is never deleted by this tool.
Every completed row is appended to rows.jsonl immediately, so an interrupted run keeps what it produced."""
from __future__ import annotations
import argparse, asyncio, fcntl, hashlib, json, os, subprocess, sys, time, traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT / "src"))
from edumas.bench import m25e as E, m25g as MG, m25l as ML, live_arms as LA
from edumas.edu import extract_hybrid as H, restrict as R

CEIL = {
    "d": {"offers": 32, "starts": 128, "commitments": 192_000, "encoder_requests": 128, "encoder_tokens": 32_000, "interactions": 400},
    "e": {"offers": 208, "starts": 416, "commitments": 624_000, "encoder_requests": 64, "encoder_tokens": 16_000, "interactions": 500},
    "g": {"offers": 208, "starts": 832, "commitments": 1_248_000, "encoder_requests": 256, "encoder_tokens": 64_000, "interactions": 1_000},
    "l": {"offers": 600, "starts": 1_800, "commitments": 2_700_000, "encoder_requests": 20_000, "encoder_tokens": 6_000_000, "interactions": 20_000},
}
MAXTOK = {"extract": H.MAX_TOKENS, "tutor": 300, "probe": 400, "maintain_summary": 400, "maintain_profile": 700}
DATA_INPUTS = ["data/edupersonal/m25e/labels.json", "data/edupersonal/m25e/local/cases.json", "data/raw/mrbench/MRBench_V2.json"]

ap = argparse.ArgumentParser(); ap.add_argument("--campaign", choices=list(CEIL), required=True); ap.add_argument("--mode", choices=["rehearsal", "live"], default="rehearsal")
ap.add_argument("--authorization"); ap.add_argument("--out"); ap.add_argument("--prepare-record", action="store_true")
a = ap.parse_args(); C = a.campaign; LIVE = a.mode == "live"
OUT = Path(a.out) if a.out else ROOT / "results/m25" / C
sha_file = lambda p: hashlib.sha256((ROOT / p).read_bytes()).hexdigest()
HEAD = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
DIRTY = bool(subprocess.run(["git", "status", "--porcelain", "--untracked-files=no"], cwd=ROOT, capture_output=True, text=True).stdout.strip())
DATA = {p: sha_file(p) for p in DATA_INPUTS}

if a.prepare_record:
    OUT.mkdir(parents=True, exist_ok=True)
    rec = {"status": "PREPARED, NOT AUTHORIZED", "campaign": f"m25-{C}", "candidate_commit": HEAD, "data_sha256": DATA, "ceilings": CEIL[C], "valid_for_single_run": True, "authorized_by": None, "preflight": None}
    (OUT / "AUTHORIZATION_RECORD.PREPARED.json").write_text(json.dumps(rec, indent=1) + "\n"); print(json.dumps(rec, indent=1)); sys.exit(0)

if LIVE:
    auth = json.loads(Path(a.authorization).read_text())
    assert not DIRTY, "tracked tree is dirty"
    for k, v in (("campaign", f"m25-{C}"), ("candidate_commit", HEAD), ("data_sha256", DATA), ("ceilings", CEIL[C]), ("valid_for_single_run", True)): assert auth[k] == v, k
    assert auth.get("authorized_by"), "no authorizer recorded"
    if C != "d": assert auth.get("preflight"), "principal campaigns need a recorded preflight (independent review, or its recorded absence)"
    assert not (OUT / "rows.jsonl").exists(), "single-use: this live output directory already has rows"
OUT.mkdir(parents=True, exist_ok=True)
ROWS = OUT / ("rows.jsonl" if LIVE else "rehearsal_rows.jsonl")
if not LIVE: ROWS.write_text("")


class Meter:
    def __init__(s): s.c = {k: 0 for k in CEIL[C]}
    def take(s, **k):
        for n, v in k.items():
            if s.c[n] + v > CEIL[C][n]: raise CeilingReached(f"{n}: {s.c[n]}+{v}>{CEIL[C][n]}")
        for n, v in k.items(): s.c[n] += v
class CeilingReached(RuntimeError): pass
M = Meter(); USED = {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}

if LIVE:
    import httpx
    from edumas.config import Config
    from edumas.inference import LLM, Ledger, RequestBudget
    cfg = Config.load(); llm = LLM(cfg, Ledger(OUT / "ledger.json", CEIL[C]["starts"], 10 ** 8))
    async def _raw_chat(msgs, max_tokens, json_mode):
        n_in, _ = await llm._input_bound(msgs, json.dumps(msgs).encode()); M.take(starts=1, commitments=n_in + max_tokens)
        r = await llm.chat(msgs, RequestBudget(max_calls=1, deadline_s=150), max_tokens=max_tokens, temperature=0.0, tag=f"m25{C}", json_mode=json_mode)
        return r["text"], r.get("usage") or {}
    async def _raw_embed(texts):
        M.take(encoder_requests=1, encoder_tokens=sum(len(t.encode()) // 2 + 8 for t in texts)); return await llm.embed(texts, purpose=f"m25{C}")
else:
    async def _raw_chat(msgs, max_tokens, json_mode):
        M.take(starts=1, commitments=sum(len(m["content"]) for m in msgs) // 3 + max_tokens); s = msgs[0]["content"]
        usage = {"prompt_tokens": sum(len(m["content"]) for m in msgs) // 4, "completion_tokens": 40}; usage["total_tokens"] = usage["prompt_tokens"] + 40
        if "extract observations" in s: return '{"observations":[]}', usage
        if "structured learner profile" in s: return '{"preference":{"style":"example","source_turn":1},"concepts":{}}', usage
        if "profile summary" in s: return "Summary: some independent attempts. current preference: example", usage
        if "DECISION: MOVE_ON" in msgs[-1]["content"]: return "DECISION: PRACTICE\nTry this one on your own first.", usage
        return "Which quantity changes here? Try writing the relation in your own words, then tell me what you get.", usage
    async def _raw_embed(texts):
        M.take(encoder_requests=1, encoder_tokens=sum(len(t.encode()) // 2 + 8 for t in texts)); return [[float(sum(map(ord, t)) % 13), float(len(t) % 7), 1.0] for t in texts]


async def call(msgs, kind, json_mode=False):
    """One offer = one generation request."""
    M.take(offers=1); t0 = time.time(); text, usage = await _raw_chat(msgs, MAXTOK[kind], json_mode)
    for k in USED: USED[k] += int(usage.get(k) or 0)
    return text, usage, round(time.time() - t0, 3)


def emit(row):
    with open(ROWS, "a") as f: f.write(json.dumps(row, ensure_ascii=False, default=str) + "\n"); f.flush(); os.fsync(f.fileno())


async def guarded(row, fn):
    """A failed offer is recorded and kept; it is never silently retried. Ceiling exhaustion stops the campaign."""
    try: row.update(await fn()); row["ok"] = True
    except CeilingReached as e: row.update(ok=False, error=f"ceiling: {e}"); emit(row); raise
    except (KeyboardInterrupt, SystemExit): raise
    except BaseException as e:
        f = traceback.extract_tb(e.__traceback__)[-1]
        row.update(ok=False, error=f"{type(e).__name__}: {str(e)[:200]}", error_at=f"{Path(f.filename).name}:{f.lineno}")
    emit(row)


# ------------------------------------------------------------------ E
async def run_e(cases, stage="test"):
    for c in cases:
        M.take(interactions=1)
        base = {"campaign": "e", "stage": stage, "case": c["id"], "stratum": c["stratum"]}
        async def x1():
            text, usage, lat = await call(H.build_messages(c["context"], c["message"]), "extract", True)
            props, errs = H.parse(text)
            return {"reply": text, "usage": usage, "latency_s": lat, "parse_errors": errs, "pred": H.from_proposals(props, c["message"]), "called": True}
        async def x2():
            t0 = time.time(); det = H.x0n(c["context"], c["message"]); det_s = time.time() - t0
            if not H.needs_model(det, c["message"]): return {"pred": det, "called": False, "usage": {}, "latency_s": round(det_s, 4)}
            text, usage, lat = await call(H.build_messages(c["context"], c["message"]), "extract", True)
            props, errs = H.parse(text)
            return {"reply": text, "usage": usage, "latency_s": round(lat + det_s, 3), "parse_errors": errs, "pred": H.merge(det, H.from_proposals(props, c["message"])), "called": True}
        await guarded({**base, "arm": "X1"}, x1)
        await guarded({**base, "arm": "X2"}, x2)


# ------------------------------------------------------------------ G
async def run_g(cases, stage="test"):
    for c in cases:
        M.take(interactions=1); t = c["task"]
        for mode, off, on in (("full", "G0", "G1"), ("restricted", "G2", "G3")):
            base = {"campaign": "g", "stage": stage, "case": c["cid"], "stratum": c["stratum"]}
            async def gen():
                text, usage, lat = await call(R.build_messages(t, mode), "tutor")
                return {"text": text, "usage": usage, "latency_s": lat, "grade": MG.grade(c, text)}
            row = {**base, "arm": off}
            await guarded(row, gen)
            if row["ok"]:
                g = R.guard(t, row["text"])
                emit({**base, "arm": on, "ok": True, "text": g["text"], "intervened": g["intervened"], "fallback": g["fallback"], "usage": row["usage"], "latency_s": row["latency_s"], "grade": MG.grade(c, g["text"]), "shares_generation_with": off})
            else:
                emit({**base, "arm": on, "ok": False, "error": "no generation to guard"})


# ------------------------------------------------------------------ L
async def run_l(histories, stage, arms):
    for h in histories:      # history-major: if a ceiling is reached, every arm has the same completed histories
        M.take(interactions=h["n"]); cache: dict = {}
        base = {"campaign": "l", "stage": stage, "hid": h["hid"], "n": h["n"]}
        states = {}
        for arm, system, label in (("L3", ML.SUMMARY_SYSTEM, "SUMMARY"), ("L4", ML.PROFILE_SYSTEM, "PROFILE")):
            if arm not in arms: continue
            usage_acc = {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0, "latency_s": 0.0}
            async def chat(msgs, tag):
                text, usage, lat = await call(msgs, "maintain_profile" if label == "PROFILE" else "maintain_summary", label == "PROFILE")
                for k in ("prompt_tokens", "completion_tokens", "total_tokens"): usage_acc[k] += int(usage.get(k) or 0)
                usage_acc["latency_s"] += lat; return text, usage
            async def build():
                state, calls = await ML.maintain(h["turns"], system, chat, label); states[arm] = state
                return {"kind": "maintenance", "calls": calls, "usage": usage_acc, "state": state}
            await guarded({**base, "arm": arm}, build)
        t0 = time.time(); l5 = ML.typed_state(h["turns"]); l5_cpu = round(time.time() - t0, 4)
        if "L5" in arms: emit({**base, "arm": "L5", "kind": "maintenance", "ok": True, "calls": 0, "cpu_s": l5_cpu, "state": l5})
        for probe in ML.probes(h):
            for arm in arms:
                async def run_probe():
                    enc = (M.c["encoder_requests"], M.c["encoder_tokens"]); t1 = time.time()
                    if arm == "L1": block = ML.window_block(h["turns"])
                    elif arm == "L2": block = await ML.retrieval_block(h["turns"], ML.retrieval_query(h, probe), _raw_embed, cache)
                    elif arm in ("L3", "L4"):
                        if arm not in states: raise RuntimeError("maintenance failed for this arm")
                        block = states[arm]
                    elif arm == "L5": block = l5 + "\nCONTROLLER PLAN: " + ML.controller_plan(l5, h["truth"]["target"])
                    else: block = l5
                    prep = round(time.time() - t1, 3)
                    text, usage, lat = await call(LA.build_messages(block, ML.exercise_block(h, probe), probe["message"]), "probe")
                    return {"text": text, "usage": usage, "latency_s": lat, "prep_s": prep, "context": block, "encoder_requests": M.c["encoder_requests"] - enc[0], "encoder_tokens": M.c["encoder_tokens"] - enc[1], "grade": ML.grade(h, probe, text)}
                await guarded({**base, "arm": arm, "kind": "probe", "probe": probe["id"]}, run_probe)


# ------------------------------------------------------------------ D: qualification on DEV material only
async def run_d():
    await run_e(E.load("dev")[::10][:6], "qualification")          # up to 12 offers
    await run_g(MG.dev_cohort(3), "qualification")                  # 6 offers
    h = ML.gen("dev", 50, 0)
    await run_l([h], "qualification", ("L3", "L4", "L5"))           # 4 maintenance + 6 probes


def with_slot(coro_fn):
    slot = None
    if LIVE: slot = open("/tmp/edumas_shared_inference_slot.lock", "a+"); fcntl.flock(slot, fcntl.LOCK_EX | fcntl.LOCK_NB)
    try: return asyncio.run(coro_fn())
    finally:
        if slot: fcntl.flock(slot, fcntl.LOCK_UN)


async def main():
    if C == "d": await run_d()
    elif C == "e": await run_e(E.live_sample(E.load("test")))
    elif C == "g": await run_g(MG.cohort())
    else:
        await run_l(ML.cohort("dev"), "dev", ("L1", "L2", "L3", "L4"))      # fixes the comparator before any test offer
        await run_l(ML.cohort("test"), "test", ML.ARMS)

identity = None
if LIVE:
    ids = [m["id"] for m in httpx.get(cfg.llm_base_url.rstrip("/") + "/models", timeout=10).json()["data"]]
    assert cfg.llm_model in ids, ("model not served", ids); identity = {"llm_model": cfg.llm_model, "embed_model": cfg.embed_model}
t0 = time.time(); stopped = None
try: with_slot(main)
except CeilingReached as e: stopped = str(e)
rows = [json.loads(l) for l in ROWS.read_text().splitlines()]
summary = {"campaign": f"m25-{C}", "mode": a.mode, "commit": HEAD, "dirty_tree": DIRTY, "data_sha256": DATA, "identity": identity, "meter": M.c, "ceilings": CEIL[C], "provider_usage": USED,
           "rows": len(rows), "failed_rows": sum(not r["ok"] for r in rows), "stopped_at_ceiling": stopped, "wall_s": round(time.time() - t0, 1),
           "first_errors": [r.get("error") for r in rows if not r["ok"]][:5]}
(OUT / f"{a.mode}_summary.json").write_text(json.dumps(summary, indent=1) + "\n"); print(json.dumps(summary, indent=1))
