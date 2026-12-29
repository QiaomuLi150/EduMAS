"""Streamlit front end for the EduMAS tutor demo (local, synthetic learners only). Identity is a server-issued token held in session state.
Two modes: with EDUMAS_API_URL set it talks HTTP to demo/tutor/server.py; without it, it runs the same backend in-process.
Run: PYTHONPATH=.deps-streamlit:src .venv/bin/python -m streamlit run demo/tutor/streamlit_app.py --server.address 127.0.0.1"""
import asyncio, importlib.util, inspect, os, sys
from pathlib import Path
import streamlit as st

HERE = Path(__file__).resolve().parent
PREFS = {"pref.style": ("mathematical", "analogy", "example", "visual", "conceptual"), "pref.depth": ("brief", "detailed"), "pref.answer_policy": ("hint_only", "reveal")}


def _load(name: str, file: str):
    mod = sys.modules.get(name)
    if mod is None:
        spec = importlib.util.spec_from_file_location(name, HERE / file); mod = importlib.util.module_from_spec(spec); sys.modules[name] = mod; spec.loader.exec_module(mod)
    return mod


API_URL = os.environ.get("EDUMAS_API_URL", "")
if API_URL:
    srv = _load("edumas_tutor_client", "client.py").ApiClient(API_URL)
else:
    srv = _load("edumas_tutor_server", "server.py")


def call(fn, *a, **k):
    """Run a backend call; show a readable message instead of a traceback, and stop this script run."""
    try:
        r = fn(*a, **k)
        return asyncio.run(r) if inspect.iscoroutine(r) else r
    except Exception as e:
        st.error(f"That did not work: {getattr(e, 'detail', None) or e}")
        st.stop()


st.set_page_config(page_title="EduMAS tutor (local, synthetic)", layout="wide")
st.title("EduMAS tutor")
st.caption("Stateful LLM tutoring agent with an inspectable learner record. The full tutor console, with the decision trace, is served by the API at http://127.0.0.1:8765.")
st.warning("Local demo with synthetic learners only. Identity is a server-side token; there is no production authentication.")
S = st.session_state
S.setdefault("token", None); S.setdefault("rooms", {}); S.setdefault("course", None)
COURSES = {c["id"]: c for c in call(srv.courses)["courses"]}


NOTICE = {"repaired": "An automatic check found a problem in the first draft, so the reply was rewritten.",
          "fallback": "This response could not be fully verified, so a safer reply is shown instead."}
MARK = {"passed": "✅ Checked", "unresolved": "❔ Not confirmed", "failed": "❌ Failed"}


def show_evidence(r):
    """Academic evidence for the latest reply: which automatic checks ran, and the textbook passages the tutor was given. Nothing here is about the learner."""
    v = r.get("verification")
    if v:
        if v["action"] in NOTICE: st.warning(NOTICE[v["action"]])
        with st.expander("What was checked in this reply"):
            for c in v["checks"]:
                st.markdown(f"{MARK[c['status']]}: **{c['check']}**" + (f" ({c['method']})" if c.get("method") else ""))
                if c.get("assumptions"): st.caption("Assumes: " + "; ".join(c["assumptions"]))
                if c["status"] != "passed" and c.get("limits"): st.caption("Limit of this check: " + c["limits"])
            st.caption("Only the items listed were checked. They do not guarantee the reply is correct.")
    if r.get("sources"):
        with st.expander("Textbook passages given to the tutor (academic reference, not about you)"):
            for s in r["sources"]:
                st.markdown(f"**[{s['ref']}] {s['book']}**, “{s['section']}”")
                st.text(s["text"])
            st.caption("Retrieved automatically from openly licensed textbooks (CC BY-SA / GFDL). A passage may be only loosely related.")


def room(course):
    """What is on screen for one course: its conversation, pending exercise and last decision. Courses never share these."""
    return S.rooms.setdefault(course, {"chat": [], "pending": None, "last": None, "inspect": None, "evidence": {}})


with st.sidebar:
    seed = st.selectbox("Synthetic learner", ["fresh", "struggling_fbd", "misconception"], format_func={"fresh": "new learner", "struggling_fbd": "struggles with free-body diagrams", "misconception": "'motion needs force' misconception"}.get)
    arm = st.selectbox("Context", ["p1p", "p3"], format_func={"p1p": "full learner record (tested)", "p3": "selected evidence only (experimental)"}.get)
    if st.button("Start / restart session"): S.token = call(srv.new_session, {"seed": seed})["token"]; S.rooms = {}
    with st.expander("Resume a session"):
        st.caption("Reloading the page forgets the session. Keep this code to come back to your progress. Anyone who has it can see that progress.")
        if S.token: st.code(S.token, language=None)
        code = st.text_input("Session code", type="password").strip()
        if st.button("Resume") and code:
            call(srv.profile, x_demo_token=code, course=next(iter(COURSES)))      # the server rejects a code it did not issue
            S.token = code; S.rooms = {}; st.rerun()
    course = st.selectbox("Course", list(COURSES), format_func=lambda c: COURSES[c]["name"])
    about = COURSES[course].get("content") or {}
    if about: st.caption(f"Course content: {about['concepts']} topics, {about['exercises']} exercises, written by the {about['authored_by']}; " + ("reviewed by an educator." if about["educator_reviewed"] else "not yet reviewed by an educator."))
    names = {t["id"]: t["name"] for t in COURSES[course]["topics"]}
    topic = st.selectbox("Topic", list(names), format_func=names.get, key="topic_" + course)
    st.caption("Synthetic profiles describe a physics history; every learner starts calculus fresh.")
R = room(course)
left, right = st.columns([3, 2])
with left:
    st.subheader("Tutor")
    if R["pending"]: st.info(f"Current exercise ({R['pending']['item_id']}): {R['pending']['prompt']}  (help shown: {R['pending']['hints_used']} hint(s))")
    else: st.caption('No exercise pending. Try "give me a question", or answer in plain words.')
    for who, text in R["chat"]: st.markdown(f"**{who}:** {text}")
    show_evidence(R["evidence"])
    msg = st.chat_input("e.g. I got 4 m/s^2 / Please give me a hint, not the answer / I prefer maths over analogies")
    if msg:
        if not S.token: S.token = call(srv.new_session, {"seed": seed})["token"]
        body = {"message": msg, "arm": arm, "course": course, "topic": topic}
        if R["pending"]: body.update(exercise=R["pending"]["item_id"], exposure={"hints_used": R["pending"]["hints_used"], "solution_shown": R["pending"]["solution_shown"]})
        r = call(srv.turn, body, x_demo_token=S.token); R["chat"] += [("You", msg), ("Tutor", r["reply"])]; R.update(pending=r["pending_exercise"], last=r["run_id"], inspect=r["inspect"], evidence={"verification": r.get("verification"), "sources": r.get("sources")}); st.rerun()
    with st.expander("Engineering inspector (structured decision trace; no hidden model reasoning)", expanded=False): st.json(R["inspect"] or {})
with right:
    st.subheader(f"Progress: {COURSES[course]['name']}")
    st.caption("What the tutor remembers about you, built from your own answers. You can correct or remove any of it.")
    if S.token:
        p = call(srv.profile, x_demo_token=S.token, course=course)
        for c in p["concepts"]:
            st.markdown(f"**{c['name']}**: {c['state'].replace('_', ' ')} (confidence {c['confidence']})")
            for e in c["evidence"]:
                a, b = st.columns([3, 1]); a.caption(f"{e['item']} - {e['assistance']} - {e['outcome']}" + (f" - answered {e['answer']:g}" if e["answer"] is not None else ""))
                if b.button("remove", key="rm" + e["obs_id"]): call(srv.remove, e["obs_id"], x_demo_token=S.token); st.rerun()
                if e["answer"] is not None:
                    with st.popover("fix answer"):
                        val = st.number_input("What you actually answered", value=float(e["answer"]), key="v" + e["obs_id"])
                        if st.button("save", key="fx" + e["obs_id"]): call(srv.correct, e["obs_id"], {"answer": val}, x_demo_token=S.token); st.rerun()
        st.markdown("**Misconceptions:** " + ("; ".join(f"{m['name']} [{m['status']}]" for m in p["misconceptions"]) or "none"))
        st.markdown("**Preferences:** " + ("; ".join(f"{k.split('.')[1]}={v['value'] or '-'} [{v['scope']}]" for k, v in p["preferences"]["effective"].items()) or "none"))
        with st.expander("Change a preference"):
            key = st.selectbox("Preference", list(PREFS), format_func=lambda k: k.split(".")[1].replace("_", " "))
            value = st.selectbox("Value", PREFS[key])
            only_here = st.checkbox(f"Only for {COURSES[course]['name']}", value=False)
            if st.button("Save preference"): call(srv.preference, {"key": key, "value": value, **({"course": course} if only_here else {})}, x_demo_token=S.token); st.rerun()
        st.markdown("**Goals:** " + ("; ".join(g["key"] for g in p["goals"]) or "none"))
        for link in p.get("related_in_other_courses", []): st.caption(f"{link['concept']} relates to {link['related']}: {link['why']} (progress is tracked separately)")
        if R["last"]:
            with st.expander("Why this action?"): st.json(call(srv.explain, R["last"], x_demo_token=S.token))
    else: st.caption("Start a session first.")
