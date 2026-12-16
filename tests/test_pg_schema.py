"""PostgreSQL: where the default `edumas` schema's tables live. Each test uses its own throwaway database (skipped without one or without the right to create it).
Before the fix the app never created `edumas`: on a bare database the tables went to `public`, and running db/init afterwards made the app start a second, empty set."""
import uuid
from pathlib import Path
import pytest
from conftest import pg_test_dsn
from edumas.storage import Repo

pytestmark = pytest.mark.skipif(not pg_test_dsn(), reason="needs PostgreSQL (EDUMAS_TEST_PG_DSN)")
ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def fresh_db(monkeypatch):
    import psycopg
    from psycopg.conninfo import make_conninfo
    base, name = pg_test_dsn(), "edumas_schema_" + uuid.uuid4().hex[:10]
    try:
        with psycopg.connect(base, autocommit=True) as c: c.execute(f'CREATE DATABASE "{name}"')
    except psycopg.Error as e:
        pytest.skip(f"cannot create a throwaway database: {e}")
    monkeypatch.setenv("EDUMAS_PG_SCHEMA", "edumas")
    repos = []
    yield make_conninfo(base, dbname=name), repos
    for r in repos: r.conn.close()
    with psycopg.connect(base, autocommit=True) as c: c.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')


def tables(dsn):
    import psycopg
    with psycopg.connect(dsn) as c:
        return {s: n for s, n in c.execute("SELECT table_schema, count(*) FROM information_schema.tables WHERE table_schema IN ('public', 'edumas') GROUP BY 1").fetchall()}


def test_bare_database_gets_the_edumas_schema(fresh_db):
    dsn, repos = fresh_db
    repos.append(Repo("postgres", dsn=dsn))
    t = tables(dsn)
    assert t.get("edumas", 0) > 0 and "public" not in t


def test_db_init_before_or_after_the_app_keeps_one_set_of_tables(fresh_db):
    import psycopg
    dsn, repos = fresh_db
    repos.append(Repo("postgres", dsn=dsn)); r = repos[0]; s = r.create_session()
    with psycopg.connect(dsn, autocommit=True) as c: c.execute((ROOT / "db" / "init" / "001_schema.sql").read_text())
    repos.append(Repo("postgres", dsn=dsn))
    assert repos[1].session_version(s) == 0      # the session written before db/init is still visible
    assert tables(dsn).get("public", 0) == 1      # only db/init's own schema_migrations table is in public


def test_tables_left_in_public_by_an_earlier_version_are_not_hidden(fresh_db, monkeypatch):
    dsn, repos = fresh_db
    monkeypatch.setenv("EDUMAS_PG_SCHEMA", "public"); repos.append(Repo("postgres", dsn=dsn))      # the layout an earlier version left on a bare database
    monkeypatch.setenv("EDUMAS_PG_SCHEMA", "edumas")
    with pytest.raises(RuntimeError, match="EDUMAS_PG_SCHEMA=public"):
        Repo("postgres", dsn=dsn)
    assert "edumas" not in tables(dsn)      # nothing was created next to the old tables
