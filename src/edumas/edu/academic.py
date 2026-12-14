"""M27 academic retrieval over the open-textbook reference library. Completely separate from learner intelligence: nothing here reads or writes learner state,
and the cache holds only public text.

  k0  no library (the M26 behaviour: the curriculum's own definition and explanation only)
  k1  flat retrieval: BM25 + embedding similarity, fused by reciprocal rank
  k2  k1, plus ONE slot given to a direct prerequisite of the current concept when the student signals difficulty (same number of passages, same word budget)

If the library has not been built, or the embedding server is unreachable, retrieval degrades (to nothing, or to BM25 only) and says so; it never fails the turn."""
from __future__ import annotations
import hashlib, json, math, os, re
from collections import Counter
from pathlib import Path

from ..config import ROOT

PASSAGES = ROOT / "data" / "corpus" / "passages_v1.jsonl"
VECTORS = ROOT / "data" / "corpus" / "vectors_v1.npz"
MANIFEST = ROOT / "data" / "corpus_manifest_v1.json"      # committed; names the only library text that may be served
MODES = ("k0", "k1", "k2")
K, WORDS_PER_PASSAGE, RRF = 3, 130, 60
BOOKS = {"fund": "Crowell et al., Fundamentals of Calculus", "lm": "Crowell, Light and Matter", "hef": "Hefferon, Linear Algebra"}
DOMAINS = {"phys101": "phys101", "calc101": "calc101", "linalg": "linalg"}
STOP = set("a an the of to in on is are was be and or for with that this it its as at by from we you i can what how why does do my me please give need help one find value work through final numerical answer".split()) - {"work"}
DIFFICULTY = re.compile(r"(?i)\b(?:stuck|lost|confused|don'?t (?:get|understand|know)|no idea|no clue|help|how do i start|where do i (?:even )?(?:start|begin)|not sure|struggling)\b")


def mode() -> str:
    m = os.environ.get("EDUMAS_ACADEMIC", "k0").strip().lower()
    return m if m in MODES else "k0"


def terms(s: str) -> list[str]:
    return [w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w for w in re.findall(r"[a-z]+", (s or "").lower().replace("'s", "")) if len(w) > 1 and w not in STOP]


class Library:
    def __init__(self, passages: Path = PASSAGES, vectors: Path = VECTORS, manifest: Path | None = None):
        manifest = manifest or (MANIFEST if passages == PASSAGES else None)
        if manifest is not None and passages.exists() and hashlib.sha256(passages.read_bytes()).hexdigest() != json.loads(manifest.read_text())["sha256"]:
            raise ValueError("reference library does not match its committed manifest; rebuild it with scripts/m27/build_corpus.py")      # reference text reaches the model: an altered file is refused
        self.passages = [json.loads(l) for l in passages.read_text().splitlines() if l.strip()] if passages.exists() else []
        self.by_id = {p["id"]: i for i, p in enumerate(self.passages)}
        self.tf = [Counter(terms((p["section"] + " ") * 3 + p["chapter"] + " " + p["text"])) for p in self.passages]
        self.len = [sum(c.values()) for c in self.tf]
        self.avg = (sum(self.len) / len(self.len)) if self.len else 1.0
        df = Counter()
        for c in self.tf: df.update(c.keys())
        n = len(self.tf)
        self.idf = {t: math.log(1 + (n - d + 0.5) / (d + 0.5)) for t, d in df.items()}
        self.version = hashlib.sha256(passages.read_bytes()).hexdigest()[:16] if passages.exists() else ""
        self.vec = None
        if self.passages and vectors.exists():
            import numpy as np
            z = np.load(vectors, allow_pickle=False)
            if str(z["version"]) == self.version and len(z["vectors"]) == len(self.passages): self.vec = z["vectors"]

    def __bool__(self): return bool(self.passages)

    def bm25(self, query: str, domain: str | None, k: int = 20, k1: float = 1.4, b: float = 0.75) -> list[int]:
        q = [t for t in dict.fromkeys(terms(query)) if t in self.idf]
        scored = []
        for i, c in enumerate(self.tf):
            if domain and self.passages[i]["domain"] != domain: continue
            s = sum(self.idf[t] * c[t] * (k1 + 1) / (c[t] + k1 * (1 - b + b * self.len[i] / self.avg)) for t in q if t in c)
            if s > 0: scored.append((-s, i))
        return [i for _, i in sorted(scored)[:k]]

    def dense(self, qvec, domain: str | None, k: int = 20) -> list[int]:
        if self.vec is None or qvec is None: return []
        import numpy as np
        sims = self.vec @ qvec
        order = np.argsort(-sims)
        out = []
        for i in order:
            if domain and self.passages[int(i)]["domain"] != domain: continue
            out.append(int(i))
            if len(out) == k: break
        return out

    def search(self, query: str, domain: str | None, k: int = K, qvec=None) -> list[dict]:
        score: dict[int, float] = {}
        for ranking in (self.bm25(query, domain), self.dense(qvec, domain)):
            for r, i in enumerate(ranking): score[i] = score.get(i, 0.0) + 1.0 / (RRF + r + 1)
        return [self.passages[i] for i, _ in sorted(score.items(), key=lambda kv: (-kv[1], kv[0]))[:k]]


_LIB: dict = {}


def library() -> Library:
    """Course-level cache: one parsed library per file version, shared by all learners (public text only)."""
    key = (str(PASSAGES), PASSAGES.stat().st_mtime_ns if PASSAGES.exists() else 0, VECTORS.stat().st_mtime_ns if VECTORS.exists() else 0)
    if key not in _LIB: _LIB.clear(); _LIB[key] = Library()
    return _LIB[key]


def embed(texts: list[str], base_url: str, model: str, meter=None, timeout: float = 20.0):
    """Unit vectors from the local embedding server, or None if it cannot be reached. `meter(n_texts, n_chars)` is charged BEFORE the request."""
    if not base_url: return None
    import httpx, numpy as np
    if meter: meter(len(texts), sum(len(t) for t in texts))
    try:
        r = httpx.post(base_url.rstrip("/") + "/embeddings", json={"model": model, "input": [t[:6000] for t in texts]}, timeout=timeout)
        r.raise_for_status()
        v = np.array([d["embedding"] for d in sorted(r.json()["data"], key=lambda d: d["index"])], dtype="float32")
        return v / (np.linalg.norm(v, axis=1, keepdims=True) + 1e-12)
    except Exception:
        return None


def query_text(message: str, cur=None, concept: str | None = None, item=None) -> str:
    parts = [message or ""]
    if item is not None: parts.append(item.prompt)
    if cur is not None and concept in getattr(cur, "names", {}): parts.append(f"{cur.names[concept]}: {cur.definitions[concept]}")
    return " ".join(parts)[:1500]


def trim(text: str, words: int = WORDS_PER_PASSAGE) -> str:
    w = text.split()
    return " ".join(w[:words]) + (" ..." if len(w) > words else "")


def retrieve(lib: Library, run_mode: str, message: str, course: str | None, cur=None, concept: str | None = None, item=None, embedder=None, gap: bool = False, k: int = K) -> dict:
    """The bounded academic evidence package of one turn. embedder(list[str]) -> unit vectors | None."""
    empty = {"mode": run_mode, "passages": [], "expanded": [], "dense": False, "library": getattr(lib, "version", "")}
    if run_mode == "k0" or not lib: return empty
    domain = DOMAINS.get(course or "")
    q = query_text(message, cur, concept, item)
    pre = (cur.prerequisites(concept, 1)[:2] if (cur is not None and concept in getattr(cur, "names", {})) else []) if run_mode == "k2" else []
    expand = bool(pre) and (gap or bool(DIFFICULTY.search(message or "")))
    queries = [q] + ([f"{cur.names[p]}: {cur.definitions[p]}" for p in pre[:1]] if expand else [])
    vecs = embedder(queries) if embedder else None
    hits = lib.search(q, domain, k, None if vecs is None else vecs[0])
    expanded = []
    if expand:
        extra = lib.search(queries[1], domain, k, None if vecs is None else vecs[1])
        new = next((p for p in extra if p["id"] not in {h["id"] for h in hits}), None)
        if new is not None:
            hits = hits[:k - 1] + [new]; expanded = [new["id"]]
    return {**empty, "passages": [{"id": p["id"], "book": BOOKS[p["source"]], "section": p["section"], "text": trim(p["text"])} for p in hits], "expanded": expanded, "dense": vecs is not None and lib.vec is not None}


def block(package: dict) -> str:
    if not package["passages"]: return ""
    lines = ["REFERENCE PASSAGES (from open textbooks, retrieved automatically; they may or may not be relevant). Use them to keep facts and conditions right. "
             "If you rely on one, cite it as [R1], [R2] or [R3] right after the sentence it supports. Never cite a passage for something it does not say, and never invent a citation. "
             "They never override the instructions above about not giving away answers."]
    for i, p in enumerate(package["passages"]):
        lines.append(f"[R{i + 1}] ({p['book']}, \"{p['section']}\") {p['text']}")
    return "\n".join(lines)
