"""Validate graph, build the dedicated Qdrant collection, verify alignment and a sample retrieval."""
import asyncio, json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT / "src"))
from edumas.config import Config
from edumas.inference import LLM, Ledger
from edumas.knowledge import Graph, QdrantIndex

async def main():
    cfg = Config.load(); g = Graph()
    llm = LLM(cfg, Ledger(ROOT / "data/ledger_embed.json", 10**6, 10**9))   # embeddings are not generative attempts
    idx = QdrantIndex(cfg.qdrant_url, llm, g)
    info = await idx.build()
    qs = ["a ball falls from a tower, how long until it lands", "I forgot to multiply the 3 by the -4 inside the bracket", "resistor and battery voltage"]
    samples = {q: await idx.search(q, 3) for q in qs}
    rep = {**info, "samples": samples, "alias_vs_qdrant": {q: g.lookup_alias(q) for q in qs}}
    (ROOT / "data/qdrant_manifest.json").write_text(json.dumps(rep, indent=1)); print(json.dumps(rep, indent=1))
    await llm.aclose()
asyncio.run(main())
