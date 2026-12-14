"""Hard request cap in front of the local model. Every generation request is counted on disk BEFORE it is forwarded; after the cap they are refused. Model listing and tokenizing are not generation and pass uncounted.
usage: capped_proxy.py --upstream http://127.0.0.1:8006 --cap 150 --count FILE --host H --port P"""
import argparse, json, os, time
from pathlib import Path
import httpx, uvicorn
from fastapi import FastAPI, Request, Response

ap = argparse.ArgumentParser()
for name, typ in (("upstream", str), ("cap", int), ("count", str), ("host", str), ("port", int)): ap.add_argument("--" + name, type=typ, required=True)
A = ap.parse_args(); LOG = Path(A.count)
app = FastAPI(); client = httpx.AsyncClient(timeout=150)


def used() -> int: return len(LOG.read_text().splitlines()) if LOG.exists() else 0


@app.api_route("/{path:path}", methods=["GET", "POST"])
async def forward(path: str, req: Request):
    if (req.method, path) not in (("GET", "v1/models"), ("POST", "tokenize"), ("POST", "v1/chat/completions")): return Response(status_code=404)
    body = await req.body()
    if path == "v1/chat/completions":
        n = used()
        if n >= A.cap: return Response(json.dumps({"error": "request cap reached"}), status_code=403, media_type="application/json")
        with LOG.open("a") as f: f.write(f"{n + 1} {time.time():.1f}\n"); f.flush(); os.fsync(f.fileno())      # no await between the check and this write
    r = await client.request(req.method, f"{A.upstream}/{path}", content=body, headers={"Content-Type": "application/json"})
    return Response(r.content, status_code=r.status_code, media_type=r.headers.get("content-type"))

uvicorn.run(app, host=A.host, port=A.port, log_level="warning")
