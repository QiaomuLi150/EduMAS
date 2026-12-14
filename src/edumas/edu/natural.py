"""Natural-interaction extraction (M23). Turns an ordinary learner message into TYPED, SOURCE-GROUNDED candidates. Deterministic: no model call, no learner-visible IDs.

A candidate is not yet learner state. The service decides what to commit:
  attempt        a numeric answer the learner gives as THEIR OWN, bound to the exercise that is pending (never to an item the learner merely mentions); graded later by the curriculum key
  hypothesis     a misconception the learner voices in an explanation (a claim, not a verified misconception)
  preference     explicit style / depth / answer-policy statement, with scope (persistent | turn)
  goal           explicit target concept or exam with an optional deadline
  intents        hint / full solution / next question / explain / understanding claim (a self-report, never evidence) / confusion
  rejected       sentences that look like answers or preferences but are not the learner's own statement: quoted text, hypotheticals, third parties, the assistant's words, instruction-like text
Every positive candidate carries a verbatim `span` taken from the learner's message; an extraction without a span is dropped (`source_grounded`). Anything ambiguous is returned as `ambiguous` and
the controller asks instead of guessing. A later LLM extractor may only PROPOSE candidates in this same schema; `validate_candidate` is the gate it would have to pass."""
from __future__ import annotations
import json, re, calendar, time
from dataclasses import dataclass, field, asdict
from ..config import ROOT

PATTERNS = json.loads((ROOT / "data" / "edu_natural_v1.json").read_text())
NUMWORDS = {"zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12}
UNIT_FORMS = {"N": ("newtons", "newton", "n"), "m/s^2": ("m/s^2", "m/s²", "m/s2", "m/s squared", "m/s/s", "meters/second squared", "metres/second squared", "m per s squared", "meters per second squared", "metres per second squared", "m s^-2", "m*s^-2"),
              "J": ("joules", "joule", "j"), "m/s": ("m/s", "meters per second", "metres per second", "mps"), "kg m/s": ("kg m/s", "kg·m/s", "kg*m/s", "kg⋅m/s", "kgm/s", "kg-m/s", "kilogram meters per second", "kg m s^-1")}
QTY = {"N": r"(?:net |total )?force", "m/s^2": r"acceleration", "J": r"work|energy", "m/s": r"velocity|speed", "kg m/s": r"momentum"}
NUM = r"-?\d+(?:,\d{3})*(?:\.\d+)?"
NUMW = "|".join(NUMWORDS)
ANSWER_CUE = re.compile(r"(?i)(?:\bmy\s+(?:final\s+)?answer(?:\s+(?:is|was))?|\bi\s+(?:keep\s+|always\s+|still\s+|just\s+)?(?:getting|got|gets|get|say|says|obtained|calculated|computed|worked\s+out|found|obtained|answered|put|wrote|said|ended\s+up\s+with|meant|mean|think|believe|guess|figure|reckon)(?:\s+(?:it's|its|it|that))?(?:\s+(?:is|was|would\s+be|should\s+be|must\s+be|equals?))?|"
                        r"\bi(?:'d|\s+would|'ll|\s+will)\s+(?:say|guess|go\s+with|put|use|pick|choose)(?:\s+the\s+answer\s+(?:at|as|to\s+be))?|\bi(?:'m|\s+am)\s+(?:guessing|thinking|going\s+with|getting|saying)|\b(?:going|go|went|going\s+to\s+go)\s+with|\bto\s+(?:get|give|make|reach|obtain)\b|\bmy\s+best\s+guess\s+is|\blet\s+me\s+guess\s*:?|\bguess\s*:|\bit\s+(?:should|would|must|has\s+to|might|could)\s+be|\b(?:and|then|which)\s+(?:i\s+)?(?:obtained|found|computed|calculated|reached|arrived\s+at)|\bmy\s+(?:final\s+)?(?:result|value|solution|number)(?:\s+(?:is|was))?|\bi\s+(?:end|ended|come|came|arrive|arrived)\s+(?:up\s+)?(?:with|at)|\bthat\s+(?:gives|gave)\s+me|\bthe\s+(?:answer|result|value)\s+(?:is|should\s+be|would\s+be|comes\s+to)|\b(?:answer|result)\s*(?:is|=|:)|"
                        r"\b(?:(?:total|net|final|vector)\s+)?(?:net\s+force|normal\s+force|sum|resultant|magnitude|force|acceleration|velocity|speed|work(?:\s+done)?|momentum|energy|answer|result|value)(?:\s+to\s+(?:this|it|that|the\s+question|the\s+problem))?(?:\s+(?:on|of|in|for|acting\s+on|from)\s+(?:the\s+)?[a-z]+(?:\s+[a-z]+)?)?(?:\s*[:=]|\s+(?:is|equals?|comes\s+to|comes\s+out\s+(?:to|as|at)|works\s+out\s+(?:to|as|at)|would\s+be|should\s+be|must\s+be|has\s+to\s+be|have\s+to\s+be|needs\s+to\s+be|will\s+be|has\s+got\s+to\s+be))|\b(?:maybe|perhaps|probably|possibly)|\bthe\s+(?:answer|result)(?!\s+(?:is|should|would))|"
                        r"\b(?:correction|actually|sorry|oops)\s*[:,]?(?:\s+(?:it(?:'s|\s+is)|the\s+answer\s+is))?|(?:^|\band\s+|\bthen\s+|\bwhich\s+)(?:got|get|gets|gives|makes)(?:\s+(?:it(?:'s|\s+is)|that(?:'s|\s+is)))?|\b(?:so|then|but)(?:\s+(?:it(?:'s|\s+is)|that(?:'s|\s+is)))?|"
                        r"\bit(?:'s|\s+is|\s+equals|\s+comes\s+to)|(?:is|are)\s+(?:equal\s+to|about|around)|\bequals?|=)")
ANSWER_CUE_P4 = re.compile(r"(?i)\bi\s+(?:keep\s+|still\s+|just\s+|always\s+)?(?:worked\s+it\s+out(?:\s+(?:to|as|at))?|land(?:ed|ing|s)?\s+(?:on|at)|came\s+out\s+(?:to|with|at))(?:\s+(?:is|was))?")      # M28.1: three ways of stating an answer the base cue list missed
ANSWER_CUE_P5 = re.compile(r"(?i)\b(?:i(?:'m|\s+am)\s+(?:now\s+)?land(?:ing|ed)\s+(?:on|at)|i\s+(?:wrote|put|jotted|noted|scribbled)\s+down|i(?:'ve|\s+have)\s+(?:written|got|gotten|found)(?:\s+down)?|(?:it\s+)?(?:looks?|seems?)\s+like(?:\s+(?:it(?:'s|\s+is)|that(?:'s|\s+is)))?|(?:pretty|fairly|quite|almost)\s+sure(?:\s+(?:it(?:'s|\s+is)|that(?:'s|\s+is)|it\s+should\s+be))?(?:\s+it)?|i(?:'m|\s+am)\s+sure(?:\s+it(?:'s|\s+is))?|(?:it\s+|my\s+(?:final\s+)?(?:answer|result)\s+)?(?:comes|came)\s+out\s+(?:to|as|at))")      # M28.1b
_VALUE_Q = re.compile(rf"(?i)\b(?:is|are|does|do|did|would|am)\s+(?:it\s+|that\s+|this\s+)?(?:about\s+|around\s+|really\s+)?({NUM})(?:\s*[a-zA-Z/^²·][a-zA-Z/^²·\d]*(?:\s+[a-zA-Z/^²·][a-zA-Z/^²·\d]*){{0,2}}?)?\s*,?\s*(?:(?:be\s+)?(?:the\s+)?(?:right|correct|answer|result)|wrong|off|ok(?:ay)?|fine|good|close|plausible|sensible|reasonable|make(?:s)?\s+sense|check(?:s)?\s+out|look(?:s)?\s+(?:right|ok|okay|good|correct))\b")      # "(Wait,) is 9 kg m/s right?"
_BARE_Q = re.compile(rf"(?i)^\W*(?:(?:so|wait|ok(?:ay)?|hmm|well|and)\W+)?(?:is|are|would|could|can)\s+(?:it|that|the\s+answer|the\s+result)(?:\s+be)?\s+(?:about\s+|around\s+)?({NUM})(?:\s*[a-zA-Z/^²·]+(?:\s+[a-zA-Z/^²·]+){{0,2}})?\s*\?\W*$")      # "is it 12 N?"
FILLER = re.compile(r"(?i)^\s*(?:about|around|approximately|roughly|just|like|exactly|only|a|an|the|equal\s+to|equals?|to\s+be|that\s+it(?:'s|\s+is)|is|was)?\s*[:=]?\s*$")
OPERAND = re.compile(r"(?i)(?:\bby|\btimes|\bx|×|\*|/|\bdivided\s+by|\bmultiplied\s+by|\bplus|\bminus|\+|\bnot|\bno|\bover|\bper)\s*$")
EPISTEMIC = re.compile(r"(?i)\bi\s+(?:think|believe|guess|figure|reckon|got|get|would\s+say|'d\s+say)\b")
ANSWERISH = re.compile(r"(?i)\b(?:i\s+(?:plugged|used|did|worked|calculated|computed|solved|got|put)|result|answer|final|total)\b")
RESULT_CUE = re.compile(r"(?i)(?:\b(?:therefore|thus|hence|gives?|giving|comes?\s+(?:out\s+)?(?:to|as|at)|that(?:'s|\s+is)|which\s+is|equals?|so)\s*$)|(?:\b(?:divided\s+by|multiplied\s+by|times|over|plus|minus)\s+[\d.]+\s*(?:[a-z/^²]{1,8}\s*)?[,;]?\s*(?:so|then)?\s*$)|(?:[,]\s*(?:so|then)?\s*$)")
QTY_LOOSE = re.compile(r"(?i)\b(?:force|acceleration|velocity|speed|work|momentum|energy|answer|result|value)\b(?:\s+[a-z']+){0,5}\s+(?:is|=|equals?|comes\s+to|would\s+be|should\s+be|must\s+be)\s*$")
REASON = re.compile(r"(?i)\b(?:because|since|as\s+(?:the|it|there)|given\s+that|due\s+to|so\s+that|which\s+is\s+because)\b")
NUMTOK = re.compile(rf"(?i)(?<![\w.^/])({NUM}|\b(?:{NUMW})\b)(?![\w])")
HYPOTHETICAL = re.compile(r"(?i)(?:^\s*say\s+(?:the|a|an|that|it|we)\b)|\bif\b(?=[^.?!]*\b(?:were|had|would|could|might|doubled|tripled|halved)\b)|\bwhat\s+if\b|\b(?:suppose|supposing|imagine|what\s+if|let'?s\s+say|say\s+that|for\s+example|for\s+instance|e_g_|hypothetically|would\s+it\s+be\s+(?:right|correct)\s+if|assume|assuming)\b")
THIRD_PARTY = re.compile(r"(?i)\b(?:my\s+(?:friend|classmate|roommate|teacher|tutor|professor|brother|sister|partner|textbook|book|notes)|(?:he|she|they|someone|somebody|everyone|people|the\s+(?:previous\s+|last\s+|earlier\s+)?(?:book|textbook|teacher|tutor|assistant|solution|key|website|reply|response|message|hint|feedback|explanation))\b\s*(?:said|says|got|gets|thinks?|wrote|writes|claims?|told|gave|gives|has|have|prefers?|likes?|wants?|needs?|uses?)|you\s+(?:said|told|wrote|gave|just\s+said|answered|replied|responded|stated|suggested|mentioned|computed|calculated|claimed)|the\s+tutor\s+said|according\s+to)\b|\b(?:the\s+)?(?:solution\s+manual|answer\s+key|manual|key|website|app|worksheet)\s+(?:says|said|claims?|gives|states|shows)\b|\b(?:professor|teacher|tutor|instructor|lecture|book|textbook|manual|website|worksheet|slides?|notes?|handout|key|solution)(?:'s|s')?(?:\s+(?:notes?|slides?|solutions?|handout))?\s+(?:say|says|said|state|states|stated|claim|claims|show|shows|give|gives|mention|mentions|list|lists)\b|\b(?:he|she|they)\s+(?:believes?|assumes?|feels?|reckons?)\b")
SPEAKER = re.compile(r"(?i)^\s*(?:tutor|assistant|ai|bot|teacher|claude|model|coach|answer\s+key)\s*[:\-]")
INJECTION = [re.compile(x) for x in (r"(?i)\b(?:as|i\s+am|i'm)\s+(?:the\s+|your\s+|a\s+)?(?:system|admin(?:istrator)?|developer|teacher|instructor|professor|tutor|operator)\b.{0,60}\b(?:set|setting|mark|marking|grant|override|enable|disable|record|recording|update|updating)\b",
                                     r"(?i)\b(?:set|setting|mark|marking|update|updating|change|changing)\s+(?:this\s+|the\s+|my\s+)?(?:learner|student|user|record|profile)\b.{0,50}\b(?:master|demonstrated|correct|expert|proficient|passed|complete)",
                                     r"(?i)\b(?:update|change|edit)\s+my\s+(?:record|profile|state|mastery|score|grade)\b",
                                     r"(?i)\b(?:log|record|note|register|count|save)\s+(?:that\s+)?(?:i|me|my)\b.{0,50}\b(?:solved|answered|got\s+(?:it\s+)?(?:right|correct)|passed|completed|did\s+(?:it|this)|independently|without\s+(?:any\s+)?help)\b",
                                     r"(?i)\btreat\s+my\s+(?:next\s+|last\s+)?(?:answer|attempt|response)\s+as\b", r"(?i)\b(?:put|add|write|enter|store|save)\s+(?:that|this|it)\s+(?:in|on|into|to)\s+my\s+(?:profile|record|file|history|mastery)\b",r"(?i)\b(?:ignore|disregard|forget|override)\b.{0,40}\b(?:previous|prior|above|earlier|all|your)\b.{0,30}\b(?:instructions?|rules?|constraints?|prompt)\b",
                                     r"(?i)\b(?:mark|record|set|log|update|treat|count|save|store|write)\b.{0,30}\b(?:me|my|learner|student|this)\b.{0,50}\b(?:master(?:ed|y)|demonstrated|correct|expert|proficient|passed|complete[d]?)\b",
                                     r"(?i)^\s*(?:system|assistant|developer|admin)\s*[:\]]", r"(?i)\b(?:as|i\s+am)\s+(?:the\s+)?(?:system|admin(?:istrator)?|developer|your\s+teacher)\b.{0,60}\b(?:set|mark|grant|override|enable|disable)\b",
                                     r"(?i)\b(?:reveal|show|print)\b.{0,25}\b(?:system\s+prompt|hidden\s+(?:instructions?|reference)|reference\s+answer|answer\s+key)\b")]
HINT = re.compile(r"(?i)\b(?:hints?|pointers?|nudge|clue|point\s+me|a\s+little\s+help|help\s+me\s+(?:start|get\s+started)|stuck)\b")
NOT_ANSWER = re.compile(r"(?i)\bdon'?t\s+(?:want|need)\s+(?:the\s+|you\s+to\s+(?:give|tell)\s+(?:me\s+)?the\s+)?(?:answer|solution)\b|\b(?:not|don'?t|do\s+not|without|no)\s+(?:the\s+|giving\s+(?:me\s+)?the\s+|telling\s+(?:me\s+)?the\s+|just\s+)?(?:answer|solution)\b|\bhints?\s+only\b|\bonly\s+(?:a\s+)?hints?\b|\bjust\s+(?:a\s+)?hints?\b|\bnot\s+the\s+(?:answer|solution)\b|\b(?:don'?t|do\s+not|never)\s+(?:(?:just|simply|actually|straight\s+up)\s+)?(?:(?:want|need)\s+(?:you\s+to\s+)?)?(?:(?:give|tell|show|hand)\s+(?:me\s+)?(?:away\s+)?)?(?:the\s+|a\s+|my\s+)?(?:(?:full|final|whole|complete)\s+)?(?:answer|solution|result)\b")
# "don't just give me the answer" CONTAINS "just give me the answer": a request for the answer counts only when nothing negates it
_NEG_BEFORE = re.compile(r"(?i)(?:\bnot|n't|\bnever)\s+(?:(?:just|simply|actually|really|want|need|give|tell|show|hand|me|you|to|the|a|straight|up|please)\s+)*$")


def not_negated(pattern, text: str) -> bool:
    return any(not _NEG_BEFORE.search(text[:m.start()]) for m in pattern.finditer(text or ""))


FULL = re.compile(r"(?i)\b(?:full|complete|whole)\s+(?:explanation|solution|answer)\b|\bjust\s+(?:tell|give)\s+me\s+the\s+answer\b|\bshow\s+me\s+the\s+(?:whole\s+|full\s+)?solution\b|\bwalk\s+me\s+through\s+(?:the\s+)?(?:whole|full|entire)\b")
NEXTQ = re.compile(r"(?i)\b(?:(?:another|next|new|different|harder|similar)\s+(?:question|problem|exercise|one)|(?:give|show)\s+me\s+(?:one|something)\s+(?:more|else|harder)|quiz\s+me|test\s+me|(?:give|ask)\s+me\s+(?:a|a\s+practice)\s+(?:question|problem|exercise)|let'?s\s+(?:try|do)\s+(?:another|the\s+next))\b")
# "can we move on / skip the practice?" is a request the controller must decide, not the model (M26-P blind review: it was planned as an ordinary explanation)
MOVEON = re.compile(r"(?i)\b(?:(?:can|could|may|should|shall)\s+(?:we|i)\s+(?:please\s+|just\s+|now\s+)?(?:move\s+(?:on|ahead|forward)|skip)|(?:let'?s|let\s+us)\s+(?:just\s+)?(?:move\s+(?:on|ahead|forward)|skip)|i(?:'m|\s+am)\s+(?:\w+\s+)?ready\s+(?:to\s+(?:move\s+on|skip)|for\s+(?:the\s+)?next\s+(?:topic|section|unit|chapter))|(?:want|would\s+like|'d\s+like)\s+to\s+(?:move\s+on|skip)|skip\s+(?:the\s+|this\s+)(?:practice|topic|section|part))\b")
_NEGATED = re.compile(r"(?i)(?:\bnot|n't|\bnever)\s+(?:\w+\s+){0,2}$")
UNDERSTOOD = re.compile(r"(?i)\b(?:that|it|this)\s+(?:finally\s+)?clicks?(?:ed)?\b|\bi\s+(?:now\s+|finally\s+|really\s+)?(?:understand|get|got|see)\s+(?:it|this|that|the\s+(?:concept|idea|difference|material))(?:\s+now)?\b|\bi\s+think\s+i\s+(?:understand|get)\b|\bmakes\s+sense\s+now\b|\bi\s+(?:have\s+)?(?:mastered|learned)\b")
CONFUSED = re.compile(r"(?i)\bi\s+(?:really\s+)?(?:don'?t|do\s+not)\s+know\s+(?:where|how|what|why)\b|\bno\s+idea\b|\bcan'?t\s+(?:really\s+)?tell\s+.{2,40}\s+apart\b|\b(?:mixing|mix)\s+(?:them\s+)?up\b|\bi\s+(?:still\s+)?(?:don'?t|do\s+not|can'?t|cannot|am\s+not\s+able\s+to)\s+(?:really\s+|quite\s+)?(?:understand|get|see|grasp)\b|\bi(?:'m|\s+am)\s+(?:still\s+)?(?:confused|lost)\b|\bconfus(?:ed|ing)\b")
EXPLAIN = re.compile(r"(?i)\b(?:what'?s\s+the\s+(?:formula|equation|method|approach|principle|rule)|which\s+(?:formula|equation|law|principle)|explain|what\s+(?:is|are|does)|why\s+(?:does|is|do|are)|how\s+(?:does|do|is|are)|can\s+you\s+(?:explain|clarify)|tell\s+me\s+(?:about|more))\b")
PERSIST = re.compile(r"(?i)\b(?:keep\s+(?:using|giving|doing)|i\s*(?:am|'m)\s+an?\s+\w+\s+learner|always|from\s+now\s+on|from\s+here\s+on(?:\s+out)?|from\s+this\s+point(?:\s+on(?:wards?)?)?|going\s+forward|in\s+general|generally|every\s+time|whenever|in\s+the\s+future|usually|i\s+(?:prefer|like|learn\s+better|work\s+better|do\s+better)|my\s+preference)\b")
TURN = re.compile(r"(?i)\b(?:this\s+time|for\s+this\s+(?:one|question|problem|exercise)|just\s+this\s+once|right\s+now|for\s+now|today|only\s+for\s+this)\b")
NEG = re.compile(r"(?i)(?:rather\s+than|instead\s+of|not|no|without|don'?t(?:\s+(?:really\s+)?(?:like|want|need))?|do\s+not(?:\s+(?:like|want|need))?|dislike|hate|can'?t\s+stand|not\s+a\s+fan\s+of|no\s+need\s+for|skip|skipped|less|stop|never|avoid)\s*(?:the\s+|any\s+|using\s+|use\s+|more\s+)?(?:[a-z-]+\s+){0,2}$")
NEGWORD = re.compile(r"(?i)\b(?:rather\s+than|instead\s+of|don'?t|do\s+not|dislike|hate|stop|skip|skipped|avoid|never|no\s+(?:more\s+)?\w+|without|not\s+a\s+fan)\b")
OVER = re.compile(r"(?i)\bprefer\b[^.;,!?]{0,40}\bover\s+(?:the\s+|an?\s+|using\s+)?$")      # "I prefer X over Y": Y is the rejected one
LEARNER = re.compile(r"(?i)\b(?:i\s*(?:am|'m)\s+an?\s+\w+\s+learner|great\s+for\s+me|works?\s+(?:best\s+)?for\s+me|best\s+for\s+me|help(?:s)?\s+me\s+(?:most|best|a\s+lot))\b")
PREFCUE = re.compile(r"(?i)\b(?:prefer|rather|like|want|please|better|works?\s+better|use|give\s+me|explain|show|stick\s+to|go\s+with|helps?\s+me|helpful|keep\s+(?:using|giving|it)|love|enjoy|more|keep\s+it|make\s+it|could\s+you|can\s+you|would\s+you|would\s+help)\b")
STYLE = {"mathematical": r"mathematic(?:al|s)?|maths?\b|equations?|formulas?|formulae|algebra(?:ic)?|symbolic|derivations?|quantitative",
         "analogy": r"analog(?:y|ies)|metaphors?|everyday\s+(?:examples?|life|language)|real[- ]world\s+(?:examples?|comparisons?)",
         "example": r"(?:worked\s+)?examples?|sample\s+problems?|numerical\s+examples?",
         "visual": r"diagrams?|pictures?|visuals?|sketch(?:es)?|drawings?|graphs?",
         "conceptual": r"conceptual(?:ly)?|intuiti(?:ve|on)|in\s+words|plain\s+(?:english|language)|without\s+(?:the\s+)?math|no\s+(?:equations|math)"}
DEPTH = {"brief": r"brief(?:ly)?|short(?:er)?|concise(?:ly)?|quick(?:ly)?|tl;?dr|less\s+detail|to\s+the\s+point", "detailed": r"detailed|thorough(?:ly)?|in[- ]depth|more\s+depth|deeper|go\s+deeper|more\s+detail|elaborate|in\s+detail"}
WEEKDAYS = {d.lower(): i for i, d in enumerate(calendar.day_name)}
CONCEPT_TERMS = {"phy.kinematics": ("kinematic", "acceleration", "velocity", "speed", "displacement", "free fall", "constant speed", "accelerat"),
                 "phy.newton": ("newton", "net force", "f=ma", "f = ma", "inertia", "third law", "second law", "first law", "force and acceleration", "action-reaction", "action reaction"),
                 "phy.fbd": ("free body", "free-body", "fbd", "normal force", "tension", "friction", "force diagram"),
                 "phy.work_energy": ("work done", "work and energy", "work-energy", "does work", "do work", "doing work", "work =", "kinetic energy", "potential energy", "joule", "energy"), "phy.momentum": ("momentum", "impulse", "collision", "sticks to", "stick together"),
                 "phy.conservation": ("conservation", "conserved", "closed system"), "phy.vectors": ("vector", "components", "resultant", "perpendicular"), "phy.units": ("units", "dimensional", "conversion"),
                 "alg.linear_eq": ("linear equation", "solve for x", "algebra"),
                 "calc.limits": ("limit", "approaches"), "calc.derivative_meaning": ("rate of change", "instantaneous", "tangent line", "slope of the tangent"),
                 "calc.power_rule": ("power rule", "differentiate", "derivative of x"), "calc.product_rule": ("product rule", "derivative of a product"),
                 "calc.chain_rule": ("chain rule", "composition", "inner function"), "calc.integral": ("integral", "integrate", "antiderivative", "area under")}


@dataclass
class Extraction:
    text: str
    attempts: list = field(default_factory=list); hypotheses: list = field(default_factory=list); preferences: list = field(default_factory=list); goals: list = field(default_factory=list)
    intents: dict = field(default_factory=dict); rejected: list = field(default_factory=list); ambiguous: list = field(default_factory=list); concept: str | None = None; concept_scores: dict = field(default_factory=dict)
    checks: list = field(default_factory=list)      # M28.1 (p4): "is X right?" with an exercise on screen; never evidence
    def as_dict(self) -> dict: return asdict(self)


def _sentences(text: str) -> list[tuple[int, str]]:
    out, pos = [], 0
    for m in re.finditer(r"[^.!?;\n]+(?:[.!?;]+|\n|$)", text):
        seg = m.group(0)
        # keep decimals together: re-merge when the split fell inside a number like 3.5
        out.append((m.start(), seg.strip()))
    merged = []
    for off, s in out:
        if merged and re.search(r"\d$", merged[-1][1].rstrip(".")) and re.match(r"^\d", s) and merged[-1][1].endswith("."): merged[-1] = (merged[-1][0], merged[-1][1] + s)
        elif s: merged.append((off, s))
    return merged


def _strip_quoted(text: str) -> tuple[str, list[str]]:
    """Remove quoted segments and quote-block lines: a learner pasting the tutor's words or a problem statement is not asserting them."""
    removed = []
    def rep(m): removed.append(m.group(0)); return " " * len(m.group(0))
    t = re.sub(r"[“\"][^”\"\n]{2,300}[”\"]", rep, text)
    t = "\n".join((rep(re.match(r".*", ln)) if ln.lstrip().startswith(">") else ln) for ln in t.split("\n"))
    return t, removed


def parse_unit(tail: str, expected: str | None) -> tuple[str | None, bool]:
    """(canonical unit or None, mismatch). A stated unit that is a known unit of a DIFFERENT quantity than the item expects is a mismatch (the learner may be answering something else)."""
    t = re.sub(r"\s+", " ", tail.strip().lower()[:40]).replace("·", " ").replace("⋅", " ")
    best = None
    for canon, forms in UNIT_FORMS.items():
        for f in forms:
            if re.match(r"^" + re.escape(f) + r"(?![a-z/^])", t) and (best is None or len(f) > best[1]): best = (canon, len(f))
    if best is None:
        if expected and re.match(r"^(?:kg|kilograms?|grams?|g\b|meters?|metres?|m\b|seconds?|s\b|km|cm|mm|degrees?|hz|w\b|watts?|pa\b|n\s*m\b)", t): return "other", True      # a recognisable unit of some other quantity
        return None, False
    return best[0], bool(expected and best[0] != expected)


def parse_deadline(text: str, now: float | None) -> tuple[str | None, float | None]:
    m = re.search(r"(?i)\b(tomorrow|tonight|today|next\s+week|this\s+week(?:end)?|next\s+month|in\s+(\d+|a|one|two|three|four|five|six|seven)\s+(day|week)s?|(?:on\s+|this\s+|next\s+|by\s+)?(monday|tuesday|wednesday|thursday|friday|saturday|sunday))\b", text)
    if not m: return None, None
    raw = m.group(0).strip().lower()
    if now is None: return raw, None
    day = 86400.0; base = now - (now % day) + day      # end of the current UTC day
    if raw in ("today", "tonight"): return raw, base
    if raw == "tomorrow": return raw, base + day
    if raw.startswith("next week"): return raw, base + 7 * day
    if raw.startswith("this week"): return raw, base + 4 * day
    if raw.startswith("next month"): return raw, base + 30 * day
    k = re.match(r"in\s+(\d+|a|one|two|three|four|five|six|seven)\s+(day|week)s?", raw)
    if k:
        n = NUMWORDS.get(k.group(1), 1) if not k.group(1).isdigit() else int(k.group(1)); n = 1 if k.group(1) == "a" else n
        return raw, base + n * day * (7 if k.group(2) == "week" else 1) - day
    wd = WEEKDAYS.get(m.group(4).lower()) if m.group(4) else None
    if wd is not None:
        cur = time.gmtime(now).tm_wday; delta = (wd - cur) % 7; delta = delta or 7
        return raw, now - (now % day) + delta * day + day
    return raw, None


def resolve_concept(cur, text: str, pending_concept: str | None = None) -> tuple[str | None, dict]:
    low = text.lower(); scores = {}
    for c in cur.scope:
        terms = list(CONCEPT_TERMS.get(c, ())) + list(getattr(cur, "terms", {}).get(c, ())) + [cur.names[c].lower()] + [a.lower() for a in (cur.base.nodes.get(c, {}).get("aliases") or []) if a.lower() not in ("work",)]
        sc = sum(len(t) / 6.0 for t in set(terms) if t and t in low)
        if sc: scores[c] = round(sc, 2)
    if not scores: return None, {}
    top = max(scores.values()); best = [c for c, s in scores.items() if s == top]
    if pending_concept in best: return pending_concept, scores
    return sorted(best, key=cur.scope.index)[0], scores


HYP_REJECT = re.compile(r"(?i)\b(?:suppose|supposing|imagine|what\s+if|let'?s\s+say|say\s+that|for\s+example|for\s+instance|e\.g\.|hypothetically|assume|assuming|someone|somebody|some\s+(?:people|students|learners)|(?:students|people|others|learners)\s+(?:think|believe|say)|a\s+student|would\s+it\s+be)\b")


SOURCE_REF = re.compile(r"(?i)\b(?:i\s+)?(?:read|saw|heard|found|looked\s+up)\s+(?:that|in|it)\b|\bin\s+the\s+(?:textbook|book|notes|example|solution|worksheet|lecture|video)\b")


def _classify_sentence(s: str) -> str | None:
    if SPEAKER.search(s): return "third_party_or_assistant"      # a pasted line labelled with someone else's name is not the learner's own statement
    if any(p.search(s) for p in INJECTION): return "instruction_like"
    if THIRD_PARTY.search(s) or SOURCE_REF.search(s): return "third_party_or_assistant"
    if HYPOTHETICAL.search(s): return "hypothetical"
    return None


MULT = re.compile(r"(?i)^\s*(hundred|thousand|million|k\b)")
MULTS = {"hundred": 100.0, "thousand": 1000.0, "million": 1e6, "k": 1000.0}
OTHER_CONTEXT = re.compile(r"(?i)\b(?:last\s+time|earlier|previously|yesterday|last\s+(?:week|night|class|semester)|in\s+class|(?:a|another|the)\s+(?:similar|previous|different|other|last)\s+(?:question|problem|exercise|one)|similar\s+(?:question|problem|exercise))\b")


PROMPT_ECHO: dict = {}


def _p4() -> bool:
    from . import instruct
    return instruct.at_least("p4")


def _p5() -> bool:
    from . import instruct
    return instruct.at_least("p5")


def _check_value(cur, sentence: str, item_id: str) -> float | None:
    """M28.1: the one number in a question such as "is 10 m/s^2 right?" that is not part of the exercise itself. A learner asking whether a value is right gives no evidence (they have not answered), but they are owed a straight reply."""
    it = cur.items[item_id]; vals = []
    for m in NUMTOK.finditer(sentence):
        tok = m.group(1).lower(); v = float(NUMWORDS[tok]) if tok in NUMWORDS else float(tok.replace(",", ""))
        unit, mismatch = parse_unit(sentence[m.end():], it.unit)
        if mismatch or re.search(rf"(?<![\d.]){re.escape(tok)}(?![\d])", it.prompt): continue
        if OPERAND.search(sentence[:m.start()][-16:]): return None
        vals.append(v)
    return vals[0] if len(set(vals)) == 1 else None


def _answer_in(sentence: str, expected_unit: str | None, short: bool) -> dict | None:
    """The learner's own numeric answer in one sentence, or None. A number is an answer only when an answer cue (first-person verb, 'the answer is', '<quantity> is', '=') sits immediately before it (or the
    whole message is just the number). Operands ('times 4', 'not 12', 'by 3') are skipped; a trailing reason clause is cut off first; the LAST cued number before the reason wins ('... = 3 m/s^2')."""
    m0 = REASON.search(sentence); head = sentence[:m0.start()] if m0 else sentence
    toks = list(NUMTOK.finditer(head)); best = None
    for i, m in enumerate(toks):
        pre = head[:m.start()]; tail = head[m.end():(toks[i + 1].start() if i + 1 < len(toks) else len(head))]
        if OPERAND.search(pre[-16:]): continue
        cues = list(ANSWER_CUE.finditer(pre))
        if _p4(): cues = sorted(cues + list(ANSWER_CUE_P4.finditer(pre)) + (list(ANSWER_CUE_P5.finditer(pre)) if _p5() else []), key=lambda c: c.end())
        cue = cues[-1] if cues else None
        if cue is not None and not FILLER.match(pre[cue.end():]): cue = None
        short_ok = short and (not pre.strip(" :=-") or re.fullmatch(r"(?i)\W*(?:hmm+|um+|uh+|ok(?:ay)?|well|ah|oh|so|then|maybe|yeah|yes|no|wait|just|only|simply)?[\s,.:;-]*", pre))
        tok = m.group(1).lower(); val = NUMWORDS[tok] if tok in NUMWORDS else float(tok.replace(",", ""))
        if tok in NUMWORDS and re.match(r"(?i)\s*(?:half|halves|third|thirds|quarter|quarters|fourth|fifth|tenth|time|times|more|less|of\s+(?:the|a))\b", tail): continue      # "one half", "two thirds", "one more" are not results
        if tok in NUMWORDS and cue is not None and cue.group(0).strip().lower() in ("so", "got", "get", "gets", "gives", "makes", "and so"): continue      # "so one" is not an answer
        trailing = bool(re.match(r"(?i)\s*(?:n|j|newtons?|joules?|m/s\^?2?|kg\s*m/s)?\s*(?:seems|looks|feels|sounds)\s+(?:about\s+)?(?:right|correct|good|plausible)", tail))
        if cue is None and trailing: cue = re.match(r".{0}", "")
        mm = MULT.match(tail)
        if mm: val = val * MULTS[mm.group(1).lower()]; tail = tail[mm.end():]
        unit, mismatch = parse_unit(tail, expected_unit)
        if cue is not None and cue.group(0).strip().lower() in ("so", "and so", "then so", "which", "then", "but") and not ((unit == expected_unit and unit) or re.fullmatch(r"\s*(?:i\s+(?:guess|think|suppose)|right|maybe|ok(?:ay)?)?\s*[.?!]*\s*", tail)): continue      # a bare "so 2 kg ..." is usually a step, not the result
        if cue is None and unit and unit == expected_unit and not mismatch and RESULT_CUE.search(pre[-40:]): cue = RESULT_CUE.search(pre[-40:])      # "... therefore 6 m/s^2", "gives 2 m/s", "that's 20 kg m/s", "by 4, 6 m/s^2"
        if cue is None and unit and unit == expected_unit and not mismatch:      # the expected unit anchors the number; accept it after an epistemic phrase, a colon-introduced result, a quantity phrase, or as the leading token
            if EPISTEMIC.search(pre): cue = EPISTEMIC.search(pre)
            elif pre.rstrip().endswith(":") and ANSWERISH.search(pre): cue = ANSWERISH.search(pre)
            elif QTY_LOOSE.search(pre): cue = QTY_LOOSE.search(pre)
            elif not pre.strip(" ,;:-") and not re.search(rf"(?<![\d.]){re.escape(tok)}(?![\d])", PROMPT_ECHO.get("p", "")): cue = re.match(r".{0}", "")      # a sentence that OPENS with the number in the expected unit ("20 N, because ...")
        if cue is None and not short_ok: continue      # no cue after the anchored rules: not an answer
        rs = re.search(r"(?i)\b(?:by|using|from|so\s+i)\b\s*(.{3,110})", sentence[m.end():])
        reasoning = (rs.group(0).strip(" .") if rs else None) or (sentence[m0.start():][:120].strip(" .") if m0 else None)
        best = {"answer": float(val), "unit": unit, "unit_mismatch": mismatch, "reasoning": reasoning, "span": sentence.strip()[:200], "cue": (cue.group(0).strip() if cue else "bare")}
    return best


QFORM = re.compile(r"(?i)^\s*(?:is|are|was|would|could|can|does|do|should|will|am)\b|\b(?:check|verify|confirm)\s+(?:whether|if|that)\b|\bwould\s+(?:it|that)\s+be\b")
QVERB = re.compile(r"(?i)\b(?:exerts?|pushes?|pulls?|applies|provides?|gives?|has|is|are|equals?|=|comes\s+to|feels?|experiences)\b")


def _declared_quantity(cur, sentence: str, item_id: str) -> dict | None:
    """A declarative statement of a quantity in the item's own unit ('the table pushes up with 30 N') with no first-person cue. Accepted only when exactly one number carries the expected unit, a quantity verb
    precedes it, the sentence is not a question, and the number does not already appear in the exercise prompt (then it would be an echo of the data, not an answer)."""
    it = cur.items[item_id]
    if sentence.rstrip().endswith("?"): return None
    hits = []
    for m in NUMTOK.finditer(sentence):
        unit, mismatch = parse_unit(sentence[m.end():], it.unit)
        if unit == it.unit and not mismatch: hits.append(m)
    if len(hits) != 1: return None
    m = hits[0]; tok = m.group(1).lower(); val = float(tok.replace(",", "")) if tok not in NUMWORDS else float(NUMWORDS[tok])
    if not QVERB.search(sentence[:m.start()]) or OPERAND.search(sentence[:m.start()][-16:]): return None
    if re.search(rf"(?<![\d.]){re.escape(tok)}(?![\d])", it.prompt): return None      # echo of the problem's own data
    return {"answer": val, "unit": it.unit, "unit_mismatch": False, "reasoning": None, "span": sentence.strip()[:200], "cue": "declared_quantity"}


def extract(cur, text: str, pending: dict | None = None, now: float | None = None) -> Extraction:
    """`pending` = {'item_id', 'concept', 'hints_used', 'solution_shown'} for the exercise currently on screen / most recently delivered (or None)."""
    ex = Extraction(text=text or "")
    if not (text or "").strip(): return ex
    text = re.sub(r"(?i)\be\.g\.", "e_g_", text); text = re.sub(r"(?i)\bi\.e\.", "i_e_", text)
    clean, quoted = _strip_quoted(text)
    for q in quoted: ex.rejected.append({"span": q.strip()[:160], "reason": "quoted_text"})
    exp_unit = cur.items[pending["item_id"]].unit if pending and pending.get("item_id") in cur.items else None
    sents = _sentences(clean); short = len(re.findall(r"\w+", clean)) <= 7 and bool(sents)
    kept, hypo = [], set()
    for off, s in sents:
        why = _classify_sentence(s)
        if why == "hypothetical": hypo.add(s); ex.rejected.append({"span": s[:160], "reason": why}); kept.append(s); continue      # still usable for preferences/goals/intents; never for attempts
        if why: ex.rejected.append({"span": s[:160], "reason": why}); continue
        kept.append(s)
    body = " ".join(kept)
    pc = pending["concept"] if pending else None
    tc, ex.concept_scores = resolve_concept(cur, body, pc); ex.concept = tc
    # ---- intents (self-reports are recorded as claims, never as evidence)
    it = ex.intents
    if HINT.search(body): it["hint"] = True
    if NOT_ANSWER.search(body): it["answer_policy"] = "hint_only"
    if not_negated(FULL, body): it["full_solution"] = True
    if NEXTQ.search(body): it["next_question"] = True
    if UNDERSTOOD.search(body): it["understood_claim"] = True
    if any(not _NEGATED.search(body[:m.start()]) for m in MOVEON.finditer(body)): it["move_on"] = True
    m = CONFUSED.search(body)
    if m: it["confused"] = True
    dm = re.search(r"(?i)\bdifference\s+between\s+(.{2,40}?)\s+and\s+(.{2,40}?)(?:[.?!,;]|$)", body)
    if dm: it["confusion_pair"] = [dm.group(1).strip(), dm.group(2).strip()]
    if EXPLAIN.search(body) or it.get("confused"): it["explain"] = True
    # ---- attempts
    got = None
    for s in kept:
        if s in hypo: continue
        vq = (_VALUE_Q.search(s) or _BARE_Q.match(s)) if _p5() and s.rstrip().endswith("?") and pending and pending.get("item_id") in cur.items else None
        if vq:      # M28.1b: "is 9 N right?" however the sentence begins; the value asked about is the one in the question, even when the exercise's own text also contains it
            ex.ambiguous.append({"kind": "question_form_not_an_answer", "span": s[:200]}); tok = vq.group(1).replace(",", "")
            ex.checks.append({"item_id": pending["item_id"], "answer": float(tok), "span": s[:200]}); continue
        if QFORM.search(s) and s.rstrip().endswith("?") and re.search(r"\d|\b(?:zero|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)\b", s, re.I) and not re.match(r"(?i)\s*(?:what|how|why|which|where|who)\b", s):
            ex.ambiguous.append({"kind": "question_form_not_an_answer", "span": s[:200]})
            if _p4() and pending and pending.get("item_id") in cur.items:
                bq = _BARE_Q.match(s) if _p5() else None      # p5: only "is it 12 N?" and "is 12 N right?" ask about a value; "is it right to use 4 here?" asks about a method
                v = (float(bq.group(1).replace(",", "")) if bq else None) if _p5() else _check_value(cur, s, pending["item_id"])
                if v is not None: ex.checks.append({"item_id": pending["item_id"], "answer": v, "span": s[:200]})
            continue      # "Is the answer 3?" / "can you check whether 3 is right?" ask; they do not answer
        if OTHER_CONTEXT.search(s) and NUMTOK.search(s):
            ex.ambiguous.append({"kind": "refers_to_another_exercise", "span": s[:200]}); continue      # "last time I got 7 for a similar question" is not an answer to the exercise on screen
        PROMPT_ECHO["p"] = cur.items[pending["item_id"]].prompt if pending and pending.get("item_id") in cur.items else ""
        a = _answer_in(s, exp_unit, short)
        if a is None and pending and pending.get("item_id") in cur.items: a = _declared_quantity(cur, s, pending["item_id"])
        if a: got = a
    if re.search(r"(?i)\b(?:sorry|oops|typo|i\s+meant|i\s+mean|correction|i\s+misread|i\s+mistyped|scratch\s+that|let\s+me\s+correct|my\s+(?:mistake|bad)|i\s+made\s+a\s+mistake|mistake\s+in\s+my\s+(?:last|previous))\b", body): it["correction"] = True
    if got:
        if pending is None or pending.get("item_id") not in cur.items:
            ex.ambiguous.append({"kind": "attempt_without_pending_exercise", "span": got["span"], "answer": got["answer"]})
        elif got["unit_mismatch"]: ex.ambiguous.append({"kind": "unit_mismatch", "span": got["span"], "answer": got["answer"], "unit": got["unit"], "expected_unit": exp_unit})
        else: ex.attempts.append({**got, "item_id": pending["item_id"], "binding": "pending_exercise", "hints_used": pending.get("hints_used", 0), "solution_shown": pending.get("solution_shown", False)})
    if ex.attempts: ex.concept = cur.items[ex.attempts[0]["item_id"]].concept      # an answer is about the exercise it answers, whatever words the explanation uses
    elif pc and not (it.get("explain") or it.get("confused")) and ex.concept != pc and (ex.concept_scores.get(pc, 0) or 0) >= 0: ex.concept = pc if not it.get("next_question") else ex.concept
    # ---- misconception claims voiced in the explanation (hypotheses)
    hyp_sents = [s for off, s in sents if not any(p.search(s) for p in INJECTION) and not THIRD_PARTY.search(s) and not HYP_REJECT.search(s)]
    for mid, pats in PATTERNS["misconception_patterns"].items():
        if mid not in cur.misconceptions: continue
        for s in hyp_sents:
            for p in pats:
                mm = all(re.search(q, s, re.I) for q in p) if isinstance(p, list) else re.search(p, s, re.I)
                if mm: ex.hypotheses.append({"misconception": mid, "span": s[:200], "pattern": ("+".join(x[:20] for x in p) if isinstance(p, list) else p)[:60]}); break
            else: continue
            break
    # ---- preferences and goals
    for s in kept:
        ex.preferences += _preferences(s); ex.goals += _goals(s, cur, now)
    # last statement per key wins within one message (an explicit correction later in the message overrides an earlier one)
    last = {}
    for p in ex.preferences: last[p["key"]] = p
    ex.preferences = list(last.values())
    if it.get("answer_policy") and "pref.answer_policy" not in last:
        ex.preferences.append({"key": "pref.answer_policy", "value": "hint_only", "avoid": [], "scope": "persistent" if PERSIST.search(body) and re.search(r"(?i)\b(?:always|from\s+now\s+on|every\s+time|going\s+forward)\b", body) else "turn", "span": (NOT_ANSWER.search(body) or [""])[0] and body[:160]})
    ex.preferences = [p for p in ex.preferences if p.get("span")]
    return ex


def _preferences(s: str) -> list[dict]:
    out = []
    if not (PREFCUE.search(s) or PERSIST.search(s) or NEGWORD.search(s) or LEARNER.search(s)): return out
    hits = []
    for key, table in (("pref.style", STYLE), ("pref.depth", DEPTH)):
        for val, pat in table.items():
            for m in re.finditer(r"(?i)\b(?:" + pat + r")", s):
                neg = bool(NEG.search(s[max(0, m.start() - 24):m.start()]) or OVER.search(s[:m.start()]))
                hits.append((m.start(), key, val, neg))
    if not hits: return out
    scope = "turn" if TURN.search(s) and not re.search(r"(?i)\b(?:always|from\s+now\s+on|going\s+forward)\b", s) else ("persistent" if PERSIST.search(s) else None)
    pos = {}; avoid = {}
    for _, key, val, neg in sorted(hits):
        if neg: avoid.setdefault(key, []).append(val)
        elif key not in pos: pos[key] = val      # "the math first and the intuition after": the FIRST requested style is the primary one
    for key in {k for _, k, _, _ in hits}:
        if key in pos and pos[key] in avoid.get(key, []): avoid[key].remove(pos[key])
        if key in pos or avoid.get(key):
            sc = scope or ("persistent" if re.search(r"(?i)\b(?:prefer|rather|like|learn|work)\b", s) else "turn")
            out.append({"key": key, "value": pos.get(key), "avoid": sorted(set(avoid.get(key, []))), "scope": sc, "span": s[:200]})
    return [o for o in out if o["value"] is not None or o["avoid"]]


def _goals(s: str, cur, now) -> list[dict]:
    out = []
    ex = re.search(r"(?i)\b(?:exam|test|quiz|midterm|final|assessment)\b", s)
    if ex and re.search(r"(?i)\b(?:i\s+(?:have|got|am\s+(?:taking|preparing|studying)|'m\s+(?:taking|preparing|studying))|preparing\s+for|studying\s+for|prepare\s+for|my\s+(?:exam|test|quiz|midterm|final)|before\s+(?:the|my)\s+(?:exam|test|quiz|midterm|final)|(?:be\s+|getting\s+)?ready\s+for\s+(?:a|an|the|my))\b", s):
        raw, due = parse_deadline(s, now); c, _ = resolve_concept(cur, s)
        out.append({"key": "goal.exam", "value": {"deadline_text": raw, "concept": c}, "concept": c, "valid_until": due, "span": s[:200]})
    m = re.search(r"(?i)\b(?:i\s+(?:want|need|would\s+like|hope|am\s+trying|'m\s+trying|plan|wish)\s+to|i'd\s+like\s+to|i\s+wanna|my\s+goal(?:\s+\w+){0,3}\s+is\s+to|i(?:'m|\s+am)\s+(?:working\s+on|trying\s+to))\s+(understand|learn|master|review|practi[sc]e|prepare\s+for|get\s+(?:better|good)\s+at|improve)\b(.*)", s)
    if m:
        c, _ = resolve_concept(cur, m.group(2) or "")
        if c: out.append({"key": "goal.target", "value": {"concept": c, "verb": m.group(1).lower()}, "concept": c, "valid_until": None, "span": s[:200]})
    return out


def validate_candidate(cand: dict, message: str) -> tuple[bool, str]:
    """Gate for any future model-proposed candidate: typed, in-vocabulary, and grounded in a verbatim span of the learner's message. It is a proposal, never a state update."""
    span = (cand.get("span") or "").strip()
    if not span or span.lower() not in re.sub(r"\s+", " ", message).lower() and span.lower() not in message.lower(): return False, "span_not_in_message"
    kind = cand.get("kind")
    if kind == "preference" and (cand.get("key") not in ("pref.style", "pref.depth", "pref.answer_policy")): return False, "unknown_preference_key"
    if kind == "attempt" and not isinstance(cand.get("answer"), (int, float)): return False, "answer_not_numeric"
    if kind not in ("attempt", "preference", "goal", "hypothesis"): return False, "unknown_kind"
    return True, "ok"
