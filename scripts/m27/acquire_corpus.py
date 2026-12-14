"""Download the three openly licensed source books used by the M27 reference library, pinned by version and SHA-256.
Files go to data/raw/corpus/ (git-ignored). Nothing here runs downloaded code. OpenStax books are deliberately NOT used: their prefaces forbid ingestion into
large language models or generative AI offerings without written permission (checked 2026-12-11).

    python scripts/m27/acquire_corpus.py            # download what is missing, verify every hash
"""
from __future__ import annotations
import hashlib, sys, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "raw" / "corpus"
UA = {"User-Agent": "course-source-fetcher/1.0"}
HEFFERON = "https://gitlab.com/jim.hefferon/linear-algebra/-/raw/18ef721b76c6ac91c325dee3a62a2226d396dd0d/src/"

FILES = {
    "fund_src/fund_304a4b72.zip": ("https://bitbucket.org/ben-crowell/fundamentals-of-calculus/get/304a4b72dc19267ef6bf046fa2f488cc8233157e.zip", "cae1a381e8609e217c092b648581abcb885422b426e7df4d4bd3d25f09c4d38f"),
    "lm_src/lm.tar.gz": ("https://archive.org/download/light_and_matter_source_code/lm.tar.gz", "34231d81b8654b1d753575fd75060178fa31b0b7cd1995129504d2eb41bcd1c4"),
    "hefferon/gr1.tex": (HEFFERON + "gr/gr1.tex", "2ab9e5e2ff4ee549aaf73ff0ad6f4871bea42003fc39bbc30e560681fd6aed5a"),
    "hefferon/gr2.tex": (HEFFERON + "gr/gr2.tex", "8f99ae5173a47d3c412f854cb706f39cb3e69529487b2bbc6fe727c45316a1b0"),
    "hefferon/vs1.tex": (HEFFERON + "vs/vs1.tex", "d7b83def8532ee79706496b1a601f2ccf2f6c4d25231677aecd36b14cfae395d"),
    "hefferon/vs2.tex": (HEFFERON + "vs/vs2.tex", "93aefd3ba5b31e702497e48ccc7103808e3cfaf06ca4ff3aa05ad7888d44f974"),
    "hefferon/map3.tex": (HEFFERON + "map/map3.tex", "ff48452823dd8a60988ab3067fa96c2a6955d010f0ce1a7c38d30e392c83ff85"),
    "hefferon/det1.tex": (HEFFERON + "det/det1.tex", "31b022b953c83e65f2939c546219ec18872a42bc783bc1742e57548d129ac80e"),
    "hefferon/map4.tex": (HEFFERON + "map/map4.tex", None),
}


def sha(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""): h.update(b)
    return h.hexdigest()


def main() -> int:
    bad = 0
    for rel, (url, want) in FILES.items():
        p = RAW / rel; p.parent.mkdir(parents=True, exist_ok=True)
        if not p.exists():
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=600) as r: p.write_bytes(r.read())
        got = sha(p); ok = want is None or got == want
        bad += not ok
        print(f"{'ok ' if ok else 'BAD'} {rel} {got}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
