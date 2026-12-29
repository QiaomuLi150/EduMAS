"""SCRIPTED stand-in for the console tour (NOT a model). It is scripts/stub_llm_server.py with one change: the tutor's student-facing wording
is canned text chosen by the student's message, so screenshots read like a conversation instead of the stub's fixed "3.03 s".
Everything else in a screenshot (the plan, the learner record, the checks and the trace) is produced by the real application.
usage: python scripts/ui/standin_tutor.py PORT"""
import json, re, runpy, sys
from pathlib import Path
from fastapi import Request
import uvicorn

stub = runpy.run_path(str(Path(__file__).resolve().parents[1] / "stub_llm_server.py")); app = stub["app"]; stub_chat = stub["chat"]
app.router.routes[:] = [r for r in app.router.routes if getattr(r, "path", "") != "/v1/chat/completions"]

# Lower-cased start of the student's message -> the stand-in's canned wording. Written for scripts/ui/console_tour.py.
SCRIPT = {
    "give me a question": "Here's one to try on your own: if f(x) = x^3, what is f'(4)? Take your time; I'll record it as independent work.",
    "i got 192": "Not quite yet, but your method is close. Walk me through how you got 192: what happened to the exponent when you brought it down?",
    "i'm lost": "Start from the power rule: bring the exponent down in front, then lower the power by one. What does x^3 turn into after that step?",
    "i got 48": "That's it. Because a hint was shown first, I've recorded this one as helped. Ready for one on your own?",
    "from now on please keep your answers short": "Got it. Short answers from now on, in every course.",
}
DEFAULT = "Scripted stand-in reply: the plan and records behind it are real, this wording is not."


@app.post("/v1/chat/completions")
async def chat(req: Request):
    body = await req.json(); system = body["messages"][0]["content"]
    if "single expert STEM tutor" not in system:
        class Same:
            async def json(self): return body
        return await stub_chat(Same())
    m = re.search(r"\[REQ-1 problem\] (.*)", body["messages"][-1]["content"]); said = (m.group(1) if m else "").strip().lower()
    text = next((v for k, v in SCRIPT.items() if said.startswith(k)), DEFAULT)
    out = json.dumps({"action": "complete", "artifact": {"steps": [], "numeric_value": None, "final_answer": "n/a", "response_text": text}})
    return {"choices": [{"message": {"content": out}, "finish_reason": "stop"}], "usage": {"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120}}


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=int(sys.argv[1]), log_level="warning")
