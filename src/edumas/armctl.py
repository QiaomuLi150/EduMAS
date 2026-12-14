"""M15-B system baselines (A0-A4) and independently configurable ablation controls. ONE typed control surface over mechanisms that already exist in the sealed M14-F code; nothing here adds an agent,
router, model or store. Every default equals the sealed behaviour: with no arm and no control set the code path is byte-identical to M14-F (hooks return the sealed value when `current()` is None).

Arms (M15-A BASELINE_SPECIFICATION):  A0 single agent, no tools | A1 single agent + tools + same-agent draft-visible self-review | A2 = A1 + persistent raw (M2+) RAG memory |
A3 static multi-agent (fixed intent DAG, forced independent verifier, full-restart recovery, M3 memory, compiled context, personalization, no skills) | A4 = sealed S1 (full EduMAS).
Controls (each ablates exactly one mechanism; `resolve(arm, **override)` validates and returns an immutable, hashable configuration):
  orchestration static|adaptive   skills on|off (registry dispatch)       memory none|m1|m2plus|m3   semantic_index on|off   retrieval_pushdown on|off (process env)
  context compiled|fixed_role     personalization on|off (directives)     verification gated|forced   typed_aggregation on|off
  recovery selective|full_restart (in-process)   resume checkpoint|restart (durable epoch: D1 vs D0F)   indexing on|off (provisioning env)   scheduling bounded|legacy (process)   tools on|off   self_review on|off
"""
from __future__ import annotations
import contextlib, contextvars, hashlib, json
from dataclasses import dataclass, field, asdict, replace

# Common outer constraints (M15-A): identical for every arm; enforced by the adapter and verified in the receipts.
COMMON_LIMITS = {"max_generation_starts": 8, "max_generation_tokens": 12000, "context_window": 16384, "context_cap": 8192, "turn_deadline_s": 120.0, "offer_deadline_s": 150.0,
                 "max_output_tokens": 1536, "memory_budget_tokens": 600, "max_transient_retries": 1, "max_simultaneous_requests": 2}

CHOICES = {"orchestration": ("static", "adaptive"), "skills": (False, True), "memory": ("none", "m1", "m2plus", "m3", "m4", "m41", "m42", "m43", "ma"), "semantic_index": (False, True), "retrieval_pushdown": (False, True),
           "context": ("compiled", "fixed_role"), "personalization": (False, True), "verification": ("gated", "forced"), "typed_aggregation": (False, True), "recovery": ("selective", "full_restart"),
           "resume": ("checkpoint", "restart"), "indexing": (False, True), "scheduling": ("bounded", "legacy"), "tools": (False, True), "self_review": (False, True), "single": (False, True), "escalation": ("none", "selective", "selective_nr", "workload"),
           "clarify_repair": ("on", "off"), "framing": ("v1", "v2"), "pedagogy": ("none", "p0", "p1", "p2", "p0p", "p1p", "p3")}


@dataclass(frozen=True)
class Controls:
    arm: str = "A4"
    single: bool = False                 # single-agent path (A0-A2) instead of a workflow
    orchestration: str = "adaptive"
    skills: bool = True
    memory: str = "m3"
    semantic_index: bool = True
    retrieval_pushdown: bool = True
    context: str = "compiled"
    personalization: bool = True
    verification: str = "gated"
    typed_aggregation: bool = True
    recovery: str = "selective"
    resume: str = "checkpoint"
    indexing: bool = True
    scheduling: str = "bounded"
    tools: bool = True
    self_review: bool = False
    escalation: str = "none"             # M20 A5: single-agent-first; self-review and the independent verifier only on observable risk signals (single path only)
    clarify_repair: str = "on"           # M21.3 OC1: the M21 repair of a clarification that asks no question (single path only); "off" is an experiment control
    framing: str = "v1"                  # M21.3 OC1: wording of the memory headers and the memory-use requirement; v2 = the learner's own statements are not "untrusted"
    pedagogy: str = "none"               # M23 adds p0p (strong prompted tutor with the item pool and independence rules) | p1p (typed learner profile + controller) | p3 (p1p + decision-utility context). M22: none | p0 (strong personalised single-agent tutor + curriculum) | p1 (+ explicit learner state and deterministic pedagogical plan) | p2 (+ selective specialists); single path only

    def as_dict(self) -> dict:
        """asdict without the M20 field at its default: every pre-M20 arm keeps its recorded digest and control record byte for byte."""
        d = asdict(self)
        if d.get("escalation") == "none": d.pop("escalation")
        if d.get("clarify_repair") == "on": d.pop("clarify_repair")
        if d.get("framing") == "v1": d.pop("framing")
        if d.get("pedagogy") == "none": d.pop("pedagogy")
        return d

    def digest(self) -> str: return hashlib.sha256(json.dumps(self.as_dict(), sort_keys=True).encode()).hexdigest()[:16]

    # --- derived execution parameters (consumed by Service.turn) ---
    @property
    def base_mode(self) -> str:
        if self.single: return "B6" if self.escalation == "workload" else ("B5" if self.escalation in ("selective", "selective_nr") else ("B1" if self.self_review else "B0"))
        if self.orchestration == "static": return "E1" + ("+skills" if self.skills else "")
        return "S1" if self.skills else "E2"

    def mode_dict(self) -> dict:
        if self.single: return dict(kind="single", review=("workload" if self.escalation == "workload" else ("adaptive_nr" if self.escalation == "selective_nr" else ("adaptive" if self.escalation == "selective" else self.self_review))))
        return dict(kind="multi", fixed=self.orchestration == "static", ctx=self.context, policy="full" if self.recovery == "full_restart" else "selective", skill_first=bool(self.skills))

    @property
    def gated(self) -> bool: return self.verification == "gated"

    def process_env(self) -> dict:
        """Process-level mechanisms (provisioned, not per request): the caller exports these before the process / database is created."""
        return {"EDUMAS_SCALE_INDEXES": "1" if self.indexing else "0", "EDUMAS_RETRIEVE_PUSHDOWN": "1" if self.retrieval_pushdown else "0", "EDUMAS_SCHEDULING": self.scheduling}

    def record(self) -> dict:
        return {"arm": self.arm, "digest": self.digest(), "controls": self.as_dict(), "base_mode": self.base_mode, "limits": COMMON_LIMITS}


ARM_DEFS = {
    "A0": dict(single=True, tools=False, self_review=False, memory="none", skills=False, semantic_index=False, personalization=False, typed_aggregation=False, orchestration="static", verification="forced"),
    "A1": dict(single=True, tools=True, self_review=True, memory="none", skills=False, semantic_index=False, personalization=False, typed_aggregation=False, orchestration="static", verification="forced"),
    "A2": dict(single=True, tools=True, self_review=True, memory="m2plus", skills=False, semantic_index=True, personalization=False, typed_aggregation=False, orchestration="static", verification="forced"),
    "A5": dict(single=True, tools=True, self_review=True, escalation="selective", memory="none", skills=False, semantic_index=False, personalization=False, typed_aggregation=False, orchestration="static", verification="forced"),
    "A6": dict(single=True, tools=True, self_review=True, escalation="workload", memory="none", skills=False, semantic_index=False, personalization=False, typed_aggregation=False, orchestration="static", verification="forced"),
    "A3": dict(single=False, orchestration="static", skills=False, verification="forced", recovery="full_restart", memory="m3", context="compiled", personalization=True),
    "A4": dict(),
}
ARM_PURPOSE = {
    "A0": "One generalist, no tools, no review, no cross-session memory; shared normalization, final gate and publication.",
    "A1": "Same generalist with typed tools under the common ceiling and one same-agent draft-visible self-review (sealed B1).",
    "A2": "A1 plus user-scoped persistent raw RAG (M2+): temporal/ownership filtering, dedup, recency+semantic ranking, 600-token exact budget, raw event append; routed into the single-agent context.",
    "A3": "Static multi-agent: fixed intent->DAG (E1 template), every role incl. independent verifier forced, full-restart recovery, same tools, M3 memory, compiled context and personalization; no skills, no adaptive gates.",
    "A5": "M20 single-agent-first: one generalist draft; deterministic V1 checks; targeted self-review only on a risk signal; independent specialist verifier only on instability or an unverified judgement of the student.",
    "A6": "M21 workload-aware: deterministic characterisation; independent evidence units are analysed with unit-scoped contexts and aggregated centrally; everything else follows A5.",
    "A4": "Full EduMAS: sealed S1 (skill-first, adaptive fallback, gated verification, selective recovery, M3 memory, compiled context, directives, typed verification).",
}
CHANGED_MECHANISM = {"A0": "no tools, no review, no memory", "A1": "tools + self-review", "A2": "A1 + raw RAG memory", "A3": "static DAG, forced verification, full restart, no skills", "A4": "reference", "A5": "A1 with adaptive review + conditional independent verifier", "A6": "A5 + workload characterisation and unit-scoped decomposition"}


class ConfigError(ValueError): pass


def resolve(arm: str | None = "A4", **override) -> Controls:
    """Arm preset + independent overrides, validated. Unknown keys / illegal values / mechanically impossible combinations raise ConfigError (never silently substituted)."""
    if arm is not None and arm not in ARM_DEFS: raise ConfigError(f"unknown arm {arm!r}")
    kw = dict(ARM_DEFS[arm or "A4"]); kw.update(override); kw["arm"] = (arm or "A4") + ("+" + ",".join(f"{k}={v}" for k, v in sorted(override.items())) if override else "")
    for k, v in kw.items():
        if k == "arm": continue
        if k not in CHOICES: raise ConfigError(f"unknown control {k!r}")
        if v not in CHOICES[k]: raise ConfigError(f"illegal value {v!r} for {k}")
    c = Controls(**kw)
    if c.single and (c.orchestration == "adaptive" or c.skills): pass      # single-agent arms ignore workflow controls; not an error
    if not c.single:
        if c.self_review: raise ConfigError("self_review applies to the single-agent path only")
        if c.escalation != "none": raise ConfigError("escalation applies to the single-agent path only")
        if c.clarify_repair != "on": raise ConfigError("clarify_repair applies to the single-agent path only")
        if c.pedagogy != "none": raise ConfigError("pedagogy applies to the single-agent path only")
    if c.single and c.self_review and not c.tools and c.arm.startswith("A1"): raise ConfigError("A1 review requires tools")
    if c.memory == "none" and c.semantic_index: c = replace(c, semantic_index=False)
    return c


_ARM: contextvars.ContextVar = contextvars.ContextVar("edumas_arm_controls", default=None)


def current() -> Controls | None: return _ARM.get()


@contextlib.contextmanager
def use(c: Controls | None):
    tok = _ARM.set(c)
    try: yield c
    finally: _ARM.reset(tok)


def manifest() -> dict:
    """Every arm and every control, its purpose, changed mechanism, expected invariants and known limitations (recorded with each evaluation candidate)."""
    return {"common_limits": COMMON_LIMITS, "arms": {a: {"purpose": ARM_PURPOSE[a], "changed_mechanism": CHANGED_MECHANISM[a], "controls": resolve(a).as_dict(), "digest": resolve(a).digest()} for a in ARM_DEFS},
            "controls": {k: list(v) for k, v in CHOICES.items()}, "invariants": INVARIANTS, "limitations": LIMITATIONS}


INVARIANTS = ["every arm: authorization/learner isolation, request normalization, final response gate (hint withholding), single logical publication, ticket/dispatch-journal accounting, pre/terminal receipts",
              "defaults (no arm/controls) are byte-identical to sealed M14-F",
              "an unsupported configuration raises ConfigError; it is never replaced by another arm",
              "common limits (8 generation starts, 12,000 tokens, 120 s turn deadline, 1,536 max output, 600 memory tokens) apply to every arm"]
LIMITATIONS = ["A3 vs A4 is a system-policy contrast (static DAG + forced verifier + full restart + no skills), not a one-variable control; use single-control overrides for attribution",
               "A2 exposes raw memory only to the single generalist; durable workflows exclude learner-bound memory (M14-C), so durable ablations run without memory",
               "process-level controls (indexing, retrieval_pushdown, scheduling) take effect at process/database provisioning and cannot vary per request",
               "typed_aggregation=off reinstates the pre-M14-E verifier aggregation, including its known F4 defect, by design (ablation of M14-E)",
               "personalization=off omits only the directives; the memory list and markers are still rendered",
               "resume=restart reproduces the M12 D0F harness (fresh generations under the new epoch); in-process recovery=full_restart is the sealed 'full' policy"]
