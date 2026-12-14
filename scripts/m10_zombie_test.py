"""M10 fencing: a worker is frozen (SIGSTOP) after its first checkpoint, its lease expires, a second worker takes over (epoch 2) and finishes, the first is resumed (SIGCONT).
Measures stale publication: any artifact/checkpoint/message written by epoch 1 AFTER epoch 2 was acquired, and whether the zombie's publish was rejected."""
import json, os, signal, sqlite3, sys, tempfile, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT / "src")); sys.path.insert(0, str(ROOT / "scripts"))
import m10_failure_injection as F
from edumas.storage import Repo; from edumas.durable import Durable


def run(out):
    d = Path(tempfile.mkdtemp(prefix="m10z_")); db = str(d / "d.db"); log = str(d / "c.log"); repo = Repo("sqlite", db); sid = repo.create_session(); dur = Durable(repo, lease_s=1.0)
    wf = dur.submit("TUTOR", F.REQ, sid, "selective", "compiled", wf_args=(True, True))
    A = F.spawn(db, log, sid, "D1", "freeze_mid_solver", wf=wf, lease=1.0)
    t0 = time.time()
    while time.time() - t0 < 30 and not open(f"/proc/{A.pid}/stat").read().split(")")[1].split()[0] == "T": time.sleep(0.05)   # wait until the worker froze itself
    time.time()
    time.sleep(1.4); dur.recover_expired()
    B = F.spawn(db, log, sid, "D1", "", wf=wf, lease=1.0); ob, eb = B.communicate(); time.time()
    snap = sqlite3.connect(db).execute("SELECT count(*) FROM wf_nodes WHERE epoch=1").fetchone()[0]
    os.kill(A.pid, signal.SIGCONT); oa, ea = A.communicate(timeout=60)
    c = sqlite3.connect(db); q = lambda s, a=(): c.execute(s, a).fetchall()
    res = {"zombie_stdout": oa.strip()[-300:], "takeover_stdout": ob.strip()[-300:], "epoch_final": dur.get(wf)["epoch"], "status": dur.get(wf)["status"],
           "epoch1_checkpoints_before_resume": snap, "epoch1_checkpoints_after_resume": q("SELECT count(*) FROM wf_nodes WHERE epoch=1")[0][0],
           "epoch2_checkpoints": q("SELECT count(*) FROM wf_nodes WHERE epoch=2")[0][0],
           "assistant_messages": q("SELECT count(*) FROM messages WHERE role='assistant'")[0][0], "session_version": q("SELECT version FROM sessions WHERE session_id=?", (sid,))[0][0],
           "provider_calls_started": F.calls(log)[0], "stale_publications": max(0, q("SELECT count(*) FROM messages WHERE role='assistant'")[0][0] - 1)}
    res["stale_checkpoint_writes_after_takeover"] = res["epoch1_checkpoints_after_resume"] - res["epoch1_checkpoints_before_resume"]
    Path(out).mkdir(parents=True, exist_ok=True); (Path(out) / "zombie.json").write_text(json.dumps(res, indent=1)); print(json.dumps(res, indent=1))


if __name__ == "__main__": run(sys.argv[1] if len(sys.argv) > 1 else str(ROOT / "reports/EDUMAS3_M10/failure_injection"))
