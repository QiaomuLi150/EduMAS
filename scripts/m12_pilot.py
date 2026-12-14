"""M12 actual-model durability pilot: D0F (fenced full restart) vs D1 (checkpoint resume) under matched SIGKILL schedules, REAL model, shared ledger (config_M11.env).
Counts: provider S/E log (survives death) + wf_provider_attempts journal states + artifacts/checkpoints + messages. One repetition per (stage, arm): descriptive only.
  m12_pilot.py [--stages a,b,...] [--out DIR]"""
import argparse, json, os, shutil, sqlite3, subprocess, sys, tempfile, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; PY = sys.executable; W = str(ROOT / "scripts/m12_pilot_worker.py"); sys.path.insert(0, str(ROOT / "src"))
REQ = {"text": "A ball is dropped from rest from 45 m. How long to fall? g=9.81", "student_attempt": "t = 45/9.81", "intent": "hint", "constraint": "hint_only"}
STAGES = ["post_diagnostic_commit", "mid_solver_call", "post_solver_curriculum", "post_teaching_commit", "pre_publish"]
LEDGER = ROOT / "data/ledger_m11.json"
def used(): return json.loads(LEDGER.read_text())["attempts"]
def spawn(db, log, sid, arm, kill="", wf=None, lease=3.0):
    cmd = [PY, W, "--db", db, "--log", log, "--sid", sid, "--arm", arm, "--kill", kill, "--lease", str(lease), "--req", json.dumps(REQ)] + (["--wf", wf] if wf else [])
    return subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, cwd=ROOT, env={**os.environ, "M12_DEADLINE": "150", "M12_NODE_TIMEOUT": "90"})
def calls(log):
    L = [l.split() for l in open(log)] if os.path.exists(log) else []
    return sum(x[0] == "S" for x in L), sum(x[0] == "E" for x in L)
def facts(db, sid, wf):
    c = sqlite3.connect(db); q = lambda s, a=(): c.execute(s, a).fetchall()
    prov = dict(q("SELECT state,count(*) FROM wf_provider_attempts WHERE wf_id=? GROUP BY state", (wf,))) if wf else {}
    return {"version": q("SELECT version FROM sessions WHERE session_id=?", (sid,))[0][0], "msgs": [m[0] for m in q("SELECT content FROM messages WHERE session_id=? AND role='assistant'", (sid,))],
            "artifacts": q("SELECT node,status,generation FROM artifacts WHERE session_id=?", (sid,)), "provider_states": prov, "wf": q("SELECT status,epoch,attempts FROM wf_workflows WHERE wf_id=?", (wf,))}
def one(arm, stage, wd):
    from edumas.storage import Repo; from edumas.durable import Durable
    db = str(wd / "d.db"); log = str(wd / "c.log"); repo = Repo("sqlite", db); sid = repo.create_session(); dur = Durable(repo, lease_s=3.0)
    wf = dur.submit("TUTOR", REQ, sid, "selective", "compiled", wf_args=(True, True)); a0 = used(); t0 = time.time(); out = {"arm": arm, "stage": stage}
    if stage:
        p = spawn(db, log, sid, arm, stage, wf=wf); p.communicate(); out["killed_rc"] = p.returncode; t_kill = time.time(); pre = facts(db, sid, wf); out["artifacts_before_death"] = len(pre["artifacts"]); time.sleep(3.3)
    else: t_kill = t0
    for _ in range(30):
        dur.recover_expired()
        if dur.get(wf)["status"] in ("succeeded", "failed", "dead"): break
        p2 = spawn(db, log, sid, arm, "", wf=wf); o, e = p2.communicate(); out["worker_stdout"] = o.strip()[-160:]; out["worker_stderr"] = e.strip()[-200:]
        if '"no_lease"' not in o: break
        time.sleep(0.5)
    end = time.time(); post = facts(db, sid, wf); S, E = calls(log); ev = [e for e in repo.events(dur.get(wf)["run_id"]) if e["kind"] == "run_resumed"]
    out.update(provider_calls_started=S, provider_calls_returned=E, ledger_attempts_charged=used() - a0, assistant_messages=len(post["msgs"]), session_version=post["version"], wf=post["wf"], provider_states=post["provider_states"],
               restored=ev[-1]["data"]["restored"] if ev else [], artifacts_total=len(post["artifacts"]), recovery_latency_s=round(end - t_kill, 2), total_s=round(end - t0, 2), answer=(post["msgs"] or [""])[-1][:100], terminal_ok=len(post["msgs"]) == 1 and post["version"] == 1)
    return out
if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--stages", default=",".join(STAGES)); ap.add_argument("--out", default=str(ROOT / "reports/EDUMAS3_M12/pilot")); ap.add_argument("--cap", type=int, default=392); a = ap.parse_args()
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True); rows = out / "rows.jsonl"
    done = {(json.loads(l)["arm"], json.loads(l)["stage"]) for l in open(rows)} if rows.exists() else set()
    plan = [("D1", "")] + [(arm, s) for s in a.stages.split(",") for arm in ("D0F", "D1")]
    for arm, stage in plan:
        if (arm, stage or "clean") in done: continue
        if used() > a.cap: print("BUDGET GUARD: stop before", arm, stage); break
        if (out.parent / "PAUSE").exists(): print("PAUSED"); break
        wd = Path(tempfile.mkdtemp(prefix="m12p_")); r = one(arm, stage, wd); r["stage"] = stage or "clean"; shutil.rmtree(wd, ignore_errors=True)
        with rows.open("a") as f: f.write(json.dumps(r) + "\n")
        print(arm, r["stage"], "ok", r["terminal_ok"], "calls", r["provider_calls_started"], "charged", r["ledger_attempts_charged"], "restored", r["restored"], "lat", r["recovery_latency_s"], flush=True)
