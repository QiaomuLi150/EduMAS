#!/usr/bin/env python
"""M15-C.1 INDEPENDENT capture relay (operator component): a reverse proxy between the application and the provider that appends one JSONL line per request START (fsync'd BEFORE forwarding) and one per END
(status, usage tokens), so a request that never answers is visible as a start without an end (an unknown outcome). It never reads the application's own telemetry.
  m15c1_relay.py --port P --upstream http://127.0.0.1:Q --capture FILE"""
import argparse, json, os, time
import httpx, uvicorn
from fastapi import FastAPI, Request, Response

app = FastAPI(); CFG = {}


def log_body(rec):
    """Optional full request/response bodies (evaluation inputs are authored synthetic tasks): one append-only JSONL line per generation/encoder request, joined to the capture line by `id`."""
    if not CFG.get("bodies"): return
    fd = os.open(CFG["bodies"], os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o644)
    try: os.write(fd, (json.dumps(rec, sort_keys=True) + "\n").encode()); os.fsync(fd)
    finally: os.close(fd)


def log(rec):
    fd = os.open(CFG["capture"], os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o644)
    try: os.write(fd, (json.dumps(rec, sort_keys=True) + "\n").encode()); os.fsync(fd)
    finally: os.close(fd)


@app.api_route("/{path:path}", methods=["GET", "POST"])
async def proxy(path: str, request: Request):
    kind = "gen" if path.endswith("chat/completions") else "enc" if path.endswith("embeddings") else "tok" if path.endswith("tokenize") else "other"; body = await request.body(); rid = f"{time.time_ns()}"
    if kind in ("gen", "enc"): log({"kind": kind, "phase": "start", "t": time.time(), "id": rid, "bytes": len(body)}); log_body({"id": rid, "kind": kind, "phase": "request", "path": path, "body": body.decode("utf-8", "replace")})
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(600.0, connect=5.0)) as c: r = await c.request(request.method, CFG["upstream"] + "/" + path, content=body, headers={"content-type": "application/json", **({"authorization": request.headers["authorization"]} if request.headers.get("authorization") else {})})
    except Exception as e:
        if kind in ("gen", "enc"): log({"kind": kind, "phase": "end", "t": time.time(), "id": rid, "status": 0, "error": type(e).__name__, "tokens": 0}); log_body({"id": rid, "kind": kind, "phase": "response", "status": 0, "error": type(e).__name__})
        return Response(status_code=502)
    if kind in ("gen", "enc"):
        tok = 0
        try: tok = r.json().get("usage", {}).get("total_tokens", 0)
        except Exception: pass
        log({"kind": kind, "phase": "end", "t": time.time(), "id": rid, "status": r.status_code, "tokens": tok}); log_body({"id": rid, "kind": kind, "phase": "response", "status": r.status_code, "body": r.content.decode("utf-8", "replace")})
    return Response(content=r.content, status_code=r.status_code, media_type="application/json")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--port", type=int, required=True); ap.add_argument("--upstream", required=True); ap.add_argument("--capture", required=True); ap.add_argument("--bodies"); a = ap.parse_args(); CFG.update(upstream=a.upstream.rstrip("/"), capture=a.capture, bodies=a.bodies)
    open(a.capture, "a").close(); uvicorn.run(app, host="127.0.0.1", port=a.port, log_level="error")
