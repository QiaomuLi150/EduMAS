"""Typed actions, artifacts, requests. Strict (extra=forbid)."""
from __future__ import annotations
import hashlib, json, time, uuid
from typing import Annotated, Any, Literal, Optional, Union
from pydantic import BaseModel, ConfigDict, Field


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ---- agent actions (discriminated) ----
class ToolCall(Strict):
    action: Literal["tool_call"]
    tool: str
    arguments: dict[str, Any] = Field(default_factory=dict)

class Complete(Strict):
    action: Literal["complete"]
    artifact: dict[str, Any]

class Clarify(Strict):
    action: Literal["clarify"]
    reason: str

class Abstain(Strict):
    action: Literal["abstain"]
    reason: str

Action = Annotated[Union[ToolCall, Complete, Clarify, Abstain], Field(discriminator="action")]

# ---- artifact payload schemas ----
class Solution(Strict):
    final_answer: str
    numeric_value: Optional[float] = None
    units: Optional[str] = None
    steps: list[str] = Field(default_factory=list, max_length=12)
    checkable_expression: Optional[str] = None  # expression the agent computed with calc tool
    assumptions: list[str] = Field(default_factory=list, max_length=6)

class Diagnosis(Strict):
    misconception: Optional[str] = None
    evidence: list[str] = Field(default_factory=list, max_length=6)
    predicted_error: Optional[str] = None
    uncertainty: Literal["low", "medium", "high"] = "medium"
    needs_clarification: bool = False

class Intervention(Strict):
    mode: Literal["hint", "explanation", "solution"]
    text: str
    concept_refs: list[str] = Field(default_factory=list, max_length=6)
    follow_up: Optional[str] = None

class Verification(Strict):
    status: Literal["pass", "fail", "uncertain"]
    issue_codes: list[Literal["wrong_answer", "answer_leak", "constraint_violation", "unsupported_claim",
                              "inconsistent_with_solution", "other"]] = Field(default_factory=list)
    implicated_roles: list[Literal["diagnostic", "solver", "teaching"]] = Field(default_factory=list)
    independent_answer: Optional[str] = None
    notes: str = ""

PAYLOADS = {"Solution": Solution, "Diagnosis": Diagnosis, "Intervention": Intervention, "Verification": Verification}


# ---- request / response ----
class TurnRequest(Strict):
    text: str
    student_attempt: Optional[str] = None
    intent: Optional[Literal["solve", "hint", "diagnose", "check", "explain", "ingest"]] = None
    constraint: Optional[Literal["hint_only", "none"]] = "none"
    idempotency_key: Optional[str] = None
    edu: Optional[dict] = None                # M22: structured educational payload (attempt on a curriculum item); read only by arms with a pedagogy control
    history: Optional[list[dict]] = None      # M21: experimental accounted history ingestion (intent="ingest" only; EDUMAS_EXPERIMENTAL_INGEST=1)

class TurnResponse(Strict):
    status: Literal["completed", "clarification_required", "abstained", "failed"]
    answer: str = ""
    route: str = ""
    run_id: str = ""
    verification_scope: str = ""
    detail: str = ""
    source_revision: str = ""
    config_id: str = ""
    budget_id: str = ""
    usage: Optional[dict] = None          # authoritative per-turn usage from canonical attempt records
    trace_ref: str = ""


def canon(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)

def sha(obj: Any) -> str:
    s = obj if isinstance(obj, str) else canon(obj)
    return hashlib.sha256(s.encode()).hexdigest()

def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


class Artifact(BaseModel):
    artifact_id: str
    run_id: str
    task_id: str
    agent_role: str
    artifact_type: str
    schema_version: str = "1"
    attempt_id: str
    input_artifact_ids: list[str] = Field(default_factory=list)
    input_hashes: list[str] = Field(default_factory=list)
    context_hash: str = ""
    session_version: int = 0
    model_id: str = ""
    prompt_version: str = "p1"
    tool_version: str = "t1"
    graph_version: str = ""
    content_hash: str = ""
    payload: dict[str, Any] = Field(default_factory=dict)
    validation_status: Literal["schema_valid", "checks_passed", "unverified", "rejected", "superseded"] = "schema_valid"
    checks: list[str] = Field(default_factory=list)
    created_at: float = Field(default_factory=time.time)
