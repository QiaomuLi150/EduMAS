"""M10 memory-index failure injection. FileQ = Qdrant stand-in whose points live in a file, so several OS processes share one 'index'.
Worker mode: run one outbox sync; hold BEFORE the upsert until a go-file appears (stale-upsert schedule), then die with SIGKILL right AFTER the vector became visible and BEFORE the compensating delete."""
import asyncio, json, os, signal, sys, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT / "src")); sys.path.insert(0, str(ROOT / "tests"))
from test_m8_memory import FakeQ, FakeLLM
from edumas.auth import Principal
from edumas.memory.index import MemoryIndex
from edumas.memory.store import MemoryStore
from edumas.storage import Repo
P = Principal("p", frozenset({"L"}))


class FileQ(FakeQ):
    def __init__(self, path, ready=None, go=None, die_after_upsert=False):
        super().__init__(); self.path, self.ready, self.go, self.die = Path(path), ready, go, die_after_upsert; self.cols["c"] = 1
    def _load(self):
        from types import SimpleNamespace
        self.pts = {int(k): SimpleNamespace(id=int(k), payload=v["payload"], vector=v["vector"]) for k, v in (json.loads(self.path.read_text()) if self.path.exists() else {}).items()}
    def _save(self): self.path.write_text(json.dumps({str(k): {"payload": p.payload, "vector": list(p.vector)} for k, p in self.pts.items()}))
    def upsert(self, col, points):
        if self.ready: Path(self.ready).write_text("1")
        if self.go:
            t = time.time()
            while not Path(self.go).exists() and time.time() - t < 30: time.sleep(0.02)
        self._load(); super().upsert(col, points); self._save()
        if self.die: os.kill(os.getpid(), signal.SIGKILL)     # vector visible, compensating delete never runs, outbox row never acknowledged
    def delete(self, col, points_selector): self._load(); super().delete(col, points_selector); self._save()
    def scroll(self, *a, **k): self._load(); return super().scroll(*a, **k)
    def count(self, *a, **k): self._load(); return super().count(*a, **k)


def build(db, qpath, **kw):
    st = MemoryStore(Repo("sqlite", db), enforce=True); q = FileQ(qpath, **kw); idx = MemoryIndex("", FakeLLM(), st, client=q); return st, q, idx


if __name__ == "__main__":
    db, qpath, ready, go, markers, lease = sys.argv[1:7]
    st, q, idx = build(db, qpath, ready=ready, go=go, die_after_upsert=True); idx.inflight_lease_s = float(lease)
    if markers == "off": idx._mark = lambda *a: "none"; idx._resolve = lambda *a: None      # control: the m9b.1 behaviour
    asyncio.run(idx.sync())
