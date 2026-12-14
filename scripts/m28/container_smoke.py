"""Smoke test of the running application over HTTP (stdlib only), for the container stack and for a local server.

    python scripts/m28/container_smoke.py --api http://127.0.0.1:18765 [--ui http://127.0.0.1:18501] --state state.json --phase run
    python scripts/m28/container_smoke.py --api ... --state state.json --phase after-restart       # after restarting the api container

It checks that the application WORKS (health and readiness, sessions, turns, routing, the learner profile, preference correction, attempt correction, deletion, isolation between learners and
between courses, a rejected token, persistence across a restart). It does not judge replies: the container stack uses a scripted stand-in model (scripts/stub_llm_server.py), whose output is never
inference evidence. Exit status 0 = every check passed. The JSON summary goes to stdout."""
from __future__ import annotations
import argparse, json, sys, urllib.error, urllib.request

HINT_ROUTES = ("progressive_hint", "prerequisite_review")
checks: list[dict] = []


def call(base: str, method: str, path: str, body=None, token: str | None = None, timeout: int = 120):
    req = urllib.request.Request(base.rstrip("/") + path, method=method, data=None if body is None else json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json", **({"X-Demo-Token": token} if token else {})})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r: raw = r.read(); return r.status, (json.loads(raw) if raw[:1] in (b"{", b"[") else raw.decode())
    except urllib.error.HTTPError as e: return e.code, e.read().decode()[:200]
    except Exception as e: return 0, f"{type(e).__name__}: {e}"


def check(name: str, ok: bool, detail: str = "") -> bool:
    checks.append({"check": name, "ok": bool(ok), "detail": str(detail)[:200]}); print(("PASS " if ok else "FAIL ") + name + (f"  [{str(detail)[:100]}]" if not ok and detail else ""), file=sys.stderr); return bool(ok)


def run_phase(api: str, ui: str | None, state_path: str) -> dict:
    s, d = call(api, "GET", "/healthz"); check("api liveness (/healthz)", s == 200 and d == {"status": "ok"}, f"{s} {d}")
    s, d = call(api, "GET", "/readyz"); check("api readiness (database and model server)", s == 200 and isinstance(d, dict) and d.get("ready") is True, f"{s} {d}")
    if ui: s, d = call(ui, "GET", "/_stcore/health"); check("ui health (/_stcore/health)", s == 200, f"{s} {d}")
    s, d = call(api, "GET", "/api/courses"); cs = d.get("courses", []) if isinstance(d, dict) else []
    check("two courses, content labelled as not educator-reviewed", s == 200 and {c["id"] for c in cs} == {"phys101", "calc101"} and all(c["content"]["educator_reviewed"] is False for c in cs), f"{s}")
    s, a = call(api, "POST", "/api/session/new", {"seed": "struggling_fbd"}); tok = a.get("token") if isinstance(a, dict) else None
    check("a synthetic learner session is created and a token is issued", s == 200 and bool(tok), f"{s}")
    if not tok: return {"failed_early": True}
    s, t = call(api, "POST", "/api/turn", {"message": "Why does a heavier object not fall faster in a vacuum?", "course": "phys101", "topic": "phy.newton"}, tok)
    check("an ordinary question is answered (completed, non-empty, a plan was recorded)", s == 200 and t["status"] == "completed" and bool(t["reply"].strip()) and bool((t["inspect"]["plan"] or {}).get("action")), f"{s}")
    s, t = call(api, "POST", "/api/turn", {"message": "I'm stuck, can I get a hint?", "course": "calc101", "topic": "calc.power_rule", "exercise": "C-P4"}, tok)
    check("a help request on an open exercise takes the hint route", s == 200 and (t["inspect"]["plan"] or {}).get("action") in HINT_ROUTES, f"{s} {(t.get('inspect') or {}).get('plan', {}) and t['inspect']['plan'].get('action')}")
    run_id = t.get("run_id") if isinstance(t, dict) else None
    s, t2 = call(api, "POST", "/api/turn", {"message": "I got 12", "course": "calc101", "topic": "calc.power_rule", "exercise": "C-P4"}, tok)
    check("a submitted answer is read as an attempt", s == 200 and len((t2["inspect"].get("extraction") or {}).get("attempts") or []) >= 1, f"{s}")
    s, e = call(api, "GET", f"/api/explain/{run_id}", None, tok) if run_id else (0, "no run id")
    check("the decision behind a reply can be inspected (/api/explain)", s == 200 and bool(e), f"{s}")
    s, r = call(api, "PUT", "/api/preference", {"key": "pref.style", "value": "analogy", "course": "calc101"}, tok); check("a course preference can be set", s == 200 and r.get("action") == "recorded", f"{s} {r}")
    s, pc = call(api, "GET", "/api/profile?course=calc101", None, tok); s2, pp = call(api, "GET", "/api/profile?course=phys101", None, tok)
    eff_c, eff_p = (pc.get("preferences", {}).get("effective", {}) if isinstance(pc, dict) else {}), (pp.get("preferences", {}).get("effective", {}) if isinstance(pp, dict) else {})
    check("the preference shows in its own course", "pref.style" in eff_c and eff_c["pref.style"]["value"] == "analogy", f"{list(eff_c)}")
    check("and does not leak into the other course", "pref.style" not in eff_p, f"{list(eff_p)}")
    ev = [x for c in (pp.get("concepts", []) if isinstance(pp, dict) else []) for x in c["evidence"] if x.get("kind") == "attempt"]
    check("the seeded history is visible with provenance (observation ids)", len(ev) >= 1 and all(x.get("obs_id") for x in ev), f"{len(ev)} attempts")
    if ev:
        oid = ev[0]["obs_id"]; s, r = call(api, "POST", f"/api/correct/{oid}", {"answer": 5.0}, tok); check("an attempt can be corrected", s == 200 and r.get("action") == "recorded", f"{s} {r}")
        oid2 = ev[-1]["obs_id"]; s, r = call(api, "DELETE", f"/api/observation/{oid2}", None, tok); check("an observation can be deleted", s == 200 and r.get("removed") == oid2, f"{s} {r}")
        s, pp2 = call(api, "GET", "/api/profile?course=phys101", None, tok); left = {x.get("obs_id") for c in pp2["concepts"] for x in c["evidence"]}
        check("a deleted observation no longer appears in the profile", oid2 not in left, f"{oid2}")
    s, b = call(api, "POST", "/api/session/new", {"seed": "fresh"}); tok2 = b.get("token") if isinstance(b, dict) else None
    s, pb = call(api, "GET", "/api/profile?course=calc101", None, tok2); check("a second learner does not see the first learner's preference", s == 200 and "pref.style" not in pb.get("preferences", {}).get("effective", {}), f"{s}")
    s, _ = call(api, "GET", "/api/profile?course=calc101", None, "not-a-token"); check("an unknown token is refused (401)", s == 401, f"{s}")
    s, _ = call(api, "POST", "/api/turn", {"message": "hi", "course": "chem999"}, tok); check("an unknown course is refused (422)", s == 422, f"{s}")
    state = {"token": tok, "expect_preference": {"course": "calc101", "key": "pref.style", "value": "analogy"}}; open(state_path, "w").write(json.dumps(state)); return state


def after_restart(api: str, state_path: str) -> None:
    st = json.load(open(state_path)); tok, ex = st["token"], st["expect_preference"]
    s, d = call(api, "GET", "/healthz"); check("api answers again after the restart", s == 200, f"{s}")
    s, p = call(api, "GET", f"/api/profile?course={ex['course']}", None, tok); eff = p.get("preferences", {}).get("effective", {}) if isinstance(p, dict) else {}
    check("the same token still works and the preference survived the restart", s == 200 and eff.get(ex["key"], {}).get("value") == ex["value"], f"{s} {list(eff)}")


def main() -> int:
    ap = argparse.ArgumentParser(); ap.add_argument("--api", required=True); ap.add_argument("--ui"); ap.add_argument("--state", required=True); ap.add_argument("--phase", choices=["run", "after-restart"], default="run"); A = ap.parse_args()
    run_phase(A.api, A.ui, A.state) if A.phase == "run" else after_restart(A.api, A.state)
    bad = [c for c in checks if not c["ok"]]; print(json.dumps({"phase": A.phase, "checks": len(checks), "failed": len(bad), "results": checks}, indent=1)); return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
