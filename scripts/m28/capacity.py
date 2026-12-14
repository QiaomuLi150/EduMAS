"""M28 capacity model. MEASURED inputs come from committed evidence; ASSUMED inputs are named and varied. Writes evidence/m28/capacity.json and prints the tables used in PRODUCTION_CAPACITY_AND_SCALABILITY.md.

    capacity.py [rows.jsonl]      (default: the M27 comparison's per-turn trace, arm B0; the JSON records the numbers, so the file is not needed to read them)"""
from __future__ import annotations
import json, statistics, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "evidence" / "m28" / "capacity.json"

# what one registered learner is assumed to do: (share active on a day, tutor turns per active learner per day, share of the day's turns in the peak hour)
SCENARIOS = {"light": (0.10, 10, 0.10), "expected": (0.20, 20, 0.15), "exam_week": (0.50, 40, 0.20)}
TARGET_UTILISATION = 0.7      # assumed: leave room for bursts inside the peak hour


def trace(path: Path) -> dict:
    rows = [r for r in map(json.loads, path.read_text().splitlines()) if r.get("kind") == "offer" and r.get("arm") == "B0"]
    q = lambda k, p: sorted(r[k] for r in rows)[max(0, int(p * len(rows)) - 1)]
    return {"turns": len(rows), "source": "M27 experiment C, arm B0, Qwen/Qwen3.8-27B-INT4, serial",
            **{k: {"mean": round(statistics.mean(r[k] for r in rows), 2), "p50": statistics.median(r[k] for r in rows), "p95": q(k, .95)} for k in ("calls", "prompt_tokens", "completion_tokens", "wall_s")}}


def model(t: dict) -> dict:
    S, pt, ct = t["wall_s"]["mean"], t["prompt_tokens"]["mean"], t["completion_tokens"]["mean"]
    out = {}
    for name, (active, turns, peak) in SCENARIOS.items():
        for n in (1_000, 10_000, 100_000):
            daily = n * active * turns; rate = daily * peak / 3600
            out[f"{name}:{n}"] = {"registered": n, "active_per_day": int(n * active), "turns_per_day": int(daily), "peak_turns_per_s": round(rate, 3),
                                  "turns_in_flight_at_peak": round(rate * S, 1), "serial_slots_needed": round(rate * S / TARGET_UTILISATION, 1),
                                  "peak_prompt_tokens_per_s": int(rate * pt), "peak_completion_tokens_per_s": int(rate * ct), "tokens_per_day_millions": round(daily * (pt + ct) / 1e6, 1),
                                  "database_share_of_measured_peak": round(rate / 90.2, 3), "observations_gb_after_100_turns_each": round(n * 100 * 289e6 / (10_000 * 100) / 1e9, 2)}
    return out


def main():
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "results/m27/i/live/rows.jsonl"
    t = trace(path) if path.exists() else json.loads(OUT.read_text())["measured_trace"]
    res = {"measured_trace": t, "assumed": {"scenarios": SCENARIOS, "target_utilisation": TARGET_UTILISATION}, "results": model(t)}
    OUT.write_text(json.dumps(res, indent=1))
    print(json.dumps(t, indent=1))
    for k, v in res["results"].items(): print(k, v)


if __name__ == "__main__":
    main()
