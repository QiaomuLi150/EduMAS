# Copied verbatim from codex_assurance/reports/m47/test_independent_m47.py (sha256 c81f80d8e69acf69) as the M4.8 acceptance gate.
"""Exercise the sealed API, worker scheduler and durable runtime with scripted providers."""
import asyncio
from contextvars import ContextVar
import inspect
import json
import sys
import time

import httpx
import pytest
from conftest import REQ
from edumas import api, offers
from edumas.auth import Principal
from edumas.memory.store import MemoryStore
from edumas.runtime import NotDurable
from edumas.serving import TurnScheduler
from m14c_provider import Provider
from test_m14c_runtime import Stack
from test_m15b1_integrity import HINT, stack  # noqa: F401 - sealed fixture


EARLIER = 'I prefer visual explanations.'
LATER = 'I prefer worked examples.'
BLOCKER = 'Queue occupancy control.'


def request_body(preference):
    return {**HINT, 'text': preference + ' Give me a hint for a ball dropped from 45 m.'}


def read_turn(repo, run_id):
    row, = repo.q('SELECT e.observed_at,e.created_at,r.created_at,r.finished_at FROM mem_events e JOIN runs r USING (run_id) WHERE e.run_id=?', (run_id,))
    return dict(zip(('observed', 'stored', 'run_started', 'run_finished'), row))


@pytest.mark.parametrize('topology', ['one_fifo', 'two_independent_pools'])
def test_concurrent_api_turns(stack, monkeypatch, topology):
    monkeypatch.setenv('EDUMAS_TEMPORAL_V2', '1')
    monkeypatch.setenv('EDUMAS_MEMORY_EXTRACT', 'deterministic')
    stack.svc.cfg.limits.workers = 2
    marker = ContextVar('request_marker', default='')
    enqueued = {}

    async def scenario():
        release = asyncio.Event()
        provider_entered = asyncio.Event()
        earlier_enqueued = asyncio.Event()
        base = stack.wire.base
        delayed = EARLIER if topology == 'one_fifo' else BLOCKER
        blocks = []

        async def scripted(request):
            body = json.loads(request.content)
            if not blocks and any(delayed in message['content'] for message in body['messages']):
                blocks.append(time.time())
                provider_entered.set()
                await asyncio.wait_for(release.wait(), 10)
            return await base(request)

        stack.wire.base = scripted
        pools = []
        if topology == 'one_fifo':
            pools.append(await api.scheduler())
        else:
            pools.extend([TurnScheduler(1, 4), TurnScheduler(1, 4)])
            for pool in pools:
                await pool.start()

            async def scheduler_for_request():
                return pools[1 if marker.get() == 'later' else 0]

            monkeypatch.setattr(api, 'scheduler', scheduler_for_request)
        for pool in pools:
            original_submit = pool.submit

            async def submit_clock(*args, _submit=original_submit, **kwargs):
                job = await _submit(*args, **kwargs)
                enqueued[marker.get()] = time.time()
                if marker.get() == 'earlier':
                    earlier_enqueued.set()
                return job

            monkeypatch.setattr(pool, 'submit', submit_clock)
        pending = []
        try:
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=api.app), base_url='http://m47-fixture.invalid', headers=stack.H) as client:
                async def make_session(learner=True):
                    response = await client.post('/v1/sessions', json={'learner_id': 'LT'} if learner else {})
                    assert response.status_code == 200
                    return response.json()['session_id']

                async def offer(key, sid, text):
                    token = marker.set(key)
                    try:
                        response = await client.post(f'/v1/sessions/{sid}/turns', params={'arm': 'A3',
                            'resv_id': stack.reserve(emb=0), 'lease_id': stack.lid},
                            json={**request_body(text), 'idempotency_key': key})
                        assert response.status_code == 200, response.text
                        result = response.json()
                        assert result['status'] == 'completed', result
                        joined = offers.export_join(stack.repo, stack.gov, key)
                        assert offers.verify_join(joined) == []
                        assert len(joined['publication']['assistant_messages']) == 1
                        return result
                    finally:
                        marker.reset(token)

                s1, s2 = await make_session(), await make_session()
                if topology == 'two_independent_pools':
                    sb = await make_session(learner=False)
                    pending.append(asyncio.create_task(offer('blocker', sb, BLOCKER)))
                    await asyncio.wait_for(provider_entered.wait(), 5)
                old = asyncio.create_task(offer('earlier', s1, EARLIER))
                pending.append(old)
                signal = provider_entered if topology == 'one_fifo' else earlier_enqueued
                await asyncio.wait_for(signal.wait(), 5)
                new = await asyncio.wait_for(offer('later', s2, LATER), 8)
                assert not old.done()
                new_row = read_turn(stack.repo, new['run_id'])
                release.set()
                old_result = await asyncio.wait_for(old, 8)
                old_row = read_turn(stack.repo, old_result['run_id'])
                active = stack.svc.memory._live('LT', 'pref.style')
                current = active['value']['value']
                report = {'topology': topology, 'enqueue': enqueued, 'earlier': old_row, 'later': new_row,
                          'current_style': current, 'current_observation': active['observed_at'], 'upstream_generation': stack.wire.n_gen,
                          'publication_joins_pass': True}
                print('M47 ' + json.dumps(report))
                assert enqueued['earlier'] < enqueued['later'] and old_row['stored'] > new_row['stored']
                if topology == 'one_fifo':
                    assert old_row['observed'] < new_row['observed']
                    assert current == 'example' and active['observed_at'] == new_row['observed']
                else:
                    assert old_row['observed'] < new_row['observed'], 'Queue delay inverted API admission timestamps'
                    assert current == 'example'
        finally:
            release.set()
            if pending:
                await asyncio.gather(*pending, return_exceptions=True)
            for pool in pools:
                await pool.drain(5)
            await stack.svc.close()

    asyncio.run(scenario())


def test_durable_worker_reuses_submission_timestamp(env, tmp_path, monkeypatch):
    provider = Provider(block_at=3)
    st = Stack(env, tmp_path, monkeypatch, provider)
    st.svc.memory = MemoryStore(st.repo, enforce=True)
    st.repo.create_session('bound')
    principal = Principal('m47', frozenset({'L'}))
    st.svc.memory.bind_session('bound', 'L', principal)
    with pytest.raises(NotDurable, match='durable_memory_sessions_unsupported'):
        st.rt.submit('bound', REQ, 'E2', st.reserve(), st.lid, principal=principal)
    st.repo.create_session('S')
    w = st.submit()
    submitted, = st.repo.q('SELECT created_at FROM wf_workflows WHERE wf_id=?', (w['wf_id'],))[0]
    st.t[0] += 5
    first = st.rt.acquire('first', w['wf_id'])
    main = st.svc._turn_main
    lines, start = inspect.getsourcelines(main)
    read_after_stamp = start + next(i for i, row in enumerate(lines) if '_c = armctl.current()' in row)
    seen = []

    def trace(frame, event, _arg):
        if event == 'call' and frame.f_code is main.__code__:
            return on_main
        return None

    def on_main(frame, event, _arg):
        if event == 'line' and frame.f_lineno == read_after_stamp:
            seen.append(frame.f_locals['admitted_at'])
        return on_main

    async def interrupt():
        job = asyncio.create_task(st.rt.execute(first))
        try:
            async with asyncio.timeout(5):
                while len(provider.calls) < 3:
                    await asyncio.sleep(.01)
            assert not job.done()
        finally:
            job.cancel()
            await asyncio.gather(job, return_exceptions=True)

    previous_trace = sys.gettrace()
    sys.settrace(trace)
    try:
        asyncio.run(interrupt())
        before = st.rt.status(w['wf_id'])
        assert before['status'] == 'running' and not before['receipts']['terminal']
        st.t[0] += 11
        assert st.rt.recover()['requeued_or_dead'] == [w['wf_id']]
        second = st.rt.acquire('second', w['wf_id'])
        provider.block_at = None
        assert asyncio.run(st.rt.execute(second))['status'] == 'completed'
    finally:
        sys.settrace(previous_trace)
    end = st.rt.status(w['wf_id'])
    assert second.epoch == 2 and end['status'] == 'succeeded'
    assert st.repo.q('SELECT COUNT(*) FROM messages WHERE run_id=? AND role=\'assistant\'', (w['run_id'],))[0][0] == 1
    assert not st.repo.q('SELECT 1 FROM mem_events WHERE run_id=?', (w['run_id'],))
    print('M47 ' + json.dumps({'case': 'durable_resume', 'submission_time': submitted, 'service_timestamps': seen,
                             'completed_epoch': second.epoch, 'publication_count': 1, 'learner_memory_unsupported': True}))
    assert seen == [submitted, submitted]
