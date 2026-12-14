# Copied verbatim from codex_assurance/tests/memory_regressions/test_m45_contract.py (sha256 dfbf16068fb86102) as the M4.6 acceptance gate.
"""Independent M4.5 regression gates. Run with the candidate's src on PYTHONPATH."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import threading

import pytest

from edumas.auth import Principal
from edumas.memory.facts43 import extract_facts43
from edumas.memory.store import Candidate, MemoryStore
from edumas.storage import Repo


LEARNER = 'L'
ACTOR = Principal('codex-regression', frozenset({LEARNER}))


@pytest.fixture
def temporal_store(tmp_path, monkeypatch):
    monkeypatch.setenv('EDUMAS_M43', '1')
    database = str(tmp_path / 'memory.sqlite')
    repo = Repo('sqlite', database)
    with closing(repo.conn):
        store = MemoryStore(repo, enforce=True)
        session = repo.create_session()
        store.bind_session(session, LEARNER, ACTOR)
        yield database, store, session


def source(store, session, run_id, text, observed_at=None):
    return store.add_event(LEARNER, session, run_id, 'turn', {'text': text}, observed_at=observed_at, actor=ACTOR)


def preference(event, run_id, key, value, observed_at):
    return Candidate(kind='preference', key=key, value={'value': value}, basis='explicit', event_id=event,
                     run_id=run_id, observed_at=observed_at)


def assert_current(store, key, value, observed_at):
    item = store.live(LEARNER, key, actor=ACTOR)
    assert (item['value']['value'], item['observed_at']) == (value, observed_at)


@pytest.mark.parametrize('event_time', [None, 100], ids=['ingestion_time_is_not_observation', 'trusted_timestamp_control'])
def test_import_preserves_the_newer_observation(temporal_store, monkeypatch, event_time):
    _, store, session = temporal_store
    key = 'pref.style'
    current_event = source(store, session, 'recent', 'I prefer worked examples.', 300)
    store.apply(LEARNER, preference(current_event, 'recent', key, 'example', 300), now=500, actor=ACTOR)
    assert_current(store, key, 'example', 300)

    # Simulate a late historical import while retaining the candidate's claimed original time.
    with monkeypatch.context() as clock:
        clock.setattr('edumas.memory.store.time.time', lambda: 900)
        old_event = source(store, session, 'backfill', 'I prefer visual explanations.', event_time)
    store.apply(LEARNER, preference(old_event, 'backfill', key, 'visual', 100), now=900, actor=ACTOR)
    assert_current(store, key, 'example', 300)


def test_two_writers_preserve_newer_preference(temporal_store):
    database, store, session = temporal_store
    key = 'pref.length'
    initial = source(store, session, 'initial', 'I prefer short explanations.', 200)
    store.apply(LEARNER, preference(initial, 'initial', key, 'short', 200), now=1000, actor=ACTOR)
    delayed = source(store, session, 'delayed', 'I prefer detailed explanations.', 300)
    newest = source(store, session, 'newest', 'I prefer short explanations.', 400)
    older_candidate = preference(delayed, 'delayed', key, 'detailed', 300)
    newer_candidate = preference(newest, 'newest', key, 'short', 400)

    older_ready, newer_ready = threading.Event(), threading.Event()
    start_older, start_newer = threading.Event(), threading.Event()
    before_write, resume_older, newest_done = threading.Event(), threading.Event(), threading.Event()

    def worker(candidate, arrival, ready, start, pause=False):
        repo = Repo('sqlite', database)
        with closing(repo.conn):
            connection_store = MemoryStore(repo, enforce=True)
            original_apply = getattr(connection_store, '_apply', None)
            if pause and original_apply is not None:
                def pause_at_write(*args, **kwargs):
                    before_write.set()
                    if not resume_older.wait(15):
                        raise TimeoutError('Regression test failed to release the delayed worker')
                    return original_apply(*args, **kwargs)
                connection_store._apply = pause_at_write
            ready.set()
            if not start.wait(15):
                raise TimeoutError('Regression test failed to schedule the worker')
            outcome = connection_store.apply(LEARNER, candidate, now=arrival, actor=ACTOR)
            if pause:
                before_write.set()
            else:
                newest_done.set()
            return outcome

    with ThreadPoolExecutor(max_workers=2) as pool:
        older = pool.submit(worker, older_candidate, 1100, older_ready, start_older, True)
        newer = pool.submit(worker, newer_candidate, 1200, newer_ready, start_newer)
        try:
            assert older_ready.wait(5) and newer_ready.wait(5)
            start_older.set()
            assert before_write.wait(5)
            start_newer.set()
            # A correctly fenced write can hold the learner lock here. Release it after a bounded wait.
            newest_done.wait(3)
        finally:
            start_older.set()
            start_newer.set()
            resume_older.set()
        older.result(timeout=10)
        newer.result(timeout=10)

    assert_current(store, key, 'short', 400)


@pytest.mark.parametrize(('statement', 'locations'), [
    pytest.param('My astronomy quiz room IS NOW 404.', ['room 404'], id='uppercase_linker'),
    pytest.param('My astronomy quiz is in room b.', ['room b'], id='lowercase_letter'),
    pytest.param('My astronomy quiz is in room#412.', ['room 412'], id='compact_hash'),
    pytest.param('My astronomy quiz needs a room BOOKED before Friday.', [], id='capitalized_verb'),
    pytest.param('My astronomy quiz room Is unavailable.', [], id='lone_linker'),
    pytest.param('My astronomy quiz is in room No. B-17.', ['room B-17'], id='abbreviation_control'),
    pytest.param('My physics quiz is in room 4B.', ['room 4B'], id='numeric_control'),
    pytest.param('The lab is in room 4B.', [], id='unowned_location_control'),
])
def test_location_identifier_boundaries(statement, locations):
    found = [fact['value'] for fact in extract_facts43(statement) if fact['attribute'] == 'location']
    assert found == [location.casefold() for location in locations]
