"""Re-run every M28 analysis on the COMMITTED evidence and compare its output with the committed analysis.json of that round.

    python scripts/m28/reproduce_analyses.py [--only k,l]

Per round: REPRODUCED (the output equals the committed analysis), DIFFERENT (it does not: exit status 1) or SKIPPED with the reason (an input is not in this copy, or the analysis needs a public benchmark file that is not distributed).
Rounds K to O and the final defect check rebuild their case list from the reviewer's message files where those exist, and otherwise from evidence/m28/<round>/cases.json (labels only, no message text).
It reads files, calls no model and writes nothing. It shows that the numbers in the reports follow from the recorded rows and judgments; it does not show that the judgments were right, and it cannot rerun the reviewer."""
from __future__ import annotations
import json, subprocess, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
BENCH = "data/raw/mrbench/MRBench_V2.json"       # public benchmark file (not distributed); analyses I and P rebuild their case lists from it
# round: (analyzer, rows, judgments or None, blind key or None, extra files it needs)
ROUNDS = {"i": ("analyze_i.py", "rows_redacted.jsonl", "judgments.json", "blind_key.json", [BENCH]),
          "k": ("analyze_k.py", "rows.jsonl", "judgments.json", "blind_key.json", []),
          "l": ("analyze_l.py", "rows.jsonl", "judgments.json", "blind_key.json", []),
          "m": ("analyze_m.py", "rows.jsonl", "judgments.json", "blind_key.json", []),
          "n": ("analyze_n.py", "rows.jsonl", "judgments.json", "blind_key.json", []),
          "o": ("analyze_o.py", "rows.jsonl", "judgments.json", "blind_key.json", []),
          "p": ("analyze_p.py", "rows_redacted.jsonl", "judgments_redacted.json", "blind_key.json", [BENCH]),
          "fd": ("analyze_fd.py", "rows.jsonl", None, None, []),
          "q": ("analyze_q.py", "rows.jsonl", "judgments.json", "blind_key.json", [])}


def reproduce(name: str, root: Path = ROOT) -> tuple[str, str]:
    script, rows, judg, key, needs = ROUNDS[name]; d = root / "evidence" / "m28" / name
    inputs = [d / f for f in (rows, judg, key, "analysis.json") if f]
    missing = [str(p.relative_to(root)) for p in inputs + [root / n for n in needs] if not p.exists()]
    if missing: return "SKIPPED", "not in this copy: " + ", ".join(missing)
    r = subprocess.run([sys.executable, str(root / "scripts" / "m28" / script), *[str(p) for p in inputs[:-1]]], capture_output=True, text=True, cwd=root)
    if r.returncode:
        last = r.stderr.strip().splitlines()[-1][:200] if r.stderr.strip() else "no message"
        return ("SKIPPED", "a file it reads is not in this copy: " + last) if "FileNotFoundError" in r.stderr else ("DIFFERENT", "the analyzer failed: " + last)
    return ("REPRODUCED", "") if json.loads(r.stdout) == json.loads((d / "analysis.json").read_text()) else ("DIFFERENT", "output differs from evidence/m28/%s/analysis.json" % name)


def main() -> int:
    only = sys.argv[sys.argv.index("--only") + 1].split(",") if "--only" in sys.argv else list(ROUNDS)
    bad = 0
    for n in only:
        status, why = reproduce(n); bad += status == "DIFFERENT"; print(f"{n:>3}  {status:<10} {why}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
