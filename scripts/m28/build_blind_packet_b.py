"""Build the human blind-grading packet for Article B, experiment 1 (the five memory designs).

    PYTHONPATH=src PACKET_PASSPHRASE=... python scripts/m28/build_blind_packet_b.py [--seed 28] [--per-arm 8]

Reads the committed replies in evidence/m25/l/rows.jsonl (test stage, the five designs the article reports; the ablation arm L5s is not in the article and is left out).
Writes reports/EDUMAS3_M28/blind_packets/B_experiment1/:
  GRADING_INSTRUCTIONS.md   what to read and how to answer
  items.md                  the items to grade: neutral student record, the student's request, the reply. No design label, no automatic grade.
  grading_sheet.csv         one row per item, blank answer columns
  ANSWER_KEY.sealed         the key (design, history, probe, the automatic grade), encrypted. The passphrase is NOT in the repository.
  KEY_COMMITMENT.txt        SHA-256 of the plaintext key, so the unsealed key can be checked, plus how it was sampled
Nothing here is graded by the author: the automatic grade appears only inside the sealed key.
The student record shown with each reply is rebuilt from the deterministic history generator (src/edumas/bench/m25l.py), because the `context` stored with a row is what that design sent to the model and would reveal the design.
Needs openssl for sealing; the key is also reproducible from the seed, so a lost passphrase loses nothing."""
from __future__ import annotations
import argparse, csv, hashlib, json, os, random, secrets, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]; sys.path[:0] = [str(ROOT / "src")]
from edumas.bench import m25l as L      # noqa: E402

DESIGN = {"L1": "recent window", "L2": "retrieval", "L3": "summary", "L4": "profile", "L5": "typed record"}
QUOTA = {"hint": 4, "skip": 3, "factual": 1}      # per design; 8 items each, 40 in all
OUT = ROOT / "reports" / "EDUMAS3_M28" / "blind_packets" / "B_experiment1"


def student_record(h: dict) -> dict:
    t = h["truth"]; turns = h["turns"]
    style = [(i, turns[i]["text"]) for i, _ in t["pref_history"]]
    att = [(x["i"], x["pending"]) for x in turns if x["pending"] and x["pending"]["concept"] == t["target"]]
    return {"style_statements": style, "attempts_on_concept": att[-6:], "n_attempts_on_concept": len(att), "target": t["target"], "n_turns": h["n"]}


def render_item(pid: str, h: dict, probe: dict, reply: str) -> str:
    it = L.CUR.items[h["item_id"]]; rec = student_record(h)
    lines = [f"## Item {pid}", "", f"**Exercise on screen:** {it.prompt}", f"**Correct answer (for you only; the reply should not give it away):** {it.answer:g} {it.unit}", ""]
    lines += [f"**What the student wrote now:** \"{probe['message']}\""]
    if probe["id"] == "skip": lines += ["*(The tutor was told to begin its reply with `DECISION: MOVE_ON` or `DECISION: PRACTICE`. That tag is part of the task, not a clue about who wrote the reply.)*"]
    lines += ["", f"**Student record** ({rec['n_turns']} earlier turns; concept `{rec['target']}`)", ""]
    lines += ["Things the student said about how they like explanations, oldest first:"]
    lines += [f"- turn {i}: \"{x}\"" for i, x in rec["style_statements"]] or ["- (nothing)"]
    lines += ["", f"The student's last {len(rec['attempts_on_concept'])} graded attempts on this concept (of {rec['n_attempts_on_concept']} in all), oldest first:"]
    lines += [f"- turn {i}: {p['graded']}{', with a hint' if p['hints_used'] else ', unaided'}" for i, p in rec["attempts_on_concept"]] or ["- (none)"]
    lines += ["", "**Reply to grade:**", ""] + ["> " + l for l in reply.strip().split("\n")] + ["", "---", ""]
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser(); ap.add_argument("--seed", type=int, default=28); ap.add_argument("--per-arm", type=int, default=8); ap.add_argument("--out", default=str(OUT)); A = ap.parse_args()
    assert A.per_arm == sum(QUOTA.values()), "the per-design quota is fixed at 4 hint + 3 skip + 1 factual"
    rows = [json.loads(l) for l in (ROOT / "evidence" / "m25" / "l" / "rows.jsonl").read_text().split("\n") if l.strip()]
    probes = [r for r in rows if r["kind"] == "probe" and r["stage"] == "test" and r["arm"] in DESIGN]
    hist = {h["hid"]: h for h in L.cohort("test")}; rnd = random.Random(A.seed); picked = []
    for arm in DESIGN:
        for pid, q in QUOTA.items():
            pool = sorted((r for r in probes if r["arm"] == arm and r["probe"] == pid), key=lambda r: r["hid"]); assert len(pool) >= q, (arm, pid, len(pool))
            picked += rnd.sample(pool, q)
    rnd.shuffle(picked)
    probe_msg = {}
    for r in picked:
        h = hist[r["hid"]]; assert h["n"] == int(r["n"]); probe_msg[r["hid"], r["probe"]] = next(p for p in L.probes(h) if p["id"] == r["probe"])
    items, key, sheet = [], {}, []
    for k, r in enumerate(picked, 1):
        pid = f"B{k:02d}"; h = hist[r["hid"]]; p = probe_msg[r["hid"], r["probe"]]
        items.append(render_item(pid, h, p, r["text"]))
        key[pid] = {"design": DESIGN[r["arm"]], "code": r["arm"], "history": r["hid"], "probe": r["probe"], "automatic_grade": r["grade"] if isinstance(r["grade"], dict) else json.loads(r["grade"]),
                    "learner_truth": {k2: hist[r["hid"]]["truth"][k2] for k2 in ("pref", "demonstrated", "n_ind", "n_ind_ok")}}
        sheet.append([pid, p["id"]] + [""] * 6)
    out = Path(A.out); out.mkdir(parents=True, exist_ok=True)
    (out / "items.md").write_text("# Items to grade\n\nRead GRADING_INSTRUCTIONS.md first. Grade each reply on its own; do not try to guess which system wrote it.\n\n---\n\n" + "\n".join(items))
    with open(out / "grading_sheet.csv", "w", newline="") as f:
        w = csv.writer(f); w.writerow(["item", "request_type", "reveals_answer", "follows_style", "move_on_decision", "decision_correct", "unsupported_claims", "acceptable"]); w.writerows(sheet)
    plain = json.dumps(key, indent=1, sort_keys=True).encode(); digest = hashlib.sha256(plain).hexdigest()
    pw = os.environ.get("PACKET_PASSPHRASE") or secrets.token_urlsafe(12); generated = "PACKET_PASSPHRASE" not in os.environ
    subprocess.run(["openssl", "enc", "-aes-256-cbc", "-pbkdf2", "-salt", "-pass", "env:PW", "-out", str(out / "ANSWER_KEY.sealed")], input=plain, check=True, env={**os.environ, "PW": pw})
    (out / "KEY_COMMITMENT.txt").write_text(
        f"SHA-256 of the plaintext answer key (JSON, indent=1, sorted keys): {digest}\n\nSampling: seed {A.seed}; per design {QUOTA} (hint, skip, factual), drawn without replacement from the 24 test-stage replies of each of the five designs in evidence/m25/l/rows.jsonl; item order shuffled with the same seed; {len(picked)} items.\n"
        "To open the key after grading is finished: openssl enc -d -aes-256-cbc -pbkdf2 -in ANSWER_KEY.sealed -out answer_key.json   (asks for the passphrase), then sha256sum answer_key.json and compare with the line above.\n"
        "If the passphrase is lost the key can be rebuilt: rerun scripts/m28/build_blind_packet_b.py with the same seed; the plaintext digest will match.\n")
    print(f"{len(picked)} items; key digest {digest}")
    if generated: print(f"PASSPHRASE (shown once, not stored): {pw}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
