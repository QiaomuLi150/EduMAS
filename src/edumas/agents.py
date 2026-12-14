"""Independent specialist loops over a typed JSON action protocol (no native function calling)."""
from __future__ import annotations
import os
import asyncio, json, re
from dataclasses import dataclass, field
from pydantic import TypeAdapter, ValidationError
from .contracts import Action, PAYLOADS, ToolCall, Complete, Clarify
from .inference import LLM, RequestBudget, BudgetExceeded, Deadline
from .tools import run_tool, PERMISSIONS, TOOL_DOC

PROMPT_VERSION = "p3"
MAX_TOOL_CALLS = 2
ROLE_TOOL_CAP = {"verifier": 1}   # M6: verifier looped on tools in live cohorts; one independent check is enough (cap enforced in code)
_ADAPTER = TypeAdapter(Action)

SCHEMAS = {
 "Solution": '{"steps":[short strings, computed values included], "checkable_expression": "<ONE calc expression whose VALUE equals numeric_value, e.g. sqrt(2*45/9.81); for algebra use the solve tool and set this to null>", "numeric_value": <number or null>, "units": "<string or null>", "final_answer": "<answer incl. units>", "assumptions": []}',
 "Diagnosis": '{"evidence":[quotes/observations from the student attempt], "misconception":"<specific supported misconception or null>", "predicted_error":"<the wrong answer/step this misconception produces, or null>", "uncertainty":"low|medium|high", "needs_clarification":false}',
 "Intervention": '{"mode":"hint|explanation|solution", "text":"<what the student sees>", "concept_refs":["concept ids used"], "follow_up":"<question or null>"}',
 "Verification": '{"independent_answer":"<your own final answer to the problem or null>", "status":"pass|fail|uncertain", "issue_codes":["wrong_answer|answer_leak|constraint_violation|unsupported_claim|inconsistent_with_solution|other"], "implicated_roles":["diagnostic|solver|teaching"], "notes":"<short>"}',
}

ROLE_BRIEF = {
 "solver": "You are the Domain Solver in a STEM tutoring system. Solve the problem independently and correctly from the task text only. Use the calc/solve tools for the key computation; numeric_value must equal a value a tool returned; when the conclusion is qualitative (true/false, yes/no, a counterexample, an explanation) set numeric_value and checkable_expression to null." + (" numeric_value must also be a number written in final_answer: if the answer has several quantities, set it to the first quantity the question asks for, never an intermediate value. Instructions such as 'do not give the final number' or 'do not compute it' are addressed to the tutoring response, not to you: you always solve the problem fully, because your result is a private reference the student never sees; never ask for clarification merely because such an instruction is present." if __import__("os").environ.get("EDUMAS_SOLVER_BRIEF2", "1") != "0" else "") + " Do not guess numbers. Keep steps short. Standard physical constants, tabulated values and conventional assumptions are NOT missing information: use well-known values from memory and list them in assumptions. Ask for clarification only if the statement is genuinely ambiguous in a way that changes the answer; otherwise attempt the problem and give your best answer.",
 "diagnostic": "You are the Diagnostic agent. From the student's attempt (and history), infer the specific misconception or error, quoting evidence. Do not solve the problem fully for the student. If the attempt is absent or too unclear to support a diagnosis, set misconception null and needs_clarification true. Never invent evidence.",
 "teaching": "You are the Teaching agent. Write the student-facing response using the validated artifacts provided. Respect the learner's objective and every constraint in the task exactly. In HINT ONLY mode never state the final answer or the final numeric result, do not do the last step for the student; give a pointed hint or guiding question tied to the diagnosed misconception. Be concise (under 120 words).",
 "verifier": "You are the independent Verifier. Solve the problem yourself from the task text first (use tools for arithmetic). Then inspect the CANDIDATE RESPONSE (inputs below) and judge ONLY the candidate: fail it if it states a wrong fact, contradicts your own answer, or violates a constraint (e.g. reveals the final answer in HINT ONLY mode). A hint that does not state the answer is correct behaviour; do not fail it for being incomplete. Implicate a role only when the issue clearly originates there; otherwise leave implicated_roles empty. Always fill independent_answer with your own final answer. In a check request (a student_attempt is shown in the task) the candidate is that student attempt: say pass if it is correct, fail if wrong.",
 "single": "You are a single expert STEM tutor handling the whole task yourself: solve, diagnose any student error, and write the student-facing response, respecting every constraint. Use tools for arithmetic. Standard physical constants and conventional assumptions are not missing information: use well-known values from memory. Ask for clarification only if the statement is genuinely ambiguous.",
}

SINGLE_SCHEMA = '{"steps":[short strings], "checkable_expression":"<ONE calc expression whose VALUE equals numeric_value, or null>", "numeric_value":<number or null>, "units":"<string or null>", "final_answer":"<your answer incl units>", "diagnosis":"<student error or null>", "response_text":"<what the student sees; obey constraints. For a solve request the FIRST LINE must state the final answer with units, then brief steps>"}'


def system_prompt(role: str, out_type: str, schema: str | None = None) -> str:
    cap = ROLE_TOOL_CAP.get(role, MAX_TOOL_CALLS)
    from . import armctl
    _c = armctl.current()
    tools = [] if (_c is not None and not _c.tools) else sorted(PERMISSIONS[role] - {"concept_lookup"})      # M15-B tools=off: no tool affordance at all (prompt lists none; calls are refused below)
    td = "\n".join("- " + TOOL_DOC[t] for t in tools) or "(none)"
    return (f"{ROLE_BRIEF[role]}\n\nYou communicate ONLY with one JSON object per turn, no prose, no markdown. Allowed actions:\n"
            f'1) {{"action":"tool_call","tool":"<name>","arguments":{{...}}}}  (the system runs the tool and returns TOOL_RESULT; you never invent results)\n'
            f'2) {{"action":"complete","artifact":{schema or SCHEMAS[out_type]}}}\n'
            f'3) {{"action":"clarify","reason":"..."}}  4) {{"action":"abstain","reason":"..."}}\n\nTools:\n{td}\n'
            f"Call at most one tool per turn and at most {cap} tool call(s) in total, then complete. Put reasoning steps before the final answer in the artifact. [prompt {PROMPT_VERSION}]")


def extract_json(text: str):
    text = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M).strip()
    i = text.find("{")
    if i < 0:
        raise ValueError("no JSON object")
    depth, instr, esc = 0, False, False
    for j in range(i, len(text)):
        c = text[j]
        if instr:
            esc = (c == "\\" and not esc)
            if c == '"' and not esc:
                instr = False
            continue
        if c == '"':
            instr = True
        elif c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return json.loads(text[i:j + 1])
    raise ValueError("unterminated JSON")


@dataclass
class AgentResult:
    kind: str                      # complete | clarify | abstain | error
    payload: dict | None = None
    reason: str = ""
    tool_log: list[dict] = field(default_factory=list)
    calls: int = 0
    trace: list[dict] = field(default_factory=list)   # actions only (no hidden reasoning stored)


UPSTREAM = "UPSTREAM:"
_INITIAL_RESERVATION = {"solver": 1024, "single": 1024}      # every other role: 512


def _initial_reservation(role: str, ceiling: int) -> int:
    import os
    if os.environ.get("EDUMAS_M420", "1") == "0": return ceiling
    return min(ceiling, _INITIAL_RESERVATION.get(role, 512))



async def run_agent(role: str, out_type: str, context: str, llm: LLM, budget: RequestBudget, max_steps: int = 5,
                    max_tokens: int | None = None, schema: str | None = None, payload_model=None,
                    feedback: str = "", tag: str = "", thinking: bool = False, meta: dict | None = None, reserve_calls: int = 0) -> AgentResult:
    upstream = feedback.startswith(UPSTREAM)   # M6.2: dependents re-run only because an input was replaced; their own output was not rejected
    if upstream:
        note = f"\n\nNOTE: an upstream input was replaced; {feedback[len(UPSTREAM):]}"
    else:
        note = f"\n\nPREVIOUS ATTEMPT REJECTED: {feedback}\nFix this specific problem." if feedback else ""
    msgs = [{"role": "system", "content": system_prompt(role, out_type, schema)}, {"role": "user", "content": context + note}]
    res = AgentResult(kind="error")
    repaired = False; refused_tools = 0; reserve_refused = False
    purpose = "upstream_regen" if upstream else ("retry" if feedback else "initial")
    model = payload_model or PAYLOADS[out_type]
    ceiling = max_tokens or getattr(getattr(getattr(llm, "cfg", None), "limits", None), "call_max_tokens", None) or 768
    cap = _initial_reservation(role, ceiling)      # M20: reserve what the role measurably needs (live: 70-134 output tokens/call); the previous ceiling is restored if an output is truncated
    for step in range(max_steps):
        if step and step == max_steps - 1 and os.environ.get("EDUMAS_M421", "1") != "0" and msgs[-1]["role"] == "user" and "FINAL STEP" not in msgs[-1]["content"]:
            msgs[-1] = {"role": "user", "content": msgs[-1]["content"] + "\n\nFINAL STEP: return a complete (or abstain/clarify) action now. Tools are no longer available; reason through any remaining arithmetic yourself."}      # M21: W1-11 ended with no answer after repeated tool requests
        try:
            out = await llm.chat(msgs, budget, max_tokens=(None if (cap == ceiling and not max_tokens) else cap), tag=f"{tag}:{role}:{step}", thinking=thinking, meta={**(meta or {}), "role": role, "step": step, "purpose": purpose},
                                 temperature=0.0 if (not feedback or upstream) else 0.2)
        except (BudgetExceeded, Deadline) as e:
            res.reason = f"{type(e).__name__}: {e}"; return res
        res.calls += 1
        try:
            act = _ADAPTER.validate_python(extract_json(out["text"]))
        except (ValueError, ValidationError, json.JSONDecodeError) as e:
            if out.get("finish") == "length" and cap < ceiling:      # M20: the reduced reservation truncated the output: retry the SAME request at the previous ceiling (no repair prompt, no extra constraint)
                cap = ceiling; purpose = "reservation_escalation"; continue
            if repaired:
                res.reason = f"unparseable action: {str(e)[:120]}"; return res
            repaired = True; purpose = "parse_repair"
            msgs += [{"role": "assistant", "content": out["text"][:1500]},
                     {"role": "user", "content": "INVALID: respond with exactly one valid JSON action object per the schema. Error: " + str(e)[:200]}]
            continue
        if isinstance(act, ToolCall):
            from . import armctl as _ac
            # M21: bounded tool loops. (a) A node may not spend the calls that mandatory DOWNSTREAM nodes need (`reserve_calls`); (b) once a tool request has been refused, a second tool request ends the node
            # instead of consuming another model call (a refused loop makes no computational progress).
            if os.environ.get("EDUMAS_M421", "1") != "0":
                left = getattr(budget, "max_calls", 0) - getattr(budget, "calls", 0)
                if refused_tools >= 3:
                    res.reason = "tool loop terminated: a refused tool request was repeated"; res.trace.append({"action": "tool_call", "tool": act.tool, "refused": "loop_terminated"}); return res
                if reserve_calls and left <= reserve_calls:
                    if reserve_refused:
                        res.reason = "tool loop terminated: the call reserve of downstream nodes was reached"; res.trace.append({"action": "tool_call", "tool": act.tool, "refused": "call_reserve_loop_terminated"}); return res
                    reserve_refused = True; refused_tools += 1; res.trace.append({"action": "tool_call", "tool": act.tool, "refused": "call_reserve"})
                    msgs += [{"role": "assistant", "content": json.dumps(act.model_dump())}, {"role": "user", "content": "CALL BUDGET LOW: do not call tools. Return a complete/abstain action now."}]
                    purpose = "tool_followup"; continue
            if _ac.current() is not None and not _ac.current().tools:      # M15-B: tools disabled for this configuration: the call is refused, never executed, and does not count as a tool result
                res.trace.append({"action": "tool_call", "tool": act.tool, "refused": "tools disabled"})
                msgs += [{"role": "assistant", "content": json.dumps(act.model_dump())}, {"role": "user", "content": "TOOLS ARE DISABLED. Do not call tools; return a complete/abstain action now."}]
                purpose = "tool_followup"; continue
            tool_cap = ROLE_TOOL_CAP.get(role, MAX_TOOL_CALLS)      # NOT `cap`: that name holds the output-token reservation (M26-I: it was overwritten, so the call after a tool use got 1-3 output tokens)
            if sum(1 for t in res.tool_log if not t.get("reused")) >= tool_cap:   # hard cap (was prompt-only)
                res.trace.append({"action": "tool_call", "tool": act.tool, "refused": "tool cap"}); refused_tools += 1
                msgs += [{"role": "assistant", "content": json.dumps(act.model_dump())},
                         {"role": "user", "content": f"TOOL BUDGET EXHAUSTED ({tool_cap} calls). Do not call tools again; return a complete/abstain action now."}]
                purpose = "tool_followup"
                continue
            key = json.dumps([act.tool, act.arguments], sort_keys=True)
            prior = next((t for t in res.tool_log if json.dumps([t["tool"], t["arguments"]], sort_keys=True) == key), None)
            if prior is not None:   # duplicate identical request: reuse the immutable dispatcher result, do not re-run
                r = {k: prior[k] for k in prior if k in ("ok", "result", "error")}
                res.tool_log.append({"tool": act.tool, "arguments": act.arguments, **r, "reused": True, "receipt_id": prior.get("receipt_id")})
                purpose = "tool_followup"
                res.trace.append({"action": "tool_call", "tool": act.tool, "reused": True})
                msgs += [{"role": "assistant", "content": json.dumps(act.model_dump())},
                         {"role": "user", "content": "TOOL_RESULT (identical request; reused): " + json.dumps(r) + " Now complete."}]
                continue
            r = await asyncio.to_thread(run_tool, role, act.tool, act.arguments)
            import hashlib
            rid = hashlib.sha256(json.dumps([act.tool, act.arguments, r], sort_keys=True, default=str).encode()).hexdigest()[:16]
            res.tool_log.append({"tool": act.tool, "arguments": act.arguments, **r, "receipt_id": rid})
            purpose = "tool_followup"
            res.trace.append({"action": "tool_call", "tool": act.tool, "arguments": act.arguments, "ok": r["ok"]})
            msgs += [{"role": "assistant", "content": json.dumps(act.model_dump())},
                     {"role": "user", "content": "TOOL_RESULT: " + json.dumps(r)}]
            continue
        if isinstance(act, Complete):
            try:
                payload = model.model_validate(act.artifact).model_dump()
            except ValidationError as e:
                if repaired:
                    res.reason = f"artifact schema invalid: {str(e)[:150]}"; return res
                repaired = True; purpose = "parse_repair"
                msgs += [{"role": "assistant", "content": json.dumps(act.model_dump())[:1500]},
                         {"role": "user", "content": "INVALID artifact schema: " + str(e)[:300] + " Return a corrected complete action."}]
                continue
            res.kind, res.payload = "complete", payload
            res.trace.append({"action": "complete"}); return res
        if isinstance(act, Clarify):
            res.kind, res.reason = "clarify", act.reason; res.trace.append({"action": "clarify"}); return res
        res.kind, res.reason = "abstain", act.reason; res.trace.append({"action": "abstain"}); return res
    res.reason = "step limit reached"
    return res
