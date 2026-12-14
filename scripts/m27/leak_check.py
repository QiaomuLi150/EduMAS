"""Corpus / test leakage: does any test question (or a long stretch of it) occur in the reference library? Compares word 8-grams. Writes evidence/m27/leak_check.json."""
from __future__ import annotations
import json, re, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT / "src"))
from edumas.bench import m25g, m26i, m27k, m27v
from edumas.edu.curriculum import Curriculum

N = 8
words = lambda t: re.findall(r"[a-z0-9]+", t.lower())
grams = lambda t: {tuple(w[i:i + N]) for w in [words(t)] for i in range(len(w) - N + 1)}
corpus = set()
passages = [json.loads(l) for l in (ROOT / "data/corpus/passages_v1.jsonl").read_text().splitlines()]
for p in passages: corpus |= grams(p["text"])
sets = {"scibench_all": [x["text"] for x in m26i.scibench_pool()], "mrbench_all": [c["task"].problem for c in m25g.mrbench_tasks()],
        "experiment_A": [c["message"] for c in m27k.TEST], "experiment_B": [c["message"] for c in m27v.build("test")],
        "exercise_bank": [i.prompt for i in Curriculum.multi().items.values()]}
out = {"ngram": N, "library_passages": len(passages)}
for name, texts in sets.items():
    hits = [t[:100] for t in texts if grams(t) & corpus]
    out[name] = {"texts": len(texts), "sharing_an_8gram": len(hits), "examples": hits[:3]}
(ROOT / "evidence/m27").mkdir(parents=True, exist_ok=True)
(ROOT / "evidence/m27/leak_check.json").write_text(json.dumps(out, indent=1))
print(json.dumps(out, indent=1))
