"""M8.2: M0/M1/M2/M2+/M3 behind one interface, same source interactions and budget; truncation explicit."""
import asyncio, pytest
from edumas.auth import Principal
from edumas.memory.arms import ARMS, Tokenizer, arm_context
from edumas.memory.baselines import RawIndex
from edumas.memory.store import MemoryStore
from edumas.storage import Repo
from test_m81_m2plus import FakeQ2
from test_m8_memory import FakeLLM as Emb

DAY = 86400.0
P = Principal("p", frozenset({"LA"}))


class FakeTok(Tokenizer):
    def __init__(self): self.cache = {}; self.exact = True
    def count(self, t): return max(1, len(t.split()))


@pytest.fixture
def world():
    repo = Repo("sqlite", ":memory:"); st = MemoryStore(repo, enforce=True); q = FakeQ2(); raw = RawIndex("", Emb(), st, client=q)
    sid = repo.create_session(); st.bind_session(sid, "LA", P); turns = ["I prefer short hints", "worked homework about density", "I prefer detailed explanations now"] + [f"filler chatter number {i} about unrelated topics" for i in range(8)]
    for i, t in enumerate(turns):
        e = st.add_event("LA", sid, f"r{i}", "turn", {"text": t, "attempt": ""}, i * DAY, actor=P); asyncio.run(raw.add_turn("LA", e, "student", t, i * DAY, sid))
    return st, raw, sid


def run(world, arm, budget=600, req=None):
    st, raw, sid = world
    return asyncio.run(arm_context(arm, st, None, raw, FakeTok(), "LA", sid, req or {"text": "what hint length does the learner want"}, [], "run1", P, budget_tokens=budget))


def test_all_arms_same_interface_and_authorization(world):
    for arm in ARMS:
        out = run(world, arm); assert set(out) >= {"blocks", "used", "stats"} and out["stats"]["mode"] == arm
        with pytest.raises(Exception): asyncio.run(arm_context(arm, world[0], None, world[1], FakeTok(), "LA", world[2], {"text": "x"}, [], "r", None))   # no principal => denied for every arm
    assert run(world, "m0")["blocks"] == {}


def test_m1_budget_truncation_is_explicit_and_keeps_most_recent(world):
    big, small = run(world, "m1", budget=10_000), run(world, "m1", budget=2 * 45)      # M15-MEM: budget = roles(2) x complete rendered block incl. header
    assert big["stats"]["turns_dropped_by_budget"] == 0 and not big["stats"]["truncated"] and big["stats"]["turns_included"] == 11
    assert small["stats"]["truncated"] and small["stats"]["turns_dropped_by_budget"] > 0 and small["stats"]["turns_included"] + small["stats"]["turns_dropped_by_budget"] == 11
    assert "filler chatter number 7" in small["blocks"]["teaching"] and "I prefer short hints" not in small["blocks"]["teaching"]   # oldest dropped first, and reported


def test_m2_plain_vs_m2plus_hygiene(world):
    plain, plus = run(world, "m2"), run(world, "m2plus")
    assert plain["stats"]["chosen"] >= 1 and plus["stats"]["chosen"] >= 1
    assert "snippets_dropped_by_budget" in plain["stats"] and plain["stats"]["mode"] == "m2" and plus["stats"]["mode"] == "m2plus"
