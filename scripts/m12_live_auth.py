"""E81-D: authenticated application validation against the REAL FastAPI app (uvicorn) + PostgreSQL (isolated schema edumas_m12d) + Qdrant (prefix m12d_) on localhost.
Phase INFRA uses a SCRIPTED model (stub server; not LLM evidence). Phase LIVE uses the real BF16 endpoint for authorized retrieval/injection correctness (needs the M8.2 campaign env).
API keys are generated at runtime and never written to receipts. usage: m82_live_auth.py --phase infra|live"""
import argparse, asyncio, hashlib, json, os, secrets, signal, subprocess, sys
from pathlib import Path
import httpx
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT / "src"))
OUT = ROOT / "reports/EDUMAS3_M12/live_auth"; OUT.mkdir(parents=True, exist_ok=True)
SCHEMA = "edumas_m12d"; PORT = 8941; STUB = 8931; BASE = f"http://127.0.0.1:{PORT}"
KEYS = {n: "k_" + secrets.token_urlsafe(24) for n in ("A", "A2", "B", "ADM")}
H = {n: {"Authorization": f"Bearer {k}"} for n, k in KEYS.items()}
procs: dict = {}; R = {"phase": None, "tests": {}, "scripted_model": None}


def keyfile():
    p = OUT / ".keys_runtime.json"   # hashed keys only; deleted at the end
    p.write_text(json.dumps({"keys": [{"sha256": hashlib.sha256(KEYS["A"].encode()).hexdigest(), "principal": "pA", "learners": ["LA"]}, {"sha256": hashlib.sha256(KEYS["A2"].encode()).hexdigest(), "principal": "pA2", "learners": ["LA"]},
                                      {"sha256": hashlib.sha256(KEYS["B"].encode()).hexdigest(), "principal": "pB", "learners": ["LB"]}, {"sha256": hashlib.sha256(KEYS["ADM"].encode()).hexdigest(), "principal": "adm", "learners": [], "admin": True}]}))
    os.chmod(p, 0o600); return str(p)


def start(name, cmd, env):
    procs[name] = subprocess.Popen(cmd, env=env, stdout=open(OUT / f"{name}.log", "a"), stderr=subprocess.STDOUT, cwd=ROOT, start_new_session=True)


def kill(name, sig=signal.SIGKILL):
    p = procs.pop(name, None)
    if p:
        try: os.killpg(p.pid, sig)
        except Exception: pass


def app_env(phase, admin=False, qdrant=None, extra=None):
    e = {**os.environ, "EDUMAS_STATE_BACKEND": "postgres", "EDUMAS_PG_SCHEMA": SCHEMA, "EDUMAS_QDRANT_PREFIX": "m12d_", "EDUMAS_MEMORY": "1", "EDUMAS_MEMORY_INDEX": "1", "EDUMAS_AUTH_KEYS": keyfile(), "EDUMAS_RECORD_PROMPTS": "1",
         "EDUMAS_RETRIEVAL": "local_alias", "EDUMAS_DEADLINE_S": "120", "EDUMAS_NODE_TIMEOUT_S": "60", "EDUMAS_SKILLS": "0", "EDUMAS_SOURCE_REVISION": subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, cwd=ROOT).stdout.strip()}
    e.pop("EDUMAS_ADMIN_ENDPOINTS", None)
    if admin: e["EDUMAS_ADMIN_ENDPOINTS"] = "1"
    if qdrant: e["EDUMAS_QDRANT_URL"] = qdrant
    if phase == "infra":
        e.update(EDUMAS_LLM_BASE_URL=f"http://127.0.0.1:{STUB}/v1", EDUMAS_LLM_MODEL="stub", EDUMAS_LEDGER_PATH=str(ROOT / "data/ledger_m82_infra.json"), EDUMAS_MAX_ATTEMPTS="100000", EDUMAS_MAX_TOKENS="100000000", EDUMAS_BUDGET_LOG=str(OUT / "infra_budget.jsonl"))
    if extra: e.update(extra)
    return e


async def up():
    async with httpx.AsyncClient() as c:
        for _ in range(120):
            try:
                if (await c.get(BASE + "/health", timeout=2)).status_code == 200: return
            except Exception: await asyncio.sleep(0.5)
    raise RuntimeError("app not up")


def launch(phase, **kw):
    kill("app"); start("app", [str(ROOT / ".venv/bin/uvicorn"), "edumas.api:app", "--host", "127.0.0.1", "--port", str(PORT), "--app-dir", "src", "--log-level", "warning"], app_env(phase, **kw))


def pg(sql, args=()):
    import psycopg
    from edumas.config import Config
    with psycopg.connect(Config.load().postgres_dsn) as c:
        c.execute(f"SET search_path TO {SCHEMA}, public"); return c.execute(sql, args).fetchall()


def snapshot():
    """Durable-state fingerprint of learner data (fresh connection)."""
    rows = {t: pg(f"SELECT COUNT(*) FROM {t}")[0][0] for t in ("sessions", "runs", "mem_session_owner", "mem_events", "mem_items", "mem_evidence", "messages")}
    rows["items_hash"] = hashlib.sha256(json.dumps(pg("SELECT item_id, learner_id, status, version FROM mem_items ORDER BY item_id"), default=str).encode()).hexdigest()[:16]
    return rows


TURN = {"text": "Solve 3x + 2 = 11 using a hint only.", "student_attempt": "x = 4", "intent": "hint", "constraint": "hint_only"}


async def main(phase):
    R["phase"] = phase
    if phase == "live" and (os.environ.get("M81_LIVE_AUTHORIZED") != "1" or "m82" not in os.environ.get("EDUMAS_LEDGER_PATH", "")): sys.exit("REFUSED: live phase needs configs/config_M82.env")
    if phase == "infra": start("stub", [sys.executable, "scripts/stub_llm_server.py", str(STUB)], {**os.environ, "STUB_DELAY": "0"}); R["scripted_model"] = "SCRIPTED stub (scripts/stub_llm_server.py): infrastructure evidence only, not LLM evidence"
    launch(phase); await up()
    async with httpx.AsyncClient(timeout=180) as c:
        T = R["tests"]
        async def post(path, who=None, **j): return await c.post(BASE + path, json=j.get("json"), headers=H[who] if who else {})
        async def sess(who, learner, **extra): return await c.post(BASE + "/v1/sessions", json={"learner_id": learner, **extra}, headers=H[who] if who else {})
        # 1 authenticated / unauthenticated / wrong-learner session creation (+ durable state unchanged by denials)
        s0 = snapshot(); r_none, r_b, r_bad = await sess(None, "LA"), await sess("B", "LA"), await c.post(BASE + "/v1/sessions", json={"learner_id": "LA"}, headers={"Authorization": "Bearer wrong"})
        s1 = snapshot(); okA = await sess("A", "LA"); sidA = okA.json()["session_id"]; okB = await sess("B", "LB"); sidB = okB.json()["session_id"]
        T["D1_session_creation"] = {"no_key": r_none.status_code, "wrong_learner": r_b.status_code, "bad_key": r_bad.status_code, "A_ok": okA.status_code, "B_ok": okB.status_code, "state_unchanged_by_denials": s0 == s1, "pass": [r_none.status_code, r_b.status_code, r_bad.status_code, okA.status_code, okB.status_code] == [401, 403, 401, 200, 200] and s0 == s1}
        # 2 turn submission: unauthenticated, other learner, same learner but different principal (cross-principal), and no run/side effect
        pre = snapshot(); rs = {n: await c.post(f"{BASE}/v1/sessions/{sidA}/turns", json={**TURN, "idempotency_key": "kx"}, headers=H[n] if n else {}) for n in (None, "B", "A2")}; post_ = snapshot()
        T["D2_unauthorized_turns_and_cross_principal"] = {"codes": {str(k): v.status_code for k, v in rs.items()}, "state_unchanged": pre == post_, "pass": [v.status_code for v in rs.values()] == [401, 403, 403] and pre == post_}
        # 3 authorized turn A (stores a preference), idempotency replay by owner, cross-principal replay denied, key reuse from B's own session conflicts without disclosure
        ra = await c.post(f"{BASE}/v1/sessions/{sidA}/turns", json={**TURN, "text": TURN["text"] + " I prefer short hints.", "idempotency_key": "k-shared"}, headers=H["A"])
        rep = await c.post(f"{BASE}/v1/sessions/{sidA}/turns", json={**TURN, "idempotency_key": "k-shared"}, headers=H["A"]); xp = await c.post(f"{BASE}/v1/sessions/{sidA}/turns", json={**TURN, "idempotency_key": "k-shared"}, headers=H["A2"])
        xs = await c.post(f"{BASE}/v1/sessions/{sidB}/turns", json={**TURN, "idempotency_key": "k-shared"}, headers=H["B"])
        leak = [t for t in (xp.text, xs.text) if ra.json().get("run_id", "x") in t or (ra.json().get("answer") and ra.json()["answer"] in t)]
        T["D3_authorized_turn_replay_and_key_reuse"] = {"A_turn": ra.status_code, "owner_replay": [rep.status_code, rep.json().get("run_id") == ra.json().get("run_id")], "cross_principal_replay": xp.status_code, "cross_session_key_reuse_B": xs.status_code,
                                                         "foreign_data_in_denied_bodies": len(leak), "pass": ra.status_code == 200 and rep.status_code == 200 and rep.json().get("run_id") == ra.json().get("run_id") and xp.status_code == 403 and xs.status_code in (409,) and not leak}
        # 4 cross-learner retrieval: B asks; no A memory delivered (outbound evidence from the real request bytes' memory refs)
        a_items = pg("SELECT item_id FROM mem_items WHERE learner_id='LA'")
        rb = await c.post(f"{BASE}/v1/sessions/{sidB}/turns", json={**TURN, "text": TURN["text"] + " "}, headers=H["B"])
        b_refs = pg("SELECT memory_refs_json FROM outbound_evidence WHERE run_id=%s", (rb.json().get("run_id"),)); b_blob = json.dumps(b_refs)
        T["D4_cross_learner_retrieval"] = {"B_turn": rb.status_code, "A_items_exist": len(a_items), "A_item_ids_in_B_outbound_memory_refs": [i[0] for i in a_items if i[0] in b_blob], "B_access_events_on_A_items": pg("SELECT COUNT(*) FROM mem_access_events WHERE learner_id='LB' AND item_id = ANY(%s)", ([i[0] for i in a_items],))[0][0],
                                           "pass": rb.status_code == 200 and not [i for i in a_items if i[0] in b_blob]}
        # 5 admin endpoints default-disabled (404 for every principal, incl. admin), state untouched
        pre = snapshot(); codes = [(await c.delete(BASE + "/v1/learners/LA/memory", headers=H[n])).status_code for n in ("A", "B", "ADM")] + [(await c.post(BASE + "/v1/learners/LA/memory/consolidate", headers=H["A"])).status_code]
        T["D5_admin_disabled_by_default"] = {"codes": codes, "state_unchanged": pre == snapshot(), "pass": codes == [404, 404, 404, 404] and pre == snapshot()}
        # 6 concurrent negative controls: 24 unauthorized/foreign requests + 8 authorized distinct-session turns + same-session race
        pre = snapshot(); sids = [(await sess("A", "LA", idempotency_key=f"c{i}")).json()["session_id"] for i in range(6)]; mid = snapshot()
        neg = [c.post(f"{BASE}/v1/sessions/{sidA}/turns", json={**TURN, "idempotency_key": f"n{i}"}, headers=H[["B", "A2"][i % 2]]) for i in range(12)] + [c.delete(BASE + "/v1/learners/LA/memory", headers=H["B"]) for _ in range(6)] + [sess("B", "LA") for _ in range(6)]
        pos = [c.post(f"{BASE}/v1/sessions/{s}/turns", json={**TURN, "idempotency_key": f"p{i}"}, headers=H["A"]) for i, s in enumerate(sids)]
        got = await asyncio.gather(*neg, *pos, return_exceptions=True); negc = [g.status_code for g in got[:24]]; posc = [g.status_code for g in got[24:]]
        race = await asyncio.gather(*[c.post(f"{BASE}/v1/sessions/{sids[0]}/turns", json={**TURN, "text": TURN["text"] + f" r{i}"}, headers=H["A"]) for i in range(2)])
        runs_after = pg("SELECT status, COUNT(*) FROM runs GROUP BY status")
        T["D6_concurrent_negative_controls"] = {"unauthorized_codes": sorted(set(negc)), "authorized_codes": sorted(set(posc)), "race_codes": sorted(r.status_code for r in race), "run_status_counts": runs_after, "no_running_rows": not [r for r in runs_after if r[0] == "running"],
                                                "pass": set(negc) <= {401, 403, 404} and set(posc) == {200} and sorted(r.status_code for r in race) in ([200, 409], [200, 200]) and not [r for r in runs_after if r[0] == "running"]}
        # 7 interrupted outbox sync: app with a DEAD Qdrant -> consolidate fails to index, authoritative state intact; restart with real Qdrant -> exactly-once drain
        launch(phase, admin=True, qdrant="http://127.0.0.1:1"); await up(); pend0 = pg("SELECT COUNT(*) FROM mem_index_outbox WHERE status='pending'")[0][0]; items0 = pg("SELECT COUNT(*) FROM mem_items WHERE status='active'")[0][0]
        cons1 = await c.post(BASE + "/v1/learners/LA/memory/consolidate", headers=H["A"]); pend1 = pg("SELECT COUNT(*) FROM mem_index_outbox WHERE status='pending'")[0][0]; items1 = pg("SELECT COUNT(*) FROM mem_items WHERE status='active'")[0][0]
        kill("app"); launch(phase, admin=True); await up()
        cons2 = await c.post(BASE + "/v1/learners/LA/memory/consolidate", headers=H["A"]); cons3 = await c.post(BASE + "/v1/learners/LA/memory/consolidate", headers=H["A"])
        pend2 = pg("SELECT COUNT(*) FROM mem_index_outbox WHERE status='pending' AND learner_id='LA'")[0][0]
        T["D7_interrupted_outbox_sync"] = {"pending_before": pend0, "after_failed_sync_pending": pend1, "active_items_unchanged_by_failed_sync": items0 == items1, "after_recovery_pending_LA": pend2, "consolidate_status": [cons1.status_code, cons2.status_code, cons3.status_code],
                                           "pass": pend0 >= 1 and pend1 >= 1 and items0 == items1 and pend2 == 0}
        # 8 stale vector rejection: preference updated after its vector was indexed; the old vector must never be injected
        from qdrant_client import QdrantClient
        from edumas.config import Config
        q = QdrantClient(url=Config.load().qdrant_url, timeout=20); col = "m12d_edumas3_memory_v1"
        pts_before = q.count(col, exact=True).count if col in {x.name for x in q.get_collections().collections} else 0
        sidA3 = (await sess("A", "LA")).json()["session_id"]; rr = await c.post(f"{BASE}/v1/sessions/{sidA3}/turns", json={**TURN, "text": TURN["text"] + " Actually, I changed my mind. I prefer detailed step-by-step explanations."}, headers=H["A"])
        old = pg("SELECT item_id, status, version FROM mem_items WHERE learner_id='LA' AND key='pref.length' ORDER BY created_at")
        sidA4 = (await sess("A", "LA")).json()["session_id"]; r4 = await c.post(f"{BASE}/v1/sessions/{sidA4}/turns", json={**TURN}, headers=H["A"])
        refs = json.dumps(pg("SELECT memory_refs_json FROM outbound_evidence WHERE run_id=%s", (r4.json().get("run_id"),))); superseded = [o[0] for o in old if o[1] == "superseded"]; active = [o[0] for o in old if o[1] == "active"]
        T["D8_stale_vector_rejected"] = {"vectors_before": pts_before, "superseded_items": len(superseded), "active_items": len(active), "stale_item_in_outbound_refs": [i for i in superseded if i in refs], "active_item_delivered": bool(active and active[0] in refs), "pass": bool(superseded) and not [i for i in superseded if i in refs] and bool(active and active[0] in refs)}
        sidA5 = (await sess("A", "LA")).json()["session_id"]; r5 = await c.post(f"{BASE}/v1/sessions/{sidA5}/turns", json={"text": "Please help me understand 3x + 2 = 11.", "student_attempt": "x = 4", "intent": "explain"}, headers=H["A"])   # M12: same learner, a request that neither says nor implies hint-only
        refs5 = json.dumps(pg("SELECT memory_refs_json FROM outbound_evidence WHERE run_id=%s", (r5.json().get("run_id"),)))
        T["D8b_active_delivered_when_compatible"] = {"stale_item_in_outbound_refs": [i for i in superseded if i in refs5], "active_item_delivered": bool(active and active[0] in refs5), "note": "D8 uses hint_only, under which M8.3 deliberately withholds the completeness preference 'detailed step-by-step'; D8b removes only that conflict",
                                                      "pass": bool(active and active[0] in refs5) and not [i for i in superseded if i in refs5]}
        # 9 cross-learner erase / consolidate when admin endpoints are ENABLED: B cannot touch LA; A erases LA; LB intact; durable reread
        pre_b = pg("SELECT COUNT(*) FROM mem_items WHERE learner_id='LB' AND status<>'deleted'")[0][0]
        eb, cb = await c.delete(BASE + "/v1/learners/LA/memory", headers=H["B"]), await c.post(BASE + "/v1/learners/LA/memory/consolidate", headers=H["B"]); eu = await c.delete(BASE + "/v1/learners/LA/memory")
        la_before = pg("SELECT COUNT(*) FROM mem_items WHERE learner_id='LA' AND status<>'deleted'")[0][0]; ea = await c.delete(BASE + "/v1/learners/LA/memory", headers=H["A"])
        la_after = pg("SELECT COUNT(*) FROM mem_items WHERE learner_id='LA' AND status<>'deleted'")[0][0]; lb_after = pg("SELECT COUNT(*) FROM mem_items WHERE learner_id='LB' AND status<>'deleted'")[0][0]
        pts_la = q.count(col, count_filter=__import__("qdrant_client.models", fromlist=["Filter"]).Filter(must=[__import__("qdrant_client.models", fromlist=["FieldCondition"]).FieldCondition(key="learner_id", match=__import__("qdrant_client.models", fromlist=["MatchValue"]).MatchValue(value="LA"))]), exact=True).count
        T["D9_cross_learner_erase_consolidate"] = {"B_erase": eb.status_code, "B_consolidate": cb.status_code, "no_key_erase": eu.status_code, "A_erase": ea.status_code, "LA_items_before_after": [la_before, la_after], "LB_items_before_after": [pre_b, lb_after],
                                                    "LA_vectors_after_erase": pts_la, "pass": [eb.status_code, cb.status_code, eu.status_code, ea.status_code] == [403, 403, 401, 200] and la_before > 0 and la_after == 0 and pre_b == lb_after and pts_la == 0}
        # 10 receipts: immutable, secret-free
        rec = pg("SELECT run_id, receipt_json FROM run_receipts LIMIT 200"); blob = "\n".join(r[1] for r in rec)
        try: pg("UPDATE run_receipts SET receipt_json='{}'"); mut = False
        except Exception as e: mut = "immutable" in str(e)
        T["D10_receipts_immutable_and_secret_free"] = {"receipts": len(rec), "contains_api_key_material": any(k in blob for k in KEYS.values()), "contains_dsn_password_marker": "password" in blob.lower(), "update_refused": mut,
                                                       "pass": len(rec) >= 5 and not any(k in blob for k in KEYS.values()) and "password" not in blob.lower() and mut}
        if phase == "live":   # real model: authorized retrieval and injection correctness (full DAG, real prompts hashed + bodies stored in this namespace)
            L = {}
            sA1 = (await sess("A", "LA")).json()["session_id"]; r1 = await c.post(f"{BASE}/v1/sessions/{sA1}/turns", json={**TURN, "text": TURN["text"] + " I prefer detailed step-by-step explanations."}, headers=H["A"])
            sA2 = (await sess("A", "LA")).json()["session_id"]; r2 = await c.post(f"{BASE}/v1/sessions/{sA2}/turns", json=TURN, headers=H["A"]); sB2 = (await sess("B", "LB")).json()["session_id"]; r3 = await c.post(f"{BASE}/v1/sessions/{sB2}/turns", json=TURN, headers=H["B"])
            for name, r in (("A_s2", r2), ("B_s2", r3)):
                ev = {e["kind"]: e["data"] for e in (await c.get(f"{BASE}/v1/runs/{r.json()['run_id']}", headers=H["A"])).json()["events"]} if False else {}
            def delivered(run):
                rows = pg("SELECT role, node, memory_refs_json, request_sha256, body_json FROM outbound_evidence WHERE run_id=%s", (run,)); out = {}
                for role, node, refs, sha, body in rows: out.setdefault(role or node, []).append({"memory_refs": json.loads(refs), "request_sha256": sha, "memory_in_prompt": any("LEARNER MEMORY" in m["content"] for m in json.loads(body or "[]"))})
                return out
            dA, dB = delivered(r2.json()["run_id"]), delivered(r3.json()["run_id"]); itemsA = pg("SELECT item_id, version, status FROM mem_items WHERE learner_id='LA' AND key='pref.length' AND status='active'")
            ev_rows = {k: pg("SELECT data_json FROM events WHERE run_id=%s AND kind=%s", (r2.json()["run_id"], k)) for k in ("memory_retrieval", "memory_injection", "memory_validation", "memory_delivery", "memory_utilization")}
            L = {"turn1": r1.status_code, "turn2_A": r2.status_code, "turn2_B": r3.status_code, "A_active_pref_items": itemsA, "A_delivered": dA, "B_delivered": dB, "events_A_s2": {k: [json.loads(x[0]) for x in v] for k, v in ev_rows.items()}}
            injected = any(itemsA and itemsA[0][0] == rf["id"] for roles in dA.values() for e in roles for rf in e["memory_refs"]); b_has = any(e["memory_refs"] for roles in dB.values() for e in roles)
            T["D11_live_authorized_retrieval_and_injection"] = {**L, "A_pref_item_present_in_outbound_bytes": injected, "B_has_any_memory_refs": b_has, "pass": r1.status_code == 200 and r2.status_code == 200 and injected and not b_has}
    R["all_pass"] = all(t["pass"] for t in R["tests"].values())
    (OUT / f"results_{phase}.json").write_text(json.dumps(R, indent=1, default=str)); print(json.dumps({k: v["pass"] for k, v in R["tests"].items()}), R["all_pass"])


ap = argparse.ArgumentParser(); ap.add_argument("--phase", required=True, choices=["infra", "live"]); a = ap.parse_args()
try: asyncio.run(main(a.phase))
finally:
    for n in list(procs): kill(n)
    try: (OUT / ".keys_runtime.json").unlink()
    except Exception: pass
