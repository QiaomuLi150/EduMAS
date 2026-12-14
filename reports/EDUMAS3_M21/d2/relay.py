"""E0 commitment gate in front of the existing provider capture relay."""
import argparse
import asyncio
import hashlib
import json
from pathlib import Path
import sys
import time

from fastapi import FastAPI, Request
from starlette.responses import JSONResponse


DENIAL_CODE = "edumas_relay_cap_denied"
UPSTREAM_REPLACEMENT = "upstream_error"


def _strip_json_denial(value):
    if isinstance(value, str):
        return value.replace(DENIAL_CODE, UPSTREAM_REPLACEMENT)
    if isinstance(value, list):
        return [_strip_json_denial(item) for item in value]
    if isinstance(value, dict):
        return {_strip_json_denial(key): _strip_json_denial(item) for key, item in value.items()}
    return value


def _strip_upstream_denial(body):
    token = DENIAL_CODE.encode()
    if token not in body and b"\\u" not in body and b"\x00" not in body:
        return body
    try:
        original = json.loads(body)
        scrubbed = _strip_json_denial(original)
    except (ValueError, RecursionError):
        return body.replace(token, UPSTREAM_REPLACEMENT.encode())
    return json.dumps(scrubbed).encode() if scrubbed != original else body


def create_app(work, model, proxy, *, serial=False, campaign_starts=96, campaign_tokens=144000, dry_deny_verifier=False):
    app = FastAPI()
    generation_slot = asyncio.Lock()

    @app.api_route("/{path:path}", methods=["GET", "POST"])
    async def forward(path: str, request: Request):
        if serial and request.url.path.endswith(("/chat/completions", "/completions")):
            async with generation_slot:
                return await guarded_forward(path, request)
        return await guarded_forward(path, request)

    async def guarded_forward(path: str, request: Request):
        refusal = None
        if request.url.path.endswith("/embeddings"):
            refusal = "encoder_forbidden"
        elif request.url.path.endswith(("/chat/completions", "/completions")):
            journal = work / "b.jsonl"
            lines = journal.read_text().splitlines() if journal.exists() else []
            rows = (json.loads(line) for line in lines)
            reserves = [row["est_total"] for row in rows if row.get("ev") == "reserve"]
            marker = json.loads((work / "offer_marker.json").read_text())
            body = await request.json()
            if len(reserves) > campaign_starts or sum(reserves) > campaign_tokens:
                refusal = "campaign_gross_commitment_ceiling"
            elif len(reserves[marker:]) > 8 or sum(reserves[marker:]) > 12000:
                refusal = "offer_gross_commitment_ceiling"
            elif body.get("model") != model or not 1 <= body.get("max_tokens", 0) <= 1536:
                refusal = "model_or_output_bound"
            elif dry_deny_verifier and (work / "offer_key.txt").read_text() == "E1:E1-02:A3:t1":
                if "Verifier" in body["messages"][0]["content"]:
                    refusal = "offer_gross_commitment_ceiling"
        if refusal:
            with (work / "relay_refusals.jsonl").open("a") as log:
                log.write(json.dumps({
                    "error": DENIAL_CODE, "reason": refusal, "time": time.time(), "status": 429,
                    "request_sha256": hashlib.sha256(await request.body()).hexdigest(),
                    "proposed_tokens": reserves[-1] if refusal.endswith("gross_commitment_ceiling") and reserves else None,
                }) + "\n")
            return JSONResponse({"error": DENIAL_CODE, "relay_reason": refusal}, status_code=429)

        # The capture proxy records the original provider response before this rewrite.
        response = await proxy(path, request)
        body = _strip_upstream_denial(response.body)
        if body != response.body:
            response.body = body
            response.headers["content-length"] = str(len(body))
        return response

    return app


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True, help="Checkout containing scripts/m15c1_relay.py")
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--upstream", required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument("--campaign-starts", type=int, default=96)
    parser.add_argument("--campaign-tokens", type=int, default=144000)
    parser.add_argument("--dry-deny-verifier", action="store_true")
    parser.add_argument("--serial", action="store_true", help="Allow one generation request in flight per relay process")
    args = parser.parse_args()
    sys.path.insert(0, str(args.root / "scripts"))
    import m15c1_relay
    import uvicorn

    if args.dry_deny_verifier:
        assert args.model == "scripted" and args.upstream.startswith("http://127.0.0.1:")
    m15c1_relay.CFG.update(upstream=args.upstream.rstrip("/"), capture=str(args.work / "capture.jsonl"),
                           bodies=str(args.work / "provider_requests_raw.jsonl"))
    app = create_app(args.work, args.model, m15c1_relay.proxy, serial=args.serial,
                     campaign_starts=args.campaign_starts, campaign_tokens=args.campaign_tokens,
                     dry_deny_verifier=args.dry_deny_verifier)
    uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
