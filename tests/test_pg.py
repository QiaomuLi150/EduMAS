"""PostgreSQL integration (dedicated `edumas` schema only). Skipped if no DSN. Cleans only its own rows."""
import os, pytest
from edumas.config import Config
from edumas.storage import Repo, StaleVersion

cfg = Config.load()
pytestmark = pytest.mark.skipif(not cfg.postgres_dsn or os.environ.get("EDUMAS_SKIP_PG"), reason="no PostgreSQL DSN")


def test_pg_roundtrip_cas_idempotency():
    r = Repo("postgres", dsn=cfg.postgres_dsn)
    s = r.create_session(); tag = s[-8:]
    assert r.start_run("pgr_" + tag, s, "D", "p", "key_" + tag)[0] == "new"
    assert r.start_run("pgr2_" + tag, s, "D", "p", "key_" + tag) == ("duplicate", "pgr_" + tag)
    r.finish_run("pgr_" + tag, s, 0, "completed", {"answer": "a"}, "q")
    r.start_run("pgr3_" + tag, s, "D", "p")
    with pytest.raises(StaleVersion):
        r.finish_run("pgr3_" + tag, s, 0, "completed", {"answer": "b"}, "q")
    r.abort_run("pgr3_" + tag, "test_closed", {"status": "failed"})   # leave no running rows behind
    assert r.session_version(s) == 1 and len(r.history(s)) == 2
    rows = r.q("SELECT table_schema FROM information_schema.tables WHERE table_name='artifacts'")
    assert ("edumas",) in rows   # other isolated campaign schemas (edumas_m82, edumas_m82d) may coexist
