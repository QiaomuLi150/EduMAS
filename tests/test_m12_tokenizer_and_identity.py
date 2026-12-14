"""M12.2: exact / estimated / unknown token counts; zero-call receipt auditability; canonical source-identity digest."""
import asyncio, json, os
from types import SimpleNamespace
import httpx, pytest
from edumas.memory import arms


class Tok:
    exact = True
    def count(self, t): return len(t)


def run(tok, blocks, budget=600, require_exact=True):
    store = SimpleNamespace(_auth=lambda *a: None, learner_of=lambda s: "L")
    async def retrieve(*a, **k): return {"blocks": dict(blocks), "used": [{"item_id": "a", "roles": ["teaching"]}], "stats": {}}
    o = arms.retrieve; arms.retrieve = retrieve
    try: return asyncio.run(arms.arm_context("m3", store, None, None, tok, "L", "s", {}, [], "r", budget_tokens=budget, require_exact=require_exact))
    finally: arms.retrieve = o


def test_outage_never_certifies_and_withholds_but_keeps_allocation_evidence(monkeypatch):
    monkeypatch.setattr(httpx, "post", lambda *a, **k: (_ for _ in ()).throw(httpx.ConnectError("down")))
    t = arms.Tokenizer("http://x.invalid/v1", "m"); out = run(t, {"teaching": "H:\n- [M:a@v1] " + "token " * 100})
    st = out["stats"]
    assert out["blocks"] == {} and out["used"] == [] and st["token_count_kind"] == "estimated" and st["tokens_exact"] is None and st["m3_budget_certified"] is False and st["m3_budget_ok"] is False
    assert st["m3_context_withheld"] == "exact_tokenizer_unavailable" and "teaching" in st["m3_planned_roles"] and st["tokens_estimated"] and "m3_budget" in st


def test_estimate_is_not_cached_as_exact(monkeypatch):
    calls = {"n": 0}
    def post(*a, **k):
        calls["n"] += 1
        if calls["n"] == 1: raise httpx.ConnectError("down")
        return SimpleNamespace(json=lambda: {"count": 7})
    monkeypatch.setattr(httpx, "post", post); t = arms.Tokenizer("http://x.invalid/v1", "m")
    assert t.count_checked("abcd" * 10) == (10, False) and t.count_checked("abcd" * 10) == (7, True)      # recovery returns an exact count; the estimate was never cached


def test_exact_path_certifies_and_boundary_preserved():
    out = run(Tok(), {"teaching": "H:\n- [M:a@v1] " + "x" * 20}, budget=600)
    assert out["stats"]["token_count_kind"] == "exact" and out["stats"]["m3_budget_certified"] is True and out["stats"]["tokens_exact"] == len(arms._render(out["blocks"]))


def test_optional_exact_mode_reports_estimate_without_certifying(monkeypatch):
    monkeypatch.setattr(httpx, "post", lambda *a, **k: (_ for _ in ()).throw(httpx.ConnectError("down")))
    out = run(arms.Tokenizer("http://x.invalid/v1", "m"), {"teaching": "H:\n- [M:a@v1] x"}, require_exact=False)
    assert out["stats"]["m3_budget_certified"] is False and out["stats"]["token_count_kind"] == "estimated" and out["blocks"]


def test_source_digest_scheme_is_canonical_and_matches_receipt_identity(tmp_path):
    from edumas import receipts
    d, n, files = receipts.source_digest_v1(); ident = receipts.source_identity()
    assert ident["src_tree_sha256"] == d and ident["src_digest_scheme"] == receipts.SRC_DIGEST_SCHEME and ident["n_files"] == n
    (tmp_path / "src/pkg").mkdir(parents=True); (tmp_path / "src/pkg/a.py").write_text("x=1\n")
    d2, n2, f2 = receipts.source_digest_v1(tmp_path); assert n2 == 1 and list(f2) == ["src/pkg/a.py"] and d2 != d


def test_zero_call_clarification_is_fully_auditable(monkeypatch, tmp_path):
    from edumas import receipts
    from edumas.service import Service
    for k, v in {"EDUMAS_STATE_BACKEND": "sqlite", "EDUMAS_SQLITE_PATH": str(tmp_path / "s.sqlite"), "EDUMAS_LEDGER_PATH": str(tmp_path / "l.json"), "EDUMAS_BUDGET_LOG": str(tmp_path / "l.jsonl"), "EDUMAS_SOURCE_REVISION": "a" * 40, "EDUMAS_RECEIPTS_STRICT": "1", "EDUMAS_DATASET_SHA256": "b" * 64, "EDUMAS_RUNNER_ID": "test"}.items(): monkeypatch.setenv(k, v)
    monkeypatch.setattr(receipts, "_CACHE", {}); monkeypatch.setattr(receipts, "served_identity", lambda cfg: {"fixture": "scripted"})
    async def go():
        svc = Service()
        try:
            res = await svc.turn(svc.repo.create_session(), {"text": "Please check my answer.", "intent": "check"}, mode="skill_first")
            pre = svc.repo.q("SELECT receipt_sha256, receipt_json FROM run_receipts WHERE run_id=?", (res.run_id,))[0]; term = svc.repo.q("SELECT receipt_sha256, receipt_json FROM run_receipts_terminal WHERE run_id=?", (res.run_id,))[0]
            body = json.loads(term[1]); stored = svc.repo.get_run(res.run_id)
            assert res.calls == 0 and res.status == "clarification_required" and stored["status"] == "clarification_required"
            assert body["pre_receipt_sha256"] == pre[0] and body["bindings"]["terminal_status"] == stored["status"] and body["bindings"]["source_commit"] == "a" * 40
            import hashlib
            assert body["bindings"]["response_sha256"] == hashlib.sha256(json.loads(stored["response_json"])["answer"].encode()).hexdigest()
            assert body["bindings"]["source_manifest_sha256"] == receipts.source_digest_v1()[0] and body["terminal"]["tokens"] == {"prompt": 0, "completion": 0}
            assert not svc.repo.q("SELECT 1 FROM inference_attempts WHERE run_id=?", (res.run_id,))      # zero calls: no attempt rows, still auditable
        finally: await svc.close()
    asyncio.run(go())
