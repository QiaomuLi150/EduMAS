"""M4.4.4: cap-skip policy defects from Codex's M4.4.3 verification (codex_assurance/reports/m44_3). Scripted dispatch only; no inference."""
import asyncio, json
import httpx, pytest
from edumas import offers
from edumas.inference import _cap_denial
from m14c_provider import Provider
from test_m14c_runtime import Stack
from test_m15b1_integrity import HINT, stack  # noqa: F401  (fixture)

E0_03 = {"intent": "solve", "text": "A jug contains 2.4 L of solution with 0.30 L of concentrate. Add 0.6 L of water and mix. Then remove exactly 1.0 L of the mixed solution. Report the concentrate fraction immediately before removal and the amount of concentrate remaining, with units."}
CHECK = {"intent": "check", "text": "Check my answer for a ball dropped from rest from 45 m. Use g = 9.81 m/s^2.", "student_attempt": "Final answer: 4.5 s."}
CTRL = {"memory": "none", "personalization": False, "skills": False}


class Relay:
    def __init__(self, body, mode="local_cap", denied="verifier"):
        self.base, self.mode, self.denied, self.dil = Provider(), mode, denied, body == E0_03
        self.local, self.upstream = [], []

    async def __call__(self, request):
        system = json.loads(request.content)["messages"][0]["content"]
        role = "solver" if "Domain Solver" in system else "verifier" if "Verifier" in system else "other"
        if role == self.denied and self.mode == "local_cap":
            self.local.append(role); return httpx.Response(429, json={"error": "edumas_relay_cap_denied"})
        self.upstream.append(role)
        if role == self.denied and self.mode == "upstream_capacity":
            return httpx.Response(429, json={"error": {"code": "capacity_exhausted"}})
        if self.dil and role == "solver":
            art = {"steps": ["After dilution, 0.30 L in 3.00 L gives fraction 0.10.", "Removing 1.00 L removes 0.10 L of concentrate."],
                   "checkable_expression": "0.30-(0.30/3.00)*1.00", "numeric_value": 0.2, "units": "L",
                   "final_answer": "Concentrate fraction 0.10; concentrate remaining 0.20 L."}
            return httpx.Response(200, json={"id": "s", "choices": [{"message": {"content": json.dumps({"action": "complete", "artifact": art})}, "finish_reason": "stop"}],
                                             "usage": {"prompt_tokens": 40, "completion_tokens": 10, "total_tokens": 50}})
        return await self.base(request)


def _run(stack, body, arm, key, relay):
    stack.wire.base = relay
    sid = stack.session(learner=False); resv = stack.reserve(emb=0)
    r = stack.offer(sid, arm, key, body=body, resv=resv, controls=CTRL)
    return sid, resv, r, offers.export_join(stack.repo, stack.gov, key)


def _sem(stack, run_id):
    return [e["data"]["semantic_domain"] for e in stack.repo.events(run_id) if e["kind"] == "verification_report"][-1]


@pytest.mark.parametrize("err,want", [("edumas_relay_cap_denied", True), ("offer_gross_commitment_ceiling", False), ("token budget exceeded", False),
                                      ("GPU memory budget exhausted", False), ("capacity_exhausted", False), ("upstream_error", False), ({"code": "edumas_relay_cap_denied"}, False)])
def test_classifier_reserved_code_only(err, want):
    assert bool(_cap_denial(httpx.Response(429, json={"error": err}))) is want


def test_e0_solve_publishes_unverified_and_replay_keeps_label(stack, monkeypatch):
    monkeypatch.setenv("EDUMAS_M411", "0")   # M4.11: forced-verification arms now abstain; this pins the cap-skip path itself
    relay = Relay(E0_03); sid, resv, r, j = _run(stack, E0_03, "A3", "e0", relay)
    d = r.json(); assert r.status_code == 200 and d["status"] == "completed" and "0.20 L" in d["answer"]
    assert "denied by the token cap" in d["verification_scope"] and "UNVERIFIED" in d["answer"]
    assert relay.local == ["verifier"] and offers.verify_join(j) == []
    assert "token cap" in _sem(stack, j["run"]["run_id"])["reason"]
    n = len(relay.local) + len(relay.upstream)
    again = stack.offer(sid, "A3", "e0", body=E0_03, resv=resv, controls=CTRL).json()
    assert again["answer"] == d["answer"] and again["verification_scope"] == d["verification_scope"] and len(relay.local) + len(relay.upstream) == n


def test_hint_scope_names_the_hint_not_a_published_answer(stack, monkeypatch):
    monkeypatch.setenv("EDUMAS_M411", "0")   # M4.11: forced-verification arms now abstain; this pins the cap-skip path itself
    _, _, r, _ = _run(stack, HINT, "A3", "hint", Relay(HINT)); d = r.json()
    assert d["status"] == "completed" and "behind this hint NOT independently verified" in d["verification_scope"] and "published UNVERIFIED" not in d["verification_scope"]


def test_check_route_abstains_cleanly_instead_of_crashing(stack, monkeypatch):
    monkeypatch.setenv("EDUMAS_M420", "0")      # legacy owner policy (M4.4.4/M4.10): a CHECK never skips its verifier; the M20 typed-comparison contract is tested in test_m420_verification_contract.py
    _, _, r, j = _run(stack, CHECK, "A4", "chk", Relay(CHECK))
    assert r.status_code == 200 and r.json()["status"] == "abstained" and j["run"]["status"] == "abstained" and j.get("terminal_receipt")


def test_upstream_capacity_429_is_not_a_local_cap_denial(stack):
    relay = Relay(E0_03, mode="upstream_capacity"); _, _, r, j = _run(stack, E0_03, "A3", "upc", relay)
    assert relay.local == [] and "verifier" in relay.upstream
    assert "token cap" not in (r.json().get("verification_scope") or "") and not any(
        e["kind"] == "node_skipped" and e["data"].get("reason") == "cap_denied" for e in stack.repo.events(j["run"]["run_id"]))


def test_durable_e1_publishes_with_cap_skipped_verifier(env, tmp_path, monkeypatch):
    relay = Relay(E0_03); st = Stack(env, tmp_path, monkeypatch, relay); st.repo.create_session("S")
    w = st.rt.submit("S", E0_03, "E1", st.reserve(), st.lid)
    res = asyncio.run(st.rt.execute(st.rt.acquire("w", w["wf_id"]))); state = st.rt.status(w["wf_id"])
    assert res["status"] == "completed" and relay.local == ["verifier"]
    assert len(st.repo.q("SELECT 1 FROM messages WHERE run_id=? AND role='assistant'", (state["run_id"],))) == 1
