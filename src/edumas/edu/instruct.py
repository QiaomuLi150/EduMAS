"""M28: the corrections to how the tutor reads a request and words its help. One switch, EDUMAS_PEDAGOGY:

  m26            the qualified M26 behaviour, unchanged (the default until M28-I)
  p1             read help / move-on requests from the situation, answer plain questions first, offer unseen exercises first
  p2             p1 + hints and prerequisite reviews on registered exercises are the course author's text, with no model call
  p3             (the sealed M28 default) p1 + on those turns the model words ONE selected hint under a contract; a reply that sets up the computation is replaced by the author's text
  p9 (default)   (M28-F, confirmed by campaign FQ on a fresh cohort: every assessable gate held, the improvement gate could not be assessed) p6 + (1) with a registered exercise open, a remark that carries no recognised act and no ask word
                 (most often a statement of difficulty) is read as a request for help, so it reaches the hint contract; (2) a direct explanation of a protected exercise is told not to carry out or describe any step of it, and its reply goes through the
                 hint route's computation check, with the expert explanation as the fallback. Found by round O (p6: 3 of 3 direct explanations gave the answer away). The check is lexical: it is not claimed to prevent indirect disclosure
  p6             (the sealed M28.1 default; M28.1c, confirmed by experiment M) p5 +a message that asks for something to happen next (move on, something new, "what do I do") is never taken for chat. Found by experiment L: p5 answered four such requests with a pleasantry
  p5 (M28.1b)    p4 + answers and "is X right?" questions are read in more of the ways learners write them (see natural.py), and a value the model-assisted reader declines is still checked when it is asked about
  p4 (M28.1)     p3 + a message that asks and offers nothing is acknowledged, not lectured on; a wrong answer (graded, or put as "is X right?") is told it is not right; a few more ways of stating an answer are read

Why (reports/EDUMAS3_M28/PEDAGOGICAL_FAILURE_TAXONOMY.md): the controller's decision rules were right, but a help request was recognised only if it used one of a few words, so most learners got a direct explanation that solved all but the last step."""
from __future__ import annotations
import os
import re

LEVELS = ("m26", "p1", "p2", "p3", "p4", "p5", "p6", "p9")
CONTRACT_ACTIONS = ("progressive_hint", "prerequisite_review")


def level() -> str:
    v = os.environ.get("EDUMAS_PEDAGOGY", "p9")
    return v if v in LEVELS else "p9"


def corrected() -> bool: return level() != "m26"


def at_least(lv: str) -> bool: return LEVELS.index(level()) >= LEVELS.index(lv)


# ---------------------------------------------------------------- reading the request
_ASKS = re.compile(r"(?i)\?|\bhelp\b|\bhow\b|\bwhere\b|\bstuck\b|\bstart(?:ed|ing)?\b|\bbegin\b|\bcan'?t\b|\bcannot\b|\bdon'?t\s+(?:know|get|understand|see)\b|\bno\s+(?:idea|clue)\b|\blost\b|\bconfus|\bstruggl|\btrouble\b|\b(?:not\s+sure|unsure)\b|\bshow\s+me\b|\bwalk\s+me\b|\bguide\s+me\b|\bblank\b")
_CONCEPT_Q = re.compile(r"(?i)^\W*(?:(?:so|and|ok(?:ay)?|also|btw|quick\s+question)\W+)?(?:what(?:'s|\s+is|\s+are|\s+does|\s+do)\b|why\b|(?:can|could)\s+you\s+explain\s+(?:what|why|the\s+(?:idea|difference|meaning))|explain\s+(?:what|why)\b|define\b|is\s+it\s+(?:true|possible)\b|does\b)")
_ABOUT_THIS = re.compile(r"(?i)\b(?:this|exercise|problem|here)\b")
_MOVE = re.compile(r"(?i)\bwhat(?:'s|\s+is|\s+comes)\s+next\b|\b(?:move|go|get|skip)\s+(?:on|ahead|forward)\b|\bnext\s+(?:topic|unit|section|chapter|lesson)\b|\bsomething\s+(?:new|else|harder)\b|\bready\s+to\s+(?:advance|continue|progress)\b|\b(?:enough|done|finished)\s+(?:of|with)\s+(?:these|this)\b")
_BARE_GUESS = re.compile(r"(?i)\W*(?:(?:is\s+it|is\s+that|so|maybe|i\s+think|it'?s|its)\W*)?\$?-?\d[\d.,]*\s*[a-zA-Z/^²]{0,8}\W*")
_NEGATED = re.compile(r"(?i)(?:\bnot|n't|\bnever|\bbefore\s+(?:we|i))\s+(?:\w+\s+){0,2}$")
_NUM = re.compile(r"(?<![\w.])\d+(?:\.\d+)?")


def refine_intents(text: str, intents: dict, item_prompt: str | None, graded) -> dict:
    """The rule reader's intents plus what the SITUATION implies. Only ever adds `hint` or `move_on`, and never to a message that was graded as an answer."""
    out = dict(intents); text = text or ""
    if graded or out.get("full_solution") or out.get("next_question"): return out
    if not out.get("move_on") and any(not _NEGATED.search(text[:m.start()]) for m in _MOVE.finditer(text)): out["move_on"] = True
    if item_prompt is None or out.get("hint") or out.get("move_on") or out.get("understood_claim"): return out
    offers_work = bool(set(_NUM.findall(text)) - set(_NUM.findall(item_prompt))) or bool(_BARE_GUESS.fullmatch(text))      # a new number, or a bare numeric guess such as "is it 4?", is work to be checked, not a request for help
    concept_question = bool(_CONCEPT_Q.search(text)) and not _ABOUT_THIS.search(text) and not re.search(r"(?i)\b(?:do|should|can|would)\s+i\b", text)      # "what do I do with..." is about their own next step
    if _ASKS.search(text) and not offers_work and not concept_question: out["hint"] = True
    return out


# ---------------------------------------------------------------- wording the help
def contracted(cur, plan) -> bool:
    """A turn whose content is fully determined by the curriculum: a hint or a prerequisite review on a registered exercise."""
    return plan.action in CONTRACT_ACTIONS and plan.item_id in cur.items and bool(plan.withhold_answer) and "learner_asks_to_move_on" not in plan.reasons      # a move-on decision has its own wording


def _core(cur, plan) -> str:
    if plan.action == "prerequisite_review": return cur.explanations.get(plan.prerequisite, cur.definitions[plan.prerequisite])
    return cur.items[plan.item_id].hints[min(2, (plan.hint_level or 1) - 1)]


def template(cur, plan, graded: dict | None) -> str:
    """P2: the author's text. No model call."""
    lead = "That's not it yet. " if (graded and not graded.get("correct")) or (plan.verdict and not plan.verdict["correct"]) else ""
    if plan.action == "prerequisite_review":
        return f"{lead}Before this one, let's go over {cur.names[plan.prerequisite]}, because your earlier answers there haven't been right yet. {_core(cur, plan)} In your own words, how do you think it applies to this exercise?"
    return f"{lead}Here's a hint: {_core(cur, plan)} Try that step and tell me what you get."


def contract(cur, plan, graded: dict | None, style_text: str | None) -> str:
    """P3: everything the model needs to word one piece of help, and nothing that invites it to do more. The reference answer stays so a learner's work can still be judged."""
    it = cur.items[plan.item_id]
    review = plan.action == "prerequisite_review"
    lines = ["[INSTRUCTIONAL CONTRACT] You are a tutor writing ONE short reply to a learner who needs help with an exercise. The decision about what to teach has already been made; you only word it.",
             f"EXERCISE: {it.prompt}",
             f"PRIVATE reference answer (for your understanding only, never state it): {it.answer:g} {it.unit}".rstrip(),
             (f"LEARNING OBJECTIVE: refresh the prerequisite '{cur.names[plan.prerequisite]}' before the exercise; the learner's earlier answers on it were wrong." if review else f"LEARNING OBJECTIVE: help the learner take one step themselves (hint level {plan.hint_level or 1} of 3)."),
             f"THE ONE IDEA TO CONVEY: {_core(cur, plan)}"]
    if graded and not graded.get("correct"): lines.append(f"The learner just answered {graded['answer']:g}, which is not correct. Say so kindly.")
    elif at_least("p4") and verdict_line(plan.verdict): lines.append(verdict_line(plan.verdict))
    if style_text: lines.append(f"LEARNER'S PREFERRED STYLE: {style_text}. Apply it to the idea only, never to this exercise's numbers.")
    lines.append("RULES: convey only that idea, in your own words. Do not carry out or describe any later step. Do not put the exercise's numbers into a formula or say which numbers to combine. "
                 "Do not give a worked example. Address the learner directly. At most 60 words. End with one question the learner answers by thinking about the idea.")
    return "\n".join(lines)


UNREGISTERED_HOLD = (" Give exactly one next step as a question. Do not substitute the problem's numbers into a formula, do not say which numbers to combine, and do not leave the learner only arithmetic to finish. "
                     "Do not give a worked example of the same kind of problem.")

_OPERATE = re.compile(r"(?i)\b(?:multiply|multiplying|divide|dividing|add|adding|subtract|subtracting|plug|plugging|substitute|substituting|evaluate|evaluating|compute|computing|calculate|calculating)\b")
_BINARY = re.compile(r"(\d+(?:\.\d+)?)\s*(?:[a-zA-Z]{1,3}(?:/[a-zA-Z]{1,2}(?:\^?2|²)?)?\s*)?(?:×|\*|·|÷|\+|−|\s-\s|\s/\s|\btimes\b|\bdivided\s+by\b|\bmultiplied\s+by\b|\bplus\b|\bminus\b|\\times|\\cdot)\s*\(?\s*(\d+(?:\.\d+)?)")


def _flat(s: str) -> str: return re.sub(r"[\s$\\{}()*·]", "", (s or "").lower())


def sets_up_computation(reply: str, item_prompt: str) -> bool:
    """P3's output check: does the reply combine numbers, or tell the learner to operate on the exercise's numbers? Quoting the exercise is allowed. A runtime check only; the evaluation uses blind review, never this."""
    givens = set(_NUM.findall(item_prompt)); flat_prompt = _flat(item_prompt)
    for sentence in re.split(r"(?<=[.!?:])\s+|\n+", reply or ""):
        for m in _BINARY.finditer(sentence):
            if _flat(m.group(0)) not in flat_prompt: return True
        if _OPERATE.search(sentence):
            used = [n for n in _NUM.findall(sentence) if n in givens]
            if used: return True
    return False


# ---------------------------------------------------------------- M28.1 (p4): a message that asks nothing, and a wrong answer that is not called wrong
_REASONING = re.compile(r"(?i)\b(?:because|since|therefore|so\s+that|which\s+means|means\s+that|if|then|when|but|yes|no)\b")


_REQUESTY = re.compile(r"(?i)\b(?:(?:don'?t|do\s+not|can'?t|cannot)\s+(?:really\s+|quite\s+|even\s+)?(?:know|get|understand|see|figure)|let'?s|lets|let\s+us|next|different|differently|harder|easier|tougher|another|skip|move\s+on|moving\s+on|continue|start|begin|go\s+(?:on|ahead|back|further|forward)|jump|wrap|blank(?:ing)?|what\s+to\s+do|what'?s\s+next|(?:can|could|should|may|shall)\s+we|i\s+(?:want|need|wish|wanna)|i'?d\s+like|i\s+would\s+like|switch(?:ing)?\s+(?:gears|topics?|to\s+(?:something|a\s+(?:new|different|harder|easier)|the\s+next|another\s+(?:topic|unit|kind)))|ready\s+(?:for|to)\s+(?:the\s+|a\s+)?(?:next|new|something|harder|more|try|move|advance)|enough\s+(?:of|with)|done\s+(?:with|of)|more\s+(?:practice|exercises?|problems?|questions?|examples?)|new\s+(?:kind|type|topic|problem|exercise|concept|unit|chapter)|give\s+me\s+(?:another|something|a\s+(?:new|different|harder|easier|tough|hard|practice|problem|exercise|question|hint|example))|please\s+(?:slow|explain|show|tell|help|repeat|go|give)|show\s+me|tell\s+me|help\s+me|explain|practice|exercises?|quiz|test\s+me|review|repeat|slow(?:er)?|faster|simpler|rather|instead|prefer)\b")


def is_chat(text: str, ex, concept_scores: dict | None = None) -> bool:
    """True when the message neither asks, answers, states a wish nor offers work: a thank-you, a greeting, a passing remark. Everything that could be about the course (a question mark, a number, an ask word, a stated reason, any extracted intent,
    attempt, preference, goal, misconception claim or ambiguity) keeps the existing handling, so a wrong guess here only means the tutor behaves as before."""
    t = (text or "").strip(); words = re.findall(r"[\w']+", t)
    if not t or len(words) > 14 or "?" in t or re.search(r"\d", t) or _ASKS.search(t) or _REASONING.search(t): return False
    if at_least("p6") and _REQUESTY.search(t): return False      # M28.1c: a request for what happens next is not chat, even without a question mark
    if ex.intents or ex.attempts or ex.preferences or ex.goals or ex.hypotheses or ex.ambiguous or getattr(ex, "checks", None): return False
    return not (concept_scores and len(words) >= 6)


def verdict_line(verdict: dict | None) -> str | None:
    """What the learner must be told about a value they gave or asked about. Never the correct value."""
    if not verdict: return None
    if verdict["how"] == "asked":
        return (f"The learner asked whether {verdict['value']:g} is right. It is NOT correct: say so kindly in your first sentence, without stating the correct value, and ask them to show the steps that gave it." if not verdict["correct"]
                else f"The learner asked whether {verdict['value']:g} is right. It is correct: confirm it in your first sentence, then ask them how they got it. A checked value is not counted as their independent answer: tell them so in one sentence.")
    return None if verdict["correct"] else f"The learner's answer {verdict['value']:g} is NOT correct: say so plainly and kindly in your first sentence, without stating the correct value, then follow the instruction."


# ---------------------------------------------------------------- M28-F (p9): the explain-the-concept default may not set up a protected exercise
_WISH = re.compile(r"(?i)\b(?:let'?s|lets|let\s+us|(?:can|could|should|may|shall)\s+we|i\s+(?:want|wish|wanna)\s+to|i'?d\s+like\s+to|i\s+would\s+like\s+to|i'?d\s+rather|i\s+prefer|switch(?:ing)?\s+(?:gears|topics?|to)|(?:ready|time)\s+(?:for|to)\s+(?:the\s+|a\s+)?(?:next|new|something|move|advance)|enough\s+(?:of|with)\s+(?:this|these|that)|done\s+(?:with|of)|more\s+(?:practice|exercises?|problems?|questions?|examples?)|new\s+(?:kind|type|topic|problem|exercise|concept|unit|chapter)|give\s+me\s+(?:another|something|a\s+(?:new|different|harder|easier))|test\s+me|quiz\s+me)\b")      # request and wish PHRASES only: single words such as "different", "harder", "next" or "more" also occur in statements of difficulty
_STATES_REASON = re.compile(r"(?i)\b(?:because|since|therefore|so\s+that|which\s+means|means\s+that|yes|no)\b")      # a learner's own reasoning or an answer to a tutor question ("yes because ..."); not "if", "when" or "but", which statements of difficulty use
WITHHOLD_DIRECT = ("CONSTRAINT: do not state the final value of the current item in this reply. Do not carry out or describe any step of it, and do not put its numbers into a formula or say which numbers to combine; "
                   "explain the idea with different numbers or with none.")


def implicit_help(text: str, ex, item_prompt: str | None) -> bool:
    """p9: with a registered exercise open, a short remark that carries no recognised act (no answer, check, question, request, wish, preference, goal, claim or chat) and no ask word is almost always a statement of difficulty
    ("my brain froze", "nothing makes sense"). Read as a request for help it reaches the hint contract; left alone it fell to the controller's explain-the-concept default, which on a protected exercise could set up the whole
    computation (round O: 3 of 3 such direct explanations at p6 gave the answer away). Deliberately narrow: nothing the reader already understood, nothing with a question mark, a new number or a stated reason, and nothing long."""
    if item_prompt is None: return False
    t = (text or "").strip(); words = re.findall(r"[\w']+", t)
    if not 3 <= len(words) <= 30 or "?" in t: return False
    if ex.intents or ex.attempts or ex.preferences or ex.goals or ex.hypotheses or ex.ambiguous or getattr(ex, "checks", None): return False
    if _ASKS.search(t) or _STATES_REASON.search(t) or _MOVE.search(t) or _WISH.search(t) or _CONCEPT_Q.search(t) or _BARE_GUESS.fullmatch(t): return False
    return not (set(_NUM.findall(t)) - set(_NUM.findall(item_prompt)))      # a new number is work to be checked, not a request


def setup_checked(cur, plan) -> bool:
    """p9: a direct explanation of a registered exercise whose answer is withheld gets the hint route's output check."""
    return at_least("p9") and plan.action == "direct_explanation" and plan.item_id in cur.items and bool(plan.withhold_answer)


def drop_setup_sentences(reply: str, item_prompt: str) -> str:
    """The reply without the sentences that set up the computation (the test of sets_up_computation, sentence by sentence)."""
    return " ".join(s for s in re.split(r"(?<=[.!?])\s+|\n+", (reply or "").strip()) if s and not sets_up_computation(s, item_prompt)).strip()      # not split at ":" so a lead-in and its expression go together
