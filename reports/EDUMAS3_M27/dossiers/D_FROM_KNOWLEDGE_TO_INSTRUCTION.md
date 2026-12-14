# Dossier D: Giving a tutor textbooks did not make it teach better

## Problem
Retrieval is the usual answer to "make the AI more reliable". Does it help a tutor?

## Alternatives
No reference material; passages found by word and meaning search; the same plus a passage about a prerequisite, found through the course's concept graph.

## Implementation
897 passages from three openly licensed textbooks. Some popular open textbooks were excluded because their terms forbid use with generative AI, so check the terms and not just the licence badge. The library is refused at start-up if its hash does not match the committed manifest, and was checked to share no 8-word run with any evaluation question.

```bash
python scripts/m27/acquire_corpus.py && python scripts/m27/build_corpus.py && python scripts/m27/embed_corpus.py
```

## Experiment
| | None | Search | Search + graph |
|---|---|---|---|
| Correct (of 60) | 54 | 54 | 53 |
| Replies citing a source | 0 | 50 | 49 |
| Prompt tokens | 78k | 146k | 140k |

Building a third course from a textbook automatically: 14 of 17 suggested concepts were real, but only 2 of 8 prerequisite links were recovered.

## Failure analysis
The model already knew introductory physics and calculus. The failures were elsewhere: replies that solve the exercise for the student, and missed prerequisite gaps. Reference text does not address either.

## Decision
Off by default. Worth it where readers need to see a source, or where the model does not know the material.

## Limits
Introductory courses only; questions written by the developer; citations are not checked for whether they support the sentence.
