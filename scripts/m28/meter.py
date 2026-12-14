"""M28 resource ceilings (owner brief section 13). One directory of counters per campaign; every charge is written to disk BEFORE the request it pays for. Never refunded."""
from __future__ import annotations
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("m27_meter", ROOT / "scripts" / "m27" / "meter.py"); _m27 = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(_m27)

BOOKS = ROOT / "results" / "m28" / "meters"
CEIL = {
    "D": {"offers": 24, "starts": 96, "tokens": 144_000, "encoder_requests": 128, "encoder_tokens": 32_000, "interactions": 400},
    "P": {"offers": 200, "scored": 160, "setup": 40, "starts": 800, "tokens": 1_200_000, "encoder_requests": 2048, "encoder_tokens": 614_400, "interactions": 1800},
    "I": {"offers": 480, "scored": 400, "setup": 80, "starts": 1920, "tokens": 2_880_000, "encoder_requests": 4096, "encoder_tokens": 1_228_800, "interactions": 5000},
    "K": {"offers": 200, "scored": 160, "setup": 40, "starts": 400, "tokens": 600_000, "encoder_requests": 1707, "encoder_tokens": 512_000, "interactions": 2083},      # M28.1
    "L": {"offers": 200, "scored": 160, "setup": 40, "starts": 400, "tokens": 600_000, "encoder_requests": 1707, "encoder_tokens": 512_000, "interactions": 2083},      # M28.1b
    "M": {"offers": 200, "scored": 160, "setup": 40, "starts": 400, "tokens": 600_000, "encoder_requests": 1707, "encoder_tokens": 512_000, "interactions": 2083},      # M28.1c
    "R": {"offers": 20, "starts": 80, "tokens": 120_000, "encoder_requests": 128, "encoder_tokens": 32_000, "interactions": 100},
    # M28-F closure (owner brief section 12). FRESH campaign names: the M28 campaigns D and R above are spent, and their books must never be continued.
    "FD": {"offers": 12, "starts": 48, "tokens": 72_000, "encoder_requests": 64, "encoder_tokens": 16_000, "interactions": 200},                                                                              # targeted diagnostics
    "FQ": {"offers": 100, "scored": 80, "setup": 20, "starts": 400, "tokens": 600_000, "encoder_requests": 512, "encoder_tokens": 153_600, "interactions": 600},                                     # final defect confirmation
    "FR": {"offers": 24, "starts": 96, "tokens": 144_000, "encoder_requests": 128, "encoder_tokens": 32_000, "interactions": 200},                                                                            # exact-candidate browser and recovery
}
assert {k: sum(CEIL[c][k] for c in ("FD", "FQ", "FR")) for k in ("offers", "starts", "tokens", "encoder_requests", "encoder_tokens", "interactions")} == {"offers": 136, "starts": 544, "tokens": 816_000, "encoder_requests": 704, "encoder_tokens": 201_600, "interactions": 1000}, "the M28-F ceilings must add up to the owner's combined ceilings"
AUTHORIZATION = ROOT / "reports" / "EDUMAS3_M28" / "OWNER_AUTHORIZATION.md"
AUTHORIZATION_K = ROOT / "reports" / "EDUMAS3_M28" / "OWNER_AUTHORIZATION_M281.md"
AUTHORIZATION_L = ROOT / "reports" / "EDUMAS3_M28" / "OWNER_AUTHORIZATION_M281B.md"
AUTHORIZATION_M = ROOT / "reports" / "EDUMAS3_M28" / "OWNER_AUTHORIZATION_M281C.md"      # written only after the owner confirms the budget; live runners refuse without it
AUTHORIZATION_F = ROOT / "reports" / "EDUMAS3_M28" / "OWNER_AUTHORIZATION_M28F.md"      # M28-F: one file for FD, FQ and FR; written only after the owner approves the budget in their own words


class Meter(_m27.Meter):
    def __init__(self, campaign: str, root: Path = BOOKS):
        self.c = campaign; self.ceil = CEIL[campaign]; self.dir = root / campaign; self.dir.mkdir(parents=True, exist_ok=True); self.path = self.dir / "meter.json"
