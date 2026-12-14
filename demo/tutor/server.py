"""EduMAS personalized tutor demo (M23). LOCAL / SYNTHETIC USE ONLY: binds 127.0.0.1, creates synthetic learners, no production authentication. Identity is a server-issued token mapped to a server-side
principal and learner; the browser never supplies a learner id, and every backend operation re-checks principal.may(learner). Run: python demo/tutor/server.py [--port 8765]. Needs the project's normal LLM configuration (.env)."""
from __future__ import annotations
import argparse, hashlib, json, secrets, sys, time
from pathlib import Path
from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from edumas.auth import Principal

app = FastAPI(title="EduMAS tutor demo (local, synthetic)")
STATE: dict = {"svc": None, "users": {}}
HERE = Path(__file__).resolve().parent
# topics offered per course (first = default); concept ids from the curriculum
TOPICS = {"phys101": ("phy.fbd", "phy.newton", "phy.kinematics", "phy.work_energy", "phy.momentum"),
          "calc101": ("calc.power_rule", "calc.limits", "calc.derivative_meaning", "calc.product_rule", "calc.chain_rule", "calc.integral")}
DEFAULT_COURSE = "phys101"
SEEDS = {"fresh": [], "struggling_fbd": [("P-F1", 0), ("P-F2", 60), ("P-K2", 5)], "misconception": [("P-N1", 15), ("P-N4", 16), ("P-K2", 5)]}


def service():
    if STATE["svc"] is None:
        import os
        os.environ.setdefault("EDUMAS_MEMORY", "1")   # M24: the educational path needs the memory store; without it session creation failed with HTTP 500
        from edumas.service import Service
        STATE["svc"] = Service()
    return STATE["svc"]


def _tokens():
    """Demo sessions persist in the database (only a hash of the token is stored), so progress survives a restart."""
    r = service().repo; r.x("CREATE TABLE IF NOT EXISTS demo_tokens(token_hash TEXT PRIMARY KEY, principal_id TEXT NOT NULL, learner_id TEXT NOT NULL, sessions_json TEXT NOT NULL, seed TEXT)")
    return r


def _digest(token: str) -> str: return hashlib.sha256(token.encode()).hexdigest()


def _save(token: str, u: dict):
    r = _tokens()
    with r.tx():
        r.x("DELETE FROM demo_tokens WHERE token_hash=?", (_digest(token),))
        r.x("INSERT INTO demo_tokens VALUES(?,?,?,?,?)", (_digest(token), u["principal"].principal_id, u["learner"], json.dumps(u["sessions"]), u["seed"]))


def user(token: str | None) -> dict:
    u = STATE["users"].get(token or "")
    if u is None and token:
        row = _tokens().q("SELECT principal_id, learner_id, sessions_json, seed FROM demo_tokens WHERE token_hash=?", (_digest(token),))
        if row:
            pid, learner, sessions, seed = row[0]
            u = STATE["users"][token] = {"principal": Principal(pid, frozenset({learner})), "learner": learner, "sessions": json.loads(sessions), "seed": seed}
    if u is None or not u["principal"].may(u["learner"]): raise HTTPException(401, "unknown or unauthorised demo token")
    return u


def _course(course: str | None) -> str:
    course = course or DEFAULT_COURSE
    if course not in TOPICS: raise HTTPException(422, "unknown course")
    return course


def _session(token: str, u: dict, course: str) -> str:
    """One conversation per course, so recent history from one course never enters another's prompt."""
    if course not in u["sessions"]:
        s = service(); sid = s.repo.create_session(); s.memory.bind_session(sid, u["learner"], u["principal"]); u["sessions"][course] = sid; _save(token, u)
    return u["sessions"][course]


@app.get("/api/courses")
def courses():
    cur = service()._ensure_edu()[0]
    def about(c):
        n = sum(i.concept in cur.courses[c]["concepts"] for i in cur.items.values())
        return {"id": c, "name": cur.courses[c]["name"], "topics": [{"id": t, "name": cur.names[t]} for t in TOPICS[c]], "exercises": n,
                "content": {"concepts": len(cur.courses[c]["concepts"]), "exercises": n, "authored_by": "project developers", "educator_reviewed": False}}
    return {"courses": [about(c) for c in TOPICS]}


@app.get("/healthz")
def healthz():
    """Liveness: the process answers. Touches no dependency."""
    return {"status": "ok"}


@app.get("/readyz")
def readyz():
    """Readiness: the database answers a query and the model server lists its models (no generation request). Reports booleans only, never addresses or errors."""
    checks = {"database": False, "model_server": False}
    try:
        s = service(); s.repo.q("SELECT 1"); checks["database"] = True
        import httpx
        headers = {"Authorization": f"Bearer {s.cfg.llm_api_key}"} if s.cfg.llm_api_key else {}
        checks["model_server"] = httpx.get(s.cfg.llm_base_url.rstrip("/") + "/models", headers=headers, timeout=3).status_code == 200
    except Exception:
        pass
    ok = all(checks.values())
    return JSONResponse(status_code=200 if ok else 503, content={"ready": ok, **checks})


@app.get("/", response_class=HTMLResponse)
def index(): return (HERE / "index.html").read_text()


@app.post("/api/session/new")
def new_session(body: dict):
    s = service(); seed = body.get("seed", "fresh")
    if seed not in SEEDS: raise HTTPException(422, "unknown synthetic profile")
    learner = "demo_" + secrets.token_hex(4); pr = Principal("demo-" + secrets.token_hex(4), frozenset({learner})); sid = s.repo.create_session(); s.memory.bind_session(sid, learner, pr)
    cur, edu = s._ensure_edu(); t0 = time.time() - 3 * 86400
    for i, (item, ans) in enumerate(SEEDS[seed]):
        m = cur.match(item, ans); edu.observe(learner, concept_id=cur.items[item].concept, item_id=item, outcome="correct" if m["correct"] else "incorrect", assistance="independent", misconception_id=m["candidate_misconception"], error_type=m["error_type"], answer=ans, observed_at=t0 + i * 60, idem_key=f"seed:{i}", actor=pr)
    tok = secrets.token_urlsafe(24); u = STATE["users"][tok] = {"principal": pr, "learner": learner, "sessions": {DEFAULT_COURSE: sid}, "seed": seed}; _save(tok, u)
    return {"token": tok, "session_id": sid, "synthetic_profile": seed, "note": "synthetic learner; local demo only"}


@app.post("/api/turn")
async def turn(body: dict, x_demo_token: str | None = Header(None)):
    u = user(x_demo_token); s = service(); arm = body.get("arm", "p1p")      # p1p is the configuration qualified by M26-P; p3 (utility-aware context selection) is experimental
    if arm not in ("p1p", "p3"): raise HTTPException(422, "arm must be p1p or p3")
    course = _course(body.get("course")); topic = body.get("topic") or TOPICS[course][0]
    if topic not in TOPICS[course]: raise HTTPException(422, "unknown topic for this course")
    sid = _session(x_demo_token, u, course)
    req = {"text": (body.get("message") or "")[:1200], "edu": {"concept": topic, "course": course}}      # without a learning objective the tutor can only ask which problem is meant
    if body.get("exercise"): req["edu"].update(item_id=body["exercise"], exposure=body.get("exposure") or {"hints_used": 0, "solution_shown": False})
    t0 = time.time()
    r = await s.turn(sid, req, principal=u["principal"], arm="A5", controls={"memory": "m3", "escalation": "selective_nr", "pedagogy": arm, "semantic_index": False})
    ev = {e["kind"]: e["data"] for e in s.repo.events(r.run_id)}; cur, _, prof = s._edu_for(course); pend = prof.pending(u["learner"], sid, u["principal"])
    av, ac = ev.get("edu_assurance"), ev.get("academic_evidence")
    return {"reply": r.answer, "status": r.status, "run_id": r.run_id, "pending_exercise": ({**pend, "prompt": cur.items[pend["item_id"]].prompt} if pend else None),
            "verification": {"action": av["action"], "checks": av["summary"]} if av else None,      # from the receipts of THIS reply; there is no overall 'verified' flag
            "sources": [{"ref": f"R{i + 1}", **x} for i, x in enumerate((ac or {}).get("sources", []))],
            "inspect": {"path": f"A5 single agent, pedagogy={arm}, non-durable demo path", "plan": ev.get("edu_plan"), "extraction": ev.get("edu_extraction"), "utility": ev.get("edu_utility"), "guard": ev.get("edu_guard"), "model_calls": getattr(r, "calls", None),
                        "tokens": {"prompt": getattr(r, "prompt_tokens", None), "completion": getattr(r, "completion_tokens", None)}, "latency_s": round(time.time() - t0, 2)}}


@app.get("/api/profile")
def profile(course: str | None = None, x_demo_token: str | None = Header(None)):
    u = user(x_demo_token); s = service(); course = _course(course); cur, _, prof = s._edu_for(course)
    out = prof.profile(u["learner"], time.time(), None, u["sessions"].get(course), u["principal"])
    related = [{"concept": cur.names[l["concept"]], "related": s._ensure_edu()[0].names[l["related"]], "why": l["why"]} for l in cur.cross_links if l["concept"] in cur.scope]
    return {**out, "course": course, "related_in_other_courses": related}


@app.get("/api/explain/{run_id}")
def explain(run_id: str, x_demo_token: str | None = Header(None)):
    u = user(x_demo_token); out = service()._ensure_profile().explain(u["learner"], run_id, u["principal"])
    if out is None: raise HTTPException(404, "no decision recorded")
    return out


@app.put("/api/preference")
def preference(body: dict, x_demo_token: str | None = Header(None)):
    u = user(x_demo_token); key = body.get("key", "")
    if body.get("course"): key = f"{key}@{_course(body['course'])}"      # only for this course; without it the preference is global
    r = service()._ensure_profile().correct_preference(u["learner"], key, body.get("value", ""), time.time(), u["principal"])
    if r.get("action") == "rejected": raise HTTPException(422, r.get("reason"))
    return r


@app.delete("/api/observation/{obs_id}")
def remove(obs_id: str, x_demo_token: str | None = Header(None)):
    u = user(x_demo_token); s = service()
    if not (s._ensure_edu()[1].delete_observation(u["learner"], obs_id, u["principal"]) or s._ensure_profile().remove(u["learner"], obs_id, u["principal"])): raise HTTPException(404, "no such observation")
    return {"removed": obs_id}


@app.post("/api/correct/{obs_id}")
def correct(obs_id: str, body: dict, x_demo_token: str | None = Header(None)):
    u = user(x_demo_token); r = service()._ensure_profile().correct_attempt(u["learner"], obs_id, float(body["answer"]), time.time(), u["principal"])
    if r.get("action") == "rejected": raise HTTPException(422, r.get("reason"))
    return r


if __name__ == "__main__":
    import uvicorn
    ap = argparse.ArgumentParser(); ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--host", default="127.0.0.1", help="change only inside a container whose port is published on loopback: there is no real authentication")
    a = ap.parse_args()
    uvicorn.run(app, host=a.host, port=a.port, log_level="warning")
