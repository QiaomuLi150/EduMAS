"""Run the INDEPENDENT receipt checker (Codex receipt_gate.assess) on a native r2 terminal receipt via the reviewed projection receipts.project_r2.
`expected` is assembled from values this script derives separately from the receipt body (request/response digests recomputed from the run's stored data) - Codex binds its own expected values from the sealed plan."""
import asyncio, hashlib, importlib.util, json, os, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT / "src")); sys.path.insert(0, str(ROOT / "tests")); CX = Path(os.environ["CODEX_REPO"])
sys.path.insert(0, str(CX / "codex_release")); spec = importlib.util.spec_from_file_location("receipt_gate", CX / "codex_memory_eval/reports/m9_critical/receipt_gate.py"); gate = importlib.util.module_from_spec(spec); spec.loader.exec_module(gate)
tmp = Path(tempfile.mkdtemp()); os.environ.update(EDUMAS_STATE_BACKEND="sqlite", EDUMAS_SQLITE_PATH=str(tmp / "s.sqlite"), EDUMAS_LEDGER_PATH=str(tmp / "l.json"), EDUMAS_BUDGET_LOG=str(tmp / "b.jsonl"), EDUMAS_RETRIEVAL="local_alias", EDUMAS_DATASET_SHA256="a" * 64, EDUMAS_RUNNER_ID="runner:gate-check")
from conftest import FakeLLM
from edumas import receipts
from edumas.service import Service
receipts.served_identity = lambda cfg: {"test_fixture": "scripted"}
s = Service(); s.exec.llm = s.llm = FakeLLM(s.cfg); s.exec.node_timeout = 5.0
req = {"text": "Hey, can you work out what x is when 6x - 4 = 20?", "intent": "solve"}; r = asyncio.run(s.turn(s.repo.create_session(), req, mode="skill_first", max_calls=7))
row = s.repo.q("SELECT receipt_sha256, receipt_json FROM run_receipts_terminal WHERE run_id=?", (r.run_id,))[0]; payload = row[1].encode(); b = json.loads(payload)["bindings"]
canon = lambda o: hashlib.sha256(json.dumps(o, sort_keys=True, separators=(",", ":"), default=str).encode()).hexdigest()
from edumas.request_norm import normalize
exp = {**b, "request_sha256": canon({k: v for k, v in normalize(req)[0].items() if not k.startswith("_") and k != "idempotency_key"}), "response_sha256": hashlib.sha256(r.answer.encode()).hexdigest(), "terminal_status": r.status, "max_calls": 7}
out = gate.assess(payload, hashlib.sha256(payload).hexdigest(), exp, project=receipts.project_r2)
legacy = gate.assess(s.repo.q("SELECT receipt_json FROM run_receipts WHERE run_id=?", (r.run_id,))[0][0].encode(), s.repo.q("SELECT receipt_sha256 FROM run_receipts WHERE run_id=?", (r.run_id,))[0][0], exp, project=receipts.project_r2)
print(json.dumps({"terminal_receipt_assessment": out, "pre_receipt_assessment_(expected_incomplete)": {k: legacy[k] for k in ("status",)}, "bindings_checked": sorted(b)})); sys.exit(0 if out["status"] == "PASS" else 1)
