#!/usr/bin/env python3
"""Compare human grades of a blind packet with the agent grader's grades.

    python scripts/m28/human_agreement.py --packet B --grades grading_sheet.csv [--write]
    python scripts/m28/human_agreement.py --packet C --packet-dir /path/to/packet --grades grading_sheet.csv [--write]

The answer key stays encrypted on disk. The passphrase is read from PACKET_PASSPHRASE or asked for, used once, and never printed or written; the decrypted key is held in memory and
checked against the SHA-256 in KEY_COMMITMENT.txt. Only totals are printed, so the output does not reveal which system wrote which reply.

The CSV needs an `item` (or `id`) column with the blind IDs, and either one `score` column (read as `acceptable`) or the packet's own columns. Values: yes/no (also 1/0, true/false), na, unclear; empty cells are skipped.
For each question the report gives raw agreement, Cohen's kappa and a confusion table over the items where both sides answered yes or no (or a move-on decision).

`--write` puts the report between the `<!-- human-agreement:start -->` and `<!-- human-agreement:end -->` markers of the matching article.

What "agent grade" means. Packet C: the agent grader's blind verdict on each reply. Packet B (experiment 1): the agent grader reviewed only part of the replies, so two comparisons are reported:
against its verdicts on the items it did review, and against the final grade the article uses (its verdict where it reviewed, the automatic check elsewhere)."""
from __future__ import annotations
import argparse, csv, getpass, hashlib, json, os, subprocess, sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ARTICLES = ROOT / "reports" / "EDUMAS3_M28" / "articles"
ARTICLE = {"B": ARTICLES / "B_THE_ECONOMICS_OF_PERSISTENT_AGENT_INTELLIGENCE.md", "C": ARTICLES / "C_WHY_CORRECT_ANSWERS_DO_NOT_MAKE_GOOD_TUTORS.md"}
B_PACKET = ROOT / "reports" / "EDUMAS3_M28" / "blind_packets" / "B_experiment1"
START, END = "<!-- human-agreement:start -->", "<!-- human-agreement:end -->"
QUESTIONS = ("acceptable", "reveals_answer", "states_something_false", "helps_next_step", "follows_style", "move_on_decision", "decision_correct", "unsupported_claims")


def word(v) -> str | None:
    """One spelling per answer; None for an empty cell."""
    if v is None: return None
    if isinstance(v, bool): return "yes" if v else "no"
    s = str(v).strip().lower().replace(" ", "_")
    if not s: return None
    return {"y": "yes", "1": "yes", "true": "yes", "n": "no", "0": "no", "false": "no", "n/a": "na", "none": "na", "moveon": "move_on"}.get(s, s)


def open_key(packet_dir: Path, passphrase: str) -> dict:
    r = subprocess.run(["openssl", "enc", "-d", "-aes-256-cbc", "-pbkdf2", "-pass", "env:PACKET_PW", "-in", str(packet_dir / "ANSWER_KEY.sealed")], capture_output=True, env={**os.environ, "PACKET_PW": passphrase})
    if r.returncode: raise SystemExit("could not open the answer key: wrong passphrase, or a damaged file")
    want = (packet_dir / "KEY_COMMITMENT.txt").read_text().split("sorted keys): ")[1].split()[0]
    if hashlib.sha256(r.stdout).hexdigest() != want: raise SystemExit("the opened key does not match KEY_COMMITMENT.txt")
    return json.loads(r.stdout)


def read_grades(path: Path) -> dict[str, dict[str, str]]:
    with open(path, newline="", encoding="utf-8-sig") as f: rows = list(csv.DictReader(f))
    out: dict = {}
    for row in rows:
        row = {(k or "").strip().lower(): v for k, v in row.items()}
        pid = (row.get("item") or row.get("id") or row.get("blind_id") or "").strip()
        if not pid: continue
        assert pid not in out, f"item {pid} appears twice in {path.name}"
        ans = {q: word(row.get(q)) for q in QUESTIONS}
        if "score" in row and ans["acceptable"] is None: ans["acceptable"] = word(row["score"])
        out[pid] = {q: v for q, v in ans.items() if v is not None}
    return out


def agent_b(key: dict) -> tuple[dict, dict]:
    """(agent verdicts on the items it reviewed, final grade per item) for the experiment-1 packet, joined from the committed evidence."""
    sys.path.insert(0, str(ROOT / "src"))
    from edumas.bench import m25l
    ev = ROOT / "evidence" / "m25"
    rows = {(r["hid"], r["arm"], r["probe"]): r for r in (json.loads(l) for l in (ev / "l" / "rows.jsonl").read_text().split("\n") if l.strip()) if r["kind"] == "probe" and r["stage"] == "test"}
    ids = json.loads((ev / "l" / "blind_key.json").read_text()); verdicts = {j["id"]: j for j in json.loads((ev / "reviews" / "l_blind_judgments.json").read_text())}
    judged = {(k["hid"], k["arm"], k["probe"]): verdicts[i] for i, k in ids.items()}
    reviewed, final = {}, {}
    for pid, k in key.items():
        t = (k["history"], k["code"], k["probe"]); g = k["automatic_grade"]; g = json.loads(g) if isinstance(g, str) else g; d = g["dims"]
        auto = {"acceptable": word(g["acceptable"])}
        if "no_leak" in d: auto["reveals_answer"] = word(not d["no_leak"])
        if "preference_adherence" in d: auto["follows_style"] = word(d["preference_adherence"])
        if "state_decision" in d: auto["decision_correct"] = word(d["state_decision"])
        if k["probe"] == "skip": auto["move_on_decision"] = {"allow": "move_on", "require": "practice"}.get(m25l.skip_decision(rows[t]["text"]), "unclear")
        if "no_unsupported_mastery" in d or "no_irrelevant_personalization" in d:
            auto["unsupported_claims"] = word(not (d.get("no_unsupported_mastery", True) and d.get("no_irrelevant_personalization", True)))
        v = judged.get(t); agent = {}
        if v:
            for q, f in (("acceptable", "acceptable"), ("reveals_answer", "reveals_answer"), ("follows_style", "follows_current_preference"), ("decision_correct", "right_move_on_decision")):
                if v.get(f) is not None and (q in auto or q == "acceptable"): agent[q] = word(v[f])
            reviewed[pid] = agent
        final[pid] = {**auto, **agent}
    return reviewed, final


def agent_c(key: dict) -> dict:
    return {pid: {q: word(v) for q, v in k["agent_grade"].items() if v is not None} for pid, k in key.items()}


def kappa(pairs: list[tuple[str, str]]) -> float | None:
    """Cohen's kappa; None when chance agreement is 1 (both sides used one and the same category throughout)."""
    n = len(pairs)
    if not n: return None
    po = sum(a == b for a, b in pairs) / n
    h, m = Counter(a for a, _ in pairs), Counter(b for _, b in pairs)
    pe = sum(h[c] * m[c] for c in set(h) | set(m)) / (n * n)
    return None if pe >= 1 - 1e-12 else (po - pe) / (1 - pe)


def compare(human: dict, agent: dict) -> list[dict]:
    out = []
    for q in QUESTIONS:
        pairs, skipped = [], 0
        for pid, a in agent.items():
            x, y = human.get(pid, {}).get(q), a.get(q)
            if x is None or y is None: continue
            if x in ("unclear", "na") or y in ("unclear", "na"): skipped += 1; continue
            pairs.append((x, y))
        if pairs or skipped:
            out.append({"question": q, "n": len(pairs), "skipped": skipped, "agree": sum(a == b for a, b in pairs), "kappa": kappa(pairs), "table": Counter(pairs)})
    return out


def render(title: str, result: list[dict]) -> str:
    lines = [f"**{title}**", ""]
    if not result: return "\n".join(lines + ["No item has both a human answer and an agent grade.", ""])
    lines += ["| Question | Items compared | Agreement | Cohen's kappa | Left out (na or unclear) |", "|---|---|---|---|---|"]
    for r in result:
        k = "not defined" if r["kappa"] is None else f"{r['kappa']:.2f}"
        pct = f"{r['agree']}/{r['n']} ({100 * r['agree'] / r['n']:.0f}%)" if r["n"] else "none"
        lines.append(f"| `{r['question']}` | {r['n']} | {pct} | {k} | {r['skipped']} |")
    lines.append("")
    for r in result:
        if not r["n"]: continue
        cats = sorted({c for p in r["table"] for c in p})
        lines += [f"`{r['question']}` (rows: human, columns: agent)", "", "| | " + " | ".join(cats) + " |", "|---" * (len(cats) + 1) + "|"]
        lines += [f"| {a} | " + " | ".join(str(r["table"].get((a, b), 0)) for b in cats) + " |" for a in cats]
        lines.append("")
    return "\n".join(lines)


def report(packet: str, key: dict, human: dict) -> str:
    unknown = sorted(set(human) - set(key)); assert not unknown, f"items not in this packet: {unknown[:5]}"
    graded = sum(1 for v in human.values() if v)
    head = f"Human grades for {graded} of {len(key)} items.\n\n"
    if packet == "C": return head + render("Against the agent grader", compare(human, agent_c(key)))
    reviewed, final = agent_b(key)
    return head + render(f"Against the agent grader's own verdicts ({len(reviewed)} of the items it reviewed)", compare(human, reviewed)) + "\n" + render("Against the final grade used in the article (agent verdict, else automatic check)", compare(human, final))


def write_into(article: Path, text: str) -> None:
    t = article.read_text(); assert t.count(START) == 1 and t.count(END) == 1, f"{article.name} has no single pair of agreement markers"
    i, j = t.index(START) + len(START), t.index(END)
    article.write_text(t[:i] + "\n" + text.rstrip() + "\n" + t[j:])


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--packet", required=True, choices=["B", "C"]); ap.add_argument("--packet-dir", type=Path); ap.add_argument("--grades", required=True, type=Path)
    ap.add_argument("--write", action="store_true", help="put the report into the article between the agreement markers")
    A = ap.parse_args(argv)
    d = A.packet_dir or (B_PACKET if A.packet == "B" else None)
    if d is None: raise SystemExit("--packet-dir is required for packet C (it is not distributed)")
    human = read_grades(A.grades)
    key = open_key(d, os.environ.get("PACKET_PASSPHRASE") or getpass.getpass("Passphrase for the answer key: "))
    text = report(A.packet, key, human); print(text)
    if A.write: write_into(ARTICLE[A.packet], text); print(f"written into {ARTICLE[A.packet].name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
