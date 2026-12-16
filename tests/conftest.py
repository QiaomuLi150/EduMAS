import sys
from pathlib import Path
import pytest
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from edumas.config import Config

# Some tests record the revision under test. In a history-free copy there is no git: fall back to the SOURCE_REVISION file the exporter writes, else "unversioned" (an explicit EDUMAS_SOURCE_REVISION always wins).
def _source_revision() -> str:
    import subprocess
    root = Path(__file__).resolve().parents[1]
    try:
        r = subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True, timeout=10)
        if r.returncode == 0 and r.stdout.strip(): return r.stdout.strip()
    except (OSError, subprocess.SubprocessError): pass
    f = root / "SOURCE_REVISION"
    return f.read_text().strip() if f.exists() else "unversioned"
import os as _os
_os.environ.setdefault("EDUMAS_SOURCE_REVISION", _source_revision())

# The published copy leaves out some evaluation data; the tests that read it are not collected there.
_NEEDS = {"test_m24_graders.py": "data/edupersonal/grader_validation_v1.json", "test_m24l.py": "data/edupersonal/m24l_frozen_params.json", "test_m25_evidence.py": "evidence/m24/raw"}
collect_ignore = [test for test, need in _NEEDS.items() if not (Path(__file__).resolve().parents[1] / need).exists()]
from edumas.executor import Executor
from edumas.knowledge import Graph
from edumas.storage import Repo


class FakeLLM:
    """Scripted offline model: deterministic specialist behaviour; counts calls. Never used as live evidence."""
    def __init__(self, cfg, ledger=None):
        self.calls = []; self.cfg = cfg; self.leak = False; self.solver_value = 3.0289126640769135
    async def chat(self, messages, budget, max_tokens=None, temperature=0.0, tag="", thinking=False, json_mode=True, meta=None):
        budget.take_call()
        import uuid, time as _t
        budget.attempt_log.append({"attempt_id": "fake_" + uuid.uuid4().hex[:12], **(meta or {}), "status": "ok", "usage_known": True, "prompt_tokens": 10,
                                   "completion_tokens": 5, "total_tokens": 15, "latency_s": 0.0, "t_start": _t.time(), "t_end": _t.time()})
        sysm, user = messages[0]["content"], messages[-1]["content"]
        role = ("solver" if "Domain Solver" in sysm else "diagnostic" if "Diagnostic" in sysm else
                "teaching" if "Teaching agent" in sysm else "verifier" if "Verifier" in sysm else "single")
        self.calls.append(role)
        used_tool = any("TOOL_RESULT" in m["content"] for m in messages)
        if role in ("solver", "verifier", "single") and not used_tool:
            out = {"action": "tool_call", "tool": "calc", "arguments": {"expression": "sqrt(2*45/9.81)"}}
        elif role == "solver":
            out = {"action": "complete", "artifact": {"steps": ["t=sqrt(2h/g)"], "checkable_expression": "sqrt(2*45/9.81)",
                   "numeric_value": self.solver_value, "units": "s", "final_answer": f"{self.solver_value:.4g} s"}}
        elif role == "diagnostic":
            out = {"action": "complete", "artifact": {"evidence": ["student wrote x"], "misconception": "forgot to distribute",
                   "predicted_error": "x=9", "uncertainty": "low"}}
        elif role == "teaching":
            txt = "The answer is 3.029 s." if self.leak and "PREVIOUS ATTEMPT" not in user else "Re-check how you expand the bracket."
            out = {"action": "complete", "artifact": {"mode": "hint", "text": txt, "concept_refs": ["alg.distribute"]}}
        elif role == "verifier":
            out = {"action": "complete", "artifact": {"status": "pass", "independent_answer": "3.03 s", "issue_codes": [], "implicated_roles": [], "notes": "ok"}}
        else:
            out = {"action": "complete", "artifact": {"steps": [], "numeric_value": 3.03, "final_answer": "3.03 s", "response_text": "3.03 s"}}
        import json as j
        return {"text": j.dumps(out), "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}, "latency": 0.0, "finish": "stop"}
    async def aclose(self): pass


@pytest.fixture
def env(tmp_path):
    cfg = Config.load(); cfg.limits.request_deadline_s = 30
    import os, uuid
    dsn = os.environ.get("EDUMAS_TEST_PG_DSN")   # M12: run the same suites on a REAL isolated PostgreSQL schema (unique per test, dropped afterwards)
    if dsn:
        sch = "m12t_" + uuid.uuid4().hex[:10]; os.environ["EDUMAS_PG_SCHEMA"] = sch; repo = Repo("postgres", dsn=dsn)
    else:
        repo = Repo("sqlite", ":memory:")
    llm = FakeLLM(cfg)
    def make(faults=None):
        ex = Executor(cfg, llm, repo, Graph(), faults); ex.node_timeout = 2.0
        return ex
    yield type("E", (), dict(cfg=cfg, repo=repo, llm=llm, make=staticmethod(make)))
    if dsn:
        repo.conn.rollback(); repo.conn.execute(f'DROP SCHEMA "{sch}" CASCADE'); repo.conn.commit(); repo.conn.close()


def pg_test_dsn() -> str:
    """The PostgreSQL the integration tests run against: the test setting, else the app's own. Empty means skip."""
    if _os.environ.get("EDUMAS_SKIP_PG"): return ""
    return _os.environ.get("EDUMAS_TEST_PG_DSN") or Config.load().postgres_dsn


@pytest.fixture
def edumas_pg(monkeypatch):
    """That database with the `edumas` schema selected (the application creates the schema itself; creating it here as well is harmless)."""
    import psycopg
    dsn = pg_test_dsn()
    with psycopg.connect(dsn, autocommit=True) as c: c.execute("CREATE SCHEMA IF NOT EXISTS edumas")
    monkeypatch.setenv("EDUMAS_PG_SCHEMA", "edumas")      # an earlier test may have left its own schema name behind
    return dsn


REQ = {"text": "A ball is dropped from rest from 45 m. How long to fall? g=9.81", "student_attempt": "t = 45/9.81", "intent": "hint", "constraint": "hint_only"}


@pytest.fixture(autouse=True)
def _stall_watchdog():
    """M13: a stalled (deadlocked) test must fail loudly with every thread's traceback instead of hanging a campaign (EDUMAS_TEST_STALL_S, default 240 s per test)."""
    import faulthandler, os
    faulthandler.dump_traceback_later(int(os.environ.get("EDUMAS_TEST_STALL_S", "240")), exit=True)
    yield
    faulthandler.cancel_dump_traceback_later()


_BEFORE_M28 = ("test_m22_", "test_m23_", "test_m24_", "test_m25_", "test_m26", "test_m27_")
# the reliability invariants (stale publication, duplicates, erasure, course isolation) must hold at BOTH the previous behaviour and the M28 default
_BOTH_LEVELS = ("test_m23_durable", "test_m26_stale_learner_state", "test_m26f_reliability", "test_m26f_multicourse_app")


def pytest_generate_tests(metafunc):
    if metafunc.module.__name__ in _BOTH_LEVELS and "_pedagogy_level" in metafunc.fixturenames:
        metafunc.parametrize("_pedagogy_level", ["m26", "p3", "p4", "p5", "p6", "p9"], indirect=True)


@pytest.fixture(autouse=True)
def _pedagogy_level(request, monkeypatch):
    """M28 made p3 the default. Tests written for the M22-M27 behaviour state that behaviour explicitly (EDUMAS_PEDAGOGY=m26); the reliability modules run at both levels; M28's own tests set the level they test."""
    import os
    level = getattr(request, "param", None)
    if level is not None: monkeypatch.setenv("EDUMAS_PEDAGOGY", level)
    elif request.module.__name__.startswith(_BEFORE_M28) and "EDUMAS_PEDAGOGY" not in os.environ: monkeypatch.setenv("EDUMAS_PEDAGOGY", "m26")
    return level
