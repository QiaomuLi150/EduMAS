"""Config: reads env / .env (names mapped from legacy). Never logs secrets."""
from __future__ import annotations
import os
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def load_dotenv(path: Path | None = None) -> None:
    p = path or ROOT / ".env"
    if not p.exists():
        return
    for line in p.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"'))


def _g(*names: str, default: str = "") -> str:
    for n in names:
        if os.environ.get(n):
            return os.environ[n]
    return default


@dataclass
class Limits:
    max_concurrent_gen: int = 2
    max_attempts_total: int = 500
    max_tokens_total: int = 300_000
    max_calls_per_request: int = 8
    request_deadline_s: float = 120.0
    max_queue: int = 16
    call_max_tokens: int = 768
    solver_max_tokens: int = 1536
    context_cap: int = 8192
    workers: int = 8              # M13-A: concurrently RUNNING turns per process (EDUMAS_WORKERS); max_queue = WAITING turns


@dataclass
class Config:
    llm_base_url: str = ""
    llm_model: str = ""
    llm_api_key: str = ""
    embed_base_url: str = ""
    embed_model: str = ""
    qdrant_url: str = ""
    postgres_dsn: str = ""
    backend: str = "sqlite"
    sqlite_path: str = str(ROOT / "data" / "edumas.sqlite")
    limits: Limits = field(default_factory=Limits)

    @classmethod
    def load(cls) -> "Config":
        load_dotenv()
        c = cls(
            llm_base_url=_g("EDUMAS_LLM_BASE_URL", "LLM_LARGE_BASE_URL"),
            llm_model=_g("EDUMAS_LLM_MODEL", "LLM_LARGE_MODEL"),
            llm_api_key=_g("EDUMAS_LLM_API_KEY"),
            embed_base_url=_g("EDUMAS_EMBED_BASE_URL", "EMBED_BASE_URL"),
            embed_model=_g("EDUMAS_EMBED_MODEL", "EMBED_MODEL"),
            qdrant_url=_g("EDUMAS_QDRANT_URL", "QDRANT_URL"),
            postgres_dsn=_g("EDUMAS_POSTGRES_DSN", "EDUMAS_DATABASE_URL"),
            backend=_g("EDUMAS_STATE_BACKEND", default="sqlite"),
            sqlite_path=_g("EDUMAS_SQLITE_PATH", default=str(ROOT / "data" / "edumas.sqlite")),
        )
        for env, attr, typ in (("EDUMAS_MAX_CONCURRENT_GEN", "max_concurrent_gen", int), ("EDUMAS_MAX_QUEUE", "max_queue", int), ("EDUMAS_WORKERS", "workers", int),
                               ("EDUMAS_MAX_CALLS_PER_REQUEST", "max_calls_per_request", int), ("EDUMAS_DEADLINE_S", "request_deadline_s", float)):
            if os.environ.get(env): setattr(c.limits, attr, typ(os.environ[env]))      # M13-A: serving limits are configuration, not code
        return c

    def sanitized(self) -> dict:
        return {"llm": f"{self.llm_base_url} {self.llm_model}", "embed": f"{self.embed_base_url} {self.embed_model}",
                "qdrant": self.qdrant_url, "backend": self.backend, "postgres_configured": bool(self.postgres_dsn)}
