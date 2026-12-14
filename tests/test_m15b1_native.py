"""M15-B.1: A2 raw RAG on NATIVE backends - real Qdrant collection (isolated name, deleted afterwards) + PostgreSQL (EDUMAS_TEST_PG_DSN) + deterministic embedding fixture through the charged encoder path.
Verifies ranking, temporal applicability, ownership, deletion, actual context delivery to the single generalist, and charged ingestion. Skipped unless both backends are configured."""
import asyncio, os, time, uuid
import pytest
from test_m15b1_integrity import stack, HINT, offers   # noqa: F401  (fixture reuse)
from edumas.auth import Principal
from edumas.config import Config
from edumas.memory.baselines import RawIndex

pytestmark = pytest.mark.skipif(not os.environ.get("EDUMAS_TEST_PG_DSN"), reason="needs EDUMAS_TEST_PG_DSN (native PostgreSQL)")
DAY = 86400.0


def ticketed(st, coro_fn, emb=40):
    """Run an encoder-using coroutine inside an admitted, settled ticket (the sealed rule: no encoder request outside a ticket), exactly like fixture ingestion would be charged in a real campaign."""
    from edumas.inference import TURN_ACCOUNT, TurnAccount
    rid = st.reserve(attempts=1, tokens=100, emb=emb); tk = st.gov.open_turn(rid, st.lid, ttl_s=3600)
    acct = TurnAccount(max_calls=tk.max_calls, max_tokens=tk.max_tokens, max_embeddings=tk.max_embeddings, on_dispatch=lambda att: st.gov.mark_dispatched(rid, att), on_result=lambda att, u: st.gov.record_result(att, u))
    acct.resv_id, acct.campaign_id = rid, tk.campaign_id; acct.on_check = lambda: st.gov.assert_active(rid)
    async def go():
        TURN_ACCOUNT.set(acct); return await coro_fn()
    try: return asyncio.run(go())
    finally: st.gov.settle(rid, acct.attempts(), acct.tokens_committed(), acct.dispatched, "completed", acct.embeddings_used)


@pytest.fixture
def native(stack):
    url = Config.load().qdrant_url
    if not url: pytest.skip("no Qdrant")
    col = "m15b1_test_" + uuid.uuid4().hex[:8]
    from qdrant_client import QdrantClient
    raw = RawIndex(url, stack.svc.llm, stack.svc.memory, collection=col, client=QdrantClient(url=url, timeout=180))      # shared Qdrant: payload-index creation can exceed the 20 s default under load
    stack.svc.raw_index = raw; stack.raw = raw; stack.col = col
    yield stack
    try: raw.c.delete_collection(col)
    except Exception: pass


def seed(st, learner, text, age_days, principal=None):
    sid = st.svc.repo.create_session(); P = principal or Principal("pT", frozenset({learner}))
    try: st.svc.memory.bind_session(sid, learner, P)
    except Exception: pass
    ts = time.time() - age_days * DAY; eid = st.svc.memory.add_event(learner, sid, "seed_" + uuid.uuid4().hex[:6], "turn", {"text": text}, ts, actor=P)
    ticketed(st, lambda: st.raw.add_turn(learner, eid, "student", text, ts, sid)); return eid


def test_native_ranking_dedup_temporal_order_ownership_and_deletion(native):
    st = native; P = Principal("pT", frozenset({"LT"})); PU = Principal("pU", frozenset({"LU"}))
    old = seed(st, "LT", "I prefer labelled sketches when learning torque problems", 40, P)
    new = seed(st, "LT", "Actually correct that: I now prefer numbered steps for torque problems", 1, P)
    dup = seed(st, "LT", "I prefer labelled sketches when learning torque problems", 39, P)            # duplicate text (deduplicated)
    junk = seed(st, "LT", "my favourite colour is green and i like soup", 2, P)
    foreign = seed(st, "LU", "labelled sketches numbered steps torque problems prefer", 0.1, PU)      # most similar text, other owner
    q = "torque problems labelled sketches numbered steps prefer"
    top = ticketed(st, lambda: st.raw.retrieve_plus("LT", q, k=2)); ids = [p["event_id"] for p in top]
    assert foreign not in ids and junk not in ids and new in ids and set(ids) <= {old, dup, new}      # ranking: only the relevant snippets (one of the duplicate pair, plus the correction), never the foreign learner or the irrelevant note
    assert foreign not in {p["event_id"] for p in ticketed(st, lambda: st.raw.retrieve_plus("LT", q, k=8))}                  # ownership at the native filter
    allp = ticketed(st, lambda: st.raw.retrieve_plus("LT", q, k=8)); texts = [p["text"] for p in allp]
    assert sum("labelled sketches when learning" in t for t in texts) == 1                                         # de-duplication
    assert [p["ts"] for p in allp] == sorted(p["ts"] for p in allp) and allp[-1]["event_id"] in (new, junk)         # chronological presentation: the correction is later than the original
    # temporal applicability: equal relevance, different age, k=1 -> the newer one
    a = seed(st, "LT", "xylophone quartz resonance please", 60, P); b = seed(st, "LT", "xylophone quartz resonance kindly", 1, P)
    assert [p["event_id"] for p in ticketed(st, lambda: st.raw.retrieve_plus("LT", "xylophone quartz resonance", k=1))] == [b]
    # erasure: the authoritative store is re-checked, a deleted event is never returned
    st.svc.repo.x("DELETE FROM mem_events WHERE event_id=?", (new,)); ids2 = [p["event_id"] for p in ticketed(st, lambda: st.raw.retrieve_plus("LT", q, k=8))]
    assert new not in ids2 and ({old, dup} & set(ids2))


def test_native_delivery_reaches_only_a2_and_ingestion_is_charged(native):
    st = native; P = Principal("pT", frozenset({"LT"})); seed(st, "LT", "I prefer labelled sketches for torque problems", 3, P); seed(st, "LU", "secret foreign note about torque sketches", 0.1, Principal("pU", frozenset({"LU"})))
    body = {**HINT, "text": "A bar pivots at one end; a mass hangs on it. Give me a hint about torque and sketches."}
    sid = st.session(); n0 = st.wire.n_enc; g0 = len(st.wire.log)
    r = st.offer(sid, "A2", "n-a2", body=body, emb=4); assert r.status_code == 200
    gen = [b for kind, b in st.wire.log[g0:] if kind == "gen"]; single = [b for b in gen if "single expert" in b["messages"][0]["content"]]
    prompt = " ".join(m["content"] for b in single for m in b["messages"])
    assert "PAST INTERACTION SNIPPETS" in prompt and "labelled sketches for torque" in prompt and "secret foreign note" not in prompt            # evidence actually delivered to the generalist; foreign learner absent
    j = offers.export_join(st.repo, st.gov, "n-a2"); assert offers.verify_join(j) == [] and len(j["maintenance_dispatches"]) == 1 and st.wire.n_enc - n0 == j["terminal_receipt"]["dispatches"]["encoder"] + 1      # query before terminal receipt, ingestion after, both charged
    assert st.raw.count_learner("LT") == 2                                                                                                       # the turn's own text was indexed natively
    sid1 = st.session(); g1 = len(st.wire.log); st.offer(sid1, "A1", "n-a1", body=body)
    assert "PAST INTERACTION SNIPPETS" not in " ".join(m["content"] for kind, b in st.wire.log[g1:] if kind == "gen" for m in b["messages"])         # A1: no cross-session memory
    assert st.gov.status(st.cid)["invariant_ok"] and offers.audit(st.repo, st.gov)["ok"]
