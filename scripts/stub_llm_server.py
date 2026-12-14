"""SCRIPTED inference stub (NOT a model): OpenAI-compatible /v1/chat/completions with deterministic role behaviour and a configurable delay.
Used only for operational-resilience tests so no shared GPU is loaded. Results from it are never inference evidence."""
import asyncio, json, os, sys
from fastapi import FastAPI, Request
import uvicorn
app = FastAPI(); DELAY = float(os.environ.get("STUB_DELAY", "0"))

@app.get("/v1/models")
async def models(): return {"data": [{"id": "stub", "max_model_len": 16384}]}

@app.post("/v1/chat/completions")
async def chat(req: Request):
    body = await req.json(); sysm = body["messages"][0]["content"]
    await asyncio.sleep(DELAY)
    role = ("solver" if "Domain Solver" in sysm else "diagnostic" if "Diagnostic" in sysm else "teaching" if "Teaching agent" in sysm else "verifier" if "Verifier" in sysm else "single")
    art = {"solver": {"steps": ["t=sqrt(2h/g)"], "checkable_expression": "sqrt(2*45/9.81)", "numeric_value": 3.0289126640769135, "units": "s", "final_answer": "3.029 s"},
           "diagnostic": {"evidence": ["student wrote x"], "misconception": "forgot to distribute", "predicted_error": "x=9", "uncertainty": "low"},
           "teaching": {"mode": "hint", "text": "Re-check how you expand the bracket.", "concept_refs": ["alg.distribute"]},
           "verifier": {"status": "pass", "independent_answer": "3.03 s", "issue_codes": [], "implicated_roles": [], "notes": "ok"},
           "single": {"steps": [], "numeric_value": 3.03, "final_answer": "3.03 s", "response_text": "3.03 s"}}[role]
    txt = json.dumps({"action": "complete", "artifact": art})
    return {"choices": [{"message": {"content": txt}, "finish_reason": "stop"}], "usage": {"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120}}

if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=int(sys.argv[1]), log_level="warning")
