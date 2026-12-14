"""M17-A: opt-in native PostgreSQL + native Qdrant run of the Codex erasure / delayed-write / lost-write reproducers against M4.2, in fresh namespaces
(schema + collection created and verified removed). Scripted encoder (no inference). Enable with EDUMAS_M42_NATIVE=1 and EDUMAS_TEST_PG_DSN."""
import os, uuid
import pytest
from qdrant_client import QdrantClient
from edumas.memory.store import MemoryStore
from edumas.memory.temporal42 import TemporalEpisodic42
from edumas.storage import Repo
from test_m8_memory import FakeLLM as Emb
import test_m42_independent as I

pytestmark = pytest.mark.skipif(not (os.environ.get("EDUMAS_M42_NATIVE") == "1" and os.environ.get("EDUMAS_TEST_PG_DSN")), reason="native run is opt-in")


@pytest.fixture
def m42(monkeypatch):
    name = "m42_native_" + uuid.uuid4().hex[:10]
    monkeypatch.setenv("EDUMAS_PG_SCHEMA", name); monkeypatch.setenv("EDUMAS_M42", "1")
    repo = Repo("postgres", dsn=os.environ["EDUMAS_TEST_PG_DSN"]); client = QdrantClient(url=os.environ.get("EDUMAS_QDRANT_URL", "http://127.0.0.1:6333"), timeout=15)
    st = MemoryStore(repo, enforce=True); ep = TemporalEpisodic42(st, Emb(), client=client, collection=name)
    try: yield st, ep
    finally:
        if client.collection_exists(name): client.delete_collection(name)
        assert not client.collection_exists(name)
        repo.conn.rollback(); repo.conn.execute(f'DROP SCHEMA "{name}" CASCADE'); repo.conn.commit()
        assert repo.conn.execute("SELECT to_regnamespace(%s)", (name,)).fetchone() == (None,); repo.conn.close()


def test_native_erasure_during_admitted_embedding(m42): I.test_codex_learner_erasure_during_admitted_embedding_cannot_resurrect(m42)
def test_native_write_after_erasure_is_fenced(m42): I.test_codex_write_after_erasure_is_fenced(m42)
def test_native_failed_write_retried(m42): I.test_codex_failed_write_is_retried_not_lost(m42)
def test_native_echo_redacted(m42): I.test_codex_deleted_fact_does_not_resurface_through_later_assistant_echo(m42)
def test_native_c13_public_contract(m42): I.test_atg_c13_schema_specific_setup_vs_public_deletion_contract(m42)
