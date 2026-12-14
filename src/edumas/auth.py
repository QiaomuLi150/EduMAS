"""M8.1 authorization: learner identity is bound to an authenticated application principal (API key -> principal -> allowed learners).
Fail closed: with memory enabled, no valid principal means no access. Keys are stored only as SHA-256 hashes in the key file (EDUMAS_AUTH_KEYS)."""
from __future__ import annotations
import hashlib, hmac, json, os, secrets
from dataclasses import dataclass, field


class AuthError(Exception):
    pass


@dataclass(frozen=True)
class Principal:
    principal_id: str
    learners: frozenset = field(default_factory=frozenset)
    admin: bool = False

    def may(self, learner_id: str) -> bool:
        return bool(learner_id) and (learner_id in self.learners or self.admin)


class AuthRegistry:
    def __init__(self, entries: list[dict] | None = None):
        self.by_hash = {e["sha256"]: Principal(e["principal"], frozenset(e.get("learners", [])), bool(e.get("admin", False))) for e in (entries or [])}

    @classmethod
    def from_env(cls) -> "AuthRegistry":
        p = os.environ.get("EDUMAS_AUTH_KEYS")
        return cls(json.loads(open(p).read())["keys"] if p and os.path.exists(p) else [])

    @staticmethod
    def hash_key(key: str) -> str:
        return hashlib.sha256(key.encode()).hexdigest()

    def authenticate(self, authorization: str | None) -> Principal | None:
        if not authorization or not authorization.lower().startswith("bearer "):
            return None
        h = self.hash_key(authorization[7:].strip())
        for known, pr in self.by_hash.items():   # constant-time comparison against every stored hash
            if hmac.compare_digest(known, h):
                return pr
        return None


_SECRET = os.environ.get("EDUMAS_MEM_SECRET", "").encode() or secrets.token_bytes(32)


def mem_proof(session_id: str, learner_id: str, run_id: str, blocks: dict, concept_state: dict | None = None, used: list | None = None) -> str:
    """Proof that memory text entering an agent context was produced by an authorized retrieval for exactly this run (executor boundary)."""
    body = json.dumps({"s": session_id, "l": learner_id, "r": run_id, "b": blocks, "c": concept_state or {}, "u": used or []}, sort_keys=True)
    return hmac.new(_SECRET, body.encode(), hashlib.sha256).hexdigest()


def verify_mem_proof(req: dict, session_id: str, run_id: str) -> bool:
    p, learner = req.get("_mem_proof"), req.get("_mem_learner")
    return bool(p and learner) and hmac.compare_digest(p, mem_proof(session_id, learner, run_id, req.get("_mem") or {}, req.get("_mem_c"), req.get("_mem_used")))
