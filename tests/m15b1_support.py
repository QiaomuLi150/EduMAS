"""Shared fixtures for M15-B.1 tests: API stack with a REAL inference path (httpx.MockTransport provider), tickets, auth, deterministic embedding fixture."""
import hashlib, json, math, re, time
import httpx


def det_embed(text: str, dim: int = 32) -> list[float]:
    """Deterministic bag-of-words hashing embedding (cosine similarity tracks word overlap). Fixture only."""
    v = [0.0] * dim
    for w in re.findall(r"[a-z0-9]+", text.lower()):
        h = int(hashlib.sha256(w.encode()).hexdigest()[:8], 16); v[h % dim] += 1.0
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / n for x in v]


class Wire:
    """Scripted OpenAI-compatible provider (generation + embeddings + tokenizer) that records every request, concurrency and can fail/block on schedule."""
    def __init__(self, base=None):
        import asyncio
        from m14c_provider import Provider
        self.base = base or Provider(); self.log = []; self.inflight = 0; self.peak = 0; self.fail_first = 0; self.block_gen_at = None; self.gate = asyncio.Event(); self.n_gen = 0; self.n_enc = 0; self.enc_usage = None      # M15-MEM: optional texts -> usage dict (a server that reports prompt tokens)
    async def __call__(self, request):
        import asyncio
        body = json.loads(request.content) if request.content else {}
        self.inflight += 1; self.peak = max(self.peak, self.inflight)
        try:
            if request.url.path.endswith("embeddings"):
                self.n_enc += 1; self.log.append(("enc", body)); texts = body["input"] if isinstance(body["input"], list) else [body["input"]]
                return httpx.Response(200, json={"data": [{"embedding": det_embed(t)} for t in texts], "usage": self.enc_usage(texts) if self.enc_usage else {"total_tokens": 3}})
            self.n_gen += 1; self.log.append(("gen", body))
            if self.fail_first and self.n_gen <= self.fail_first: return httpx.Response(503, json={"error": "pressure"})
            if self.block_gen_at and self.n_gen == self.block_gen_at: await self.gate.wait()
            await asyncio.sleep(0.01)
            return await self.base(request)
        finally: self.inflight -= 1
