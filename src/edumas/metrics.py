"""M13-A in-process metrics (no extra infrastructure): counters, gauges, fixed-bucket histograms; Prometheus text exposition at GET /metrics. Thread-safe, allocation-light."""
from __future__ import annotations
import threading, time
from contextlib import contextmanager

BUCKETS = (0.001, 0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30, 60, 120)


class Metrics:
    def __init__(self):
        self._l = threading.Lock(); self.c: dict = {}; self.g: dict = {}; self.h: dict = {}

    @staticmethod
    def _k(name, labels): return (name, tuple(sorted((labels or {}).items())))

    def inc(self, name, n=1, **labels):
        with self._l: k = self._k(name, labels); self.c[k] = self.c.get(k, 0) + n

    def set(self, name, v, **labels):
        with self._l: self.g[self._k(name, labels)] = v

    def observe(self, name, v, **labels):
        with self._l:
            k = self._k(name, labels); h = self.h.setdefault(k, {"n": 0, "sum": 0.0, "b": [0] * (len(BUCKETS) + 1), "vals": []})
            h["n"] += 1; h["sum"] += v
            for i, b in enumerate(BUCKETS):
                if v <= b: h["b"][i] += 1; break
            else: h["b"][-1] += 1
            if len(h["vals"]) < 20000: h["vals"].append(v)       # bounded reservoir for exact test-time percentiles

    @contextmanager
    def timer(self, name, **labels):
        t = time.perf_counter()
        try: yield
        finally: self.observe(name, time.perf_counter() - t, **labels)

    def pct(self, name, q, **labels):
        with self._l:
            h = self.h.get(self._k(name, labels))
            if not h or not h["vals"]: return None
            v = sorted(h["vals"]); return v[min(len(v) - 1, int(round(q * (len(v) - 1))))]

    def value(self, name, **labels):
        with self._l: k = self._k(name, labels); return self.c.get(k, self.g.get(k, 0))

    def text(self) -> str:
        def lab(ls, extra=""): s = ",".join(f'{a}="{b}"' for a, b in ls); return "{" + s + (("," if s else "") + extra if extra else "") + "}" if (s or extra) else ""
        out = []
        with self._l:
            for (n, ls), v in sorted(self.c.items()): out.append(f"edumas_{n}_total{lab(ls)} {v}")
            for (n, ls), v in sorted(self.g.items()): out.append(f"edumas_{n}{lab(ls)} {v}")
            for (n, ls), h in sorted(self.h.items()):
                cum = 0
                for i, b in enumerate(BUCKETS): cum += h["b"][i]; out.append(f'edumas_{n}_bucket{lab(ls, "le=" + chr(34) + str(b) + chr(34))} {cum}')
                out.append(f'edumas_{n}_bucket{lab(ls, "le=" + chr(34) + "+Inf" + chr(34))} {h["n"]}'); out.append(f"edumas_{n}_sum{lab(ls)} {h['sum']:.6f}"); out.append(f"edumas_{n}_count{lab(ls)} {h['n']}")
                for q in (0.5, 0.95, 0.99):
                    v = sorted(h["vals"]); 
                    if v: out.append(f'edumas_{n}_quantile{lab(ls, "q=" + chr(34) + str(q) + chr(34))} {v[min(len(v) - 1, int(round(q * (len(v) - 1))))]:.6f}')
        return "\n".join(out) + "\n"


METRICS = Metrics()
