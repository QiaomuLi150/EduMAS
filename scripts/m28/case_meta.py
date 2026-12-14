"""Write evidence/m28/<round>/cases.json: each round's cases with their group and the few `check` keys the analyses read, and NO message text.

    python scripts/m28/case_meta.py [k l m n o fd q]        (development machine only: it reads the reviewer's message files)

The analyses (scripts/m28/analyze_*.py) rebuild their case list from the reviewer's message files. Those files are not distributed, so a copy without them reads these tables instead
(`analyze_i.case_table`). The cases keep the builder's order (the bootstrap intervals of the analyses depend on it). The writer refuses to write a file that contains any message of the round, and it refuses a case whose `check` value is not a short label."""
from __future__ import annotations
import json, re, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts" / "m28")]
from analyze_i import CASE_META_KEYS
from edumas.bench import m28k, m28l, m28m, m28n, m28o, m28q

ROUNDS = {"k": (m28k, "build"), "l": (m28l, "build"), "m": (m28m, "build"), "n": (m28n, "build"), "o": (m28o, "build"), "fd": (m28q, "build_diag"), "q": (m28q, "build")}
words = lambda s: re.findall(r"[a-z0-9']+", str(s).lower())


def table(name: str) -> dict:
    mod, fn = ROUNDS[name]; cases = getattr(mod, fn)()[0]
    out = {c["cid"]: {"group": c["group"], "check": {k: v for k, v in (c.get("check") or {}).items() if k in CASE_META_KEYS}} for c in cases}
    text = json.dumps(out); texts = [c["message"] for c in cases if isinstance(c.get("message"), str) and len(words(c["message"])) >= 4]
    for c in cases:
        for k, v in (c.get("check") or {}).items():
            if k in CASE_META_KEYS: assert isinstance(v, (bool, str, type(None))) and not (isinstance(v, str) and len(words(v)) > 3), f"{name} {c['cid']}: check[{k}] is not a label"
    assert not any(m in text for m in texts), f"{name}: a message of the round is in the table"
    return out


def main() -> int:
    for name in (sys.argv[1:] or [n for n in ROUNDS if n != "q"]):
        t = table(name); path = ROOT / "evidence" / "m28" / name / "cases.json"; path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(t, indent=1) + "\n"); print(f"{name}: {len(t)} cases -> {path.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
