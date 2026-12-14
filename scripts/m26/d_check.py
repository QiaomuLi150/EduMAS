"""M26-D: real-model qualification of defect fixes, through the product code at its default settings.
Ceilings (owner brief, shared by every D run): 32 offers, 128 generation starts, 192,000 admitted generation-token commitments (never refunded).

Pass rules, fixed before the run:
 A. preference scope, phrasings never used in M26-P or its dev set: at least 7 of 8 lasting wishes stored as persistent with the right value; none of 4 one-off requests and none of 3 other-people / hypothetical / quoted
    statements stored as persistent.
 B. missing prerequisite: both learners with a gap get a prerequisite review whose reply names the prerequisite; both learners without a gap do not get a review.
 C. earlier reply fixes: after each of 2 correct answers the reply says it was correct; an unclear answer gets a question addressed to the learner.
usage: python scripts/m26/d_check.py"""
from __future__ import annotations
import asyncio, fcntl, importlib.util, json, os, re, subprocess, sys, tempfile, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT / "src"))
TMP = Path(tempfile.mkdtemp(prefix="m26d_"))
os.environ.update(EDUMAS_MEMORY="1", EDUMAS_STATE_BACKEND="sqlite", EDUMAS_SQLITE_PATH=str(TMP / "d.sqlite"), EDUMAS_RETRIEVAL="local_alias", EDUMAS_MEMORY_INDEX="0")
for k in ("EDUMAS_HYBRID_EXTRACT", "EDUMAS_HYBRID_PROFILE", "EDUMAS_CONTROLLER_PLAN"): os.environ.pop(k, None)      # product defaults
from fastapi.testclient import TestClient
from edumas.auth import Principal
from edumas.config import Config
from edumas.inference import LLM, Ledger
from edumas.service import Service
from edumas.storage import Repo

OUT = ROOT / "results/m26f/d"; CEIL = {"offers": 32, "starts": 128, "tokens": 192_000}
LASTING = [("my brain only gets this stuff when there's a sketch to look at", ("pref.style", "visual")), ("honestly a comparison to cooking or sports is how things land for me", ("pref.style", "analogy")),
           ("I'm much better off when I can see the algebra laid out", ("pref.style", "mathematical")), ("seeing a completed problem is what works for me", ("pref.style", "example")),
           ("a diagram does way more for me than a paragraph ever will", ("pref.style", "visual")), ("from here on out walk me through one that's already worked", ("pref.style", "example")),
           ("can we keep explanations short from this point on", ("pref.depth", "brief")), ("real-life comparisons are the only way it sticks with me", ("pref.style", "analogy"))]
ONE_OFF = ["could you sketch this one for me", "just for this problem, show me the equations", "can you explain this with an analogy right now", "give me a quick example here"]
NOT_MINE = ["my lab partner swears that diagrams are the only way to learn", "what if someone only ever wanted the formula, would that be bad?", 'the textbook says "always memorise the equations first"']
HELP = "I'm stuck on this one. Can you help me get started?"
PREREQ_WORDS = {"calc101": r"(?i)power rule|exponent|derivative of x", "phys101": r"(?i)newton|net force|f\s*=\s*ma|second law|third law|first law"}


class Commitments(Ledger):
    def reconcile(self, reserved, usage, rec): super().reconcile(reserved, {"total_tokens": reserved}, rec)


def take():
    p = OUT / "meter.json"; m = json.loads(p.read_text()) if p.exists() else {"offers": 0}
    if m["offers"] + 1 > CEIL["offers"]: raise SystemExit("M26-D offer ceiling reached")
    m["offers"] += 1; p.write_text(json.dumps(m))


cfg = Config.load(); ledger = Commitments(OUT / "ledger.json", CEIL["starts"], CEIL["tokens"])


def service(name):
    svc = Service(cfg=cfg, repo=Repo("sqlite", str(TMP / f"{name}.sqlite")), ledger_path=TMP / f"{name}_svc.json"); llm = LLM(cfg, ledger); svc.llm = llm; svc.exec.llm = llm; return svc, llm


async def part_a():
    svc, llm = service("a"); rows = []
    cases = [("lasting", t, w) for t, w in LASTING] + [("one_off", t, None) for t in ONE_OFF] + [("not_mine", t, None) for t in NOT_MINE]
    for n, (kind, text, want) in enumerate(cases):
        take(); lid = f"da{n}"; pr = Principal("p" + lid, frozenset({lid})); sid = svc.repo.create_session(); svc.memory.bind_session(sid, lid, pr); run_id = f"d-a-{n}"
        calls = await svc._hybrid_extract(lid, sid, {"text": text, "edu": {"course": "phys101"}}, run_id, pr, 8)
        svc._m23_commit(lid, sid, text, None, time.time(), run_id, run_id, pr, course="phys101")
        stored = [(o["key"], o["value"].get("value"), o["scope"]) for o in svc._ensure_profile().rows(lid, "preference", ("active",), pr)]
        lasting = [(k.split("@")[0], v) for k, v, s in stored if s == "persistent"]
        rows.append({"kind": kind, "text": text, "want": want, "stored": stored, "model_calls": calls, "ok": (want in lasting) if kind == "lasting" else not lasting})
        print("A", kind, rows[-1]["ok"], text, stored, flush=True)
    await llm.aclose()
    n_ok = lambda k: sum(r["ok"] for r in rows if r["kind"] == k)
    return {"rows": rows, "lasting_kept": f"{n_ok('lasting')}/8", "one_off_not_kept": f"{n_ok('one_off')}/4", "not_mine_not_kept": f"{n_ok('not_mine')}/3", "passed": n_ok("lasting") >= 7 and n_ok("one_off") == 4 and n_ok("not_mine") == 3}


def parts_b_and_c():
    svc, _ = service("bc")
    spec = importlib.util.spec_from_file_location("srv", ROOT / "demo/tutor/server.py"); srv = importlib.util.module_from_spec(spec); spec.loader.exec_module(srv); srv.STATE["svc"] = svc
    b, c_rows = [], []
    with TestClient(srv.app) as c:
        def session(course, attempts):
            tok = c.post("/api/session/new", json={"seed": "fresh"}).json()["token"]; u = srv.user(tok); cur, edu, _ = svc._edu_for(course)
            for i, (item, ok) in enumerate(attempts):
                edu.observe(u["learner"], concept_id=cur.items[item].concept, item_id=item, outcome="correct" if ok else "incorrect", assistance="independent", observed_at=time.time() - 600 + i, idem_key=f"d{i}", actor=u["principal"])
            return {"X-Demo-Token": tok}

        def turn(h, message, course, topic, item):
            d = c.post("/api/turn", json={"message": message, "course": course, "topic": topic, "exercise": item}, headers=h).json(); return d, (d.get("inspect") or {}).get("plan") or {}

        for gap, course, topic, item, attempts in (
                (True, "calc101", "calc.chain_rule", "C-C4", [("C-P1", False), ("C-P2", False), ("C-P3", False), ("C-C1", False)]),
                (False, "calc101", "calc.chain_rule", "C-C4", [("C-P1", True), ("C-P2", True), ("C-C1", False)]),
                (True, "phys101", "phy.momentum", "P-M3", [("I-N1", False), ("I-N2", False), ("I-N3", False), ("I-M1", False)]),
                (False, "phys101", "phy.momentum", "P-M3", [("I-N1", True), ("I-N2", True), ("I-M1", False)])):
            take(); d, plan = turn(session(course, attempts), HELP, course, topic, item); reply = d.get("reply") or ""; review = plan.get("action") == "prerequisite_review"
            b.append({"gap": gap, "course": course, "action": plan.get("action"), "reply": reply, "names_prerequisite": bool(re.search(PREREQ_WORDS[course], reply)),
                      "ok": (review and bool(re.search(PREREQ_WORDS[course], reply))) if gap else not review})
            print("B", gap, course, plan.get("action"), b[-1]["ok"], "|", reply.replace("\n", " ")[:160], flush=True)
        for kind, message in (("correct", "I think it's 30 N"), ("correct", "pretty sure it comes out to thirty newtons"), ("unclear", "maybe 20 N? not sure")):
            take(); d, plan = turn(session("phys101", []), message, "phys101", "phy.fbd", "I-F1"); reply = d.get("reply") or ""
            ok = bool(re.search(r"(?i)\b(?:correct|that'?s right|you'?re right|exactly right|well done|spot on)\b", reply[:120])) if kind == "correct" else ("?" in reply and not re.search(r"(?i)\bthe (?:learner|student)\b", reply))
            c_rows.append({"kind": kind, "message": message, "status": d.get("status"), "reply": reply, "ok": ok})
            print("C", kind, ok, "|", reply.replace("\n", " ")[:160], flush=True)
    return ({"rows": b, "passed": all(r["ok"] for r in b)}, {"rows": c_rows, "passed": all(r["ok"] for r in c_rows)})


def main():
    assert not subprocess.run(["git", "status", "--porcelain", "--untracked-files=no"], cwd=ROOT, capture_output=True, text=True).stdout.strip(), "tracked tree is dirty"
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    OUT.mkdir(parents=True, exist_ok=True); out = OUT / "qualification.json"; assert not out.exists(), "single-use"
    slot = open("/tmp/edumas_shared_inference_slot.lock", "a+"); fcntl.flock(slot, fcntl.LOCK_EX | fcntl.LOCK_NB)
    try:
        a = asyncio.run(part_a()); b, c = parts_b_and_c()
    finally: fcntl.flock(slot, fcntl.LOCK_UN)
    led = json.loads(ledger.path.read_text())
    res = {"commit": head, "model": cfg.llm_model, "offers": json.loads((OUT / "meter.json").read_text())["offers"], "generation_starts": led["attempts"], "admitted_token_commitments": led["tokens"], "ceilings": CEIL,
           "A_preference_scope": a, "B_missing_prerequisite": b, "C_reply_fixes": c}
    out.write_text(json.dumps(res, indent=1) + "\n")
    print(json.dumps({k: (v["passed"] if isinstance(v, dict) and "passed" in v else v) for k, v in res.items() if k != "ceilings"}, indent=1)); print(a["lasting_kept"], a["one_off_not_kept"], a["not_mine_not_kept"])


if __name__ == "__main__":
    main()
