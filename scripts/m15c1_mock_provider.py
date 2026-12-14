#!/usr/bin/env python
"""M15-C.1 scripted OpenAI-compatible provider as a SEPARATE PROCESS (chat, embeddings, tokenize, models) with fault control. Never a live model.
  m15c1_mock_provider.py --port P
Control: POST /_ctl {"block_gen_at": N|null, "release": true, "fail_first": n}   GET /_stats"""
import argparse, asyncio, json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]
import httpx, uvicorn
from fastapi import FastAPI, Request, Response
from m15b1_support import Wire

app = FastAPI(); W = Wire()


@app.get("/v1/models")
async def models(): return {"data": [{"id": "scripted"}]}


@app.post("/tokenize")
async def tokenize(request: Request):
    b = await request.json(); txt = " ".join(m["content"] for m in b.get("messages", [])) + (b.get("prompt") or ""); return {"count": max(1, len(txt.split()) * 2)}


@app.post("/_ctl")
async def ctl(request: Request):
    b = await request.json()
    if "block_gen_at" in b: W.block_gen_at = (W.n_gen + b["block_gen_at"]) if b["block_gen_at"] else None
    if b.get("release"): W.gate.set(); W.gate = asyncio.Event(); W.block_gen_at = None
    if "fail_first" in b: W.fail_first = W.n_gen + b["fail_first"] if b["fail_first"] else 0
    return {"ok": True}


@app.get("/_stats")
async def stats(): return {"gen": W.n_gen, "enc": W.n_enc, "peak": W.peak}


@app.post("/v1/chat/completions")
@app.post("/v1/embeddings")
async def serve(request: Request):
    body = await request.body(); req = httpx.Request("POST", "http://p" + request.url.path, content=body); r = await W(req)
    return Response(content=r.content, status_code=r.status_code, media_type="application/json")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--port", type=int, required=True); a = ap.parse_args(); uvicorn.run(app, host="127.0.0.1", port=a.port, log_level="error")
