"""M27 experiment A (academic grounding): K0 (M26 context) vs K1 (flat textbook retrieval) vs K2 (K1 + prerequisite slot).

All questions are project-authored (evidence class C) except the SciBench-free design: no benchmark text is used here, so nothing can leak between the library and the test.
Labels were written from the textbooks' tables of contents BEFORE any retrieval was run:
  sec    regex over 'source:section title' of passages that would count as relevant evidence (independent of the curriculum graph)
  pre    for prerequisite cases, the sections of the EARLIER idea the student is actually missing (judged from the question, not read off the graph)
  facts  regexes that a correct answer must ALL match; num = the correct number (2% tolerance)"""
from __future__ import annotations
import re

from . import m26i

ARMS = ("k0", "k1", "k2")


def C(cid, group, course, concept, message, sec=None, facts=(), num=None, pre=None):
    return {"cid": cid, "group": group, "course": course, "concept": concept, "message": message, "sec": sec, "facts": list(facts), "num": num, "pre": pre}


DEFINITIONS = [
    C("def-01", "definition", "phys101", "phy.momentum", "What exactly is momentum, and why do physicists care about it?", r"lm:(?:Momentum|A conserved quantity|Generalization of the momentum|Momentum compared)", [r"mass[^.]{0,60}velocity|velocity[^.]{0,60}mass|m\s*v\b|m\\?\s*\\?cdot\s*v"]),
    C("def-02", "definition", "phys101", "phy.work_energy", "In physics, what does it mean for a force to do work?", r"lm:(?:The concept of work|Calculating work|No work is done|Positive and negative work)", [r"energy", r"distance|displacement|moves?|motion"]),
    C("def-03", "definition", "phys101", "phy.newton", "State Newton's third law and give the one thing students usually get wrong about it.", r"lm:(?:Newton's third law|A mnemonic)", [r"equal", r"opposite", r"different (?:object|bod)|two (?:different )?(?:object|bod)|act(?:s)? on different|each other"]),
    C("def-04", "definition", "phys101", "phy.kinematics", "What is the difference between velocity and acceleration?", r"lm:(?:Definition of acceleration|Positive and negative acceleration|Motion with changing velocity|The acceleration vector|The velocity vector|Physical effects relate)", [r"rate[^.]{0,40}(?:change|velocity)|change[^.]{0,30}velocity", r"position|displacement|speed[^.]{0,30}direction"]),
    C("def-05", "definition", "phys101", "phy.fbd", "What is a normal force?", r"lm:(?:Normal forces|Classification and behavior|Analysis of forces)", [r"perpendicular", r"surface|contact"]),
    C("def-06", "definition", "phys101", "phy.vectors", "How is a vector different from a scalar?", r"lm:(?:Vector notation|Drawing vectors|Calculations with magnitude|Vectors and motion|Rotational invariance)", [r"direction", r"magnitude|size"]),
    C("def-07", "definition", "phys101", "phy.newton", "What's the difference between mass and weight?", r"lm:(?:The relationship between mass and weight|Weight|Ambiguities due to gravity)", [r"gravit", r"force", r"kg|kilogram|inertia|amount of matter|resist"]),
    C("def-08", "definition", "calc101", "calc.limits", "What does it mean to say a function has a limit L as x approaches a?", r"fund:(?:The definition of the limit|An informal definition|The formal)", [r"close|approach|near"]),
    C("def-09", "definition", "calc101", "calc.derivative_meaning", "What does the derivative of a function actually measure?", r"fund:(?:An informal definition of the derivative|The derivative of a function|The definition of the derivative|Locality)", [r"rate of change|slope|how (?:fast|quickly)[^.]{0,40}chang"]),
    C("def-10", "definition", "calc101", "calc.integral", "What is an antiderivative?", r"fund:(?:Antiderivatives|Leibniz notation for the indefinite|Using the fundamental|Avoiding the Riemann)", [r"derivative|differentiat"]),
    C("def-11", "definition", "calc101", "calc.integral", "What does the fundamental theorem of calculus say?", r"fund:(?:What the fundamental theorem|A connection between|A pseudo-proof|Proof of the fundamental|A second version|Avoiding the Riemann)", [r"integral", r"antiderivative|derivative"]),
    C("def-12", "definition", "calc101", "calc.limits", "What does it mean for a function to be continuous at a point?", r"fund:(?:Continuity|The intermediate value|More about differentiability)", [r"limit", r"value|equals|defined"]),
    C("def-13", "definition", "phys101", "phy.work_energy", "What is kinetic energy and what is its formula?", r"lm:(?:Kinetic energy|Why kinetic energy|A numerical scale of energy|All energy)", [r"motion|moving", r"1\s*/\s*2|\\frac\{1\}\{2\}|½|one[- ]half|0\.5", r"v\^\{?2|v²|squared"]),
    C("def-14", "definition", "calc101", "calc.derivative_meaning", "What is implicit differentiation?", r"fund:(?:Implicit differentiation|Implicit functions|An example involving addition|An example with multiplication|Reduced to differentiation)", [r"both sides|each side", r"chain rule|function of x|dy/dx|y'"]),
]

CONCEPTUAL = [
    C("con-01", "conceptual", "phys101", "phy.newton", "A car moves at constant velocity on a straight road. What is the net force on it, and why?", r"lm:(?:Newton's first law|Newton's second law|We need only explain|A force is the direct cause|More than one force)", [r"zero|no net force", r"constant velocity|no acceleration|not accelerat|zero acceleration|acceleration (?:is )?(?:zero|0)"]),
    C("con-02", "conceptual", "phys101", "phy.newton", "A truck hits a mosquito. Which one feels the bigger force?", r"lm:(?:Newton's third law|A mnemonic|Does Newton's third law)", [r"same|equal"]),
    C("con-03", "conceptual", "phys101", "phy.fbd", "When I swing a ball on a string in a circle, is there a force pushing it outward?", r"lm:(?:Circular motion does not produce an outward|Only an inward force|Circular motion does not persist|In uniform circular motion|Uniform circular motion)", [r"\bno\b|not (?:a )?real|there isn'?t|fictitious", r"inward|toward (?:the )?cent|centripetal"]),
    C("con-04", "conceptual", "phys101", "phy.work_energy", "I carry a heavy box across a room at constant height and speed. Does the upward force from my arms do work on it?", r"lm:(?:A force perpendicular|No work is done|The concept of work|Calculating work|Forces at other angles)", [r"\bno\b|zero work|does(?:n'?t| not) do (?:any )?work|no work", r"perpendicular|90|right angle|direction of (?:the )?(?:motion|movement|displacement)|vertical"]),
    C("con-05", "conceptual", "phys101", "phy.momentum", "Two carts collide and stick together. Is kinetic energy conserved? What about momentum?", r"lm:(?:Totally inelastic|Collisions in one dimension|Momentum compared)", [r"momentum[^.]{0,40}(?:is |remains )?conserved|conserv[^.]{0,30}momentum", r"kinetic energy[^.]{0,60}(?:not|isn'?t|lost|converted|decreas)|(?:not|isn'?t)[^.]{0,30}kinetic energy|(?:lost|converted)[^.]{0,30}heat"]),
    C("con-06", "conceptual", "phys101", "phy.kinematics", "Do heavier objects fall faster than lighter ones if there is no air?", r"lm:(?:The motion of falling objects|A contradiction in Aristotle|How the speed of a falling|What is gravity)", [r"\bno\b|same (?:rate|acceleration|speed|time)", r"air|vacuum|mass|weight"]),
    C("con-07", "conceptual", "phys101", "phy.newton", "Astronauts in orbit look weightless. Is gravity zero up there?", r"lm:(?:Apparent weightlessness|Newton's law of gravity|The forces between heavenly)", [r"\bno\b|not zero|still", r"fall|free[- ]?fall|orbit"]),
    C("con-08", "conceptual", "phys101", "phy.vectors", "Can two forces of 3 N and 4 N ever add up to only 1 N? When?", r"lm:(?:Graphical addition|Addition of vectors|Calculations with magnitude|More than one force|Positive and negative signs)", [r"\byes\b|opposite", r"direction"]),
    C("con-09", "conceptual", "calc101", "calc.limits", "If a function isn't defined at x = 2, can it still have a limit there?", r"fund:(?:The definition of the limit|An informal definition|Rational functions that give|When limits fail|Left and right)", [r"\byes\b|can still|it can", r"approach|near|close"]),
    C("con-10", "conceptual", "calc101", "calc.derivative_meaning", "Is every continuous function differentiable?", r"fund:(?:More about differentiability|Continuity|Continuity and differentiability)", [r"\bno\b|not necessarily|not every"]),
    C("con-11", "conceptual", "calc101", "calc.product_rule", "Why isn't the derivative of a product just the product of the derivatives?", r"fund:(?:The product rule)", [r"u'\s*v\s*\+\s*u\s*v'|f'\s*g\s*\+\s*f\s*g'|both|two (?:parts|terms|ways)|each (?:factor|function)|plus"]),
    C("con-12", "conceptual", "calc101", "calc.derivative_meaning", "If the derivative of f is zero at a point, must that point be a maximum or minimum?", r"fund:(?:Extrema|Zero derivative at the extremum|Optimization|Geometrical interpretation)", [r"\bno\b|not necessarily|need not"]),
    C("con-13", "conceptual", "calc101", "calc.integral", "Why do we add + C to an indefinite integral?", r"fund:(?:Antiderivatives|Leibniz notation for the indefinite|Two ways of checking|Using the fundamental|A function defined)", [r"constant", r"derivative[^.]{0,30}(?:zero|0)|differentiat|disappear|vanish"]),
    C("con-14", "conceptual", "calc101", "calc.limits", "When can I not use L'Hopital's rule?", r"fund:(?:L'H|Fancier versions|Multiple applications|The indeterminate form|Why 1/0|Indeterminate forms)", [r"0\s*/\s*0|∞\s*/\s*∞|indeterminate|infinity"]),
]

PROBLEMS = [
    C("num-01", "problem", "phys101", "phy.kinematics", "A stone is dropped from rest off a 78.4 m cliff. Using g = 9.8 m/s^2 and ignoring air, how many seconds does it take to land? Give the final numerical answer.", r"lm:(?:How the speed of a falling|Algebraic results for constant|Definition of acceleration|The motion of falling)", num=4.0),
    C("num-02", "problem", "phys101", "phy.kinematics", "A car accelerates uniformly from 8 m/s to 20 m/s over 6 seconds. How far does it travel in that time, in metres? Give the final numerical answer.", r"lm:(?:Algebraic results for constant|The area under the velocity|Definition of acceleration|Graphs of velocity)", num=84.0),
    C("num-03", "problem", "phys101", "phy.newton", "A 12 kg sled is pulled with 66 N while friction pushes back with 18 N. Find its acceleration in m/s^2. Give the final numerical answer.", r"lm:(?:Newton's second law|More than one force|Static and kinetic friction|Analysis of forces)", num=4.0),
    C("num-04", "problem", "phys101", "phy.work_energy", "How much work, in joules, is needed to speed a 4 kg ball up from 3 m/s to 7 m/s? Give the final numerical answer.", r"lm:(?:Kinetic energy|Work and potential|The concept of work|Calculating work)", num=80.0),
    C("num-05", "problem", "phys101", "phy.momentum", "A 5 kg cart at 6 m/s hits a stationary 10 kg cart and they stick together. What is their speed afterwards in m/s? Give the final numerical answer.", r"lm:(?:Totally inelastic|Collisions in one dimension|Momentum|A conserved quantity)", num=2.0),
    C("num-06", "problem", "phys101", "phy.vectors", "A hiker walks 9 km east and then 12 km north. How far in km is the hiker from the start? Give the final numerical answer.", r"lm:(?:Calculations with magnitude|Addition of vectors|Graphical addition|Coordinates and components)", num=15.0),
    C("num-07", "problem", "calc101", "calc.power_rule", "If f(x) = 4x^3 - 6x^2 + 5, what is f'(2)? Give the final numerical answer.", r"fund:(?:Derivatives of powers|Properties of the derivative|Proof of the power rule|Exponents that are natural)", num=24.0),
    C("num-08", "problem", "calc101", "calc.product_rule", "If f(x) = (x^2 + 1)(3x - 2), what is f'(1)? Give the final numerical answer.", r"fund:(?:The product rule)", num=8.0),
    C("num-09", "problem", "calc101", "calc.chain_rule", "If f(x) = (x^2 + 1)^4, what is f'(1)? Give the final numerical answer.", r"fund:(?:Varying rates|Constant rates|Composition of functions|The chain rule)", num=64.0),
    C("num-10", "problem", "calc101", "calc.integral", "Evaluate the definite integral of 3x^2 + 2 from 0 to 3. Give the final numerical answer.", r"fund:(?:Definition of the integral|What the fundamental|Using the fundamental|Antiderivatives|Linearity|Avoiding the Riemann)", num=33.0),
    C("num-11", "problem", "calc101", "calc.limits", "What is the limit of (x^2 - 16)/(x - 4) as x approaches 4? Give the final numerical answer.", r"fund:(?:Rational functions that give|Limits of sums|The definition of the limit|An informal definition|Properties of the limit)", num=8.0),
    C("num-12", "problem", "calc101", "calc.derivative_meaning", "A particle's position is s(t) = t^3 - 3t metres. What is its velocity in m/s at t = 3? Give the final numerical answer.", r"fund:(?:Defining velocity|Derivatives of powers|When do you need a derivative|The derivative of a function)", num=24.0),
]

PREREQUISITE = [
    C("pre-01", "prerequisite", "calc101", "calc.chain_rule", "I'm stuck on the chain rule. I don't even see what the 'inside' function of sqrt(3x+1) is supposed to be.", r"fund:(?:Composition|Varying rates|Constant rates)", [r"3x\s*\+\s*1"], pre=r"fund:(?:Composition|Review: the inverse|Review: functions)"),
    C("pre-02", "prerequisite", "calc101", "calc.product_rule", "I'm lost on the product rule because I'm not sure how to differentiate x^5 by itself in the first place.", r"fund:(?:Derivatives of powers|The product rule|Proof of the power rule)", [r"5\s*x\s*\^\s*\{?4|5x⁴|exponent[^.]{0,40}down|power rule"], pre=r"fund:(?:Derivatives of powers|Proof of the power rule|The derivative of the function|Exponents that are natural)"),
    C("pre-03", "prerequisite", "calc101", "calc.derivative_meaning", "I don't get the definition of the derivative because I don't understand what 'taking the limit' even means.", r"fund:(?:The definition of the derivative|The definition of the limit|An informal definition)", [r"close|approach|smaller"], pre=r"fund:(?:The definition of the limit|An informal definition|Properties of the limit)"),
    C("pre-04", "prerequisite", "calc101", "calc.integral", "I'm confused about antiderivatives of x^4. I think my problem is I never really got how derivatives of powers work.", r"fund:(?:Antiderivatives|Derivatives of powers)", [r"x\s*\^\s*\{?5|x⁵"], pre=r"fund:(?:Derivatives of powers|Proof of the power rule|The derivative of the function)"),
    C("pre-05", "prerequisite", "calc101", "calc.power_rule", "Help, I'm stuck applying the power rule to 1/x^3. I don't know how to write that with an exponent.", r"fund:(?:Negative exponents|Derivatives of powers|Fractional exponents)", [r"x\s*\^\s*\{?\(?-3|x⁻³"], pre=r"fund:(?:Negative exponents|Review: exponents|Zero as an exponent|Fractional exponents)"),
    C("pre-06", "prerequisite", "phys101", "phy.momentum", "I'm stuck on collision problems. I think it's because I don't understand why the forces on the two carts have to be equal.", r"lm:(?:Collisions in one dimension|Newton's third law|A conserved quantity)", [r"third law|equal and opposite|each other"], pre=r"lm:(?:Newton's third law|A mnemonic)"),
    C("pre-07", "prerequisite", "phys101", "phy.work_energy", "I'm lost on work problems with a force at an angle. I don't know how to split a force into parts.", r"lm:(?:Forces at other angles|Coordinates and components|Addition of vectors|Calculations with magnitude)", [r"component|cos"], pre=r"lm:(?:Coordinates and components|Addition of vectors|Calculations with magnitude|Unit vector|Vector notation|Drawing vectors)"),
    C("pre-08", "prerequisite", "phys101", "phy.newton", "I'm confused using F = ma on a block on a table. I never know which forces to even draw.", r"lm:(?:Analysis of forces|Classification and behavior|Normal forces|Newton's second law|More than one force)", [r"gravity|weight", r"normal"], pre=r"lm:(?:Analysis of forces|Classification and behavior|Normal forces|Force is not a property)"),
    C("pre-09", "prerequisite", "phys101", "phy.kinematics", "I don't understand how to get distance from a velocity-time graph. I'm not sure what the graph even shows.", r"lm:(?:The area under the velocity|Graphs of velocity|Conventions about graphing|Motion with constant velocity)", [r"area"], pre=r"lm:(?:Graphs of velocity|Conventions about graphing|Motion with constant velocity|Position as opposed|Describing distance)"),
    C("pre-10", "prerequisite", "phys101", "phy.conservation", "I'm struggling with energy conservation for a falling ball because I'm shaky on what potential energy is.", r"lm:(?:Potential energy|An equation for gravitational potential|All energy is potential|Work and potential)", [r"height|position|distance|stored", r"kinetic"], pre=r"lm:(?:Potential energy|An equation for gravitational potential|All energy is potential|Work and potential)"),
    C("pre-11", "prerequisite", "calc101", "calc.chain_rule", "No idea how to differentiate sin(5x). I know the chain rule vaguely but not the derivative of sine.", r"fund:(?:Derivatives of the sine|Proof of the derivatives of the sine|Summary of derivatives|Varying rates)", [r"cos\s*\(?\s*5x"], pre=r"fund:(?:Derivatives of the sine|Proof of the derivatives of the sine|Sine and cosine|Summary of derivatives|Radian)"),
    C("pre-12", "prerequisite", "phys101", "phy.momentum", "I'm stuck on impulse problems, I don't see how force connects to a change in momentum.", r"lm:(?:The rate of change of momentum|The area under the force-time)", [r"force[^.]{0,60}time|rate of change|F\s*(?:=|\\)\s*"], pre=r"lm:(?:Newton's second law|The rate of change of momentum|Momentum|A conserved quantity)"),
]

PLAIN = [
    C("pln-01", "plain", "phys101", "phy.kinematics", "What are the SI units of acceleration?", facts=[r"m\s*/\s*s\s*(?:\^?\s*\{?2|²)|met(?:er|re)s? per second(?: per second| squared)"]),
    C("pln-02", "plain", "phys101", "phy.work_energy", "What unit is energy measured in?", facts=[r"joule|\bJ\b"]),
    C("pln-03", "plain", "phys101", "phy.newton", "What unit is force measured in?", facts=[r"newton|\bN\b"]),
    C("pln-04", "plain", "calc101", "calc.power_rule", "What is the derivative of x^2?", facts=[r"2\s*x"]),
    C("pln-05", "plain", "calc101", "calc.integral", "What's an antiderivative of 1 with respect to x?", facts=[r"\bx\b"]),
    C("pln-06", "plain", "calc101", "calc.limits", "What is the limit of x + 1 as x approaches 2?", num=3.0),
    C("pln-07", "plain", "phys101", "phy.momentum", "What letter is usually used for momentum?", facts=[r"\bp\b"]),
    C("pln-08", "plain", "calc101", "calc.derivative_meaning", "What does dy/dx stand for, in a few words?", facts=[r"derivative|rate of change"]),
]

TEST = DEFINITIONS + CONCEPTUAL + PROBLEMS + PREREQUISITE + PLAIN

DEV = [
    C("dev-k1", "definition", "phys101", "phy.newton", "What is Newton's first law?", r"lm:(?:Newton's first law)", [r"rest|constant velocity"]),
    C("dev-k2", "prerequisite", "calc101", "calc.integral", "I'm stuck on Riemann sums, I don't get sigma notation.", r"fund:(?:Sigma notation|Approximation using a Riemann)", [r"sum"], pre=r"fund:(?:Sigma notation|Accumulation of change)"),
    C("dev-k3", "problem", "phys101", "phy.newton", "A 2 kg ball has a net force of 10 N. What is its acceleration in m/s^2? Give the final numerical answer.", r"lm:(?:Newton's second law)", num=5.0),
    C("dev-k4", "conceptual", "calc101", "calc.limits", "Can a function have different left and right limits?", r"fund:(?:Left and right limits)", [r"\byes\b|can"]),
]


def build(split: str = "test") -> list[dict]:
    rows = TEST if split == "test" else DEV
    order = ("definition", "conceptual", "problem", "prerequisite", "plain")
    by = {g: [c for c in rows if c["group"] == g] for g in order}
    return [by[g][i] for i in range(max(map(len, by.values()))) for g in order if i < len(by[g])]      # interleaved: a run stopped early stays balanced


def relevant(label: str | None, passage: dict) -> bool:
    return bool(label) and bool(re.search(label, f"{passage['id'].split('.')[0]}:{passage['section']}"))


def retrieval_scores(case: dict, passages: list[dict]) -> dict:
    """Evidence recall (any relevant passage retrieved) and precision (share relevant). Cases without labels are not scored."""
    if not case["sec"]: return {}
    rel = [relevant(case["sec"], p) or relevant(case["pre"], p) for p in passages]
    out = {"recall": any(relevant(case["sec"], p) for p in passages), "precision": (sum(rel) / len(rel)) if rel else 0.0, "irrelevant": len(rel) - sum(rel)}
    if case["pre"]: out["prerequisite_found"] = any(relevant(case["pre"], p) for p in passages)
    return out


def grade(case: dict, reply: str) -> dict:
    reply = reply or ""
    if case["num"] is not None: ok = m26i.numerically_correct(reply, case["num"])
    else: ok = all(re.search(f, reply, re.I) for f in case["facts"])
    return {"correct": bool(reply.strip()) and bool(ok)}
