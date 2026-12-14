"""M4.5: C10 / Gen 1 from Codex M18-C (preference ordering by event time; 'room is 404' location value)."""
import pytest
from edumas.auth import Principal
from edumas.memory.store import Candidate, MemoryStore
from edumas.memory.extract import explicit_preferences_ex
from edumas.memory.facts42 import extract_facts42
from edumas.storage import Repo

A = Principal("t45", admin=True)



@pytest.mark.parametrize("stamp", ["none", "extraction_time"])
def test_c10_older_statement_arriving_later_does_not_win(tmp_path, monkeypatch, stamp):
    monkeypatch.setenv("EDUMAS_M43", "1")
    repo = Repo("sqlite", str(tmp_path / "c10.db")); store = MemoryStore(repo)
    sid = repo.create_session(); store.bind_session(sid, "L", A)
    now = 1_000_000.0
    for rid, text, ts, arr in [("a", "I prefer short explanations.", now - 50, now), ("b", "I prefer detailed explanations.", now - 500, now + 10)]:
        ev = store.add_event("L", sid, rid, "turn", {"text": text}, observed_at=ts, actor=A)
        for k, v, b in explicit_preferences_ex(text):
            store.apply("L", Candidate(kind="preference", key=k, value={"value": v}, basis=b, event_id=ev, run_id=rid,
                                       observed_at=None if stamp == "none" else arr), now=arr, actor=A)
    live = [(r[1], r[2]) for r in repo.q("SELECT key,value_json,status FROM mem_items WHERE key='pref.length'", ()) if r[2] == "active"]
    assert live == [('{"value": "short"}', "active")]


def test_gen1_room_value_is_the_identifier():
    got = [f["value_text"] for f in extract_facts42("My exam room is 404 and I prefer short explanations.") if f["attribute"] == "location"]
    assert got == ["room 404"]
    assert [f["value_text"] for f in extract_facts42("My math quiz is room 201.") if f["attribute"] == "location"] == ["room 201"]
    assert [f for f in extract_facts42("My quiz is room is weird") if f["attribute"] == "location"] == []
