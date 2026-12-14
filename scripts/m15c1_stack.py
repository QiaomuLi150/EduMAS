"""M15-C.1 multi-process evaluation stack for offline rehearsal and (later) live operation: scripted provider  <-  independent capture relay  <-  API (uvicorn, native PostgreSQL isolated schema, isolated Qdrant prefix).
All three are SEPARATE OS processes on loopback. The API can be stopped (SIGTERM) or killed (SIGKILL) and restarted against the same persistent PostgreSQL state.
Environment identities and isolation settings are written to `identity.json` (no secrets)."""
import json, os, signal, socket, subprocess, sys, time, uuid
from pathlib import Path
import httpx
ROOT = Path(__file__).resolve().parents[1]
PY = sys.executable


def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


def wait_http(url, timeout=60):
    t = time.time()
    while time.time() - t < timeout:
        try:
            if httpx.get(url, timeout=1.5).status_code < 500: return True
        except Exception: time.sleep(0.2)
    raise RuntimeError(f"not ready: {url}")


class Stack:
    def __init__(self, work: Path, revision: str, namespaces: list[str], schema: str | None = None, encoder_cap: int = 2048, qdrant_timeout_s: int = 180, embed_model: str = "scripted-embed", encoder_exact: bool = False):
        from edumas.auth import AuthRegistry
        self.work = Path(work); self.work.mkdir(parents=True, exist_ok=True); self.revision = revision; self.uid = uuid.uuid4().hex[:8]; self.schema = schema or f"m15c1_{self.uid}"; self.prefix = f"m15c1_{self.uid}_"
        self.key = "runner-key-" + self.uid; (self.work / "auth.json").write_text(json.dumps({"keys": [{"sha256": AuthRegistry.hash_key(self.key), "principal": "runner", "learners": namespaces}]}))
        self.capture = self.work / "capture.jsonl"; self.ports = {"provider": free_port(), "relay": free_port(), "api": free_port()}; self.procs: dict = {}; self.encoder_cap = encoder_cap; self.qdrant_timeout_s = qdrant_timeout_s; self.embed_model = embed_model; self.encoder_exact = encoder_exact      # M15-MEM: a pinned-encoder campaign sets encoder_exact (fail-closed exact commitments)

    # ---- processes
    def _spawn(self, name, args, env=None):
        log = open(self.work / f"{name}.log", "ab"); self.procs[name] = subprocess.Popen(args, cwd=ROOT, env={**os.environ, **(env or {})}, stdout=log, stderr=log)
    def start_provider(self): self._spawn("provider", [PY, "-B", str(ROOT / "scripts/m15c1_mock_provider.py"), "--port", str(self.ports["provider"])]); wait_http(f"http://127.0.0.1:{self.ports['provider']}/v1/models")
    def start_relay(self): self._spawn("relay", [PY, "-B", str(ROOT / "scripts/m15c1_relay.py"), "--port", str(self.ports["relay"]), "--upstream", f"http://127.0.0.1:{self.ports['provider']}", "--capture", str(self.capture)]); wait_http(f"http://127.0.0.1:{self.ports['relay']}/v1/models")
    def api_env(self):
        r = f"http://127.0.0.1:{self.ports['relay']}/v1"
        return {"EDUMAS_ARMS": "1", "EDUMAS_REQUIRE_BUDGET": "1", "EDUMAS_CANDIDATE_ID": self.revision, "EDUMAS_SOURCE_REVISION": self.revision, "EDUMAS_MEMORY": "1", "EDUMAS_MEMORY_INDEX": "0", "EDUMAS_AUTH_KEYS": str(self.work / "auth.json"), "EDUMAS_RETRIEVAL": "local_alias",
                "EDUMAS_STATE_BACKEND": "postgres", "EDUMAS_PG_SCHEMA": self.schema, "EDUMAS_QDRANT_PREFIX": self.prefix, "EDUMAS_QDRANT_TIMEOUT_S": str(self.qdrant_timeout_s), "EDUMAS_LLM_BASE_URL": r, "EDUMAS_LLM_MODEL": "scripted", "EDUMAS_EMBED_BASE_URL": r, "EDUMAS_EMBED_MODEL": self.embed_model, "EDUMAS_ENCODER_EXACT": "1" if self.encoder_exact else "0",
                "EDUMAS_ENCODER_INPUT_CAP": str(self.encoder_cap), "EDUMAS_LEDGER_PATH": str(self.work / "ledger.json"), "EDUMAS_BUDGET_LOG": str(self.work / "b.jsonl"), "EDUMAS_CAMPAIGN_LOCK_DIR": str(self.work / "locks"), "EDUMAS_DEADLINE_S": "120", "EDUMAS_MAX_CONCURRENT_GEN": "2"}
    def start_api(self):
        self._spawn("api", [PY, "-B", "-m", "uvicorn", "edumas.api:app", "--app-dir", "src", "--host", "127.0.0.1", "--port", str(self.ports["api"]), "--timeout-graceful-shutdown", "30"], env=self.api_env()); wait_http(f"http://127.0.0.1:{self.ports['api']}/ready", 90)
    def stop_api(self, kill=False):
        p = self.procs.get("api")
        if p and p.poll() is None:
            p.send_signal(signal.SIGKILL if kill else signal.SIGTERM)
            try: p.wait(timeout=45)
            except subprocess.TimeoutExpired: p.kill(); p.wait()
        return p.returncode if p else None
    def restart_api(self, kill=False): rc = self.stop_api(kill); self.start_api(); return rc
    def prewarm_raw_collection(self, dim=32):
        """Operator preflight: create the ISOLATED raw-memory collection (prefix) with the schema RawIndex.ensure would build, so the first A2 offer is not stalled by the shared Qdrant's slow payload-index builds."""
        from qdrant_client import QdrantClient
        from qdrant_client.models import Distance, PayloadSchemaType, VectorParams
        from edumas.config import Config
        q = QdrantClient(url=Config.load().qdrant_url, timeout=self.qdrant_timeout_s); col = self.prefix + "edumas3_raw_v1"
        if col not in {c.name for c in q.get_collections().collections}:
            q.create_collection(col, vectors_config=VectorParams(size=dim, distance=Distance.COSINE))
            for f in ("learner_id", "role"): q.create_payload_index(col, f, PayloadSchemaType.KEYWORD)
            q.create_payload_index(col, "ts", PayloadSchemaType.FLOAT)
    def start(self): self.start_provider(); self.start_relay(); self.prewarm_raw_collection(); self.start_api(); self.write_identity(); return self
    @property
    def api(self): return f"http://127.0.0.1:{self.ports['api']}"
    @property
    def provider(self): return f"http://127.0.0.1:{self.ports['provider']}"
    def ctl(self, **kw): return httpx.post(self.provider + "/_ctl", json=kw, timeout=5).json()
    def provider_stats(self): return httpx.get(self.provider + "/_stats", timeout=5).json()

    # ---- operator-side environment (Governor / Runner share the API's database)
    def operator_env(self):
        e = self.api_env(); os.environ.update({k: e[k] for k in ("EDUMAS_STATE_BACKEND", "EDUMAS_PG_SCHEMA", "EDUMAS_CANDIDATE_ID", "EDUMAS_SOURCE_REVISION", "EDUMAS_ENCODER_INPUT_CAP", "EDUMAS_ENCODER_EXACT")}); return e
    def write_identity(self):
        from edumas.config import Config
        c = Config.load(); (self.work / "identity.json").write_text(json.dumps({"candidate_revision": self.revision, "state_backend": "postgres", "pg_schema": self.schema, "qdrant_collection_prefix": self.prefix, "qdrant_url": c.qdrant_url, "ports": self.ports,
                                                                               "encoder_input_cap": self.encoder_cap, "provider": "scripted (m15c1_mock_provider.py)", "relay": "m15c1_relay.py (independent capture)", "capture_file": str(self.capture)}, indent=1, sort_keys=True))

    def cleanup(self):
        for n in ("api", "relay", "provider"):
            p = self.procs.get(n)
            if p and p.poll() is None: p.terminate()
        for p in self.procs.values():
            try: p.wait(timeout=20)
            except Exception: p.kill()
        try:
            import psycopg
            from edumas.config import Config
            c = psycopg.connect(Config.load().postgres_dsn, autocommit=True); c.execute(f'DROP SCHEMA IF EXISTS "{self.schema}" CASCADE'); c.close()
        except Exception: pass
        try:
            from qdrant_client import QdrantClient
            from edumas.config import Config
            q = QdrantClient(url=Config.load().qdrant_url, timeout=60)
            for col in q.get_collections().collections:
                if col.name.startswith(self.prefix): q.delete_collection(col.name)
        except Exception: pass
