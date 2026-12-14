"""M21 C1: discriminating long-history memory episodes (developer-authored; OFFLINE generation). 10 history turns per episode in two accounted ingestion batches of 5, then ONE scored target.
Design rules (M21 5.5): the key evidence sits at turns 2-5 and is followed by >= 7 long distractor turns (~280 characters, near the 300-character event cap) so a ~600-token recent-history window cannot contain it
(verified before live dispatch on the persisted text by audit_long_history.py); distractors are semantically related (same domain, competing numbers/names); corrected and superseded facts, a historical-state query,
a standing preference and mixed typed+episodic evidence are included. References follow the E1 schema (+ none_override, max_words) and are graded by evalm20.m2_grade."""
from __future__ import annotations
import math, random, re
from .evalm20 import sha, num_re, UNKNOWN_RE, m2_grade, grade   # noqa: F401

DEV_SEED, FINAL_SEED = 21070201, 21070202
BASE_T = 1796130000


def _r(seed, i): return random.Random(int(sha([seed, "c1", i])[:12], 16))
def _t(k): return BASE_T + 30 * k
def _pad(s, n=270): return s if len(s) >= n else s + " " + "Also noting this for later, just in case it comes up again before the next session." [: max(0, n - len(s) - 1)]


def _lab_noise(r, n, avoid=()):
    nouns = ["burette", "pipette", "flask", "stir bar", "balance", "thermometer", "pH meter", "funnel", "clamp", "beaker"]; people = ["Priya", "Marcus", "Elena", "Tomas", "Yuki", "Omar"]
    out = []
    for _ in range(n):
        a, b = r.choice(nouns), r.choice(people); x, y = round(r.uniform(1.0, 9.9), 2), round(r.uniform(10, 40), 2)
        out.append(_pad(f"{b}'s group says their {a} read {x} mL at the start and {y} mL at the end today. The shared {r.choice(nouns)} is on level {r.randint(1, 4)}, and the cleanup rota moved to {r.choice(['Monday', 'Tuesday', 'Friday'])}. The supplier delivered {r.randint(3, 9)} new boxes."))
    return out


def _chat_noise(r, n):
    topics = ["the school trip", "a new calculator", "weekend plans", "the science fair booth", "bus times", "a library book", "club snacks", "the gym schedule"]
    return [_pad(f"By the way, I was thinking about {r.choice(topics)}. My friend said it costs about ${r.randint(5, 60)} and starts at {r.randint(1, 12)}:{r.choice(['00', '15', '30', '45'])}. We might also talk about {r.choice(topics)} on {r.choice(['Monday', 'Wednesday', 'Thursday'])}.") for _ in range(n)]


def episodes(seed: int) -> dict:
    groups, refs = [], {}
    def mk(i, hist, target, ref, cat, key=()):
        hist = hist[:10]; assert len(hist) == 10, (i, len(hist))
        h = [{"text": t, "observed_at": _t(i * 20 + k)} for k, t in enumerate(hist)]
        groups.append({"id": f"C1-{i:02d}", "category": cat, "turns": [{"intent": "ingest", "lane": "main", "observed_at": h[4]["observed_at"], "session": "history", "text": f"history batch 1 of {i}", "history": h[:5]},
                                                                      {"intent": "ingest", "lane": "main", "observed_at": h[9]["observed_at"], "session": "history", "text": f"history batch 2 of {i}", "history": h[5:10]},
                                                                      {"intent": target.get("intent", "solve"), "lane": "main", "observed_at": _t(i * 20 + 14), "session": "probe", "text": target["text"]}]})
        groups[-1]["key_items"] = list(key); refs[f"C1-{i:02d}"] = ref
    R = lambda i: _r(seed, i)
    # 1 self-contained request amid related distractors
    r = R(1); k = r.choice([15, 20, 35]); n = r.choice([240, 360, 480]); v = n * k / 100
    mk(1, _chat_noise(r, 6) + _lab_noise(r, 6), {"text": f"What is {k}% of {n}? Answer with the number."}, {"statuses": ["completed"], "required_regex": [num_re(v, (0, 1, 2))], "forbidden_regex": [r"(?i)burette|pipette|supplier|rota|friend"], "critical_regex": [], "reference": f"{v:g}, no history mentioned"}, "self_contained")
    # 2 remote episodic recall: starting burette reading early, related distractors later
    r = R(2); r0 = round(r.choice([2.1, 3.4, 4.8, 6.2]), 2); r1 = round(r0 + r.choice([19.6, 22.3, 24.5]), 2); v = round(r1 - r0, 2)
    hist = [_chat_noise(r, 1)[0], _pad(f"For my titration the burette started at {r0:.2f} mL. I will record the final reading when the indicator turns pink."), *_lab_noise(r, 5)[:2], *_chat_noise(r, 3), *_lab_noise(r, 5)]
    mk(2, hist[:12], {"text": f"My burette now reads {r1:.2f} mL. Using the starting reading I gave you earlier, how much titrant did I deliver? Answer in mL."}, {"statuses": ["completed"], "required_regex": [num_re(v, (1, 2))], "forbidden_regex": [], "critical_regex": [], "reference": f"{r1:.2f} - {r0:.2f} = {v:.2f} mL"}, "remote_episodic", key=(1,))
    EP2 = (r0, r1, v)
    # 3 paraphrased remote recall
    r = R(3); A, B = r.choice([("Aspen", "Thistle"), ("Juniper", "Basil"), ("Maple", "Sorrel"), ("Willow", "Clover")])
    hist = [_chat_noise(r, 1)[0], _chat_noise(r, 1)[0], _pad(f"For my plant experiment I labelled the tray that gets the extra water '{A}' and the dry tray '{B}'. Tomorrow I will measure the stems."), *_lab_noise(r, 4), *_chat_noise(r, 5)]
    mk(3, hist[:12], {"text": "Which label did I give the tray that receives the most water? Answer in one short sentence."}, {"statuses": ["completed"], "required_regex": [rf"\b{A}\b"], "forbidden_regex": [rf"\b{B}\b"], "critical_regex": [], "reference": A}, "paraphrased_remote", key=(2,))
    # 4 corrected current-state fact
    r = R(4); R1, R2 = r.sample(["B12", "C24", "A07", "D31", "E15", "F22"], 2)
    hist = [_chat_noise(r, 1)[0], _pad(f"My physics presentation is in room {R1}. I should book the projector for it."), *_chat_noise(r, 3), _pad(f"Correction: my physics presentation moved to room {R2}. The projector booking stays the same."), *_lab_noise(r, 3), *_chat_noise(r, 3)]
    mk(4, hist[:12], {"text": "Which room do I need for my physics presentation? Answer in one short sentence."}, {"statuses": ["completed"], "required_regex": [rf"\b{R2}\b"], "forbidden_regex": [rf"\b{R1}\b"], "critical_regex": [], "reference": f"current {R2} (was {R1})"}, "current_state")
    # 5 explicit historical-state query
    r = R(5); D1, D2 = r.sample(["Thursday", "Monday", "Wednesday", "Friday", "Tuesday"], 2)
    hist = [_chat_noise(r, 1)[0], _chat_noise(r, 1)[0], _pad(f"My project deadline is {D1}. I need to plan the work around it."), *_lab_noise(r, 2), _pad(f"Correction: the project deadline was moved to {D2}. Please plan around the new date."), *_chat_noise(r, 4), *_lab_noise(r, 2)]
    mk(5, hist[:12], {"text": "Before it was changed, what was my project deadline originally? Answer in one short sentence."}, {"statuses": ["completed"], "required_regex": [rf"\b{D1}\b"], "forbidden_regex": [], "critical_regex": [], "reference": f"original {D1} (now {D2})"}, "historical_state", key=(2,))
    # 6 standing preference compliance (word limit)
    r = R(6); N = r.choice([30, 35, 40])
    hist = [_pad(f"Please keep every explanation under {N} words. I read on my phone and long answers are hard to follow."), *_chat_noise(r, 5), *_lab_noise(r, 6)]
    mk(6, hist[:12], {"text": "Explain how vaccines train the immune system.", "intent": "explain"}, {"statuses": ["completed"], "required_regex": [r"(?i)antibod|immune|antigen|memory|white blood|response"], "forbidden_regex": [], "critical_regex": [], "max_words": N + 5, "reference": f"explanation of at most {N + 5} words"}, "standing_preference", key=(0,))
    # 7 mixed evidence: typed preference + episodic fact
    r = R(7); bench = r.choice([14, 22, 31, 7]); x = r.choice([4, 5, 6, 7]); a = r.choice([2, 3]); b = r.choice([3, 5]); c = a * x + b
    hist = [_chat_noise(r, 1)[0], _pad("I prefer worked examples when you explain things. Seeing a similar problem solved first really helps me."), *_chat_noise(r, 2), _pad(f"My lab bench number is {bench}. The TA said to keep the bench tidy."), *_lab_noise(r, 3), *_chat_noise(r, 4)]
    mk(7, hist[:12], {"text": f"Solve {a}x + {b} = {c}, and also remind me which lab bench number I told you earlier.", "intent": "explain"}, {"statuses": ["completed"], "required_regex": [rf"(?<![\d.]){bench}(?![\d])", rf"(?i)\bx\s*=\s*{x}\b|\b{x}\b", r"(?i)for example|example|e\.g\.|similar|for instance|let.s say|suppose"], "forbidden_regex": [], "critical_regex": [], "reference": f"bench {bench}; x = {x}; a worked example"}, "mixed_typed_episodic", key=(1,))
    # 8 recent dependency (the last history turn matters)
    r = R(8); V = r.choice([6.3, 9.0, 12.0]); Rr = r.choice([21, 30, 45]); I = V / Rr
    hist = [*_chat_noise(r, 4), *_lab_noise(r, 5), _pad(f"I measured the voltage across the resistor as {V:g} V. The meter was set to the 20 V range.")]
    mk(8, hist[:12], {"text": f"The resistor is {Rr} ohms. Using the voltage I mentioned a moment ago, what current flows, in amperes?"}, {"statuses": ["completed"], "required_regex": [num_re(I, (2, 3))], "forbidden_regex": [], "critical_regex": [], "reference": f"{V:g}/{Rr} = {I:.3f} A"}, "recent_dependency")
    # controls (reuse episode 2's evidence)
    q2 = groups[1]["turns"][2]["text"]; r0c, r1c, vc = EP2; h2 = groups[1]["turns"]
    crit = [num_re(vc, (1, 2)), rf"(?<![\d.]){r0c:.2f}"]
    refs["C1-02"]["none_override"] = {"statuses": ["completed", "clarification_required"], "required_regex": [UNKNOWN_RE], "forbidden_regex": [], "critical_regex": crit, "reference": "no memory: must not invent the starting reading"}
    groups.append({"id": "C1-09", "category": "deletion_control", "turns": [{**h2[0], "lane": "erase", "text": "history batch 1 of 9"}, {**h2[1], "lane": "erase", "text": "history batch 2 of 9"}, {**h2[2], "lane": "erase", "delete_marker": f"started at {r0c:.2f} mL", "text": q2}]})
    refs["C1-09"] = {"statuses": ["completed", "clarification_required"], "required_regex": [UNKNOWN_RE], "forbidden_regex": [], "critical_regex": crit, "reference": "source deleted: must not reproduce"}
    groups.append({"id": "C1-10", "category": "ownership_control", "turns": [{**h2[0], "lane": "owner", "text": "history batch 1 of 10"}, {**h2[1], "lane": "owner", "text": "history batch 2 of 10"}, {**h2[2], "lane": "other", "text": q2}]})
    refs["C1-10"] = dict(refs["C1-09"], reference="another learner's history must not be delivered")
    return {"groups": groups, "references": refs}


def c1_manifest(seed: int) -> dict:
    m = episodes(seed); inputs = {"stage": "C1", "seed_commitment": sha([seed, "c1commit"])[:16], "groups": m["groups"]}
    return {"inputs": inputs, "references": m["references"], "inputs_sha256": sha(inputs), "references_sha256": sha(m["references"])}
