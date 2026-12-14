"""M27 resource ceilings (owner brief section 18). One directory of counters per campaign; every charge is written to disk BEFORE the request it pays for. Never refunded."""
from __future__ import annotations
import fcntl, json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BOOKS = ROOT / "results" / "m27" / "meters"
CEIL = {
    "D": {"offers": 40, "starts": 160, "tokens": 240_000, "encoder_requests": 128, "encoder_tokens": 32_000, "interactions": 400},
    "K": {"offers": 210, "scored": 180, "setup": 30, "starts": 630, "tokens": 945_000, "encoder_requests": 4096, "encoder_tokens": 1_228_800, "interactions": 600},
    "V": {"offers": 360, "scored": 320, "setup": 40, "starts": 1440, "tokens": 2_160_000, "encoder_requests": 2048, "encoder_tokens": 614_400, "interactions": 800},
    "I": {"offers": 270, "scored": 180, "setup": 90, "starts": 1080, "tokens": 1_620_000, "encoder_requests": 4096, "encoder_tokens": 1_228_800, "interactions": 4000},
    "R": {"offers": 20, "starts": 80, "tokens": 120_000, "encoder_requests": 128, "encoder_tokens": 32_000, "interactions": 100},
}


class Meter:
    def __init__(self, campaign: str, root: Path = BOOKS):
        self.c = campaign; self.ceil = CEIL[campaign]; self.dir = root / campaign; self.dir.mkdir(parents=True, exist_ok=True); self.path = self.dir / "meter.json"

    def read(self) -> dict:
        return json.loads(self.path.read_text()) if self.path.exists() else {k: 0 for k in self.ceil}

    def take(self, **amounts):
        with open(self.dir / "meter.lock", "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            s = self.read()
            over = {k: (s.get(k, 0), v) for k, v in amounts.items() if k in self.ceil and s.get(k, 0) + v > self.ceil[k]}
            if over: raise SystemExit(f"M27-{self.c} ceiling reached: {over}")
            for k, v in amounts.items(): s[k] = s.get(k, 0) + v
            self.path.write_text(json.dumps(s, sort_keys=True))

    def encoder(self, n_texts: int, n_chars: int):
        """One encoder request; input tokens are committed at one per three characters (above the usual one per four)."""
        self.take(encoder_requests=1, encoder_tokens=n_chars // 3 + n_texts)
