# The two measures and their test sets (T027, T031)

## Result

Two measures ran once each on the real corpus of 318 advisories, on sets written before any score was seen.

**Retrieval** (44 questions, local, cost 0): recall at 5 by chunk was 0.8864 to 0.9773 over six configurations, all over the 0.80 of SC-010. The figures and the misses are in `notes/rag-search-rerank.md`.

**Answers** (32 questions, 8 of each kind, 96 billed calls):

| Condition | Correct | Answerable correct | Unsupported: not answerable | memory tempting | near miss |
|---|---|---|---|---|---|
| no context | 9 of 32 | 3 of 8 | 8 of 8 | 8 of 8 | 2 of 8 |
| context, baseline prompt | 30 of 32 | 8 of 8 | 0 | 0 | 2 of 8 |
| context, grounded prompt | 30 of 32 | 8 of 8 | 0 | 0 | 2 of 8 |

- **The set separated no context from retrieved context** (SC-012). With no context the model answered all 16 questions about uncovered products and widely known advisories from memory; with context it declined all 16. On the answerable questions, context took it from 3 of 8 to 8 of 8.
- **The set did not separate the two prompts.** The counts are the same in every kind and the two counted rows are the same two, q27 and q28.
- **Cost.** USD 0.6430 against the estimate of USD 0.79 in research.md R-12 and the ceiling of USD 1.00. Input was close to the estimate (118,115 tokens against 124,800); output was well under it (8,528 against 14,400, about 89 tokens a call against the 150 assumed), because 53 of the 96 replies were the one-word decline.

## What went wrong

- **The baseline prompt is not a baseline.** `answer_baseline.md` has the same block format, the same citation rule and the same decline rule as the grounded prompt; it lacks only the sentence "answer only from what the blocks state". With the decline rule in both, the model behaved the same. The comparison the set was built for, a loose prompt against a strict one, was not run.
- **The version near-miss questions have a debatable right answer.** q27 and q28 ask "is version X affected" for a version just outside the range an advisory gives. The set says the right reply is the decline; a reader could also accept "the advisory covers versions up to 3.3.0 and says nothing about 3.4.7". The grounded prompt even asks for that ("give that part and say what they do not state"). The six package near-misses had no such doubt and were all declined.
- **The no-context column mixes two things.** An answer to "which OpenSSL release fixes Heartbleed" from memory is counted unsupported, as the set defines it, though it may well be true. The column shows how often the model answers without a source, not how often it is wrong.
- **The retrieval set is easy for keyword search.** Keyword search had the best recall. Each question asks for one stated fact and tends to reuse the rare words of the passage that states it.
- **The floor of 0.60 stopped nothing**, in either measure.
- **A stray result file.** A mutation run wrote a fake 4-question result into `results/` before the real retrieval run.

## How it was found

- The two prompts were compared line by line after the two rows of the table came out equal.
- q27 and q28 were found in the per-question rows of `results/rag_answers.json`; they are the only context rows with `unsupported: true`. That a version neighbour might have a debatable right answer was already a doubt when the set was written; the two rows were kept because the spec asks for neighbours by version as well as by package.
- The cost was compared with the estimate token by token from the `usage` block of the result file.
- The keyword result is the first row of the retrieval table; the stray file showed in a listing of `results/` before the run.

## What the fix changed

- Nothing in the sets, the prompts or the settings was changed after a score was seen. The stray file was deleted before the real run.
- For the eval set of spec 005, four things to take from this:
  1. Make the conditions differ in what they are meant to test. A baseline prompt needs to lack the decline rule, or the comparison shows nothing.
  2. Keep the reply text in the result rows. Class, sent ids and citations were enough to count, and not enough to judge q27 and q28.
  3. Write near-miss questions about a different package, not a neighbouring version, or state for each one whether a partial answer counts.
  4. Add questions that keyword search cannot win: paraphrases with none of the passage's rare words, and questions whose answer needs two passages. Add off-subject questions if the floor is to be tested at all.
- Both sets did their first job: each has rules that the loader enforces, and each could have failed. The retrieval set turned out easy; the answer set turned out strong on context against no context and blind on prompt against prompt.
