"""M20 C1 (adaptive memory: m1 vs m2plus vs hybrid m43, one fixed A5 policy) hash-bound operator; derived from the M1 v5 harness. Developer evaluation (not independent)."""
import argparse
from collections import Counter
from contextlib import closing, nullcontext
import fcntl
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from urllib.parse import urlsplit
from uuid import uuid4

import httpx


PACKET = Path(__file__).resolve().parent
COMMIT = '6fa00bbb4f99ff53ca9ac427b6c88878fa3c00bf'


def read(path):
    return json.loads(path.read_text())


def write(path, value):
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + '\n')


def rows(path):
    return [json.loads(line) for line in path.read_text().splitlines()] if path.is_file() else []


def digest(value):
    return hashlib.sha256(value).hexdigest()


def body_hash(body, kind):
    if kind == 'enc':
        body = json.dumps(json.loads(body), sort_keys=True, ensure_ascii=False)
    return digest(body.encode())


def verify_packet(lock):
    unsigned = {key: value for key, value in lock.items() if key != 'packet_sha256'}
    assert digest(json.dumps(unsigned, sort_keys=True, separators=(',', ':')).encode()) == lock['packet_sha256']
    for name, expected in lock['file_sha256'].items():
        assert digest((PACKET / name).read_bytes()) == expected, name


def verify_approval(args, lock):
    if not args.live:
        return
    if lock.get('status') != 'FROZEN':
        raise SystemExit('M2 rehearsal draft has no live authorization')
    approval = read(args.authorization)
    for field, expected in (('packet_sha256', lock['packet_sha256']), ('candidate_commit', COMMIT),
                            ('ceilings', lock['ceilings']), ('valid_for_single_run', True)):
        assert approval[field] == expected, field
    assert approval['approved_by'] and approval['approved_at']
    assert os.environ.get('EDUMAS_ABL1_APPROVED') == lock['packet_sha256']


def verify_providers(lock):
    """Pin service identities after owner approval and while holding the shared slot."""
    from edumas import encoder_tokens
    found = {}
    for modality, pin in lock['providers'].items():
        endpoint = pin['base_url']
        response = httpx.get(endpoint + '/models', timeout=8, trust_env=False)
        response.raise_for_status()
        model = next(entry for entry in response.json()['data'] if entry['id'] == pin['id'])
        root = Path(model['root'])
        assert root.name == pin['checkpoint'] and model['max_model_len'] == pin['context_window']
        assert digest((root / 'tokenizer.json').read_bytes()) == pin['tokenizer_sha256']
        found[modality] = {'model': model, 'tokenizer_sha256': pin['tokenizer_sha256']}
    assert encoder_tokens.get().sha256 == lock['providers']['encoder']['tokenizer_sha256']
    return found


def run(args):
    if not __debug__:
        raise SystemExit('M2 requires Python assertions to be enabled')
    lock_path = PACKET / ('ABL1_LOCK.json' if args.live else 'REHEARSAL_LOCK.json')
    lock = read(lock_path)
    verify_packet(lock)
    verify_approval(args, lock)
    assert subprocess.check_output(['git', '-C', args.root, 'rev-parse', 'HEAD'], text=True).strip() == lock['candidate_revision'] == COMMIT
    assert not subprocess.check_output(['git', '-C', args.root, 'status', '--porcelain'], text=True).strip()
    sys.path[:0] = [str(args.root / 'src'), str(args.root / 'scripts')]
    from edumas import armctl, evalcells, evalharness
    from edumas.admission import Governor
    from edumas.auth import AuthRegistry
    from edumas.config import Config, load_dotenv
    from edumas.receipts import resource_binding_problems
    from edumas.storage import Repo
    from m15c1_stack import Stack, wait_http
    from local_denials import adjust, classify      # M19-B v3: proven zero-charge local cap denials (ported from the E1 runner)
    import psycopg
    from qdrant_client import QdrantClient

    groups = read(PACKET / 'ABL1_INPUTS.json')['groups']
    assert [g['id'] for g in groups] == lock['case_ids']
    assert sum(len(g['turns']) * len(lock['offer_orders'][g['id']]) for g in groups) == lock['ceilings']['offered_turns']
    for cell in lock['cells'].values():
        assert armctl.resolve(cell['arm'], **cell['controls']).record() == cell['effective']
    ceilings = lock['ceilings']
    # Only storage is loaded from operator configuration. Live model hosts are
    # pinned in the lock, while dry runs use a separate loopback scripted server.
    load_dotenv(args.dotenv)
    os.environ.update(lock['required_environment'])
    os.environ.update(EDUMAS_MAX_ATTEMPTS=str(ceilings['generation_starts']),
                      EDUMAS_MAX_TOKENS=str(ceilings['generation_tokens']))
    cfg = Config.load()
    if not args.live:
        assert all(urlsplit(uri).hostname in {'localhost', '127.0.0.1', '::1'}
                   for uri in (cfg.postgres_dsn, cfg.qdrant_url)), 'dry storage must be loopback'

    out = args.out
    out.mkdir(mode=0o700, parents=True, exist_ok=False)
    tag = uuid4().hex[:10]

    class MemoryStack(Stack):
        @property
        def bodies(self):
            return self.work / "provider_requests_raw.jsonl"

        def api_env(self):
            env = {**super().api_env(), **lock['required_environment']}
            if args.live:
                env.update(EDUMAS_LLM_MODEL=lock['providers']['generation']['id'], EDUMAS_ENCODER_EXACT='1')
            return env

        def start_provider(self):
            self._spawn('provider', [sys.executable, '-B', str(PACKET / 'scripted_provider.py'),
                                     '--root', str(args.root), '--port', str(self.ports['provider'])])
            wait_http(self.provider + '/v1/models')

        def start_relay(self):
            command = [sys.executable, '-B', str(PACKET / 'relay.py'), '--root', str(args.root),
                       '--lock', str(lock_path), '--work', str(self.work),
                       '--port', str(self.ports['relay'])]
            if args.live:
                command += ['--authorization', str(args.authorization)]
            else:
                command += ['--scripted-upstream', self.provider]
                if os.environ.get('M1_DRY_TURN_STARTS'):
                    command += ['--dry-turn-starts', os.environ['M1_DRY_TURN_STARTS']]      # rehearsal: force one proven local cap denial
            self._spawn('relay', command)
            wait_http(f'http://127.0.0.1:{self.ports["relay"]}/v1/models')

    stack = MemoryStack(out / 'stack', COMMIT, [],
                        embed_model=lock['providers']['encoder']['id'] if args.live else 'scripted-embed',
                        encoder_cap=lock['encoder_max_input_per_request'], encoder_exact=args.live)
    write(stack.work / 'auth.json', {'keys': [{'sha256': AuthRegistry.hash_key(stack.key),
                                               'principal': 'abl1-operator', 'admin': True}]})

    marks = {}
    NSKEY = {g['id']: g['ns_key'] for g in groups if g.get('ns_key')}
    MEMOFF = {c for c, v in lock['cells'].items() if v['controls'].get('memory', 'none') == 'none'}

    class AuditedState(evalharness.State):
        def finish_offer(self, key, status, record):
            refusal_mark, wire_mark = marks.get(key, (0, 0))
            refusals = rows(stack.work / 'relay_refusals.jsonl')[refusal_mark:]
            if refusals:
                attempt_rows = repo.q(
                    "SELECT i.attempt_id,o.request_sha256,i.status,i.reserved,i.total_tokens,i.usage_known "
                    "FROM inference_attempts i JOIN outbound_evidence o ON o.attempt_id=i.attempt_id WHERE i.run_id=?", (record.get('run_id'),))
                terminal = repo.q('SELECT receipt_json FROM run_receipts_terminal WHERE run_id=?', (record.get('run_id'),))
                journal = json.loads(terminal[0][0])['terminal']['dispatches']['journal'] if terminal else []
                adjust(record, classify(journal, attempt_rows, refusals, [r for r in rows(stack.bodies)[wire_mark:] if r.get('kind') == 'gen']))      # generation wire only: encoder bodies are accounted separately)
            super().finish_offer(key, record['status'], record)

    class Runner(evalcells.CellRunner):
        def ns(self, stage, gid, arm):
            key = NSKEY.get(gid)      # ABL1 review ablation: both treatments probe ONE learner whose history was ingested once
            return f'{stage}-{key}-{self.active_turn["lane"]}-{tag}' if key else f'{super().ns(stage, gid, arm)}-{self.active_turn["lane"]}-{tag}'

        def session(self, ns, label):
            if getattr(self, 'active_group', None) is not None and self.active_group['id'] in NSKEY and label == 'probe': label = f'probe-{self.active_arm}'      # separate probe sessions per treatment: no cross-arm conversation history
            return super().session(ns, label)

        def _enc_allow(self, cell):
            return self.lock['per_turn'][cell]['encoder_requests']

        def _arm_spec(self, cell):
            limits = self.lock['per_turn'][cell]
            return {'attempts': limits['generation_starts'], 'tokens': limits['generation_tokens'],
                    'embeddings': self._enc_allow(cell)}

        def cell_query(self, arm):
            return f'{super().cell_query(arm)}&observed_at={self.active_turn["observed_at"]}'

        def offer(self, stage, group, arm, turn_i, reservation):
            self.active_turn = group['turns'][turn_i - 1]; self.active_group = group; self.active_arm = arm
            if 'delete_marker' in self.active_turn and arm != 'none':
                self.delete_seed(stage, group, arm)
            self.wire_mark = len(rows(stack.bodies))
            marks[self.okey(stage, group['id'], arm, turn_i)] = (len(rows(stack.work / 'relay_refusals.jsonl')), self.wire_mark)
            marker = {'arm': arm, 'key': self.okey(stage, group['id'], arm, turn_i),
                      'generation_marker': sum(r['ev'] == 'reserve' for r in rows(stack.work / 'b.jsonl'))}
            marker_path = stack.work / 'offer_marker.json'
            write(marker_path, marker)
            try:
                return super().offer(stage, group, arm, turn_i, reservation)
            finally:
                marker_path.unlink(missing_ok=True)

        def delete_seed(self, stage, group, arm):
            """M21: the source interaction is one ingested history item found by its marker text (ingestion batches have no per-item run id)."""
            learner = self.ns(stage, group['id'], arm)
            [(event_id,)] = self.repo.q("SELECT event_id FROM mem_events WHERE learner_id=? AND content_json LIKE ?", (learner, '%' + self.active_turn['delete_marker'] + '%'))
            target = {'event_id': event_id, 'episode_ids': [r[0] for r in self.repo.q('SELECT episode_id FROM mem_episodes WHERE learner_id=? AND event_id=?', (learner, event_id))] if arm in ('m43', 'ma') else []}
            vector_before = self.vector_count(arm, learner, target)
            mark = self.capture.mark()
            result = self.c.delete(f'/v1/learners/{learner}/memory/interactions/{event_id}', headers=self.H)
            deleted = not self.repo.q('SELECT 1 FROM mem_events WHERE event_id=?', (event_id,))
            calls = self.capture.since(mark)
            receipt = {'arm': arm, 'learner': learner, 'seed_event': event_id, 'source_deleted': deleted, 'http_status': result.status_code, 'payload': result.json(), 'provider_dispatches': calls}
            receipt.update(target=target, vectors_before=vector_before, vectors_after_delete=self.vector_count(arm, learner, target))
            self.deletion_targets[learner] = target
            with (out / 'deletions.jsonl').open('a') as log: log.write(json.dumps(receipt) + '\n')
            if result.status_code != 200 or not deleted or calls: raise evalharness.StopCampaign('deletion_intervention_failed')

        def vector_count(self, arm, learner, target):
            from qdrant_client.models import FieldCondition, Filter, MatchAny, MatchValue
            if arm not in {'m2plus', 'm43', 'ma'}:
                return None
            if arm in ('m43', 'ma') and not target['episode_ids']:
                return 0
            collection = stack.prefix + ('edumas3_raw_v1' if arm == 'm2plus' else 'edumas3_episodes43_v1')
            match = FieldCondition(key='event_id', match=MatchValue(value=target['event_id'])) if arm == 'm2plus' else FieldCondition(
                key='episode_id', match=MatchAny(any=target['episode_ids']))
            with closing(QdrantClient(url=cfg.qdrant_url, timeout=30)) as qdrant:
                if not qdrant.collection_exists(collection):
                    return 0
                return qdrant.count(collection, count_filter=Filter(must=[
                    FieldCondition(key='learner_id', match=MatchValue(value=learner)), match]), exact=True).count

        def check_stop(self, record, group):
            if self.active_turn.get('intent') == 'ingest':      # M21: an accounted ingestion batch: joinable, receipted, no model call
                super().check_stop(record, group)
                if record['status'] != 'done' or record['join_problems'] or record['capture']['unknown_starts_at_close'] or record['capture']['generation'] or record['dispatches']['generation']:
                    raise evalharness.StopCampaign('ingest_offer_failed_or_called_a_model')
                rid = record['run_id']
                if not [e for e in self.repo.events(rid) if e['kind'] == 'history_ingested' and e['data'].get('errors') == 0]: raise evalharness.StopCampaign('ingest_errors')
                bodies_i = {}
                for phase, table in (('pre', 'run_receipts'), ('terminal', 'run_receipts_terminal')):
                    [(receipt_sha, raw)] = self.repo.q(f'SELECT receipt_sha256, receipt_json FROM {table} WHERE run_id=?', (rid,)); assert digest(raw.encode()) == receipt_sha == record['receipts'][phase]; bodies_i[phase] = json.loads(raw)
                with (out / 'receipts.jsonl').open('a') as log: log.write(json.dumps({'offer_key': record['offer_key'], 'receipts': bodies_i}) + '\n')
                encode = self.gov.encoder_reconcile(record['reservation']['resv_id'])
                assert not encode['unknown_outcomes']
                if args.live: assert not encode['mismatched'] and not encode['unreported']
                with (out / 'ingest.jsonl').open('a') as log: log.write(json.dumps({'offer': record['offer_key'], 'arm': record['arm'], 'items': len(self.active_turn['history']), 'encoder_dispatches': record['dispatches']['encoder'], 'maintenance_encoder': record['dispatches']['maintenance_encoder'], 'encoder_input_commit_tokens': record['dispatches']['encoder_input_commit_tokens']}) + '\n')
                return
            super().check_stop(record, group)
            if record['status'] != 'done' or record['join_problems'] or record['capture']['unknown_starts_at_close']:
                raise evalharness.StopCampaign('offer_or_evidence_failure')
            rid = record['run_id']
            events = self.repo.events(rid)
            reports = [e['data'] for e in events if e['kind'] == 'memory_validation']
            if record['arm'] in MEMOFF:      # a memory-off cell: the single-agent path emits no memory trace; the multi-agent path may emit one, which must then be clean
                if reports and reports[0].get('ok') is not True: raise evalharness.StopCampaign('memory_trace_on_memory_off_arm')
            elif len(reports) != 1 or reports[0].get('ok') is not True:
                raise evalharness.StopCampaign('memory_trace_or_lineage_failure')
            if record['turn'] in lock['probe_turns'][group['id']] and record['arm'] in ('rv_on', 'rv_off') and self._enc_allow(record['arm']):
                if not record['dispatches']['encoder']:
                    raise evalharness.StopCampaign('missing_encoder_retrieval_on_probe')
            bodies = {}
            for phase, table in (('pre', 'run_receipts'), ('terminal', 'run_receipts_terminal')):
                [(receipt_sha, raw)] = self.repo.q(f'SELECT receipt_sha256, receipt_json FROM {table} WHERE run_id=?', (rid,))
                assert digest(raw.encode()) == receipt_sha == record['receipts'][phase]
                bodies[phase] = json.loads(raw)
            assert resource_binding_problems(bodies['pre'], bodies['terminal']) == []
            journal = bodies['terminal']['terminal']['dispatches']['journal']
            maintenance = record['dispatches']['maintenance_dispatches']
            wire = [r for r in rows(stack.bodies)[self.wire_mark:] if r['phase'] == 'request']
            wire_hashes = Counter((r['kind'], body_hash(r['body'], r['kind'])) for r in wire)
            denied = {d['request_sha256'] for d in (record.get('local_cap_denials') or [])}      # proven zero-charge local denials never reached the wire
            assert wire_hashes == Counter(('enc' if r[0] == 'encoder' else 'gen', r[4]) for r in journal + maintenance if r[4] not in denied)
            observed = self.repo.q('SELECT learner_id, session_id, observed_at, event_id FROM mem_events WHERE run_id=?', (rid,))
            if record['arm'] in MEMOFF:
                assert not observed
            else:
                assert len(observed) == 1 and observed[0][:3] == (record['namespace'], record['session_id'], self.active_turn['observed_at'])
            embedding_events = self.repo.q('SELECT purpose,n_texts,tokens,latency_s FROM embedding_events WHERE run_id=? ORDER BY ts', (rid,))
            encode = self.gov.encoder_reconcile(record['reservation']['resv_id'])
            assert encode['dispatches'] == sum(r['kind'] == 'enc' for r in wire)
            assert not encode['unknown_outcomes']
            if args.live:
                assert not encode['mismatched'] and not encode['unreported']
            if record['namespace'] in self.deletion_targets:
                target = self.deletion_targets[record['namespace']]
                with (out / 'erased_probe_vectors.jsonl').open('a') as log:
                    log.write(json.dumps({'offer': record['offer_key'], 'target': target,
                                          'vectors_after_probe': self.vector_count(record['arm'], record['namespace'], target)}) + '\n')
            scored = record['turn'] in lock['probe_turns'][group['id']]
            if scored:
                import re
                for entry in wire:
                    if entry['kind'] != 'gen':
                        continue
                    messages = json.loads(entry['body'])['messages']
                    blocks = [part for message in messages[1:] for part in message['content'].split('\n\n')
                              if re.search(r'(?im)^.*(?:LEARNER HISTORY|MEMORY:|LEARNER MEMORY|\[M:[^@\]]+@v|\bE:me_)', part)]
                    if blocks:
                        # The scripted tokenizer counts two tokens per whitespace-delimited word.
                        count = sum(len(block.split()) * 2 for block in blocks) if not args.live else None
                        with (out / 'probe_memory_wire.jsonl').open('a') as log:
                            log.write(json.dumps({'offer': record['offer_key'], 'arm': record['arm'],
                                                  'raw_wire_id': entry['id'], 'scripted_memory_tokens': count}) + '\n')
            with (out / 'receipts.jsonl').open('a') as log:
                log.write(json.dumps({'offer_key': record['offer_key'], 'receipts': bodies, 'maintenance': maintenance,
                                      'observed_event': observed[0] if observed else None, 'embedding_events': embedding_events,
                                      'encoder_reconciliation': encode}) + '\n')

    repo = runner = None
    context = open(lock['shared_lock'], 'a+') if args.live else nullcontext()
    with context as slot:
        if args.live:
            fcntl.flock(slot, fcntl.LOCK_EX | fcntl.LOCK_NB)
            write(out / 'live_identity.json', verify_providers(lock))
            marker = Path(lock['shared_lock']).with_name(f"edumas_abl1_{lock['packet_sha256']}.started")
            with marker.open('x') as file:
                file.write(COMMIT + '\n')
        try:
            if not args.live:
                stack.start_provider()
            stack.start_relay()
            if not args.live:
                stack.prewarm_raw_collection()
            stack.start_api()
            stack.operator_env()
            cfg = Config.load()
            repo = Repo(cfg.backend, cfg.sqlite_path, cfg.postgres_dsn)
            gov = Governor(repo, running_candidate=COMMIT)
            campaign = f'm1_{tag}'
            gov.create_campaign(campaign, COMMIT, ceilings['generation_starts'], ceilings['generation_tokens'],
                                ceilings['encoder_requests'], ceilings['joint_in_flight'], 8, 12000)
            lease = gov.acquire_lease(campaign, COMMIT, 'claude-abl1', ttl_s=21600)
            runner = Runner(api=stack.api, gov=gov, repo=repo, campaign=campaign, lease=lease, state=AuditedState(out / 'state.sqlite'),
                            out=out, capture=evalharness.FileCapture(stack.capture), lock=lock, key=stack.key,
                            seed=str(lock['order_seed']), cells=lock['cells'], offer_orders=lock['offer_orders'], bound_sessions=True)
            runner.order_fn = lambda seed, gid, idx: list(lock['offer_orders'][gid])      # M2: a group may run a registered SUBSET of the cells (the no-memory control runs on one episode only)
            runner.deletion_targets = {}
            summary = runner.run('ABL1', groups)
            records = runner.state.all_records()
            captures = rows(stack.capture)
            acct = evalharness.reconcile(records, summary['campaign'], captures, ceilings)
            denials = [d for r in records for d in (r.get('local_cap_denials') or [])]
            expected = [(group['id'], a, t) for group in groups for a in lock['offer_orders'][group['id']]
                        for t in range(1, len(group['turns']) + 1)]
            observed = [(r['group_id'], r['arm'], r['turn']) for r in rows(out / 'offers.jsonl')]
            admitted = rows(stack.work / 'admitted.jsonl')
            arm_counts = Counter((r['arm'], r['modality']) for r in admitted)
            arm_tokens = Counter()
            for rec in admitted:
                arm_tokens[rec['arm'], rec['modality']] += rec['commitment']
            inflight = set()
            peak = 0
            for event in captures:
                call = event['id']
                if event['phase'] == 'start':
                    assert call not in inflight
                    inflight.add(call)
                else:
                    inflight.remove(call)
                peak = max(peak, len(inflight))
            namespaces = {r['namespace'] for r in records}
            sessions = {}
            for r in records:
                sessions.setdefault(r['namespace'], set()).add(r['session_id'])
            scored_wire = rows(out / 'probe_memory_wire.jsonl')
            delivered = Counter(r['arm'] for r in scored_wire)
            checks = {
                'all_pairs_and_order': observed == expected and len(records) == ceilings['offered_turns'],
                'identity_and_receipts': len(rows(out / 'receipts.jsonl')) == len(expected),
                'isolated_learners_and_probe_sessions': len(namespaces) == lock['expected_namespaces']
                    and all(len(v) <= 3 for v in sessions.values()),
                'no_stop': summary['stop_reason'] is None,
                'full_dispatch_reconciliation': acct['journal_generation'] == acct['capture_generation'] + len(denials) and acct['capture_encoder'] == acct['journal_encoder_total'] and acct['campaign_attempts_equal_journal']
                    and acct['campaign_includes_maintenance'] and len(admitted) == len(captures) // 2,
                'completed_wire_calls': not inflight and all(r['status'] == 200 for r in captures if r['phase'] == 'end'),
                'serial': peak == ceilings['joint_in_flight'],
                'within_ceilings': acct['within_ceilings'] and acct['invariant_ok'],
                'settled': all(summary['campaign'][k] == 0 for k in ('active_slots', 'reserved_attempts', 'reserved_tokens', 'reserved_embeddings')),
                'intended_encoder_exercise': all((arm_counts[arm, 'encoder'] > 0) == (caps['encoder_requests'] > 0)
                                                for arm, caps in lock['per_arm'].items()),
                'no_relay_refusals': len(rows(stack.work / 'relay_refusals.jsonl')) == len(denials),      # every relay refusal is a proven zero-charge local cap denial
                'paired_deletions_executed': len(rows(out / 'deletions.jsonl')) == sum(len(lock['offer_orders'][g['id']]) for g in groups if any('delete_marker' in t for t in g['turns'])),
                'memory_wire_positive': all(delivered[arm] > 0 for arm in ('rv_on', 'rv_off')),
                'memory_wire_zero_none': all(delivered[a] == 0 for a in MEMOFF),
            }
            if not args.live:
                checks['scripted_provider_counts_match'] = stack.provider_stats() == {
                    'gen': acct['capture_generation'], 'enc': acct['capture_encoder'], 'peak': peak}
            per_arm = {arm: {f'{kind}_calls': arm_counts[arm, kind] for kind in ('generation', 'encoder')} |
                       {f'{kind}_commitments': arm_tokens[arm, kind] for kind in ('generation', 'encoder')} for arm in lock['cells']}
            verdict = 'PASS' if all(checks.values()) else 'HOLD'
            write(out / 'summary.json', {'candidate': COMMIT, 'packet_sha256': lock['packet_sha256'], 'mode': 'live' if args.live else 'scripted',
                                         'checks': checks, 'campaign': summary, 'accounting': acct, 'per_arm': per_arm,
                                         'peak': peak, 'scored_memory_wire_calls_by_arm': dict(delivered), 'verdict': verdict})
            print(json.dumps({'verdict': verdict, 'checks': checks, 'per_arm': per_arm}, indent=2))
            return int(verdict != 'PASS')
        finally:
            if runner is not None:
                runner.close_out('ABL1')
                runner.c.close()
            if repo is not None:
                repo.conn.close()
            if args.live:
                deadline = time.monotonic() + 610
                while time.monotonic() < deadline:
                    capture = rows(stack.capture)
                    if {r['id'] for r in capture if r['phase'] == 'start'} <= {r['id'] for r in capture if r['phase'] == 'end'}:
                        break
                    time.sleep(1)
            stack.cleanup()
            with psycopg.connect(cfg.postgres_dsn, autocommit=True) as db:
                assert db.execute('SELECT to_regnamespace(%s)', (stack.schema,)).fetchone()[0] is None
            with closing(QdrantClient(url=cfg.qdrant_url, timeout=30)) as qdrant:
                assert not any(c.name.startswith(stack.prefix) for c in qdrant.get_collections().collections)
            write(out / 'cleanup.json', {'postgres_schema_removed': stack.schema,
                                         'qdrant_prefix_removed': stack.prefix})


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for argument in ('root', 'out', 'dotenv'):
        parser.add_argument('--' + argument, required=True, type=lambda x: Path(x).resolve())
    parser.add_argument('--live', action='store_true')
    parser.add_argument('--authorization', type=Path)
    arguments = parser.parse_args()
    if arguments.live and not arguments.authorization:
        parser.error('--live requires explicit owner authorization')
    raise SystemExit(run(arguments))
