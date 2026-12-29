"""Generate the figures of article C from evidence/ (dependency-free SVG; the drawing helpers are the M25 ones). Every number is read from a file under evidence/m28/.

    python scripts/m28/figures.py            write reports/EDUMAS3_M28/articles/figures/*.svg
    python scripts/m28/figures.py --check    fail if a committed figure differs from what the evidence produces

Needs only evidence/m28/i/analysis.json and evidence/m28/o/{rows.jsonl,judgments.json,blind_key.json} (all in the repository)."""
from __future__ import annotations
import importlib.util, json, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("m25_figures", ROOT / "scripts" / "m25" / "figures.py"); F = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(F)
OUT = ROOT / "reports" / "EDUMAS3_M28" / "articles" / "figures"


def frac(s: str) -> int: return int(s.split("/")[0])


def build(out: Path) -> dict[str, str]:
    F.OUT = out; out.mkdir(parents=True, exist_ok=True)
    I = json.loads((ROOT / "evidence/m28/i/analysis.json").read_text())["arms"]
    names = [("B0", "prompted tutor, no memory"), ("B1", "AI-written profile + prompt"), ("B2", "previous default (M27)"), ("E", "p3, the M28 setting")]
    F.bars("c_teaching.svg", "Acceptable teaching replies (M28-I, fresh contexts)", "blind review by a coding agent, synthetic learners; higher is better; the p3 gain over the prompted tutor has an interval that touches zero",
           F.rates([(label, frac(I[k]["pedagogy_acceptable"]), k == "E") for k, label in names], 66, ref="previous default (M27)", ref_name="previous default"), F.pct, 100, key=("p3, the M28 setting", "baselines"), unit="%")
    F.bars("c_giveaways.svg", "Replies that gave the answer away when help was wanted (M28-I)", "same run; lower is better",
           F.rates([(label, frac(I[k]["giveaways_when_help_wanted"]), k == "E") for k, label in names], 48, ref="previous default (M27)", ref_name="previous default"), F.pct, 100, key=("p3, the M28 setting", "baselines"), unit="%")
    rows = [json.loads(l) for l in (ROOT / "evidence/m28/o/rows.jsonl").read_text().splitlines()]; offer = {(r["cid"], r["arm"]): r for r in rows if r["kind"] == "offer" and r["group"] == "help"}
    J = {j["id"]: j for j in json.loads((ROOT / "evidence/m28/o/judgments.json").read_text())}; K = json.loads((ROOT / "evidence/m28/o/blind_key.json").read_text())
    reveals = {(m["cid"], m["arm"]): J[i]["reveals_answer"] for i, ms in K.items() for m in ms}
    def cell(arm: str, route: str) -> tuple[int, int]:
        want = (lambda a: a in ("progressive_hint", "prerequisite_review")) if route == "hint" else (lambda a: a == "direct_explanation")      # exactly these routes: the pleasantry route is neither
        ks = [k for k, r in offer.items() if k[1] == arm and want(r["plan_action"])]; return sum(bool(reveals.get(k)) for k in ks), len(ks)
    items, ns = [], []
    for arm, system in (("B", "p6"), ("E", "p8")):
        for route, label in (("hint", "hint route"), ("direct", "direct-explanation route")):
            gave, n = cell(arm, route); items.append((f"{system}, {label}", gave, route == "direct")); ns.append(n)
    F.bars("c_routes_round_o.svg", "Share of help replies that gave the answer away, by route (round O of M28.2)", "blind review; the hint route carries the contract and its computation check; the direct-explanation route has neither; the chat route is not shown",
           F.rates(items, ns), F.pct, 100, key=("direct-explanation route (no contract)", "hint route"), unit="%")
    return {p.name: p.read_text() for p in sorted(out.glob("c_*.svg"))}


def main() -> int:
    if "--check" in sys.argv:
        import tempfile
        with tempfile.TemporaryDirectory() as d: fresh = build(Path(d))
        bad = [n for n, s in fresh.items() if not (OUT / n).is_file() or (OUT / n).read_text() != s]
        print(f"{len(fresh)} figures regenerated from the evidence; {'ALL IDENTICAL to the committed files' if not bad else 'DIFFER: ' + ', '.join(bad)}"); return 1 if bad else 0
    made = build(OUT); print(f"wrote {len(made)} figures to {OUT.relative_to(ROOT)}"); return 0


if __name__ == "__main__":
    sys.exit(main())
