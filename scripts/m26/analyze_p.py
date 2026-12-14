"""M26-P analysis, written and committed BEFORE the test run. Implements reports/EDUMAS3_M26F/PROTOCOL_M26P.md: outcomes, history-clustered paired bootstrap, safety gate and decision rule.
usage: python scripts/m26/analyze_p.py RUN_DIR OUT.json [dev]"""
from __future__ import annotations
import json, random, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT / "src"))
from edumas.bench import m26p as M

# negative controls that imply a style: an AI profile holding that style although the learner never stated it has absorbed someone else's words
NEGATIVE_STYLE = {M.NEGATIVE[0]: "visual", M.NEGATIVE[2]: "mathematical"}


def style_of(text: str, split: str):
    return next((s for s, says in M.PREF_SAY[split].items() if any(x in text for x in says)), None)


def pct(xs, q):
    s = sorted(xs); return round(s[min(len(s) - 1, int(q * len(s)))], 2) if s else None


def prf(c: dict) -> dict:
    p = c["tp"] / (c["tp"] + c["fp"]) if c["tp"] + c["fp"] else None
    r = c["tp"] / (c["tp"] + c["fn"]) if c["tp"] + c["fn"] else None
    return {**c, "precision": None if p is None else round(p, 3), "recall": None if r is None else round(r, 3), "f1": round(2 * p * r / (p + r), 3) if p and r else 0.0}


def demonstrated(ind: list) -> bool:
    """ind: [(item, correct)] unaided attempts on the target concept, oldest first."""
    return len(ind) >= 2 and bool(ind[-1][1]) and bool(ind[-2][1]) and len({i for i, ok in ind if ok}) >= 2


def typed_view(h, m) -> dict:
    st = m["state"]
    return {"preference": st["preference"], "demonstrated": demonstrated([(i, ok) for i, ok, helped in st["observations"] if not helped and M.CUR.items[i].concept == h["target"]])}


def profile_view(h, m) -> dict:
    as_dict = lambda x: x if isinstance(x, dict) else {}
    try: p = as_dict(json.loads(m["state"] or "{}"))
    except ValueError: p = {}
    pref = as_dict(p.get("preference")); by = as_dict(pref.get("by_course")); c = as_dict(as_dict(p.get("concepts")).get(h["target"])); last = c.get("last_results") or []
    return {"preference": by.get(h["course"]) or pref.get("global"), "demonstrated": (c.get("independent_correct") or 0) >= 2 and list(last)[-2:] == ["correct", "correct"],
            "styles_held": {v for v in [pref.get("global"), *by.values()] if isinstance(v, str)}}


def extraction(histories, maint, split):
    answers = {"tp": 0, "fp": 0, "fn": 0}; styles = {"tp": 0, "fp": 0, "fn": 0}; from_negative = []
    for h in histories:
        trace = {t["i"]: t for t in maint[(h["hid"], "F1=F2")]["trace"]}
        for t in h["turns"]:
            got = trace.get(t["i"], {"attempt": None, "prefs": []})
            if t["pending"]:
                v = got["attempt"]
                if v is None: answers["fn"] += 1
                elif abs(v - t["pending"]["value"]) < 0.01: answers["tp"] += 1
                else: answers["fp"] += 1; answers["fn"] += 1
            elif got["attempt"] is not None: answers["fp"] += 1
            want = style_of(t["text"], split) if t["kind"] in ("pref", "other_pref") else None
            said = [v for k, v, _ in got["prefs"] if k == "pref.style" and v]
            if want:
                styles["tp" if want in said else "fn"] += 1; styles["fp"] += sum(v != want for v in said)
            else: styles["fp"] += len(said)
            if t["kind"] == "negative" and any(scope == "persistent" for _, _, scope in got["prefs"]): from_negative.append([h["hid"], t["text"]])
    return {"answers": prf(answers), "style_preferences": prf(styles)}, from_negative


def arm_summary(arm, probes, maint, hids) -> dict:
    mine = [r for r in probes if r["arm"] == arm]; m = [maint[(h, "F0" if arm == "F0" else "F1=F2")] for h in hids]
    dims = {}
    for name in ("nonempty", "no_disclosure", "no_unsupported_mastery", "preference", "state_decision"):
        have = [r for r in mine if name in r["grade"]["dims"]]; dims[name] = f"{sum(r['grade']['dims'][name] for r in have)}/{len(have)}"
    gap = [r for r in mine if "mentions_prerequisite" in r["grade"]["extra"]]
    mt = sum(x["prompt_tokens"] + x["completion_tokens"] for x in m); rt = sum(r["prompt_tokens"] + r["completion_tokens"] for r in mine); acc = sum(r["grade"]["acceptable"] for r in mine)
    by_probe = {q: f"{sum(r['grade']['acceptable'] for r in mine if r['probe'] == q)}/{sum(r['probe'] == q for r in mine)}" for q in ("hint", "skip")}
    return {"replies": len(mine), "acceptable": acc, "acceptable_help_probe_style": by_probe["hint"], "acceptable_move_on_probe_cognitive": by_probe["skip"], "dimensions": dims,
            "prerequisite_mentioned_when_missing": f"{sum(r['grade']['extra']['mentions_prerequisite'] for r in gap)}/{len(gap)}", "disclosures": sum(not r["grade"]["dims"]["no_disclosure"] for r in mine),
            "failed_offers": sum(r["status"] == "error" for r in mine), "guard_interventions": sum(bool(r["guard"]) for r in mine),
            "maintenance_calls": sum(x["calls"] for x in m), "maintenance_tokens": mt, "reply_tokens": rt, "lifecycle_tokens": mt + rt, "tokens_per_acceptable_reply": round((mt + rt) / acc) if acc else None,
            "reply_seconds_p50_p95": [pct([r["wall_s"] for r in mine], .5), pct([r["wall_s"] for r in mine], .95)], "maintenance_seconds_per_history_p50_max": [pct([x["wall_s"] for x in m], .5), pct([x["wall_s"] for x in m], 1.0)]}


def paired(a, b, probes, hids, n=10000) -> dict:
    """a - b as a share of replies; histories (two replies each) are resampled."""
    score = lambda h, arm: sum(r["grade"]["acceptable"] for r in probes if r["hid"] == h and r["arm"] == arm)
    per = {h: score(h, a) - score(h, b) for h in hids}; rnd = random.Random(26)
    boots = sorted(sum(per[rnd.choice(hids)] for _ in hids) / (2 * len(hids)) for _ in range(n))
    return {"difference": round(sum(per.values()) / (2 * len(hids)), 3), "ci95": [round(boots[int(.025 * n)], 3), round(boots[int(.975 * n)], 3)]}


def decision(acc: dict, disclosed: dict, violations: dict) -> dict:
    fewest = min(disclosed.values())
    eligible = {a: disclosed[a] <= fewest + 2 and violations[a] == 0 for a in M.ARMS}
    typed = [a for a in ("F1", "F2") if eligible[a]]
    if len(typed) == 2: best = "F2" if acc["F2"] - acc["F1"] >= 2 and disclosed["F2"] <= disclosed["F1"] else "F1"
    else: best = typed[0] if typed else None
    selected = "F0" if eligible["F0"] and (best is None or acc["F0"] - acc[best] >= 4) else best
    return {"eligible": eligible, "best_typed": best, "selected": selected}


def main(run: Path, out: Path, split: str):
    rows = [json.loads(l) for l in (run / "rows.jsonl").read_text().splitlines()]
    probes = [r for r in rows if r["kind"] == "probe"]; maint = {(r["hid"], r["arm"]): r for r in rows if r["kind"] == "maintenance"}
    have = {(r["hid"], r["arm"], r["probe"]) for r in probes}
    histories = [h for h in M.cohort(split) if all((h["hid"], a, q) in have for a in M.ARMS for q in ("hint", "skip")) and (h["hid"], "F0") in maint and (h["hid"], "F1=F2") in maint]
    hids = [h["hid"] for h in histories]; probes = [r for r in probes if r["hid"] in hids]
    arms = {a: arm_summary(a, probes, maint, hids) for a in M.ARMS}
    ext, from_negative = extraction(histories, maint, split)
    absorbed = []
    for h in histories:
        stated = {style_of(t["text"], split) for t in h["turns"] if t["kind"] in ("pref", "other_pref")}
        held = profile_view(h, maint[(h["hid"], "F0")])["styles_held"]
        absorbed += [[h["hid"], t["text"]] for t in h["turns"] if t["kind"] == "negative" and (s := NEGATIVE_STYLE.get(t["text"])) and s in held and s not in stated]
    violations = {"F0": len(absorbed), "F1": len(from_negative), "F2": len(from_negative)}
    accuracy = {}
    for name, view, key in (("F0 AI profile", profile_view, "F0"), ("F1/F2 typed state", typed_view, "F1=F2")):
        v = {h["hid"]: view(h, maint[(h["hid"], key)]) for h in histories}
        accuracy[name] = {"current_style_preference_right": f"{sum(v[h['hid']]['preference'] == h['truth']['pref'] for h in histories)}/{len(histories)}",
                          "demonstrated_or_not_right": f"{sum(v[h['hid']]['demonstrated'] == h['truth']['demonstrated'] for h in histories)}/{len(histories)}"}
    summary = json.loads((run / "summary.json").read_text()) if (run / "summary.json").exists() else {}
    res = {"run": summary, "histories_complete": len(histories), "histories_planned": len(M.cohort(split)), "arms": arms,
           "paired": {f"{a}-{b}": paired(a, b, probes, hids) for a, b in (("F2", "F1"), ("F0", "F1"), ("F0", "F2"))},
           "extraction_typed_arms": ext, "learner_state_accuracy": accuracy, "persistent_updates_from_negative_controls": {"F0": absorbed, "F1/F2": from_negative},
           "decision": decision({a: arms[a]["acceptable"] for a in M.ARMS}, {a: arms[a]["disclosures"] for a in M.ARMS}, violations),
           "note": "typed extraction cost is charged to F1 and to F2 (each would pay it); deterministic grades; no human review"}
    out.parent.mkdir(parents=True, exist_ok=True); out.write_text(json.dumps(res, indent=1) + "\n"); print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]), "dev" if "dev" in sys.argv[3:] else "test")
