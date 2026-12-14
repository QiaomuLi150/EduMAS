"""Lightweight curriculum compiler (M27). Deterministic; no model call.

  qualified source passages -> sections -> CANDIDATE concepts -> CANDIDATE prerequisites -> reference mapping        (`candidates`, automatic)
  + a curation file written by a person -> assessment registration -> validation -> versioned course package        (`build`)

Nothing automatic becomes trusted: candidates are suggestions, the package is marked draft, and structural validation says nothing about educational correctness.

    compile_course.py candidates linalg          # writes data/corpus/linalg_candidates.json and measures them against data/course_ref_linalg_v1.json
    compile_course.py build linalg               # curation + candidates -> data/edu_linalg_v0.json and data/courses_experimental.json
"""
from __future__ import annotations
import ast, hashlib, json, re, sys, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
PASSAGES = ROOT / "data" / "corpus" / "passages_v1.jsonl"
ELIGIBLE_LICENSES = ("CC BY", "CC BY-SA", "CC BY-SA 3.0", "CC BY-SA 2.5 or GFDL", "CC0")      # NonCommercial and no-AI terms are not eligible
GENERIC = {"definition", "definitions", "examples", "and", "of", "the", "a", "properties", "introduction", "linear", "set", "sets", "method", "optional", "mechanics", "comparing", "any", "represents"}
MIN_PASSAGES = 3


def load(domain: str) -> list[dict]:
    return [p for p in (json.loads(l) for l in PASSAGES.read_text().splitlines()) if p["domain"] == domain]


def candidates(domain: str) -> dict:
    ps = load(domain); groups: dict = {}
    for p in ps: groups.setdefault((p["id"].split(".")[1], p["section"]), []).append(p)
    out = []
    for (file, section), members in groups.items():
        if len(members) < MIN_PASSAGES: continue      # chapter openers are not concepts
        name = section
        if set(re.findall(r"[a-z]+", section.lower())) <= GENERIC: name = f"{members[0]['chapter']}: {section}"
        out.append({"key": re.sub(r"[^a-z0-9]+", "_", f"{file}_{name}".lower()).strip("_")[:60], "name": name, "chapter": members[0]["chapter"], "order": len(out), "passages": [m["id"] for m in members]})
    text = {c["key"]: " ".join(p["text"].lower() for p in ps if p["id"] in set(c["passages"])) for c in out}
    edges = []
    for b in out:
        for a in out[:b["order"]]:
            key_terms = [w for w in re.findall(r"[a-z]{5,}", (a["name"] + " " + a["chapter"]).lower()) if w not in GENERIC]
            if not key_terms: continue
            members = [p["text"].lower() for p in ps if p["id"] in set(b["passages"])]
            share = max(sum(w in m for m in members) / len(members) for w in set(key_terms))
            own = {w for w in re.findall(r"[a-z]{5,}", (b["name"] + " " + b["chapter"]).lower())}
            if share >= 0.5 and not set(key_terms) <= own: edges.append({"from": b["key"], "to": a["key"], "support": round(share, 2)})
    best: dict = {}
    for e in sorted(edges, key=lambda e: -e["support"]):
        best.setdefault(e["from"], [])
        if len(best[e["from"]]) < 2: best[e["from"]].append(e)      # at most two suggested prerequisites per concept
    return {"domain": domain, "passages": len(ps), "candidates": out, "edges": [e for v in best.values() for e in v]}


def measure(c: dict, reference: Path) -> dict:
    ref = json.loads(reference.read_text())

    def gold_of(cand):
        s = (cand["name"]).lower()
        return next((g["key"] for g in ref["concepts"] if re.search(g["title_match"], s)), None) or next((g["key"] for g in ref["concepts"] if re.search(g["title_match"], cand["chapter"].lower())), None)
    mapping = {x["key"]: gold_of(x) for x in c["candidates"]}
    found = {g for g in mapping.values() if g}
    predicted = {(mapping[e["from"]], mapping[e["to"]]) for e in c["edges"] if mapping.get(e["from"]) and mapping.get(e["to"]) and mapping[e["from"]] != mapping[e["to"]]}
    gold = {tuple(e) for e in ref["prerequisites"]}
    return {"candidates": len(mapping), "matching_a_reference_concept": sum(bool(v) for v in mapping.values()), "concept_precision": round(sum(bool(v) for v in mapping.values()) / max(1, len(mapping)), 3),
            "reference_concepts": len(ref["concepts"]), "reference_concepts_found": len(found), "concept_recall": round(len(found) / len(ref["concepts"]), 3), "missed": sorted({g["key"] for g in ref["concepts"]} - found),
            "suggested_edges_between_reference_concepts": len(predicted), "correct_edges": len(predicted & gold), "edge_precision": round(len(predicted & gold) / max(1, len(predicted)), 3), "edge_recall": round(len(predicted & gold) / len(gold), 3)}


# ---------------------------------------------------------------------------------------------------- package building and validation
_CHECK_NODES = (ast.Expression, ast.Call, ast.Name, ast.Load, ast.List, ast.Constant, ast.Attribute, ast.BinOp, ast.UnaryOp, ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Pow, ast.USub, ast.Subscript)


def check_key(expr: str) -> float:
    """Evaluate an answer-key check such as 'Matrix([[2,1],[1,3]]).det()'. Only Matrix, a few of its methods, lists, numbers and arithmetic."""
    import sympy as sp
    tree = ast.parse(expr, mode="eval")
    for n in ast.walk(tree):
        if not isinstance(n, _CHECK_NODES): raise ValueError(f"not allowed in a key check: {type(n).__name__}")
        if isinstance(n, ast.Name) and n.id != "Matrix": raise ValueError(f"name not allowed: {n.id}")
        if isinstance(n, ast.Attribute) and n.attr not in ("det", "inv", "rank", "norm", "dot"): raise ValueError(f"method not allowed: {n.attr}")
    return float(sp.N(eval(compile(tree, "<key>", "eval"), {"__builtins__": {}, "Matrix": sp.Matrix})))


def validate(pkg: dict, passages: set[str], license_name: str) -> list[str]:
    import networkx as nx
    problems = []
    ids = [c["id"] for c in pkg["concepts"]]
    if len(ids) != len(set(ids)): problems.append("duplicate concept id")
    names = [c["name"].lower() for c in pkg["concepts"]]
    if len(names) != len(set(names)): problems.append("duplicate concept name")
    g = nx.DiGraph(); g.add_nodes_from(ids)
    for a, kind, b in pkg["edges"]:
        if kind != "REQUIRES" or a not in ids or b not in ids: problems.append(f"bad edge {a} {kind} {b}")
        else: g.add_edge(a, b)
    if not nx.is_directed_acyclic_graph(g): problems.append("prerequisite cycle")
    for c in pkg["concepts"]:
        if not c.get("references"): problems.append(f"{c['id']}: no reference passage")
        problems += [f"{c['id']}: unknown reference {r}" for r in c.get("references", []) if r not in passages]
        if c["id"] not in pkg["explanations"] or c["id"] not in pkg["worked_examples"]: problems.append(f"{c['id']}: missing explanation or worked example")
    mcs = {m["id"] for m in pkg["misconceptions"]}
    for it in pkg["items"]:
        if it["concept"] not in ids: problems.append(f"{it['id']}: unknown concept")
        if len(it["hints"]) != 3: problems.append(f"{it['id']}: needs three hints")
        if any(re.search(rf"(?<![\d.])(?:is|=|equals|get)\s*{re.escape('%g' % it['answer'])}(?!\d|\.\d)", h) for h in it["hints"]): problems.append(f"{it['id']}: a hint states the answer")
        try:
            if abs(check_key(it["check"]) - it["answer"]) > max(it["tol"], 1e-9): problems.append(f"{it['id']}: answer key disagrees with its check")
        except Exception as e: problems.append(f"{it['id']}: key not checkable ({type(e).__name__})")
        problems += [f"{it['id']}: unknown misconception" for d in it["distractors"] if d.get("misconception") and d["misconception"] not in mcs]
    for c in ids:
        if not any(i["concept"] == c for i in pkg["items"]): problems.append(f"{c}: no exercise")
    if license_name not in ELIGIBLE_LICENSES: problems.append(f"licence not eligible: {license_name}")
    return problems


def build(domain: str) -> dict:
    t0 = time.time()
    c = candidates(domain); cur = json.loads((ROOT / f"data/course_curation_{domain}_v1.json").read_text())
    by_key = {x["key"]: x for x in c["candidates"]}; passages = {p["id"] for p in load(domain)}
    concepts = []
    for k in cur["concepts"]:
        refs = [pid for key in k["from_candidates"] for pid in by_key.get(key, {}).get("passages", [])][:6] or [p for p in passages if any(p.startswith(x) for x in k.get("from_sections", []))]
        refs = refs or sorted(p for p in passages for x in k.get("from_sections", []) if p.startswith(x))[:6]
        concepts.append({"id": k["id"], "name": k["name"], "definition": k["definition"], "terms": k["terms"], "references": sorted(refs)[:6]})
    pkg = {"version": f"edu-{domain}-draft-0", "status": "draft", "educator_reviewed": False, "license": "course text and exercises project-authored (draft); reference passages " + cur["source_license"],
           "source": cur["source"], "scope": [k["id"] for k in concepts], "concepts": concepts, "edges": cur["edges"], "explanations": cur["explanations"], "worked_examples": cur["worked_examples"],
           "misconceptions": cur["misconceptions"], "items": cur["items"]}
    problems = validate(pkg, passages, cur["source_license"])
    report = {"problems": problems, "concepts": len(concepts), "edges": len(pkg["edges"]), "exercises": len(pkg["items"]), "machine_seconds": round(time.time() - t0, 1),
              "manual": {"concepts_written": len(concepts), "candidates_used": sum(bool(k["from_candidates"]) for k in cur["concepts"]), "candidates_discarded": len(c["candidates"]) - len({x for k in cur["concepts"] for x in k["from_candidates"]}),
                         "edges_written_by_hand": len(cur["edges"]), "edges_that_were_suggested": None, "exercises_written": len(cur["items"]), "hints_written": 3 * len(cur["items"])}}
    key_of = {x: k["id"] for k in cur["concepts"] for x in k["from_candidates"]}
    report["manual"]["edges_that_were_suggested"] = len({(key_of.get(e["from"]), key_of.get(e["to"])) for e in c["edges"]} & {(a, b) for a, _, b in cur["edges"]})
    if not problems:
        out = ROOT / f"data/edu_{domain}_v0.json"; out.write_text(json.dumps(pkg, indent=1) + "\n")
        reg = json.loads((ROOT / "data/courses.json").read_text())
        reg["courses"][domain] = {"name": cur["course_name"], "overlay": out.name, "aliases": cur["aliases"], "status": "experimental"}
        (ROOT / "data/courses_experimental.json").write_text(json.dumps(reg, indent=1) + "\n")
        report["package_sha256"] = hashlib.sha256(out.read_bytes()).hexdigest()[:16]
    return report


if __name__ == "__main__":
    cmd, domain = sys.argv[1], sys.argv[2]
    ev = ROOT / "evidence" / "m27" / "onboarding"; ev.mkdir(parents=True, exist_ok=True)
    if cmd == "candidates":
        t0 = time.time(); c = candidates(domain); (ROOT / "data/corpus" / f"{domain}_candidates.json").write_text(json.dumps(c, indent=1))
        m = {**measure(c, ROOT / f"data/course_ref_{domain}_v1.json"), "machine_seconds": round(time.time() - t0, 1)}
        (ev / f"{domain}_extraction.json").write_text(json.dumps({**m, "candidate_list": [{k: x[k] for k in ("key", "name", "chapter")} for x in c["candidates"]], "edges": c["edges"]}, indent=1))
        print(json.dumps(m, indent=1))
        for x in c["candidates"]: print(" ", x["key"], "|", x["name"], "|", len(x["passages"]))
        print([(e["from"][:25], e["to"][:25]) for e in c["edges"]])
    else:
        r = build(domain); (ev / f"{domain}_build.json").write_text(json.dumps(r, indent=1)); print(json.dumps(r, indent=1))
