"""Embed the reference library once with the local embedding server (read-only use of a shared service). Charged to M27-K, which the brief says carries indexing costs.
    PYTHONPATH=src:.deps-m24 .venv/bin/python scripts/m27/embed_corpus.py"""
from __future__ import annotations
import sys, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts" / "m27")]
import numpy as np
from edumas.config import Config
from edumas.edu import academic as A
from meter import Meter

cfg = Config.load(); lib = A.Library(vectors=Path("/nonexistent")); m = Meter("K")
assert lib, "build the library first"
assert not A.VECTORS.exists(), "vectors already built; delete the file deliberately to re-embed"
t0 = time.time(); out = []; B = 16
for i in range(0, len(lib.passages), B):
    texts = [f"{p['chapter']} - {p['section']}\n{A.trim(p['text'], 220)}" for p in lib.passages[i:i + B]]
    v = A.embed(texts, cfg.embed_base_url, cfg.embed_model, meter=m.encoder, timeout=60)
    assert v is not None, "embedding server failed"
    out.append(v)
V = np.vstack(out)
np.savez(A.VECTORS, vectors=V, version=np.array(lib.version))
print({"passages": len(V), "dim": V.shape[1], "seconds": round(time.time() - t0, 1), "meter": m.read()})
