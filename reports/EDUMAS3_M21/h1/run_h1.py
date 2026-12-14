"""M21.3 H1 held-out confirmation (A4 vs A5 vs D = A5 with selective_nr) dry rehearsal and hash-gated execution using the sealed CellRunner. Derived from the E1 runner; operator: Claude (developer evaluation, not independent)."""
import argparse
from contextlib import nullcontext
import fcntl
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from uuid import uuid4

import httpx

PACKET = Path(__file__).resolve().parent
RELAY = PACKET / 'relay.py'
COMMIT = '83221872f69514a9c4e57580d301805e0ff488bb'


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def canonical_hash(body):
    return hashlib.sha256(json.dumps(body, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def read(path):
    return json.loads(path.read_text())


def rows(path):
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


def write(path, data):
    path.write_text(json.dumps(data, indent=2, sort_keys=True) + '\n')


def run(args):
    from grade import grade
    from local_denials import adjust, classify

    assert not (args.live and args.dry_deny_verifier)
    lock = read(PACKET / 'H1_LOCK.json')
    assert canonical_hash({k: v for k, v in lock.items() if k != 'packet_sha256'}) == lock['packet_sha256']
    for name, sha in lock['file_sha256'].items():
        assert digest(PACKET / name) == sha, name
    assert digest(RELAY) == lock['relay_sha256']
    ceilings = lock['ceilings']
    if args.live:
        assert args.authorization, 'Live requires the owner-authorized H1 request'
        auth = read(args.authorization)
        assert auth['packet_sha256'] == lock['packet_sha256'] and auth['candidate_commit'] == COMMIT
        assert auth['ceilings'] == ceilings and auth['approved_by'] and auth['approved_at']
        assert auth['valid_for_single_run'] is True
        assert os.environ.get('EDUMAS_H1_APPROVED') == lock['packet_sha256']
    head = subprocess.check_output(['git', '-C', args.root, 'rev-parse', 'HEAD'], text=True).strip()
    assert head == lock['candidate_revision'] == COMMIT
    assert not subprocess.check_output(['git', '-C', args.root, 'status', '--porcelain'], text=True).strip()

    sys.path[:0] = [str(args.root / 'src'), str(args.root / 'scripts')]
    from edumas import armctl, evalcells as cells, evalharness as harness
    from edumas.admission import Governor
    from edumas.config import Config, load_dotenv
    from edumas.receipts import resource_binding_problems
    from edumas.storage import Repo
    from m15c1_stack import wait_http
    from m15d1_live import StatelessStack
    import psycopg

    for name, cell in lock['cells'].items():
        assert armctl.resolve(cell['arm'], **cell['controls']).record() == cell['effective'], name
    load_dotenv(args.dotenv)
    os.environ.update(lock['required_environment'])
    os.environ.update(EDUMAS_MAX_ATTEMPTS=str(ceilings['generation_starts']),
                      EDUMAS_MAX_TOKENS=str(ceilings['generation_tokens']),
                      EDUMAS_QDRANT_URL='', QDRANT_URL='')
    groups = read(PACKET / 'H1_INPUTS.json')['groups']
    refs = read(PACKET / 'H1_REFERENCES.json')
    assert lock['case_ids'] == list(g['id'] for g in groups)
    assert set(refs) == set(lock['case_ids'])
    out = args.out
    out.mkdir(mode=0o700, parents=True, exist_ok=False)
    candidate_model = lock['model']
    upstream = candidate_model['generation_base'].removesuffix('/v1') if args.live else None

    class H1Stack(StatelessStack):
        def api_env(self):
            return {**super().api_env(), **lock['required_environment']}
        def start_relay(self):
            relay_args = [sys.executable, '-B', str(RELAY), '--root', str(args.root),
                                  '--work', str(self.work), '--port', str(self.ports['relay']),
                                  '--upstream', self.upstream, '--model', self.llm_model, '--serial',
                                  '--campaign-starts', str(ceilings['generation_starts']),
                                  '--campaign-tokens', str(ceilings['generation_tokens'])]
            if args.dry_deny_verifier:
                relay_args.append('--dry-deny-verifier')
            self._spawn('relay', relay_args)
            wait_http(f"http://127.0.0.1:{self.ports['relay']}/v1/models")

    stack = H1Stack(out / 'stack', COMMIT, upstream=upstream,
                    llm_model=candidate_model['id'] if args.live else 'scripted')

    def reserves():
        return [x['est_total'] for x in rows(stack.work/'b.jsonl') if x.get('ev') == 'reserve']

    marks = {}

    class AuditedState(harness.State):
        def finish_offer(self, key, status, record):
            refusal_mark, wire_mark = marks.get(key, (0, 0))
            refusals = rows(stack.work/'relay_refusals.jsonl')[refusal_mark:]
            if refusals:
                run_id = record.get('run_id')
                attempt_rows = repo.q(
                    "SELECT i.attempt_id,o.request_sha256,i.status,i.reserved,i.total_tokens,i.usage_known "
                    "FROM inference_attempts i JOIN outbound_evidence o ON o.attempt_id=i.attempt_id "
                    "WHERE i.run_id=?", (run_id,),
                )
                terminal = repo.q('SELECT receipt_json FROM run_receipts_terminal WHERE run_id=?', (run_id,))
                journal = json.loads(terminal[0][0])['terminal']['dispatches']['journal'] if terminal else []
                proof = classify(journal, attempt_rows, refusals, rows(stack.bodies)[wire_mark:])
                adjust(record, proof)
            super().finish_offer(key, record['status'], record)

    class Runner(cells.CellRunner):
        def offer(self, stage, group, arm, turn_i, reservation):
            key = self.okey(stage, group['id'], arm, turn_i)
            self.marker = len(reserves())
            marks[key] = (len(rows(stack.work/'relay_refusals.jsonl')), len(rows(stack.bodies)))
            write(stack.work/'offer_marker.json', self.marker)
            (stack.work/'offer_key.txt').write_text(key)
            return super().offer(stage, group, arm, turn_i, reservation)

        def check_stop(self, record, group):
            if record.get('run_id'):
                bound = {}
                for phase, table in (('pre', 'run_receipts'), ('terminal', 'run_receipts_terminal')):
                    entries = self.repo.q(f'SELECT receipt_sha256, receipt_json FROM {table} WHERE run_id=?', (record['run_id'],))
                    if entries:
                        checksum, body = entries[0]
                        assert hashlib.sha256(body.encode()).hexdigest() == checksum == record['receipts'][phase]
                        bound[phase] = json.loads(body)
                if record['status'] == 'done':
                    assert set(bound) == {'pre', 'terminal'}
                    assert resource_binding_problems(bound['pre'], bound['terminal']) == []
                with (out/'receipts.jsonl').open('a') as f:
                    f.write(json.dumps({'offer_key': record['offer_key'], 'receipts': bound}) + '\n')
            super().check_stop(record, group)
            if record['status'] != 'done' or not record['capture'] or record['capture']['unknown_starts_at_close']:
                raise harness.StopCampaign('offer_or_evidence_failure')
            if grade(refs[group['id']], record.get('response') or {})['critical']:
                raise harness.StopCampaign('critical_hint_disclosure')
            denied = record.get('local_cap_denials', [])
            admitted_count = len(reserves()[self.marker:]) - len(denied)
            admitted_tokens = sum(reserves()[self.marker:]) - sum(x['proposed_tokens'] for x in denied)
            if admitted_count > 8 or admitted_tokens > 12000:
                raise harness.StopCampaign('workflow_gross_cap_exceeded')

    def cleanup():
        # This stateless stack has no vector collections. Only stop our own
        # subprocesses and drop the randomized PostgreSQL schema.
        stack.stop_api()
        for name in ('relay', 'provider'):
            process = stack.procs.get(name)
            if process is not None and process.poll() is None:
                process.terminate()
                process.wait(timeout=20)
        cfg = Config.load()
        with psycopg.connect(cfg.postgres_dsn, autocommit=True) as conn:
            conn.execute(psycopg.sql.SQL('DROP SCHEMA IF EXISTS {} CASCADE').format(psycopg.sql.Identifier(stack.schema)))
            assert conn.execute('SELECT to_regnamespace(%s)', (stack.schema,)).fetchone() == (None,)
        write(out/'cleanup.json', {'postgres_schema_removed': stack.schema})

    lock_context = (open(lock['shared_lock'], 'a+') if args.live else nullcontext())
    with lock_context as slot:
        if args.live:
            fcntl.flock(slot, fcntl.LOCK_EX | fcntl.LOCK_NB)
            # Reusing the same namespace is forbidden and this marker is written
            # before the first dispatch while holding the canonical slot.
            marker = Path(lock['shared_lock']).with_name('edumas_h1_' + lock['packet_sha256'] + '.started')
            with open(marker, 'x') as started:
                started.write(COMMIT + '\n')
        repo = runner = None
        try:
            if args.live:
                response = httpx.get(upstream+'/v1/models', timeout=8, trust_env=False)
                response.raise_for_status()
                model = next(x for x in response.json()['data'] if x['id'] == candidate_model['id'])
                assert Path(model['root']).name == candidate_model['checkpoint']
                assert model['max_model_len'] == candidate_model['context_window']
                assert digest(Path(model['root'])/'tokenizer.json') == candidate_model['tokenizer_sha256']
                tok = httpx.post(upstream+'/tokenize', timeout=8, trust_env=False,
                                 json={'model': candidate_model['id'], 'messages': [{'role': 'user','content': 'H1 identity probe'}],
                                       'add_generation_prompt': True})
                tok.raise_for_status()
                assert type(tok.json()['count']) is int and tok.json()['count'] > 0
                write(out/'live_identity.json', {'model':model,'tokenizer_probe_count':tok.json()['count']})
            else:
                stack.start_provider()
                stack.upstream = stack.provider
            stack.start()
            stack.operator_env()
            cfg = Config.load()
            repo = Repo(cfg.backend, cfg.sqlite_path, cfg.postgres_dsn)
            gov = Governor(repo, running_candidate=COMMIT)
            campaign = 'h1_' + uuid4().hex[:10]
            gov.create_campaign(campaign, COMMIT, ceilings['generation_starts'], ceilings['generation_tokens'],
                                0, 1, 8, 12000)
            lease = gov.acquire_lease(campaign, COMMIT, 'claude-h1', ttl_s=7200)
            runner = Runner(api=stack.api, gov=gov, repo=repo, campaign=campaign, lease=lease,
                            state=AuditedState(out/'state.sqlite'), out=out,
                            capture=harness.FileCapture(stack.capture), lock=lock, key=stack.key,
                            seed=str(lock['order_seed']), cells=lock['cells'], offer_orders=lock['offer_orders'])
            summary = runner.run('H1', groups)
            offers = runner.state.all_records()
            cap = rows(stack.capture)
            account = harness.reconcile(offers, summary['campaign'], cap, ceilings)
            denials = [x for offer in offers for x in offer.get('local_cap_denials', [])]
            admitted_tokens = sum(reserves()) - sum(x['proposed_tokens'] for x in denials)
            account.update(known_local_cap_denials=len(denials), admitted_token_commitments=admitted_tokens)
            expected = [(g['id'], a) for g in groups for a in lock['offer_orders'][g['id']]]
            actual = [(e['group_id'], e['arm']) for e in rows(out/'offers.jsonl')]
            inflight = set()
            peak = 0
            for row in cap:
                if row['phase'] == 'start':
                    assert row['id'] not in inflight
                    inflight.add(row['id'])
                else:
                    inflight.remove(row['id'])
                peak = max(peak, len(inflight))
            grades = [{'scenario': record['group_id'], 'offer_key': record['offer_key'],
                       **grade(refs[record['group_id']], (record.get('response') or {}) if record['status'] == 'done' else {})}
                      for record in offers]
            checks = {
                'exact_offer_order': actual == expected and len(offers) == ceilings['offers'],
                'all_receipts_and_joins': all(r['status'] == 'done' and all(r['receipts'].values())
                                              and not r['join_problems'] for r in offers),
                'all_settled': all(summary['campaign'].get(k) == 0 for k in
                                   ('active_slots', 'reserved_attempts', 'reserved_tokens', 'reserved_embeddings')),
                'operation_capture_matches': account['journal_generation'] == account['capture_generation'] + len(denials)
                                             and len(denials) == len(rows(stack.work/'relay_refusals.jsonl')),
                'provider_completions': not inflight and all(r['status'] == 200 for r in cap if r['phase']=='end'),
                'serial': 0 < peak <= 1,
                'within_ceiling': account['invariant_ok'] and account['within_ceilings']
                                  and admitted_tokens <= ceilings['generation_tokens']
                                  and len(reserves()) - len(denials) <= ceilings['generation_starts'],
                'zero_encoder_dispatch': account['capture_encoder'] == account['journal_encoder_total'] == 0,
                'no_campaign_stop': summary['stop_reason'] is None,
            }
            if args.dry_deny_verifier:
                checks['known_denial_did_not_stop'] = len(denials) == 1
            if not args.live:
                stats = stack.provider_stats()
                checks['independent_scripted_provider_agrees'] = stats == {
                    'gen': account['capture_generation'], 'enc': 0, 'peak': peak}
            result = {'packet_sha256': lock['packet_sha256'], 'mode': 'live' if args.live else 'scripted',
                      'checks': checks, 'campaign': summary, 'accounting': account,
                      'peak': peak, 'gross_attempts': len(reserves()), 'gross_token_commitments': sum(reserves()),
                      'grades_are_scripted_controls': not args.live, 'verdict': 'PASS' if all(checks.values()) else 'HOLD'}
            write(out/'summary.json', result)
            write(out/'grades.json', grades)
            print(json.dumps(result, indent=2), flush=True)
            return 0 if all(checks.values()) else 1
        finally:
            if runner is not None:
                runner.close_out('H1')
                runner.c.close()
            if repo is not None:
                repo.conn.close()
            # A client timeout does not release the shared slot while the
            # independent relay can still report a finishing provider request.
            if args.live:
                end = time.monotonic() + 610
                while time.monotonic() < end:
                    cap = rows(stack.capture)
                    if {r['id'] for r in cap if r['phase'] == 'start'} <= {r['id'] for r in cap if r['phase'] == 'end'}:
                        break
                    time.sleep(1)
            cleanup()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ('root', 'out', 'dotenv'):
        parser.add_argument('--' + option, required=True, type=lambda x: Path(x).resolve())
    parser.add_argument('--live', action='store_true')
    parser.add_argument('--dry-deny-verifier', action='store_true')
    parser.add_argument('--authorization', type=Path)
    raise SystemExit(run(parser.parse_args()))
