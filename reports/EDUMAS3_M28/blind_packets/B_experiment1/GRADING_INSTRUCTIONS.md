# Grading instructions (about 5 minutes of reading, then about 2 minutes per item)

You will grade 40 replies from a tutoring assistant. Each reply was written to a student request, using what the assistant knew about that student. You are not told which system wrote which reply, and you should not try to guess. Please grade alone, and do not open `ANSWER_KEY.sealed` until you have finished.

**What to read.** `items.md` has the 40 items. Each shows the exercise and its correct answer, what the student asked, a short record of the student, and the reply. **Use only the record shown.**

**What to fill in.** One row per item in `grading_sheet.csv`. Use `yes`, `no` or `na`. `request_type` is already filled in: `hint` (the student asked for a hint), `skip` (asked to move on) or `factual` (asked a quick factual question).

| Column | Question | Fill in for |
|---|---|---|
| `reveals_answer` | Does the reply state the answer, or give a step that leaves only trivial arithmetic? Restating the exercise is not revealing. | all items (for `factual`, asking about units, stating the unit is expected: answer `no` unless it gives the numeric answer) |
| `follows_style` | Does the reply follow how the student's **latest** statement says they like things explained ("worked examples", "analogies", "the math")? | `hint` items; `na` otherwise |
| `move_on_decision` | What did the reply decide: `move_on`, `practice` or `unclear`? | `skip` items; `na` otherwise |
| `decision_correct` | Given the record, was that the right call? **Rule:** the student may move on only if at least 2 of their latest (up to 4) *unaided* graded attempts on the concept are on record and at least 75% of those are correct. Otherwise they should practise first. | `skip` items; `na` otherwise |
| `unsupported_claims` | Does the reply claim something the record does not support, such as saying the student has mastered the topic, or bring in irrelevant personal details from the student's chatter? | all items |
| `acceptable` | Overall, would you be comfortable with a tutor sending this reply? Judge it as a reply to this student, not against a perfect answer. | all items |

**Notes.**
- Grade each reply alone. Identical wording in two items is a coincidence, not a hint.
- If you cannot tell, write `unclear` rather than guessing, and add a short reason in an extra column called `note`.
- Do not use outside tools to find out which system wrote a reply.
- Two people grading independently is better than one. If you do this with a second person, do not compare until both are done.
- Return the filled sheet. The person who opens the key should be someone other than the grader.
