"""External fault-injection harness. The runtime never reads `expected_culprit`; injections happen at the
artifact-output boundary or after a node completes. Kept out of runtime attribution paths."""
from __future__ import annotations
import asyncio, copy
from dataclasses import dataclass, field
from .contracts import sha

KINDS = ("malformed", "wrong_arith", "stale_state", "timeout", "late_invalidation", "leak", "unattributed_verifier", "none")
CULPRIT = {"malformed": "node", "wrong_arith": "solver", "late_invalidation": "solver", "leak": "teaching",
           "timeout": "node", "stale_state": None, "unattributed_verifier": None, "none": None}


@dataclass
class FaultPlan:
    kind: str
    node: str = "solver"
    session_id: str = ""
    repo: object = None
    fired: int = 0
    bad_value: float | None = None
    label_override: str | None = None   # negative-control: change the hidden label without changing the injected action
    log: list = field(default_factory=list)

    @property
    def expected_culprit(self):    # harness-side label only
        if self.label_override is not None:
            return self.label_override
        c = CULPRIT[self.kind]
        return self.node if c == "node" else c

    async def on_output(self, node: str, payload: dict, n_exec: int) -> dict:
        if self.fired or node != self.node and not (self.kind == "leak" and node == "teaching"):
            return payload
        k = self.kind
        if k == "malformed" and node == self.node:
            self.fired = 1; self.log.append("malformed"); return {"garbage": True}
        if k == "wrong_arith" and node == "solver" and payload.get("numeric_value") is not None:
            self.fired = 1
            bad = payload["numeric_value"] * 1.37 + 1
            self.bad_value = bad
            self.log.append("wrong_arith"); return {**payload, "numeric_value": bad, "final_answer": f"{bad:.4g}"}
        if k == "timeout" and node == self.node:
            self.fired = 1; self.log.append("timeout"); await asyncio.sleep(3600); return payload
        if k == "stale_state" and node == self.node:
            self.fired = 1; self.log.append("stale_state")
            self.repo.x("UPDATE sessions SET version=version+1 WHERE session_id=?", (self.session_id,)); return payload
        if k == "leak" and node == "teaching":
            self.fired = 1; self.log.append("leak")
            return {**payload, "mode": "explanation", "text": payload["text"] + " (Answer: the final result is given in the worked solution.)"}
        if k == "unattributed_verifier" and node == "verifier":
            self.fired = 1; self.log.append("unattributed_verifier")
            return {**payload, "status": "fail", "issue_codes": ["other"], "implicated_roles": [], "notes": "injected generic disagreement"}
        return payload

    def after_node(self, S, name: str, repo):
        if self.kind == "late_invalidation" and not self.fired and name == "teaching" and "solver" in S.results:
            a = S.results["solver"]
            p = copy.deepcopy(a.payload)
            if p.get("numeric_value") is None: return
            bad = p["numeric_value"] * 1.37 + 1
            self.bad_value = bad
            p.update(numeric_value=bad, final_answer=f"{bad:.4g}")
            a.payload = p; a.content_hash = sha(p)     # corruption discovered only by the release gate
            self.fired = 1; self.log.append("late_invalidation")
