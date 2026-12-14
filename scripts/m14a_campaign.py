"""Thin command-line wrapper over edumas.admission.Governor for operators (no new capability).
  m14a_campaign.py create  --id C --candidate SHA --attempts N --tokens N --embeddings N [--concurrent 2 --turn-attempts 4 --turn-tokens 6000]
  m14a_campaign.py lease   --id C --candidate SHA
  m14a_campaign.py reserve --id C --lease L --group G --arm NAME:attempts:tokens:embeddings [--arm ...]
  m14a_campaign.py status  --id C        |  reap
Uses the same database as the serving process (EDUMAS_STATE_BACKEND / EDUMAS_PG_SCHEMA / EDUMAS_POSTGRES_DSN or EDUMAS_SQLITE_PATH). Prints JSON."""
import argparse, json, os, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT / "src"))
from edumas.admission import Governor
from edumas.config import Config
from edumas.storage import Repo
ap = argparse.ArgumentParser(); ap.add_argument("cmd", choices=["create", "lease", "reserve", "status", "reap"]); ap.add_argument("--id"); ap.add_argument("--candidate"); ap.add_argument("--attempts", type=int, default=0); ap.add_argument("--tokens", type=int, default=0)
ap.add_argument("--embeddings", type=int, default=0); ap.add_argument("--concurrent", type=int, default=2); ap.add_argument("--turn-attempts", type=int, default=4); ap.add_argument("--turn-tokens", type=int, default=6000)
ap.add_argument("--lease"); ap.add_argument("--group"); ap.add_argument("--arm", action="append", default=[]); a = ap.parse_args()
cfg = Config.load(); repo = Repo(cfg.backend, cfg.sqlite_path, cfg.postgres_dsn)
ident = a.candidate or os.environ.get("EDUMAS_CANDIDATE_ID") or os.environ.get("EDUMAS_SOURCE_REVISION"); g = Governor(repo, running_candidate=ident)
if a.cmd == "create": g.create_campaign(a.id, a.candidate, a.attempts, a.tokens, a.embeddings, a.concurrent, a.turn_attempts, a.turn_tokens); print(json.dumps({"campaign": a.id, "candidate": a.candidate}))
elif a.cmd == "lease": print(json.dumps({"lease_id": g.acquire_lease(a.id, a.candidate, "operator")}))
elif a.cmd == "reserve":
    arms = {}
    for x in a.arm: n, at, tk, em = x.split(":"); arms[n] = {"attempts": int(at), "tokens": int(tk), "embeddings": int(em)}
    print(json.dumps(g.reserve_group(a.id, a.lease, a.group, arms)))
elif a.cmd == "status": print(json.dumps(g.status(a.id), default=str))
else: print(json.dumps(g.reap()))
