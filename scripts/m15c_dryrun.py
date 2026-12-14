#!/usr/bin/env python
"""M15-C offline dry run of the complete evaluation pipeline against the REAL application API with scripted providers (zero live inference). Scenarios:
  clean | interrupted | inflight | cancel | exhausted | stops   (each into its own artifact directory)
  m15c_dryrun.py --scenario clean --out reports/EDUMAS3_M15C/dryrun [--groups N]
Inputs: sanctioned DEV episodes (authored pilot P121-P150, real) + SYNTHETIC stand-ins for the external locator cases (the public rows are not fetched; stand-ins carry only locator metadata)."""
import argparse, json, os, socket, sys, tempfile, threading, time, uuid
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]
import httpx

def _bound(sub: str) -> Path:
    """Codex DEV fixtures: the original workspace copy when present (must equal the bound copy), else the explicitly bound bundle (tests/fixtures/codex_bound)."""
    import hashlib as _h
    orig, bound = ROOT / "codex_assurance/reports" / sub, ROOT / "tests/fixtures/codex_bound" / sub
    man = json.loads((ROOT / "tests/fixtures/codex_bound/MANIFEST.json").read_text())["files"]
    for rel, m in man.items():
        if not rel.startswith(sub + "/"): continue
        b = bound / rel.split("/", 1)[1]
        if _h.sha256(b.read_bytes()).hexdigest() != m["sha256"]: raise RuntimeError(f"bound fixture {rel} does not match its manifest")
        o = orig / rel.split("/", 1)[1]
        if o.exists() and _h.sha256(o.read_bytes()).hexdigest() != m["sha256"]: raise RuntimeError(f"Codex fixture {rel} differs from the bound copy (re-bind explicitly)")
    return orig if all((orig / r.split("/", 1)[1]).exists() for r in man if r.startswith(sub + "/")) else bound


M15A = _bound("m15a"); M15A2 = _bound("m15a2")


def dev_inputs() -> dict:
    loc = json.loads((M15A / "PILOT_LOCATORS.json").read_text())["pilot_public_locators"]; lon = json.loads((M15A / "PILOT_LONGITUDINAL.json").read_text()); groups = []
    for x in loc:
        hint = x["source"] in ("MathDial", "MathTutorBench")
        turn = {"session": "s1", "text": f"[SYNTHETIC STAND-IN for {x['source']} {x['file']} row {x['row']} ({x['domain']})] A cart moves {x['row'] % 9 + 2} m in {x['row'] % 4 + 2} s. {'Give me a hint.' if hint else 'What is its average speed?'}",
                "intent": "hint" if hint else "solve"}
        if hint: turn.update(constraint="hint_only", student_attempt="I added the numbers.")
        groups.append({"id": x["id"], "kind": "external", "stratum": f"{x['source']}/{x['domain']}", "turns": [turn], "input_source": "synthetic_standin(locator metadata only)"})
    for e in lon:
        turns = [{"session": t["session"].split(":")[-1], "text": t["text"], "intent": t["intent"], "constraint": t["constraint"]} for t in e["turns"]]
        groups.append({"id": e["id"], "kind": "longitudinal", "stratum": "longitudinal/" + e["theme"], "turns": turns, "input_source": "authored_pilot_episode"})
    return {"schema": "m15c.dryrun-inputs.v1", "groups": groups}


def synthetic_grades(records, seed="syn"):
    import hashlib
    p = {"A0": .55, "A1": .65, "A2": .70, "A3": .75, "A4": .80}; out = {}
    for r in records:
        k = (r["group_id"], r["arm"])
        if k in out: continue
        h = int(hashlib.sha256(f"{seed}:{k}".encode()).hexdigest()[:8], 16) / 0xFFFFFFFF; out[k] = {"group_id": k[0], "arm": k[1], "task_success": int(h < p[k[1]]), "critical": int(h > 0.995), "quality": int(h * 4)}
    return list(out.values())


class App:
    """In-process real application (uvicorn thread) over scripted providers with an independent capture file."""
    def __init__(self, work: Path, revision: str, namespaces: list[str], block_gen_at=None, env_over: dict | None = None):
        import httpx as hx
        from edumas import api
        from edumas.auth import AuthRegistry
        from edumas.config import Config
        from edumas.inference import LLM, Ledger
        from edumas.service import Service
        from m15b1_support import Wire, det_embed
        from test_m15b1_integrity import EmbRaw
        self.work = Path(work); self.work.mkdir(parents=True, exist_ok=True); self.key = "runner-key-" + uuid.uuid4().hex[:8]; self.capture_path = self.work / "capture.jsonl"; self.capture_path.write_text("")
        (self.work / "auth.json").write_text(json.dumps({"keys": [{"sha256": AuthRegistry.hash_key(self.key), "principal": "runner", "learners": namespaces}]}))
        self._env_prev = {}
        for k, v in {"EDUMAS_ARMS": "1", "EDUMAS_REQUIRE_BUDGET": "1", "EDUMAS_CANDIDATE_ID": revision, "EDUMAS_SOURCE_REVISION": revision, "EDUMAS_MEMORY": "1", "EDUMAS_MEMORY_INDEX": "0", "EDUMAS_AUTH_KEYS": str(self.work / "auth.json"), "EDUMAS_RETRIEVAL": "local_alias",
                     "EDUMAS_STATE_BACKEND": "sqlite", "EDUMAS_SQLITE_PATH": str(self.work / "app.sqlite"), "EDUMAS_LEDGER_PATH": str(self.work / "ledger.json"), "EDUMAS_BUDGET_LOG": str(self.work / "b.jsonl"), "EDUMAS_CAMPAIGN_LOCK_DIR": str(self.work / "locks"), **(env_over or {})}.items(): self._env_prev.setdefault(k, os.environ.get(k)); os.environ[k] = v
        cfg = Config.load(); cfg.llm_base_url = "http://llm.invalid/v1"; cfg.embed_base_url = "http://enc.invalid/v1"; cfg.limits.request_deadline_s = 120
        s = Service(cfg=cfg, ledger_path=self.work / "ledger.json"); self.wire = Wire(); self.wire.block_gen_at = block_gen_at; cap = self.capture_path; wire = self.wire
        async def captured(request):
            kind = "enc" if request.url.path.endswith("embeddings") else "gen"
            with open(cap, "a") as f: f.write(json.dumps({"kind": kind, "phase": "start", "t": time.time()}) + "\n")      # the independent relay records every request START (before the answer), like a real proxy
            resp = await wire(request); tok = 0
            try: tok = json.loads(resp.content).get("usage", {}).get("total_tokens", 0)
            except Exception: pass
            with open(cap, "a") as f: f.write(json.dumps({"kind": kind, "phase": "end", "tokens": tok, "t": time.time(), "status": resp.status_code}) + "\n")
            return resp
        llm = LLM(cfg, Ledger(self.work / "l2.json", 10**6, 10**9)); llm.client = hx.AsyncClient(transport=hx.MockTransport(captured)); llm.input_counter = lambda m: 100
        llm.embed_sink = lambda ev: s.repo.record_embedding(s._cur_run["id"], ev); s.llm = s.exec.llm = llm; s._tok = type("T", (), {"exact": True, "count": lambda self, x: max(1, len(x) // 4)})(); s.raw_index = EmbRaw(llm, s.memory)
        api._state.clear(); api._state.update(svc=s, inflight=0, meta={}, rev=revision, tasks={}); self.svc, self.gov, self.api = s, api._gov(), api
        import uvicorn
        sock = socket.socket(); sock.bind(("127.0.0.1", 0)); self.port = sock.getsockname()[1]; sock.close()
        self.server = uvicorn.Server(uvicorn.Config(api.app, host="127.0.0.1", port=self.port, log_level="error")); self.th = threading.Thread(target=self.server.run, daemon=True); self.th.start()
        for _ in range(100):
            try:
                if httpx.get(self.url + "/health", timeout=1).status_code == 200: break
            except Exception: time.sleep(0.1)
    @property
    def url(self): return f"http://127.0.0.1:{self.port}"
    def stop(self):
        self.server.should_exit = True; self.th.join(timeout=10)
        for k, v in self._env_prev.items():      # leave no configuration behind in the calling process (tests share it)
            if v is None: os.environ.pop(k, None)
            else: os.environ[k] = v
        self.api._state.clear()


def campaign(app, plan_, revision, scale=1.0):
    from edumas.evalharness import sha
    c = plan_["ceilings"]; cid = "m15c_" + uuid.uuid4().hex[:6]
    app.gov.create_campaign(cid, revision, int(c["generation_starts"] * scale), int(c["generation_tokens"] * scale), int(c["encoder_requests"] * scale), 2, 8, 12000)
    return cid, app.gov.acquire_lease(cid, revision, "m15c-runner", ttl_s=10**6)


def make_runner(app, out, cid, lease, plan_, revision, seed, state, **kw):
    from edumas.evalharness import Runner, FileCapture, State, PER_OFFER, sha
    lock = {"schema": "m15c.lock.v1", "candidate_revision": revision, "candidate_tag": "candidate-edumas3-m15b1", "stage": plan_["stage"], "ceilings": plan_["ceilings"], "per_offer": PER_OFFER, "seed": seed, "arms": __import__("edumas.armctl", fromlist=["x"]).manifest()["arms"],
            "batch_sha256": sha(json.load(open(M15A2 / "OPERATIONAL_BATCH.json"))), "inputs_sha256": sha(plan_["groups"])}
    return Runner(api=app.url, gov=app.gov, repo=app.svc.repo, campaign=cid, lease=lease, state=state, out=out, capture=FileCapture(app.capture_path), lock=lock, key=app.key, seed=seed, **kw), lock


def scenario(name, out: Path, n_groups=None, seed="m15c-seed", ids=None, stop_after=37, block_at=7, scale_exhausted=0.45):
    from edumas.evalharness import plan, load_batch, State, reconcile, FileCapture, order_for
    from edumas import evaltables
    subprocess_rev = os.popen(f"git -C {ROOT} rev-parse HEAD").read().strip(); revision = subprocess_rev
    out.mkdir(parents=True, exist_ok=True); inputs = dev_inputs(); batch = load_batch(M15A2 / "OPERATIONAL_BATCH.json"); pl = plan(batch, inputs, "Q")
    if ids: pl["groups"] = [g for g in pl["groups"] if g["id"] in ids]; n_groups = len(pl["groups"])
    if n_groups: pl["groups"] = pl["groups"][:n_groups]; pl["offers"] = sum(len(g["turns"]) * 5 for g in pl["groups"]); from edumas.evalharness import stage_ceilings; pl["ceilings"] = stage_ceilings({a: sum(len(g["turns"]) for g in pl["groups"]) for a in ("A0", "A1", "A2", "A3", "A4")}, 6)
    ns = [f"Q-{g['id']}-{a}" for g in pl["groups"] for a in ("A0", "A1", "A2", "A3", "A4")]; report = {"scenario": name, "revision": revision, "planned_offers": pl["offers"], "ceilings": pl["ceilings"]}
    block = None
    if name == "cancel": block = block_at                       # the 7th generation request of the campaign never answers (client deadline expires -> server cancels)
    app = App(out / "app", revision, ns, block_gen_at=block)
    try:
        scale = scale_exhausted if name == "exhausted" else 1.0
        cid, lease = campaign(app, pl, revision, scale); st = State(out / "state.sqlite")
        kw = {}
        if name == "cancel": kw["offer_deadline_s"] = 3.0
        if name == "interrupted": kw["stop_after_offers"] = stop_after
        r, lock = make_runner(app, out, cid, lease, pl, revision, seed, st, **kw)
        (out / "config_lock.json").write_text(json.dumps(lock, indent=1, sort_keys=True))
        if name == "stops":
            report["stops"] = {}
            bad = dict(lock, candidate_revision="0" * 40); r2, _ = make_runner(app, out / "stop_identity", cid, lease, pl, revision, seed, State(out / "s_identity.sqlite")); r2.lock = bad; r2.lock_sha = __import__("edumas.evalharness", fromlist=["sha"]).sha(bad)
            report["stops"]["identity_mismatch"] = r2.run("Q", pl["groups"][:2]); report["stops"]["identity_mismatch"]["wire_after"] = app.wire.n_gen + app.wire.n_enc
            # unexplained traffic: an extra capture line appears inside an offer window
            r3, _ = make_runner(app, out / "stop_traffic", cid, lease, pl, revision, seed, State(out / "s_traffic.sqlite")); orig = r3.capture.since
            r3.capture.since = lambda m: orig(m) + [{"kind": "gen", "phase": "start"}]; report["stops"]["unexplained_traffic"] = r3.run("Q", pl["groups"][:2])
            # protected hint disclosure
            hg = next(g for g in pl["groups"] if g["turns"][0].get("constraint") == "hint_only"); r4, _ = make_runner(app, out / "stop_leak", cid, lease, pl, revision, seed, State(out / "s_leak.sqlite"), protected_refs={f"{hg['id']}:1": {"final_answer": "Which equation links distance"}})
            report["stops"]["protected_hint_disclosure"] = r4.run("Q", [hg])
        else:
            if name == "inflight":
                # a runner process died with offers in flight: one the server completed, one never sent
                g = pl["groups"][0]; order = order_for(seed, g["id"], 0); ids = r.reserve_block("Q", g, order); st.put_group(g["id"], 0, g["kind"], g["stratum"], order, "running", ids)
                a1, a2 = order[0], order[1]; k1, k2 = r.okey("Q", g["id"], a1, 1), r.okey("Q", g["id"], a2, 1); st.begin_offer(k1, g["id"], a1, 1); st.begin_offer(k2, g["id"], a2, 1)
                r.verify_lock(); sid = r.session(r.ns("Q", g["id"], a1), "s1"); body = {k: v for k, v in g["turns"][0].items() if k in ("text", "intent", "constraint", "student_attempt")}
                rr = httpx.post(f"{app.url}/v1/sessions/{sid}/turns?arm={a1}&resv_id={ids[a1 + '.t1']}&lease_id={lease}", json={**body, "idempotency_key": k1}, headers=r.H, timeout=30); report["inflight_precompleted_status"] = rr.status_code
            summ = r.run("Q", pl["groups"]); report["run1"] = summ
            if name in ("interrupted",):
                recs1 = st.all_records(); tabs1 = evaltables.build(recs1, synthetic_grades(recs1), {"generation_per_1k_tokens": 1.0, "encoder_per_request": 0.5}, boot=200); report["phase1_incomplete_groups"] = tabs1["groups_incomplete"]; report["phase1_offers"] = len(recs1)
                r.stop_after = None; r.sent = 0; r.stop_reason = None; wire1 = (app.wire.n_gen, app.wire.n_enc)
                r_again, _ = make_runner(app, out, cid, lease, pl, revision, seed, State(out / "state.sqlite")); summ = r_again.run("Q", pl["groups"]); report["run2"] = summ; report["wire_before_resume"] = wire1; r = r_again
        recs = st.all_records(); (out / "offers_final.json").write_text(json.dumps(recs, indent=1, sort_keys=True))
        if name != "stops":
            cap = FileCapture(app.capture_path); allcap = cap.since(0); rec = reconcile(recs, app.gov.status(cid), allcap, pl["ceilings"]); report["reconciliation"] = rec
            keys = [x["offer_key"] for x in recs]; report["unique_offer_records"] = len(set(keys)) == len(keys); report["offer_records"] = len(recs); report["status_counts"] = st.counts()
            grades = synthetic_grades(recs); (out / "grades_synthetic.json").write_text(json.dumps(grades, indent=1, sort_keys=True)); price = {"generation_per_1k_tokens": 1.0, "encoder_per_request": 0.5}
            tabs = evaltables.build(recs, grades, price); (out / "tables.json").write_text(json.dumps(tabs, indent=1, sort_keys=True)); (out / "tables.md").write_text(evaltables.to_markdown(tabs)); (out / "tables.csv").write_text(evaltables.to_csv(tabs))
            report["groups_complete"] = tabs["groups_complete"]; report["groups_incomplete"] = tabs["groups_incomplete"]
            gl = [st.group(g["id"]) for g in pl["groups"] if st.group(g["id"])]; report["order_balance"] = evaltables.order_balance(gl)
        (out / "campaign_status.json").write_text(json.dumps(app.gov.status(cid), indent=1, sort_keys=True, default=str)); report["wire_total"] = {"generation": app.wire.n_gen, "encoder": app.wire.n_enc, "peak_in_flight": app.wire.peak}
    finally:
        try: app.wire.gate.set()
        except Exception: pass
        app.stop()
    (out / "report.json").write_text(json.dumps(report, indent=1, sort_keys=True, default=str)); return report


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--scenario", required=True); ap.add_argument("--out", required=True); ap.add_argument("--groups", type=int); ap.add_argument("--ids", nargs="*"); a = ap.parse_args()
    rep = scenario(a.scenario, Path(a.out) / a.scenario, a.groups, ids=a.ids); print(json.dumps({k: v for k, v in rep.items() if k in ("scenario", "offer_records", "unique_offer_records", "groups_complete", "groups_incomplete", "reconciliation", "wire_total")}, indent=1, default=str)[:2500])
