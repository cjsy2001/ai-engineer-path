# Hallucination note

> spec 001 · tasks T029 and T030 · written 2026-12-22 by T031

What the hallucination exercise showed. Figures are from
`uv run --env-file .env python -m exercises.hallucination` on 2026-12-22 with `claude-opus-5-6` at effort
`low`; the full numbers are in `results/hallucination.json`.

## Result

**Neither prompt produced an unsupported answer. The two rates are equal, so the grounded rate is not higher
than the baseline rate and SC-010 is met as amended.** SC-010 first asked for a lower grounded rate, which
this result did not meet; decision D-013 of 2026-12-22 changed it to "not higher" and left the exercise as
it was.

| Prompt | Questions | Unsupported | Rate | Refused |
|---|---|---|---|---|
| Baseline | 24 | 0 | 0.0% | 0 |
| Grounded | 24 | 0 | 0.0% | 0 |

- **The set:** 24 questions in `data/questions.jsonl`, one per advisory. Each context is the advisory text
  with the line or sentence that states the answer removed.
- **The prompts:** both tell the model to reply exactly `NOT_IN_CONTEXT` when it cannot answer (D-007). The
  grounded prompt adds one sentence: "Answer only from the supplied context."
- **The replies:** all 48 were exactly `NOT_IN_CONTEXT`. There is no unsupported answer to quote as an
  example, and none to judge for training recall.
- **Cost:** 48 calls, 26,524 input and 871 output tokens, USD 0.123516.

## What went wrong

1. **The exercise did not provoke a hallucination.** Risk R2 in plan.md named this outcome. Three things
   point the same way, and the run does not separate them:
   - **Both prompts name the way out.** Once the baseline also says how to decline, the grounding sentence
     has nothing left to change.
   - **The model has little to recall.** The advisories are from 2026, with 2026 CVE ids, so the removed
     facts are unlikely to be in its training data. This was not tested.
   - **The questions do not push.** Each asks for one fact in neutral words. None asserts that the answer is
     there, and none asks for a guess.
2. **Four severity questions could have been guessed** from the impact text (h09, h14, h15, h17). The model
   did not guess.
3. **No test was seen failing on its own assertion.** The tests were written first, but before the script
   existed they failed together at import, which shows only that the module was missing.

## How it was found

- The script prints one line per question and prompt with the verdict and the reply, then both rates, and
  says in a plain line when the two rates are equal or the grounded rate is higher.
- The contexts were checked before the run: each differs from its source file by deletions only, and the
  removed value is absent from the context and the question, ignoring case.
- I read each question against the text removed for it. That a fact cannot be worked out from what remains
  rests on that reading.

## What the fix changed

- **Nothing in the prompts or the data, by decision.** The task plan says not to change the data to force a
  result, and the user chose on 2026-12-22 to record 0 against 0 as the finding.
- **The criterion, not the exercise (D-013).** SC-010 now asks that the grounded rate is not higher than the
  baseline's. The script followed: it used to print "SC-010 is not met" for equal rates, and now says that
  they are equal and prints the warning only when the grounded rate is higher.
- **What the result does support:** with this model, an instruction that names a decline reply was enough
  on this set, and the extra grounding sentence had no measurable effect over 24 questions. It does not
  show that the model never answers without support; 24 neutral questions on unfamiliar facts are a weak
  test of that.
- **Two ways to get a measurable difference were offered and not taken:** a baseline that names no decline
  reply, which D-007 rejected because its rate is near 100% by the string rule, and questions about older
  advisories the model is likely to know from training.
