"""M25-E corpus sampling (deterministic). Real student turns from TutorMoments (CC BY 4.0) and simulated-student turns from MathDial (CC BY 4.0). Dev and test are student-disjoint (TutorMoments)
and problem-disjoint (MathDial: train->dev, test->test). Writes manifests with ids only plus a local (gitignored) text file; no record is redistributed by the repository."""
import hashlib, json, re, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT / "src"))
from edumas.bench import m24x as X
OUT = ROOT / "data/edupersonal/m25e"
h = lambda *a: hashlib.sha256("|".join(map(str, a)).encode()).hexdigest()
HASNUM = re.compile(r"\d|\b(?:zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred|thousand|half|quarter)\b", re.I)
ASCII = re.compile(r"^[\x00-\x7f’‘“”—…]*$")

def tutormoments():
    for line in open(ROOT / "data/raw/tutormoments/transcripts.jsonl"):
        t = json.loads(line); turns = t["turns"]; sid = t["session"].get("student_id") or t["transcript_id"]
        for i, u in enumerate(turns):
            if u["role"] != "Student": continue
            text = u["text"].strip(); words = len(text.split())
            if words < 1 or words > 60 or not ASCII.match(text) or "[" in text: continue
            ctx = [f"{x['role']}: {x['text'].strip()[:300]}" for x in turns[max(0, i - 3):i]]
            if not ctx: continue
            yield {"source": "tutormoments", "ref": f"{t['transcript_id']}#{u['turn_number']}", "group": sid, "context": ctx, "message": text, "words": words}

def pick(rows, n, key, per_group):
    rows = sorted(rows, key=lambda r: h(key, r["ref"])); out, used, seen = [], {}, set()
    for r in rows:
        norm = r["message"].lower()
        if used.get(r["group"], 0) >= per_group or norm in seen: continue
        used[r["group"]] = used.get(r["group"], 0) + 1; seen.add(norm); out.append(r)
        if len(out) == n: break
    assert len(out) == n, (key, len(out), n); return out

def main():
    tm = list(tutormoments())
    split_of = lambda r: "dev" if int(h("m25e-split", r["group"])[:8], 16) % 5 == 0 else "test"
    cases = []
    for split, n_num, n_txt in (("dev", 28, 12), ("test", 112, 48)):
        pool = [r for r in tm if split_of(r) == split]
        # strata: messages containing a number (attempt-rich) and other messages of >=3 words (intent-rich / negatives)
        a = pick([r for r in pool if HASNUM.search(r["message"])], n_num, f"{split}-num", 3)
        b = pick([r for r in pool if not HASNUM.search(r["message"]) and r["words"] >= 3], n_txt, f"{split}-txt", 3)
        cases += [{**r, "split": split, "stratum": "real_with_number"} for r in a] + [{**r, "split": split, "stratum": "real_no_number"} for r in b]
    for split, src, n in (("dev", "train", 20), ("test", "test", 60)):
        convs = X.load(src, 400, str(ROOT / "data/raw/mathdial")); rows = []
        for c in convs:
            rows.append({"source": "mathdial", "ref": c["cid"], "group": h(c["question"])[:12], "context": [f"Problem: {c['question']}"] + [t["text"][:300] for t in c["turns"][-2:]], "message": c["learner_message"], "words": len(c["learner_message"].split())})
        cases += [{**r, "split": split, "stratum": "simulated"} for r in pick([r for r in rows if r["words"] <= 80], n, f"md-{split}", 1)]
    for i, c in enumerate(cases): c["id"] = f"{c['split'][0]}{h('id', c['source'], c['ref'])[:8]}"
    assert len({c["id"] for c in cases}) == len(cases)
    cases.sort(key=lambda c: (c["split"], c["stratum"], c["id"]))
    (OUT / "local").mkdir(parents=True, exist_ok=True)
    (OUT / "local/cases.json").write_text(json.dumps(cases, indent=1, ensure_ascii=False))
    (OUT / "manifest.json").write_text(json.dumps([{k: c[k] for k in ("id", "split", "stratum", "source", "ref")} | {"message_sha256": h(c["message"])} for c in cases], indent=1) + "\n")
    from collections import Counter; print(Counter((c["split"], c["stratum"]) for c in cases))

if __name__ == "__main__": main()
