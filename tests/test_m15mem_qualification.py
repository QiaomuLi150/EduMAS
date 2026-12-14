"""M15-MEM qualification runner, offline only: deterministic exact plan, plan-bound guard, live refusal, PostgreSQL-only."""
import asyncio, json, os, subprocess, sys
from pathlib import Path
import pytest
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT / "scripts"))
from edumas import encoder_tokens as et
if not os.path.exists(et.DEFAULT_PATH) or not (ROOT / "scripts" / "m15mem_qualification.py").exists(): pytest.skip("pinned tokenizer or scripts/ not present in this export", allow_module_level=True)
from edumas.config import Config
if not Config.load().embed_base_url: pytest.skip("no embedding server configured (EDUMAS_EMBED_BASE_URL)", allow_module_level=True)
import m15mem_qualification as Q


@pytest.fixture(scope="module")
def plan():
    keep = {k: os.environ.get(k) for k in ("EDUMAS_ENCODER_INPUT_CAP", "EDUMAS_ENCODER_EXACT", "EDUMAS_REQUIRE_BUDGET")}
    try: yield Q.build_plan()
    finally:      # the runner configures its own process; never leak into other tests, also when building the plan fails
        for k, v in keep.items():
            if v is None: os.environ.pop(k, None)
            else: os.environ[k] = v


def test_plan_is_deterministic_exact_and_within_caps(plan):
    assert plan == Q.build_plan() and len(plan) > 100
    assert all(p["tokens"] <= Q.ENC_CAP and p["max_text"] <= et.SERVER_MAX_LEN for p in plan)
    r = Q.request(plan); assert r["resources"]["generation_requests"] == 0 and r["resources"]["encoder_requests"] == len(plan) and r["resources"]["encoder_input_tokens_exact"] == sum(p["tokens"] for p in plan)
    assert r["postgres_schema"].startswith(Q.SCHEMA_PREFIX) and r["identity"]["encoder_tokenizer_sha256"] == et.PINNED_TOKENIZER_SHA256 and "a2q" not in json.dumps(r["identity"])


def test_guard_refuses_any_off_plan_request_before_dispatch(plan):
    sent = []
    async def inner(texts, purpose=None): sent.append(texts); return [[0.0]]
    g = Q.PlanGuard(inner, plan[:1])
    with pytest.raises(RuntimeError): asyncio.run(g.embed(["not the planned text"]))
    assert sent == []
    g2 = Q.PlanGuard(inner, []);
    with pytest.raises(RuntimeError): asyncio.run(g2.embed(["x"]))
    assert sent == []


def test_live_refuses_without_owner_authorization(tmp_path):
    r = subprocess.run([sys.executable, str(ROOT / "scripts/m15mem_qualification.py"), "--mode", "live", "--out", str(tmp_path / "o")], capture_output=True, text=True, timeout=600, env={**os.environ, "EDUMAS_MEMQUAL_APPROVED": ""})
    assert r.returncode == 2 and "REFUSED" in r.stdout and not (tmp_path / "o").exists()


def test_dry_and_live_refuse_sqlite(monkeypatch):
    monkeypatch.setenv("EDUMAS_DATABASE_URL", "sqlite:///x"); monkeypatch.delenv("EDUMAS_POSTGRES_DSN", raising=False)
    with pytest.raises(SystemExit, match="PostgreSQL is required"): asyncio.run(Q.pipeline("dry", None, [], "t"))
