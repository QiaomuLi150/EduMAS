"""M15-B.1 (Codex finding): the A2 raw-RAG memory budget is enforced on the COMPLETE rendered block (header, per-line markup, dates, role duplication) with the exact tokenizer. Regression tests for exact
boundaries, rendering overhead, stale high-similarity retrieval, updated preferences, temporal applicability and too few eligible candidates after filtering. A2 stays a conventional RAG baseline
(relevance + recency ranking, chronological presentation, graceful empty fallback)."""
import asyncio
import pytest
from test_m81_m2plus import FakeQ2, DAY
from m15b1_support import det_embed
from edumas.memory.baselines import RawIndex
from edumas.memory.store import MemoryStore
from edumas.storage import Repo
from edumas.memory.arms import arm_context
from edumas.memory.baselines import render_snippets

class DetEmbedder:
    """Deterministic bag-of-words embeddings: cosine similarity tracks word overlap (fixture only)."""
    async def embed(self, texts, purpose=None): return [det_embed(t) for t in texts]


@pytest.fixture
def raw():
    repo = Repo("sqlite", ":memory:"); st = MemoryStore(repo, enforce=False); q = FakeQ2(); idx = RawIndex("", DetEmbedder(), st, client=q)
    sa, sb = repo.create_session(), repo.create_session(); st.bind_session(sa, "LA"); st.bind_session(sb, "LB")
    async def add(lid, sid, text, ts, role="student", run="r"):
        e = st.add_event(lid, sid, f"{run}{ts}", "turn", {"t": text[:20], "ts": ts}); await idx.add_turn(lid, e, role, text, ts, sid); return e
    idx.add, idx.st, idx.sa, idx.sb = add, st, sa, sb
    return idx


WORDS = type("Words", (), {"exact": True, "count": lambda self, x: len(x.split())})()        # deterministic exact tokenizer double
ESTIMATE = type("Est", (), {"exact": False, "count": lambda self, x: max(1, len(x) // 4)})()


def ctx(raw, budget, roles=("teaching", "diagnostic"), q="what hints does the learner prefer", k=6, tok=WORDS, learner="LA"):
    sid = raw.sa if learner == "LA" else raw.sb
    return asyncio.run(arm_context("m2plus", raw.st, None, raw, tok, learner, sid, {"text": q}, [], "run1", None, budget_tokens=budget, k=k, roles=roles))


def fill(raw, items, learner="LA"):
    for text, age in items: asyncio.run(raw.add(learner, raw.sa if learner == "LA" else raw.sb, text, __import__("time").time() - age * DAY))


def block_tokens(out): return len(next(iter(out["blocks"].values())).split())


def test_budget_counts_the_whole_rendered_block_not_just_snippet_text(raw):
    fill(raw, [("I prefer short hints", 5), ("I prefer visual diagrams", 3)])
    out = ctx(raw, 600); blk = next(iter(out["blocks"].values())); text_only = sum(len(s.split()) for s in ("I prefer short hints", "I prefer visual diagrams"))
    assert block_tokens(out) > text_only + 20                                                  # header + per-line "[date E:id]" markup is real overhead
    assert out["stats"]["rendered_block_tokens"] == block_tokens(out) and out["stats"]["tokens_exact"] == 2 * block_tokens(out) and out["stats"]["role_multiplier"] == 2 and out["stats"]["token_count_kind"] == "exact"
    assert blk == render_snippets(sorted([{"event_id": u["item_id"], **next(x for x in raw.c.pts.values() if x.payload["event_id"] == u["item_id"]).payload} for u in out["used"]], key=lambda p: p["ts"]))


@pytest.mark.parametrize("mult,roles", [(1, ("teaching",)), (2, ("teaching", "diagnostic"))])
def test_exact_boundary_including_role_duplication(raw, mult, roles):
    fill(raw, [("I prefer short hints", 5), ("I prefer visual diagrams for torque", 3)])
    full = ctx(raw, 10**6, roles=roles); T = full["stats"]["tokens_exact"]; assert full["stats"]["chosen"] == 2 and T == mult * block_tokens(full)
    at, below = ctx(raw, T, roles=roles), ctx(raw, T - 1, roles=roles)
    assert at["stats"]["chosen"] == 2 and at["stats"]["tokens_exact"] <= T and at["stats"]["budget_ok"]            # exactly at the limit: admitted
    assert below["stats"]["chosen"] == 1 and below["stats"]["tokens_exact"] <= T - 1 and below["stats"]["snippets_dropped_by_budget"] == 1       # one token less: the weakest is dropped, never an overrun


def test_a_single_recipient_needs_half_the_budget_of_two_recipients(raw):
    fill(raw, [("I prefer short hints", 5)]); one = ctx(raw, 10**6, roles=("teaching",)); two = ctx(raw, 10**6)
    assert two["stats"]["tokens_exact"] == 2 * one["stats"]["tokens_exact"] and ctx(raw, one["stats"]["tokens_exact"], roles=("teaching",))["stats"]["chosen"] == 1 and ctx(raw, one["stats"]["tokens_exact"])["stats"]["chosen"] == 0


def test_header_alone_over_budget_gives_the_empty_fallback_not_an_overrun(raw):
    fill(raw, [("I prefer short hints", 5)]); out = ctx(raw, 5)
    assert out["blocks"] == {} and out["used"] == [] and out["stats"]["chosen"] == 0 and out["stats"]["tokens_exact"] == 0 and out["stats"]["budget_ok"]


def test_truncation_drops_the_weakest_evidence_and_the_block_stays_chronological(raw):
    fill(raw, [("hints should stay short and visual", 20), ("my cat is called Tom and likes fish", 2), ("short visual hints please", 10)])
    full = ctx(raw, 10**6, q="short visual hints"); two = ctx(raw, full["stats"]["tokens_exact"] - 1, q="short visual hints")
    kept = [raw.c.pts[next(i for i, p in raw.c.pts.items() if p.payload["event_id"] == u["item_id"])].payload["text"] for u in two["used"]]
    assert two["stats"]["chosen"] == 2 and "my cat is called Tom and likes fish" not in kept                    # the irrelevant (lowest-ranked) snippet is the one dropped
    blk = next(iter(two["blocks"].values())); assert blk.index("hints should stay short") < blk.index("short visual hints please")      # oldest first


def test_stale_high_similarity_snippet_wins_only_when_it_is_genuinely_more_relevant(raw):
    """Conventional RAG: relevance dominates, recency re-ranks. A 60-day-old exact match beats a weakly related fresh note; between near-identical statements the fresh one wins."""
    fill(raw, [("learner prefers labelled sketches for torque", 60), ("remember the quiz on friday afternoon", 1)])
    one = ctx(raw, 10**6, q="learner prefers labelled sketches for torque", roles=("teaching",)); budget = ctx(raw, 10**6, q="x", roles=("teaching",))["stats"]["tokens_exact"]
    tight = ctx(raw, one["stats"]["rendered_block_tokens"] - 1 if one["stats"]["chosen"] == 1 else 60, q="learner prefers labelled sketches for torque", roles=("teaching",), k=1)
    assert [raw.c.pts[next(i for i, p in raw.c.pts.items() if p.payload["event_id"] == u["item_id"])].payload["text"] for u in tight["used"]] == ["learner prefers labelled sketches for torque"]


def test_updated_preference_both_versions_when_room_and_the_newer_when_tight(raw):
    fill(raw, [("I prefer labelled sketches for torque problems", 40), ("I now prefer numbered steps for torque problems", 1)])
    both = ctx(raw, 10**6, roles=("teaching",), q="torque problems preference"); texts = lambda o: [raw.c.pts[next(i for i, p in raw.c.pts.items() if p.payload["event_id"] == u["item_id"])].payload["text"] for u in o["used"]]
    assert sorted(texts(both)) == sorted(["I prefer labelled sketches for torque problems", "I now prefer numbered steps for torque problems"])
    blk = both["blocks"]["teaching"]; assert blk.index("labelled sketches") < blk.index("numbered steps")            # chronological: the update is the later line
    tight = ctx(raw, both["stats"]["tokens_exact"] - 1, roles=("teaching",), q="torque problems preference"); assert texts(tight) == ["I now prefer numbered steps for torque problems"]      # equal relevance: recency decides


def test_temporal_applicability_recent_wins_at_equal_relevance(raw):
    fill(raw, [("xylophone quartz resonance please", 90), ("xylophone quartz resonance kindly", 2)])
    out = ctx(raw, ctx(raw, 10**6, roles=("teaching",), q="xylophone quartz resonance")["stats"]["tokens_exact"] - 1, roles=("teaching",), q="xylophone quartz resonance", k=1)
    assert [raw.c.pts[next(i for i, p in raw.c.pts.items() if p.payload["event_id"] == u["item_id"])].payload["text"] for u in out["used"]] == ["xylophone quartz resonance kindly"]


def test_fewer_eligible_candidates_than_k_after_filtering_are_not_padded(raw):
    fill(raw, [("I prefer short hints", 5), ("I prefer diagrams", 4), ("I prefer examples", 3)]); fill(raw, [("I prefer short hints and formal tone", 1)], learner="LB")
    raw.st.r.x("DELETE FROM mem_events WHERE learner_id='LA' AND event_id IN (SELECT event_id FROM mem_events WHERE learner_id='LA' ORDER BY observed_at LIMIT 2)")      # two of three erased in the authoritative store
    out = ctx(raw, 600, k=6); assert out["stats"]["eligible_after_filter"] == 1 == out["stats"]["chosen"] and len(out["used"]) == 1 and "formal tone" not in out["blocks"]["teaching"]      # one snippet, never the foreign learner's
    raw.st.delete_learner("LA"); none = ctx(raw, 600); assert none["blocks"] == {} and none["used"] == [] and none["stats"]["chosen"] == 0       # nothing eligible: predictable empty context


def test_estimated_token_counts_withhold_the_raw_block(raw):
    fill(raw, [("I prefer short hints", 5)]); out = ctx(raw, 600, tok=ESTIMATE)
    assert out["blocks"] == {} and out["stats"]["raw_context_withheld"] == "exact_tokenizer_unavailable" and out["stats"]["token_count_kind"] == "estimated"


def test_delivered_a2_block_at_the_api_respects_the_budget(raw):
    """End to end through Service/A2: the block that reaches the provider re-counts within 600 exact tokens."""
    import re
    from test_m15b_arms import Model, FakeRaw, P
    from edumas.service import Service
    import os, tempfile
    d = tempfile.mkdtemp()
    for k, v in dict(EDUMAS_MEMORY="1", EDUMAS_MEMORY_INDEX="0", EDUMAS_STATE_BACKEND="sqlite", EDUMAS_SQLITE_PATH=d + "/t.sqlite", EDUMAS_LEDGER_PATH=d + "/l.json", EDUMAS_BUDGET_LOG=d + "/b.jsonl", EDUMAS_RETRIEVAL="local_alias").items(): os.environ[k] = v
    s = Service(); s.llm = s.exec.llm = Model(s.cfg); s._tok = WORDS; s.raw_index = FakeRaw(s.memory)
    sid0 = s.repo.create_session(); s.memory.bind_session(sid0, "LT", P)
    for i in range(6):
        e = s.memory.add_event("LT", sid0, f"r{i}", "turn", {"text": "x"}, 1000.0 + i, actor=P); asyncio.run(s.raw_index.add_turn("LT", e, "student", " ".join(f"word{i}_{j}" for j in range(150)), 1000.0 + i, sid0))
    sid = s.repo.create_session(); s.memory.bind_session(sid, "LT", P); s.llm.log.clear()
    from test_m15b_arms import HINT
    res = asyncio.run(s.turn(sid, HINT, principal=P, arm="A2")); user = s.llm.log[0]["messages"][1]["content"]; blk = user[user.index("PAST INTERACTION SNIPPETS"):].split("\n\n[REQ-7 memory-use]")[0]      # M20: the single-agent memory-use instruction is prompt text outside the memory block and outside its budget
    assert len(blk.split()) <= 600                                                                        # whole delivered block, exact (word) count
    ev = {e["kind"]: e["data"] for e in s.repo.events(res.run_id)}
    assert ev["memory_retrieval"]["stats"]["rendered_block_tokens"] == len(blk.split()) and ev["memory_retrieval"]["stats"]["role_multiplier"] == 1
