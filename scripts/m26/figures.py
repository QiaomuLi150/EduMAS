"""Every M26-F figure, drawn from evidence/m26f (dependency-free SVG; reuses the M25 drawing helpers). Tables with the same numbers are in the reports."""
import json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT / "scripts/m25"))
import figures as F
E = ROOT / "evidence/m26f"; F.OUT = ROOT / "reports/EDUMAS3_M26F/figures"
J = lambda p: json.loads((E / p).read_text())


def main():
    F.OUT.mkdir(parents=True, exist_ok=True)
    B = J("i/blind_analysis.json")["arms"]; A = J("i/analysis.json"); P = J("p/analysis.json")["arms"]; PB = J("p/blind_analysis.json")["arms"]
    sysn = {"B0": "tutor, no memory", "B1": "tutor + AI profile", "E": "EduMAS"}
    n = lambda s: int(s.split("/")[0])
    F.bars("i_controlled_blind.svg", "Acceptable replies on personalisation cases (blind review)", "Synthetic learners; reviewer was a coding agent; higher is better.",
           F.rates([(sysn[a], n(B[a]["controlled_acceptable"]), a == "E") for a in sysn], 25, ref=sysn["B1"], ref_name="AI profile"), F.pct, 100, key=("EduMAS", "baseline tutors"), unit="%")
    F.bars("i_giveaways.svg", "Replies that gave the answer away (blind review)", "Lower is better. EduMAS did not beat the AI-profile tutor here.",
           F.rates([(sysn[a], B[a]["reveals_answer"], a == "E") for a in sysn], 33), F.pct, 100, key=("EduMAS", "baseline tutors"), unit="%")
    tok = {a: A["cost"][a]["lifecycle_tokens"] for a in sysn}
    F.bars("i_tokens.svg", "Tokens for the same replies, including keeping the learner record", "Provider-reported tokens, not money; lower is better.",
           [(sysn[a], tok[a], a == "E", f"{100 * (tok[a] / tok['B0'] - 1):+.0f}% vs no memory".replace("-", "\u2212") if a == "E" else "") for a in sysn], lambda v: f"{v:,.0f}", key=("EduMAS", "baseline tutors"))
    pn = {"F0": "AI-written profile", "F1": "typed record + controller", "F2": "typed record, model decides"}
    F.bars("p_acceptable.svg", "Design comparison: acceptable replies (pre-set grader)", "No difference established; higher is better.",
           F.rates([(pn[a], P[a]["acceptable"], a == "F1") for a in pn], 32), F.pct, 100, unit="%")
    F.bars("p_tokens.svg", "Design comparison: total tokens", "Upkeep plus replies; most history in this test received no reply.", [(pn[a], P[a]["lifecycle_tokens"], a == "F1") for a in pn], lambda v: f"{v:,.0f}")
    F.bars("p_giveaways.svg", "Design comparison: replies that gave the answer away (blind review)", "Lower is better.",
           F.rates([(pn[a], PB[a]["reveals_answer"], a == "F1") for a in pn], 32, ref=pn["F0"], ref_name="AI-written profile"), F.pct, 100, unit="%")
    for tag, file, label, hi in (("before", "scale.json", "before the fix", False), ("after", "scale_after_fix.json", "after the fix", True)):
        rows = [r for r in J(file)["rows"] if r["series"] == "concepts"]
        F.bars(f"scale_concepts_{tag}.svg", f"Median tutoring turn by curriculum size, {label} (ms)", "Native PostgreSQL, scripted model with zero model time.", [(f"{r['concepts']:,} concepts", r["turn_ms"]["p50"], hi) for r in rows], lambda v: f"{v:,.0f} ms", 7000, key=None)
    print(sorted(p.name for p in F.OUT.glob("*.svg")))


if __name__ == "__main__": main()
