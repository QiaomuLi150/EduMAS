"""Publication freshness under concurrent writers (native PostgreSQL only).

Two connections: one publishes a durable educational reply (`Repo.finish_run` with `publication_hook`, the code `baselines.py` uses), the other changes the same learner's state (add, correct, remove a preference,
delete a graded attempt). Each interleaving is forced by holding one side inside its open transaction. A reply planned on the earlier state must not be published once the other writer's change is under way:
the publication waits for the writer and is then rejected, or the writer waits until the reply is committed. The control removes only the publisher's lock and shows the stale reply going out."""
import os, threading, time, uuid
import pytest
from edumas.edu.accept import AcceptStore, StaleEduState, learner_version, publication_hook
from edumas.edu.curriculum import Curriculum
from edumas.edu.learner_state import EduStore
from edumas.edu.profile import ProfileStore
from edumas.memory.store import MemoryStore
from edumas.storage import Repo

DSN = os.environ.get("EDUMAS_TEST_PG_DSN")
pytestmark = pytest.mark.skipif(not DSN, reason="needs PostgreSQL (EDUMAS_TEST_PG_DSN): SQLite serialises writers with BEGIN IMMEDIATE, so there is no interleaving to force")
ITEM = "I-N2"; CUR = Curriculum()


class Side:
    def __init__(self):
        self.repo = Repo("postgres", dsn=DSN); self.mem = MemoryStore(self.repo, enforce=False); self.edu = EduStore(self.mem, CUR); self.profile = ProfileStore(self.edu)


@pytest.fixture
def world(monkeypatch):
    schema = "pubfresh_" + uuid.uuid4().hex[:10]; monkeypatch.setenv("EDUMAS_PG_SCHEMA", schema)
    pub = Side(); writer = Side(); repo = pub.repo
    style = pub.profile.record("L", dim="preference", key="pref.style", value={"value": "example"}, span="show me worked examples", observed_at=1.0, idem_key="s1")["obs_id"]
    attempt = pub.edu.observe("L", concept_id=CUR.items[ITEM].concept, item_id=ITEM, outcome="incorrect", answer=1.0, observed_at=1.5, idem_key="a1")["obs_id"]
    repo.create_session("S"); repo.start_run("run1", "S", "B0", "single", None)
    AcceptStore(repo).put("run1", "L", "S", None, "digest", [], {"edu": {"learner_version": learner_version(repo, "L", "run1")}})      # nothing cited: only the version can notice a change
    yield {"pub": pub, "writer": writer, "style": style, "attempt": attempt}
    writer.repo.conn.close(); repo.conn.rollback(); repo.conn.execute(f'DROP SCHEMA "{schema}" CASCADE'); repo.conn.commit(); repo.conn.close()


WRITES = {
    "adds a preference nothing cited": lambda w: w["writer"].profile.record("L", dim="preference", key="pref.depth", value={"value": "brief"}, span="keep it short", observed_at=2.0, idem_key="d1"),
    "corrects the preference": lambda w: w["writer"].profile.correct_preference("L", "pref.style", "visual", 2.0),
    "removes the preference": lambda w: w["writer"].profile.remove("L", w["style"]),
    "deletes a graded attempt": lambda w: w["writer"].edu.delete_observation("L", w["attempt"]),
}


class Thread(threading.Thread):
    """A thread that keeps its result or exception, so a failure in it fails the test."""
    def __init__(self, fn):
        super().__init__(daemon=True); self.fn, self.result, self.error = fn, None, None; self.start()

    def run(self):
        try: self.result = self.fn()
        except BaseException as e: self.error = e

    def done(self, timeout=30):
        self.join(timeout); assert not self.is_alive(), "deadlock or lost wakeup"
        if self.error: raise self.error
        return self.result


def publish(w, after_check=None):
    pub = w["pub"]; hook = publication_hook(pub.mem, "run1", "L", lambda status: None)

    def in_tx(status):
        hook(status)
        if after_check: after_check()
    try:
        pub.repo.finish_run("run1", "S", pub.repo.session_version("S"), "completed", {"status": "completed", "answer": "a reply in the old style"}, "question", in_tx=in_tx)
        return "published"
    except StaleEduState:
        return "rejected"


def hold_commit(repo):
    """The next transaction on this connection does all its writes, then waits for `release` before it commits."""
    written, release = threading.Event(), threading.Event(); commit = repo.conn.commit

    def gated():
        if getattr(repo, "_intx", False) and not release.is_set():
            written.set(); assert release.wait(30)
        commit()
    repo.conn.commit = gated
    return written, release


def replies(repo):
    return repo.q("SELECT COUNT(*) FROM messages WHERE role='assistant' AND run_id='run1'")[0][0]


@pytest.mark.parametrize("write", WRITES)
def test_a_write_in_flight_makes_publication_wait_and_then_reject(world, write):
    written, release = hold_commit(world["writer"].repo)
    writer = Thread(lambda: WRITES[write](world)); assert written.wait(20), "the writer never reached its commit"
    publisher = Thread(lambda: publish(world)); publisher.join(1.0)
    assert publisher.is_alive(), "publication did not wait for the writer holding the learner lock"
    release.set(); writer.done()
    assert publisher.done() == "rejected"
    assert replies(world["pub"].repo) == 0 and world["pub"].repo.q("SELECT status FROM runs WHERE run_id='run1'")[0][0] == "running"


@pytest.mark.parametrize("write", WRITES)
def test_a_write_that_arrives_during_publication_waits_until_the_reply_is_committed(world, write):
    checked, go = threading.Event(), threading.Event()
    publisher = Thread(lambda: publish(world, after_check=lambda: (checked.set(), go.wait(30)))); assert checked.wait(20)
    writer = Thread(lambda: WRITES[write](world)); writer.join(1.0)
    assert writer.is_alive(), "a learner-state write got in between the freshness check and the commit"
    go.set()
    assert publisher.done() == "published"      # published first: the change is ordered after the reply
    writer.done()
    assert replies(world["pub"].repo) == 1


def test_control_without_the_publisher_lock_the_stale_reply_is_published(world):
    """The race the lock closes: under READ COMMITTED the check cannot see the other connection's uncommitted write."""
    world["pub"].mem.lock_index_owner = lambda learner_id: None
    written, release = hold_commit(world["writer"].repo)
    writer = Thread(lambda: WRITES["adds a preference nothing cited"](world)); assert written.wait(20)
    started = time.monotonic(); outcome = Thread(lambda: publish(world)).done(20)
    assert outcome == "published" and time.monotonic() - started < 20 and replies(world["pub"].repo) == 1
    release.set(); writer.done()
