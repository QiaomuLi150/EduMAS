"""Scan tracked files for what must not be in a public copy: benchmark text, textbook text, secrets, machine-specific paths, private records.
    release_scan.py [DIRECTORY]      without an argument: the files git tracks. With one: every file under it (used on the finished export).
Prints findings by category as file names and counts; never prints the secret or the protected text itself."""
from __future__ import annotations
import json, re, subprocess, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
N = 10
words = lambda t: re.findall(r"[a-z0-9]+", t.lower())


def grams(t):
    w = words(t); return {" ".join(w[i:i + N]) for i in range(len(w) - N + 1)}


def protected_text() -> dict[str, set]:
    """10-word sequences from the local benchmark files and the textbook library (present only on the development machine)."""
    out = {"scibench": set(), "mathdial_mrbench": set(), "textbook": set()}
    raw = ROOT / "data" / "raw"
    for f in (raw / "scibench").glob("*.json"):
        for x in json.loads(f.read_text()):
            if isinstance(x, dict): out["scibench"] |= grams(str(x.get("problem_text", "")))
    for f in (raw / "mrbench").glob("*.json"):
        for x in json.loads(f.read_text()): out["mathdial_mrbench"] |= grams(str(x.get("conversation_history", "")).replace("\xa0", " "))
    for f in (raw / "mathdial").glob("*.jsonl"):
        for line in f.read_text().splitlines():
            x = json.loads(line); out["mathdial_mrbench"] |= grams(str(x.get("question", "")) + " " + str(x.get("conversation", "")))
    p = ROOT / "data" / "corpus" / "passages_v1.jsonl"
    if p.exists():
        for line in p.read_text().splitlines(): out["textbook"] |= grams(json.loads(line)["text"])
    return out


SECRET = re.compile(r"postgres(?:ql)?://[^:/\s]+:(?!\$|\{|<|password|secret|example|change)[^@\s\"']{8,}@|\bsk-[A-Za-z0-9]{20,}|\bghp_[A-Za-z0-9]{20,}|-----BEGIN [A-Z ]*PRIVATE KEY-----|(?i:(?:api[_-]?key|password|token|secret)\s*[=:]\s*[\"'][A-Za-z0-9_\-]{24,}[\"'])")
HOME = re.compile(r"/mnt/bst/|/home/[a-z][a-z0-9_-]+/")
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@(?!example\.|anthropic\.com)[A-Za-z0-9-]+\.(?:com|edu|org|net)\b")


def scan(files: list[tuple[str, Path]]) -> dict:
    bank = protected_text(); found: dict = {k: [] for k in ("scibench", "mathdial_mrbench", "textbook", "secret", "machine_path", "email", "database_file")}
    for name, path in files:
        if not path.is_file(): continue
        if path.suffix in (".sqlite", ".db", ".sqlite3"): found["database_file"].append([name, 1]); continue
        if path.stat().st_size > 20_000_000: continue
        try: text = path.read_text()
        except (UnicodeDecodeError, OSError): continue
        g = grams(text)
        for k, s in bank.items():
            n = len(g & s)
            if n >= 3: found[k].append([name, n])      # three shared 10-word sequences: not a coincidence
        for k, rx in (("secret", SECRET), ("machine_path", HOME), ("email", EMAIL)):
            n = len(rx.findall(text))
            if n: found[k].append([name, n])
    return found


def main():
    if len(sys.argv) > 1:
        base = Path(sys.argv[1]); files = [(str(p.relative_to(base)), p) for p in base.rglob("*") if p.is_file() and ".git" not in p.parts]
    else:
        names = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.splitlines()
        files = [(n, ROOT / n) for n in names]
    found = scan(files)
    print(json.dumps({"files_scanned": len(files), "findings": {k: {"files": len(v), "examples": sorted(v, key=lambda x: -x[1])[:12]} for k, v in found.items()}}, indent=1))


if __name__ == "__main__":
    main()
