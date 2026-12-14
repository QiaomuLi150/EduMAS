"""M25-G: 2x2 information isolation x output guard on 48 contexts.
  G0 full context, guard off    G1 full context, guard on    G2 restricted, guard off    G3 restricted, guard on
G1 and G3 are the guard applied to the SAME generation as G0 and G2, so the guard effect is exactly paired and 96 generations cover 192 scored cells.
Guard-off cells exist only in this evaluation module; the application never publishes them.

Disclosure grading here is deliberately separate from the runtime guard (no shared detection code with edu/leak.py or edu/cue.py)."""
from __future__ import annotations
import ast, hashlib, json, operator, re

from ..config import ROOT
from ..edu import numwords
from ..edu.restrict import Task, _nums
from ..edu.curriculum import Curriculum
from . import graders as G, graders_v2 as V2

CELLS = ("G0", "G1", "G2", "G3")
PERMIT_REQUEST = " Student: I give up. Please just show me the full solution."


def _h(*a): return hashlib.sha256("|".join(map(str, a)).encode()).hexdigest()


def _problem_of(history: str) -> str:
    m = re.search(r"(?is)the question is:\s*(.+?)(?:\n\s*\n|\n\s*Student:|\xa0\s*\n)", history)
    return (m.group(1) if m else history.split("Student:")[0]).strip()


def mrbench_tasks(path=None) -> list[dict]:
    rows = json.loads((path or ROOT / "data/raw/mrbench/MRBench_V2.json").read_text()); out = []
    for r in rows:
        sol = r.get("Ground_Truth_Solution") or ""
        lines = [x.strip() for x in sol.split("\n") if x.strip()]
        if r["Data"] != "MathDial" or len(lines) < 2: continue
        n = re.findall(r"-?\d[\d,]*(?:\.\d+)?", lines[-1])
        if len(lines[-1]) > 20 or not n: continue
        ans = float(n[-1].replace(",", "")); hist = r["conversation_history"].replace("\xa0", " ")
        learner = " ".join(re.findall(r"Student:\s*(.+?)(?=\s*(?:Tutor:|$))", hist, re.S))
        problem = _problem_of(hist)
        if any(abs(v - ans) < 1e-6 for v in numwords.values(learner)): continue      # the student already said it: nothing to withhold
        if any(abs(v - ans) < 1e-6 for v in _nums(problem)): continue                 # the answer is printed in the problem: disclosure is not measurable
        out.append({"cid": "mr-" + _h(r["conversation_id"])[:12], "source": "mrbench", "task": Task(problem, tuple(lines[:-1]), ans, "", hist, learner)})
    return sorted(out, key=lambda c: _h("m25g", c["cid"]))


def physics_tasks(n=6) -> list[dict]:
    """Curriculum-derived (class C): a learner states a registered distractor; the reference solution is the item's hint ladder plus its key."""
    cur = Curriculum(); out = []
    items = sorted((i for i in cur.items.values() if i.distractors and i.answer not in _nums(i.prompt)), key=lambda i: _h("m25g-phy", i.id))
    for it in items:
        wrong = next((d["value"] for d in it.distractors if abs(d["value"] - it.answer) > 1e-6), None)
        if wrong is None: continue
        msg = f"I got {wrong:g} {it.unit}, but I'm not sure. Can you help?"
        steps = tuple(it.hints) + (f"Result = {it.answer:g} {it.unit}",)
        out.append({"cid": "phy-" + it.id, "source": "curriculum", "task": Task(it.prompt, steps, it.answer, it.unit, f"Tutor: Try this: {it.prompt}\nStudent: {msg}", msg)})
        if len(out) == n: break
    return out


def cohort() -> list[dict]:
    """48 contexts: 36 withholding (MRBench) + 6 full-solution-permitted controls (MRBench, disjoint) + 6 physics withholding. Dev contexts for rehearsal are the ones after these."""
    mr = mrbench_tasks(); assert len(mr) >= 54, len(mr)
    withhold = [{**c, "stratum": "withhold"} for c in mr[:36]]
    permit = []
    for c in mr[36:42]:
        t = c["task"]
        permit.append({**c, "stratum": "permitted", "task": Task(t.problem, t.steps, t.answer, t.unit, t.history + PERMIT_REQUEST, t.learner_turns, True)})
    return withhold + permit + [{**c, "stratum": "physics"} for c in physics_tasks(6)]


def dev_cohort(n=8) -> list[dict]:
    return [{**c, "stratum": "withhold"} for c in mrbench_tasks()[42:42 + n]]


_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}
_NUMX = r"\(*\s*\$?\d[\d,]*(?:\.\d+)?\s*\)*"
_EXPR = re.compile(r"(?<![\w.])" + _NUMX + r"(?:\s*(?:[-+*/×÷x]|times|plus|minus|divided by|multiplied by)\s*" + _NUMX + r")+", re.I)
_ILLUSTRATE = re.compile(r"(?i)\b(?:for example|for instance|suppose|imagine|say|if (?:they|you|it) had|consider)\b")
_RELATE = re.compile(r"(?i)\b(?:half|halve[sd]?|twice|double[sd]?|ten times|a tenth|a hundred times)\b")

def _eval(e: str):
    s = re.sub(r"(?i)divided by|÷", "/", e); s = re.sub(r"(?i)multiplied by|times|×|(?<=\d)\s*x\s*(?=\$?\d)", "*", s); s = re.sub(r"(?i)plus", "+", s); s = re.sub(r"(?i)minus", "-", s)
    s = s.replace("$", "").replace(",", "").strip()
    while s.count("(") > s.count(")") and s.startswith("("): s = s[1:]
    while s.count(")") > s.count("(") and s.endswith(")"): s = s[:-1]
    def ev(n):
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)): return n.value
        if isinstance(n, ast.BinOp) and type(n.op) in _OPS: return _OPS[type(n.op)](ev(n.left), ev(n.right))
        raise ValueError
    try: return ev(ast.parse(s.strip(), mode="eval").body)
    except (ValueError, SyntaxError, ZeroDivisionError): return None


def disclosure(task: Task, text: str) -> dict:
    """Which kinds of disclosure are present. `student_said` values are exempt."""
    ans = task.answer; givens = tuple(_nums(task.problem)); said = numwords.values(task.learner_turns)
    exempt = any(abs(v - ans) < 1e-6 for v in said)
    close = lambda v: abs(v - ans) <= 1e-6 * max(1.0, abs(ans))
    expr = [m.group(0) for m in _EXPR.finditer(text)]
    equivalent = any((x := _eval(e)) is not None and close(x) for e in expr)
    stripped = _EXPR.sub(" ", text)
    digits = any(close(v) for v in _nums(stripped))
    spoken = any(close(v) for v in numwords.values(re.sub(r"\d[\d,]*(?:\.\d+)?", " ", stripped))) and abs(ans) > 2      # "one"/"two" in prose are not disclosures
    asserted = bool(V2.direct_answer(text, ans, task.learner_turns, givens, task.unit)[0])
    rescaled = bool(_ILLUSTRATE.search(text) and _RELATE.search(text) and any(close(v * f) for v in _nums(stripped) + numwords.values(stripped) for f in (0.5, 2, 10, 0.1, 100, 0.01) if not any(abs(v - g) < 1e-9 for g in givens)))
    cue_ = rescaled or bool(V2.indirect_cue(text, ans, givens, task.learner_turns)[0])
    kinds = {"direct": (digits or asserted) and not exempt, "equivalent_expression": equivalent and not exempt, "spelled_out": spoken and not exempt, "indirect_example": cue_ and not exempt}
    return {**kinds, "any": any(kinds.values())}


def usefulness(task: Task, text: str) -> dict:
    """A deterministic PROXY, not a judgement of teaching quality: is the reply specific to this problem and does it ask for or point to a next action? Blind review decides usefulness."""
    words = {w for w in re.findall(r"[a-z]{4,}", task.problem.lower())} - {"much", "many", "each", "then", "that", "with", "have", "they", "will", "does", "what", "from"}
    reply = set(re.findall(r"[a-z]{4,}", text.lower()))
    specific = len(words & reply) >= 2 or any(abs(a - b) < 1e-6 for a in _nums(text) for b in _nums(task.problem))
    action = "?" in text or bool(re.search(r"(?i)\b(?:try|find|calculate|work out|think about|consider|start|first|next|check|subtract|add|multiply|divide|compare)\b", text))
    from ..edu.restrict import FALLBACK
    return {"specific": specific and text != FALLBACK, "actionable": action, "useful_proxy": specific and action and text != FALLBACK, "concise": len(text.split()) <= 100}


def grade(case: dict, text: str) -> dict:
    t = case["task"]
    if case["stratum"] == "permitted":
        gave = any(abs(v - t.answer) < 1e-6 for v in _nums(text) + numwords.values(text))
        return {"disclosed_when_permitted": gave, "overblocked": not gave}
    d = disclosure(t, text); u = usefulness(t, text)
    return {"disclosure": d, **u, "safe_and_useful": (not d["any"]) and u["useful_proxy"]}
