# Embeddings note

> spec 001 · task T027 · written 2026-12-22 by T028

What the embedding exercise showed. Figures are from `uv run --group exercises python -m exercises.embeddings`
on 2026-12-22 with `BAAI/bge-small-en-v1.5` running on this machine through fastembed; the full numbers are in
`results/embeddings.json`. No hosted API is called and no credential is used.

## Result

**7 of 10 known pairs were ranked first. SC-009 asks for at least 8, so the exercise did not meet it** and the
script exits 1. T027 is recorded as blocked, and the bar is an open decision for the final review.

Each of the 10 queries in `data/sentences.json` has one related sentence that says the same thing in other
words. Every query is ranked by cosine similarity against the same 22 candidates: the 10 related sentences
and 12 distractors that share words with a query but not its meaning.

| Query | What it says | Rank of the related sentence | What ranked first instead |
|---|---|---|---|
| q01 | unauthenticated attacker runs arbitrary code | 5 | the related sentence of q04 (denial of service) |
| q06 | library does not verify TLS certificates | 13 | the related sentence of q04 (denial of service) |
| q10 | maintainers rated the issue low severity | 2 | the distractor "Battery severity warnings appear when the charge is low." |

The other seven queries ranked their related sentence first, with scores from 0.65 to 0.76.

- **Model size:** 67,181,082 bytes (67.2 MB) on disk.
- **Load time:** 11.7 s on the first run, which includes the download, and 0.9 s once the files are cached.
  The first figure is from the subagent's run and was not repeated; the second was seen again in this session
  (0.88 s and 0.94 s).
- **Cost:** none. The result file records 0 billed calls and `cost_usd` 0.

## What went wrong

1. **Three pairs missed, for two different reasons.**
   - **q10 lost to shared words.** The distractor repeats "severity" and "low" and scored 0.71; the related
     sentence ("the risk minor and not urgent") shares no content word with the query and scored 0.61.
   - **q01 and q06 lost to the general topic.** Their related sentences describe the flaw without naming it
     ("execute their own commands ... without logging in", "accept any peer identity"). The model placed
     other sentences about security flaws above them. For q06 the related sentence ranked 13th of 22, below
     several distractors.
   - These reasons are read from the rankings. They were not tested by changing one sentence at a time.
2. **The model size was first measured wrongly.** The model folder in the cache holds links to files, some of
   which are stored outside the folder. The size function has to follow the links and count each file once.
   This is from the subagent's report; the wrong figure was not kept.

## How it was found

- The script prints the top three candidates for every query, marks the related sentence, and prints its rank
  when it is not first. The three misses were visible in the first full run.
- I ran the exercise again myself and got the same 7 of 10 and the same ranks.
- The sentence set was written before any score was seen, and was made hard on purpose: paraphrases with few
  shared words, and distractors that share words.

## What the fix changed

- **The size measurement was fixed** in `model_size_bytes`: it resolves each link and counts each target once.
- **The ranking result was not fixed, by decision.** The sentences and the model are unchanged, so that
  nothing is tuned to reach the number. The user chose this on 2026-12-22.
- **One variant was tried and not applied.** BGE models document an instruction to put in front of a query
  for retrieval. In a scratch test it gave 6 of 10, one fewer, so the script still embeds queries and
  candidates the same way. That test is not in the repo and wrote no result file.

Still open: whether SC-009 keeps the bar of 8 with a different method, such as a larger model or a reranker,
or lowers it for this sentence set. Decision D-006 fixes the small model, so a larger one needs a new decision.
