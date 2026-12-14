"""M7 skill registry: versioned, typed, progressively loaded skills. Deterministic skills execute without an LLM when (and only when)
their applicability rule matches; otherwise the caller falls back to the specialist agent and the fallback reason is recorded.
LLM / hybrid skills are thin registered wrappers around the existing specialist agents (identical prompts => no behaviour drift)."""
from __future__ import annotations
import hashlib, json, re, time
from dataclasses import dataclass, field
from typing import Callable, Optional
from pydantic import BaseModel, ConfigDict, Field
from .tools import run_tool

SKILLS_VERSION = "s1"


class Budget(BaseModel):
    model_config = ConfigDict(extra="forbid")
    max_llm_calls: int = 0
    max_tool_calls: int = 0
    timeout_s: float = 10.0


class SkillSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    version: str
    description: str                     # compact (<= ~25 words): the only text always loaded
    role: str                            # node role this skill can serve
    mode: str                            # deterministic | llm | hybrid
    applicability: str                   # human-readable rule (the executable rule is `applies`)
    input_schema: str
    output_schema: str
    required_tools: list[str] = Field(default_factory=list)
    tool_permissions: list[str] = Field(default_factory=list)
    budget: Budget = Field(default_factory=Budget)
    validation: list[str] = Field(default_factory=list)
    fallback: str = "specialist_agent"
    provenance: list[str] = Field(default_factory=list)
    instructions: str = ""               # detailed text: loaded only after selection


@dataclass
class SkillResult:
    ok: bool
    payload: Optional[dict] = None
    tool_log: list = field(default_factory=list)
    reason: str = ""                     # fallback reason when not ok
    steps_meta: dict = field(default_factory=dict)


def _receipt(tool, args, r):
    return hashlib.sha256(json.dumps([tool, args, r], sort_keys=True, default=str).encode()).hexdigest()[:16]


def _call(role: str, tool: str, args: dict, log: list) -> dict:
    r = run_tool(role, tool, args)
    log.append({"tool": tool, "arguments": args, **r, "receipt_id": _receipt(tool, args, r), "via_skill": True})
    return r


# ---------------------------------------------------------------- symbolic_equation_solve
_LEAD = re.compile(r"(?is)^\s*(?:please\s+)?(?:solve(?:\s+for\s+([a-z]))?|find\s+(?:the\s+value\s+of\s+)?([a-z])\s+(?:in|if|when)|determine\s+([a-z])\s+(?:in|if|when))\s*[:,]?\s*(.+?)\s*[.?!]?\s*$")
_EQ_CHARS = re.compile(r"^[0-9a-z+\-*/^().\s=]+$")


def _implicit_mul(s: str) -> str:
    s = re.sub(r"(\d)\s*([a-z(])", r"\1*\2", s)
    s = re.sub(r"([a-z)])\s*(\()", r"\1*\2", s)
    s = re.sub(r"(\))\s*([0-9a-z])", r"\1*\2", s)
    s = re.sub(r"\b([a-z])\s+([a-z])\b", r"\1*\2", s)
    return s


def _parse_equation(text: str):
    m = _LEAD.match(text or "")
    if not m:
        return None, "no solve-equation lead-in"
    body = m.group(4).strip().lower()
    body = re.sub(r"\s+for\s+[a-z]$", "", body)
    var = m.group(1) or m.group(2) or m.group(3)
    if body.count("=") != 1 or not _EQ_CHARS.match(body):
        return None, "not a single plain equation"
    letters = set(re.findall(r"[a-z]", body))
    if len(letters) != 1:
        return None, "needs exactly one variable"
    v = next(iter(letters))
    if var and var != v:
        return None, "requested variable not in equation"
    return (re.sub(r"\s+", "", _implicit_mul(body)), v), ""


def applies_equation(req: dict):
    if req.get("student_attempt") or req.get("constraint") == "hint_only":
        return None, "tutoring request (needs diagnosis/hint), not a plain solve"
    return _parse_equation(req.get("text", ""))


def run_equation(req: dict) -> SkillResult:
    parsed, why = applies_equation(req)
    if not parsed:
        return SkillResult(False, reason=why)
    eq, v = parsed
    log: list = []
    r = _call("solver", "solve", {"equation": eq, "variable": v}, log)
    if not r["ok"]:
        return SkillResult(False, tool_log=log, reason="solve tool failed: " + str(r.get("error"))[:80])
    nums = r["result"].get("numeric", [])
    if len(r["result"].get("solutions", [])) != 1 or len(nums) != 1:
        return SkillResult(False, tool_log=log, reason="zero or multiple (or non-real) solutions: needs reasoning")
    val = nums[0]
    lhs, rhs = eq.split("=", 1)
    chk = _call("solver", "calc", {"expression": f"({lhs})-({rhs})", "variables": {v: val}}, log)   # substitution check
    if not chk["ok"] or abs(chk["result"]["value"]) > 1e-6 * max(1.0, abs(val)):
        return SkillResult(False, tool_log=log, reason="substitution check failed")
    shown = f"{val:.6g}"
    payload = {"final_answer": f"{v} = {shown}", "numeric_value": float(val), "units": None, "checkable_expression": None, "assumptions": [],
               "steps": [f"Equation: {eq}", f"solve({v}) -> {r['result']['solutions'][0]}", f"Check: substituting {v} = {shown} makes both sides equal"]}
    return SkillResult(True, payload, log)


# ---------------------------------------------------------------- unit_conversion
_CONV = re.compile(r"(?is)^\s*(?:please\s+)?convert\s+(-?\d+(?:\.\d+)?(?:e[-+]?\d+)?)\s*([A-Za-z°µ][A-Za-z0-9°µ/*^ ]{0,30}?)\s+(?:to|into)\s+([A-Za-z°µ][A-Za-z0-9°µ/*^ ]{0,30}?)\s*[.?!]?\s*$")


def run_conversion(req: dict) -> SkillResult:
    if req.get("student_attempt") or req.get("constraint") == "hint_only":
        return SkillResult(False, reason="tutoring request, not a plain conversion")
    m = _CONV.match(req.get("text", ""))
    if not m:
        return SkillResult(False, reason="no 'convert <value> <unit> to <unit>' pattern")
    val, fu, tu = float(m.group(1)), m.group(2).strip(), m.group(3).strip()
    log: list = []
    r = _call("solver", "convert", {"value": val, "from_unit": fu, "to_unit": tu}, log)
    if not r["ok"]:
        return SkillResult(False, tool_log=log, reason="units not compatible or not parseable: " + str(r.get("error"))[:80])
    back = _call("solver", "convert", {"value": r["result"]["value"], "from_unit": tu, "to_unit": fu}, log)   # round-trip consistency
    if not back["ok"] or abs(back["result"]["value"] - val) > 1e-6 * max(1.0, abs(val)):
        return SkillResult(False, tool_log=log, reason="round-trip check failed")
    out = r["result"]["value"]
    payload = {"final_answer": f"{out:.6g} {tu}", "numeric_value": float(out), "units": tu, "checkable_expression": None, "assumptions": [],
               "steps": [f"{val:g} {fu} -> {tu} via unit registry (dimensionally consistent)", f"Round trip back to {fu}: {back['result']['value']:.6g}"]}
    return SkillResult(True, payload, log)


# ---------------------------------------------------------------- registry
def _specs() -> list[SkillSpec]:
    return [
        SkillSpec(id="symbolic_equation_solve", version="1.0", role="solver", mode="deterministic",
                  description="Solve a single plain algebraic equation in one variable exactly (sympy) with a substitution check.",
                  applicability="text is 'Solve/Find x in/Determine x if <one equation, one variable, plain + - * / ^ ()>'; no student attempt; no hint-only constraint; exactly one real solution.",
                  input_schema="TurnRequest.text", output_schema="Solution", required_tools=["solve", "calc"], tool_permissions=["solver:solve", "solver:calc"],
                  budget=Budget(max_llm_calls=0, max_tool_calls=2, timeout_s=15), validation=["substitution residual ~ 0", "numeric_value == solve numeric (check_solution)"],
                  provenance=["tool receipts (solve, calc) in artifact tool_log"], instructions="Parse equation, implicit multiplication made explicit, run solve, substitute back via calc."),
        SkillSpec(id="unit_conversion", version="1.0", role="solver", mode="deterministic",
                  description="Convert a quantity between compatible units with dimensional checking (pint) and a round-trip check.",
                  applicability="text is 'Convert <number> <unit> to <unit>'; no student attempt; units parse and share a dimension.",
                  input_schema="TurnRequest.text", output_schema="Solution", required_tools=["convert"], tool_permissions=["solver:convert"],
                  budget=Budget(max_llm_calls=0, max_tool_calls=2, timeout_s=15), validation=["round trip equals input", "numeric_value == convert value"],
                  provenance=["tool receipts (convert x2)"], instructions="Run convert; verify the inverse conversion returns the input."),
        SkillSpec(id="concept_graph_navigation", version="1.0", role="curriculum", mode="deterministic",
                  description="Look up concepts and prerequisite chains in the versioned concept graph (alias or Qdrant-assisted).",
                  applicability="always for the curriculum node", input_schema="Diagnosis|text", output_schema="CurriculumEvidence",
                  required_tools=["concept_lookup"], tool_permissions=["curriculum:graph"], budget=Budget(timeout_s=10), validation=["graph_version recorded"],
                  provenance=["graph_version", "retrieval_mode"], instructions="Existing Graph.evidence; uncovered=True when nothing matches."),
        SkillSpec(id="misconception_diagnosis", version="1.0", role="diagnostic", mode="llm",
                  description="Infer the specific misconception behind a student attempt, quoting evidence.",
                  applicability="student attempt present", input_schema="TurnRequest", output_schema="Diagnosis", required_tools=["calc"], tool_permissions=["diagnostic:calc"],
                  budget=Budget(max_llm_calls=3, max_tool_calls=2, timeout_s=60), validation=["Diagnosis schema", "evidence quotes"], provenance=["agent attempt ids"],
                  instructions="Specialist diagnostic agent prompt p3."),
        SkillSpec(id="constraint_hint", version="1.0", role="teaching", mode="hybrid",
                  description="Write the student-facing hint under hard constraints (hint-only, answer withholding); deterministic leak check validates it.",
                  applicability="TUTOR template", input_schema="Solution+Diagnosis+Curriculum", output_schema="Intervention", required_tools=[], tool_permissions=[],
                  budget=Budget(max_llm_calls=2, timeout_s=60), validation=["check_intervention leak/constraint rules"], provenance=["concept_refs", "artifact lineage"],
                  instructions="Specialist teaching agent prompt p3 + validators.check_intervention."),
        SkillSpec(id="solution_verification", version="1.0", role="verifier", mode="hybrid",
                  description="Independent verification of the candidate response; deterministic evidence decides whether a disagreement is attributable.",
                  applicability="verifier node (evidence-gated)", input_schema="Intervention|Solution", output_schema="Verification", required_tools=["calc", "solve", "check_equal", "convert"],
                  tool_permissions=["verifier:calc,solve,check_equal,convert"], budget=Budget(max_llm_calls=3, max_tool_calls=1, timeout_s=60),
                  validation=["check_verification", "unsupported-disagreement => UNRESOLVED"], provenance=["receipts", "verdicts"], instructions="Specialist verifier agent prompt p3; no recovery feedback."),
        SkillSpec(id="solver_general", version="1.0", role="solver", mode="llm",
                  description="General domain solving with calc/solve/convert tools when no deterministic skill applies.",
                  applicability="fallback for the solver role", input_schema="TurnRequest.text", output_schema="Solution", required_tools=["calc", "solve", "check_equal", "convert"],
                  tool_permissions=["solver:*"], budget=Budget(max_llm_calls=5, max_tool_calls=2, timeout_s=60), validation=["check_solution"], provenance=["tool receipts"],
                  instructions="Specialist solver agent prompt p3."),
    ]


class Registry:
    def __init__(self):
        self.specs = {s.id: s for s in _specs()}
        self.det = {"symbolic_equation_solve": run_equation, "unit_conversion": run_conversion}

    def catalog(self) -> str:
        """Compact always-loaded view (progressive loading stage 1)."""
        return "\n".join(f"- {s.id}@{s.version} [{s.mode}] {s.description}" for s in self.specs.values())

    def load(self, sid: str) -> SkillSpec:
        """Stage 2: full definition, only after selection."""
        return self.specs[sid]

    def candidates(self, role: str) -> list[SkillSpec]:
        return [s for s in self.specs.values() if s.role == role]

    def spec_for(self, role: str) -> SkillSpec | None:
        c = [s for s in self.specs.values() if s.role == role and s.mode != "deterministic"]
        return c[0] if c else None

    def try_deterministic(self, role: str, req: dict) -> tuple[Optional[SkillSpec], Optional[SkillResult], list[dict]]:
        """Returns (spec_used, result, tried[{skill, reason}]). Result None => no deterministic skill applied; caller uses the agent."""
        tried = []
        for s in self.candidates(role):
            fn = self.det.get(s.id)
            if not fn:
                continue
            t0 = time.time(); r = fn(req)
            tried.append({"skill": s.id, "version": s.version, "applied": r.ok, "reason": r.reason, "latency_s": round(time.time() - t0, 4), "tool_calls": len(r.tool_log)})
            if r.ok:
                return s, r, tried
        return None, None, tried


def prompt_token_counterfactual(registry: Registry, count_tokens: Callable[[str], int]) -> dict:
    """Prompt cost of: (a) naive = every skill definition + all tool docs in every agent prompt; (b) catalog only (stage 1); (c) catalog + one loaded skill."""
    from .tools import TOOL_DOC
    full = "\n".join(s.model_dump_json() for s in registry.specs.values()) + "\n" + "\n".join(TOOL_DOC.values())
    cat = registry.catalog()
    one = {sid: count_tokens(json.dumps(registry.load(sid).model_dump())) for sid in registry.specs}
    return {"naive_all_definitions_tokens": count_tokens(full), "catalog_tokens": count_tokens(cat), "loaded_definition_tokens": one}
