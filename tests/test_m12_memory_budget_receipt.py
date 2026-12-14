"""M12.3: the effective memory budget and its accounting are bound into the immutable pre/terminal receipts; mutations invalidate attestation; all paths share one shape."""
import asyncio, copy, json
import pytest
from conftest import FakeLLM, REQ
from edumas import receipts
from edumas.auth import Principal
from edumas.memory.store import Candidate
from edumas.service import Service

KEYS = {"enabled", "mode", "retrieval_performed", "requested_budget_tokens", "effective_budget_tokens", "token_count_kind", "rendered_tokens", "role_allocation", "tokenizer", "budget_certified", "trim_disposition", "error"}


class Tok:
    exact = True; model = "unit-test-tokenizer"; url = "http://tok.invalid/tokenize"
    def count(self, t): return len(t)


def make(monkeypatch, tmp_path, memory=True, budget="400"):
    env = {"EDUMAS_STATE_BACKEND": "sqlite", "EDUMAS_SQLITE_PATH": str(tmp_path / "s.sqlite"), "EDUMAS_LEDGER_PATH": str(tmp_path / "l.json"), "EDUMAS_BUDGET_LOG": str(tmp_path / "l.jsonl"), "EDUMAS_SOURCE_REVISION": "c" * 40,
           "EDUMAS_RECEIPTS_STRICT": "1", "EDUMAS_DATASET_SHA256": "d" * 64, "EDUMAS_RUNNER_ID": "t", "EDUMAS_MEMORY": "1" if memory else "0", "EDUMAS_MEMORY_INDEX": "0", "EDUMAS_MEMORY_MODE": "m3", "EDUMAS_MEMORY_BUDGET_TOKENS": budget}
    for k, v in env.items(): monkeypatch.setenv(k, v)
    monkeypatch.setattr(receipts, "_CACHE", {}); monkeypatch.setattr(receipts, "served_identity", lambda cfg: {"fixture": "scripted"})
    svc = Service(); svc.exec.llm = svc.llm = FakeLLM(svc.cfg); svc._tok = Tok(); return svc


def bodies(svc, run_id):
    pre = svc.repo.q("SELECT receipt_json FROM run_receipts WHERE run_id=?", (run_id,))[0][0]; term = svc.repo.q("SELECT receipt_json FROM run_receipts_terminal WHERE run_id=?", (run_id,))[0][0]
    return json.loads(pre), json.loads(term)


async def memory_run(svc):
    lid = "L_b"; pr = Principal("p", frozenset({lid})); sid = svc.repo.create_session(); svc.memory.bind_session(sid, lid, pr)
    ev = svc.memory.add_event(lid, sid, "seed", "turn", {"text": "seed", "attempt": ""}, 1.0, actor=pr)
    for k, v in (("pref.style", "visual"), ("pref.length", "short")): svc.memory.apply(lid, Candidate(kind="preference", key=k, value={"value": v}, basis="explicit", event_id=ev, run_id="seed", observed_at=1.0), 1.0, actor=pr)
    sid2 = svc.repo.create_session(); svc.memory.bind_session(sid2, lid, pr)
    return await svc.turn(sid2, dict(REQ), mode="escalation", principal=pr)


def test_memory_run_binds_effective_budget_allocation_count_tokenizer_and_is_admissible(monkeypatch, tmp_path):
    async def go():
        svc = make(monkeypatch, tmp_path)
        try:
            r = await memory_run(svc); pre, term = bodies(svc, r.run_id); p0 = pre["identities"]["memory_budget"]; m = term["terminal"]["memory_account"]      # M13-D: PRE = configuration (before any dispatch), TERMINAL = actual allocation
            assert set(p0) == KEYS and p0["retrieval_performed"] is False and p0["requested_budget_tokens"] == 400
            assert set(m) == KEYS and m["enabled"] and m["requested_budget_tokens"] == m["effective_budget_tokens"] == 400 and m["token_count_kind"] == "exact" and m["budget_certified"] is True
            assert m["rendered_tokens"] <= 400 and set(m["role_allocation"]) and m["tokenizer"]["model"] == "unit-test-tokenizer"
            assert pre["bindings"]["memory_budget_sha256"] == receipts._sha(p0) and term["bindings"]["memory_account_sha256"] == receipts._sha(m) and receipts.memory_binding_problems(pre, term) == []
            adm = receipts.admission(svc.repo, r.run_id); assert not [w for w in adm["reasons"] if "memory" in w or w.startswith("receipts") or "digest" in w], adm
        finally: await svc.close()
    asyncio.run(go())


@pytest.mark.parametrize("mutate,expect", [
    (lambda pre, term: pre["identities"]["memory_budget"].update(effective_budget_tokens=590), "memory_budget_binding_mismatch"),
    (lambda pre, term: pre["identities"]["memory_budget"].update(requested_budget_tokens=999), "memory_budget_binding_mismatch"),
    (lambda pre, term: term["terminal"]["memory_account"].update(effective_budget_tokens=590), "terminal_memory_account_binding_mismatch"),
    (lambda pre, term: term["terminal"]["memory_account"].update(requested_budget_tokens=999), "terminal_memory_requested_budget_tokens_differs_from_pre"),
    (lambda pre, term: term["bindings"].update(memory_budget_sha256="0" * 64), "terminal_memory_budget_binding_differs"),
    (lambda pre, term: pre["identities"]["memory_budget"].update(rendered_tokens=9999), "memory_budget_binding_mismatch"),
    (lambda pre, term: pre["identities"]["memory_budget"].update(token_count_kind="estimated"), "memory_budget_binding_mismatch"),
])
def test_mutating_the_receipted_budget_invalidates_attestation(monkeypatch, tmp_path, mutate, expect):
    async def go():
        svc = make(monkeypatch, tmp_path)
        try:
            r = await memory_run(svc); pre, term = bodies(svc, r.run_id); pre, term = copy.deepcopy(pre), copy.deepcopy(term); mutate(pre, term)
            assert expect in receipts.memory_binding_problems(pre, term)
        finally: await svc.close()
    asyncio.run(go())


def test_self_consistent_forgery_is_still_flagged_when_internally_inconsistent(monkeypatch, tmp_path):
    async def go():
        svc = make(monkeypatch, tmp_path)
        try:
            r = await memory_run(svc); pre, term = bodies(svc, r.run_id); pre, term = copy.deepcopy(pre), copy.deepcopy(term)
            m = term["terminal"]["memory_account"]; m["rendered_tokens"], m["effective_budget_tokens"] = 900, 800                  # re-hash consistently, but claim certification beyond the count/request
            term["bindings"]["memory_account_sha256"] = receipts._sha(m)
            assert "effective_budget_differs_from_requested" in receipts.memory_binding_problems(pre, term)
            m["effective_budget_tokens"] = 400; term["bindings"]["memory_account_sha256"] = receipts._sha(m)
            assert "certified_budget_not_supported_by_exact_count" in receipts.memory_binding_problems(pre, term)
        finally: await svc.close()
    asyncio.run(go())


def test_effective_config_identity_changes_with_the_budget(monkeypatch, tmp_path):
    svc = make(monkeypatch, tmp_path)
    try:
        def cfg(limit):
            monkeypatch.setenv("EDUMAS_MEMORY_BUDGET_TOKENS", str(limit))
            return receipts.build_pre(svc, "r", "s", requested_policy="escalation", effective_policy="E2", raw_request=REQ, request=REQ, notes={}, max_calls=4)["bindings"]
        a, b = cfg(590), cfg(600); assert a["effective_config_sha256"] != b["effective_config_sha256"] and a["memory_budget_sha256"] != b["memory_budget_sha256"]
    finally: asyncio.run(svc.close())


def test_memory_disabled_and_zero_call_paths_have_the_same_shape(monkeypatch, tmp_path):
    async def go():
        svc = make(monkeypatch, tmp_path, memory=False)
        try:
            r = await svc.turn(svc.repo.create_session(), dict(REQ), mode="escalation"); pre, term = bodies(svc, r.run_id); m = pre["identities"]["memory_budget"]
            assert set(m) == KEYS and m["enabled"] is False and m["token_count_kind"] == "not_applicable" and m["requested_budget_tokens"] is None and receipts.memory_binding_problems(pre, term) == []
            z = await svc.turn(svc.repo.create_session(), {"text": "Please check my answer.", "intent": "check"}, mode="skill_first"); assert z.calls == 0
            pre0, term0 = bodies(svc, z.run_id); assert set(pre0["identities"]["memory_budget"]) == KEYS and receipts.memory_binding_problems(pre0, term0) == [] and set(receipts.admission(svc.repo, z.run_id)["reasons"]) <= {"dirty_source_tree"}      # only the in-tree dirty-source gate may differ
        finally: await svc.close()
    asyncio.run(go())


def test_single_agent_receipt_names_the_real_recipient_role(monkeypatch, tmp_path):
    """M21.2 (Codex note): the single generalist receives the block as `single`; the terminal role allocation must not keep the internal `teaching` key."""
    async def go():
        svc = make(monkeypatch, tmp_path)
        try:
            lid = "L_s"; pr = Principal("p", frozenset({lid})); sid = svc.repo.create_session(); svc.memory.bind_session(sid, lid, pr)
            ev = svc.memory.add_event(lid, sid, "seed", "turn", {"text": "seed", "attempt": ""}, 1.0, actor=pr)
            svc.memory.apply(lid, Candidate(kind="preference", key="pref.style", value={"value": "visual"}, basis="explicit", event_id=ev, run_id="seed", observed_at=1.0), 1.0, actor=pr)
            sid2 = svc.repo.create_session(); svc.memory.bind_session(sid2, lid, pr)
            r = await svc.turn(sid2, dict(REQ), principal=pr, arm="A5", controls={"memory": "m3"})
            pre, term = bodies(svc, r.run_id); m = term["terminal"]["memory_account"]
            assert m["role_allocation"] and set(m["role_allocation"]) == {"single"} and m["budget_certified"] is True and sum(m["role_allocation"].values()) <= m["rendered_tokens"]
            assert receipts.memory_binding_problems(pre, term) == []
        finally: svc.repo.close() if hasattr(svc.repo, "close") else None
    asyncio.run(go())
