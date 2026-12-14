"""Phase runner / resume helper. Prints (or runs with --execute) the exact commands per phase.
Live phases consume the global ledger in data/ledger.json (500 attempts / 300k tokens by default)."""
import subprocess, sys
PHASES = {
 "A": [".venv/bin/python -m pytest -q tests"],
 "data": [".venv/bin/python scripts/prepare_data.py"],
 "knowledge": [".venv/bin/python scripts/seed_knowledge.py"],
 "B_demo": ["EDUMAS_STATE_BACKEND=sqlite .venv/bin/python scripts/run_demo.py direct hint"],
 "C_faults": [".venv/bin/python scripts/fault_eval.py --run-id fault_repro --scenarios late_invalidation:solver,wrong_arith:solver,malformed:diagnostic,leak:teaching --control"],
 "E_dev": [".venv/bin/python scripts/evaluate.py --set dev --configs B0,B2,E2 --n 8 --run-id dev_repro"],
 "E_frozen": [".venv/bin/python scripts/evaluate.py --set frozen --configs B0,B1,B2,E2 --n 24 --run-id frozen_run1   # NOT RUN in the 2026-11-26 session (token cap)"],
}
if __name__ == "__main__":
    sel = [a for a in sys.argv[1:] if not a.startswith("--")] or list(PHASES)
    for p in sel:
        for c in PHASES[p]:
            print(f"[{p}] {c}")
            if "--execute" in sys.argv and "NOT RUN" not in c:
                subprocess.run(c, shell=True, check=False)
    print(open("data/ledger.json").read())
