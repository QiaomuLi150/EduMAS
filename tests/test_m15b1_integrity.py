"""M15-B.1: comparator integrity. (1) replay identity bound to session + canonical request + effective arm + controls (Codex A0->A4 replay defect), (2) concurrent conflicting offers, (3) one-to-one offer join
(request identity, effective configuration, full response, publication, dispatch journal, receipts), (4) API-level resource parity across the five arms (joint encoder/generation limit, over-budget,
cancellation, transient failure, maintenance charges), (5) the static x skills factorial cell. Scripted wire provider behind the REAL inference path; SQLite by default, real PostgreSQL via EDUMAS_TEST_PG_DSN."""
import asyncio, hashlib, json, threading, time
import httpx, pytest
from fastapi.testclient import TestClient
from conftest import REQ
from m15b1_support import Wire, det_embed
from edumas import api, armctl, offers
from edumas.auth import AuthRegistry
from edumas.config import Config
from edumas.inference import LLM, Ledger
from edumas.service import Service

HINT = {"text": "A ball is dropped from rest from 45 m. Use g = 9.81 m/s^2. How long until it lands? Give me a hint.", "student_attempt": "I divided distance by acceleration.", "intent": "hint", "constraint": "hint_only"}
KEY = "k-tok-"
ARMS = ("A0", "A1", "A2", "A3", "A4")


class EmbRaw:
    """Raw-index stand-in that really embeds through the charged encoder path (query + ingestion), learner-scoped, deletion-aware, chronological."""
    def __init__(self, llm, store): self.llm, self.s, self.rows = llm, store, []
    async def add_turn(self, learner, eid, role, text, ts, session_id=None):
        v = (await self.llm.embed([text], purpose="raw_index"))[0]; self.rows.append({"learner_id": learner, "event_id": eid, "text": text, "ts": ts, "v": v})
    async def retrieve_plus(self, learner, query, k=8, **kw):
        q = (await self.llm.embed([query]))[0]; alive = {r[0] for r in self.s.r.q("SELECT event_id FROM mem_events WHERE learner_id=?", (learner,))}
        sc = sorted(((sum(a * b for a, b in zip(q, r["v"])), r) for r in self.rows if r["learner_id"] == learner and r["event_id"] in alive), key=lambda x: -x[0])[:k]
        return sorted([r for _, r in sc], key=lambda r: r["ts"])


@pytest.fixture
def stack(env, tmp_path, monkeypatch):
    key = "secret-key-LT"; (tmp_path / "auth.json").write_text(json.dumps({"keys": [{"sha256": AuthRegistry.hash_key(key), "principal": "pT", "learners": ["LT"]}]}))
    for k, v in {"EDUMAS_ARMS": "1", "EDUMAS_REQUIRE_BUDGET": "1", "EDUMAS_CANDIDATE_ID": "cand-A", "EDUMAS_MEMORY": "1", "EDUMAS_MEMORY_INDEX": "0", "EDUMAS_AUTH_KEYS": str(tmp_path / "auth.json"), "EDUMAS_RETRIEVAL": "local_alias",
                 "EDUMAS_LEDGER_PATH": str(tmp_path / "l.json"), "EDUMAS_BUDGET_LOG": str(tmp_path / "b.jsonl"), "EDUMAS_CAMPAIGN_LOCK_DIR": str(tmp_path / "locks")}.items(): monkeypatch.setenv(k, v)
    cfg = Config.load(); cfg.llm_base_url = "http://llm.invalid/v1"; cfg.embed_base_url = "http://enc.invalid/v1"; cfg.limits.request_deadline_s = 60
    s = Service(cfg=cfg, repo=env.repo, ledger_path=tmp_path / "l.json"); wire = Wire(); llm = LLM(cfg, Ledger(tmp_path / "l2.json", 10**4, 10**8)); llm.client = httpx.AsyncClient(transport=httpx.MockTransport(wire)); llm.input_counter = lambda m: 100
    llm.embed_sink = lambda ev: env.repo.record_embedding(s._cur_run["id"], ev); s.llm = s.exec.llm = llm; s._tok = type("T", (), {"exact": True, "count": lambda self, x: max(1, len(x) // 4)})(); s.raw_index = EmbRaw(llm, s.memory)
    api._state.clear(); api._state.update(svc=s, inflight=0, meta={}, rev="f" * 40, tasks={}); gov = api._gov(); cid = "c" + __import__("uuid").uuid4().hex[:6]; gov.create_campaign(cid, "cand-A", 500, 10**6, max_embeddings=200, max_concurrent=5, turn_max_attempts=8, turn_max_tokens=6000)
    lid = gov.acquire_lease(cid, "cand-A", "h", ttl_s=10**6); c = TestClient(api.app); H = {"Authorization": "Bearer " + key}
    class St: pass
    st = St(); st.svc, st.wire, st.gov, st.cid, st.lid, st.c, st.H, st.n, st.repo = s, wire, gov, cid, lid, c, H, 0, env.repo
    def session(learner=True):
        r = c.post("/v1/sessions", json={"learner_id": "LT"} if learner else {}, headers=H); assert r.status_code == 200, r.text; return r.json()["session_id"]
    def reserve(attempts=8, tokens=6000, emb=4):
        st.n += 1; return list(gov.reserve_group(cid, lid, f"{cid}g{st.n}", {"a": {"attempts": attempts, "tokens": tokens, "embeddings": emb}}, ttl_s=3600).values())[0]
    def offer(sid, arm, key, body=None, controls=None, resv=None, **kw):
        rv = resv or reserve(**kw); q = f"?arm={arm}" + (f"&controls={json.dumps(controls)}" if controls else "") + f"&resv_id={rv}&lease_id={lid}"
        return c.post(f"/v1/sessions/{sid}/turns{q}", json={**(body or HINT), "idempotency_key": key}, headers=H)
    st.session, st.reserve, st.offer = session, reserve, offer; return st


# =========================================================== 1/2. replay identity
def test_identical_replay_returns_the_original_and_dispatches_nothing(stack):
    sid = stack.session(); r1 = stack.offer(sid, "A4", "k1"); assert r1.status_code == 200
    n = (stack.wire.n_gen, stack.wire.n_enc); r2 = stack.offer(sid, "A4", "k1")
    assert r2.status_code == 200 and r2.json()["run_id"] == r1.json()["run_id"] and (stack.wire.n_gen, stack.wire.n_enc) == n
    assert [o["outcome"] for o in offers.export_join(stack.repo, stack.gov, "k1")["offers"]] == ["new", "replay"]


@pytest.mark.parametrize("first,second", [("A0", "A4"), ("A4", "A0"), ("A1", "A2"), ("A3", "A4")])
def test_cross_arm_reuse_is_refused_and_the_original_is_untouched(stack, first, second):
    sid = stack.session(); r1 = stack.offer(sid, first, "k2"); assert r1.status_code == 200; n = (stack.wire.n_gen, stack.wire.n_enc)
    r2 = stack.offer(sid, second, "k2"); assert r2.status_code == 409 and "run_id" not in r2.json() and "answer" not in r2.json() and (stack.wire.n_gen, stack.wire.n_enc) == n      # no copied answer, no dispatch
    j = offers.export_join(stack.repo, stack.gov, "k2"); assert [o["outcome"] for o in j["offers"]] == ["new", "rejected_mismatch"] and j["offers"][1]["run_id"] is None and offers.verify_join(j) == []
    assert j["run"]["run_id"] == r1.json()["run_id"] and stack.repo.q("SELECT COUNT(*) FROM runs WHERE idempotency_key='k2'")[0][0] == 1


def test_changed_body_and_changed_controls_are_refused(stack):
    sid = stack.session(); assert stack.offer(sid, "A4", "k3").status_code == 200
    assert stack.offer(sid, "A4", "k3", body={**HINT, "student_attempt": "a different attempt"}).status_code == 409                   # changed body
    assert stack.offer(sid, "A4", "k3", controls={"personalization": False}).status_code == 409                                       # changed controls (same arm, body, session)
    assert stack.offer(sid, "A4", "k3", controls={}).status_code == 200                                                                # empty controls == arm preset: identical offer
    sid2 = stack.session(); assert stack.offer(sid2, "A4", "k3").status_code == 409                                                    # other session
    assert [o["outcome"] for o in offers.export_join(stack.repo, stack.gov, "k3")["offers"]] == ["new", "rejected_mismatch", "rejected_mismatch", "replay", "rejected_mismatch"]


def test_invalid_controls_and_missing_key_fail_closed(stack):
    sid = stack.session(); rv = stack.reserve(); n = (stack.wire.n_gen, stack.wire.n_enc)
    assert stack.offer(sid, "A4", "k4", controls={"nonsense": 1}, resv=rv).status_code == 400
    r = stack.c.post(f"/v1/sessions/{sid}/turns?arm=A4&resv_id={rv}&lease_id={stack.lid}", json=HINT, headers=stack.H); assert r.status_code == 400      # arm offers must be joinable
    assert (stack.wire.n_gen, stack.wire.n_enc) == n


def test_non_arm_and_unbound_runs_cannot_answer_an_arm_offer_and_vice_versa(stack):
    sid = stack.session(); rv = stack.reserve()
    r0 = stack.c.post(f"/v1/sessions/{sid}/turns?mode=E2&resv_id={rv}&lease_id={stack.lid}", json={**HINT, "idempotency_key": "k5"}, headers=stack.H); assert r0.status_code == 200      # legacy (non-arm) run
    assert stack.offer(sid, "A4", "k5").status_code == 409                                                                             # an arm offer is never answered by an unbound run
    rv2 = stack.reserve(); assert stack.c.post(f"/v1/sessions/{sid}/turns?mode=E2&resv_id={rv2}&lease_id={stack.lid}", json={**HINT, "idempotency_key": "k5"}, headers=stack.H).status_code == 200      # same non-arm offer replays
    sid2 = stack.session(); assert stack.offer(sid2, "A0", "k6").status_code == 200
    rv3 = stack.reserve(); assert stack.c.post(f"/v1/sessions/{sid2}/turns?mode=B0&resv_id={rv3}&lease_id={stack.lid}", json={**HINT, "idempotency_key": "k6"}, headers=stack.H).status_code == 409     # non-arm offer vs arm-bound key


def test_concurrent_conflicting_first_offers_exactly_one_binds(stack):
    """DB-level atomicity: many threads race to bind one key to different offers; exactly one 'new' row exists and only its owner proceeds."""
    sid = stack.session(); repo = stack.repo; wins = []
    def go(arm, i):
        o = offers.identity(sid, {**HINT}, arm, {}, "E2")
        if repo.offer_record("race", o, "new", f"run_{arm}_{i}"): wins.append(arm)
    ts = [threading.Thread(target=go, args=(a, i)) for i, a in enumerate(ARMS * 4)]; [t.start() for t in ts]; [t.join() for t in ts]
    assert len(wins) == 1 and repo.q("SELECT COUNT(*) FROM offer_ledger WHERE idem_key='race' AND outcome='new'")[0][0] == 1


def test_api_race_loser_is_refused_without_dispatch_and_ticket_is_released(stack, monkeypatch):
    """Both offers pass the early check (simulated by hiding the binding); the atomic bind decides: the loser gets 409, sends nothing and its reservation is released."""
    sid = stack.session(); assert stack.offer(sid, "A0", "k7").status_code == 200; n = (stack.wire.n_gen, stack.wire.n_enc)
    monkeypatch.setattr(type(stack.repo), "offer_first", lambda self, key: None)
    monkeypatch.setattr(type(stack.repo), "get_run_by_key", lambda self, key: None)
    rv = stack.reserve(); r = stack.offer(sid, "A4", "k7", resv=rv); assert r.status_code == 409 and (stack.wire.n_gen, stack.wire.n_enc) == n
    assert stack.gov.reservation(rv)["status"] == "released_undispatched"


# =========================================================== 3. one-to-one join
@pytest.mark.parametrize("arm", ARMS)
def test_join_is_complete_and_verifies_for_every_arm(stack, arm):
    sid = stack.session(); r = stack.offer(sid, arm, "j-" + arm); assert r.status_code == 200
    j = offers.export_join(stack.repo, stack.gov, "j-" + arm); assert offers.verify_join(j) == [], offers.verify_join(j)
    assert j["pre_receipt"]["arm"]["arm"] == arm and j["run"]["response"]["answer"] == r.json()["answer"] and len(j["publication"]["assistant_messages"]) == 1
    assert j["terminal_receipt"]["dispatches"]["generation"] + j["terminal_receipt"]["dispatches"]["encoder"] == len(j["dispatch_journal"]) > 0
    assert bool(j["maintenance_dispatches"]) == (arm == "A2")                                                                                   # only the raw-memory arm writes post-turn maintenance
    assert offers.audit(stack.repo, stack.gov)["ok"]


def test_join_covers_replay_refusal_abstention_and_zero_dispatch(stack):
    sid = stack.session(); assert stack.offer(sid, "A4", "z1").status_code == 200 and stack.offer(sid, "A4", "z1").status_code == 200       # replay
    sidc = stack.session(); rc = stack.offer(sidc, "A4", "z2", body={"text": "Please check my answer.", "intent": "check"}); assert rc.json()["status"] == "clarification_required"   # zero-dispatch clarification
    jc = offers.export_join(stack.repo, stack.gov, "z2"); assert offers.verify_join(jc) == [] and jc["dispatch_journal"] == []
    rs = stack.offer(stack.session(), "A4", "z3", attempts=1)                                                                                  # over-budget offer: fails closed, still joinable
    assert offers.verify_join(offers.export_join(stack.repo, stack.gov, "z3")) == [], offers.verify_join(offers.export_join(stack.repo, stack.gov, "z3"))
    assert offers.audit(stack.repo, stack.gov)["ok"]


def test_join_fails_closed_on_tampering_and_cross_arm_evidence(stack):
    sid = stack.session(); stack.offer(sid, "A3", "t1"); good = offers.export_join(stack.repo, stack.gov, "t1"); assert offers.verify_join(good) == []
    import copy
    def broken(mut):
        j = copy.deepcopy(good); mut(j); return offers.verify_join(j)
    assert "effective_arm_differs_from_offer" in broken(lambda j: j["pre_receipt"]["arm"].update(arm="A4"))
    assert "response_hash_mismatch" in broken(lambda j: j["run"]["response"].update(answer="copied answer"))
    assert "publication_count_2_expected_1" in broken(lambda j: j["publication"]["assistant_messages"].append("dup"))
    assert "dispatch_count_mismatch" in broken(lambda j: j.update(dispatch_journal=j["dispatch_journal"][:-1]))
    assert "terminal_receipt_missing" in broken(lambda j: j.update(terminal_receipt=None)) and "no_run_bound" in broken(lambda j: j.update(run=None))
    assert "replay_not_identical_offer" in broken(lambda j: j["offers"].append({**j["offers"][0], "outcome": "replay", "offer_sha256": "x"})) and "offer_binding_count_0" in broken(lambda j: j["offers"].clear())
    assert "ticket_not_settled" in broken(lambda j: j.update(reservation={"status": "active"}))


# =========================================================== 4. API-level resource parity
def test_resource_parity_across_the_five_arms_at_the_api(stack):
    rows = {}
    for a in ARMS:
        sid = stack.session(); w0 = (stack.wire.n_gen, stack.wire.n_enc); rv = stack.reserve(); r = stack.offer(sid, a, "p-" + a, resv=rv); assert r.status_code == 200, (a, r.text)
        j = offers.export_join(stack.repo, stack.gov, "p-" + a); rl = j["pre_receipt"]["resource_limits"]
        gen, enc = stack.wire.n_gen - w0[0], stack.wire.n_enc - w0[1]; mt = len(j["maintenance_dispatches"])
        assert j["terminal_receipt"]["dispatches"]["generation"] == gen and j["terminal_receipt"]["dispatches"]["encoder"] + mt == enc, a            # journal (+ post-turn maintenance) == wire, generation and encoder
        rows[a] = (rl["attempts"], rl["tokens"], rl["encoders"], rl["ticket"]["campaign_id"] == stack.cid, gen <= 8, stack.gov.reservation(rv)["status"] == "settled")
    assert len({v[:3] for v in rows.values()}) == 1 and all(v[3:] == (True, True, True) for v in rows.values()), rows                          # identical effective ticket limits for every arm
    st = stack.gov.status(stack.cid); assert st["invariant_ok"] and st["admission_gate"] == "PASS" and st["reserved_attempts"] == 0
    assert stack.wire.peak <= 2                                                                                                                 # joint generation+encoder concurrency never exceeds the limiter


@pytest.mark.parametrize("arm", ARMS)
def test_over_budget_offer_is_stopped_by_the_ticket_for_every_arm(stack, arm):
    sid = stack.session(); w0 = stack.wire.n_gen; rv = stack.reserve(attempts=2); r = stack.offer(sid, arm, "ob-" + arm, resv=rv)
    assert stack.wire.n_gen - w0 <= 2                                                                                                           # never more starts than the ticket allows
    st = stack.gov.status(stack.cid); assert st["invariant_ok"] and st["admission_gate"] == "PASS"
    j = offers.export_join(stack.repo, stack.gov, "ob-" + arm); assert offers.verify_join(j) == [], offers.verify_join(j)


def test_maintenance_write_is_charged_and_refused_when_over_the_encoder_budget(stack):
    sid = stack.session(); w0 = stack.wire.n_enc; rv = stack.reserve(emb=2); assert stack.offer(sid, "A2", "m1", resv=rv).status_code == 200
    j = offers.export_join(stack.repo, stack.gov, "m1"); assert stack.wire.n_enc - w0 == 2 and j["terminal_receipt"]["dispatches"]["encoder"] == 1 and len(j["maintenance_dispatches"]) == 1          # query before the terminal receipt; raw ingestion = separately journalled maintenance; both charged
    sid2 = stack.session(); w1 = stack.wire.n_enc; rv2 = stack.reserve(emb=1); r = stack.offer(sid2, "A2", "m2", resv=rv2); assert r.status_code == 200
    assert stack.wire.n_enc - w1 == 1 and stack.gov.status(stack.cid)["invariant_ok"]                                                           # ingestion refused (best-effort maintenance); the answer is unaffected, nothing unaccounted
    assert offers.verify_join(offers.export_join(stack.repo, stack.gov, "m2")) == []


@pytest.mark.parametrize("arm", ["A0", "A4"])
def test_transient_provider_failure_is_charged_identically(stack, arm):
    stack.wire.fail_first = 1; sid = stack.session(); w0 = stack.wire.n_gen; rv = stack.reserve(); r = stack.offer(sid, arm, "f-" + arm, resv=rv); assert r.status_code == 200 and r.json()["status"] in ("failed", "abstained", "completed", "clarification_required")      # a provider failure is a response, not a server error, in every arm
    j = offers.export_join(stack.repo, stack.gov, "f-" + arm); assert j["terminal_receipt"]["dispatches"]["generation"] == stack.wire.n_gen - w0 >= 1 and offers.verify_join(j) == []
    assert stack.gov.status(stack.cid)["invariant_ok"]


def test_client_disconnect_cancels_the_turn_and_settles_the_ticket(stack):
    """Real server, real socket: the client drops the connection while a generation request is in flight."""
    import uvicorn, socket
    try: socket.create_connection(("127.0.0.1", 9), timeout=0.2)
    except AssertionError: pytest.skip("loopback sockets are disabled in this replay environment (the check runs in the in-tree suite)")
    except OSError: pass
    sid = stack.session(); stack.wire.block_gen_at = stack.wire.n_gen + 2; rv = stack.reserve()
    sock = socket.socket(); sock.bind(("127.0.0.1", 0)); port = sock.getsockname()[1]; sock.close()
    server = uvicorn.Server(uvicorn.Config(api.app, host="127.0.0.1", port=port, log_level="error")); th = threading.Thread(target=server.run, daemon=True); th.start()
    for _ in range(100):
        try:
            if httpx.get(f"http://127.0.0.1:{port}/health", timeout=1).status_code == 200: break
        except Exception: time.sleep(0.1)
    try:
        with pytest.raises(httpx.ReadTimeout):
            httpx.post(f"http://127.0.0.1:{port}/v1/sessions/{sid}/turns?arm=A4&resv_id={rv}&lease_id={stack.lid}", json={**HINT, "idempotency_key": "c1"}, headers=stack.H, timeout=1.5)
        for _ in range(60):
            if stack.gov.reservation(rv)["status"] not in ("reserved", "active"): break
            time.sleep(0.2)
    finally: server.should_exit = True; th.join(timeout=10)
    rvs = stack.gov.reservation(rv); j = stack.gov.journal(rv)
    assert rvs["status"] in ("interrupted_charged", "released_undispatched", "settled") and j["generation"] == stack.wire.n_gen - (stack.wire.block_gen_at - 2) and stack.gov.status(stack.cid)["invariant_ok"]
    run = stack.repo.get_run_by_key("c1"); assert run is None or run["status"] != "running"


# =========================================================== 5. static x skills factorial cell
def test_static_x_skills_cell_is_meaningful_and_causally_interpretable(env, tmp_path, monkeypatch):
    """Skill dispatch is node-level (the solver role) and independent of the graph shape, so (static, skills) = fixed DAG whose solver node is served by the deterministic registry. 2x2 holds every
    other mechanism constant (verification forced, recovery selective)."""
    from test_m15b_arms import Model, turn
    monkeypatch.setenv("EDUMAS_SKILLS", "1")
    for k, v in dict(EDUMAS_MEMORY="1", EDUMAS_MEMORY_INDEX="0", EDUMAS_STATE_BACKEND="sqlite", EDUMAS_SQLITE_PATH=str(tmp_path / "t.sqlite"), EDUMAS_LEDGER_PATH=str(tmp_path / "l.json"), EDUMAS_BUDGET_LOG=str(tmp_path / "b.jsonl"), EDUMAS_RETRIEVAL="local_alias").items(): monkeypatch.setenv(k, v)
    s = Service(); s.llm = s.exec.llm = Model(s.cfg); s._tok = type("T", (), {"exact": True, "count": lambda self, x: max(1, len(x) // 4)})(); s.exec.node_timeout = 5.0
    sid_ = lambda: (lambda x: (s.memory.bind_session(x, "LT", __import__("edumas.auth", fromlist=["Principal"]).Principal("pT", frozenset({"LT"}))), x)[1])(s.repo.create_session())
    skill = {"text": "What is 12.5 km/h in m/s?", "intent": "solve"}
    from edumas.auth import Principal
    P = Principal("pT", frozenset({"LT"})); cells = {}
    for orch in ("static", "adaptive"):
        for sk in (False, True):
            ctl = {"orchestration": orch, "skills": sk, "verification": "forced", "recovery": "selective"}
            sid = s.repo.create_session(); s.memory.bind_session(sid, "LT", P); s.llm.log.clear()
            r = asyncio.run(s.turn(sid, skill, principal=P, arm="A4", controls=ctl)); roles = [("solver" if "Domain Solver" in c["system"] else "verifier" if "Verifier" in c["system"] else "other") for c in s.llm.log]
            cells[(orch, sk)] = (r.status, r.route, roles, resolve_mode(ctl))
    assert cells[("static", True)][2].count("solver") == 0 and cells[("static", False)][2].count("solver") >= 1          # skills remove ONLY the solver model call, inside a fixed DAG
    assert cells[("static", True)][2].count("verifier") == cells[("static", False)][2].count("verifier") >= 1               # the rest of the DAG is unchanged (forced verifier still runs)
    assert cells[("adaptive", True)][2].count("solver") == 0 and cells[("adaptive", False)][2].count("solver") >= 1
    assert cells[("static", True)][1] == cells[("static", False)][1] and cells[("adaptive", True)][1] == cells[("adaptive", False)][1]      # same graph with and without skills
    assert armctl.resolve("A4", orchestration="static", skills=True).mode_dict()["skill_first"] and armctl.resolve("A3").mode_dict()["skill_first"] is False


def resolve_mode(ctl): return armctl.resolve("A4", **ctl).base_mode


def test_pre_ledger_run_owning_a_key_never_answers_an_arm_offer(stack):
    """A run created before the offer ledger existed (no binding row) owns the key; an arm offer must be refused, not answered with it."""
    sid = stack.session(); stack.repo.start_run("run_legacy_1", sid, "B0", "single", "legacy-key"); n = (stack.wire.n_gen, stack.wire.n_enc)
    r = stack.offer(sid, "A0", "legacy-key"); assert r.status_code == 409 and (stack.wire.n_gen, stack.wire.n_enc) == n
    assert [o["outcome"] for o in offers.export_join(stack.repo, stack.gov, "legacy-key")["offers"]] == ["rejected_mismatch"]


@pytest.mark.parametrize("arm", ["A0", "A4"])
def test_replay_of_a_zero_dispatch_clarification_returns_the_original(stack, arm):
    """Deployment finding (native PostgreSQL): a clarification run carries no idempotency_key column; its replay must come from the offer binding, not 409 'in flight'."""
    sid = stack.session(); body = {"text": "Please check my answer.", "intent": "check"}; r1 = stack.offer(sid, arm, "cl-" + arm, body=body, emb=0, attempts=2); assert r1.json()["status"] == "clarification_required"
    n = (stack.wire.n_gen, stack.wire.n_enc); r2 = stack.offer(sid, arm, "cl-" + arm, body=body, emb=0, attempts=2)
    assert r2.status_code == 200 and r2.json()["run_id"] == r1.json()["run_id"] and (stack.wire.n_gen, stack.wire.n_enc) == n
    j = offers.export_join(stack.repo, stack.gov, "cl-" + arm); assert [o["outcome"] for o in j["offers"]] == ["new", "replay"] and offers.verify_join(j) == []


def test_join_scopes_publication_to_the_run_in_a_multi_turn_session(stack):
    """M15-C finding: a six-turn episode holds one assistant message per run in ONE session; the per-offer join must count only that run's publication."""
    sid = stack.session()
    for i in range(3): assert stack.offer(sid, "A4", f"mt-{i}", body={**HINT, "text": HINT["text"] + f" (turn {i})"}).status_code == 200
    for i in range(3):
        j = offers.export_join(stack.repo, stack.gov, f"mt-{i}"); assert len(j["publication"]["assistant_messages"]) == 1 and offers.verify_join(j) == []


def test_cap_denied_verifier_publishes_unverified_solver_answer(stack, monkeypatch):
    """M4.4 owner policy (E0-03 A3 reproduction): a relay's typed pre-dispatch cap refusal of the VERIFIER publishes the intact solver answer, labelled
    UNVERIFIED; it is never retried as service pressure and never turned into an abstention."""
    monkeypatch.setenv("EDUMAS_M411", "0")   # M4.11: forced-verification arms now abstain (owner decision); this pins the M4.4 cap-skip path itself
    base = stack.wire.base; denied = []
    async def capped(request):
        body = json.loads(request.content) if request.content else {}
        if any("Verifier" in (m.get("content") or "") for m in body.get("messages", []) if m.get("role") == "system"):
            denied.append(1); return httpx.Response(429, json={"error": "edumas_relay_cap_denied"})
        return await base(request)
    stack.wire.base = capped
    sid = stack.session(); rv = stack.reserve(); r = stack.offer(sid, "A3", "cap-A3", resv=rv)
    assert r.status_code == 200, r.text
    out = r.json(); print(json.dumps({k: out.get(k) for k in ("status", "verification_scope", "detail")})[:600])
    assert denied == [1]                                   # exactly one verifier request, denied, not retried
    assert out["status"] == "completed"
    assert "denied by the token cap" in out["verification_scope"] and "NOT independently verified" in out["verification_scope"]   # M4.4.4: TUTOR route wording
    j = offers.export_join(stack.repo, stack.gov, "cap-A3"); assert offers.verify_join(j) == []
