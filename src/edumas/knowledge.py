"""Small versioned concept graph (NetworkX). Deterministic alias lookup; Qdrant is an optional derived index."""
from __future__ import annotations
import json, re
from pathlib import Path
import networkx as nx
from .config import ROOT

GRAPH_PATH = ROOT / "data" / "concept_graph_v1.json"
EDGE_KINDS = {"REQUIRES", "AFFECTS", "EXPLAINED_BY"}


class Graph:
    def __init__(self, path: Path = GRAPH_PATH):
        d = json.loads(path.read_text())
        self.version = d["version"]
        self.nodes = {n["id"]: n for n in d["nodes"]}
        self.g = nx.DiGraph()
        for n in d["nodes"]:
            self.g.add_node(n["id"])
        for a, kind, b in d["edges"]:
            assert kind in EDGE_KINDS and a in self.nodes and b in self.nodes, (a, kind, b)
            self.g.add_edge(a, b, kind=kind)
        req = nx.DiGraph([(a, b) for a, b, k in d["edges"] if k == "REQUIRES"])
        assert nx.is_directed_acyclic_graph(req), "REQUIRES edges must be a DAG"

    def lookup_alias(self, query: str) -> list[str]:
        q = query.lower()
        hits = []
        for nid, n in self.nodes.items():
            terms = [n["name"].lower()] + [a.lower() for a in n.get("aliases", [])]
            if any(re.search(r"\b" + re.escape(t) + r"\b", q) for t in terms):
                hits.append(nid)
        return hits

    def prerequisites(self, nid: str, depth: int = 2) -> list[str]:
        out, frontier = [], [nid]
        for _ in range(depth):
            nxt = []
            for n in frontier:
                for _, b, d in self.g.out_edges(n, data=True):
                    if d["kind"] == "REQUIRES" and b not in out:
                        out.append(b); nxt.append(b)
            frontier = nxt
        return out

    def evidence(self, query: str, concept_ids: list[str] | None = None, mode: str = "local_alias") -> dict:
        ids = concept_ids or self.lookup_alias(query)
        concepts = []
        for i in ids[:3]:
            n = self.nodes[i]
            pre = self.prerequisites(i)
            concepts.append({"id": i, "name": n["name"], "definition": n["definition"], "source": n["source"],
                             "prerequisites": [{"id": p, "name": self.nodes[p]["name"]} for p in pre]})
        return {"concepts": concepts, "prerequisites": list(dict.fromkeys(p["id"] for c in concepts for p in c["prerequisites"])),
                "uncovered": not concepts, "graph_version": self.version, "retrieval_mode": mode}


COLLECTION = "edumas_concepts_proto_v1"   # dedicated, versioned; owned by this project (see manifest payload)


class QdrantIndex:
    """Derived semantic index over the authoritative graph. Deterministic point IDs; graph_version in payload."""
    def __init__(self, url: str, llm, graph: Graph):
        from qdrant_client import QdrantClient
        self.c, self.llm, self.graph = QdrantClient(url=url, timeout=20), llm, graph

    @staticmethod
    def point_id(nid: str, version: str) -> int:
        import hashlib
        return int(hashlib.sha256(f"{version}:{nid}".encode()).hexdigest()[:15], 16)

    async def build(self) -> dict:
        from qdrant_client.models import Distance, VectorParams, PointStruct
        ids = list(self.graph.nodes)
        texts = [f"{self.graph.nodes[i]['name']}: {self.graph.nodes[i]['definition']}" for i in ids]
        vecs = await self.llm.embed(texts)
        dim = len(vecs[0])
        existing = {c.name for c in self.c.get_collections().collections}
        if COLLECTION in existing:
            info = self.c.get_collection(COLLECTION)
            assert info.config.params.vectors.size == dim, "dimension mismatch with existing collection"
        else:
            self.c.create_collection(COLLECTION, vectors_config=VectorParams(size=dim, distance=Distance.COSINE))
        self.c.upsert(COLLECTION, points=[PointStruct(id=self.point_id(i, self.graph.version), vector=v,
                      payload={"concept_id": i, "graph_version": self.graph.version, "owner": "edumas"}) for i, v in zip(ids, vecs)])
        n = self.c.count(COLLECTION, exact=True).count
        return {"collection": COLLECTION, "dim": dim, "distance": "cosine", "count": n, "graph_nodes": len(ids), "graph_version": self.graph.version}

    async def search(self, query: str, k: int = 2) -> list[str]:
        v = (await self.llm.embed([query]))[0]
        hits = self.c.query_points(COLLECTION, query=v, limit=k, with_payload=True).points
        return [h.payload["concept_id"] for h in hits if h.payload.get("graph_version") == self.graph.version]
