# Search, the keyword baseline and reranking (T017 to T019, T027)

## Result

Search by meaning, a BM25 keyword baseline and a cross-encoder reranker are in place behind small interfaces, and the retrieval measure ran once on the real corpus (318 advisories) with the real local models, on 44 questions written before any score was seen. Recall is by chunk: a hit counts only when the chunk holds the answer text of the row.

| Strategy | Configuration | Recall at 5 | MRR | Ranked first | ms per question |
|---|---|---|---|---|---|
| fixed | keyword | 0.9773 | 0.8561 | 34 of 44 | 90 |
| fixed | vector | 0.9318 | 0.6852 | 24 of 44 | 55 |
| fixed | vector, reranked | 0.9545 | 0.7746 | 30 of 44 | 1,578 |
| section | keyword | 0.9545 | 0.7924 | 30 of 44 | 96 |
| section | vector | 0.8864 | 0.6561 | 23 of 44 | 55 |
| section | vector, reranked | 0.9091 | 0.7742 | 30 of 44 | 1,401 |

All six rows are over the 0.80 of SC-010. Three things stand out.

- **Keyword search won on this set.** It has the best recall and the best rank in both strategies. The questions ask for one stated fact and often share rare words with the chunk that states it (an option name, a version, a function name); 16 of the 44 also name the product. This is one set of 44 questions, so it shows that the baseline is strong here, not that vector search is the weaker method in general.
- **Reranking helped vector search.** It raised recall by one question in `fixed` and one in `section`, and moved the first relevant chunk up: ranked first went from 24 to 30 and from 23 to 30. It costs about 1.4 to 1.6 seconds per question on this machine against 55 ms for the search alone, because the cross-encoder reads 20 chunks per question.
- **The section strategy did not help.** It scored at or under `fixed` in every configuration. Cutting at headings makes more and smaller chunks (2,434 against 1,666), and a short section such as "Patches" then competes with the summary of its own advisory.

What each configuration missed, read from the per-question rows and from the hits of the missed questions:

- **r03** (a CVSS score inside a long report) was missed by keyword search and by both reranked rows, but plain vector search found it (rank 4 in `fixed`, rank 1 in `section`). All five reranked hits came from the right advisory; the reranker preferred other sections of it to the one that holds the score. The question describes the flaw and then asks for a detail that the description does not point to.
- **r12** (what users of the 6.x line should do) was missed by all four vector rows and found by keyword search at rank 1 and 2. None of the five hits came from the right advisory. The corpus holds several Struts advisories with near-identical wording, and the question names a CVE id, which keyword search matches exactly and an embedding does not.
- **r15** (which lines got no fix) was missed by vector search in both strategies, and **r05** (which releases hold the fix) in `section`, while two or three of the five hits came from the right advisory: the summary and overview chunks ranked over the chunk with the fact. Reranking recovered r05 in `section` and r15 in `fixed` only.
- **r30**, **r31**, **r33** were each missed by plain vector search in one strategy and found at rank 1 or 3 after reranking.
- **r17** was found by vector search at rank 5 in `section` and dropped by the reranker, the one case where reranking lost a question that the search had.

The lowest best cosine score over the 44 questions was 0.7079 (`fixed`) and 0.7411 (`section`), so the answer step's floor of 0.60 would not have declined any of them. No row lacked a relevant chunk under either strategy.

## What went wrong

- **Tests of search passed for the wrong reason.** Several early tests of the search command accepted any exit code 2, so six single changes to the code went unnoticed: a blank question, a bad filter and a missing index all "passed" as each other.
- **Two words fell in the same bucket of the fake embedder.** The test words `t` and `s` hash to the same bucket, so a test of ranking compared two equal vectors.
- **The ask tests loaded a real model.** They passed no reranker, so the command built the real cross-encoder from the local cache. The tests were slow and would have failed on a machine without the cache.
- **A mutation run wrote into the real results folder.** While checking the measure script, the change "ignore the results directory" made a test write a 4-question fake result to `results/rag_recall.json`.
- **The pinned-revision assumption did not hold.** `fastembed` 0.10.0 takes the head of the model repository on a first fetch (AV-09).

## How it was found

- Each task ran a set of single changes against its own tests (27 for search, 17 for the keyword baseline, 24 for reranking, 38 for the measure script) and listed the ones no test noticed.
- The bucket collision showed as a ranking test that failed with two equal scores.
- The real model load showed as a test run that took seconds where the others took milliseconds.
- The stray result file showed in `ls results/` before the real run: it named the embedding model `fake-64` and 4 questions.
- AV-09 was checked by listing the cache directory and reading the download code of the installed package.
- The reasons for the misses were read from the per-question ranks in `results/rag_recall.json`, and from running the missed questions again and looking at which advisory and section each of the five hits came from.

## What the fix changed

- The search tests now assert which error a command reports, and a guard fixture makes any test that would load a real model fail at once.
- The ranking tests use words that fall in different buckets.
- The stray file was deleted before the real run, so the committed `results/rag_recall.json` is the one written by `make rag-recall`. The mutation that produced it is caught by a test that reads the file from the directory it passed.
- AV-09 is recorded as not met, with the two revision ids that the build and the measure used. Nothing was changed to pin them; `local_files_only` is the option the library offers.
- Nothing was tuned after the scores were seen: the test set, the corpus, the chunk sizes and the floor are as they were before the run. Whether to make keyword search part of retrieval (a hybrid) is a design change for a later spec, not a fix inside this one.
