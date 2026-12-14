#!/usr/bin/env python
"""Strict, INDEPENDENT enforcement and reconciliation for a sealed memory qualification, WITHOUT modifying the sealed runner (v2, M17-A).

v2 closes the Codex M17-B fail-open findings (codex_assurance/reports/m17b/STRICT_ENCODER_ASSURANCE.md, strict_probes.py):
  * usage is never coerced: prompt_tokens / total_tokens must be JSON integers (not bool, not float, not string); a malformed usage object, a non-numeric
    count, an undecodable body or conflicting prompt/total counts produce a TERMINAL row (invalid_usage / conflicting_usage), never an exception without a row
  * every admitted start produces exactly one terminal row (try/finally); in-flight returns to zero
  * serial execution is enforced at the REGISTERED request's max_in_flight (1 for 62cd9871...), and a cross-process SHARED SLOT LOCK (fcntl, --slot-lock) is held
    for the whole campaign so a second campaign on the same host is refused (coordination point for the shared inference window)
  * in-process evidence is captured BEFORE the runner drops its schema: the per-dispatch journal rows (Governor res_dispatches) and the FINAL ledger snapshot
    (Governor.status after settle: reserved_* , active_slots, overrun, invariant, admission gate)
  * verify recomputes counts, totals, outcomes and the sequence from the RAW observer rows (the summary must equal the recomputation), joins them 1:1 to the
    journal rows (committed == est_tokens, reported == actual_tokens, no 'dispatched'/unknown journal rows, no unexplained dispatch), requires the exact screen
    names with boolean True values, and requires complete settlement. Anything missing, extra or malformed FAILS.

  m16_qual_strict.py observe --runner-root CLEAN_CHECKOUT --expect-hash H [--runner m15mem_qualification|m42_qualification] [--slot-lock PATH] -- --mode live --authorization SIGNED.json --out DIR
  m16_qual_strict.py verify  --runner-root CLEAN_CHECKOUT --expect-hash H [--runner ...] --out DIR
The observer never sends anything itself and never retries."""
from __future__ import annotations
import argparse, asyncio, hashlib, json, os, runpy, sys, threading
from pathlib import Path

EXPECTED = {"requests": 146, "tokens": 1993, "generation": 0, "max_in_flight": 1}
GEN_PATHS = ("/chat/completions", "/completions")
OUTCOMES = ("matched", "mismatched", "unreported", "invalid_usage", "conflicting_usage", "http_error", "unknown_outcome")
RUNNERS = {      # runner module -> exact required screen names (verify FAILS on any missing, extra or non-True entry)
    "m15mem_qualification": {"part_a": {"recall_at_6", "newest_present", "mrr", "foreign", "deleted", "budget", "certified", "chronology"}, "part_b": {"zero_tolerance", "budget"}},
    "m42_qualification": {"part_a": {"violations", "stale_unmarked", "budget", "certified"}, "part_b": {"zero_tolerance", "budget"}, "part_c": {"residual", "certified"}},
    "m43_qualification": {"part_a": {"violations", "stale_unmarked", "budget", "certified"}, "part_b": {"zero_tolerance", "budget"}, "part_c": {"residual", "certified"}}}
REQUIRED_SCREENS = RUNNERS["m15mem_qualification"]
WRAPPER_SHA256 = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()


def _load_runner(root: Path, name: str = "m15mem_qualification"):
    sys.path.insert(0, str(root / "src")); sys.path.insert(0, str(root / "scripts"))
    import importlib
    return importlib.import_module(name)


def _expected(req) -> dict:
    """Ceilings come from the REGISTERED request itself (146 / 1,993 / serial for 62cd9871...)."""
    r = req["resources"]; return {"requests": r["encoder_requests"], "tokens": r["encoder_input_tokens_exact"], "generation": r["generation_requests"], "max_in_flight": int(r.get("max_in_flight", 1))}


def _texts_sha(texts): return hashlib.sha256(json.dumps(texts, ensure_ascii=False).encode()).hexdigest()


def _is_count(x) -> bool: return type(x) is int and x >= 0      # bool, float, str are rejected (no coercion)


def classify_usage(body, committed: int) -> tuple[str, int | None, str | None]:
    """(outcome, reported, detail) for an HTTP-2xx encoder response body. Never raises."""
    if not isinstance(body, dict): return "invalid_usage", None, "body_not_object"
    if "usage" not in body or body.get("usage") in (None, {}): return "unreported", None, None
    u = body["usage"]
    if not isinstance(u, dict): return "invalid_usage", None, "usage_not_object"
    pt, tt = u.get("prompt_tokens", None), u.get("total_tokens", None)
    if pt is None and tt is None: return "unreported", None, None
    for v in (pt, tt):
        if v is not None and not _is_count(v): return "invalid_usage", None, f"non_integer_count:{type(v).__name__}"
    if pt is not None and tt is not None and pt != tt: return "conflicting_usage", None, f"prompt_tokens={pt} total_tokens={tt}"
    rep = pt if pt is not None else tt
    return ("matched" if rep == committed else "mismatched"), rep, None


class Observer:
    def __init__(self, plan, schema_prefix, out: Path, limits=None):
        from edumas import encoder_tokens as et
        self.plan, self.prefix, self.out, self.lim, self.tok = plan, schema_prefix, out, dict(limits or EXPECTED), et.get()
        self.i = 0; self.tokens = 0; self.inflight = 0; self.peak = 0; self.rows = []; self.refusals = []; self.lock = threading.Lock(); self.gen_attempts = 0
        self.starts = 0; self.journal_rows = None; self.ledger_final = None; self.slot = None

    def active(self) -> bool:
        return os.environ.get("EDUMAS_PG_SCHEMA", "").startswith(self.prefix)

    def refuse(self, why, **kw):
        self.refusals.append({"why": why, **kw}); self.flush(); raise RuntimeError(f"STRICT OBSERVER REFUSED before dispatch: {why}")

    async def before(self, request):
        path = request.url.path
        if any(path.endswith(g) for g in GEN_PATHS):
            self.gen_attempts += 1; self.refuse("generation endpoint during a zero-generation campaign", path=path)
        if not path.endswith("/embeddings"): return None
        try: body = json.loads(request.content or b"{}"); texts = body.get("input"); texts = texts if isinstance(texts, list) else [texts]
        except Exception: self.refuse("undecodable encoder request body")
        with self.lock:
            i = self.i
            if i >= len(self.plan) or i >= self.lim["requests"]: self.refuse("request count would exceed the sealed plan", n=i + 1)
            p = self.plan[i]; n = sum(self.tok.count_text(t) for t in texts); sha = _texts_sha(texts)
            if sha != p["sha"]: self.refuse("request differs from the next planned request", n=i + 1)
            if n != p["tokens"]: self.refuse("exact token count differs from the plan", n=i + 1, counted=n, planned=p["tokens"])
            if self.tokens + n > self.lim["tokens"]: self.refuse("campaign token total would exceed the ceiling", n=i + 1, total=self.tokens + n)
            if self.inflight + 1 > self.lim["max_in_flight"]: self.refuse("in-flight limit", n=i + 1)
            self.i += 1; self.tokens += n; self.inflight += 1; self.peak = max(self.peak, self.inflight); self.starts += 1
        return {"n": i + 1, "sha": sha, "purpose": p["purpose"], "committed": n, "planned": p["tokens"]}

    def after(self, rec, response=None, exc=None):
        """Always appends exactly one terminal row and releases the in-flight count."""
        try:
            if exc is not None: rec.update(outcome="unknown_outcome", error=type(exc).__name__)
            elif response is None: rec.update(outcome="unknown_outcome", error="no_response")
            elif response.status_code // 100 != 2: rec.update(outcome="http_error", status=response.status_code)
            else:
                try: body = response.json()
                except Exception: body = None; rec["detail"] = "undecodable_body"
                out, rep, det = classify_usage(body, rec["committed"]) if body is not None else ("invalid_usage", None, "undecodable_body")
                rec.update(outcome=out); rec["reported"] = rep
                if det: rec["detail"] = det
        except Exception as e:      # defensive: classification itself must never lose the row
            rec.update(outcome="invalid_usage", detail=f"observer_error:{type(e).__name__}")
        finally:
            with self.lock: self.inflight -= 1
            self.rows.append(rec)

    def summary(self):
        c = {k: sum(1 for r in self.rows if r["outcome"] == k) for k in OUTCOMES}
        return {"dispatched": self.i, "starts": self.starts, "terminal_rows": len(self.rows), "inflight_at_end": self.inflight, "committed_tokens": self.tokens,
                "reported_tokens": sum(r.get("reported") or 0 for r in self.rows if r["outcome"] == "matched"), "outcomes": c, "peak_in_flight": self.peak,
                "generation_attempts": self.gen_attempts, "refusals": self.refusals, "planned_requests": len(self.plan), "planned_tokens": sum(p["tokens"] for p in self.plan),
                "slot_lock": self.slot, "wrapper_sha256": WRAPPER_SHA256}

    def flush(self):
        d = self.out / "observer"; d.mkdir(parents=True, exist_ok=True)
        (d / "per_request.jsonl").write_text("".join(json.dumps(r, sort_keys=True) + "\n" for r in self.rows)); (d / "summary.json").write_text(json.dumps(self.summary(), indent=1, sort_keys=True))
        if self.journal_rows is not None: (d / "journal_rows.json").write_text(json.dumps(self.journal_rows, indent=1, sort_keys=True))
        if self.ledger_final is not None: (d / "ledger_final.json").write_text(json.dumps(self.ledger_final, indent=1, sort_keys=True, default=str))


def install(obs: Observer):
    import httpx
    from edumas.admission import Governor
    orig = httpx.AsyncClient.send
    async def send(self, request, *a, **kw):
        if not obs.active(): return await orig(self, request, *a, **kw)
        rec = await obs.before(request)
        if rec is None: return await orig(self, request, *a, **kw)
        resp, err = None, None
        try: resp = await orig(self, request, *a, **kw); return resp
        except BaseException as e: err = e; raise
        finally: obs.after(rec, response=resp, exc=err); obs.flush()
    httpx.AsyncClient.send = send
    o_rec, o_status = Governor.encoder_reconcile, Governor.status
    def rec_(self, resv_id=None):      # capture the per-dispatch journal before the runner drops its schema
        out = o_rec(self, resv_id)
        if obs.active():
            obs.journal_rows = [{"dispatch_id": d, "est_tokens": e, "state": s, "actual_tokens": a} for d, e, s, a in self.repo.q(
                "SELECT dispatch_id, est_tokens, state, actual_tokens FROM res_dispatches WHERE kind='encoder'" + (" AND resv_id=?" if resv_id else "") + " ORDER BY created_at, dispatch_id", (resv_id,) if resv_id else ())]
        return out
    def status_(self, cid):      # the LAST status call (after settle) is the final ledger snapshot
        out = o_status(self, cid)
        if obs.active(): obs.ledger_final = dict(out)
        return out
    Governor.encoder_reconcile, Governor.status = rec_, status_


def acquire_slot(path: str):
    import fcntl
    f = open(path, "a+")
    try: fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError: raise SystemExit(f"REFUSED: the shared inference slot lock {path} is held by another campaign")
    f.seek(0); f.truncate(); f.write(json.dumps({"pid": os.getpid(), "wrapper_sha256": WRAPPER_SHA256})); f.flush()
    return f


def cmd_observe(a, runner_args):
    root = Path(a.runner_root).resolve(); Q = _load_runner(root, a.runner); req = Q.request(); h = Q.request_hash(req)
    if a.expect_hash and h != a.expect_hash: print(f"REFUSED: runner request hash {h} != expected {a.expect_hash}"); sys.exit(2)
    lim = _expected(req)
    out = Path(runner_args[runner_args.index("--out") + 1]).resolve(); obs = Observer(req["_plan"], Q.SCHEMA_PREFIX, out, lim)
    slot = acquire_slot(a.slot_lock); obs.slot = {"path": a.slot_lock, "held_for_campaign": True, "pid": os.getpid()}
    install(obs)
    sys.argv = [str(root / "scripts" / f"{a.runner}.py"), *runner_args]
    try: runpy.run_path(str(root / "scripts" / f"{a.runner}.py"), run_name="__main__")
    except SystemExit as e:
        if e.code not in (0, None): obs.flush(); raise
    finally: obs.flush(); slot.close()
    print(json.dumps(obs.summary(), indent=1))


def _fail(checks, k, ok): checks[k] = bool(ok)


def cmd_verify(a):
    runner = getattr(a, "runner", "m15mem_qualification")
    root = Path(a.runner_root).resolve(); Q = _load_runner(root, runner); req = Q.request(); h = Q.request_hash(req); plan = req["_plan"]; out = Path(a.out)
    n, T = len(plan), sum(p["tokens"] for p in plan); chk = {}; EXP = _expected(req); screens = RUNNERS[runner]
    def load(p, default=None):
        try: return json.loads((out / p).read_text())
        except Exception: return default
    rep = load("report.json", {}); guard = load("guard_log.json", []); obs = load("observer/summary.json"); journal = load("observer/journal_rows.json"); ledger = load("observer/ledger_final.json")
    try: rows = [json.loads(x) for x in (out / "observer" / "per_request.jsonl").read_text().splitlines()]
    except Exception: rows = []
    acc = rep.get("accounting", {}) if isinstance(rep, dict) else {}; rec = acc.get("encoder_reconcile", {}) or {}
    _fail(chk, "request_hash_matches", (h == a.expect_hash) if a.expect_hash else True)
    _fail(chk, "plan_matches_registered_resources", (n, T) == (EXP["requests"], EXP["tokens"]) and EXP["generation"] == 0)
    for part, names in screens.items():      # exact names, boolean True values (an empty or partial map fails)
        sc = (rep.get(part) or {}).get("screen") if isinstance(rep.get(part), dict) else None
        _fail(chk, f"{part}_screens_exact_and_true", isinstance(sc, dict) and set(sc) == names and all(v is True for v in sc.values()))
    _fail(chk, "guard_sequence_equals_plan", [g.get("sha") for g in guard] == [p["sha"] for p in plan])
    _fail(chk, "counts_equal_guard_journal_campaign_plan", acc.get("guard_requests") == acc.get("journal_encoder") == acc.get("campaign_used_embeddings") == n)
    _fail(chk, "campaign_invariant_ok", acc.get("invariant_ok") is True)
    _fail(chk, "zero_generation", acc.get("zero_generation") is True and acc.get("journal_generation") == 0 and acc.get("campaign_used_attempts") == 0)
    _fail(chk, "runner_reconcile_clean", rec.get("dispatches") == rec.get("returned") == rec.get("matched") == n and rec.get("mismatched") == [] and rec.get("unreported") == 0
          and rec.get("unknown_outcomes") == 0 and rec.get("unknown_committed") == 0 and rec.get("committed") == rec.get("reported") == T)
    _fail(chk, "no_unsettled_fields_in_report", not any(isinstance(v, (int, float)) and not isinstance(v, bool) and v != 0 for k, v in acc.items() if k.startswith(("reserved_", "active_slots", "open_"))))
    # ---- raw observer rows are the source of truth
    seq_ok = [r.get("sha") for r in rows] == [p["sha"] for p in plan] and [r.get("n") for r in rows] == list(range(1, n + 1))
    _fail(chk, "observer_rows_sequence_equals_plan", seq_ok)
    _fail(chk, "observer_rows_committed_equal_plan", len(rows) == n and all(type(r.get("committed")) is int and r["committed"] == p["tokens"] for r, p in zip(rows, plan)))
    _fail(chk, "observer_rows_all_matched", len(rows) == n and all(r.get("outcome") == "matched" and type(r.get("reported")) is int and r["reported"] == r["committed"] for r in rows))
    recomputed = {"dispatched": len(rows), "committed_tokens": sum(r.get("committed") or 0 for r in rows), "outcomes": {k: sum(1 for r in rows if r.get("outcome") == k) for k in OUTCOMES}}
    _fail(chk, "observer_summary_equals_recomputation", bool(obs) and obs.get("dispatched") == recomputed["dispatched"] == obs.get("starts") == obs.get("terminal_rows") and obs.get("committed_tokens") == recomputed["committed_tokens"]
          and obs.get("outcomes") == recomputed["outcomes"] and obs.get("inflight_at_end") == 0)
    _fail(chk, "observer_limits", bool(obs) and obs.get("generation_attempts") == 0 and not obs.get("refusals") and (obs.get("peak_in_flight") or 0) <= EXP["max_in_flight"]
          and (obs.get("slot_lock") or {}).get("held_for_campaign") is True)
    # ---- independent journal join (provider-reported usage as recorded by the application) and final ledger
    _fail(chk, "journal_rows_present", isinstance(journal, list) and len(journal) == n)
    _fail(chk, "journal_joins_observer", isinstance(journal, list) and len(journal) == len(rows) == n and all(j.get("state") != "dispatched" and j.get("est_tokens") == r.get("committed")
          and j.get("actual_tokens") == r.get("reported") for j, r in zip(journal, rows)))
    _fail(chk, "ledger_final_settled", isinstance(ledger, dict) and all(ledger.get(f"reserved_{k}") == 0 for k in ("attempts", "tokens", "embeddings")) and ledger.get("active_slots") == 0
          and ledger.get("invariant_ok") is True and ledger.get("admission_gate") == "PASS" and (ledger.get("overrun") or {}).get("tokens") == 0 and (ledger.get("overrun") or {}).get("attempts") == 0
          and ledger.get("used_embeddings") == n)
    classified = {k: [r.get("n") for r in rows if r.get("outcome") == k] for k in OUTCOMES if k != "matched"}
    verdict = "PASS" if all(chk.values()) else "FAIL"
    res = {"verdict": verdict, "checks": chk, "classified": classified, "runner_all_screens_pass": rep.get("all_screens_pass") if isinstance(rep, dict) else None,
           "mode": rep.get("mode") if isinstance(rep, dict) else None, "request_hash": h, "verifier_sha256": WRAPPER_SHA256, "runner": runner}
    (out / "STRICT_VERDICT.json").write_text(json.dumps(res, indent=1, sort_keys=True, default=str)); print(json.dumps(res, indent=1, default=str)); sys.exit(0 if verdict == "PASS" else 1)


if __name__ == "__main__":
    argv = sys.argv[1:]; rest = []
    if "--" in argv: i = argv.index("--"); argv, rest = argv[:i], argv[i + 1:]
    ap = argparse.ArgumentParser(); ap.add_argument("cmd", choices=["observe", "verify"]); ap.add_argument("--runner-root", required=True); ap.add_argument("--expect-hash", default="")
    ap.add_argument("--out"); ap.add_argument("--slot-lock", default="/tmp/edumas_shared_inference_slot.lock")
    ap.add_argument("--runner", default="m15mem_qualification", choices=sorted(RUNNERS)); a = ap.parse_args(argv)
    cmd_observe(a, rest) if a.cmd == "observe" else cmd_verify(a)
