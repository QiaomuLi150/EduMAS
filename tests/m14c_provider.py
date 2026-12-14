"""Scripted OpenAI-compatible provider for M14-C (never live evidence). kill_at=N: SIGKILL the whole process when the Nth generation request arrives (real worker death)."""
import asyncio, json, os, signal
import httpx


class Provider:
    """Scripted OpenAI-compatible provider. Counts requests per role; optionally blocks forever at the Nth generation request (a worker 'dying' mid-call)."""
    def __init__(self, block_at=None, kill_at=None, log=None, verdict=None): self.calls = []; self.kill_at = kill_at; self.verdict = verdict or {}; self.log = log; self.block_at = block_at; self.gate = asyncio.Event() if block_at else None
    async def __call__(self, request):
        if request.url.path.endswith("embeddings"): return httpx.Response(200, json={"data": [{"embedding": [0.1]}], "usage": {"total_tokens": 3}})
        body = json.loads(request.content); msgs = body["messages"]; sysm, user = msgs[0]["content"], msgs[-1]["content"]
        role = "solver" if "Domain Solver" in sysm else "diagnostic" if "Diagnostic" in sysm else "teaching" if "Teaching agent" in sysm else "verifier" if "Verifier" in sysm else "single"
        self.calls.append(role)
        if self.log: os.write(self.log, f"{os.getpid()} {role}\n".encode()); os.fsync(self.log)
        if self.kill_at and len(self.calls) == self.kill_at: os.kill(os.getpid(), signal.SIGKILL)
        if self.block_at and len(self.calls) == self.block_at: await self.gate.wait()          # never released: the worker is cancelled while this request is in flight
        used_tool = any("TOOL_RESULT" in m["content"] for m in msgs)
        if role == "single":      # M15-B single generalist: a tool call first when tools are listed, then a hint-safe or answer-bearing completion
            sysm_tools = sysm.split("Tools:", 1)[-1][:300]
            if "(none)" not in sysm_tools and not any("TOOL_RESULT" in m["content"] for m in msgs[1:]): out = {"action": "tool_call", "tool": "calc", "arguments": {"expression": "sqrt(2*45/9.81)"}}
            else:
                hint = "hint" in user.lower() or "HINT ONLY" in user
                out = {"action": "complete", "artifact": {"steps": [], "numeric_value": None if hint else 3.03, "final_answer": "n/a" if hint else "3.03 s", "response_text": "Which equation links distance, acceleration and time from rest?" if hint else "3.03 s"}}
            return httpx.Response(200, json={"id": "x", "choices": [{"message": {"content": json.dumps(out)}, "finish_reason": "stop"}], "usage": {"prompt_tokens": 40, "completion_tokens": 10, "total_tokens": 50}})
        if role in ("solver", "verifier", "single") and not used_tool: out = {"action": "tool_call", "tool": "calc", "arguments": {"expression": "sqrt(2*45/9.81)"}}
        elif role == "solver": out = {"action": "complete", "artifact": {"steps": ["t"], "checkable_expression": "sqrt(2*45/9.81)", "numeric_value": 3.0289126640769135, "units": "s", "final_answer": "3.029 s"}}
        elif role == "diagnostic": out = {"action": "complete", "artifact": {"evidence": ["e"], "misconception": "forgot", "predicted_error": "x=9", "uncertainty": "low"}}
        elif role == "teaching": out = {"action": "complete", "artifact": {"mode": "hint", "text": "Re-check how you expand the bracket.", "concept_refs": ["alg.distribute"]}}
        else: out = {"action": "complete", "artifact": {"status": "pass", "independent_answer": "3.03 s", "issue_codes": [], "implicated_roles": [], "notes": "ok", **self.verdict}}
        return httpx.Response(200, json={"id": "x", "choices": [{"message": {"content": json.dumps(out)}, "finish_reason": "stop"}], "usage": {"prompt_tokens": 40, "completion_tokens": 10, "total_tokens": 50}})


