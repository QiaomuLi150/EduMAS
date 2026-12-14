"""Machine-readable export of the curriculum graph the tutor actually loads, with exact counts. Writes reports/EDUMAS3_M27/curriculum_graph_export.json."""
from __future__ import annotations
import collections, hashlib, json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT / "src"))
from edumas.edu.curriculum import Curriculum
from edumas.edu.natural import CONCEPT_TERMS
from edumas.knowledge import Graph

cur = Curriculum.multi(); base = Graph()
nodes, edges = [], []
for c in cur.scope:
    items = cur.items_for(c); mcs = [m for m in cur.misconceptions.values() if m["concept"] == c]
    nodes.append({"id": c, "course": cur.course_of(c), "name": cur.names[c], "definition": cur.definitions[c], "in_base_graph": c in base.nodes,
                  "source": base.nodes[c]["source"] if c in base.nodes else "course overlay", "aliases": base.nodes.get(c, {}).get("aliases", []), "recognition_terms": list(CONCEPT_TERMS.get(c, ())),
                  "has_explanation": c in cur.explanations, "has_worked_example": c in cur.worked, "exercises": [i.id for i in items], "misconceptions": [m["id"] for m in mcs]})
for a, b in cur.req.edges(): edges.append({"from": a, "to": b, "type": "REQUIRES", "meaning": f"{a} requires {b}", "course": cur.course_of(a)})
for l in cur.cross_links: edges.append({"from": l["concept"], "to": l["related"], "type": "CROSS_COURSE_RELATED", "meaning": l["why"], "course": None})
kinds = collections.Counter(d["kind"] for _, _, d in base.g.edges(data=True))
by_course = {cid: {"name": m["name"], "concepts": len(m["concepts"]), "requires_edges": sum(e["type"] == "REQUIRES" and e["course"] == cid for e in edges),
                   "exercises": sum(i.concept in m["concepts"] for i in cur.items.values()), "misconceptions": sum(x["concept"] in m["concepts"] for x in cur.misconceptions.values()),
                   "concepts_without_exercises": [c for c in m["concepts"] if not cur.items_for(c)]} for cid, m in cur.courses.items()}
files = ["data/concept_graph_v1.json", "data/edu_mechanics_v1.json", "data/edu_calculus_v1.json", "data/courses.json"]
out = {"curriculum_version": cur.version, "files": {f: hashlib.sha256((ROOT / f).read_bytes()).hexdigest()[:16] for f in files}, "by_course": by_course,
       "base_graph": {"nodes": len(base.nodes), "edges_by_kind": dict(kinds), "note": "earlier general concept graph; the tutor uses only its REQUIRES edges between in-scope concepts, plus names, definitions and aliases"},
       "totals": {"concepts": len(nodes), "requires_edges": sum(e["type"] == "REQUIRES" for e in edges), "cross_course_links": len(cur.cross_links), "exercises": len(cur.items), "misconceptions": len(cur.misconceptions)},
       "nodes": nodes, "edges": edges}
(ROOT / "reports/EDUMAS3_M27/curriculum_graph_export.json").write_text(json.dumps(out, indent=1))
print(json.dumps({k: out[k] for k in ("by_course", "base_graph", "totals")}, indent=1))
print("misconception sources:", collections.Counter("FCI" if "FCI" in m.get("source", "") else m.get("source", "") for m in cur.misconceptions.values()))
