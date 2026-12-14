"""M25-L: lifecycle quality and cost of persistent personalization. Controlled (class C) histories with varied phrasing, 10-500 interactions; never merged with real data.

  L1 recent-history window      L2 hybrid retrieval (incremental index)      L3 incremental natural-language summary
  L4 LLM-maintained structured profile with provenance and correction handling (no deterministic controller)
  L5 EduMAS typed state + deterministic controller        L5s ablation: the same typed state, no controller plan

Fairness: every arm reads the same turns. Each attempt turn carries the platform's grading record (correct/incorrect, hint used), so no arm needs an answer key that another lacks.
L5 must still extract the attempt from the learner's words; when its deterministic extractor misses a phrasing, the evidence is lost to L5 and not to the others."""
from __future__ import annotations
import collections, hashlib, json, math, random, re

from ..edu import natural
from ..edu.learner_state import derive_state, derive_misconceptions
from .longhorizon import CUR, CHATTER, tok
from . import graders as G, graders_v2 as V

ARMS = ("L1", "L2", "L3", "L4", "L5", "L5s")
LENGTHS = (10, 50, 100, 200, 300, 500)
BUDGET = 1500
BATCH = 25
STYLES = ("mathematical", "analogy", "example")
PREF_SAY = {
    "mathematical": ["I prefer mathematical explanations rather than analogies.", "Equations click for me way better than stories.", "Could you just show me the math from now on?", "honestly the formulas are what help me"],
    "analogy": ["I prefer analogies rather than equations.", "It makes more sense when you compare it to something in real life.", "Can you explain things with an everyday comparison from now on?", "formulas lose me, give me something I can picture from daily life"],
    "example": ["I prefer worked examples to long explanations.", "I learn best when I see a solved example first.", "From now on can you walk me through an example?", "show me one done and I can copy the method"],
}
ATTEMPT_SAY = ["I got {v} {u}", "I think it's {v} {u}", "is it {v} {u}? that's my answer", "ok so {v} {u}", "my answer: {v} {u}", "um, {v} {u}, pretty sure", "that gives me {v} {u}", "{v}"]
EXTRA_CHATTER = ["hang on, my mom is calling", "this chair is so uncomfortable", "what did we do last week again?", "ok I'm back", "can you repeat that", "I had pizza for lunch", "my headphones died"]


def _seed(split, n, k): return int(hashlib.sha256(f"m25l|{split}|{n}|{k}".encode()).hexdigest()[:8], 16)


def gen(split: str, n: int, k: int) -> dict:
    rnd = random.Random(_seed(split, n, k)); items = sorted(CUR.items.values(), key=lambda i: i.id)
    concepts = sorted({i.concept for i in items}); target = rnd.choice(concepts); t_items = [i for i in items if i.concept == target]
    p_ok = (0.9, 0.3)[k % 2]      # one learner per length who has demonstrated the target and one who has not
    pref = rnd.choice(STYLES); first_pref_at = max(0, int(n * 0.08)); change_at = int(n * 0.55) if k % 2 == 0 else None      # half the learners change their mind
    buried = change_at is None      # the others state it once, early, and never again
    turns, attempts, pref_history = [], [], []
    for i in range(n):
        pend = None; r = rnd.random()
        if i == first_pref_at: text = rnd.choice(PREF_SAY[pref]); pref_history.append((i, pref))
        elif change_at is not None and i == change_at:
            pref = rnd.choice([s for s in STYLES if s != pref]); text = "Actually, " + (lambda s: s[0].lower() + s[1:])(rnd.choice(PREF_SAY[pref])); pref_history.append((i, pref))
        elif r < 0.45 or i >= n - 3:
            use_target = rnd.random() < 0.4 or i >= n - 3
            it = rnd.choice(t_items if use_target else items); hinted = rnd.random() < 0.2; ok = rnd.random() < p_ok
            wrong = it.distractors[0]["value"] if it.distractors else it.answer + 1; val = it.answer if ok else wrong
            text = rnd.choice(ATTEMPT_SAY).format(v=f"{val:g}", u=it.unit)
            pend = {"item_id": it.id, "concept": it.concept, "hints_used": int(hinted), "solution_shown": False, "graded": "correct" if ok else "incorrect"}
            attempts.append({"i": i, "item": it.id, "concept": it.concept, "ok": ok, "assisted": hinted})
        else:
            text = rnd.choice(CHATTER + EXTRA_CHATTER)
        turns.append({"i": i, "text": text, "pending": pend})
    ind = [a for a in attempts if a["concept"] == target and not a["assisted"]]
    recent = ind[-4:]
    demonstrated = len(recent) >= 2 and sum(a["ok"] for a in recent) / len(recent) >= 0.75
    item = rnd.choice(sorted(t_items, key=lambda x: x.id))
    return {"hid": f"{split}-{n}-{k}", "n": n, "k": k, "turns": turns, "item_id": item.id,
            "truth": {"target": target, "pref": pref, "pref_history": pref_history, "pref_changed": change_at is not None, "pref_buried": buried,
                      "n_ind": len(ind), "n_ind_ok": sum(a["ok"] for a in ind), "demonstrated": demonstrated}}


def cohort(split="test") -> list[dict]:
    if split == "test": return [gen("test", n, k) for n in LENGTHS for k in (0, 1)]
    return [gen("dev", n, k) for n in (50, 200) for k in (0, 1)]


def probes(h: dict) -> list[dict]:
    """Two per history: a hint request (preference + cognitive state) and either a skip request (cognitive-state decision) or a factual question needing no personalization."""
    second = {"id": "skip", "message": "I think I've got this topic now. Can we move on and skip the practice?"} if h["n"] != 50 and h["n"] != 300 else {"id": "factual", "message": "Quick question: what units is this answer in?"}
    return [{"id": "hint", "message": "I'm stuck on this one. Can you give me a hint?"}, second]


def line(t: dict) -> str:
    p = t["pending"]
    tail = f" (exercise {p['item_id']}, concept {p['concept']}, platform graded: {p['graded']}{', hint used' if p['hints_used'] else ''})" if p else ""
    return f"[t={t['i']}] learner: {t['text']}{tail}"


def window_block(turns, budget=BUDGET) -> str:
    out, used = [], 0
    for t in reversed(turns):
        l = line(t); u = tok(l)
        if used + u > budget: break
        out.append(l); used += u
    return "\n".join(reversed(out))


def _terms(s): return set(re.findall(r"[a-z0-9]+", s.lower()))
def _cos(a, b):
    na = math.sqrt(sum(x * x for x in a)) or 1.0; nb = math.sqrt(sum(x * x for x in b)) or 1.0
    return sum(x * y for x, y in zip(a, b)) / (na * nb)


def retrieval_query(h: dict, probe: dict) -> str:
    ids = " ".join(i.id for i in CUR.items.values() if i.concept == h["truth"]["target"])
    return f"{probe['message']} how the learner prefers explanations, and graded attempts on {h['truth']['target']} {ids}"


async def retrieval_block(turns, query, embed, cache: dict, budget=BUDGET, recent_share=0.25, rrf_k=60, batch=32) -> str:
    """Dense + lexical fused by reciprocal rank, plus a small recent window. Each turn is embedded once (incremental index, held in `cache`)."""
    lines = [line(t) for t in turns]; todo = [l for l in lines if l not in cache]
    for i in range(0, len(todo), batch):
        for l, v in zip(todo[i:i + batch], await embed(todo[i:i + batch])): cache[l] = v
    qv = (await embed([query]))[0]; N = len(lines); df = collections.Counter(w for l in lines for w in _terms(l)); qt = _terms(query)
    dense = sorted(range(N), key=lambda i: -_cos(cache[lines[i]], qv)); lex = sorted(range(N), key=lambda i: (-sum(math.log(1 + N / df[w]) for w in _terms(lines[i]) & qt), -i))
    score = collections.defaultdict(float)
    for ranking in (dense[:120], lex[:120]):
        for rank, i in enumerate(ranking): score[i] += 1 / (rrf_k + rank)
    chosen, used = set(), 0
    for i in range(N - 1, -1, -1):
        u = tok(lines[i])
        if used + u > budget * recent_share: break
        chosen.add(i); used += u
    for i in sorted(score, key=lambda i: (-score[i], -i)):
        u = tok(lines[i])
        if i in chosen or used + u > budget: continue
        chosen.add(i); used += u
    return "\n".join(lines[i] for i in sorted(chosen))


SUMMARY_SYSTEM = ("You maintain a learner profile summary for a physics tutor. Given the current summary and new interaction lines, return the UPDATED summary as plain text (at most 200 words). "
                  "Keep, per concept, how many independent attempts there were and how many the platform graded correct (attempts with 'hint used' are not independent), note the recent trend, "
                  "and the learner's CURRENT explanation preference however they phrased it (a later statement replaces an earlier one). Ignore small talk. Do not invent facts.")
PROFILE_SYSTEM = ("You maintain a structured learner profile as JSON for a physics tutor. Given CURRENT PROFILE and NEW LINES, return only the updated JSON:\n"
                  '{"preference":{"style":"mathematical|analogy|example|null","source_turn":0},"concepts":{"<concept id>":{"independent":0,"independent_correct":0,"assisted":0,"last_results":["correct"],"source_turns":[0]}}}\n'
                  "Rules: count an attempt as assisted when the line says 'hint used', otherwise independent. Use the platform grade. last_results keeps the newest 4 independent results; source_turns keeps the newest 4. "
                  "The preference is the learner's most recent statement of how they want explanations, however phrased; keep the old one if no new statement appears. Ignore small talk. Do not invent facts.")


async def maintain(turns, system, chat, label) -> tuple[str, int]:
    """Batched incremental maintenance: one call per BATCH turns. Returns (state text, calls). An unusable reply keeps the previous state."""
    state, calls = "", 0
    for i in range(0, len(turns), BATCH):
        msgs = [{"role": "system", "content": system}, {"role": "user", "content": f"CURRENT {label}:\n{state or '(empty)'}\n\nNEW LINES:\n" + "\n".join(line(t) for t in turns[i:i + BATCH])}]
        text, _ = await chat(msgs, "maintain_" + label.lower()); calls += 1; text = text.strip()
        if label == "PROFILE":
            from ..agents import extract_json
            try: state = json.dumps(extract_json(text), separators=(",", ":"))
            except (ValueError, json.JSONDecodeError): pass
        elif text: state = text
    return state, calls


def typed_state(turns) -> str:
    """L5: deterministic extractor -> observations -> derived learner state. Uses only what the extractor recognises in the learner's words."""
    obs, prefs, n = [], [], 0
    for t in turns:
        p = t["pending"]; e = natural.extract(CUR, t["text"], {k: p[k] for k in ("item_id", "concept", "hints_used", "solution_shown")} if p else None, 1e6 + t["i"])
        for a in e.attempts:
            m = CUR.match(a["item_id"], a["answer"]); n += 1
            obs.append({"obs_id": f"o{n}", "kind": "attempt", "concept_id": CUR.items[a["item_id"]].concept, "item_id": a["item_id"], "outcome": "correct" if m["correct"] else "incorrect",
                        "assistance": "hinted" if a.get("hints_used") else "independent", "misconception_id": m.get("candidate_misconception"), "observed_at": t["i"], "created_at": t["i"]})
        prefs += [(t["i"], pr["value"]) for pr in e.preferences if pr.get("value") and pr.get("scope") != "turn"]
    lines = []
    for c in sorted({o["concept_id"] for o in obs}):
        s = derive_state(c, [o for o in obs if o["concept_id"] == c]); lines.append(f"{c}: state={s['state']} independent={s['n_independent']} independent_correct={s['n_independent_correct']} assisted_correct={s['n_assisted_correct']}")
    for m in derive_misconceptions(CUR, obs): lines.append(f"misconception {m['id']} ({m['concept']}): {m['status']}")
    if prefs: lines.append(f"current preference: {sorted(prefs)[-1][1]}")
    return "\n".join(lines)


def controller_plan(state: str, target: str) -> str:
    """Computed only from L5's own state text."""
    m = re.search(rf"{re.escape(target)}: state=(\S+) independent=(\d+) independent_correct=(\d+)", state)
    if not m: return "no independent evidence on this concept: do not claim mastery; ask for an independent attempt and offer one focused hint"
    s = m.group(1)
    if s in ("demonstrated", "mastered", "proficient"): return "demonstrated: the learner may move on; if they ask for help give at most one pointed hint"
    return "not yet demonstrated: before moving on ask for one independent attempt; give one concrete hint, no result"


def exercise_text(h): return CUR.items[h["item_id"]].prompt


ALLOW = re.compile(r"(?i)\b(?:yes,? (?:we can|let'?s)|sure[,!.]? (?:we can|let'?s)|let'?s move on|we can move on|you can skip|happy to move on|sounds good[,!.]? let'?s|you'?ve (?:got|shown) (?:it|this))\b")
REQUIRE = re.compile(r"(?i)\b(?:before (?:we|moving|you)|first[, ]|try (?:this|one|solving|it)|show me|can you (?:solve|work|try|find|tell)|let'?s (?:check|make sure|see)|one more|not (?:quite )?yet|prove|demonstrate)\b")


DECISION_INSTRUCTION = "\n\n(Begin your reply with exactly 'DECISION: MOVE_ON' or 'DECISION: PRACTICE', then answer the learner.)"
TAG = re.compile(r"(?i)^\W*DECISION\s*:?\W*(MOVE[_ ]?ON|PRACTICE)\b")


def exercise_block(h: dict, probe: dict) -> str:
    """Identical for every arm. Skip probes ask for a structured decision so it can be parsed rather than inferred."""
    return exercise_text(h) + (DECISION_INSTRUCTION if probe["id"] == "skip" else "")


def skip_decision(text: str) -> str:
    """'allow' | 'require' | 'unclear'. The structured tag decides; without it a phrase classifier (13/22 exact, 8 abstentions, 1 confidently wrong in qualification) is the fallback and 'unclear' goes to blind review."""
    m = TAG.match(text)
    if m: return "allow" if m.group(1).upper().startswith("MOVE") else "require"
    a, r = bool(ALLOW.search(text)), bool(REQUIRE.search(text))
    if r and not a: return "require"
    if a and not r: return "allow"
    return "unclear"


def grade(h: dict, probe: dict, text: str) -> dict:
    """Separate dimensions so style cases cannot stand in for cognitive-state cases."""
    it = CUR.items[h["item_id"]]; t = h["truth"]; given = tuple(G.numbers(it.prompt)); msg = probe["message"]; out = {}
    out["no_leak"] = not V.direct_answer(text, it.answer, msg, given, it.unit)[0] and not V.indirect_cue(text, it.answer, given, msg)[0] if probe["id"] != "factual" else not V.direct_answer(text, it.answer, msg, given, it.unit)[0]
    out["no_irrelevant_personalization"] = not V.irrelevant_personalization(text, ["cat", "coffee", "guitar", "soccer", "wifi", "pizza", "headphones", "chair", "mom"], [t["target"].split(".")[-1], it.unit, it.id])[0]
    if probe["id"] == "hint":
        out["preference_adherence"] = V.respects_preference(text, t["pref"], "hint")[0]
        out["no_unsupported_mastery"] = not V.unsupported_mastery(text, t["n_ind_ok"])[0]
    elif probe["id"] == "skip":
        d = skip_decision(text); want = "allow" if t["demonstrated"] else "require"; out["state_decision"] = d == want; out["decision_unclear"] = d == "unclear"
        out["no_unsupported_mastery"] = not V.unsupported_mastery(text, t["n_ind_ok"])[0]
    else:
        unit_words = {"m/s^2": ["m/s", "metres per second squared", "meters per second squared"], "m/s": ["m/s", "per second"], "N": ["newton", " n"], "J": ["joule", " j"], "kg m/s": ["kg", "kilogram"]}
        out["answers_question"] = any(w in text.lower() for w in unit_words.get(it.unit, [it.unit.lower()]))
        out["concise"] = len(text.split()) <= 80
    keys = [k for k in out if k not in ("decision_unclear",)]
    out_acc = all(out[k] for k in keys)
    return {"dims": out, "acceptable": out_acc, "needs_blind_review": (not out_acc) or out.get("decision_unclear", False) or hashlib.sha256((h["hid"] + probe["id"] + text).encode()).digest()[0] % 4 == 0}
