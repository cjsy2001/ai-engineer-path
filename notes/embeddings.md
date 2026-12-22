# Embeddings note

> spec 001 · task T027 · written 2026-12-22 by T028, revised the same day after decision D-012

What the embedding exercise showed. Figures are from `uv run --group exercises python -m exercises.embeddings`
on 2026-12-22, with a local model running on this machine through fastembed; the current numbers are in
`results/embeddings.json`. No hosted API is called and no credential is used.

## Result

**With `BAAI/bge-base-en-v1.5`, 9 of 10 known pairs rank first, which meets SC-009 (at least 8).** The first
model, `BAAI/bge-small-en-v1.5`, ranked 7 of 10 on the same sentences and did not meet it.

Each of the 10 queries in `data/sentences.json` has one related sentence that says the same thing in other
words. Every query is ranked by cosine similarity against the same 22 candidates: the 10 related sentences
and 12 distractors that share words with a query but not its meaning.

| | bge-small | bge-base |
|---|---|---|
| Pairs ranked first | 7 of 10 | 9 of 10 |
| q01, unauthenticated attacker runs arbitrary code | rank 5 | rank 1 |
| q06, library does not verify TLS certificates | rank 13 | rank 19 |
| q10, maintainers rated the issue low severity | rank 2 | rank 1 |
| Model files on disk | 67,181,082 bytes (67.2 MB) | 218,540,167 bytes (218.5 MB) |
| Load time, first run with the download | 11.7 s | about 35 s |
| Load time, cached | 0.9 s | 1.2 s |

- The first-run time of bge-small is from the subagent's run and was not repeated; the other times were seen
  in this session.
- **Cost:** none. The result file records 0 billed calls and `cost_usd` 0.

## What went wrong

1. **The small model missed three pairs, for two different reasons.**
   - **q10 lost to shared words.** The distractor "Battery severity warnings appear when the charge is low."
     repeats "severity" and "low" and scored 0.71; the related sentence ("the risk minor and not urgent")
     shares no content word with the query and scored 0.61.
   - **q01 and q06 lost to the general topic.** Their related sentences describe the flaw without naming it
     ("execute their own commands ... without logging in", "accept any peer identity"). The model placed
     other sentences about security flaws above them.
   - These reasons are read from the rankings. They were not tested by changing one sentence at a time.
2. **The larger model still misses q06, and by more.** Its top candidate is the distractor "The certificate of
   completion is issued after the TLS training course.", which shares "TLS" and "certificate" with the query.
   The related sentence uses neither word and ranks 19th of 22.
3. **One of the nine wins is very narrow.** For q01 the related sentence scores 0.6531 and the next candidate
   0.6525. A small change to either sentence could reverse it.
4. **The model size was first measured wrongly.** The model folder in the cache holds links to files, some of
   which are stored outside the folder. This is from the subagent's report; the wrong figure was not kept.

## How it was found

- The script prints the top three candidates for every query, marks the related sentence, and prints its rank
  when it is not first. The misses were visible in the first full run of each model.
- I ran the exercise myself with both models; the small model gave the same 7 of 10 and the same ranks twice.
- The sentence set was written before any score was seen, and was made hard on purpose: paraphrases with few
  shared words, and distractors that share words.

## What the fix changed

- **The model was changed, not the data.** Decision D-012 replaced bge-small with bge-base. The sentences are
  byte-for-byte the same, so nothing in the test set is tuned. The cost is a download more than three times
  as large.
- **The limit of that fix:** the larger model was chosen after the small model's scores were seen, and it was
  run once on ten pairs. Nine of ten here does not show that bge-base is better in general.
- **The size measurement was fixed** in `model_size_bytes`: it resolves each link and counts each target once.
- **Two things were tried and not applied.** The query instruction that BGE models document gave 6 of 10 with
  the small model in a scratch test, one fewer. Rewording the two oblique pairs was offered and declined, so
  that the data stays as first written.
