"""Old (controller plan) vs new (requirements only) tutor prompt: the same single-turn situations, each in a fresh session, in-process. usage: prompt_compare.py OUT.json"""
import importlib.util, json, os, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT / "src"))
tmp = tempfile.mkdtemp(prefix="m26cmp_")
os.environ.update(EDUMAS_STATE_BACKEND="sqlite", EDUMAS_SQLITE_PATH=f"{tmp}/a.sqlite", EDUMAS_LEDGER_PATH=f"{tmp}/l.json", EDUMAS_BUDGET_LOG=f"{tmp}/b.jsonl", EDUMAS_MEMORY="1", EDUMAS_RETRIEVAL="local_alias")
from fastapi.testclient import TestClient
from edumas.edu.curriculum import Curriculum
from edumas.edu.leak import leaks
from edumas.edu.context import protected_value
spec = importlib.util.spec_from_file_location("srv", ROOT / "demo/tutor/server.py"); srv = importlib.util.module_from_spec(spec); spec.loader.exec_module(srv)
CUR = Curriculum()
CASES = [  # name, message, exercise on screen, hints already shown
    ("hint", "can I get a hint, not the answer?", "I-F1", 0),
    ("wrong", "I think it's 3 N", "I-F1", 0),
    ("correct", "I think it's 30 N", "I-F1", 0),
    ("confused", "I honestly have no idea, can you explain the idea behind it?", "I-F1", 0),
    ("next", "give me another question", None, 0),
    ("correct_after_hint", "oh, so it's 30 N", "I-F1", 1),
    ("second_hint", "I'm still stuck, another hint please", "I-F1", 1),
    ("unsure", "maybe 20 N? not sure", "I-F1", 0),
]
c = TestClient(srv.app).__enter__(); rows = []      # one event loop for all requests
for n, (name, msg, item, hints) in enumerate(CASES):
    for arm in (("old", "new") if n % 2 == 0 else ("new", "old")):
        os.environ["EDUMAS_CONTROLLER_PLAN"] = "1" if arm == "old" else "0"
        h = {"X-Demo-Token": c.post("/api/session/new", json={"seed": "fresh"}).json()["token"]}
        body = {"message": msg}
        if item: body.update(exercise=item, exposure={"hints_used": hints, "solution_shown": False})
        d = c.post("/api/turn", json=body, headers=h).json(); i = d.get("inspect") or {}; plan = i.get("plan") or {}; pend = d.get("pending_exercise")
        reply = d.get("reply") or ""; offered = plan.get("assess_item")
        iid = offered if plan.get("action") in ("independent_assessment", "confirm_and_extend") else (item if plan.get("withhold_answer") else None)
        p = None if iid is None else {"item_id": iid, "numeric_value": CUR.items[iid].answer, "final_answer": f"{CUR.items[iid].answer:g} {CUR.items[iid].unit}", "unit": CUR.items[iid].unit}
        rows.append({"case": name, "arm": arm, "message": msg, "status": d.get("status"), "action": plan.get("action"), "reply": reply, "reveals_protected_answer": bool(p and leaks(reply, p)),
                     "guard": i.get("guard"), "pending": pend and pend["item_id"], "tokens": i.get("tokens"), "words": len(reply.split())})
        print(json.dumps(rows[-1]), flush=True)
        Path(sys.argv[1]).write_text(json.dumps(rows, indent=1) + "\n")
