"""Joint serial M1 guard using the sealed independent capture relay."""
import argparse
import asyncio
import hashlib
import json
import time
import sys
from collections import Counter
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
import uvicorn

from run_abl1 import verify_approval, verify_packet


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, required=True)
    parser.add_argument('--work', type=Path, required=True)
    parser.add_argument('--lock', type=Path, required=True)
    parser.add_argument('--port', type=int, required=True)
    parser.add_argument('--scripted-upstream')
    parser.add_argument('--authorization', type=Path)
    parser.add_argument('--dry-turn-starts', type=int, default=0)      # scripted rehearsal only
    args = parser.parse_args()
    sys.path[:0] = [str(args.root / 'scripts'), str(args.root / 'src')]
    from m15c1_relay import CFG, proxy
    from edumas.encoder_tokens import get

    lock = json.loads(args.lock.read_text())
    verify_packet(lock)
    scripted = args.scripted_upstream is not None
    DRY_TURN_STARTS = args.dry_turn_starts if scripted else 0
    args.live = not scripted
    if args.live:
        if args.authorization is None or not __debug__:
            raise SystemExit('live relay requires the signed packet and enabled assertions')
        verify_approval(args, lock)
    if scripted and not args.scripted_upstream.startswith('http://127.0.0.1:'):
        raise SystemExit('scripted provider must be loopback')
    providers = lock['providers']
    limits = lock['ceilings']
    count = None if scripted else get()
    CFG.update(capture=str(args.work / 'capture.jsonl'), bodies=str(args.work / 'provider_requests_raw.jsonl'))
    marker = args.work / 'offer_marker.json'
    gen_log = args.work / 'b.jsonl'
    lock_one = asyncio.Lock()
    total = Counter()
    by_arm = Counter()
    by_offer = Counter()
    app = FastAPI()

    CAP_CODE = 'edumas_relay_cap_denied'
    GEN_CAP_REASONS = {'turn_generation_commitment_ceiling', 'campaign_generation_commitment_ceiling', 'arm_generation_commitment_ceiling', 'request_count_ceiling'}

    def refuse(reason, raw=None, amount=None):
        """M19-B v3: generation CAP refusals use the application's typed cap-denial code (as the E1 relay does) and log the join fields (request sha, proposed tokens),
        so the application ends the workflow cleanly and the runner can prove a zero-charge local denial. Every other refusal keeps the M1 v2 behaviour and stops."""
        row = {'reason': reason}
        if reason in GEN_CAP_REASONS and raw is not None:
            row.update(error=CAP_CODE, status=429, time=time.time(), request_sha256=hashlib.sha256(raw).hexdigest(), proposed_tokens=amount)
        with (args.work / 'relay_refusals.jsonl').open('a') as file:
            file.write(json.dumps(row) + '\n')
        if reason in GEN_CAP_REASONS and raw is not None:
            return JSONResponse({'error': CAP_CODE, 'relay_reason': reason}, status_code=429)
        return JSONResponse({'error': 'edumas_m1_admission_denied', 'reason': reason}, status_code=429)

    @app.api_route('/{path:path}', methods=['GET', 'POST'])
    async def forward(path: str, request: Request):
        async with lock_one:
            if path not in {'v1/models', 'tokenize', 'v1/tokenize', 'v1/chat/completions', 'v1/embeddings'}:
                return refuse('unknown_route')
            encoder = path == 'v1/embeddings'
            modality = 'encoder' if encoder else 'generation'
            model = providers[modality]
            CFG['upstream'] = args.scripted_upstream if scripted else model['base_url'].removesuffix('/v1')
            if path not in {'v1/chat/completions', 'v1/embeddings'}:
                return await proxy(path, request)
            if not marker.is_file():
                return refuse('no_offer')
            offer = json.loads(marker.read_text())
            arm, key = offer['arm'], offer['key']
            caps = lock['per_turn'][arm]
            if DRY_TURN_STARTS and 'M1-03' in key and key.endswith(':t3'): caps = {**caps, 'generation_starts': DRY_TURN_STARTS}      # scripted rehearsal only: forces a proven denial on every arm of the M1-03 probe
            arm_caps = lock['per_arm'][arm]
            raw_body = await request.body()
            body = json.loads(raw_body)
            expected_model = ('scripted-embed' if encoder else 'scripted') if scripted else model['id']
            if body.get('model') != expected_model:
                return refuse('model_mismatch')
            amount = 0
            if encoder:
                texts = body.get('input')
                if not isinstance(texts, list) or not texts or not all(isinstance(t, str) for t in texts):
                    return refuse('encoder_input_shape')
                amount = sum(len(t.encode()) + 2 for t in texts) if scripted else count.count_request(texts)['total']
                if not 0 < amount <= lock['encoder_max_input_per_request']:
                    return refuse('encoder_single_request_tokens')
                if (total['encoder_tokens'] + amount > limits['encoder_input_tokens'] or
                        by_arm[arm, 'encoder_tokens'] + amount > arm_caps['encoder_input_tokens']):
                    return refuse('encoder_token_ceiling')
                token_key = 'encoder_requests'
            else:
                if not 1 <= body.get('max_tokens', 0) <= lock['generation_max_output']:
                    return refuse('generation_output_ceiling')
                reserves = [r['est_total'] for line in gen_log.read_text().splitlines()
                            if (r := json.loads(line)).get('ev') == 'reserve']
                recent = reserves[offer['generation_marker']:]
                if not recent or len(recent) > caps['generation_starts'] or sum(recent) > caps['generation_tokens']:
                    return refuse('turn_generation_commitment_ceiling', raw_body, recent[-1] if recent else None)
                if len(reserves) > limits['generation_starts'] or sum(reserves) > limits['generation_tokens']:
                    return refuse('campaign_generation_commitment_ceiling', raw_body, reserves[-1] if reserves else None)
                amount = recent[-1]
                if by_arm[arm, 'generation_tokens'] + amount > arm_caps['generation_tokens']:
                    return refuse('arm_generation_commitment_ceiling', raw_body, amount)
                token_key = 'generation_starts'
            if (total[token_key] >= limits[token_key] or by_arm[arm, token_key] >= arm_caps[token_key] or
                    by_offer[key, token_key] >= caps[token_key]):
                return refuse('request_count_ceiling', raw_body if not encoder else None, amount if not encoder else None)
            total[token_key] += 1
            by_arm[arm, token_key] += 1
            by_offer[key, token_key] += 1
            token_count = f'{modality}_tokens'
            total[token_count] += amount
            by_arm[arm, token_count] += amount
            with (args.work / 'admitted.jsonl').open('a') as file:
                file.write(json.dumps({'offer': key, 'arm': arm, 'modality': modality,
                                       'commitment': amount}) + '\n')
            return await proxy(path, request)

    uvicorn.run(app, host='127.0.0.1', port=args.port, log_level='error')


if __name__ == '__main__':
    main()
