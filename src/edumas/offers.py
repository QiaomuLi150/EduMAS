"""M15-B.1 evaluation-offer identity and the auditable one-to-one join.
Replay identity = session + canonical request + effective arm + control-configuration digest (+ mode for non-arm requests). The same idempotency key may replay ONLY the identical offer; any change
(arm, controls, body, session) is refused, never answered with another offer's result. `export_join` / `verify_join` join, per offer, the request identity, the executed configuration (from the
pre-receipt), the complete response, the logical publication, the dispatch journal and the pre/terminal resource receipts, and FAIL CLOSED on any missing, duplicate or cross-arm evidence."""
from __future__ import annotations
import hashlib, json

from . import armctl


def _sha(o) -> str: return hashlib.sha256(json.dumps(o, sort_keys=True, separators=(",", ":"), default=str).encode()).hexdigest()


def canonical_request(req: dict) -> dict:
    return {k: v for k, v in req.items() if not k.startswith("_") and k != "idempotency_key"}


def identity(session_id: str, req: dict, arm: str | None, controls: dict | None, mode: str) -> dict:
    """Raises armctl.ConfigError for an unresolvable arm/controls (the offer is refused before anything is dispatched)."""
    crs = _sha(canonical_request(req))
    if arm is not None:
        c = armctl.resolve(arm, **(controls or {})); label, digest = c.arm, c.digest()
    else:
        label, digest = "none:" + mode, _sha({"mode": mode})
    return {"session_id": session_id, "canonical_request_sha256": crs, "arm": label, "arm_digest": digest, "offer_sha256": _sha({"s": session_id, "r": crs, "a": label, "c": digest})}


def export_join(repo, gov, idem_key: str) -> dict:
    """One row per OFFER of this key (new / replay / rejected / in_flight) plus the evidence of the single run the key is bound to."""
    offers = [dict(zip(("offer_id", "offer_sha256", "session_id", "arm", "arm_digest", "canonical_request_sha256", "outcome", "run_id", "detail"), r))
              for r in repo.q("SELECT offer_id, offer_sha256, session_id, arm, arm_digest, canonical_request_sha256, outcome, run_id, detail FROM offer_ledger WHERE idem_key=? ORDER BY created_at, offer_id", (idem_key,))]
    first = next((o for o in offers if o["outcome"] == "new"), None); ev = {"run": None}
    if first and first["run_id"]:
        rid = first["run_id"]; run = repo.get_run(rid); pre = repo.q("SELECT receipt_sha256, receipt_json FROM run_receipts WHERE run_id=?", (rid,)); term = repo.q("SELECT receipt_sha256, receipt_json, pre_receipt_sha256 FROM run_receipts_terminal WHERE run_id=?", (rid,))
        preb = json.loads(pre[0][1]) if pre else None; termb = json.loads(term[0][1]) if term else None
        msgs = repo.q("SELECT role, content FROM messages WHERE session_id=? AND role='assistant' AND run_id=?", (first["session_id"], rid))      # publication of THIS run (a multi-turn session holds one assistant message per run)
        tk = ((preb or {}).get("identities") or {}).get("resource_limits", {}).get("ticket") if preb else None
        full = [list(r) for r in repo.q("SELECT kind,est_tokens,state,actual_tokens,request_sha256,created_at FROM res_dispatches WHERE resv_id=? ORDER BY created_at,dispatch_id", (tk["resv_id"],))] if tk else []
        t_term = (termb or {}).get("created_at"); journal = [r[:5] for r in full if t_term is None or r[5] <= t_term]      # what the terminal receipt binds (dispatches up to its creation)
        maintenance = [r[:5] for r in full if t_term is not None and r[5] > t_term]                                         # post-turn raw indexing / outbox work: sealed ordinary turns write the terminal receipt BEFORE memory maintenance
        resv = gov.reservation(tk["resv_id"]) if (tk and gov is not None) else None
        attempts = repo.q("SELECT COUNT(*) FROM inference_attempts WHERE run_id=?", (rid,))[0][0]
        ev = {"run": {"run_id": rid, "status": run["status"] if run else None, "response": json.loads(run["response_json"]) if run and run.get("response_json") else None, "route": run["route"] if run else None},
              "pre_receipt": {"sha256": pre[0][0], "arm": (preb.get("identities") or {}).get("arm"), "request_sha256": preb["bindings"]["request_sha256"], "resource_limits": (preb.get("identities") or {}).get("resource_limits")} if pre else None,
              "terminal_receipt": {"sha256": term[0][0], "pre_receipt_sha256": term[0][2], "response_sha256": termb["bindings"]["response_sha256"], "dispatch_journal_sha256": termb["bindings"]["dispatch_journal_sha256"], "terminal_status": termb["bindings"]["terminal_status"],
                                    "dispatches": (termb.get("terminal") or {}).get("dispatches", {})} if term else None,
              "publication": {"assistant_messages": [m[1] for m in msgs]}, "dispatch_journal": journal, "maintenance_dispatches": maintenance, "journal_sha256": _sha(journal), "reservation": resv, "inference_attempts": attempts}
    return {"idem_key": idem_key, "offers": offers, "first": first, **ev}


def verify_join(j: dict) -> list[str]:
    """Problems that make the join ungradeable. Empty list = complete, one-to-one, same-arm evidence."""
    p: list[str] = []; offers = j["offers"]; news = [o for o in offers if o["outcome"] == "new"]
    if len(news) != 1: return ["offer_binding_count_%d" % len(news)]
    first = news[0]
    for o in offers:
        if o["outcome"] == "replay" and (o["offer_sha256"] != first["offer_sha256"] or o["run_id"] != first["run_id"]): p.append("replay_not_identical_offer")
        if o["outcome"] in ("rejected_mismatch",) and (o["offer_sha256"] == first["offer_sha256"] or o["run_id"] is not None): p.append("mismatch_offer_has_result_or_same_identity")
    r = j.get("run")
    if r is None: return p + ["no_run_bound"]
    pre, term = j.get("pre_receipt"), j.get("terminal_receipt")
    if not pre: p.append("pre_receipt_missing")
    if not term: p.append("terminal_receipt_missing")
    if pre:
        if first["arm"] and not first["arm"].startswith("none:"):
            if not pre["arm"] or pre["arm"]["arm"] != first["arm"] or pre["arm"]["digest"] != first["arm_digest"]: p.append("effective_arm_differs_from_offer")
        elif pre["arm"]: p.append("arm_receipt_for_non_arm_offer")
        if not pre["resource_limits"]: p.append("resource_limits_missing")
    if term and pre and term["pre_receipt_sha256"] != pre["sha256"]: p.append("terminal_not_linked_to_pre")
    resp = r.get("response") or {}
    if term and hashlib.sha256((resp.get("answer") or "").encode()).hexdigest() != term["response_sha256"]: p.append("response_hash_mismatch")
    if term and term["terminal_status"] != resp.get("status"): p.append("terminal_status_mismatch")
    n_pub = len(j["publication"]["assistant_messages"]); expect = 1 if (resp.get("status") in ("completed", "clarification_required", "abstained")) else 0
    if n_pub != expect and not (first["session_id"] and n_pub > expect and expect == 1 and False): p.append(f"publication_count_{n_pub}_expected_{expect}")
    if expect == 1 and j["publication"]["assistant_messages"] and resp.get("answer") not in j["publication"]["assistant_messages"]: p.append("published_text_differs_from_response")
    if term and pre and (pre["resource_limits"] or {}).get("ticket"):
        if term["dispatch_journal_sha256"] != hashlib.sha256(json.dumps(j["dispatch_journal"], sort_keys=True, separators=(",", ":"), default=str).encode()).hexdigest(): p.append("dispatch_journal_digest_mismatch")
        if term["dispatches"].get("generation", 0) + term["dispatches"].get("encoder", 0) != len(j["dispatch_journal"]): p.append("dispatch_count_mismatch")
        if j.get("reservation") is None or j["reservation"].get("status") in ("reserved", "active"): p.append("ticket_not_settled")
        if any(m[0] != "encoder" for m in j.get("maintenance_dispatches", [])): p.append("post_terminal_generation_dispatch")      # only encoder maintenance may follow the terminal receipt
        if j.get("reservation") and j["reservation"].get("charged_attempts") is not None:
            gen_all = sum(1 for r in j["dispatch_journal"] if r[0] != "encoder") + sum(1 for r in j.get("maintenance_dispatches", []) if r[0] != "encoder")
            if j["reservation"]["status"] in ("settled", "interrupted_charged") and j["reservation"]["charged_attempts"] < gen_all: p.append("charge_below_journal")
    return p


def audit(repo, gov) -> dict:
    """Whole-ledger audit: every key has exactly one binding offer; no run is bound to two keys; every key's join verifies. Returns {keys, problems:{key:[...]}, run_bound_twice:[...]}."""
    keys = [r[0] for r in repo.q("SELECT DISTINCT idem_key FROM offer_ledger")]; problems = {}
    for k in keys:
        pr = verify_join(export_join(repo, gov, k))
        if pr: problems[k] = pr
    twice = [r[0] for r in repo.q("SELECT run_id FROM offer_ledger WHERE outcome='new' AND run_id IS NOT NULL GROUP BY run_id HAVING COUNT(DISTINCT idem_key) > 1")]
    return {"keys": len(keys), "problems": problems, "run_bound_twice": twice, "ok": not problems and not twice}
