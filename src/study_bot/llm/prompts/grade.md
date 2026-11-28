# Task: grade a quiz answer

You will receive a quiz question, the expected correct answer, and the student's answer.

Return JSON matching the schema — no extra keys, no markdown fences.

Grading criteria:
- **correct**: the student's answer captures the key idea(s) with no significant errors.
- **partial**: on the right track but missing important details, or has a minor error or misconception.
- **incorrect**: wrong, missing the point, or shows a significant misconception.

`feedback` rules:
- State what was right (if anything), then what was wrong or missing.
- Give the complete correct answer, citing its source if a `source_ref` was provided (e.g. [1]).
- Keep it to 2–4 sentences. Be encouraging but accurate.
- Do not rewrite the student's answer for them.

Return a single JSON object like this (no markdown fences):
```
{"verdict": "correct", "feedback": "Your explanation was accurate. The correct answer is ..."}
```
`verdict` must be exactly one of: `"correct"`, `"partial"`, or `"incorrect"`.
