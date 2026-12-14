"""M13-C migration CLI for an EXISTING database (SQLite file or PostgreSQL schema). Idempotent; reports per-index time/size.
  m13c_migrate.py --sqlite PATH | --postgres --schema NAME [--concurrently] [--dry-run]
`--concurrently` (PostgreSQL) builds each index with CREATE INDEX CONCURRENTLY (no write lock; cannot run inside a transaction; may leave an INVALID index on failure — drop and retry).
Rollback: DROP INDEX IF EXISTS <name> for the 8 indexes in edumas.scale_indexes.INDEXES, then DELETE FROM schema_migrations_app WHERE version LIKE '014_scale_%'. Indexes only: no data or table change."""
import argparse, json, os, sys, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT / "src"))
ap = argparse.ArgumentParser(); g = ap.add_mutually_exclusive_group(required=True); g.add_argument("--sqlite"); g.add_argument("--postgres", action="store_true"); ap.add_argument("--schema", default="edumas"); ap.add_argument("--concurrently", action="store_true"); ap.add_argument("--dry-run", action="store_true"); a = ap.parse_args()
os.environ["EDUMAS_SCALE_INDEXES"] = "0"          # opening the repo must not apply the migration implicitly; this tool does it explicitly
if a.postgres: os.environ["EDUMAS_PG_SCHEMA"] = a.schema
from edumas.config import Config
from edumas.storage import Repo
from edumas import scale_indexes as si
repo = Repo("postgres", dsn=Config.load().postgres_dsn) if a.postgres else Repo("sqlite", a.sqlite)
out = []
if True:      # make sure the durable/memory tables exist (their own migrations also skip indexes while EDUMAS_SCALE_INDEXES=0)
    try: from edumas.durable import Durable; Durable(repo)
    except Exception: pass
    try: from edumas.memory.store import MemoryStore; MemoryStore(repo)
    except Exception: pass
for group, items in si.INDEXES.items():
    done = repo.q("SELECT 1 FROM schema_migrations_app WHERE version=?", (f"014_scale_{group}",))
    for name, table, tail, q in items:
        out.append({"group": group, "index": name, "table": table, "serves": q, "already_applied": bool(done), "exists": si._table_exists(repo, table)})
if a.dry_run: print(json.dumps(out, indent=1)); sys.exit(0)
os.environ.pop("EDUMAS_SCALE_INDEXES")
for group in si.INDEXES:
    t = time.perf_counter()
    if a.concurrently and a.postgres:
        made = si.apply(repo, group, concurrently=True); repo.conn.commit()
    else:
        with repo.tx(): made = si.apply(repo, group)
    print(json.dumps({"group": group, "created": made, "seconds": round(time.perf_counter() - t, 3)}))
