"""Generate before/after scalability curves (markdown + CSV) from reports/EDUMAS3_M13C/eval/*.jsonl (deterministic; no model)."""
import json, csv
from pathlib import Path
R = Path(__file__).resolve().parents[1] / "reports/EDUMAS3_M13C"; E = R / "eval"
def load(f): return {r["N"]: r for r in map(json.loads, open(E / f"{f}.jsonl"))} if (E / f"{f}.jsonl").exists() else {}
md = ["# M13-C before/after scalability curves (baseline = `candidate-edumas3-m13`, optimized = `candidate-edumas3-m13c`; identical deterministic data, same host, scripted/hash only)\n",
      "N = rows per table (messages N+40,000 incl. 20 learners × 1,000 interactions; artifacts N; checkpoints N; workflows N; events 2N; memory items N + 1 heavy learner × 1,000; learners N/10).\n"]
rows = []
for be, title in (("sqlite", "SQLite (embedded, emulated index not involved)"), ("postgres", "Native PostgreSQL")):
    b, o, m = load(f"{be}_baseline_m13"), load(f"{be}_optimized_m13c"), load(f"{be}_migration_m13c")
    if not b or not o: continue
    md.append(f"\n## {title}\n\n### Read latency p50 / p95 (ms), baseline → optimized\n\n| path | " + " | ".join(f"N={n:,}" for n in sorted(b)) + " |\n|---|" + "---|" * len(b))
    for k in b[min(b)]["latency"]:
        md.append(f"| {k} | " + " | ".join(f"{b[n]['latency'][k]['p50_ms']:.3f} / {b[n]['latency'][k]['p95_ms']:.3f} → **{o[n]['latency'][k]['p50_ms']:.3f} / {o[n]['latency'][k]['p95_ms']:.3f}**" for n in sorted(b)) + " |")
        for n in sorted(b): rows.append([be, k, n, b[n]["latency"][k]["p50_ms"], b[n]["latency"][k]["p95_ms"], o[n]["latency"][k]["p50_ms"], o[n]["latency"][k]["p95_ms"]])
    for k in b[min(b)]["retrieval"]:
        md.append(f"| retrieval: {k} (m3 arm, no vector index) | " + " | ".join(f"{b[n]['retrieval'][k]['p50_ms']:.3f} / {b[n]['retrieval'][k]['p95_ms']:.3f} → **{o[n]['retrieval'][k]['p50_ms']:.3f} / {o[n]['retrieval'][k]['p95_ms']:.3f}**" for n in sorted(b)) + " |")
    md.append("\n### Insert overhead (rows/s into populated tables), baseline → optimized\n\n| table | " + " | ".join(f"N={n:,}" for n in sorted(b)) + " |\n|---|" + "---|" * len(b))
    for t in b[min(b)]["insert_overhead"]: md.append(f"| {t} | " + " | ".join(f"{b[n]['insert_overhead'][t]['rows_per_s']:,} → {o[n]['insert_overhead'][t]['rows_per_s']:,} ({(o[n]['insert_overhead'][t]['rows_per_s'] / b[n]['insert_overhead'][t]['rows_per_s'] - 1) * 100:+.0f}%)" for n in sorted(b)) + " |")
    md.append("\n### Storage, migration, CPU, RAM\n\n| N | index bytes baseline → optimized (MB) | table+index total (MB) | migration on populated DB (s) | CPU s (build+probe) | peak RSS MB |\n|---|---|---|---|---|---|")
    for n in sorted(b):
        sz = lambda r, key: sum(v.get(key, 0) for v in r["storage"].values() if isinstance(v, dict)) / 1e6
        tot = lambda r: sum(v.get("table_bytes", 0) + v.get("index_bytes", 0) for v in r["storage"].values() if isinstance(v, dict)) / 1e6
        md.append(f"| {n:,} | {sz(b[n], 'index_bytes'):.1f} → {sz(o[n], 'index_bytes'):.1f} | {tot(b[n]):.1f} → {tot(o[n]):.1f} | {m[n]['migration_on_populated_db']['seconds'] if n in m and m[n]['migration_on_populated_db'] else 'n/a'} | {b[n]['cpu_s_total']} → {o[n]['cpu_s_total']} | {b[n]['peak_rss_mb']} → {o[n]['peak_rss_mb']} |")
    md.append("\n### Query plans at the largest N\n")
    for k in b[max(b)]["plans"]: md.append(f"* **{k}**: before `{b[max(b)]['plans'][k][:150]}` → after `{o[max(b)]['plans'][k][:150]}`")
q = [json.loads(l) for l in open(E / "native_qdrant.jsonl")] if (E / "native_qdrant.jsonl").exists() else []
if q:
    md.append("\n## Native PostgreSQL + native Qdrant retrieval (hash embeddings; 21,000 points; 2,000 learners × 10 items + 1 learner × 1,000)\n\n| revision | typical learner p50 / p95 ms | heavy learner (1,000 items) p50 / p95 ms | delivery digest (150 probes) |\n|---|---|---|---|")
    for r in q: md.append(f"| {'M13 (full load)' if r['pushdown'] == '0' else 'M13-C (pushdown)'} | {r['retrieval']['typical_learner']['p50_ms']} / {r['retrieval']['typical_learner']['p95_ms']} | {r['retrieval']['heavy_learner_1000_items']['p50_ms']} / {r['retrieval']['heavy_learner_1000_items']['p95_ms']} | `{r['delivery_digest']}` |")
(R / "SCALABILITY_CURVES.md").write_text("\n".join(md) + "\n")
with open(R / "curves.csv", "w", newline="") as f: w = csv.writer(f); w.writerow(["backend", "path", "N", "base_p50_ms", "base_p95_ms", "opt_p50_ms", "opt_p95_ms"]); w.writerows(rows)
print("\n".join(md)[:3000])
