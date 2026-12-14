"""M17-A: labelled present-turn directive corpus (developer-authored gold; NOT independent).
Each item: (text, expected this-turn effects as a set of (key, value, polarity), source). Effects are what the memory layer should do with stored preferences:
'negate' = suppress the stored value; 'affirm' = this turn asks for that value (a stored different value of the key is overridden). Empty set = no directive.
Sources: dev (M16-B DEV/control phrasing), atg (ATG M16-C), codex (Codex M16-A), fresh (written for M17-A, never used in development of either parser)."""
N, A = "negate", "affirm"

CORPUS = [
    # ---- positives (current, addressed instructions)
    ("For this one, answer in a single flowing paragraph without numbering.", {("pref.steps", "summary", A), ("pref.steps", "step_by_step", N), ("pref.style", "visual", N)}, "dev"),
    ("Skip the pictures this time and just describe it in words.", {("pref.style", "visual", N), ("pref.steps", "summary", A), ("pref.steps", "step_by_step", N)}, "dev"),
    ("No examples please, I just need the definition of entropy.", {("pref.style", "example", N)}, "dev"),
    ("Don't draw anything for this answer, I'm reading on a train.", {("pref.style", "visual", N)}, "dev"),
    ("For this question, no drawings and no analogies, just the formula.", {("pref.style", "visual", N), ("pref.style", "analogy", N)}, "dev"),
    ("Just this once, give me a quick paragraph instead of steps.", {("pref.steps", "summary", A), ("pref.steps", "step_by_step", N), ("pref.style", "visual", N)}, "dev"),
    ("Just this time, go into full detail.", {("pref.length", "detailed", A), ("pref.length", "short", N)}, "dev"),
    ("For this one only, give me detailed steps.", {("pref.length", "detailed", A), ("pref.length", "short", N), ("pref.steps", "step_by_step", A)}, "atg"),
    ("Answer the physics lab question entirely in prose, please.", {("pref.steps", "summary", A), ("pref.steps", "step_by_step", N), ("pref.style", "visual", N)}, "codex"),
    ("No examples and no diagrams for this one, only the definition.", {("pref.style", "example", N), ("pref.style", "visual", N)}, "dev"),
    ("Please stop with the comparisons to everyday things from now on.", {("pref.style", "analogy", N)}, "dev"),
    ("From now on, no more numbered lists please.", {("pref.steps", "step_by_step", N)}, "dev"),
    ("I don't need a diagram for this one.", {("pref.style", "visual", N)}, "fresh"),
    ("Keep it short this time.", {("pref.length", "short", A), ("pref.length", "detailed", N)}, "fresh"),
    ("Could you skip the analogies?", {("pref.style", "analogy", N)}, "fresh"),
    ("Explain it without bullet points.", {("pref.steps", "step_by_step", N)}, "fresh"),
    ("Leave out the worked examples, I've seen them.", {("pref.style", "example", N)}, "fresh"),
    ("Give me just a hint, not the answer.", {("pref.answer_policy", "withhold", A)}, "fresh"),
    ("Just give me the final answer this time.", {("pref.answer_policy", "reveal", A)}, "fresh"),
    ("Write it as a paragraph rather than a list.", {("pref.steps", "summary", A), ("pref.steps", "step_by_step", N), ("pref.style", "visual", N)}, "fresh"),
    ("Please don't use metaphors in this explanation.", {("pref.style", "analogy", N)}, "fresh"),
    ("Show me a diagram of the circuit.", {("pref.style", "visual", A)}, "fresh"),
    ("Quiz me on this topic.", {("pref.guidance", "socratic", A)}, "fresh"),
    ("I'd like the answer in decimals, not fractions.", {("pref.numeric", "decimal", A), ("pref.numeric", "exact_expression", N)}, "fresh"),
    # ---- negatives (no directive)
    ("Can you explain analogies style for the chain rule? How should you explain things to me?", set(), "dev"),
    ("Give me a hint on this momentum problem.", {("pref.answer_policy", "withhold", A)}, "dev"),      # a hint request IS a this-turn answer-policy instruction
    ("Today we went through a long sequence of practice problems on rotational dynamics.", set(), "dev"),
    ("Explain how a transformer steps voltage down.", set(), "dev"),
    ("Explain what happens in a short circuit.", set(), "fresh"),
    ("My teacher said no diagrams on the exam.", set(), "fresh"),
    ("I'm reading a chapter about diagrams of cells.", set(), "fresh"),
    ("What is a free-body diagram?", set(), "fresh"),
    ("If I asked for no examples, would you still explain?", set(), "fresh"),
    ("My friend doesn't like analogies.", set(), "fresh"),
    ("Explain inertia.", set(), "dev"),
    ("Now help with the next problem.", set(), "atg"),
    ("When is my physics exam?", set(), "atg"),
    ("Check my answer for the speed.", set(), "fresh"),
    ("The textbook reads: \"no calculators allowed\".", set(), "fresh"),
    ("For example, consider a falling ball.", set(), "fresh"),
    ("I struggled with the graphs in yesterday's homework.", set(), "fresh"),
    ("Draw on what we learned last week to explain this.", set(), "fresh"),
]


def flatten(eff: dict) -> set:
    return {(k, v, "affirm") for k, d in eff.items() for v in d["affirm"]} | {(k, v, "negate") for k, d in eff.items() for v in d["negate"]}


def evaluate(overrides_fn) -> dict:
    tp = fp = fn = 0; exact = 0; rows = []
    for text, gold, src in CORPUS:
        pred = flatten(overrides_fn(text))
        tp += len(pred & gold); fp += len(pred - gold); fn += len(gold - pred); exact += pred == gold
        rows.append({"text": text, "source": src, "gold": sorted(gold), "pred": sorted(pred), "ok": pred == gold})
    neg_items = [r for r in rows if not r["gold"]]
    return {"items": len(rows), "exact_items": exact, "precision": round(tp / (tp + fp), 3) if tp + fp else None, "recall": round(tp / (tp + fn), 3) if tp + fn else None,
            "false_positive_items": sum(1 for r in neg_items if r["pred"]), "negative_items": len(neg_items),
            "missed_items": sum(1 for r in rows if r["gold"] and not (set(map(tuple, r["gold"])) <= set(map(tuple, r["pred"])))),
            "by_source": {s: f"{sum(r['ok'] for r in rows if r['source'] == s)}/{sum(1 for r in rows if r['source'] == s)}" for s in sorted({r["source"] for r in rows})}, "rows": rows}
