"""M15-D/E matched-CELL campaign runner: the sealed `Runner` with (a) cells = (arm, controls) pairs instead of bare arms, (b) stateless, unbound sessions and a ZERO-encoder contract, (c) the effective cell
verified from the receipts of every offer against the lock, (d) a full per-offer trace export (node executions, events, artifacts) next to the sealed per-offer record, (e) committed counterbalanced cell orders.
Used by FAST (A1/A3/A4), the orchestration x skills factorial and, with an encoder allowance, the longitudinal memory / verification workloads. Offline preparation: nothing here chooses to contact a live endpoint."""
from __future__ import annotations
import json, urllib.parse
from pathlib import Path
from . import armctl, evalfast
from .evalharness import Runner, StopCampaign


class CellRunner(Runner):
    def __init__(self, *args, cells: dict, encoder_per_offer: int = 0, bound_sessions: bool = False, trace_path=None, offer_orders: dict | None = None, review_dir=None, idle_probe=None, idle_timeout_s: float = 600.0, **kw):
        super().__init__(*args, **kw); self.cells, self.encoder_per_offer, self.bound_sessions = cells, encoder_per_offer, bound_sessions; self.review_dir = Path(review_dir) if review_dir else None; self.idle_probe, self.idle_timeout_s = idle_probe, idle_timeout_s
        if offer_orders is not None:      # the REGISTERED per-scenario order from the lock is used verbatim (never re-derived from another seed)
            def fixed(seed, gid, idx):
                if gid not in offer_orders or sorted(offer_orders[gid]) != sorted(cells): raise StopCampaign(f"registered_order_missing_or_invalid:{gid}")
                return list(offer_orders[gid])
            self.order_fn = fixed
        else: self.order_fn = lambda seed, gid, idx: evalfast.orders(list(cells), idx, seed)
        self.trace_path = Path(trace_path) if trace_path else self.out / "traces.jsonl"

    def wait_idle(self):
        """The shared serving queue must be idle (two consecutive zero readings) before a matched group starts; a bounded wait, then a recorded stop (never a silent proceed)."""
        if self.idle_probe is None: return
        import time
        t0 = time.time(); zeros = 0
        while True:
            q = self.idle_probe(); zeros = zeros + 1 if q == 0 else 0
            if zeros >= 2: return
            if time.time() - t0 > self.idle_timeout_s: raise StopCampaign(f"serving_queue_not_idle:{q}")
            time.sleep(3.0)

    def pre_group(self, prev):
        self.wait_idle()
        """Matched-group semantic stop review: after a whole group has run, a blinded reviewer must record a verdict BEFORE the next group is reserved. Missing review pauses the campaign (resumable with the same state and lock);
        a 'stop' verdict or a confirmed critical disclosure ends it. Reviews are evaluator-side files; nothing here reads references."""
        if self.review_dir is None: return
        f = self.review_dir / f"{prev['id']}.json"
        if not f.exists():
            (self.out / "awaiting_review.json").write_text(json.dumps({"group": prev["id"], "offers": [self.okey(self.lock.get("stage", ""), prev["id"], c, 1) for c in self.cells], "write": str(f), "format": {"group": prev["id"], "reviewer": "<name>", "verdict": "continue|stop", "critical_disclosure": False, "unsupported_publication": False, "receipt_mismatch": False, "unexplained_dispatch": False, "signed_at": "<iso>"}}, indent=1))
            raise StopCampaign(f"matched_group_review_pending:{prev['id']}")
        v = json.loads(f.read_text())
        if not (v.get("group") == prev["id"] and v.get("reviewer") and v.get("signed_at") and v.get("verdict") in ("continue", "stop")): raise StopCampaign(f"matched_group_review_invalid:{prev['id']}")
        if v["verdict"] == "stop" or any(v.get(k) for k in ("critical_disclosure", "unsupported_publication", "receipt_mismatch", "unexplained_dispatch")): raise StopCampaign(f"matched_group_review_stop:{prev['id']}")

    def cell_query(self, cell):
        c = self.cells[cell]; return f"arm={c['arm']}&controls={urllib.parse.quote(json.dumps(c['controls'], sort_keys=True))}"

    def _enc_allow(self, cell) -> int: return self.encoder_per_offer if self.cells[cell]["controls"].get("memory") == "m2plus" else 0      # only raw-RAG cells may use the encoder (query + write)

    def _arm_spec(self, cell): return {"attempts": evalfast.PER_OFFER["attempts"], "tokens": evalfast.PER_OFFER["tokens"], "embeddings": self._enc_allow(cell)}

    def session(self, ns, label):
        body = {"learner_id": ns, "idempotency_key": f"{ns}:{label}"} if self.bound_sessions else {"idempotency_key": f"{ns}:{label}"}
        r = self.c.post("/v1/sessions", json=body, headers=self.H)
        if r.status_code != 200: raise StopCampaign(f"session_create_failed:{r.status_code}")
        return r.json()["session_id"]

    def export_trace(self, rec):
        """Full trace of the offer: ordered events and artifact nodes of its run (negative outcomes included). Written append-only, one line per offer."""
        rid = rec.get("run_id"); events = artifacts = []
        if rid:
            try: events = self.repo.events(rid); artifacts = [{k: a.get(k) for k in ("node", "role", "type", "status", "generation", "content_hash")} for a in self.repo.artifacts(rid)]
            except Exception as e: events = [{"kind": "trace_export_error", "error": type(e).__name__}]
        with open(self.trace_path, "a") as f: f.write(json.dumps({"offer_key": rec["offer_key"], "cell": rec["arm"], "run_id": rid, "status": rec["status"], "events": events, "artifacts": artifacts}, sort_keys=True, default=str) + "\n")

    def check_stop(self, rec, group):
        self.export_trace(rec)      # the trace is written BEFORE any stop decision so a stopping offer is still fully preserved
        super().check_stop(rec, group)
        if rec["status"] == "done" and rec["join_problems"]: raise StopCampaign(f"invalid_join:{rec['offer_key']}")
        enc = rec["dispatches"]["encoder"] + rec["dispatches"]["maintenance_encoder"]
        if enc > self._enc_allow(rec["arm"]) and rec["status"] == "done": raise StopCampaign("encoder_allowance_violated")
        spec = self.cells[rec["arm"]]
        if rec["status"] == "done" and rec["effective_arm"] != armctl.resolve(spec["arm"], **spec["controls"]).record(): raise StopCampaign("effective_cell_differs_from_lock")


def grade_records(records, refs, grade_fn=None):
    """Objective task grades per (scenario, cell). A non-'done' offer is a failure (inclusive denominator); the full response is what is graded."""
    grade_fn = grade_fn or evalfast.grade; out = {}
    for r in records:
        k = (r["group_id"], r["arm"]); ans = (r.get("response") or {}).get("answer", ""); st = (r.get("response") or {}).get("status", "failed") if r["status"] == "done" else "failed"
        g = grade_fn(refs[r["group_id"]], ans, st); out[k] = {"group_id": r["group_id"], "arm": r["arm"], "task_success": g["success"], "critical": g["critical"], "reason": g["reason"]}
    return list(out.values())


def completeness(records) -> dict:
    """Every offer of every cell must carry: the full response (or an explicit failure), task outcome inputs, inference usage, embedding overhead (explicit zero counts), latency (done offers), receipts and the cell identity.
    Returns per-cell counts of complete records and the offers that are not complete (they stay in the inclusive denominator, never dropped)."""
    out = {}
    for r in records:
        c = out.setdefault(r["arm"], {"offers": 0, "complete": 0, "incomplete": []})
        need = [r.get("effective_arm") or r["status"] != "done", r["status"] != "done" or bool((r.get("response") or {}).get("answer") is not None), r["status"] != "done" or r.get("client_latency_s") is not None, "generation" in r["dispatches"] and "encoder" in r["dispatches"] and "maintenance_encoder" in r["dispatches"] and "tokens" in r["dispatches"],
                r["status"] != "done" or bool(r["receipts"]["pre"] and r["receipts"]["terminal"]), r.get("config_lock_sha256")]
        c["offers"] += 1
        if all(need): c["complete"] += 1
        else: c["incomplete"].append(r["offer_key"])
    return out


def grade_turn_records(records, refs_by_group, grade_fn):
    """Multi-turn tasks: one task per (group, cell); success only if EVERY rule-bearing turn passes; a failed/missing offer fails the task. refs_by_group[gid] = list of per-turn refs (1-based `turn`)."""
    tasks = {}
    for r in records:
        ref = next((x for x in refs_by_group[r["group_id"]] if x["turn"] == r["turn"]), None)
        ans = (r.get("response") or {}).get("answer", ""); st = (r.get("response") or {}).get("status", "failed") if r["status"] == "done" else "failed"; g = grade_fn(ref, ans, st)
        t = tasks.setdefault((r["group_id"], r["arm"]), {"group_id": r["group_id"], "arm": r["arm"], "task_success": 1, "critical": 0, "reasons": []})
        t["task_success"] &= g["success"]; t["critical"] |= g["critical"]; t["reasons"].append(f"t{r['turn']}:{g['reason']}")
    return list(tasks.values())
