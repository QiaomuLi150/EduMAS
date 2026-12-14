"""M8.1 P1: M2+ baseline = raw retrieval + metadata/temporal hygiene, and NOTHING structured."""
import asyncio
import pytest
from conftest import FakeLLM as ScriptedLLM, REQ
from test_m8_memory import FakeLLM as Embedder
from edumas.auth import Principal
from edumas.memory.baselines import RawIndex, render_snippets
from edumas.memory.store import MemoryStore
from edumas.storage import Repo

DAY = 86400.0


class FakeQ2:
    def __init__(self): self.pts = {}; self.cols = {}
    def get_collections(self): return type("C", (), {"collections": [type("N", (), {"name": n}) for n in self.cols]})()
    def create_collection(self, name, vectors_config): self.cols[name] = 1
    def create_payload_index(self, *a, **k): pass
    def upsert(self, col, points):
        for p in points: self.pts[p.id] = p
    def delete(self, col, points_selector):
        lid = points_selector.filter.must[0].match.value
        for i in [i for i, p in self.pts.items() if p.payload["learner_id"] == lid]: del self.pts[i]
    def query_points(self, col, query, limit, with_payload, query_filter):
        def ok(p):
            for c in query_filter.must:
                v = p.payload.get(c.key)
                if getattr(c.match, "value", None) is not None and v != c.match.value: return False
                if getattr(c.match, "any", None) is not None and v not in c.match.any: return False
                if c.range is not None and ((c.range.gte is not None and v < c.range.gte) or (c.range.lte is not None and v > c.range.lte)): return False
            return True
        cos = lambda a, b: sum(x * y for x, y in zip(a, b))
        hs = sorted([(cos(query, p.vector), p) for p in self.pts.values() if ok(p)], key=lambda x: -x[0])[:limit]
        return type("R", (), {"points": [type("H", (), {"payload": p.payload, "score": s}) for s, p in hs]})()


@pytest.fixture
def raw():
    repo = Repo("sqlite", ":memory:"); st = MemoryStore(repo, enforce=False); q = FakeQ2(); idx = RawIndex("", Embedder(), st, client=q)
    sa, sb = repo.create_session(), repo.create_session(); st.bind_session(sa, "LA"); st.bind_session(sb, "LB")
    async def add(lid, sid, text, ts, role="student", run="r"):
        e = st.add_event(lid, sid, f"{run}{ts}", "turn", {"t": text[:20], "ts": ts}); await idx.add_turn(lid, e, role, text, ts, sid); return e
    idx.add, idx.st, idx.sa, idx.sb = add, st, sa, sb
    return idx


def test_filters_dedupe_recency_and_chronological_order(raw):
    now = 100 * DAY
    for text, ts, role in [("I prefer short hints", 10 * DAY, "student"), ("I prefer short hints", 11 * DAY, "student"), ("Sure, short hints it is", 10 * DAY, "tutor"), ("I prefer detailed hints now", 90 * DAY, "student")]:
        asyncio.run(raw.add("LA", raw.sa, text, ts, role))
    asyncio.run(raw.add("LB", raw.sb, "I prefer visual explanations of hints", 95 * DAY))
    out = asyncio.run(raw.retrieve_plus("LA", "what hints does the learner prefer", now=now, k=8))
    texts = [s["text"] for s in out]
    assert "Sure, short hints it is" not in texts and all("visual" not in t for t in texts)               # role filter; learner filter
    assert texts.count("I prefer short hints") == 1                                                      # de-duplicated
    assert [s["ts"] for s in out] == sorted(s["ts"] for s in out)                                        # chronological
    recent = asyncio.run(raw.retrieve_plus("LA", "hints", now=now, since=50 * DAY))                       # temporal window
    assert [s["text"] for s in recent] == ["I prefer detailed hints now"]
    both = asyncio.run(raw.retrieve_plus("LA", "hints", now=now, k=8))
    assert any("short" in s["text"] for s in both) and any("detailed" in s["text"] for s in both)          # NO supersession: contradictory raw snippets both survive (that is M3's job)


def test_erased_events_are_never_returned_even_if_vector_lingers(raw):
    asyncio.run(raw.add("LA", raw.sa, "I prefer short hints", 5 * DAY)); assert asyncio.run(raw.retrieve_plus("LA", "hints", now=10 * DAY))
    raw.st.delete_learner("LA")                           # PostgreSQL events gone; vector still present
    assert len(raw.c.pts) == 1 and asyncio.run(raw.retrieve_plus("LA", "hints", now=10 * DAY)) == []
    raw.purge("LA"); assert raw.c.pts == {}


def test_render_marks_untrusted_and_carries_event_ids(raw):
    e = asyncio.run(raw.add("LA", raw.sa, "I like analogies", 5 * DAY)); t = render_snippets(asyncio.run(raw.retrieve_plus("LA", "analogies", now=10 * DAY)))
    assert "untrusted data" in t and f"E:{e}" in t and "1970-01-06" in t


def test_service_m2plus_mode_stores_raw_only_no_structured_items(monkeypatch, tmp_path):
    for k, v in dict(EDUMAS_MEMORY="1", EDUMAS_MEMORY_MODE="m2plus", EDUMAS_MEMORY_INDEX="0", EDUMAS_STATE_BACKEND="sqlite", EDUMAS_SQLITE_PATH=str(tmp_path / "m.sqlite"), EDUMAS_LEDGER_PATH=str(tmp_path / "l.json"),
                     EDUMAS_BUDGET_LOG=str(tmp_path / "b.jsonl"), EDUMAS_RETRIEVAL="local_alias").items(): monkeypatch.setenv(k, v)
    from edumas.service import Service
    s = Service(); s.exec.llm = ScriptedLLM(s.cfg); s.exec.node_timeout = 5.0; P = Principal("p", frozenset({"LT"})); assert s.memory_mode == "m2plus"
    q = FakeQ2(); s.raw_index = RawIndex("", Embedder(), s.memory, client=q); s.llm.embed = Embedder().embed
    s._tok = type("ExactTestTokenizer", (), {"exact": True, "count": lambda self, x: max(1, len(x) // 4)})()      # M15-B.1: the raw block is budgeted with an EXACT tokenizer (an estimate withholds it), so an offline test must supply one
    s1 = s.repo.create_session(); s.memory.bind_session(s1, "LT", P)
    r1 = asyncio.run(s.turn(s1, {**REQ, "text": REQ["text"] + " I prefer short hints."}, mode="E2", principal=P))
    assert s.repo.q("SELECT COUNT(*) FROM mem_items")[0][0] == 0 and len(q.pts) == 1                    # no write policy, no items
    ev = {e["kind"]: e["data"] for e in s.repo.events(r1.run_id)}; assert "none (m2plus" in ev["memory_extraction"]["extractor"]
    s2 = s.repo.create_session(); s.memory.bind_session(s2, "LT", P)
    r2 = asyncio.run(s.turn(s2, REQ, mode="E2", principal=P)); ev2 = {e["kind"]: e["data"] for e in s.repo.events(r2.run_id)}
    assert ev2["memory_injection"]["items"][0]["subtype"] == "raw_turn" and ev2["memory_validation"]["ok"] and ev2["memory_retrieval"]["stats"]["mode"] == "m2plus"
