"""M4.9: temporal preference ordering is ON by default; EDUMAS_TEMPORAL_V2=0 is an exact rollback to arrival order (Codex M4.8 verdict)."""
import pytest
from edumas.auth import Principal
from edumas.memory import temporal_state
from edumas.memory.store import Candidate, MemoryStore
from edumas.storage import Repo

A = Principal("t49", admin=True)


@pytest.fixture
def clean_env(monkeypatch):
    for k in ("EDUMAS_TEMPORAL_V2", "EDUMAS_M43"): monkeypatch.delenv(k, raising=False)
    return monkeypatch


def _store(tmp_path):
    repo = Repo("sqlite", str(tmp_path / "m.db")); st = MemoryStore(repo); sid = repo.create_session(); st.bind_session(sid, "L", A); return repo, st, sid


def _say(st, sid, rid, value, observed, arrival):
    ev = st.add_event("L", sid, rid, "turn", {"text": value}, observed_at=observed, actor=A)
    return st.apply("L", Candidate(kind="preference", key="pref.length", value={"value": value}, basis="explicit", event_id=ev, run_id=rid, observed_at=arrival), now=arrival, actor=A)


def _current(repo):
    return [r[0] for r in repo.q("SELECT value_json FROM mem_items WHERE key='pref.length' AND status='active'", ())]


def test_default_is_on_with_flags_unset(clean_env):
    assert temporal_state.enabled() is True


@pytest.mark.parametrize("flag,want", [(None, True), ("1", True), ("0", False)])
def test_gate_values(clean_env, flag, want):
    if flag is not None: clean_env.setenv("EDUMAS_TEMPORAL_V2", flag)
    assert temporal_state.enabled() is want


def test_m43_arm_keeps_it_on_even_with_rollback(clean_env):
    clean_env.setenv("EDUMAS_TEMPORAL_V2", "0"); clean_env.setenv("EDUMAS_M43", "1")
    assert temporal_state.enabled() is True


def test_c10_holds_by_default(clean_env, tmp_path):
    repo, st, sid = _store(tmp_path)
    _say(st, sid, "a", "short", 950, 1000); r = _say(st, sid, "b", "detailed", 500, 1010)    # older statement arrives later
    assert r["action"] == "historical" and _current(repo) == ['{"value": "short"}']


def test_rollback_restores_arrival_order_exactly(clean_env, tmp_path):
    clean_env.setenv("EDUMAS_TEMPORAL_V2", "0")
    repo, st, sid = _store(tmp_path)
    _say(st, sid, "a", "short", 950, 1000); r = _say(st, sid, "b", "detailed", 500, 1010)
    assert r["action"] == "supersede" and _current(repo) == ['{"value": "detailed"}']        # pre-M4.9 behaviour: later arrival wins


def test_undated_rule_follows_the_default_and_the_rollback(clean_env, tmp_path):
    repo, st, sid = _store(tmp_path)
    ev = st.add_event("L", sid, "u", "turn", {"text": "undated"}, actor=A)
    c = Candidate(kind="preference", key="pref.length", value={"value": "short"}, basis="explicit", event_id=ev, run_id="u", observed_at=100)
    assert st.apply("L", c, now=200, actor=A) == {"action": "reject", "reason": "undated_source"}
    clean_env.setenv("EDUMAS_TEMPORAL_V2", "0")
    assert st.apply("L", c, now=200, actor=A)["action"] == "accept"
