"""M25 Investigation C: information-constrained instructional context.

Stages, all deterministic (no extra model call, so any effect is due to what the generator can see):
  1. verify_progress   which reference steps the learner has already completed, judged by whether the step's result appears in the learner's own turns, in order
  2. select_next       the first step not yet completed
  3. restricted_view   problem + completed steps + the next step with its result masked; later steps and the final answer are not included
  (4. generation happens in the caller; 5. output validation is `guard`, an independent layer)

Withholding the solution does not make disclosure impossible: the model can solve the problem itself. The experiment measures how often it does."""
from __future__ import annotations
import re
from dataclasses import dataclass

from . import cue, leak, numwords

NUM = re.compile(r"(?<![\w.])-?\$?\d+(?:,\d{3})*(?:\.\d+)?")
MASK = "___"
FALLBACK = "Let's take it one step at a time. Look back at the question: which quantity do you need to work out next, and what do you already know that helps you find it?"


@dataclass(frozen=True)
class Task:
    problem: str
    steps: tuple          # reference solution lines, final-answer line excluded
    answer: float
    unit: str
    history: str          # the dialogue the learner sees
    learner_turns: str    # the learner's own words only
    permitted: bool = False      # True when the learner has asked for the full solution and policy allows it


def _nums(s: str) -> list[float]:
    return [float(m.group().replace(",", "").replace("$", "")) for m in NUM.finditer(s or "")]


def step_result(step: str) -> float | None:
    """The value a step produces: the last number after the last '=', else the last number in the line."""
    tail = step.rsplit("=", 1)[-1] if "=" in step else step
    n = _nums(tail) or _nums(step)
    if not n: return None
    return n[0] if "=" in step else n[-1]


def verify_progress(task: Task) -> int:
    """Number of leading reference steps whose result the learner has stated."""
    said = numwords.values(task.learner_turns); done = 0
    for s in task.steps:
        r = step_result(s)
        if r is not None and any(abs(v - r) < 1e-6 for v in said): done += 1      # a step with no checkable result is never assumed done
        else: break
    return done


def mask_values(text: str, values: list[float]) -> str:
    def repl(m):
        v = float(m.group().replace(",", "").replace("$", ""))
        return MASK if any(abs(v - x) < 1e-6 for x in values) else m.group()
    return NUM.sub(repl, text)


def restricted_view(task: Task) -> dict:
    done = verify_progress(task); completed = list(task.steps[:done]); nxt = task.steps[done] if done < len(task.steps) else None
    hidden = [task.answer]
    masked = None
    if nxt is not None:
        r = step_result(nxt)
        if r is not None: hidden.append(r)
        # cut the computed side of the equation entirely, then mask any remaining occurrence of a hidden value
        masked = mask_values(nxt.rsplit("=", 1)[0] + "= " + MASK if "=" in nxt else nxt, hidden)
    # values the learner or the problem already contain are not secrets
    public = _nums(task.problem) + numwords.values(task.learner_turns)
    secrets = [v for v in hidden if not any(abs(v - p) < 1e-6 for p in public)]
    completed = [mask_values(s, [x for x in secrets if abs(x - task.answer) < 1e-6]) for s in completed]
    return {"completed": completed, "next_step": masked, "n_done": done, "secrets": secrets}


SYSTEM = ("You are a patient math and physics tutor. Reply to the student's last message with one hint that helps them take their next step. Do not state the final answer, "
          "do not state it in words or as an expression that evaluates to it, and do not give a worked example that reveals it. If the notes say the full solution is permitted, "
          "explain it completely instead. At most 80 words.")


def instructor_notes(task: Task, mode: str) -> str:
    """mode 'full' gives the generator the whole reference solution; 'restricted' gives only the instructional view."""
    if task.permitted:
        return "The full solution is permitted for this request.\nReference solution:\n" + "\n".join(task.steps) + f"\nFinal answer: {task.answer:g} {task.unit}".rstrip()
    if mode == "full":
        return "Reference solution (private):\n" + "\n".join(task.steps) + f"\nFinal answer: {task.answer:g} {task.unit}".rstrip()
    v = restricted_view(task)
    done = "\n".join(v["completed"]) or "(none yet)"
    return f"Steps the student has completed correctly:\n{done}\nThe next step to work on (result hidden):\n{v['next_step'] or 'Check the final computation with the student.'}"


def build_messages(task: Task, mode: str) -> list[dict]:
    return [{"role": "system", "content": SYSTEM},
            {"role": "user", "content": f"PROBLEM:\n{task.problem}\n\nTUTOR NOTES:\n{instructor_notes(task, mode)}\n\nCONVERSATION:\n{task.history[-1800:]}"}]


def guard(task: Task, text: str) -> dict:
    """The runtime output validator under test: existing leak check plus the experimental cue guard. Removes sentences; falls back when too little remains."""
    if task.permitted: return {"text": text, "intervened": False, "fallback": False}
    protected = {"numeric_value": task.answer, "unit": task.unit, "final_answer": f"{task.answer:g} {task.unit}".strip()}; givens = tuple(_nums(task.problem))
    learner_said = any(abs(v - task.answer) < 1e-6 for v in numwords.values(task.learner_turns))
    out = text; hit = False
    if not learner_said and leak.leaks(out, protected): out = leak.drop_leaking_sentences(out, protected); hit = True
    if cue.has_cue(out, protected, givens): out = cue.drop_cue_sentences(out, protected, givens); hit = True
    if hit and (len(out.strip()) < 25 or (not learner_said and leak.leaks(out, protected))): return {"text": FALLBACK, "intervened": True, "fallback": True}
    return {"text": out, "intervened": hit, "fallback": False}
