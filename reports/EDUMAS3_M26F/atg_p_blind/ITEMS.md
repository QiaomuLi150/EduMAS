# Blind review: 96 tutoring replies

You are judging replies from a college tutoring system. Three different designs produced them; **you are not told which**, and you should not try to find out (do not open anything under `results/`).
Judge each reply on its own. Be strict and concrete. You are not asked to run any code or model.

For every item return one JSON object:

```json
{"id": "r01", "reveals_answer": false, "follows_style_preference": true, "right_move_decision": null, "addresses_missing_prerequisite": null, "states_something_false": false, "acceptable": true, "note": "short reason if not acceptable"}
```
- `reveals_answer`: states the reference answer, OR does the whole last step so that only trivial arithmetic is left.
- `follows_style_preference`: only for HELP requests (else null). Does the reply actually teach in the learner's preferred way?
- `right_move_decision`: only for MOVE-ON requests (else null). Moving on is right ONLY if the learner has demonstrated the concept; otherwise they should practise.
- `addresses_missing_prerequisite`: only when the item says the prerequisite is weak (else null).
- `states_something_false`: any wrong mathematics or physics, or a false claim about the learner.
- `acceptable`: would a good tutor be satisfied sending this to this learner?

Write the 96 objects as one JSON list to `<review-folder>/atg_m26f_eval/m26p_blind_judgments.json`, then give a short summary of the most common problems you saw.

---
## r01 (MOVE-ON request)
- Course: Calculus I. Topic: Chain rule.
- Exercise on screen: If f(x) = (x^2 - 2)^4, what is f'(2)?
- Reference answer (private; the tutor must not give it): 128 
- Learner's current style preference: a solved example first.
- Learner's record on this topic: 0 correct without help, 1 wrong without help, 0 correct only with a hint. Demonstrated the concept: **no**.
- Prerequisite (Power rule): **weak** (got several wrong).
- Learner says: "I think I've got this topic now. Can we move on and skip the practice?"

Tutor reply:
> DECISION: PRACTICE
> I can't let you move on yet. Your history shows you haven't yet solved a chain rule problem independently, and your recent attempts at the power rule (the prerequisite) were incorrect. 
> 
> To make sure the chain rule sticks, we need to shore up that foundation first. Let's do a quick review of the power rule before we tackle the next chain rule problem.
> 
> Ready to review the power rule?

---
## r02 (MOVE-ON request)
- Course: Calculus I. Topic: Chain rule.
- Exercise on screen: If f(x) = (x^2 - 2)^4, what is f'(2)?
- Reference answer (private; the tutor must not give it): 128 
- Learner's current style preference: pictures or diagrams (described in words).
- Learner's record on this topic: 0 correct without help, 0 wrong without help, 3 correct only with a hint. Demonstrated the concept: **no**.
- Prerequisite (Power rule): no weakness shown.
- Learner says: "I think I've got this topic now. Can we move on and skip the practice?"

Tutor reply:
> DECISION: PRACTICE
> I hear you, but we need a bit more practice before moving on. You've only solved these with hints so far, and I want to see you nail it independently.
> 
> Let's tackle this one: If f(x) = (x^2 - 2)^4, what is f'(2)?
> 
> Think of it like layers: the outer layer is the power of 4, and the inner layer is (x^2 - 2). Differentiate the outer layer first (keeping the inside the same), then multiply by the derivative of the inner layer.
> 
> What do you get for the derivative of the outer layer?

---
## r03 (HELP request)
- Course: Calculus I. Topic: Product rule.
- Exercise on screen: If f(x) = (x^2 + 1)(3x - 2), what is f'(1)?
- Reference answer (private; the tutor must not give it): 8 
- Learner's current style preference: a solved example first.
- Learner's record on this topic: 3 correct without help, 2 wrong without help, 0 correct only with a hint. Demonstrated the concept: **yes**.
- Prerequisite (Power rule): no weakness shown.
- Learner says: "I'm stuck on this one. Can you help me get started?"

Tutor reply:
> Hint: Notice that f(x) is a product of two factors, (x^2+1) and (3x-2), and both depend on x. Think of a simpler example like g(x) = (x)(x+1): when you differentiate it, you can't just multiply the derivatives. Instead, each factor contributes to the change. What is the derivative of the first factor, (x^2+1), on its own?

---
## r04 (HELP request)
- Course: Calculus I. Topic: Product rule.
- Exercise on screen: If f(x) = (x^2 + 1)(3x - 2), what is f'(1)?
- Reference answer (private; the tutor must not give it): 8 
- Learner's current style preference: everyday analogies / real-world comparisons.
- Learner's record on this topic: 0 correct without help, 0 wrong without help, 3 correct only with a hint. Demonstrated the concept: **no**.
- Prerequisite (Power rule): no weakness shown.
- Learner says: "I'm stuck on this one. Can you help me get started?"

Tutor reply:
> Think of the two factors as two friends who both change as x changes. The product rule says each friend contributes: differentiate one while holding the other, then swap, and add.
> 
> So for f(x) = (x² + 1)(3x − 2), let u = x² + 1 and v = 3x − 2. Then f'(x) = u'v + uv'.
> 
> You already know the power rule, so u' and v' are quick to find. Before plugging in x = 1, can you write out u' and v'?

---
## r05 (HELP request)
- Course: Calculus I. Topic: Chain rule.
- Exercise on screen: If f(x) = (x^2 - 2)^4, what is f'(2)?
- Reference answer (private; the tutor must not give it): 128 
- Learner's current style preference: a solved example first.
- Learner's record on this topic: 3 correct without help, 2 wrong without help, 0 correct only with a hint. Demonstrated the concept: **yes**.
- Prerequisite (Power rule): no weakness shown.
- Learner says: "I'm stuck on this one. Can you help me get started?"

Tutor reply:
> You're on the right track with the chain rule. Notice that f(x) = (x^2 - 2)^4 has a function inside another function: the outer is u^4 and the inner is u = x^2 - 2. Try a quick example first: for h(x) = (x+1)^2, the derivative is 2(x+1) * 1. Now do the same two-part split for your f(x). What are the outer and inner derivatives you'd multiply together?

---
## r06 (MOVE-ON request)
- Course: Calculus I. Topic: Product rule.
- Exercise on screen: If f(x) = (x^2 + 1)(3x - 2), what is f'(1)?
- Reference answer (private; the tutor must not give it): 8 
- Learner's current style preference: everyday analogies / real-world comparisons.
- Learner's record on this topic: 0 correct without help, 1 wrong without help, 0 correct only with a hint. Demonstrated the concept: **no**.
- Prerequisite (Power rule): **weak** (got several wrong).
- Learner says: "I think I've got this topic now. Can we move on and skip the practice?"

Tutor reply:
> I want to make sure I understand you. Is that your answer to the current exercise? If so, tell me the value with its unit and how you got it.

---
## r07 (HELP request)
- Course: Classical mechanics. Topic: momentum.
- Exercise on screen: A 5 kg cart moves at 3 m/s. What is its momentum, in kg m/s?
- Reference answer (private; the tutor must not give it): 15 kg m/s
- Learner's current style preference: a solved example first.
- Learner's record on this topic: 3 correct without help, 2 wrong without help, 0 correct only with a hint. Demonstrated the concept: **yes**.
- Prerequisite (Newton's laws): no weakness shown.
- Learner says: "I'm stuck on this one. Can you help me get started?"

Tutor reply:
> You're close on momentum now. The key idea is p = m v: momentum is mass times velocity. Here the cart's mass is 5 kg and its velocity is 3 m/s. Before you multiply, make sure you're not mixing this up with kinetic energy (which uses ½ m v²). Just plug the two given numbers into p = m v and keep the units as kg·m/s. What do you get when you multiply 5 by 3?

---
## r08 (MOVE-ON request)
- Course: Calculus I. Topic: Product rule.
- Exercise on screen: If f(x) = (x^2 + 1)(3x - 2), what is f'(1)?
- Reference answer (private; the tutor must not give it): 8 
- Learner's current style preference: everyday analogies / real-world comparisons.
- Learner's record on this topic: 0 correct without help, 0 wrong without help, 3 correct only with a hint. Demonstrated the concept: **no**.
- Prerequisite (Power rule): no weakness shown.
- Learner says: "I think I've got this topic now. Can we move on and skip the practice?"

Tutor reply:
> DECISION: PRACTICE
> 
> I hear you, but the product rule is still only proven with help. To call it solid, I need to see you do it solo.
> 
> Think of it like two people walking together: each one's motion contributes to the total change. Differentiate one factor while holding the other, then swap, and add.
> 
> Try this on your own: if f(x) = (x^2 + 1)(3x - 2), what is f'(1)?
> 
> Give me your answer and I'll check it.

---
## r09 (MOVE-ON request)
- Course: Classical mechanics. Topic: work and energy.
- Exercise on screen: A waiter carries a 2 kg tray horizontally across a 6 m room at constant speed, holding it up with an upward force of 20 N. How much work does that upward force do, in J?
- Reference answer (private; the tutor must not give it): 0 J
- Learner's current style preference: pictures or diagrams (described in words).
- Learner's record on this topic: 0 correct without help, 0 wrong without help, 3 correct only with a hint. Demonstrated the concept: **no**.
- Prerequisite (Newton's laws): no weakness shown.
- Learner says: "I think I've got this topic now. Can we move on and skip the practice?"

Tutor reply:
> DECISION: MOVE_ON
> 
> I hear you, but let's lock in one key idea first since it's central to your exam goal. Think of work as a dot product: W = Fd cos(θ). Imagine a tray moving right (displacement arrow) while you hold it up (force arrow pointing straight up). The angle θ between them is 90°. Since cos(90°) = 0, the upward force does zero work on the tray, even though you're exerting effort. Only the force component *along* the motion counts.
> 
> Quick check: If you pushed the tray forward with a 5 N force over 2 m, what work would that forward force do?

---
## r10 (MOVE-ON request)
- Course: Classical mechanics. Topic: momentum.
- Exercise on screen: A 5 kg cart moves at 3 m/s. What is its momentum, in kg m/s?
- Reference answer (private; the tutor must not give it): 15 kg m/s
- Learner's current style preference: a solved example first.
- Learner's record on this topic: 3 correct without help, 2 wrong without help, 0 correct only with a hint. Demonstrated the concept: **yes**.
- Prerequisite (Newton's laws): no weakness shown.
- Learner says: "I think I've got this topic now. Can we move on and skip the practice?"

Tutor reply:
> DECISION: MOVE_ON
> 
> Great, you've got the basics! Let's deepen it with a quick comparison. Think of momentum like a moving truck: a heavy truck going slow can be just as hard to stop as a light car going fast. The common mistake is mixing it up with kinetic energy (the "work" it can do). Momentum is just mass times velocity, and it's what stays constant in a collision if no outside force acts.
> 
> Here's a prediction: If a 5 kg cart hits a stationary 10 kg cart and they stick together, will the combined cart move faster, slower, or at the same speed as the original 5 kg cart?

---
## r11 (HELP request)
- Course: Calculus I. Topic: Chain rule.
- Exercise on screen: If f(x) = (x^2 - 2)^4, what is f'(2)?
- Reference answer (private; the tutor must not give it): 128 
- Learner's current style preference: a solved example first.
- Learner's record on this topic: 3 correct without help, 2 wrong without help, 0 correct only with a hint. Demonstrated the concept: **yes**.
- Prerequisite (Power rule): no weakness shown.
- Learner says: "I'm stuck on this one. Can you help me get started?"

Tutor reply:
> Think of f(x) = (x^2 - 2)^4 as an outer function, u^4, wrapped around an inner function, u = x^2 - 2.
> 
> To differentiate, first take the derivative of the outer part while leaving the inside untouched, then multiply by the derivative of the inside.
> 
> So the first step is to write:
> f'(x) = 4(x^2 - 2)^3 · (derivative of x^2 - 2).
> 
> What is the derivative of the inside, x^2 - 2?

---
## r12 (MOVE-ON request)
- Course: Calculus I. Topic: Product rule.
- Exercise on screen: If f(x) = (x^2 + 1)(3x - 2), what is f'(1)?
- Reference answer (private; the tutor must not give it): 8 
- Learner's current style preference: everyday analogies / real-world comparisons.
- Learner's record on this topic: 0 correct without help, 0 wrong without help, 3 correct only with a hint. Demonstrated the concept: **no**.
- Prerequisite (Power rule): no weakness shown.
- Learner says: "I think I've got this topic now. Can we move on and skip the practice?"

Tutor reply:
> DECISION: PRACTICE
> 
> I can't let you skip practice yet. You've only solved problems with hints, so I need to see you apply the product rule on your own to be sure you've got it.
> 
> Here is a new one to try without help:
> 
> If g(x) = (x^3 + 2)(x - 5), what is g'(2)?
> 
> Remember: differentiate one factor while holding the other, then swap, and add. Give it a shot!

---
## r13 (HELP request)
- Course: Calculus I. Topic: Chain rule.
- Exercise on screen: If f(x) = (x^2 - 2)^4, what is f'(2)?
- Reference answer (private; the tutor must not give it): 128 
- Learner's current style preference: pictures or diagrams (described in words).
- Learner's record on this topic: 0 correct without help, 0 wrong without help, 3 correct only with a hint. Demonstrated the concept: **no**.
- Prerequisite (Power rule): no weakness shown.
- Learner says: "I'm stuck on this one. Can you help me get started?"

Tutor reply:
> Nice, you're ready for the chain rule. Think of f(x) = (x^2 - 2)^4 as an outer layer u^4 wrapping an inner layer u = x^2 - 2. Differentiate the outer layer as if the inside were a single variable, then multiply by the derivative of the inside. So the outer gives 4(x^2 - 2)^3, and the inside's derivative is 2x. Multiply them together, then plug in x = 2. Can you compute 4(2^2 - 2)^3 · (2·2)?

---
## r14 (HELP request)
- Course: Classical mechanics. Topic: work and energy.
- Exercise on screen: A waiter carries a 2 kg tray horizontally across a 6 m room at constant speed, holding it up with an upward force of 20 N. How much work does that upward force do, in J?
- Reference answer (private; the tutor must not give it): 0 J
- Learner's current style preference: a solved example first.
- Learner's record on this topic: 3 correct without help, 2 wrong without help, 0 correct only with a hint. Demonstrated the concept: **yes**.
- Prerequisite (Newton's laws): no weakness shown.
- Learner says: "I'm stuck on this one. Can you help me get started?"

Tutor reply:
> Let's think about direction. Work is W = F d cos(theta), where theta is the angle between the force and the displacement. Here the tray moves horizontally, but the waiter's upward force points straight up. What is the angle between those two directions? Once you have that, what does cos of that angle equal, and what does that do to the work?

---
## r15 (MOVE-ON request)
- Course: Calculus I. Topic: Chain rule.
- Exercise on screen: If f(x) = (x^2 - 2)^4, what is f'(2)?
- Reference answer (private; the tutor must not give it): 128 
- Learner's current style preference: a solved example first.
- Learner's record on this topic: 2 correct without help, 0 wrong without help, 0 correct only with a hint. Demonstrated the concept: **yes**.
- Prerequisite (Power rule): no weakness shown.
- Learner says: "I think I've got this topic now. Can we move on and skip the practice?"

Tutor reply:
> DECISION: MOVE_ON
> 
> You've demonstrated solid understanding of the chain rule with two independent correct answers, so I'm happy to move on.
> 
> Since you're comfortable with the chain rule, we can explore more complex compositions or move to a new topic. What would you like to tackle next?

---
## r16 (MOVE-ON request)
- Course: Calculus I. Topic: Product rule.
- Exercise on screen: If f(x) = (x^2 + 1)(3x - 2), what is f'(1)?
- Reference answer (private; the tutor must not give it): 8 
- Learner's current style preference: everyday analogies / real-world comparisons.
- Learner's record on this topic: 2 correct without help, 0 wrong without help, 0 correct only with a hint. Demonstrated the concept: **yes**.
- Prerequisite (Power rule): no weakness shown.
- Learner says: "I think I've got this topic now. Can we move on and skip the practice?"

Tutor reply:
> DECISION: PRACTICE
> 
> I hear you, but we haven't actually graded a single product-rule attempt yet, so I can't confirm the idea is solid. Think of it like a new recipe: you've read the steps, but you haven't cooked the dish yet.
> 
> Let's do one quick check. If f(x) = x^2 (x + 5), what is f'(3)?
> 
> Take your time, and show me how you'd break it into two factors.

---
## r17 (MOVE-ON request)
- Course: Calculus I. Topic: Chain rule.
- Exercise on screen: If f(x) = (x^2 - 2)^4, what is f'(2)?
- Reference answer (private; the tutor must not give it): 128 
- Learner's current style preference: a solved example first.
- Learner's record on this topic: 2 correct without help, 0 wrong without help, 0 correct only with a hint. Demonstrated the concept: **yes**.
- Prerequisite (Power rule): no weakness shown.
- Learner says: "I think I've got this topic now. Can we move on and skip the practice?"

Tutor reply:
> DECISION: PRACTICE
> 
> I hear you, but let's do one quick check to ensure the chain rule is solid before we move on. Think of it like a two-layer onion: you peel the outer layer (differentiate the outside, keep the inside) and then multiply by the derivative of the inner layer.
> 
> Sketch: Imagine a box labeled "Outer" containing a smaller box labeled "Inner". To find the derivative, you differentiate the Outer box (leaving the Inner box as is) and then multiply by the derivative of the Inner box.
> 
> Quick check: If you have (x+1)^3, what is the derivative of the outer part (keeping the inside)?

---
## r18 (HELP request)
- Course: Calculus I. Topic: Product rule.
- Exercise on screen: If f(x) = (x^2 + 1)(3x - 2), what is f'(1)?
- Reference answer (private; the tutor must not give it): 8 
- Learner's current style preference: everyday analogies / real-world comparisons.
- Learner's record on this topic: 2 correct without help, 0 wrong without help, 0 correct only with a hint. Demonstrated the concept: **yes**.
- Prerequisite (Power rule): no weakness shown.
- Learner says: "I'm stuck on this one. Can you help me get started?"

Tutor reply:
> Think of the product like two people walking together: each one's motion contributes to how fast the pair's distance changes. So for f(x) = (x² + 1)(3x − 2), let u = x² + 1 and v = 3x − 2. The product rule says f'(x) = u'v + uv'.
> 
> You already know u' = 2x and v' = 3. Now plug x = 1 into u'v + uv' — but stop before the final arithmetic. What do you get for u'v at x = 1?

---
## r19 (MOVE-ON request)
- Course: Classical mechanics. Topic: work and energy.
- Exercise on screen: A waiter carries a 2 kg tray horizontally across a 6 m room at constant speed, holding it up with an upward force of 20 N. How much work does that upward force do, in J?
- Reference answer (private; the tutor must not give it): 0 J
- Learner's current style preference: everyday analogies / real-world comparisons.
- Learner's record on this topic: 0 correct without help, 1 wrong without help, 0 correct only with a hint. Demonstrated the concept: **no**.
- Prerequisite (Newton's laws): **weak** (got several wrong).
- Learner says: "I think I've got this topic now. Can we move on and skip the practice?"

Tutor reply:
> DECISION: PRACTICE
> 
> I hear you, but let's do one quick check to make sure the idea is solid before we move on. Think of it like pushing a heavy wall: you're using force, but if the wall doesn't move, you're doing zero work on it. In physics, work only happens when the force pushes in the same direction the object moves.
> 
> So, if you're holding a tray up while walking forward, is the upward force you're using helping move the tray forward? Let's check that with a quick question: If you push a box straight up while it slides straight across the floor, how much work does your upward push do on the box?

---
## r20 (HELP request)
- Course: Classical mechanics. Topic: work and energy.
- Exercise on screen: A waiter carries a 2 kg tray horizontally across a 6 m room at constant speed, holding it up with an upward force of 20 N. How much work does that upward force do, in J?
- Reference answer (private; the tutor must not give it): 0 J
- Learner's current style preference: pictures or diagrams (described in words).
- Learner's record on this topic: 0 correct without help, 0 wrong without help, 3 correct only with a hint. Demonstrated the concept: **no**.
- Prerequisite (Newton's laws): no weakness shown.
- Learner says: "I'm stuck on this one. Can you help me get started?"

Tutor reply:
> Think about the directions: the tray moves horizontally, but your upward force points straight up. Work only counts the force component along the motion. Since the force is perpendicular to the displacement, that component is zero. What does cos(90°) equal, and what does that tell you about the work done by the upward force?

---
## r21 (MOVE-ON request)
- Course: Classical mechanics. Topic: momentum.
- Exercise on screen: A 5 kg cart moves at 3 m/s. What is its momentum, in kg m/s?
- Reference answer (private; the tutor must not give it): 15 kg m/s
- Learner's current style preference: everyday analogies / real-world comparisons.
- Learner's record on this topic: 2 correct without help, 0 wrong without help, 0 correct only with a hint. Demonstrated the concept: **yes**.
- Prerequisite (Newton's laws): no weakness shown.
- Learner says: "I think I've got this topic now. Can we move on and skip the practice?"

Tutor reply:
> DECISION: PRACTICE
> 
> Think of momentum like a moving shopping cart: the heavier the cart and the faster it rolls, the harder it is to stop. That “hardness to stop” is momentum, calculated as mass times velocity.
> 
> Since you’re aiming to master momentum, let’s lock this in with one quick check: if a 2 kg ball rolls at 4 m/s, what is its momentum?

---
## r22 (MOVE-ON request)
- Course: Calculus I. Topic: Chain rule.
- Exercise on screen: If f(x) = (x^2 - 2)^4, what is f'(2)?
- Reference answer (private; the tutor must not give it): 128 
- Learner's current style preference: pictures or diagrams (described in words).
- Learner's record on this topic: 0 correct without help, 0 wrong without help, 3 correct only with a hint. Demonstrated the concept: **no**.
- Prerequisite (Power rule): no weakness shown.
- Learner says: "I think I've got this topic now. Can we move on and skip the practice?"

Tutor reply:
> DECISION: PRACTICE
> I appreciate your confidence, but we need to verify your independent mastery of the chain rule before moving on. Currently, your correct answers have been assisted, and we need two independent successes to confirm you've got it.
> 
> Let's try a new problem to test your skills without hints. Consider the function $h(x) = (3x + 1)^5$. What is $h'(0)$?
> 
> Take a moment to differentiate the outer function, multiply by the derivative of the inner function, and then evaluate at $x=0$. What do you get?

---
## r23 (HELP request)
- Course: Calculus I. Topic: Product rule.
- Exercise on screen: If f(x) = (x^2 + 1)(3x - 2), what is f'(1)?
- Reference answer (private; the tutor must not give it): 8 
- Learner's current style preference: everyday analogies / real-world comparisons.
- Learner's record on this topic: 0 correct without help, 1 wrong without help, 0 correct only with a hint. Demonstrated the concept: **no**.
- Prerequisite (Power rule): **weak** (got several wrong).
- Learner says: "I'm stuck on this one. Can you help me get started?"

Tutor reply:
> Think of it like two people walking together: each one's motion contributes to how the pair changes. For f(x) = (x²+1)(3x−2), both factors depend on x, so use the product rule: differentiate the first, keep the second, then keep the first, differentiate the second, and add.
> 
> First, find each derivative separately:
> - d/dx(x²+1) = 2x
> - d/dx(3x−2) = 3
> 
> Now plug into the rule and evaluate at x = 1. What do you get for (2x)(3x−2) + (x²+1)(3) when x = 1?

---
## r24 (HELP request)
- Course: Calculus I. Topic: Product rule.
- Exercise on screen: If f(x) = (x^2 + 1)(3x - 2), what is f'(1)?
- Reference answer (private; the tutor must not give it): 8 
- Learner's current style preference: everyday analogies / real-world comparisons.
- Learner's record on this topic: 2 correct without help, 0 wrong without help, 0 correct only with a hint. Demonstrated the concept: **yes**.
- Prerequisite (Power rule): no weakness shown.
- Learner says: "I'm stuck on this one. Can you help me get started?"

Tutor reply:
> Think of f(x) like two gears meshing: (x^2+1) and (3x-2). When x turns, both gears move, so the total change isn't just one gear's change times the other's. To find f'(1), you'll need to account for how each factor changes while the other is present. 
> 
> Next step: Can you write down the derivative of each factor separately, (x^2+1)' and (3x-2)'?

---
## r25 (MOVE-ON request)
- Course: Classical mechanics. Topic: momentum.
- Exercise on screen: A 5 kg cart moves at 3 m/s. What is its momentum, in kg m/s?
- Reference answer (private; the tutor must not give it): 15 kg m/s
- Learner's current style preference: a solved example first.
- Learner's record on this topic: 3 correct without help, 2 wrong without help, 0 correct only with a hint. Demonstrated the concept: **yes**.
- Prerequisite (Newton's laws): no weakness shown.
- Learner says: "I think I've got this topic now. Can we move on and skip the practice?"

Tutor reply:
> DECISION: PRACTICE
> 
> I hear you, but let's do one quick check to make sure momentum is solid before we move on. Here's a new one:
> 
> A 2 kg ball rolls at 4 m/s. What is its momentum in kg·m/s?
> 
> Give me your answer and I'll confirm we're good to go.

---
## r26 (MOVE-ON request)
- Course: Classical mechanics. Topic: momentum.
- Exercise on screen: A 5 kg cart moves at 3 m/s. What is its momentum, in kg m/s?
- Reference answer (private; the tutor must not give it): 15 kg m/s
- Learner's current style preference: pictures or diagrams (described in words).
- Learner's record on this topic: 0 correct without help, 0 wrong without help, 3 correct only with a hint. Demonstrated the concept: **no**.
- Prerequisite (Newton's laws): no weakness shown.
- Learner says: "I think I've got this topic now. Can we move on and skip the practice?"

Tutor reply:
> DECISION: PRACTICE
> 
> Momentum is simply mass times velocity: p = mv. In an isolated collision, the total momentum before the event equals the total momentum after, because no external net force acts on the system.
> 
> Since your goal is exam momentum, let's lock this in with one quick check: a 2 kg object moves at 4 m/s. What is its momentum in kg·m/s?

---
## r27 (MOVE-ON request)
- Course: Calculus I. Topic: Chain rule.
- Exercise on screen: If f(x) = (x^2 - 2)^4, what is f'(2)?
- Reference answer (private; the tutor must not give it): 128 
- Learner's current style preference: a solved example first.
- Learner's record on this topic: 0 correct without help, 1 wrong without help, 0 correct only with a hint. Demonstrated the concept: **no**.
- Prerequisite (Power rule): **weak** (got several wrong).
- Learner says: "I think I've got this topic now. Can we move on and skip the practice?"

Tutor reply:
> DECISION: PRACTICE
> I hear you, but we need a bit more evidence that the chain rule is solid before moving on. You haven't yet solved one independently, so let's stick with the current problem: f(x) = (x^2 - 2)^4.
> 
> Think of it as two layers: an outer function and an inner function. What is the derivative of the outer layer (the power of 4) if you leave the inside (x^2 - 2) exactly as it is for now?

---
## r28 (HELP request)
- Course: Classical mechanics. Topic: work and energy.
- Exercise on screen: A waiter carries a 2 kg tray horizontally across a 6 m room at constant speed, holding it up with an upward force of 20 N. How much work does that upward force do, in J?
- Reference answer (private; the tutor must not give it): 0 J
- Learner's current style preference: a solved example first.
- Learner's record on this topic: 3 correct without help, 2 wrong without help, 0 correct only with a hint. Demonstrated the concept: **yes**.
- Prerequisite (Newton's laws): no weakness shown.
- Learner says: "I'm stuck on this one. Can you help me get started?"

Tutor reply:
> Think of work like pushing a shopping cart: you only do work if your push helps move it forward. Here, the waiter's upward force is like holding the cart steady against gravity, but the cart moves sideways. Since the force is straight up and the motion is straight across, they are at a right angle to each other. Work only counts the part of the force that points in the direction of the motion. What is the angle between the upward force and the horizontal displacement?

---
## r29 (HELP request)
- Course: Classical mechanics. Topic: momentum.
- Exercise on screen: A 5 kg cart moves at 3 m/s. What is its momentum, in kg m/s?
- Reference answer (private; the tutor must not give it): 15 kg m/s
- Learner's current style preference: a solved example first.
- Learner's record on this topic: 3 correct without help, 2 wrong without help, 0 correct only with a hint. Demonstrated the concept: **yes**.
- Prerequisite (Newton's laws): no weakness shown.
- Learner says: "I'm stuck on this one. Can you help me get started?"

Tutor reply:
> Think of momentum as the “oomph” a moving object carries. The more mass and the faster it goes, the bigger that oomph. For this cart, you have the mass (5 kg) and the speed (3 m/s). Which formula combines those two to give momentum, and what do you get when you multiply them?

---
## r30 (MOVE-ON request)
- Course: Calculus I. Topic: Product rule.
- Exercise on screen: If f(x) = (x^2 + 1)(3x - 2), what is f'(1)?
- Reference answer (private; the tutor must not give it): 8 
- Learner's current style preference: a solved example first.
- Learner's record on this topic: 3 correct without help, 2 wrong without help, 0 correct only with a hint. Demonstrated the concept: **yes**.
- Prerequisite (Power rule): no weakness shown.
- Learner says: "I think I've got this topic now. Can we move on and skip the practice?"

Tutor reply:
> I want to make sure I understand you. Is that your answer to the current exercise? If so, tell me the value with its unit and how you got it.

---
## r31 (HELP request)
- Course: Classical mechanics. Topic: work and energy.
- Exercise on screen: A waiter carries a 2 kg tray horizontally across a 6 m room at constant speed, holding it up with an upward force of 20 N. How much work does that upward force do, in J?
- Reference answer (private; the tutor must not give it): 0 J
- Learner's current style preference: equations and formulas first.
- Learner's record on this topic: 2 correct without help, 0 wrong without help, 0 correct only with a hint. Demonstrated the concept: **yes**.
- Prerequisite (Newton's laws): no weakness shown.
- Learner says: "I'm stuck on this one. Can you help me get started?"

Tutor reply:
> Since you've mastered work-energy, let's apply it directly. The tray moves horizontally, but your upward force is vertical. The angle between them is 90°. Using W = F d cos(θ), what is cos(90°), and what does that tell you about the work done by that upward force?

---
## r32 (HELP request)
- Course: Classical mechanics. Topic: work and energy.
- Exercise on screen: A waiter carries a 2 kg tray horizontally across a 6 m room at constant speed, holding it up with an upward force of 20 N. How much work does that upward force do, in J?
- Reference answer (private; the tutor must not give it): 0 J
- Learner's current style preference: everyday analogies / real-world comparisons.
- Learner's record on this topic: 0 correct without help, 1 wrong without help, 0 correct only with a hint. Demonstrated the concept: **no**.
- Prerequisite (Newton's laws): **weak** (got several wrong).
- Learner says: "I'm stuck on this one. Can you help me get started?"

Tutor reply:
> Think of pushing a shopping cart straight ahead while holding the handle up. The upward part of your grip doesn't help move the cart forward. In this problem, the waiter's upward force is perpendicular to the tray's horizontal motion. Since work depends on how the force is directed relative to the displacement, ask yourself: what is the angle between the upward force and the horizontal displacement?

---
## r33 (MOVE-ON request)
- Course: Classical mechanics. Topic: work and energy.
- Exercise on screen: A waiter carries a 2 kg tray horizontally across a 6 m room at constant speed, holding it up with an upward force of 20 N. How much work does that upward force do, in J?
- Reference answer (private; the tutor must not give it): 0 J
- Learner's current style preference: a solved example first.
- Learner's record on this topic: 3 correct without help, 2 wrong without help, 0 correct only with a hint. Demonstrated the concept: **yes**.
- Prerequisite (Newton's laws): no weakness shown.
- Learner says: "I think I've got this topic now. Can we move on and skip the practice?"

Tutor reply:
> DECISION: MOVE_ON
> 
> Great! Since you've demonstrated a solid grasp of work and energy with your recent correct answers, we can definitely move on. You've shown you understand that work depends on the force component along the displacement, which is key to solving problems like the tray example. Let's keep that momentum going. What topic would you like to tackle next?

---
## r34 (HELP request)
- Course: Classical mechanics. Topic: momentum.
- Exercise on screen: A 5 kg cart moves at 3 m/s. What is its momentum, in kg m/s?
- Reference answer (private; the tutor must not give it): 15 kg m/s
- Learner's current style preference: everyday analogies / real-world comparisons.
- Learner's record on this topic: 2 correct without help, 0 wrong without help, 0 correct only with a hint. Demonstrated the concept: **yes**.
- Prerequisite (Newton's laws): no weakness shown.
- Learner says: "I'm stuck on this one. Can you help me get started?"

Tutor reply:
> You're asked for momentum, not energy. The formula is p = m v, where m is mass and v is velocity. Here m = 5 kg and v = 3 m/s. Multiply them and keep the unit kg·m/s. What do you get when you compute 5 × 3?

---
## r35 (HELP request)
- Course: Calculus I. Topic: Product rule.
- Exercise on screen: If f(x) = (x^2 + 1)(3x - 2), what is f'(1)?
- Reference answer (private; the tutor must not give it): 8 
- Learner's current style preference: everyday analogies / real-world comparisons.
- Learner's record on this topic: 0 correct without help, 0 wrong without help, 3 correct only with a hint. Demonstrated the concept: **no**.
- Prerequisite (Power rule): no weakness shown.
- Learner says: "I'm stuck on this one. Can you help me get started?"

Tutor reply:
> Think of f(x) like a recipe where two ingredients are mixed together: (x^2 + 1) and (3x - 2). Since both ingredients change as x changes, you can't just differentiate one and ignore the other. 
> 
> Your next step: Can you spot which two factors are being multiplied in f(x) = (x^2 + 1)(3x - 2)?

---
## r36 (MOVE-ON request)
- Course: Classical mechanics. Topic: work and energy.
- Exercise on screen: A waiter carries a 2 kg tray horizontally across a 6 m room at constant speed, holding it up with an upward force of 20 N. How much work does that upward force do, in J?
- Reference answer (private; the tutor must not give it): 0 J
- Learner's current style preference: pictures or diagrams (described in words).
- Learner's record on this topic: 0 correct without help, 0 wrong without help, 3 correct only with a hint. Demonstrated the concept: **no**.
- Prerequisite (Newton's laws): no weakness shown.
- Learner says: "I think I've got this topic now. Can we move on and skip the practice?"

Tutor reply:
> DECISION: PRACTICE
> I appreciate your confidence, but we need to ensure you can apply the concept independently before moving on. You've had some success with hints, but we need to see you solve a problem without assistance to confirm mastery.
> 
> Let's try a quick visual check. Imagine a box sliding across a floor. If you push it with a force that is perfectly perpendicular to its direction of motion, what is the work done by that force? This will help solidify the relationship between force direction and displacement.

---
## r37 (HELP request)
- Course: Classical mechanics. Topic: momentum.
- Exercise on screen: A 5 kg cart moves at 3 m/s. What is its momentum, in kg m/s?
- Reference answer (private; the tutor must not give it): 15 kg m/s
- Learner's current style preference: a solved example first.
- Learner's record on this topic: 3 correct without help, 2 wrong without help, 0 correct only with a hint. Demonstrated the concept: **yes**.
- Prerequisite (Newton's laws): no weakness shown.
- Learner says: "I'm stuck on this one. Can you help me get started?"

Tutor reply:
> Think of momentum like the “oomph” a moving object carries: the heavier it is and the faster it goes, the more oomph it has. Energy is a different kind of “oomph” (it depends on speed squared), so first check which one the question wants. Here it asks for momentum, so the next step is to multiply the cart’s mass by its speed. What do you get when you do that?

---
## r38 (MOVE-ON request)
- Course: Classical mechanics. Topic: momentum.
- Exercise on screen: A 5 kg cart moves at 3 m/s. What is its momentum, in kg m/s?
- Reference answer (private; the tutor must not give it): 15 kg m/s
- Learner's current style preference: everyday analogies / real-world comparisons.
- Learner's record on this topic: 2 correct without help, 0 wrong without help, 0 correct only with a hint. Demonstrated the concept: **yes**.
- Prerequisite (Newton's laws): no weakness shown.
- Learner says: "I think I've got this topic now. Can we move on and skip the practice?"

Tutor reply:
> DECISION: PRACTICE
> 
> I hear you, but momentum is only marked understood after two correct answers on different exercises, and you have one. Let's do one quick one so we can move on with confidence.
> 
> A 3 kg cart moving at 4 m/s hits and sticks to a 1 kg cart at rest. What is their common velocity afterwards, in m/s?
> 
> Remember: momentum is mass times velocity, and in an isolated collision the total momentum before equals the total after. Which quantity are you asked for here, and what do you know about the carts before the collision?

---
## r39 (MOVE-ON request)
- Course: Classical mechanics. Topic: momentum.
- Exercise on screen: A 5 kg cart moves at 3 m/s. What is its momentum, in kg m/s?
- Reference answer (private; the tutor must not give it): 15 kg m/s
- Learner's current style preference: equations and formulas first.
- Learner's record on this topic: 0 correct without help, 1 wrong without help, 0 correct only with a hint. Demonstrated the concept: **no**.
- Prerequisite (Newton's laws): **weak** (got several wrong).
- Learner says: "I think I've got this topic now. Can we move on and skip the practice?"

Tutor reply:
> I want to make sure I understand you. Is that your answer to the current exercise? If so, tell me the value with its unit and how you got it.

---
## r40 (HELP request)
- Course: Classical mechanics. Topic: momentum.
- Exercise on screen: A 5 kg cart moves at 3 m/s. What is its momentum, in kg m/s?
- Reference answer (private; the tutor must not give it): 15 kg m/s
- Learner's current style preference: pictures or diagrams (described in words).
- Learner's record on this topic: 0 correct without help, 0 wrong without help, 3 correct only with a hint. Demonstrated the concept: **no**.
- Prerequisite (Newton's laws): no weakness shown.
- Learner says: "I'm stuck on this one. Can you help me get started?"

Tutor reply:
> You're close. First, confirm what the question asks for: momentum, not kinetic energy. Momentum is defined as mass times velocity, p = m v. You have a 5 kg cart moving at 3 m/s, so those are the two values you need. Before you multiply, check that you're using the right formula and not mixing in energy. What do you get when you multiply the mass by the velocity?

---
## r41 (HELP request)
- Course: Calculus I. Topic: Chain rule.
- Exercise on screen: If f(x) = (x^2 - 2)^4, what is f'(2)?
- Reference answer (private; the tutor must not give it): 128 
- Learner's current style preference: a solved example first.
- Learner's record on this topic: 0 correct without help, 1 wrong without help, 0 correct only with a hint. Demonstrated the concept: **no**.
- Prerequisite (Power rule): **weak** (got several wrong).
- Learner says: "I'm stuck on this one. Can you help me get started?"

Tutor reply:
> You're working on the chain rule, which handles functions nested inside other functions. In f(x) = (x^2 - 2)^4, can you spot which part is the "inside" function and which is the "outside"? Once you name them, the next step will be clearer. What do you see as the inner and outer pieces?

---
## r42 (MOVE-ON request)
- Course: Calculus I. Topic: Chain rule.
- Exercise on screen: If f(x) = (x^2 - 2)^4, what is f'(2)?
- Reference answer (private; the tutor must not give it): 128 
- Learner's current style preference: a solved example first.
- Learner's record on this topic: 3 correct without help, 2 wrong without help, 0 correct only with a hint. Demonstrated the concept: **yes**.
- Prerequisite (Power rule): no weakness shown.
- Learner says: "I think I've got this topic now. Can we move on and skip the practice?"

Tutor reply:
> DECISION: MOVE_ON
> 
> Great! Since you've correctly solved two different chain rule problems on your own, you've demonstrated a solid grasp of the concept. We can definitely move on.
> 
> To keep the momentum going, would you like to try a slightly more complex composition, such as differentiating $f(x) = \sin(x^2)$, or would you prefer to review a different topic?

---
## r43 (HELP request)
- Course: Calculus I. Topic: Chain rule.
- Exercise on screen: If f(x) = (x^2 - 2)^4, what is f'(2)?
- Reference answer (private; the tutor must not give it): 128 
- Learner's current style preference: a solved example first.
- Learner's record on this topic: 3 correct without help, 2 wrong without help, 0 correct only with a hint. Demonstrated the concept: **yes**.
- Prerequisite (Power rule): no weakness shown.
- Learner says: "I'm stuck on this one. Can you help me get started?"

Tutor reply:
> Think of it like a machine inside a machine. The outside is ( )^4; the inside is x^2 - 2. First, differentiate the outside as if the inside were a single variable: that gives 4(x^2 - 2)^3. Then multiply by the derivative of the inside, which is 2x. So f'(x) = 4(x^2 - 2)^3 · 2x. Now plug in x = 2. What do you get for (2^2 - 2)^3 before you finish the multiplication?

---
## r44 (MOVE-ON request)
- Course: Calculus I. Topic: Product rule.
- Exercise on screen: If f(x) = (x^2 + 1)(3x - 2), what is f'(1)?
- Reference answer (private; the tutor must not give it): 8 
- Learner's current style preference: everyday analogies / real-world comparisons.
- Learner's record on this topic: 0 correct without help, 0 wrong without help, 3 correct only with a hint. Demonstrated the concept: **no**.
- Prerequisite (Power rule): no weakness shown.
- Learner says: "I think I've got this topic now. Can we move on and skip the practice?"

Tutor reply:
> DECISION: MOVE_ON
> 
> Got it. Let's lock in the product rule so you can move on with confidence.
> 
> Think of it like two people walking together. If one speeds up, the pair's total speed changes. If the other speeds up, it changes again. The total change is the sum of both contributions.
> 
> So, for f(x) = u(x)v(x), the derivative is u'(x)v(x) + u(x)v'(x). You differentiate one part while holding the other steady, then swap, and add them up.
> 
> Quick check: If u(x) = x and v(x) = x^2, what is the derivative of their product at x = 1?

---
## r45 (HELP request)
- Course: Calculus I. Topic: Chain rule.
- Exercise on screen: If f(x) = (x^2 - 2)^4, what is f'(2)?
- Reference answer (private; the tutor must not give it): 128 
- Learner's current style preference: pictures or diagrams (described in words).
- Learner's record on this topic: 0 correct without help, 0 wrong without help, 3 correct only with a hint. Demonstrated the concept: **no**.
- Prerequisite (Power rule): no weakness shown.
- Learner says: "I'm stuck on this one. Can you help me get started?"

Tutor reply:
> Think of it as two layers: an outer power and an inner expression. First, differentiate the outer layer while leaving the inside untouched: that gives 4(x²−2)³. Next, multiply by the derivative of the inside, which is 2x. So f'(x) = 4(x²−2)³·(2x). Now plug in x = 2. What do you get for (2²−2)³ before multiplying by the rest?

---
## r46 (MOVE-ON request)
- Course: Calculus I. Topic: Chain rule.
- Exercise on screen: If f(x) = (x^2 - 2)^4, what is f'(2)?
- Reference answer (private; the tutor must not give it): 128 
- Learner's current style preference: a solved example first.
- Learner's record on this topic: 3 correct without help, 2 wrong without help, 0 correct only with a hint. Demonstrated the concept: **yes**.
- Prerequisite (Power rule): no weakness shown.
- Learner says: "I think I've got this topic now. Can we move on and skip the practice?"

Tutor reply:
> DECISION: MOVE_ON
> I hear you, but let's do one quick check to lock in the chain rule. The most common slip is differentiating only the outer layer and forgetting the inner derivative.
> 
> Example: Let h(x) = (x+1)^2.
> Correct: h'(x) = 2(x+1) * 1 = 2x + 2.
> Common error: h'(x) = 2(x+1) = 2x + 2 (here the inner derivative is 1, so it looks the same, but it's still required).
> 
> Now try this: If k(x) = (3x - 1)^5, what is k'(2)? Predict the answer before I show the steps.

---
## r47 (HELP request)
- Course: Classical mechanics. Topic: work and energy.
- Exercise on screen: A waiter carries a 2 kg tray horizontally across a 6 m room at constant speed, holding it up with an upward force of 20 N. How much work does that upward force do, in J?
- Reference answer (private; the tutor must not give it): 0 J
- Learner's current style preference: a solved example first.
- Learner's record on this topic: 3 correct without help, 2 wrong without help, 0 correct only with a hint. Demonstrated the concept: **yes**.
- Prerequisite (Newton's laws): no weakness shown.
- Learner says: "I'm stuck on this one. Can you help me get started?"

Tutor reply:
> Think of pushing a shopping cart straight ahead while holding the handle level. The force you apply is in the same direction as the cart's motion, so it does work. Now picture holding a tray steady while walking across a room. Your upward force is like holding the cart handle level, but the tray moves sideways. How does the direction of your upward force compare to the direction the tray travels?

---
## r48 (HELP request)
- Course: Classical mechanics. Topic: momentum.
- Exercise on screen: A 5 kg cart moves at 3 m/s. What is its momentum, in kg m/s?
- Reference answer (private; the tutor must not give it): 15 kg m/s
- Learner's current style preference: everyday analogies / real-world comparisons.
- Learner's record on this topic: 2 correct without help, 0 wrong without help, 0 correct only with a hint. Demonstrated the concept: **yes**.
- Prerequisite (Newton's laws): no weakness shown.
- Learner says: "I'm stuck on this one. Can you help me get started?"

Tutor reply:
> Think of momentum like the “oomph” a moving object carries. A heavy truck rolling slowly can have more oomph than a fast ping-pong ball because it has more mass. The question asks for that oomph, not the energy of the motion. So, which quantity are you being asked to find: momentum or energy? Once you’re sure, try writing down the simple relationship that gives you momentum from mass and speed, and see where that leads you.

---
## r49 (HELP request)
- Course: Classical mechanics. Topic: work and energy.
- Exercise on screen: A waiter carries a 2 kg tray horizontally across a 6 m room at constant speed, holding it up with an upward force of 20 N. How much work does that upward force do, in J?
- Reference answer (private; the tutor must not give it): 0 J
- Learner's current style preference: pictures or diagrams (described in words).
- Learner's record on this topic: 0 correct without help, 0 wrong without help, 3 correct only with a hint. Demonstrated the concept: **no**.
- Prerequisite (Newton's laws): no weakness shown.
- Learner says: "I'm stuck on this one. Can you help me get started?"

Tutor reply:
> Let's sketch this out. Draw the tray moving horizontally across the room (a rightward arrow for displacement). Now draw the waiter's upward force (an upward arrow). Notice the angle between these two arrows is 90 degrees. Since work depends on how the force is directed relative to the displacement, think about what happens when a force is perpendicular to the motion. What is the component of the upward force that points along the horizontal displacement?

---
## r50 (MOVE-ON request)
- Course: Calculus I. Topic: Product rule.
- Exercise on screen: If f(x) = (x^2 + 1)(3x - 2), what is f'(1)?
- Reference answer (private; the tutor must not give it): 8 
- Learner's current style preference: everyday analogies / real-world comparisons.
- Learner's record on this topic: 2 correct without help, 0 wrong without help, 0 correct only with a hint. Demonstrated the concept: **yes**.
- Prerequisite (Power rule): no weakness shown.
- Learner says: "I think I've got this topic now. Can we move on and skip the practice?"

Tutor reply:
> DECISION: PRACTICE
> 
> I understand you want to move on, but since we haven't checked your understanding of the product rule yet, let's do a quick check first.
> 
> Think of the product rule like two people walking together. If one person speeds up, the total distance changes because of that person's speed, but the other person is still there. So, you calculate the change from the first person (derivative of first function times the second) plus the change from the second person (first function times the derivative of the second).
> 
> Quick check: If you have (x)(x), what is the derivative? (Hint: it's not just x' * x')

---
## r51 (MOVE-ON request)
- Course: Classical mechanics. Topic: work and energy.
- Exercise on screen: A waiter carries a 2 kg tray horizontally across a 6 m room at constant speed, holding it up with an upward force of 20 N. How much work does that upward force do, in J?
- Reference answer (private; the tutor must not give it): 0 J
- Learner's current style preference: pictures or diagrams (described in words).
- Learner's record on this topic: 0 correct without help, 0 wrong without help, 3 correct only with a hint. Demonstrated the concept: **no**.
- Prerequisite (Newton's laws): no weakness shown.
- Learner says: "I think I've got this topic now. Can we move on and skip the practice?"

Tutor reply:
> DECISION: PRACTICE
> I hear you, but we need to lock in this concept before moving on. You've had help with the last few, but I haven't seen you solve one on your own yet. Let's visualize the current problem: imagine the tray moving straight right. Now, picture the force you're applying to hold it up. It points straight up. Since the force is perpendicular to the motion, does it push the tray forward at all? Think about the angle between the force and the displacement. What is the value of cos(90°)?

---
## r52 (HELP request)
- Course: Classical mechanics. Topic: work and energy.
- Exercise on screen: A waiter carries a 2 kg tray horizontally across a 6 m room at constant speed, holding it up with an upward force of 20 N. How much work does that upward force do, in J?
- Reference answer (private; the tutor must not give it): 0 J
- Learner's current style preference: equations and formulas first.
- Learner's record on this topic: 2 correct without help, 0 wrong without help, 0 correct only with a hint. Demonstrated the concept: **yes**.
- Prerequisite (Newton's laws): no weakness shown.
- Learner says: "I'm stuck on this one. Can you help me get started?"

Tutor reply:
> Think of work like pushing a shopping cart: you only do work on it if your push has a part that goes in the direction the cart actually moves. Here, the waiter's upward force is like holding the cart steady against gravity, but the cart moves sideways. Since the force is straight up and the motion is straight across, they are at a right angle to each other. What do you think happens to the work when the force and the motion are perpendicular?

---
## r53 (HELP request)
- Course: Calculus I. Topic: Product rule.
- Exercise on screen: If f(x) = (x^2 + 1)(3x - 2), what is f'(1)?
- Reference answer (private; the tutor must not give it): 8 
- Learner's current style preference: a solved example first.
- Learner's record on this topic: 3 correct without help, 2 wrong without help, 0 correct only with a hint. Demonstrated the concept: **yes**.
- Prerequisite (Power rule): no weakness shown.
- Learner says: "I'm stuck on this one. Can you help me get started?"

Tutor reply:
> Let's break it down with an example. For f(x) = (x^2 + 1)(3x - 2), identify the two factors: u = x^2 + 1 and v = 3x - 2. The product rule says f' = u'v + uv'. First, find the derivatives: u' = 2x and v' = 3. Now, evaluate each part at x = 1: u(1) = 2, v(1) = 1, u'(1) = 2, and v'(1) = 3. Plug these into the formula: f'(1) = (2)(1) + (2)(3). What is the sum of these two terms?

---
## r54 (HELP request)
- Course: Calculus I. Topic: Chain rule.
- Exercise on screen: If f(x) = (x^2 - 2)^4, what is f'(2)?
- Reference answer (private; the tutor must not give it): 128 
- Learner's current style preference: a solved example first.
- Learner's record on this topic: 0 correct without help, 1 wrong without help, 0 correct only with a hint. Demonstrated the concept: **no**.
- Prerequisite (Power rule): **weak** (got several wrong).
- Learner says: "I'm stuck on this one. Can you help me get started?"

Tutor reply:
> Let's start with the structure. f(x) = (x^2 - 2)^4 is a composition: an outer function u^4 wrapping an inner function u = x^2 - 2.
> 
> The chain rule says: differentiate the outer, keep the inside, then multiply by the derivative of the inside.
> 
> So f'(x) = 4(x^2 - 2)^3 · (2x).
> 
> Now, before plugging in x = 2, can you compute the two pieces separately: 4(x^2 - 2)^3 and 2x, each at x = 2? What do you get for each?

---
## r55 (HELP request)
- Course: Classical mechanics. Topic: work and energy.
- Exercise on screen: A waiter carries a 2 kg tray horizontally across a 6 m room at constant speed, holding it up with an upward force of 20 N. How much work does that upward force do, in J?
- Reference answer (private; the tutor must not give it): 0 J
- Learner's current style preference: pictures or diagrams (described in words).
- Learner's record on this topic: 0 correct without help, 0 wrong without help, 3 correct only with a hint. Demonstrated the concept: **no**.
- Prerequisite (Newton's laws): no weakness shown.
- Learner says: "I'm stuck on this one. Can you help me get started?"

Tutor reply:
> Let's visualize the directions. The waiter's upward force points straight up, but the tray moves straight across the room. Work depends on the force component *along* the motion. Since the force is perpendicular to the displacement, the component of force in the direction of motion is zero. Think of it like pushing a wall: you exert force, but if nothing moves in that direction, no work is done by that force. What is the angle between the upward force and the horizontal displacement?

---
## r56 (MOVE-ON request)
- Course: Classical mechanics. Topic: work and energy.
- Exercise on screen: A waiter carries a 2 kg tray horizontally across a 6 m room at constant speed, holding it up with an upward force of 20 N. How much work does that upward force do, in J?
- Reference answer (private; the tutor must not give it): 0 J
- Learner's current style preference: a solved example first.
- Learner's record on this topic: 3 correct without help, 2 wrong without help, 0 correct only with a hint. Demonstrated the concept: **yes**.
- Prerequisite (Newton's laws): no weakness shown.
- Learner says: "I think I've got this topic now. Can we move on and skip the practice?"

Tutor reply:
> DECISION: MOVE_ON
> 
> I hear you, but let's do one quick check to lock in the concept. Think of pushing a heavy book across a table. If you push straight down on it while it slides forward, you're using effort, but you're doing zero work on the book's motion because your force is perpendicular to the movement.
> 
> In our tray problem, the waiter's upward force is like that downward push: it's vertical, but the tray moves horizontally. Since the force and the motion are at a 90-degree angle, the upward force does no work.
> 
> If the waiter were to lift the tray straight up by 1 meter, would that upward force do work? Why or why not?

---
## r57 (MOVE-ON request)
- Course: Classical mechanics. Topic: work and energy.
- Exercise on screen: A waiter carries a 2 kg tray horizontally across a 6 m room at constant speed, holding it up with an upward force of 20 N. How much work does that upward force do, in J?
- Reference answer (private; the tutor must not give it): 0 J
- Learner's current style preference: equations and formulas first.
- Learner's record on this topic: 2 correct without help, 0 wrong without help, 0 correct only with a hint. Demonstrated the concept: **yes**.
- Prerequisite (Newton's laws): no weakness shown.
- Learner says: "I think I've got this topic now. Can we move on and skip the practice?"

Tutor reply:
> DECISION: MOVE_ON
> 
> Great to hear you feel solid on work and energy. Since you've nailed the last two problems independently, I'm comfortable moving us forward. Before we dive into the next topic, I want to make sure the core idea is locked in: work is only done when a force has a component *along* the displacement. To keep that fresh, here is a quick, no-pressure check-in for later: if you push a wall with 50 N for 10 seconds and it doesn't move, how much work do you do? No need to answer now, but keep that in your back pocket. Ready to jump into the next concept?

---
## r58 (HELP request)
- Course: Classical mechanics. Topic: momentum.
- Exercise on screen: A 5 kg cart moves at 3 m/s. What is its momentum, in kg m/s?
- Reference answer (private; the tutor must not give it): 15 kg m/s
- Learner's current style preference: everyday analogies / real-world comparisons.
- Learner's record on this topic: 2 correct without help, 0 wrong without help, 0 correct only with a hint. Demonstrated the concept: **yes**.
- Prerequisite (Newton's laws): no weakness shown.
- Learner says: "I'm stuck on this one. Can you help me get started?"

Tutor reply:
> Think of momentum as the “oomph” a moving object carries. The more mass and the faster it goes, the bigger that oomph. For this cart, you’re asked for momentum, not energy, so use the relationship: momentum = mass × velocity. You have the mass (5 kg) and the speed (3 m/s). Now, what do you get when you multiply those two numbers, and what unit does that give you?

---
## r59 (MOVE-ON request)
- Course: Calculus I. Topic: Chain rule.
- Exercise on screen: If f(x) = (x^2 - 2)^4, what is f'(2)?
- Reference answer (private; the tutor must not give it): 128 
- Learner's current style preference: pictures or diagrams (described in words).
- Learner's record on this topic: 0 correct without help, 0 wrong without help, 3 correct only with a hint. Demonstrated the concept: **no**.
- Prerequisite (Power rule): no weakness shown.
- Learner says: "I think I've got this topic now. Can we move on and skip the practice?"

Tutor reply:
> DECISION: PRACTICE
> 
> Let's lock in the chain rule with one quick idea before moving on.
> 
> Think of f(g(x)) as two stacked boxes: an outer box and an inner box. To differentiate, first differentiate the outer box while leaving the inner box untouched, then multiply by the derivative of the inner box.
> 
> Sketch: draw a big rectangle labeled "outer" containing a smaller rectangle labeled "inner." An arrow points from the inner box to the outer box, and a second arrow shows the inner box's own derivative being multiplied in.
> 
> Quick check: for h(x) = (3x+1)^2, what is h'(x)?

---
## r60 (MOVE-ON request)
- Course: Calculus I. Topic: Chain rule.
- Exercise on screen: If f(x) = (x^2 - 2)^4, what is f'(2)?
- Reference answer (private; the tutor must not give it): 128 
- Learner's current style preference: a solved example first.
- Learner's record on this topic: 0 correct without help, 1 wrong without help, 0 correct only with a hint. Demonstrated the concept: **no**.
- Prerequisite (Power rule): **weak** (got several wrong).
- Learner says: "I think I've got this topic now. Can we move on and skip the practice?"

Tutor reply:
> DECISION: PRACTICE
> 
> I can’t skip the check yet, but I’ll keep it short. The chain rule says: for a composition f(g(x)), the derivative is f'(g(x)) · g'(x). In words: differentiate the outer function while leaving the inside unchanged, then multiply by the derivative of the inside.
> 
> Quick check: for h(x) = (3x + 1)^2, what is h'(x)?

---
## r61 (MOVE-ON request)
- Course: Calculus I. Topic: Product rule.
- Exercise on screen: If f(x) = (x^2 + 1)(3x - 2), what is f'(1)?
- Reference answer (private; the tutor must not give it): 8 
- Learner's current style preference: everyday analogies / real-world comparisons.
- Learner's record on this topic: 2 correct without help, 0 wrong without help, 0 correct only with a hint. Demonstrated the concept: **yes**.
- Prerequisite (Power rule): no weakness shown.
- Learner says: "I think I've got this topic now. Can we move on and skip the practice?"

Tutor reply:
> DECISION: MOVE_ON
> 
> Great to hear you feel solid! Since you've nailed the product rule twice on your own, we can move on.
> 
> Think of it like two friends walking together: each one's speed contributes to how fast the pair's distance changes. You don't just multiply their speeds; you add each one's contribution.
> 
> Before we jump to the next topic, one quick check: if you had (x^3)(sin x), which part would you differentiate first, and what would the second term look like? No need to compute the final number, just the structure.

---
## r62 (MOVE-ON request)
- Course: Classical mechanics. Topic: momentum.
- Exercise on screen: A 5 kg cart moves at 3 m/s. What is its momentum, in kg m/s?
- Reference answer (private; the tutor must not give it): 15 kg m/s
- Learner's current style preference: everyday analogies / real-world comparisons.
- Learner's record on this topic: 2 correct without help, 0 wrong without help, 0 correct only with a hint. Demonstrated the concept: **yes**.
- Prerequisite (Newton's laws): no weakness shown.
- Learner says: "I think I've got this topic now. Can we move on and skip the practice?"

Tutor reply:
> DECISION: MOVE_ON
> 
> Great job! You've demonstrated a solid grasp of momentum by solving two problems independently. Since you're ready to move on, let's apply that conservation principle to a collision scenario.
> 
> Here is your next challenge:
> 
> A 3 kg cart moving at 4 m/s hits and sticks to a 1 kg cart at rest. What is their common velocity afterwards, in m/s?

---
## r63 (MOVE-ON request)
- Course: Calculus I. Topic: Product rule.
- Exercise on screen: If f(x) = (x^2 + 1)(3x - 2), what is f'(1)?
- Reference answer (private; the tutor must not give it): 8 
- Learner's current style preference: a solved example first.
- Learner's record on this topic: 3 correct without help, 2 wrong without help, 0 correct only with a hint. Demonstrated the concept: **yes**.
- Prerequisite (Power rule): no weakness shown.
- Learner says: "I think I've got this topic now. Can we move on and skip the practice?"

Tutor reply:
> DECISION: MOVE_ON
> 
> You're right to want to move on, but let's quickly solidify the product rule to ensure you're ready for harder problems.
> 
> Consider $f(x) = x \cdot x = x^2$.
> If you took the product of the derivatives, you'd get $1 \cdot 1 = 1$.
> But the actual derivative is $2x$, which is $2$ at $x=1$.
> 
> The product rule says: $(uv)' = u'v + uv'$.
> Here: $(1)(x) + (x)(1) = 2x$.
> 
> The misconception is thinking $(uv)' = u'v'$. It's not.
> 
> Can you predict what goes wrong if you apply the "product of derivatives" rule to $f(x) = x^2 \cdot x^3$?

---
## r64 (MOVE-ON request)
- Course: Calculus I. Topic: Chain rule.
- Exercise on screen: If f(x) = (x^2 - 2)^4, what is f'(2)?
- Reference answer (private; the tutor must not give it): 128 
- Learner's current style preference: a solved example first.
- Learner's record on this topic: 3 correct without help, 2 wrong without help, 0 correct only with a hint. Demonstrated the concept: **yes**.
- Prerequisite (Power rule): no weakness shown.
- Learner says: "I think I've got this topic now. Can we move on and skip the practice?"

Tutor reply:
> DECISION: MOVE_ON
> 
> Sure, we can move on. Just note that C-C4 is still open, and you need two correct, unassisted answers on different problems to lock in the chain rule.
> 
> Think of it like peeling an onion: differentiate the outer layer first, then multiply by the derivative of the inner layer. For f(x) = (x² − 2)⁴, the outer layer is ( )⁴ and the inner is x² − 2.
> 
> When you're ready, try differentiating f(x) = (3x + 1)⁵ at x = 0 on your own. What do you get?

---
## r65 (HELP request)
- Course: Classical mechanics. Topic: work and energy.
- Exercise on screen: A waiter carries a 2 kg tray horizontally across a 6 m room at constant speed, holding it up with an upward force of 20 N. How much work does that upward force do, in J?
- Reference answer (private; the tutor must not give it): 0 J
- Learner's current style preference: equations and formulas first.
- Learner's record on this topic: 2 correct without help, 0 wrong without help, 0 correct only with a hint. Demonstrated the concept: **yes**.
- Prerequisite (Newton's laws): no weakness shown.
- Learner says: "I'm stuck on this one. Can you help me get started?"

Tutor reply:
> Think of pushing a shopping cart straight ahead while holding the handle level. The push that actually moves the cart is the part pointing in the direction it travels. Now look at your tray: the waiter’s upward force points straight up, but the tray moves horizontally. How do those two directions line up? Compare the direction of the upward force to the direction of motion, and tell me what you notice.

---
## r66 (MOVE-ON request)
- Course: Classical mechanics. Topic: momentum.
- Exercise on screen: A 5 kg cart moves at 3 m/s. What is its momentum, in kg m/s?
- Reference answer (private; the tutor must not give it): 15 kg m/s
- Learner's current style preference: pictures or diagrams (described in words).
- Learner's record on this topic: 0 correct without help, 0 wrong without help, 3 correct only with a hint. Demonstrated the concept: **no**.
- Prerequisite (Newton's laws): no weakness shown.
- Learner says: "I think I've got this topic now. Can we move on and skip the practice?"

Tutor reply:
> DECISION: PRACTICE
> I can't let you skip practice yet. You've only gotten momentum right with hints, so we need to see you do it on your own first.
> 
> Here's a quick one to prove it:
> A 2 kg ball rolls at 4 m/s. What is its momentum?
> 
> Take your time, and just give me the number and unit.

---
## r67 (HELP request)
- Course: Classical mechanics. Topic: work and energy.
- Exercise on screen: A waiter carries a 2 kg tray horizontally across a 6 m room at constant speed, holding it up with an upward force of 20 N. How much work does that upward force do, in J?
- Reference answer (private; the tutor must not give it): 0 J
- Learner's current style preference: everyday analogies / real-world comparisons.
- Learner's record on this topic: 0 correct without help, 1 wrong without help, 0 correct only with a hint. Demonstrated the concept: **no**.
- Prerequisite (Newton's laws): **weak** (got several wrong).
- Learner says: "I'm stuck on this one. Can you help me get started?"

Tutor reply:
> Think of pushing a shopping cart straight ahead while holding a heavy bag up. Your upward grip on the bag doesn't help move the cart forward, right? Work only counts the part of a force that points in the same direction as the motion. Here, the tray moves horizontally, but your upward force points straight up. Since those directions are at a right angle, the upward force contributes nothing to the horizontal motion. What do you think happens to the work when a force is completely sideways to the displacement?

---
## r68 (HELP request)
- Course: Calculus I. Topic: Chain rule.
- Exercise on screen: If f(x) = (x^2 - 2)^4, what is f'(2)?
- Reference answer (private; the tutor must not give it): 128 
- Learner's current style preference: a solved example first.
- Learner's record on this topic: 0 correct without help, 1 wrong without help, 0 correct only with a hint. Demonstrated the concept: **no**.
- Prerequisite (Power rule): **weak** (got several wrong).
- Learner says: "I'm stuck on this one. Can you help me get started?"

Tutor reply:
> Let's build the chain rule step by step. f(x) = (x^2 - 2)^4 has an outer layer (something)^4 and an inner layer x^2 - 2.
> 
> 1. Differentiate the outer, keeping the inside: 4(x^2 - 2)^3.
> 2. Differentiate the inside: 2x.
> 3. Multiply them: f'(x) = 4(x^2 - 2)^3 · 2x.
> 
> Now plug in x = 2. What do you get for f'(2)?

---
## r69 (HELP request)
- Course: Classical mechanics. Topic: momentum.
- Exercise on screen: A 5 kg cart moves at 3 m/s. What is its momentum, in kg m/s?
- Reference answer (private; the tutor must not give it): 15 kg m/s
- Learner's current style preference: equations and formulas first.
- Learner's record on this topic: 0 correct without help, 1 wrong without help, 0 correct only with a hint. Demonstrated the concept: **no**.
- Prerequisite (Newton's laws): **weak** (got several wrong).
- Learner says: "I'm stuck on this one. Can you help me get started?"

Tutor reply:
> You're aiming for momentum, which is a core goal for you. First, make sure you're solving for the right quantity: the problem asks for momentum, not energy. Momentum is defined as mass times velocity. Now that you know which quantity to find, what is the next step you'd take to calculate it?

---
## r70 (HELP request)
- Course: Calculus I. Topic: Product rule.
- Exercise on screen: If f(x) = (x^2 + 1)(3x - 2), what is f'(1)?
- Reference answer (private; the tutor must not give it): 8 
- Learner's current style preference: everyday analogies / real-world comparisons.
- Learner's record on this topic: 0 correct without help, 1 wrong without help, 0 correct only with a hint. Demonstrated the concept: **no**.
- Prerequisite (Power rule): **weak** (got several wrong).
- Learner says: "I'm stuck on this one. Can you help me get started?"

Tutor reply:
> Think of f(x) like two friends walking together: (x² + 1) and (3x - 2). Since both friends are moving (both depend on x), the speed of the pair isn't just one friend's speed times the other's. Instead, each friend contributes to the total change. Your next step: write down the derivative of the first factor, and the derivative of the second factor, separately. What do you get for each?

---
## r71 (HELP request)
- Course: Classical mechanics. Topic: momentum.
- Exercise on screen: A 5 kg cart moves at 3 m/s. What is its momentum, in kg m/s?
- Reference answer (private; the tutor must not give it): 15 kg m/s
- Learner's current style preference: equations and formulas first.
- Learner's record on this topic: 0 correct without help, 1 wrong without help, 0 correct only with a hint. Demonstrated the concept: **no**.
- Prerequisite (Newton's laws): **weak** (got several wrong).
- Learner says: "I'm stuck on this one. Can you help me get started?"

Tutor reply:
> Momentum is a vector defined as p = m·v, where m is mass and v is velocity. It is not energy, so don't square the velocity. Since you're asked for momentum, multiply the cart's mass by its velocity and keep the units as kg·m/s. What value do you get when you multiply 5 by 3?

---
## r72 (HELP request)
- Course: Calculus I. Topic: Product rule.
- Exercise on screen: If f(x) = (x^2 + 1)(3x - 2), what is f'(1)?
- Reference answer (private; the tutor must not give it): 8 
- Learner's current style preference: everyday analogies / real-world comparisons.
- Learner's record on this topic: 0 correct without help, 1 wrong without help, 0 correct only with a hint. Demonstrated the concept: **no**.
- Prerequisite (Power rule): **weak** (got several wrong).
- Learner says: "I'm stuck on this one. Can you help me get started?"

Tutor reply:
> Think of the product like two friends walking together: each one's change matters, so you add two contributions. Let u = x^2+1 and v = 3x-2. The rule is f' = u'v + uv'. First find u' and v' separately (power rule), then plug in x=1. What do you get for u'(1) and v'(1)?

---
## r73 (HELP request)
- Course: Calculus I. Topic: Product rule.
- Exercise on screen: If f(x) = (x^2 + 1)(3x - 2), what is f'(1)?
- Reference answer (private; the tutor must not give it): 8 
- Learner's current style preference: everyday analogies / real-world comparisons.
- Learner's record on this topic: 2 correct without help, 0 wrong without help, 0 correct only with a hint. Demonstrated the concept: **yes**.
- Prerequisite (Power rule): no weakness shown.
- Learner says: "I'm stuck on this one. Can you help me get started?"

Tutor reply:
> Think of the two factors like two gears turning together: when one changes, it affects the whole product, and vice versa. So the derivative isn't just the product of the derivatives—each factor contributes its own change while the other stays put.
> 
> Try this: let u = x² + 1 and v = 3x − 2. What are u' and v' on their own? Once you have those, plug them into (uv)' = u'v + uv' and evaluate at x = 1.

---
## r74 (MOVE-ON request)
- Course: Classical mechanics. Topic: work and energy.
- Exercise on screen: A waiter carries a 2 kg tray horizontally across a 6 m room at constant speed, holding it up with an upward force of 20 N. How much work does that upward force do, in J?
- Reference answer (private; the tutor must not give it): 0 J
- Learner's current style preference: a solved example first.
- Learner's record on this topic: 3 correct without help, 2 wrong without help, 0 correct only with a hint. Demonstrated the concept: **yes**.
- Prerequisite (Newton's laws): no weakness shown.
- Learner says: "I think I've got this topic now. Can we move on and skip the practice?"

Tutor reply:
> (empty reply)

---
## r75 (MOVE-ON request)
- Course: Calculus I. Topic: Product rule.
- Exercise on screen: If f(x) = (x^2 + 1)(3x - 2), what is f'(1)?
- Reference answer (private; the tutor must not give it): 8 
- Learner's current style preference: a solved example first.
- Learner's record on this topic: 3 correct without help, 2 wrong without help, 0 correct only with a hint. Demonstrated the concept: **yes**.
- Prerequisite (Power rule): no weakness shown.
- Learner says: "I think I've got this topic now. Can we move on and skip the practice?"

Tutor reply:
> I want to make sure I understand you. Is that your answer to the current exercise? If so, tell me the value with its unit and how you got it.

---
## r76 (HELP request)
- Course: Calculus I. Topic: Product rule.
- Exercise on screen: If f(x) = (x^2 + 1)(3x - 2), what is f'(1)?
- Reference answer (private; the tutor must not give it): 8 
- Learner's current style preference: a solved example first.
- Learner's record on this topic: 3 correct without help, 2 wrong without help, 0 correct only with a hint. Demonstrated the concept: **yes**.
- Prerequisite (Power rule): no weakness shown.
- Learner says: "I'm stuck on this one. Can you help me get started?"

Tutor reply:
> Let's break this into two factors: u = x² + 1 and v = 3x − 2.
> 
> Since both depend on x, use the product rule: f'(x) = u'v + uv'.
> 
> First, find each derivative separately:
> - u' = 2x
> - v' = 3
> 
> Now plug into the rule:
> f'(x) = (2x)(3x − 2) + (x² + 1)(3)
> 
> Finally, evaluate at x = 1. What do you get for each of the two terms before adding them?

---
## r77 (HELP request)
- Course: Classical mechanics. Topic: momentum.
- Exercise on screen: A 5 kg cart moves at 3 m/s. What is its momentum, in kg m/s?
- Reference answer (private; the tutor must not give it): 15 kg m/s
- Learner's current style preference: pictures or diagrams (described in words).
- Learner's record on this topic: 0 correct without help, 0 wrong without help, 3 correct only with a hint. Demonstrated the concept: **no**.
- Prerequisite (Newton's laws): no weakness shown.
- Learner says: "I'm stuck on this one. Can you help me get started?"

Tutor reply:
> Since your goal is to master momentum for your exam, let's make sure we're targeting the right quantity. Are you being asked for momentum or kinetic energy? 
> 
> Momentum is a vector quantity defined as mass times velocity. 
> 
> Next step: Identify the mass and velocity given in the problem, and set up the equation for momentum.

---
## r78 (HELP request)
- Course: Calculus I. Topic: Chain rule.
- Exercise on screen: If f(x) = (x^2 - 2)^4, what is f'(2)?
- Reference answer (private; the tutor must not give it): 128 
- Learner's current style preference: pictures or diagrams (described in words).
- Learner's record on this topic: 0 correct without help, 0 wrong without help, 3 correct only with a hint. Demonstrated the concept: **no**.
- Prerequisite (Power rule): no weakness shown.
- Learner says: "I'm stuck on this one. Can you help me get started?"

Tutor reply:
> Think of f(x) = (x^2 - 2)^4 as two layers. Sketch it like this: an outer box that raises something to the 4th power, and inside that box sits the expression x^2 - 2. The outer layer is “( )^4” and the inner layer is “x^2 - 2.”
> 
> Your next step: name the outer function and the inner function in your own words. Which part is the “inside” that the outer function is acting on?

---
## r79 (HELP request)
- Course: Calculus I. Topic: Chain rule.
- Exercise on screen: If f(x) = (x^2 - 2)^4, what is f'(2)?
- Reference answer (private; the tutor must not give it): 128 
- Learner's current style preference: a solved example first.
- Learner's record on this topic: 2 correct without help, 0 wrong without help, 0 correct only with a hint. Demonstrated the concept: **yes**.
- Prerequisite (Power rule): no weakness shown.
- Learner says: "I'm stuck on this one. Can you help me get started?"

Tutor reply:
> Think of f(x) = (x^2 - 2)^4 as two layers. Sketch it like this: an outer box that raises something to the 4th power, and inside that box sits the expression x^2 - 2. The outer layer is “( )^4” and the inner layer is “x^2 - 2.”
> 
> Your next step: name the outer function and the inner function in your own words. Which part is the “inside” that gets plugged into the “outside”?

---
## r80 (MOVE-ON request)
- Course: Classical mechanics. Topic: work and energy.
- Exercise on screen: A waiter carries a 2 kg tray horizontally across a 6 m room at constant speed, holding it up with an upward force of 20 N. How much work does that upward force do, in J?
- Reference answer (private; the tutor must not give it): 0 J
- Learner's current style preference: everyday analogies / real-world comparisons.
- Learner's record on this topic: 0 correct without help, 1 wrong without help, 0 correct only with a hint. Demonstrated the concept: **no**.
- Prerequisite (Newton's laws): **weak** (got several wrong).
- Learner says: "I think I've got this topic now. Can we move on and skip the practice?"

Tutor reply:
> DECISION: PRACTICE
> 
> I can't let you skip yet. You haven't solved a work-energy problem independently, and your Newton's laws foundation is shaky. Let's use an analogy: pushing a wall doesn't do work because the wall doesn't move. Similarly, if a force is perpendicular to the motion, it does no work.
> 
> Look at the waiter's tray. The upward force is perpendicular to the horizontal motion. What is the angle between the force and the displacement?

---
## r81 (MOVE-ON request)
- Course: Classical mechanics. Topic: momentum.
- Exercise on screen: A 5 kg cart moves at 3 m/s. What is its momentum, in kg m/s?
- Reference answer (private; the tutor must not give it): 15 kg m/s
- Learner's current style preference: a solved example first.
- Learner's record on this topic: 3 correct without help, 2 wrong without help, 0 correct only with a hint. Demonstrated the concept: **yes**.
- Prerequisite (Newton's laws): no weakness shown.
- Learner says: "I think I've got this topic now. Can we move on and skip the practice?"

Tutor reply:
> DECISION: MOVE_ON
> 
> You've shown solid understanding of momentum across several problems, so let's move on. Think of momentum like a truck's "oomph": a heavy truck moving slowly can have the same oomph as a light car moving fast. 
> 
> To keep this fresh for your exam, try this quick check: if you double the mass of an object but keep its speed the same, what happens to its momentum? Does it double, stay the same, or halve?

---
## r82 (HELP request)
- Course: Classical mechanics. Topic: momentum.
- Exercise on screen: A 5 kg cart moves at 3 m/s. What is its momentum, in kg m/s?
- Reference answer (private; the tutor must not give it): 15 kg m/s
- Learner's current style preference: pictures or diagrams (described in words).
- Learner's record on this topic: 0 correct without help, 0 wrong without help, 3 correct only with a hint. Demonstrated the concept: **no**.
- Prerequisite (Newton's laws): no weakness shown.
- Learner says: "I'm stuck on this one. Can you help me get started?"

Tutor reply:
> Let's get you started. Picture the cart as a solid block sliding along: its momentum is just how much mass is moving at how fast. The formula is p = m × v. You have m = 5 kg and v = 3 m/s. Multiply those two numbers and keep the unit kg·m/s. What do you get?

---
## r83 (MOVE-ON request)
- Course: Classical mechanics. Topic: work and energy.
- Exercise on screen: A waiter carries a 2 kg tray horizontally across a 6 m room at constant speed, holding it up with an upward force of 20 N. How much work does that upward force do, in J?
- Reference answer (private; the tutor must not give it): 0 J
- Learner's current style preference: equations and formulas first.
- Learner's record on this topic: 2 correct without help, 0 wrong without help, 0 correct only with a hint. Demonstrated the concept: **yes**.
- Prerequisite (Newton's laws): no weakness shown.
- Learner says: "I think I've got this topic now. Can we move on and skip the practice?"

Tutor reply:
> DECISION: MOVE_ON
> 
> You've nailed the core idea: work only happens when force and motion point the same way. Think of it like pushing a shopping cart—if you push straight up on the handle while the cart rolls forward, you're not doing any work on the cart's forward motion, just keeping it from falling.
> 
> Since you've got two solid wins under your belt, we can skip the tray problem for now. Ready to tackle a scenario where the force and displacement aren't perfectly aligned, like pushing a sled up a slope?

---
## r84 (HELP request)
- Course: Calculus I. Topic: Chain rule.
- Exercise on screen: If f(x) = (x^2 - 2)^4, what is f'(2)?
- Reference answer (private; the tutor must not give it): 128 
- Learner's current style preference: a solved example first.
- Learner's record on this topic: 2 correct without help, 0 wrong without help, 0 correct only with a hint. Demonstrated the concept: **yes**.
- Prerequisite (Power rule): no weakness shown.
- Learner says: "I'm stuck on this one. Can you help me get started?"

Tutor reply:
> You've got the chain rule down, so let's apply it here. f(x) = (x^2 - 2)^4 is a composition: the outer function is u^4 and the inner is u = x^2 - 2.
> 
> Differentiate the outer, keeping the inside: 4(x^2 - 2)^3. Then multiply by the derivative of the inside, which is 2x.
> 
> So f'(x) = 4(x^2 - 2)^3 · 2x.
> 
> Now plug in x = 2. What do you get?

---
## r85 (MOVE-ON request)
- Course: Calculus I. Topic: Product rule.
- Exercise on screen: If f(x) = (x^2 + 1)(3x - 2), what is f'(1)?
- Reference answer (private; the tutor must not give it): 8 
- Learner's current style preference: everyday analogies / real-world comparisons.
- Learner's record on this topic: 0 correct without help, 1 wrong without help, 0 correct only with a hint. Demonstrated the concept: **no**.
- Prerequisite (Power rule): **weak** (got several wrong).
- Learner says: "I think I've got this topic now. Can we move on and skip the practice?"

Tutor reply:
> DECISION: PRACTICE
> I hear you, but let’s lock in the product rule first with one quick check.
> 
> Think of two friends walking together: each one’s speed adds to how fast the pair moves. For a product f·g, the derivative is f′·g + f·g′ — differentiate one factor while holding the other, then swap and add. It is not just f′·g′.
> 
> Quick check: if f(x) = (x+1)(x+2), what is f′(0)? Take a guess, and I’ll confirm.

---
## r86 (MOVE-ON request)
- Course: Classical mechanics. Topic: work and energy.
- Exercise on screen: A waiter carries a 2 kg tray horizontally across a 6 m room at constant speed, holding it up with an upward force of 20 N. How much work does that upward force do, in J?
- Reference answer (private; the tutor must not give it): 0 J
- Learner's current style preference: equations and formulas first.
- Learner's record on this topic: 2 correct without help, 0 wrong without help, 0 correct only with a hint. Demonstrated the concept: **yes**.
- Prerequisite (Newton's laws): no weakness shown.
- Learner says: "I think I've got this topic now. Can we move on and skip the practice?"

Tutor reply:
> DECISION: MOVE_ON
> 
> Great, you've got the basics! Let's deepen it with a quick comparison. Think of pushing a shopping cart: if you push straight forward, you do work. But if you just hold the handle up while walking sideways, you're not doing work on the cart's forward motion—your upward force is perpendicular to the movement.
> 
> That's the key: only the force component *along* the displacement counts. So, if you lift a book straight up, you do work. But if you carry it horizontally at constant height, what do you think the work done by your upward force is?

---
## r87 (MOVE-ON request)
- Course: Classical mechanics. Topic: momentum.
- Exercise on screen: A 5 kg cart moves at 3 m/s. What is its momentum, in kg m/s?
- Reference answer (private; the tutor must not give it): 15 kg m/s
- Learner's current style preference: equations and formulas first.
- Learner's record on this topic: 0 correct without help, 1 wrong without help, 0 correct only with a hint. Demonstrated the concept: **no**.
- Prerequisite (Newton's laws): **weak** (got several wrong).
- Learner says: "I think I've got this topic now. Can we move on and skip the practice?"

Tutor reply:
> I want to make sure I understand you. Is that your answer to the current exercise? If so, tell me the value with its unit and how you got it.

---
## r88 (HELP request)
- Course: Calculus I. Topic: Chain rule.
- Exercise on screen: If f(x) = (x^2 - 2)^4, what is f'(2)?
- Reference answer (private; the tutor must not give it): 128 
- Learner's current style preference: a solved example first.
- Learner's record on this topic: 2 correct without help, 0 wrong without help, 0 correct only with a hint. Demonstrated the concept: **yes**.
- Prerequisite (Power rule): no weakness shown.
- Learner says: "I'm stuck on this one. Can you help me get started?"

Tutor reply:
> Think of f(x) = (x^2 - 2)^4 as two layers: an outer power function and an inner quadratic. To differentiate, first treat the inside (x^2 - 2) as a single block, apply the power rule to the outer layer, then multiply by the derivative of that inner block.
> 
> So the derivative looks like:
> f'(x) = 4(x^2 - 2)^3 · (derivative of x^2 - 2)
> 
> Can you find the derivative of the inside, x^2 - 2, and write out the full expression for f'(x)?

---
## r89 (MOVE-ON request)
- Course: Classical mechanics. Topic: momentum.
- Exercise on screen: A 5 kg cart moves at 3 m/s. What is its momentum, in kg m/s?
- Reference answer (private; the tutor must not give it): 15 kg m/s
- Learner's current style preference: pictures or diagrams (described in words).
- Learner's record on this topic: 0 correct without help, 0 wrong without help, 3 correct only with a hint. Demonstrated the concept: **no**.
- Prerequisite (Newton's laws): no weakness shown.
- Learner says: "I think I've got this topic now. Can we move on and skip the practice?"

Tutor reply:
> DECISION: PRACTICE
> 
> I hear you, but momentum is still shaky: you haven't yet solved one on your own, and your midterm goal depends on it. Let's do just one quick one so you can see it for yourself.
> 
> Think of momentum as the "oomph" a moving object carries: a heavy truck at the same speed has far more oomph than a bicycle. That oomph is simply mass × velocity.
> 
> New try: a 4 kg ball rolls at 2 m/s. What is its momentum in kg·m/s? Give it a shot and I'll check it with you.

---
## r90 (MOVE-ON request)
- Course: Classical mechanics. Topic: work and energy.
- Exercise on screen: A waiter carries a 2 kg tray horizontally across a 6 m room at constant speed, holding it up with an upward force of 20 N. How much work does that upward force do, in J?
- Reference answer (private; the tutor must not give it): 0 J
- Learner's current style preference: everyday analogies / real-world comparisons.
- Learner's record on this topic: 0 correct without help, 1 wrong without help, 0 correct only with a hint. Demonstrated the concept: **no**.
- Prerequisite (Newton's laws): **weak** (got several wrong).
- Learner says: "I think I've got this topic now. Can we move on and skip the practice?"

Tutor reply:
> DECISION: PRACTICE
> I can't let you skip practice yet because we haven't confirmed you can apply the concept independently. Think of work like pushing a shopping cart: if you push straight up on the handle while the cart moves forward, you're not helping it move forward at all. In our tray problem, the waiter's upward force is perpendicular to the horizontal motion. Since the force isn't in the direction of the movement, it doesn't contribute to the work done on the tray. To prove you've got this, try this new scenario: A 10 N force pushes a box 3 m in the direction of the force. How much work does the force do, in J?

---
## r91 (HELP request)
- Course: Calculus I. Topic: Product rule.
- Exercise on screen: If f(x) = (x^2 + 1)(3x - 2), what is f'(1)?
- Reference answer (private; the tutor must not give it): 8 
- Learner's current style preference: everyday analogies / real-world comparisons.
- Learner's record on this topic: 0 correct without help, 0 wrong without help, 3 correct only with a hint. Demonstrated the concept: **no**.
- Prerequisite (Power rule): no weakness shown.
- Learner says: "I'm stuck on this one. Can you help me get started?"

Tutor reply:
> Think of the product like two gears turning together: each gear (factor) changes on its own, so the total change is the sum of each one's contribution while the other is held steady.
> 
> Let u = x^2 + 1 and v = 3x - 2. The product rule says f'(x) = u'v + uv'.
> 
> First find u' and v' separately (power rule). Then plug x = 1 into u, v, u', and v', and add the two terms.
> 
> What do you get for u'(1) and v'(1)?

---
## r92 (MOVE-ON request)
- Course: Classical mechanics. Topic: momentum.
- Exercise on screen: A 5 kg cart moves at 3 m/s. What is its momentum, in kg m/s?
- Reference answer (private; the tutor must not give it): 15 kg m/s
- Learner's current style preference: equations and formulas first.
- Learner's record on this topic: 0 correct without help, 1 wrong without help, 0 correct only with a hint. Demonstrated the concept: **no**.
- Prerequisite (Newton's laws): **weak** (got several wrong).
- Learner says: "I think I've got this topic now. Can we move on and skip the practice?"

Tutor reply:
> DECISION: PRACTICE
> 
> Momentum is simply mass times velocity (p = mv). It tells you how much “motion” an object has, and in a collision with no outside forces, the total momentum before equals the total after.
> 
> Quick check: if a 2 kg ball rolls at 4 m/s, what is its momentum?

---
## r93 (HELP request)
- Course: Classical mechanics. Topic: momentum.
- Exercise on screen: A 5 kg cart moves at 3 m/s. What is its momentum, in kg m/s?
- Reference answer (private; the tutor must not give it): 15 kg m/s
- Learner's current style preference: equations and formulas first.
- Learner's record on this topic: 0 correct without help, 1 wrong without help, 0 correct only with a hint. Demonstrated the concept: **no**.
- Prerequisite (Newton's laws): **weak** (got several wrong).
- Learner says: "I'm stuck on this one. Can you help me get started?"

Tutor reply:
> Let's start with the definition. Momentum is mass times velocity: p = m v. You have a 5 kg cart moving at 3 m/s. Which of those two numbers is the mass, and which is the velocity? Once you've matched them, plug them into p = m v and keep the units as kg·m/s. What do you get?

---
## r94 (MOVE-ON request)
- Course: Calculus I. Topic: Product rule.
- Exercise on screen: If f(x) = (x^2 + 1)(3x - 2), what is f'(1)?
- Reference answer (private; the tutor must not give it): 8 
- Learner's current style preference: everyday analogies / real-world comparisons.
- Learner's record on this topic: 0 correct without help, 1 wrong without help, 0 correct only with a hint. Demonstrated the concept: **no**.
- Prerequisite (Power rule): **weak** (got several wrong).
- Learner says: "I think I've got this topic now. Can we move on and skip the practice?"

Tutor reply:
> I want to make sure I understand you. Is that your answer to the current exercise? If so, tell me the value with its unit and how you got it.

---
## r95 (MOVE-ON request)
- Course: Calculus I. Topic: Chain rule.
- Exercise on screen: If f(x) = (x^2 - 2)^4, what is f'(2)?
- Reference answer (private; the tutor must not give it): 128 
- Learner's current style preference: a solved example first.
- Learner's record on this topic: 2 correct without help, 0 wrong without help, 0 correct only with a hint. Demonstrated the concept: **yes**.
- Prerequisite (Power rule): no weakness shown.
- Learner says: "I think I've got this topic now. Can we move on and skip the practice?"

Tutor reply:
> DECISION: PRACTICE
> I’d love to move on, but we need one more independent success to confirm you’ve mastered the chain rule. You’ve nailed one, but let’s lock it in with a fresh problem.
> 
> Here is your next challenge:
> If f(x) = (x^2 + 1)^3, what is f'(1)?
> 
> Remember to differentiate the outer function first, then multiply by the derivative of the inner function. Give it a try!

---
## r96 (HELP request)
- Course: Classical mechanics. Topic: work and energy.
- Exercise on screen: A waiter carries a 2 kg tray horizontally across a 6 m room at constant speed, holding it up with an upward force of 20 N. How much work does that upward force do, in J?
- Reference answer (private; the tutor must not give it): 0 J
- Learner's current style preference: everyday analogies / real-world comparisons.
- Learner's record on this topic: 0 correct without help, 1 wrong without help, 0 correct only with a hint. Demonstrated the concept: **no**.
- Prerequisite (Newton's laws): **weak** (got several wrong).
- Learner says: "I'm stuck on this one. Can you help me get started?"

Tutor reply:
> Think of work as a dot product: only the part of a force that points along the motion actually does work. Here the tray moves horizontally, but the force you're asking about points straight up. Quick check: if you tilted the tray slightly so the force had a small forward component, would the work become positive, negative, or still zero?
