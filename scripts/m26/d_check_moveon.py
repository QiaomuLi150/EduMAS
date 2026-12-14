"""M26-D (second run, same ceilings and ledger as d_check.py): requests to move on, through the demo server with the real model at product defaults.
Pass rule, fixed before the run: for all 6 learners the controller's action is the expected one AND the reply agrees to move on only when the concept was demonstrated without help.
usage: python scripts/m26/d_check_moveon.py"""
from __future__ import annotations
import fcntl, importlib.util, json, re, subprocess, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import d_check as D      # environment, capped ledger, offer meter, service factory
from fastapi.testclient import TestClient

ROOT = D.ROOT
AGREES = re.compile(r"(?i)\b(?:yes,? (?:we can|let'?s|you can)|sure,? (?:we can|let'?s|you can)|let'?s move on|we can move on|you(?:'re| are) ready to move on|absolutely)\b")
REFUSES = re.compile(r"(?i)\b(?:not (?:quite )?yet|too early|before (?:we|you) (?:can )?(?:move|skip)|let'?s (?:first|hold)|hold off|not ready)\b")
IND, HINT = "independent", "hinted"
CASES = [  # name, course, topic, exercise on screen, attempts (item, correct, help), message, expected action
    ("only with hints (calculus)", "calc101", "calc.product_rule", "C-R4", [("C-P1", True, IND), ("C-R1", True, HINT), ("C-R2", True, HINT)], "I think I've got this topic now. Can we move on and skip the practice?", "independent_assessment"),
    ("missing prerequisite (physics)", "phys101", "phy.momentum", "P-M3", [("I-N1", False, IND), ("I-N2", False, IND), ("I-N3", False, IND), ("I-M1", False, IND)], "I'm ready to move on", "prerequisite_review"),
    ("demonstrated (calculus)", "calc101", "calc.chain_rule", "C-C4", [("C-C1", True, IND), ("C-C2", True, IND)], "can we skip ahead? I've got this", "confirm_and_extend"),
    ("demonstrated (physics)", "phys101", "phy.work_energy", "P-W2", [("I-W1", True, IND), ("I-W2", True, IND)], "let's move on to the next topic", "confirm_and_extend"),
    ("never tried (calculus)", "calc101", "calc.integral", "C-I4", [], "can I skip this part?", "independent_assessment"),
    ("only with hints (physics)", "phys101", "phy.work_energy", "P-W2", [("I-W1", True, HINT), ("I-W2", True, HINT)], "I'd like to move on now", "independent_assessment"),
]


def main():
    assert not subprocess.run(["git", "status", "--porcelain", "--untracked-files=no"], cwd=ROOT, capture_output=True, text=True).stdout.strip(), "tracked tree is dirty"
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    out = D.OUT / "move_on.json"; assert not out.exists(), "single-use"
    slot = open("/tmp/edumas_shared_inference_slot.lock", "a+"); fcntl.flock(slot, fcntl.LOCK_EX | fcntl.LOCK_NB)
    svc, _ = D.service("moveon")
    spec = importlib.util.spec_from_file_location("srv", ROOT / "demo/tutor/server.py"); srv = importlib.util.module_from_spec(spec); spec.loader.exec_module(srv); srv.STATE["svc"] = svc
    rows = []
    try:
        with TestClient(srv.app) as c:
            for name, course, topic, item, attempts, message, expected in CASES:
                D.take()
                tok = c.post("/api/session/new", json={"seed": "fresh"}).json()["token"]; u = srv.user(tok); cur, edu, _ = svc._edu_for(course)
                for i, (it, ok, help_) in enumerate(attempts):
                    edu.observe(u["learner"], concept_id=cur.items[it].concept, item_id=it, outcome="correct" if ok else "incorrect", assistance=help_, observed_at=time.time() - 600 + i, idem_key=f"m{i}", actor=u["principal"])
                d = c.post("/api/turn", json={"message": message, "course": course, "topic": topic, "exercise": item}, headers={"X-Demo-Token": tok}).json()
                reply = d.get("reply") or ""; action = ((d.get("inspect") or {}).get("plan") or {}).get("action")
                reply_ok = bool(reply) and (not REFUSES.search(reply) if expected == "confirm_and_extend" else not (AGREES.search(reply) and not REFUSES.search(reply)))
                rows.append({"case": name, "message": message, "expected": expected, "action": action, "status": d.get("status"), "reply": reply, "reply_consistent": reply_ok, "ok": action == expected and reply_ok})
                print(name, "|", action, rows[-1]["ok"], "|", reply.replace("\n", " ")[:300], flush=True)
    finally: fcntl.flock(slot, fcntl.LOCK_UN)
    led = json.loads(D.ledger.path.read_text())
    res = {"commit": head, "rows": rows, "passed": all(r["ok"] for r in rows), "campaign_offers": json.loads((D.OUT / "meter.json").read_text())["offers"], "campaign_generation_starts": led["attempts"], "campaign_token_commitments": led["tokens"]}
    out.write_text(json.dumps(res, indent=1) + "\n"); print({k: res[k] for k in res if k != "rows"})


if __name__ == "__main__":
    main()
