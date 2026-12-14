# M25 industry engineering decision log

Pages read 2026-12-10. These are other organisations' results at their scale; nothing below was replicated. "Result" is what our own experiments showed.

## 1. Restrict what the verifier works out — Khan Academy
Source: [How Khan Academy Is Building a Better AI Tutor: Our Most Recent Learnings](https://blog.khanacademy.org/how-khan-academy-is-building-a-better-ai-tutor-our-most-recent-learnings/) (2026-05-06), online A/B tests.
- Their evidence: limiting the math agent to work the student had already done, "instead of also working out the remaining steps", cut latency by 400 ms and "reduced giving away the answer by 50%". A pre-check for whether verification was needed saved about 0.3 s across 1.04M threads. Adding learning history: next-item correctness +3.4% (608k threads), prerequisites +2.7% (1.36M). Several changes had no effect, including raw history in JSON.
- Our failure: M23/M24 guards missed indirect disclosure through equivalent examples.
- Adaptation: deterministic restricted instructional context (G2/G3). Selective model activation for extraction (X2) follows the pre-check idea.
- Competitor: output guard on full context (G1). Result: **not adopted.** Disclosure floor not met; blind review judged restriction worse (10 vs 6 of 42) because the masked note keeps the final operation. Our X2 trigger (call the model only when needed) did hold up: 29% fewer calls at similar F1.
- Limit: their metric, platform and model differ; the page does not describe their verification method.

## 2. Coordination has a cost that must be earned — Google Research
Source: [Towards a science of scaling agent systems](https://research.google/blog/towards-a-science-of-scaling-agent-systems-when-and-why-agent-systems-work/); [arXiv 2512.08296](https://arxiv.org/abs/2512.08296).
- Their evidence: +80.9% for centralised coordination on a parallelisable finance task; every multi-agent variant degraded a sequential planning task by 39–70%; independent agents amplified errors up to 17.2×, centralised 4.4×. (The blog says 180 configurations, the paper's current abstract 260.)
- Our history: M21–M24 found no reliable gain from generic decomposition.
- Decision: **no new multi-agent live campaign.** Specialists stay experimental unless G shows a concrete need for a separate role; G's restriction is deliberately not an agent.

## 3. Structured memory profiles — Google Memory Bank
Source: [profiles](https://docs.cloud.google.com/gemini-enterprise-agent-platform/scale/memory-bank/profiles.md.txt), [generation](https://docs.cloud.google.com/gemini-enterprise-agent-platform/scale/memory-bank/generate-memories.md.txt).
- Mechanism: schema-typed profile per scope; an LLM consolidates only when a field already has a value; background generation; revisions inspectable. Their docs say not every interaction creates a memory.
- Adaptation: arm L4 (schema profile, provenance turns, batched consolidation) is built to be this design, so L5 is compared against the managed-service pattern rather than a strawman. Result: **L4 beat our design** (22 vs 17 of 24 after blind review) at about 15× the tokens. Adopted as the recommended quality option.

## 4. Typed outputs do not make content correct — OpenAI
Source: [Structured Outputs guide](https://developers.openai.com/api/docs/guides/structured-outputs) (partly read; points past the first section are from a summary), [evaluation best practices](https://developers.openai.com/api/docs/guides/evaluation-best-practices).
- Their statement: schema conformance does not cover refusals, truncation or business rules; calibrate model judges against human labels.
- Adaptation: X1/X2 parse into a bounded schema **and** pass a semantic validator; X3 measures what the validator adds. We have no human labels, so we use no model judge. Result: **adopted.** Same replies with and without the validator: 0 vs 15 of 20 planted statements accepted; 0 unparseable replies in 164 calls.

## 5. Grade outcomes, read transcripts, distrust your graders — Anthropic; PaperBench
Source: [Demystifying evals for AI agents](https://www.anthropic.com/engineering/demystifying-evals-for-ai-agents); [PaperBench](https://arxiv.org/abs/2504.01848).
- Their evidence: one benchmark score moved from 42% to about 95% after grading bugs were fixed; balance positive and negative cases; grade each dimension separately. PaperBench measured its judge against human grading (F1 0.83) before using it.
- Our failure: M24's v1 grader had 70 of 105 failures overturned on review.
- Adaptation: graders qualified before execution with positive and negative cases plus a holdout (see the grader report); separate dimensions in L; ineligible-frame controls in E. Result: qualification found real gaps before launch, but did **not** predict live performance: the disclosure grader missed 15 of 16 reviewer-found cases. Retain blind review; build the next grader from live replies.

## 6. Idempotent mutations — Amazon Builders' Library
Source: [Making retries safe with idempotent APIs](https://aws.amazon.com/builders-library/making-retries-safe-with-idempotent-APIs/).
- Mechanism: caller-supplied request id; record the id and the mutation atomically; same id with different parameters is an error; replay returns an equivalent response.
- EduMAS: `Durable.submit` binds run id to the full spec and rejects a mismatch. Verified natively: 12 concurrent identical submissions produced one workflow, 5/5 rounds.

## 7. Outbox and replay — microservices.io, AWS, Temporal
Sources: [transactional outbox](https://microservices.io/patterns/data/transactional-outbox.html), [AWS pattern](https://docs.aws.amazon.com/prescriptive-guidance/latest/cloud-design-patterns/transactional-outbox.html), [Temporal workflow definition](https://docs.temporal.io/workflow-definition).
- Mechanism: write state and intent in one transaction; the relay is at-least-once, so consumers must be idempotent. Replay-based engines require deterministic workflow code and push model calls into activities.
- EduMAS: index intents are the outbox; we checkpoint node outputs rather than replaying code, so model non-determinism is not replayed. Verified natively against Qdrant (4/4 fault cases). Our addition: checkpoints need invalidation when the source data changes (stale replies 15/27 → 0/27).
