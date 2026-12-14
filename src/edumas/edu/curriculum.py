"""Curriculum slice (college-level mechanics): the existing concept graph (data/concept_graph_v1.json) plus the expert-authored overlay (data/edu_mechanics_v1.json).
Prerequisites are REQUIRES edges only (never AFFECTS or alias matches). Misconceptions carry a source (FCI Table II code or 'authored'); items are original and carry answer-free hint ladders."""
from __future__ import annotations
import json, re
from dataclasses import dataclass
from pathlib import Path
import networkx as nx
from ..config import ROOT
from ..knowledge import Graph

OVERLAY = ROOT / "data" / "edu_mechanics_v1.json"
COURSES = ROOT / "data" / "courses.json"


def course_named_in(cur, text: str, current: str | None) -> str | None:
    """The course a statement limits itself to: 'for calculus', 'in my physics class', 'in this course'. None = no course named."""
    if current and re.search(r"(?i)\b(?:in|for)\s+this\s+(?:course|class|subject)\b", text or ""): return current
    for cid, meta in cur.courses.items():
        for a in meta.get("aliases", []):
            if re.search(rf"(?i)\b(?:in|for|with)\s+(?:the\s+|my\s+)?{re.escape(a)}\b", text or ""): return cid
    return None


@dataclass(frozen=True)
class Item:
    id: str; concept: str; prompt: str; unit: str; answer: float; tol: float; distractors: tuple; hints: tuple; probe_item: str | None; transfer_item: str | None; split: str = "final"


class Curriculum:
    def __init__(self, overlay: Path = OVERLAY):
        import os as _os; self.active_split = _os.environ.get("EDUMAS_EDU_SPLIT", "final")      # which item split the controller and the pool draw NEW exercises from (M23 PER-L uses 'per')
        self.base = Graph(); d = json.loads(overlay.read_text()); self.doc = d; self.version = d["version"]
        self.scope = list(d["scope"]); self.names = {n["id"]: n["name"] for n in self.base.nodes.values()} | {c["id"]: c["name"] for c in d["concepts"]}
        self.definitions = {n["id"]: n["definition"] for n in self.base.nodes.values()} | {c["id"]: c["definition"] for c in d["concepts"]}
        self.explanations = d["explanations"]; self.worked = d["worked_examples"]
        self.terms = {c["id"]: tuple(t.lower() for t in c.get("terms", ())) for c in d["concepts"]}      # M27: how a course package says its concepts are talked about
        self.req = nx.DiGraph(); self.req.add_nodes_from(self.scope)
        for a, b, kd in self.base.g.edges(data=True):
            if kd["kind"] == "REQUIRES" and a in self.scope and b in self.scope: self.req.add_edge(a, b)
        for a, k, b in d["edges"]:
            assert k == "REQUIRES" and a in self.scope and b in self.scope, (a, k, b); self.req.add_edge(a, b)
        assert nx.is_directed_acyclic_graph(self.req), "REQUIRES edges must form a DAG"
        self.misconceptions = {m["id"]: m for m in d["misconceptions"]}
        self.items = {i["id"]: Item(i["id"], i["concept"], i["prompt"], i["unit"], float(i["answer"]), float(i["tol"]), tuple(i["distractors"]), tuple(i["hints"]), i.get("probe_item"), i.get("transfer_item"), i.get("split", "final")) for i in d["items"]}
        self.courses = {"phys101": {"name": "Classical mechanics", "concepts": list(self.scope), "aliases": ["physics", "mechanics"]}}; self.cross_links = []
        self._validate()

    @classmethod
    def multi(cls, registry: Path | None = None) -> "Curriculum":
        """All registered courses in one namespace: concept, item and misconception ids are unique across courses, REQUIRES edges never cross a course.
        `cross_links` are explicit, informational relations between courses; they never transfer evidence or mastery."""
        import os as _os; registry = registry or Path(_os.environ.get("EDUMAS_COURSES_REGISTRY") or COURSES)      # M27: an experimental course set is opted into, never the default
        reg = json.loads(registry.read_text()); first, *rest = list(reg["courses"].items())
        out = cls(registry.parent / first[1]["overlay"]); out.courses = {first[0]: {"name": first[1]["name"], "concepts": list(out.scope), "aliases": first[1].get("aliases", [])}}
        for cid, meta in rest:
            d = json.loads((registry.parent / meta["overlay"]).read_text()); scope = list(d["scope"])
            part_items = {i["id"]: Item(i["id"], i["concept"], i["prompt"], i["unit"], float(i["answer"]), float(i["tol"]), tuple(i["distractors"]), tuple(i["hints"]), i.get("probe_item"), i.get("transfer_item"), i.get("split", "final")) for i in d["items"]}
            clash = (set(scope) & set(out.scope)) | (set(part_items) & set(out.items)) | ({m["id"] for m in d["misconceptions"]} & set(out.misconceptions))
            assert not clash, ("ids reused across courses", sorted(clash))
            out.scope += scope; out.names.update({c["id"]: c["name"] for c in d["concepts"]}); out.definitions.update({c["id"]: c["definition"] for c in d["concepts"]})
            out.explanations = {**out.explanations, **d["explanations"]}; out.worked = {**out.worked, **d["worked_examples"]}; out.items.update(part_items)
            out.misconceptions.update({m["id"]: m for m in d["misconceptions"]}); out.req.add_nodes_from(scope)
            out.terms.update({c["id"]: tuple(t.lower() for t in c.get("terms", ())) for c in d["concepts"]})
            for a, k, b in d["edges"]:
                assert k == "REQUIRES" and a in scope and b in scope, (a, k, b); out.req.add_edge(a, b)
            out.courses[cid] = {"name": meta["name"], "concepts": scope, "aliases": meta.get("aliases", [])}; out.version += "+" + d["version"]
        for link in reg.get("cross_links", []): assert link["concept"] in out.scope and link["related"] in out.scope, link
        out.cross_links = reg.get("cross_links", [])
        assert nx.is_directed_acyclic_graph(out.req); out._validate()
        return out

    def view(self, course: str) -> "Curriculum":
        """The same curriculum restricted to one course: concept resolution, exercise choice and context never see another course's content."""
        import copy
        keep = self.courses[course]["concepts"]; inside = set(keep); v = copy.copy(self); v.scope = list(keep)
        v.items = {k: i for k, i in self.items.items() if i.concept in inside}; v.misconceptions = {k: m for k, m in self.misconceptions.items() if m["concept"] in inside}
        v.req = self.req.subgraph(keep)
        return v

    def course_of(self, concept: str | None) -> str | None:
        return next((c for c, m in self.courses.items() if concept in m["concepts"]), None)

    def _validate(self):
        for m in self.misconceptions.values(): assert m["concept"] in self.scope, m["id"]
        for it in self.items.values():
            assert it.concept in self.scope and len(it.hints) == 3, it.id
            for x in (it.probe_item, it.transfer_item): assert x is None or x in self.items, (it.id, x)
            for dd in it.distractors: assert "misconception" not in dd or dd["misconception"] in self.misconceptions, (it.id, dd)

    # --- graph
    def prerequisites(self, concept: str, depth: int = 2) -> list[str]:
        out, frontier = [], [concept]
        for _ in range(depth):
            nxt = []
            for n in frontier:
                for p in self.req.successors(n):      # edge a -> b means a REQUIRES b
                    if p not in out: out.append(p); nxt.append(p)
            frontier = nxt
        return out

    def dependents(self, concept: str) -> list[str]: return sorted(self.req.predecessors(concept), key=self.scope.index)      # scope order: deterministic
    def items_for(self, concept: str, split: str | None = None) -> list[Item]: return [i for i in self.items.values() if i.concept == concept and (split is None or i.split == split)]
    def flat_related(self, concept: str, k: int = 3) -> list[str]:
        """Flat retrieval alternative (no graph edges): the in-scope concepts whose name or definition shares the most content words with the concept's. Used only as an offline control."""
        words = lambda t: {w for w in re.findall(r"[a-z]{4,}", t.lower())}
        base = words(self.names[concept] + " " + self.definitions[concept])
        sc = sorted(((len(base & words(self.names[c] + " " + self.definitions[c])), c) for c in self.scope if c != concept), reverse=True)
        return [c for n, c in sc[:k] if n > 0]

    # --- items
    def match(self, item_id: str, answer: float) -> dict:
        """Deterministic comparison of a numeric answer with the key: {'correct', 'candidate_misconception', 'error_type'}; a wrong answer matching no distractor is 'unclassified'."""
        it = self.items[item_id]
        if abs(answer - it.answer) <= max(it.tol, 1e-9 * max(1.0, abs(it.answer))): return {"correct": True, "candidate_misconception": None, "error_type": None}
        for dd in it.distractors:
            if abs(answer - float(dd["value"])) <= max(it.tol, 0.01 * abs(float(dd["value"]))): return {"correct": False, "candidate_misconception": dd.get("misconception"), "error_type": dd.get("error_type")}
        return {"correct": False, "candidate_misconception": None, "error_type": "unclassified"}
