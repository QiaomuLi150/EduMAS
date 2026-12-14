"""M16-B Phase 1: the independent qualification observer refuses BEFORE dispatch and classifies reported usage (no network; httpx objects only)."""
import asyncio, hashlib, json, sys
from pathlib import Path
import httpx, pytest
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
S = pytest.importorskip("m16_qual_strict", reason="scripts/ not part of this export (e.g. the Codex sealed CPU replay)")


class Tok:
    def count_text(self, t): return len(t.split())


def obs(tmp_path, plan, monkeypatch):
    monkeypatch.setenv("EDUMAS_PG_SCHEMA", "m15mem_q_test")
    o = S.Observer.__new__(S.Observer); o.plan, o.prefix, o.out, o.lim, o.tok = plan, "m15mem_q_", tmp_path, S.EXPECTED, Tok()
    o.i = o.tokens = o.inflight = o.peak = o.gen_attempts = o.starts = 0; o.rows, o.refusals = [], []; o.journal_rows = o.ledger_final = o.slot = None
    import threading; o.lock = threading.Lock(); return o


def req(texts, path="/v1/embeddings"): return httpx.Request("POST", "http://enc.invalid" + path, json={"input": texts})


def plan_for(*batches): return [{"sha": S._texts_sha(b), "tokens": sum(len(t.split()) for t in b), "purpose": "x"} for b in batches]


def test_refuses_unplanned_request_and_token_drift_before_dispatch(tmp_path, monkeypatch):
    o = obs(tmp_path, plan_for(["a b c"]), monkeypatch)
    with pytest.raises(RuntimeError, match="differs from the next planned"): asyncio.run(o.before(req(["other text"])))
    assert o.i == 0 and o.refusals


def test_refuses_generation_and_count_beyond_plan(tmp_path, monkeypatch):
    o = obs(tmp_path, plan_for(["a b"]), monkeypatch)
    with pytest.raises(RuntimeError, match="generation"): asyncio.run(o.before(req(["x"], "/v1/chat/completions")))
    r = asyncio.run(o.before(req(["a b"]))); o.after(r, response=httpx.Response(200, json={"usage": {"prompt_tokens": 2}}))
    with pytest.raises(RuntimeError, match="exceed the sealed plan"): asyncio.run(o.before(req(["a b"])))


def test_usage_classification_matched_mismatched_unreported_error_unknown(tmp_path, monkeypatch):
    o = obs(tmp_path, plan_for(["a"], ["a b"], ["a b c"], ["d"], ["e f"]), monkeypatch)
    for texts, resp, exc in ((["a"], httpx.Response(200, json={"usage": {"prompt_tokens": 1}}), None), (["a b"], httpx.Response(200, json={"usage": {"prompt_tokens": 3}}), None),
                             (["a b c"], httpx.Response(200, json={}), None), (["d"], httpx.Response(500), None), (["e f"], None, TimeoutError())):
        r = asyncio.run(o.before(req(texts))); o.after(r, response=resp, exc=exc)
    assert [r["outcome"] for r in o.rows] == ["matched", "mismatched", "unreported", "http_error", "unknown_outcome"] and o.inflight == 0


def test_inactive_outside_the_campaign_schema(tmp_path, monkeypatch):
    o = obs(tmp_path, [], monkeypatch); monkeypatch.setenv("EDUMAS_PG_SCHEMA", "edumas"); assert not o.active()


def test_v2_usage_is_never_coerced_and_always_terminal():
    assert S.classify_usage({"usage": {"prompt_tokens": 3}}, 3)[0] == "matched"
    for bad in ({"usage": {"prompt_tokens": 3.0}}, {"usage": {"prompt_tokens": "3"}}, {"usage": {"prompt_tokens": True}}, {"usage": ["x"]}, {"usage": {"prompt_tokens": -1}}, ["x"]):
        assert S.classify_usage(bad, 3)[0] == "invalid_usage", bad
    assert S.classify_usage({"usage": {"prompt_tokens": 3, "total_tokens": 4}}, 3)[0] == "conflicting_usage"
    assert S.classify_usage({}, 3)[0] == "unreported"


def test_v2_serial_limit_and_cross_process_slot_lock(tmp_path, monkeypatch):
    o = obs(tmp_path, plan_for(["a b"], ["a b"]), monkeypatch); o.lim = {**S.EXPECTED, "max_in_flight": 1}
    asyncio.run(o.before(req(["a b"])))
    with pytest.raises(RuntimeError, match="in-flight"): asyncio.run(o.before(req(["a b"])))
    import subprocess
    h = S.acquire_slot(str(tmp_path / "slot")); r = subprocess.run([sys.executable, "-c", f"import sys; sys.path.insert(0, {str(Path(S.__file__).parent)!r}); import m16_qual_strict as s; s.acquire_slot({str(tmp_path / 'slot')!r})"], capture_output=True, text=True)
    assert r.returncode != 0; h.close()
