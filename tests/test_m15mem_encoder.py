"""M15-MEM: exact pinned-encoder input commitments. Pinned tokenizer identity, serialized-boundary counts, pre-dispatch admission on the exact count,
fail-closed exact mode, recorded encoder usage, and reconciliation (matched / mismatched / unknown retained). Scripted providers only - no embedding is sent."""
import os, pytest
from test_m15b1_integrity import stack, HINT, offers   # noqa: F401
from test_m15c1_readiness import ticketed_embed
from edumas import encoder_tokens as et

needs_tok = pytest.mark.skipif(not os.path.exists(et.DEFAULT_PATH), reason="pinned tokenizer snapshot not present on this host")

# Reference counts from transformers 5.16.1 / tokenizers 0.23.2 AutoTokenizer(<pinned snapshot>).encode(text, add_special_tokens=True) (scripts/m15mem_tokenizer_parity.py)
REF = {"": 1, "hello": 2, "Hello world, this is a test.": 8, "<|endoftext|>": 2, "中文字符数学函数导数": None}


@needs_tok
def test_pinned_identity_and_serialized_boundary():
    t = et.get(); assert t.sha256 == et.PINNED_TOKENIZER_SHA256 and t.n_post == 1                     # one <|endoftext|> appended per text by the post-processor
    assert t.count_text("") == 1 and t.count_text("<|endoftext|>") == 2                                # an added token in the text is ONE token (split_special_tokens=False)
    assert t.count_text("hello", add_special_tokens=False) + 1 == t.count_text("hello")
    r = t.count_request(["a", "b c"]); assert r["total"] == sum(r["per_text"]) and r["method"] == "exact_pinned"   # each text tokenized independently


@needs_tok
def test_wrong_pin_is_refused(tmp_path):
    with pytest.raises(et.TokenizerUnavailable): et.EncoderTokenizer(et.DEFAULT_PATH, sha256="0" * 64)
    p = tmp_path / "t.json"; p.write_text(open(et.DEFAULT_PATH).read().replace('"NFC"', '"NFKC"'))
    with pytest.raises(et.TokenizerUnavailable): et.EncoderTokenizer(str(p), sha256=None)              # a different pipeline is never silently counted


@needs_tok
def test_exact_commitment_admits_by_real_tokens_and_records_reported_usage(stack, monkeypatch):
    monkeypatch.setenv("EDUMAS_ENCODER_INPUT_CAP", "2048"); monkeypatch.setenv("EDUMAS_ENCODER_EXACT", "1"); stack.svc.llm.cfg.embed_model = et.PINNED_MODEL
    tok = et.get(); stack.wire.enc_usage = lambda texts: {"prompt_tokens": sum(tok.count_text(x) for x in texts), "total_tokens": sum(tok.count_text(x) for x in texts)}
    words = " ".join(["word"] * 3000)                     # the Codex probe: 3,000 words passed the old per-text WORD guard; here it is counted in real tokens
    big = "a" * 2046                                      # 2,048 bytes under the old byte bound; far fewer real tokens
    w0 = stack.wire.n_enc; res, rid = ticketed_embed(stack, [words, big, "短い文 中文"])
    assert res == ["refused", "ok", "ok"] and stack.wire.n_enc - w0 == 2                              # over the cap in REAL tokens => never dispatched
    rows = stack.repo.q("SELECT est_tokens, actual_tokens FROM res_dispatches WHERE resv_id=? ORDER BY created_at, dispatch_id", (rid,))
    assert [e for e, _ in rows] == [tok.count_text(big), tok.count_text("短い文 中文")] and all(e == a for e, a in rows)     # commitment == server-reported usage
    rec = stack.gov.encoder_reconcile(rid); assert rec["matched"] == 2 and rec["mismatched"] == [] and rec["unknown_outcomes"] == 0
    assert stack.gov.status(stack.cid)["invariant_ok"]


@needs_tok
def test_mismatch_and_unreported_usage_are_surfaced_not_assumed(stack, monkeypatch):
    monkeypatch.setenv("EDUMAS_ENCODER_INPUT_CAP", "2048"); stack.svc.llm.cfg.embed_model = et.PINNED_MODEL
    stack.wire.enc_usage = lambda texts: {"prompt_tokens": 999}; _, rid = ticketed_embed(stack, ["x y z"])
    rec = stack.gov.encoder_reconcile(rid); assert rec["matched"] == 0 and rec["mismatched"][0]["reported"] == 999
    stack.wire.enc_usage = lambda texts: {}; _, rid2 = ticketed_embed(stack, ["x y z"])
    rec2 = stack.gov.encoder_reconcile(rid2); assert rec2["unreported"] == 1 and rec2["matched"] == 0


def test_unknown_outcome_stays_charged_at_the_commitment(stack, monkeypatch):
    rid = stack.reserve(emb=2); stack.gov.open_turn(rid, stack.lid, ttl_s=3600)
    stack.gov.mark_dispatched(rid, {"kind": "encoder", "reserved": 41})                                # dispatched, result lost
    rec = stack.gov.encoder_reconcile(rid); assert rec["unknown_outcomes"] == 1 and rec["unknown_committed"] == 41 and rec["returned"] == 0


def test_exact_mode_fails_closed_without_the_pinned_tokenizer_or_model(stack, monkeypatch):
    monkeypatch.setenv("EDUMAS_ENCODER_INPUT_CAP", "2048"); monkeypatch.setenv("EDUMAS_ENCODER_EXACT", "1")
    monkeypatch.setenv("EDUMAS_ENCODER_TOKENIZER", "/nonexistent/tokenizer.json"); stack.svc.llm.cfg.embed_model = et.PINNED_MODEL
    w0 = stack.wire.n_enc; res, _ = ticketed_embed(stack, ["hi"]); assert res == ["refused"] and stack.wire.n_enc == w0
    monkeypatch.delenv("EDUMAS_ENCODER_TOKENIZER"); stack.svc.llm.cfg.embed_model = "some/other-encoder"
    res, _ = ticketed_embed(stack, ["hi"]); assert res == ["refused"] and stack.wire.n_enc == w0       # a different encoder is never counted with the pinned tokenizer
    monkeypatch.delenv("EDUMAS_ENCODER_EXACT"); res, rid = ticketed_embed(stack, ["hi"]); assert res == ["ok"]
    assert stack.repo.q("SELECT est_tokens FROM res_dispatches WHERE resv_id=?", (rid,))[0][0] == 4     # non-exact mode: labelled byte bound (2 bytes + 2)


@needs_tok
def test_server_max_length_is_refused_pre_dispatch(stack, monkeypatch):
    monkeypatch.setenv("EDUMAS_ENCODER_INPUT_CAP", "100000"); stack.svc.llm.cfg.embed_model = et.PINNED_MODEL
    w0 = stack.wire.n_enc; res, _ = ticketed_embed(stack, [" ".join(["w"] * 9000)]); assert res == ["refused"] and stack.wire.n_enc == w0
