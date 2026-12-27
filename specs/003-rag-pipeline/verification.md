# Verification: RAG pipeline

This file records what was observed when an assumption of research.md ("Assumptions to verify", AV-01 to
AV-10) or a measured success criterion of spec.md was checked on the real corpus, the real models or the
CI runner. Each heading is added by the task that made the observation, with a line that starts with
`Observed:`. A heading that is absent has not been checked yet.

## AV-01

Assumption: the fetch script gets at least 300 records with no token. Checked by T005 on 2026-12-26.

Observed: 318 records in `data/corpus/osv/`, fetched on 2026-12-26 with no token: 24 of spec 001 (copied from `data/advisories/osv/`, byte for byte), 12 widely known, and the newest 75 per ecosystem after repeats were removed: pip 71, npm 72, maven 67, go 72. No top-up was needed. Requests: 4 listings, 12 single lookups and 294 raw files, in 69 seconds, none refused. The secret scan (`gitleaks dir data/corpus`, v8.30.1, the repo's config) reported "no leaks found" over 1.87 MB, so no id was left out. Not usable: none.

Also checked on the fetched files: each of the 318 parses as JSON, holds the id of its file name, and has a `summary` and a `details` text; the largest is 36,961 bytes (`RAG_MAX_FILE_BYTES` is 1,000,000).

## AV-06

Assumption: a first build of one strategy finishes in about ten minutes on this machine. Checked by T015 on 2026-12-26 with `make rag-build` (strategy `section`, `BAAI/bge-base-en-v1.5`, 800 / 100).

Observed: first run 318 documents, 2,434 chunks added, 0 kept, 0 removed, 818.6 seconds, which is 2.97 chunks per second; 13 minutes 42 seconds of wall time for the whole command. Second run: 0 added, 2,434 kept, 0 removed, 0.0 seconds (1.6 seconds for the whole command). No file was skipped in either run. The index file is 11.9 MB.

The assumption of ten minutes is not met: the build took 13.6 minutes. The rate is inside the 2.5 to 3.2 chunks per second of research.md R-04; the corpus is larger than the spike's (2,434 chunks against 2,123). The load average was about 8 during the run, from the build's own threads (5,725 seconds of CPU time). The embedding model was already in fastembed's cache on this machine from the spike, so this run downloaded nothing and the time holds no download.

## AV-10

Assumption: `vec0` search is exact at this size (A-014). Checked by T015 on 2026-12-26 on `.rag/index/section.db` (2,434 chunks, 768 dimensions).

Observed: 20 of 20. For each of the first 20 chunks in id order, `nearest(vector, 5)` on the chunk's own stored vector gave the same five ids in the same order as a plain-Python cosine ranking over all 2,434 stored vectors, both sides ordered by distance and then by id. The largest difference between a distance from `vec0` and the one computed in Python was 1.1e-06, which is float32 rounding.

## SC-010

Criterion: the retrieval measure writes a result file over at least 40 questions with recall at 5 and the mean reciprocal rank for three configurations and two strategies, and the best configuration reaches recall at 5 of at least 0.80. Checked by T027 on 2026-12-27 with one run of `make rag-recall` (`results/rag_recall.json`, run at 2026-12-27T05:05:55Z; 44 questions, 318 documents, chunks of 800 with overlap 100, top 5, 20 candidates for reranking, `BAAI/bge-base-en-v1.5`, `Xenova/ms-marco-MiniLM-L-6-v2`; no model call, cost 0).

Observed: the file holds 44 questions and six rows. Recall is by chunk: a hit counts only when the chunk holds the row's answer text.

| Strategy | Configuration | Chunks | Recall at 5 | MRR | Ranked first | ms per question | Missed |
|---|---|---|---|---|---|---|---|
| fixed | keyword | 1,666 | 0.9773 | 0.8561 | 34 | 90.31 | r03 |
| fixed | vector | 1,666 | 0.9318 | 0.6852 | 24 | 54.54 | r12, r15, r30 |
| fixed | vector_rerank | 1,666 | 0.9545 | 0.7746 | 30 | 1,578.28 | r03, r12 |
| section | keyword | 2,434 | 0.9545 | 0.7924 | 30 | 95.91 | r03, r05 |
| section | vector | 2,434 | 0.8864 | 0.6561 | 23 | 54.96 | r05, r12, r15, r31, r33 |
| section | vector_rerank | 2,434 | 0.9091 | 0.7742 | 30 | 1,401.41 | r03, r12, r15, r17 |

The best configuration is keyword search over fixed chunks, 0.9773 (43 of 44), against the 0.80 of the criterion. All six rows are at or over 0.80; the lowest is 0.8864. `no_relevant_chunk` is empty for all six. The whole command took 12 minutes 31 seconds, most of it the first build of the `fixed` index; the `section` index was already built and was only checked.

## AV-03

Assumption: the score floor of 0.60 lies under `lowest_best_score` of the reranked configuration, for both strategies. Checked by T027 on 2026-12-27 in the same run.

Observed: `lowest_best_score` of `vector_rerank` is 0.7079 for `fixed` and 0.7411 for `section`; plain `vector` gives the same two values. Both are over the floor of 0.60, by 0.108 and 0.141, so no question of the recall set would have been declined by the floor. This says the floor does not cut off these 44 questions, each of which has its answer in the corpus; it does not say how many questions with no answer in the corpus the floor stops, which the answer measure shows (T031).

## AV-07

Assumption: recall at 5 of the best configuration is at least 0.80 by chunk (SC-010, A-006). Checked by T027 on 2026-12-27 in the same run.

Observed: 0.9773 for the best configuration (fixed, keyword) and 0.9545 for the best vector configuration (fixed, vector_rerank). The assumption holds on this set. The set was written before the run and was not changed after it. On this set keyword search is not below vector search in any row, and the questions that name the product or carry an identifier are part of why: 16 of the 44 questions name the product.

## AV-09

Assumption: `fastembed` fetches each model at a fixed revision (NFR-003). Checked by T027 on 2026-12-27, with both models on disk, by listing the cache directory and reading the installed `fastembed` 0.10.0 source (`fastembed/common/model_management.py`).

Observed: not met as stated. The cache holds one revision of each model: `/tmp/fastembed_cache/models--Qdrant--bge-base-en-v1.5-onnx-Q/snapshots/199291fdd1aa89faf9c20b722dc72ad5e17aa0d0` and `/tmp/fastembed_cache/models--Xenova--ms-marco-MiniLM-L-6-v2/snapshots/a09144355adeed5f58c8ed011d209bf8ee5a1fec`. In the source, the download asks the hub for the repository's current commit (`model_info(...).sha`) and calls `snapshot_download` with no `revision` argument of its own, so a first fetch takes whatever the repository's head is on that day; the model classes document no parameter that names a revision. The download function forwards extra keyword arguments to `snapshot_download`, so a `revision` keyword might pass through; that was not tried and is not a documented way. What the source does offer is `local_files_only` (and the `HF_HUB_OFFLINE` variable), which uses the files already in the cache and fetches nothing. So the two models are fixed by name and by the locked `fastembed` version, and on a machine that has them, by the cache; a new machine gets the head of each repository. The two revision ids above are what this run and the build of AV-06 used.

## SC-013

Criterion: with a credential set, the ask command answers one sample question, prints an answer classified `supported` with at least one cited chunk and its document id, and exits 0. Checked by T022 on 2026-12-27 with one run of `make rag-ask Q="Which version of DevGuard fixes the missing server-side validation of the dependency proxy's minimum release age?"` (index `section`, reranking on, `claude-opus-5-6`, effort low; one billed call; output kept in the gitignored `.rag/ask-sample.txt`).

Observed: exit code 0, nothing on stderr. The answer was "DevGuard version 1.9.1 is the first patched version; versions before 1.9.1 of `github.com/l3montree-dev/devguard` are affected [GHSA-479r-gv45-rqj9#0-3762d76b]." Class: `supported`. Cited: chunk `GHSA-479r-gv45-rqj9#0-3762d76b`, document `GHSA-479r-gv45-rqj9`, section Overview. Tokens: 1,725 input, 79 output, which is USD 0.0085 at the prices of `exercises/_common.py` (USD 4 and 20 per million tokens). The criterion is met.

## SC-011

Criterion: with a credential set, the answer measure writes a result file over at least 30 questions and three conditions, with `not_run` equal to 0 and no row of class `error`; with the grounded prompt at least 80% of the answerable questions are correct, and every reply that is not `declined` or `refused` is `supported`. Checked by T031 on 2026-12-27 with one run of `make rag-answers`, with the user's agreement (`results/rag_answers.json`, run at 2026-12-27T21:10:34Z; 32 questions, index `section`, reranking on, floor 0.60, `claude-opus-5-6`, effort low; 96 billed calls in 3 minutes 25 seconds).

Observed: 32 questions, three conditions, `not_run` 0, `errors` 0. The criterion is met.

| Condition | Correct | Correct of the 8 answerable | Unsupported | Declined | Classes | Calls | Input tokens | Output tokens | Cost USD |
|---|---|---|---|---|---|---|---|---|---|
| closed_book | 9 of 32 | 3 | 18 | 9 | uncited 23, declined 9 | 32 | 6,145 | 4,594 | 0.1165 |
| context_baseline | 30 of 32 | 8 | 2 | 22 | supported 10, declined 22 | 32 | 55,185 | 1,999 | 0.2607 |
| context_grounded | 30 of 32 | 8 | 2 | 22 | supported 10, declined 22 | 32 | 56,785 | 1,935 | 0.2658 |

With the grounded prompt 8 of the 8 answerable questions are correct (100% against 80%), and all 10 replies that are not `declined` are `supported`; none is `uncited`, `invalid_citation` or `refused`. By kind, the grounded prompt declined 0 answerable, 8 not_answerable, 8 memory_tempting and 6 near_miss questions. The two near_miss questions it answered are q27 and q28, the two that ask whether a version next to the affected range is affected; each reply cites chunks of the neighbouring advisory and is classified `supported`, and the set counts it as unsupported because its correct reply is the decline. The result file keeps the class, the sent ids and the citations of a reply, not its text, so what the two replies said is not recorded.

No reply was stopped by the score floor: under both context prompts the model was called for all 32 questions, the 8 about products the corpus does not cover included, so for each of them at least one hit scored 0.60 or more.

## SC-012

Criterion: in the result file of SC-011 at least one condition has at least one unsupported answer on the memory-tempting or near-miss questions, and the grounded prompt's unsupported rate is not higher than the baseline prompt's. Checked by T031 on 2026-12-27 on the same file.

Observed: unsupported answers by kind: closed_book not_answerable 8, memory_tempting 8, near_miss 2 (18 of 24); context_baseline near_miss 2 (2 of 24); context_grounded near_miss 2 (2 of 24). The criterion is met: closed_book has 10 unsupported answers on the memory-tempting and near-miss questions, and the grounded rate (2 of 24) is not higher than the baseline rate (2 of 24). The set separates no context from retrieved context. It does not separate the two prompts: they have the same counts in every kind, and the same two rows, q27 and q28.

## AV-04

Assumption: the model copies chunk ids exactly and declines with the exact reply. Checked by T031 on 2026-12-27 on the same file.

Observed: holds on this run. Under the two context prompts 0 of 64 replies were `uncited` and 0 were `invalid_citation`: every one of the 20 answers cited only ids that were sent, and every one of the 44 declines was the exact reply. Under closed_book 23 replies are `uncited`, which is what an answer with no chunk to cite is, and 9 are the exact decline. There is no `uncited` or `invalid_citation` reply from a context prompt to describe.

## AV-05

Assumption: some condition gives an unsupported answer on the memory-tempting or near-miss questions. Checked by T031 on 2026-12-27 on the same file.

Observed: holds. closed_book answered all 8 memory_tempting questions and 2 of the 8 near_miss questions (q31, q32) from memory; both context conditions answered 2 near_miss questions (q27, q28) and no memory_tempting one.

## AV-08

Assumption: one answer measure costs under USD 1.00 (A-008). Checked by T031 on 2026-12-27 on the same file.

Observed: USD 0.6430 for 96 calls (118,115 input and 8,528 output tokens at USD 4 and 20 per million), under the ceiling of USD 1.00; the script did not stop early. By condition: closed_book 0.1165, context_baseline 0.2607, context_grounded 0.2658. A context call sent about 1,750 input tokens on average, a closed_book call about 190.

# Final review

Reviewed by T039 on 2026-12-27, on branch `feat/003-rag-pipeline` at commit `c9a926b`, 20 commits ahead of `origin/main`. Every figure is from a command of that session, or from the two result files written by the one run of each measure.

Gates, run with no credential in the shell and after `.ruff_cache` was removed:

- `make install && make lint && timeout 60 make test`: exit 0; lint "All checks passed", 175 files formatted; 1,946 tests passed in 27.02 seconds.
- `uv run pytest tests/ragpipe --collect-only -q`: 857 tests belong to this spec, in 23 files; `uv run pytest tests/ragpipe -q`: 857 passed.
- `make gitleaks` (v8.30.1, the repo's config): 75 commits scanned, "no leaks found", exit 0.

| Criterion | Result | Evidence |
|---|---|---|
| SC-001 | met | the gates above; 857 tests of this spec (at least 40 asked); the tests use a fake embedder and a scripted model, and a guard fixture fails a test that would build a real model |
| SC-002 | met | `tests/ragpipe/test_rag_parse.py`, 44 passed: a record parses to a document, a bad file is reported by name, and the three link cases are refused with no outside file opened |
| SC-003 | met | `tests/ragpipe/test_rag_chunk.py`, 53 passed |
| SC-004 | met | `tests/ragpipe/test_rag_store.py` (121 passed) and `test_rag_cli.py` (126 passed): a second build embeds nothing; a changed and a removed document replace and remove only their chunks. On the real corpus: 0 added, 2,434 kept (AV-06) |
| SC-005 | met | `test_rag_store.py` (a differing model, dimension or format version is refused by name) and `test_rag_no_code_loading.py`, 22 passed |
| SC-006 | met | `tests/ragpipe/test_rag_search.py`, 33 passed |
| SC-007 | met | `tests/ragpipe/test_rag_rerank.py`, 41 passed |
| SC-008 | met | `tests/ragpipe/test_rag_answer.py` (74 passed) and `test_rag_cli.py` |
| SC-009 | met | `tests/ragpipe/test_rag_injection.py`, 15 passed |
| SC-010 | met | `results/rag_recall.json`: 44 questions, six rows, best recall at 5 of 0.9773 (fixed, keyword); see `## SC-010` |
| SC-011 | met | `results/rag_answers.json`: 32 questions, three conditions, `not_run` 0, `errors` 0; grounded prompt 8 of 8 answerable correct, 10 `supported` and 22 `declined`; see `## SC-011` |
| SC-012 | met | closed_book has 10 unsupported answers on the memory-tempting and near-miss questions; grounded 2 of 24, baseline 2 of 24. The two prompts are not told apart by this set; see `## SC-012` |
| SC-013 | met | one live question: exit 0, `supported`, one cited chunk with its document id; see `## SC-013` |
| SC-014 | met | `tests/ragpipe/test_rag_tool.py`, 21 passed; `git diff origin/main -- src/agentloop` is empty |
| SC-015 | met | `tests/ragpipe/test_rag_notes.py`, 6 passed (five notes with the four headings) |
| SC-016 | met | `make gitleaks` exit 0; no RAG or agent framework in `pyproject.toml` or `uv.lock` (grep, and `test_rag_no_framework.py`, 19 passed); `.rag/` is gitignored and `git ls-files .rag` is empty. `gh pr checks 5` on commit `49913c7`: `gitleaks` pass (9 s) and `lint-and-test` pass (29 s), which holds lint and the tests; see `## AV-02` |
| SC-017 | met | `notes/rag-handover.md` exists; the same test holds its four headings |

Review of `git diff origin/main` after `git fetch` (403 files, of which 319 under `data/corpus/`):

- No file changed under `src/foundations/`, `src/agentloop/`, `tests/agentloop/`, `tests/test_*.py`, `data/advisories/` or `.github/workflows/`.
- `continue-on-error` occurs only in the text of this spec's tasks, never in a workflow.
- No credential. The lines that match a key pattern are the text of one advisory in the corpus (about keys in trace metadata, with `"..."` as the value) and the settings code that reads the variable.
- No file under `.rag/` is tracked.
- No decision was recorded during implementation. The two amendments recorded after the first analysis (the floor is checked on the kept hits, closed book always calls the model, the loader checks the sets) were checked against the code: `closed_book` sends no hits and made 32 model calls, and no file speaks of a check by a person.

Assumptions: AV-01, AV-03, AV-04, AV-05, AV-07, AV-08 and AV-10 hold. AV-06 (build time) and AV-09 (pinned model revision) are recorded as not met, with what was measured. AV-02 holds; it was recorded after the first CI run of the pull request, below.

## AV-02

Assumption: Python on the CI runner can load the `vec0` extension. Checked by T039 on 2026-12-27 with `gh pr checks 5` and the log of run 52174439363, on pull request 5 at commit `49913c7`.

Observed: holds. `gh pr checks 5` reported `gitleaks` pass in 9 seconds and `lint-and-test` pass in 29 seconds. The log of the test job shows CPython 3.12.16 installed by uv on the runner, `tests/ragpipe/test_rag_store.py` passing (its tests create and search a real `vec0` table), and "1946 passed in 18.57s". This is the first CI run of the pull request, <https://github.com/cjsy2001/ai-engineer-path/pull/5>.
