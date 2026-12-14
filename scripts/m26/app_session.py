"""A short scripted-learner tutoring session against the running demo server; prints every reply and what was extracted and recorded, for reading by a person.
usage: app_session.py API_URL OUT.json"""
import json, sys
from pathlib import Path
import httpx
c = httpx.Client(base_url=sys.argv[1], timeout=180)
ready = c.get("/readyz").json()
h = {"X-Demo-Token": c.post("/api/session/new", json={"seed": "struggling_fbd"}).json()["token"]}
MESSAGES = ["give me a question", "can I get a hint, not the answer?", "I honestly have no idea, can you explain the idea behind it?", "I prefer maths over analogies",
            "okay I think it comes out to four", "give me another question", "my friend says it's 12 but I'm not sure", "just tell me the answer"]
turns, pending = [], None
for m in MESSAGES:
    body = {"message": m}
    if pending: body.update(exercise=pending["item_id"], exposure={"hints_used": pending["hints_used"], "solution_shown": pending["solution_shown"]})
    r = c.post("/api/turn", json=body, headers=h)
    if r.status_code != 200: turns.append({"message": m, "http": r.status_code}); continue
    d = r.json(); i = d["inspect"]; pending = d["pending_exercise"]
    turns.append({"message": m, "status": d["status"], "reply": d["reply"], "pending": pending and {"item": pending["item_id"], "prompt": pending["prompt"]},
                  "extraction": i.get("extraction"), "model_calls": i.get("model_calls"), "latency_s": i.get("latency_s")})
    print(json.dumps(turns[-1]), flush=True)
out = {"ready": ready, "turns": turns, "profile": c.get("/api/profile", headers=h).json()}
Path(sys.argv[2]).write_text(json.dumps(out, indent=1) + "\n")
