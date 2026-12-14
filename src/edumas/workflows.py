"""Validated DAG templates and deterministic router."""
from __future__ import annotations
import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Node:
    name: str
    role: str                 # solver|diagnostic|teaching|verifier|curriculum
    out_type: str
    deps: tuple[str, ...] = ()
    gated: bool = False      # evidence-gated: skipped when deterministic evidence already suffices


@dataclass(frozen=True)
class Workflow:
    name: str
    nodes: tuple[Node, ...]

    def by_name(self) -> dict[str, Node]:
        return {n.name: n for n in self.nodes}

    def descendants(self, name: str) -> set[str]:
        out, frontier = set(), {name}
        while frontier:
            nxt = {n.name for n in self.nodes if set(n.deps) & frontier and n.name not in out}
            out |= nxt; frontier = nxt
        return out

    def topo(self) -> list[str]:
        order, seen = [], set()
        def visit(n):
            if n in seen: return
            for d in self.by_name()[n].deps: visit(d)
            seen.add(n); order.append(n)
        for n in self.nodes: visit(n.name)
        return order

    def validate(self):
        names = self.by_name()
        assert len(names) == len(self.nodes), "duplicate node"
        for n in self.nodes:
            assert all(d in names for d in n.deps), f"missing dep in {n.name}"
        self.topo()  # raises RecursionError on a cycle
        state = {}
        def dfs(n):
            if state.get(n) == 1: raise ValueError("cycle")
            if state.get(n) == 2: return
            state[n] = 1
            for d in names[n].deps: dfs(d)
            state[n] = 2
        for n in names: dfs(n)


SOLVER = Node("solver", "solver", "Solution")
DIAG = Node("diagnostic", "diagnostic", "Diagnosis")
CURR = Node("curriculum", "curriculum", "CurriculumEvidence", ("diagnostic",))


def build(name: str, with_diag: bool = True, gated: bool = False) -> Workflow:
    if name == "DIRECT":
        wf = Workflow("DIRECT", (SOLVER,))
    elif name == "CHECK":
        wf = Workflow("CHECK", (SOLVER, Node("verifier", "verifier", "Verification", ("solver",))))
    elif name == "TUTOR":
        if with_diag:
            nodes = (DIAG, SOLVER, CURR, Node("teaching", "teaching", "Intervention", ("diagnostic", "solver", "curriculum")),
                     Node("verifier", "verifier", "Verification", ("teaching",), gated))
        else:  # no student attempt: nothing to diagnose; curriculum keyed on the problem text
            nodes = (SOLVER, Node("curriculum", "curriculum", "CurriculumEvidence"),
                     Node("teaching", "teaching", "Intervention", ("solver", "curriculum")),
                     Node("verifier", "verifier", "Verification", ("teaching",), gated))
        wf = Workflow("TUTOR", nodes)
    else:
        raise ValueError(name)
    wf.validate()
    return wf


_CHECK = re.compile(r"\b(check|verify|is (this|my answer|it) (right|correct)|am i right|correct\?)", re.I)
_HINT = re.compile(r"\b(hint|stuck|don'?t (tell|give)|guide me|nudge|why (is|did)|what.{0,20}wrong|help me understand)", re.I)


def route(req: dict) -> tuple[str, str, bool]:
    """Deterministic router -> (template, reason, with_diag)."""
    text = (req.get("text") or "").strip()
    if not text:
        return "CLARIFY", "empty request", False
    attempt = bool(req.get("student_attempt"))
    intent, constraint = req.get("intent"), req.get("constraint")
    if constraint == "hint_only" or intent in ("hint", "diagnose", "explain"):
        return "TUTOR", f"constraint/intent={constraint}/{intent}", attempt
    if intent == "check" or (attempt and _CHECK.search(text)):
        return "CHECK", "explicit check request", False
    if attempt:
        return "TUTOR", "student attempt present", True
    if intent == "solve":
        return "DIRECT", "explicit solve, no attempt", False
    if _HINT.search(text):
        return "TUTOR", "hint/tutoring language", False
    if _CHECK.search(text):
        return "CLARIFY", "check requested but no attempt supplied", False
    return "DIRECT", "plain problem statement", False
