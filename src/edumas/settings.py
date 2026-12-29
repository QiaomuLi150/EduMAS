"""Single registry of every EDUMAS_* environment variable (M24 architecture consolidation, additive: call sites are unchanged).
Each entry: name -> (category, first-use module). Categories: infrastructure, serving, memory_and_pedagogy, experimental_flag (OFF by default; never part of the release path), harness (evaluation/operator only),
authorization_gate (a live-run approval switch: never set in production), secret_or_access (never logged). `audit_environment()` reports unknown EDUMAS_* variables (typos), experimental flags and authorization gates that are set.
tests/test_settings_registry.py fails when a new EDUMAS_* name appears in src/, demo/ or scripts/ without being registered here."""
from __future__ import annotations
import os

REGISTRY: dict[str, tuple[str, str]] = {
    "EDUMAS_A2QUAL_APPROVED": ("authorization_gate", "scripts/m15c_a2_qualification.py"),
    "EDUMAS_HYBRID_EXTRACT": ("memory_and_pedagogy", "src/edumas/edu/live_extract.py"),
    "EDUMAS_HYBRID_TIMEOUT_S": ("serving", "src/edumas/edu/live_extract.py"),
    "EDUMAS_CONTROLLER_PLAN": ("memory_and_pedagogy", "src/edumas/edu/context.py"),
    "EDUMAS_HYBRID_PROFILE": ("memory_and_pedagogy", "src/edumas/edu/profile_extract.py"),
    "EDUMAS_API_URL": ("serving", "demo/tutor/streamlit_app.py"),
    "EDUMAS_M25_QDRANT_URL": ("harness", "scripts/m25/native_faults.py"),
    "EDUMAS_TEST_PG_DSN": ("harness", "scripts/m25/native_faults.py"),
    "EDUMAS_ADMIN_ENDPOINTS": ("secret_or_access", "src/edumas/api.py"),
    "EDUMAS_ARMS": ("harness", "src/edumas/evalfast.py"),
    "EDUMAS_AUDIT_PAYLOADS": ("serving", "src/edumas/inference.py"),
    "EDUMAS_ACADEMIC": ("memory_and_pedagogy", "src/edumas/edu/academic.py"),
    "EDUMAS_ASSURANCE": ("memory_and_pedagogy", "src/edumas/edu/assure.py"),
    "EDUMAS_AUTH_KEYS": ("secret_or_access", "src/edumas/auth.py"),
    "EDUMAS_BUDGET_LOG": ("harness", "src/edumas/service.py"),
    "EDUMAS_CAMPAIGN_LOCK_DIR": ("harness", "src/edumas/admission.py"),
    "EDUMAS_CANDIDATE_ID": ("harness", "src/edumas/api.py"),
    "EDUMAS_COURSES_REGISTRY": ("memory_and_pedagogy", "src/edumas/edu/curriculum.py"),
    "EDUMAS_CUE_GUARD": ("experimental_flag", "src/edumas/edu/cue.py"),
    "EDUMAS_CUE_V2": ("experimental_flag", "src/edumas/memory/select.py"),
    "EDUMAS_DATABASE_URL": ("secret_or_access", "src/edumas/config.py"),
    "EDUMAS_DATASET_SHA256": ("harness", "src/edumas/receipts.py"),
    "EDUMAS_DEADLINE_S": ("harness", "src/edumas/config.py"),
    "EDUMAS_DRAIN_S": ("serving", "src/edumas/api.py"),
    "EDUMAS_DURABLE": ("serving", "src/edumas/api.py"),
    "EDUMAS_DURABLE_DEADLINE_S": ("serving", "src/edumas/runtime.py"),
    "EDUMAS_DURABLE_LEASE_S": ("serving", "src/edumas/runtime.py"),
    "EDUMAS_DURABLE_POLL_S": ("serving", "src/edumas/api.py"),
    "EDUMAS_DURABLE_TICKET_TTL_S": ("serving", "src/edumas/runtime.py"),
    "EDUMAS_DURABLE_WORKER": ("serving", "src/edumas/api.py"),
    "EDUMAS_EDU_SPLIT": ("memory_and_pedagogy", "src/edumas/edu/curriculum.py"),
    "EDUMAS_EMBED_BASE_URL": ("infrastructure", "src/edumas/config.py"),
    "EDUMAS_EMBED_COUNTER": ("harness", "src/edumas/inference.py"),
    "EDUMAS_EMBED_MODEL": ("infrastructure", "src/edumas/config.py"),
    "EDUMAS_ENCODER_EXACT": ("infrastructure", "src/edumas/inference.py"),
    "EDUMAS_ENCODER_INPUT_CAP": ("infrastructure", "src/edumas/evalfast.py"),
    "EDUMAS_ENCODER_TOKENIZER": ("infrastructure", "src/edumas/encoder_tokens.py"),
    "EDUMAS_EXPERIMENTAL_INGEST": ("experimental_flag", "src/edumas/service.py"),
    "EDUMAS_EXPORTER_ID": ("harness", "src/edumas/receipts.py"),
    "EDUMAS_INPUT_BOUND": ("harness", "src/edumas/inference.py"),
    "EDUMAS_LEDGER_PATH": ("harness", "src/edumas/service.py"),
    "EDUMAS_LIFECYCLE": ("serving", "src/edumas/api.py"),
    "EDUMAS_LLM_API_KEY": ("secret_or_access", "src/edumas/config.py"),
    "EDUMAS_LLM_BASE_URL": ("infrastructure", "src/edumas/config.py"),
    "EDUMAS_LLM_MODEL": ("infrastructure", "src/edumas/config.py"),
    "EDUMAS_M15DE_APPROVED": ("authorization_gate", "scripts/m15de_ops.py"),
    "EDUMAS_M4": ("experimental_flag", "src/edumas/evalworkloads.py"),
    "EDUMAS_M41": ("experimental_flag", "src/edumas/memory/arms.py"),
    "EDUMAS_M410": ("experimental_flag", "src/edumas/executor.py"),
    "EDUMAS_M411": ("experimental_flag", "src/edumas/executor.py"),
    "EDUMAS_M412": ("experimental_flag", "src/edumas/validators.py"),
    "EDUMAS_M413": ("experimental_flag", "src/edumas/validators.py"),
    "EDUMAS_M414": ("experimental_flag", "src/edumas/validators.py"),
    "EDUMAS_M415": ("experimental_flag", "src/edumas/memory/arms.py"),
    "EDUMAS_M416": ("experimental_flag", "src/edumas/context.py"),
    "EDUMAS_M417": ("experimental_flag", "src/edumas/memory/episodic.py"),
    "EDUMAS_M41_ABLATE": ("experimental_flag", "src/edumas/memory/temporal41.py"),
    "EDUMAS_M41_REDACT": ("experimental_flag", "src/edumas/memory/temporal41.py"),
    "EDUMAS_M42": ("experimental_flag", "src/edumas/evalpilot42.py"),
    "EDUMAS_M420": ("experimental_flag", "src/edumas/validators.py"),
    "EDUMAS_M421": ("experimental_flag", "src/edumas/baselines.py"),
    "EDUMAS_M42QUAL_APPROVED": ("authorization_gate", "scripts/m42_qualification.py"),
    "EDUMAS_M43": ("experimental_flag", "src/edumas/memory/arms.py"),
    "EDUMAS_M43QUAL_APPROVED": ("authorization_gate", "scripts/m43_qualification.py"),
    "EDUMAS_MAX_ATTEMPTS": ("harness", "src/edumas/service.py"),
    "EDUMAS_MAX_CALLS_PER_REQUEST": ("serving", "src/edumas/config.py"),
    "EDUMAS_MAX_CONCURRENT_GEN": ("serving", "src/edumas/config.py"),
    "EDUMAS_MAX_EMBED": ("harness", "src/edumas/inference.py"),
    "EDUMAS_MAX_QUEUE": ("serving", "src/edumas/config.py"),
    "EDUMAS_MAX_TOKENS": ("harness", "src/edumas/service.py"),
    "EDUMAS_MEMORY": ("memory_and_pedagogy", "src/edumas/evalfast.py"),
    "EDUMAS_MEMORY_BUDGET_TOKENS": ("memory_and_pedagogy", "src/edumas/receipts.py"),
    "EDUMAS_MEMORY_EXTRACT": ("memory_and_pedagogy", "src/edumas/receipts.py"),
    "EDUMAS_MEMORY_HEADER": ("memory_and_pedagogy", "src/edumas/memory/index.py"),
    "EDUMAS_MEMORY_INDEX": ("memory_and_pedagogy", "src/edumas/service.py"),
    "EDUMAS_MEMORY_MODE": ("memory_and_pedagogy", "src/edumas/service.py"),
    "EDUMAS_MEMQUAL_APPROVED": ("authorization_gate", "scripts/m15mem_qualification.py"),
    "EDUMAS_MEM_SECRET": ("secret_or_access", "src/edumas/auth.py"),
    "EDUMAS_NODE_TIMEOUT_S": ("harness", "src/edumas/service.py"),
    "EDUMAS_OPERATOR_TIME": ("harness", "src/edumas/api.py"),
    "EDUMAS_PG_SCHEMA": ("infrastructure", "src/edumas/storage.py"),
    "EDUMAS_POPULATION_GAUGES": ("serving", "src/edumas/api.py"),
    "EDUMAS_POSTGRES_DSN": ("secret_or_access", "src/edumas/config.py"),
    "EDUMAS_QDRANT_PREFIX": ("infrastructure", "src/edumas/memory/episodic.py"),
    "EDUMAS_QDRANT_TIMEOUT_S": ("infrastructure", "src/edumas/memory/episodic.py"),
    "EDUMAS_QDRANT_URL": ("infrastructure", "src/edumas/config.py"),
    "EDUMAS_QUESTION_FIRST": ("memory_and_pedagogy", "src/edumas/edu/context.py"),
    "EDUMAS_PEDAGOGY": ("memory_and_pedagogy", "src/edumas/edu/instruct.py"),
    "EDUMAS_RECEIPTS_STRICT": ("harness", "src/edumas/receipts.py"),
    "EDUMAS_RECORD_PROMPTS": ("harness", "src/edumas/inference.py"),
    "EDUMAS_REQUIRE_BUDGET": ("serving", "src/edumas/evalfast.py"),
    "EDUMAS_REQUIRE_EXACT_TOKENS": ("serving", "src/edumas/evalfast.py"),
    "EDUMAS_RETRIEVAL": ("memory_and_pedagogy", "src/edumas/evalfast.py"),
    "EDUMAS_RETRIEVE_PUSHDOWN": ("serving", "src/edumas/memory/index.py"),
    "EDUMAS_RUNNER_ID": ("harness", "src/edumas/receipts.py"),
    "EDUMAS_SCALE_INDEXES": ("serving", "src/edumas/scale_indexes.py"),
    "EDUMAS_SCHEDULING": ("harness", "src/edumas/api.py"),
    "EDUMAS_SKILLS": ("memory_and_pedagogy", "src/edumas/evalfast.py"),
    "EDUMAS_SKILL_ROUTING": ("memory_and_pedagogy", "src/edumas/evalfast.py"),
    "EDUMAS_SKILL_ROUTING_EXPERIMENTAL": ("experimental_flag", "src/edumas/receipts.py"),
    "EDUMAS_SOLVER_BRIEF2": ("experimental_flag", "src/edumas/agents.py"),
    "EDUMAS_SOURCE_REVISION": ("harness", "src/edumas/receipts.py"),
    "EDUMAS_SQLITE_PATH": ("infrastructure", "src/edumas/config.py"),
    "EDUMAS_STATE_BACKEND": ("infrastructure", "src/edumas/config.py"),
    "EDUMAS_TEMPORAL_V2": ("experimental_flag", "src/edumas/memory/temporal_state.py"),
    "EDUMAS_TEST_HOOKS": ("harness", "src/edumas/inference.py"),
    "EDUMAS_TOUR_CHROMIUM": ("harness", "scripts/ui/console_tour.py"),      # path to an installed Chromium for the console tour
    "EDUMAS_UTILITY_BUDGET": ("experimental_flag", "src/edumas/service.py"),
    "EDUMAS_WORKERS": ("serving", "src/edumas/config.py"),
    "EDUMAS_WORKLOAD_MIN_UNIT_CHARS": ("serving", "src/edumas/workload.py")
}

def audit_environment(env=None) -> dict:
    """Report only; never mutates. Values of secret_or_access variables are never returned."""
    env = os.environ if env is None else env; unknown, experimental, gates, harness = [], [], [], []
    for k in sorted(k for k in env if k.startswith("EDUMAS_")):
        c = REGISTRY.get(k, (None,))[0]
        if c is None: unknown.append(k)
        elif c == "experimental_flag": experimental.append(f"{k}={env[k]}")
        elif c == "authorization_gate": gates.append(k)
        elif c == "harness": harness.append(k)
    return {"unknown": unknown, "experimental_set": experimental, "authorization_gates_set": gates, "harness_set": harness, "ok": not unknown and not gates}

def by_category() -> dict:
    out: dict = {}
    for k, (c, _) in REGISTRY.items(): out.setdefault(c, []).append(k)
    return out

if __name__ == "__main__":
    import json; print(json.dumps({"counts": {c: len(v) for c, v in by_category().items()}, "audit": audit_environment()}, indent=1))
