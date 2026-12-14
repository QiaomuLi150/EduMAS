"""M10 D0 vs D1 failure-injection evaluation. REAL OS processes, SIGKILL at execution stages, scripted provider (no live inference).
  m10_failure_injection.py [--reps N] [--out DIR]
D0 = pre-M10 recovery: supervisor sees the worker die and restarts the whole request from scratch as a NEW run (no checkpoints).
D1 = durable: lease expiry -> another worker acquires (epoch+1) and RESUMES the same workflow from verified checkpoints.
Counts come from the provider's append-only call log (survives SIGKILL) and the database, never from the workers' memory."""
import argparse, json, os, subprocess, sys, tempfile, time, sqlite3, shutil
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; PY = sys.executable; W = str(ROOT / "scripts/m10_worker.py")
REQ = {"text": "A ball is dropped from rest from 45 m. How long to fall? g=9.81", "student_attempt": "t = 45/9.81", "intent": "hint", "constraint": "hint_only"}
STAGES = ["post_diagnostic_commit", "mid_diagnostic_call", "mid_solver_call", "post_solver_curriculum", "post_teaching_commit", "pre_publish", "post_publish", "during_recovery"]
sys.path.insert(0, str(ROOT / "src"))


def spawn(db, log, sid, arm, kill="", wf=None, run_id="", lease=1.0, slow=0.0, leak=False):
    cmd = [PY, W, "--db", db, "--log", log, "--sid", sid, "--arm", arm, "--kill", kill, "--lease", str(lease), "--slow", str(slow), "--req", json.dumps(REQ)]
    if wf: cmd += ["--wf", wf]
    if run_id: cmd += ["--run_id", run_id]
    if leak: cmd += ["--leak"]
    return subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, cwd=ROOT)


def calls(log):
    L = [l.split() for l in open(log)] if os.path.exists(log) else []
    return sum(1 for x in L if x[0] == "S"), sum(1 for x in L if x[0] == "E")


def db_facts(db, sid):
    c = sqlite3.connect(db); q = lambda s, a=(): c.execute(s, a).fetchall()
    ver = q("SELECT version FROM sessions WHERE session_id=?", (sid,))[0][0]
    msgs = q("SELECT role,content,run_id FROM messages WHERE session_id=? ORDER BY created_at", (sid,))
    runs = q("SELECT run_id,status FROM runs WHERE session_id=?", (sid,))
    arts = q("SELECT run_id,node,status,generation,artifact_id FROM artifacts WHERE session_id=?", (sid,))
    c.close(); return {"version": ver, "assistant_msgs": [m[1] for m in msgs if m[0] == "assistant"], "runs": runs, "artifacts": arts}


def one(arm, stage, workdir, lease=1.0):
    from edumas.storage import Repo; from edumas.durable import Durable
    db = str(workdir / "d.db"); log = str(workdir / "calls.log"); repo = Repo("sqlite", db); sid = repo.create_session(); leak = stage == "during_recovery"
    t_all = time.time(); out = {"arm": arm, "stage": stage}
    if arm == "D1":
        dur = Durable(repo, lease_s=lease); wf = dur.submit("TUTOR", REQ, sid, "selective", "compiled", wf_args=(True, True)); run_id = dur.get(wf)["run_id"]
        p = spawn(db, log, sid, "D1", stage, wf=wf, lease=lease, leak=leak); p.wait(); t_kill = time.time()
        out["killed_rc"] = p.returncode; pre = db_facts(db, sid)
        {(a[0], a[1], a[3]) for a in pre["artifacts"]}
        time.sleep(lease + 0.2)
        # recovery: a fresh process does recover_expired + acquire + resume
        p2 = None
        for _ in range(60):
            dur.recover_expired()
            if dur.get(wf)["status"] in ("succeeded", "failed", "dead"): o = e = ""; break      # nothing to resume: terminal state already durable
            p2 = spawn(db, log, sid, "D1", "", wf=wf, lease=lease, leak=leak); o, e = p2.communicate()
            if '"no_lease"' not in o: break
            time.sleep(0.2)
        out["recovery_stdout"] = o.strip()[-200:]; out["recovery_stderr"] = e.strip()[-300:]
        end = time.time(); w = dur.get(wf); out["wf_status"] = w["status"]; out["epoch"] = w["epoch"]
        ev = [e for e in repo.events(run_id) if e["kind"] == "run_resumed"]; out["restored"] = ev[-1]["data"]["restored"] if ev else []
    else:
        p = spawn(db, log, sid, "D0", stage, run_id="run_first", leak=leak); p.communicate(); t_kill = time.time(); out["killed_rc"] = p.returncode
        pre = db_facts(db, sid); {(a[0], a[1], a[3]) for a in pre["artifacts"]}
        if pre["version"] == 0 and not pre["assistant_msgs"]:
            pass
        p2 = spawn(db, log, sid, "D0", "", run_id="run_retry", leak=leak); o, e = p2.communicate(); end = time.time()
        out["recovery_stdout"] = o.strip()[-200:]; out["recovery_stderr"] = e.strip()[-300:]; out["restored"] = []; out["wf_status"] = None
    post = db_facts(db, sid); S, E = calls(log)
    [a for a in post["artifacts"] if a[2] in ("checks_passed", "unverified", "schema_valid", "superseded", "rejected")]
    pre_aids = {a[4] for a in pre["artifacts"]}
    nodes_pre = {(a[1]) for a in pre["artifacts"] if a[2] in ("checks_passed", "unverified", "schema_valid")}
    per_node = {}
    for a in post["artifacts"]: per_node[a[1]] = per_node.get(a[1], 0) + 1
    out.update(provider_calls_started=S, provider_calls_returned=E, calls_before_death=None,
               assistant_messages=len(post["assistant_msgs"]), session_version=post["version"],
               artifacts_committed_before_death=len(pre["artifacts"]),
               recomputed_nodes=len({x[1] for x in post["artifacts"] if x[4] not in pre_aids} & nodes_pre), preserved_artifacts=len(out["restored"]),
               recovery_latency_s=round(end - t_kill, 3), total_s=round(end - t_all, 3), final_answer=(post["assistant_msgs"] or [""])[-1][:80], runs=post["runs"])
    return out, pre, post


def analyse(rows, clean):
    for r in rows:
        c = clean[r["stage"] == "during_recovery"]
        r["duplicate_inference_attempts"] = r["provider_calls_started"] - c["calls"]
        r["duplicate_logical_commits"] = max(0, r["assistant_messages"] - 1); r["extra_session_version_bumps"] = max(0, r["session_version"] - 1)
        r["recovered"] = r["assistant_messages"] >= 1
        r["terminal_correct"] = r["assistant_messages"] == 1 and r["session_version"] == 1 and r["final_answer"] == c["answer"]
    return rows


def clean_baseline(leak):
    d = Path(tempfile.mkdtemp(prefix="m10clean_")); from edumas.storage import Repo
    db = str(d / "d.db"); log = str(d / "c.log"); repo = Repo("sqlite", db); sid = repo.create_session()
    p = spawn(db, log, sid, "D0", "", run_id="run_clean", leak=leak); p.communicate(); f = db_facts(db, sid); S, E = calls(log); shutil.rmtree(d)
    return {"calls": S, "answer": (f["assistant_msgs"] or [""])[-1][:80], "artifacts": len(f["artifacts"])}


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--reps", type=int, default=3); ap.add_argument("--out", default=str(ROOT / "reports/EDUMAS3_M10/failure_injection")); a = ap.parse_args()
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True); clean = {False: clean_baseline(False), True: clean_baseline(True)}; rows = []
    for rep in range(a.reps):
        for stage in STAGES:
            for arm in ("D0", "D1"):
                d = Path(tempfile.mkdtemp(prefix="m10_")); r, pre, post = one(arm, stage, d); r["rep"] = rep; rows.append(r); shutil.rmtree(d)
                print(rep, arm, stage, "rc", r["killed_rc"], "recovered", r["assistant_messages"] >= 1, "calls", r["provider_calls_started"], "lat", r["recovery_latency_s"], flush=True)
    rows = analyse(rows, clean)
    (out / "rows.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n"); (out / "clean_baseline.json").write_text(json.dumps({"no_leak": clean[False], "leak": clean[True]}, indent=1))
