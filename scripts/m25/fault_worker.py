"""M25 recovery worker: the M10 scripted worker (real OS process, real SIGKILL) on native PostgreSQL, with a recovery policy:
  R0 naive retry as a new run (negative control)   R1 fenced full restart   R2 checkpoint resume   R3 checkpoint resume + learner-state versioning
The scripted diagnosis carries the learner-profile version it was derived from, and the scripted teaching reply copies the version it finds in its inputs, so a stale checkpoint is visible in the published text."""
import argparse, asyncio, json, os, re, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts")]
import m10_worker as W
from edumas import armctl
from edumas.storage import Repo
from edumas.executor import Executor

DSN = os.environ["EDUMAS_TEST_PG_DSN"]
ap = argparse.ArgumentParser()
for k, d in (("sid", ""), ("wf", None), ("req", "{}"), ("wfspec", '["TUTOR", true, true]'), ("kill", ""), ("log", "/dev/null"), ("owner", None), ("run_id", ""), ("policy", "R2")):
    ap.add_argument("--" + k, default=d)
ap.add_argument("--lease", type=float, default=1.0); ap.add_argument("--slow", type=float, default=0.0); a = ap.parse_args()
a.owner = a.owner or f"w{os.getpid()}"; a.leak = False; a.db = "postgres"; a.arm = "D0" if a.policy == "R0" else "D1"

_side = None
def version() -> int:
    global _side
    if _side is None: _side = Repo("postgres", dsn=DSN)
    v = _side.q("SELECT version FROM m25_learner WHERE session_id=?", (a.sid,))[0][0]; _side.conn.commit(); return v


class Tagged(W.ScriptedLLM):
    async def chat(self, messages, budget, **kw):
        r = await super().chat(messages, budget, **kw); out = json.loads(r["text"]); sysm = messages[0]["content"]
        if out.get("action") == "complete" and "Diagnostic" in sysm:
            out["artifact"]["misconception"] = f"forgot to distribute (profile-v{version()})"
        if out.get("action") == "complete" and "Teaching agent" in sysm:
            seen = re.findall(r"profile-v(\d+)", " ".join(m["content"] for m in messages))
            out["artifact"]["text"] = f"Re-check how you expand the bracket. [profile-v{seen[-1] if seen else '?'}]"
        return {**r, "text": json.dumps(out)}


class VersionedExecutor(Executor):
    def __init__(self, *args, **kw):
        super().__init__(*args, **kw)
        if a.policy == "R3": self.learner_version = lambda sid: version()


W.ScriptedLLM, W.Executor = Tagged, VersionedExecutor
W.Repo = lambda backend, path: Repo("postgres", dsn=DSN)
with armctl.use(armctl.Controls(resume="restart" if a.policy == "R1" else "checkpoint")):
    asyncio.run(W.main(a))
