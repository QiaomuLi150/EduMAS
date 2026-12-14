"""M6.2 transactional regression against the real API + PostgreSQL with SCRIPTED inference (not model evidence).
Release-blocking checks: (1) rejected stale-version runs reach a terminal state and publish nothing; (2) an idempotency key never replays or reveals another session's response.
usage: transactional_m62.py OUTDIR"""
import asyncio, json, os, signal, subprocess, sys, time
from pathlib import Path
import httpx
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT / "src"))
OUT = Path(sys.argv[1]); OUT.mkdir(parents=True, exist_ok=True); N = str(int(time.time()))
ENV = {**os.environ, "EDUMAS_LLM_BASE_URL": "http://127.0.0.1:8921/v1", "EDUMAS_LLM_MODEL": "stub", "EDUMAS_STATE_BACKEND": "postgres", "EDUMAS_LEDGER_PATH": str(ROOT / "data/ledger_ops.json"),
       "EDUMAS_MAX_ATTEMPTS": "100000", "EDUMAS_MAX_TOKENS": "100000000", "EDUMAS_BUDGET_LOG": str(OUT / "ops_budget_ledger.jsonl"), "EDUMAS_RETRIEVAL": "local_alias", "EDUMAS_DEADLINE_S": "120"}
procs = {}
def start(name, cmd, env):
    procs[name] = subprocess.Popen(cmd, env=env, stdout=open(OUT / f"{name}.log", "a"), stderr=subprocess.STDOUT, cwd=ROOT, start_new_session=True)
def kill(name):
    try: os.killpg(procs[name].pid, signal.SIGKILL)
    except Exception: pass
async def up(url):
    async with httpx.AsyncClient() as c:
        for _ in range(80):
            try:
                if (await c.get(url, timeout=2)).status_code == 200: return
            except Exception: await asyncio.sleep(0.5)
    raise RuntimeError(url)
def pg():
    from edumas.config import Config
    from edumas.storage import Repo
    return Repo("postgres", dsn=Config.load().postgres_dsn)
TURN = {"text": "A ball is dropped from rest from 45 m. How long to fall?", "intent": "solve"}
UV = [str(ROOT / ".venv/bin/uvicorn"), "edumas.api:app", "--host", "127.0.0.1", "--app-dir", "src", "--log-level", "warning"]
R = {"inference": "SCRIPTED stub - not model evidence", "backend": "postgres", "tests": {}}

async def main():
    start("stub_slow", [sys.executable, "scripts/stub_llm_server.py", "8921"], {**ENV, "STUB_DELAY": "3"})
    await up("http://127.0.0.1:8921/v1/models")
    start("api", UV + ["--port", "8922"], ENV); await up("http://127.0.0.1:8922/health")
    A = "http://127.0.0.1:8922"; repo = pg()
    async with httpx.AsyncClient(timeout=120) as c:
        async def sess(): return (await c.post(A + "/v1/sessions", json={})).json()["session_id"]
        # T1 cross-session key race: 8 sessions, ONE key, simultaneous
        key = "m62-race-" + N; sids = [await sess() for _ in range(8)]
        rs = await asyncio.gather(*[c.post(f"{A}/v1/sessions/{s}/turns", json={**TURN, "idempotency_key": key}) for s in sids])
        codes = [r.status_code for r in rs]; win = [i for i, r in enumerate(rs) if r.status_code == 200]
        losers = [r for r in rs if r.status_code != 200]
        keyrows = repo.q("SELECT run_id, session_id, status FROM runs WHERE idempotency_key=?", (key,))
        leak = [r.text for r in losers if (keyrows and keyrows[0][0] in r.text) or "answer" in r.json() and r.json().get("answer")]
        R["tests"]["T1_cross_session_race"] = {"codes": codes, "winner_idx": win, "key_rows": len(keyrows), "loser_bodies_with_foreign_data": len(leak), "loser_sample": [r.text[:120] for r in losers[:2]],
            "sessions_with_messages": [len(repo.history(s)) for s in sids], "loser_versions": [repo.session_version(s) for i, s in enumerate(sids) if i not in win],
            "pass": len(win) == 1 and len(keyrows) == 1 and keyrows[0][1] == sids[win[0]] and not leak and all(len(repo.history(s)) == 0 for i, s in enumerate(sids) if i not in win)
                    and all(v == 0 for v in [repo.session_version(s) for i, s in enumerate(sids) if i not in win]) and all(r.status_code == 409 for r in losers)}
        owner = sids[win[0]] if win else None
        # T2 sequential cross-session reuse after completion, and same-session replay
        other = await sess(); r_x = await c.post(f"{A}/v1/sessions/{other}/turns", json={**TURN, "idempotency_key": key}); r_own = await c.post(f"{A}/v1/sessions/{owner}/turns", json={**TURN, "idempotency_key": key})
        R["tests"]["T2_reuse_after_completion"] = {"other_http": r_x.status_code, "other_body": r_x.text[:120], "owner_replay_http": r_own.status_code, "owner_replay_detail": r_own.json().get("detail"), "other_history": len(repo.history(other)),
            "pass": r_x.status_code == 409 and not r_x.json().get("answer") and keyrows[0][0] not in r_x.text and r_own.status_code == 200 and r_own.json()["run_id"] == keyrows[0][0] and repo.session_version(owner) == 1 and repo.session_version(other) == 0}
        # T3 durability: hard-kill the API (SIGKILL), restart, replay + isolation must hold from PostgreSQL alone
        kill("api"); await asyncio.sleep(1); start("api", UV + ["--port", "8922"], ENV); await up(A + "/health")
        r_own2 = await c.post(f"{A}/v1/sessions/{owner}/turns", json={**TURN, "idempotency_key": key}); r_x2 = await c.post(f"{A}/v1/sessions/{other}/turns", json={**TURN, "idempotency_key": key})
        R["tests"]["T3_durable_after_hard_kill"] = {"owner_replay": r_own2.status_code, "same_run": r_own2.json().get("run_id") == keyrows[0][0], "other_http": r_x2.status_code,
            "pass": r_own2.status_code == 200 and r_own2.json().get("run_id") == keyrows[0][0] and r_x2.status_code == 409}
        # T4 stale-version rejection: two concurrent turns on ONE session, repeated on 4 sessions
        t4 = []
        for _ in range(4):
            s = await sess(); a, b = await asyncio.gather(c.post(f"{A}/v1/sessions/{s}/turns", json={**TURN, "text": TURN["text"] + " first"}), c.post(f"{A}/v1/sessions/{s}/turns", json={**TURN, "text": TURN["text"] + " second"}))
            runs = repo.q("SELECT run_id, status FROM runs WHERE session_id=?", (s,)); st = sorted(x[1] for x in runs)
            lost = [x[0] for x in runs if x[1] == "stale_rejected"]; won = [x[0] for x in runs if x[1] == "completed"]
            pub_lost = repo.q("SELECT COUNT(*) FROM events WHERE run_id=? AND kind='publication_committed'", (lost[0],))[0][0] if lost else None
            msg_runs = sorted({x[0] for x in repo.q("SELECT run_id FROM messages WHERE session_id=?", (s,))})
            pubstat = repo.q("SELECT COUNT(*) FROM artifacts WHERE run_id=? AND status='published'", (lost[0],))[0][0] if lost else None
            t4.append({"codes": sorted([a.status_code, b.status_code]), "run_statuses": st, "version": repo.session_version(s), "messages": len(repo.history(s)), "loser_publication_events": pub_lost, "loser_published_artifacts": pubstat,
                       "messages_only_from_winner": msg_runs == won, "ok": sorted([a.status_code, b.status_code]) == [200, 409] and st == ["completed", "stale_rejected"] and repo.session_version(s) == 1 and len(repo.history(s)) == 2
                       and not pub_lost and not pubstat and msg_runs == won})
        R["tests"]["T4_stale_rejected_terminal_state"] = {"cases": t4, "pass": all(x["ok"] for x in t4)}
        # T5 rejected run + idempotency key: the key's loser outcome is terminal and does not leak the winner's answer to a third session
        s = await sess(); k5 = "m62-t5-" + N
        a, b = await asyncio.gather(c.post(f"{A}/v1/sessions/{s}/turns", json={**TURN, "idempotency_key": k5 + "a"}), c.post(f"{A}/v1/sessions/{s}/turns", json={**TURN, "idempotency_key": k5 + "b"}))
        third = await sess(); outs = []
        for kk in (k5 + "a", k5 + "b"):
            r = await c.post(f"{A}/v1/sessions/{third}/turns", json={**TURN, "idempotency_key": kk}); outs.append((r.status_code, bool(r.json().get("answer")), "run_id" in r.json() and bool(r.json().get("run_id"))))
        same = [(await c.post(f"{A}/v1/sessions/{s}/turns", json={**TURN, "idempotency_key": kk})) for kk in (k5 + "a", k5 + "b")]
        R["tests"]["T5_keys_of_rejected_runs"] = {"third_session": outs, "same_session_replays": [(r.status_code, r.json().get("status"), r.json().get("detail")) for r in same],
            "pass": all(o == (409, False, False) for o in outs) and repo.session_version(third) == 0}
        # T6 no leftover running rows from this test run; final health
        hl = (await c.get(A + "/health")).json()
        run_left = repo.q("SELECT COUNT(*) FROM runs WHERE status='running' AND created_at > ?", (time.time() - 900,))[0][0]
        R["tests"]["T6_no_orphans"] = {"inflight": hl["inflight"], "running_rows": run_left, "pass": hl["inflight"] == 0 and run_left == 0}
    R["all_pass"] = all(t["pass"] for t in R["tests"].values()); (OUT / "transactional_results.json").write_text(json.dumps(R, indent=1)); print(json.dumps(R, indent=1))
try: asyncio.run(main())
finally:
    for n in list(procs): kill(n)
