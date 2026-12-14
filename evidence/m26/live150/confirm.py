import json, httpx
c = httpx.Client(base_url="http://127.0.0.1:18765", timeout=180); out = []
for answer in ("I think it's 30 N", "pretty sure it comes out to thirty newtons"):
    h = {"X-Demo-Token": c.post("/api/session/new", json={"seed": "fresh"}).json()["token"]}; pending = None
    for m in ("give me a question", answer):
        body = {"message": m}
        if pending: body.update(exercise=pending["item_id"], exposure={"hints_used": 0, "solution_shown": False})
        d = c.post("/api/turn", json=body, headers=h).json(); pending = d["pending_exercise"]
        out.append({"message": m, "reply": d["reply"], "exercise": pending and pending["prompt"], "extracted": [a["answer"] for a in (d["inspect"]["extraction"] or {}).get("attempts", [])]})
        print(json.dumps(out[-1]))
    ev = [(e["item"], e["outcome"]) for k in c.get("/api/profile", headers=h).json()["concepts"] for e in k["evidence"]]
    print("recorded:", ev); out.append({"recorded": ev})
open("results/m26/live150/confirm.json", "w").write(json.dumps(out, indent=1))
