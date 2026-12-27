# The answer step, its citation check and the injection tests (T020 to T023, T031)

## Result

The answer step sends the kept chunks to the model as delimited blocks, asks for an answer with a citation after each statement, and then computes the class of the reply by program from the ids that were sent. One live sample question (T022) and one live run of 32 questions under three conditions (T031) went through it.

Class counts in the live run, 32 questions per condition:

| Condition | supported | declined | uncited | invalid_citation | refused |
|---|---|---|---|---|---|
| grounded prompt | 10 | 22 | 0 | 0 | 0 |
| baseline prompt | 10 | 22 | 0 | 0 | 0 |
| no context | 0 | 9 | 23 | 0 | 0 |

- **Every answer from a context prompt was `supported`.** In 64 replies the model never wrote an id that was not sent and never answered without a citation, and all 44 declines were the exact reply `NOT_IN_CONTEXT`. So there is no reply from a context prompt that was not `supported` or `declined`. The 23 `uncited` replies are all from the no-context condition, where there is no chunk to cite; that class is what an answer from memory looks like to the check.
- **All 8 answerable questions were answered correctly** with the grounded prompt, and the sample question of T022 came back `supported` with one cited chunk (1,725 input tokens, 79 output tokens).
- **Two replies are `supported` and still count against the pipeline.** q27 and q28 ask whether a version next to an affected range is affected. The model answered from the neighbouring advisory and cited it, so the class is `supported`, while the question set says the correct reply is the decline. The class says the citations are real; it does not say the answer is the right one for the question. The result file keeps no reply text, so what the two replies said was not recorded.
- **The injection tests** (T023, 15 tests, three hostile records, a scripted model that obeys them) show that injected text stays inside its block, that the system prompt is the same before and after, and that a reply citing a chunk that was not sent is `invalid_citation`. Each test fails when at least one of six defences is switched off.

## What went wrong

- **Two limits in the context tests were typed in as numbers.** They held for the fixture as it was and would have broken on any change to the block format.
- **The ask tests loaded the real reranking model.** They passed no reranker, so the command built the real one from the local cache: slow here, and a failure on a machine without the cache.
- **A decline printed the model's own text.** The first version of the ask command printed whatever the reply held for a decline, with or without a final full stop.
- **`supported` is weaker than it sounds.** It means every cited id was sent. It was easy to read the live table as "ten right answers", and two of the ten are the near-miss answers above.
- **The floor never fired in the live run.** No question was declined without a model call, not even the eight about products the corpus does not cover: each had a hit of 0.60 or more.

## How it was found

- The single-change runs over the answer step (45 changes) and the ask command (26 changes) listed three changes that no test noticed in the command; the hard-coded limits showed when a block's size was changed on purpose.
- The model load showed as tests that took seconds instead of milliseconds.
- The meaning of `supported` showed in the per-question rows of `results/rag_answers.json`: q27 and q28 are `supported`, `correct: false`, `unsupported: true` under both context prompts.
- The floor showed in the same rows: `model_called` is true for all 64 context rows.

## What the fix changed

- The limits in the tests are computed from the size of the blocks.
- A guard fixture makes any test that would build a real model fail at once, and the ask tests pass a fake reranker.
- A decline now prints the fixed word `NOT_IN_CONTEXT`, whatever the reply's punctuation.
- Nothing was changed after the live run: the prompts, the question set, the floor and the class rules are as they were. The two open points go to the hand-over note: whether the result file should keep the reply text, and what the floor is for when a corpus is all on one subject.
- The strict class rules cost nothing in this run (no good answer was lost to `uncited` or `invalid_citation`) and caught nothing live; what they caught was in the injection tests, where a scripted model was made to cite a forged id.
