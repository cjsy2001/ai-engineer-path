# Hand-over to the capstone: what spec 003 found (T035)

> spec 003 · written 2026-12-27 by T035 · for the lab's own spec in `cjsy2001/llm-landing-lab`

This note tells the lab's spec what to take from the RAG pipeline of this repo. **Nothing in
`cjsy2001/llm-landing-lab` was changed by this spec** (D-022): no file, branch, issue or pull request. The
lab's spec decides what it adopts.

Every figure here comes from `results/rag_recall.json` (44 questions, local, cost 0) and
`results/rag_answers.json` (32 questions in three conditions, 96 calls, USD 0.6430), each run once on the
318 advisories under `data/corpus/osv/`, or from the five notes `notes/rag-parse-chunk.md`,
`notes/rag-index.md`, `notes/rag-search-rerank.md`, `notes/rag-answers.md` and `notes/rag-measures.md`.
One corpus and one run of each measure: the figures say what happened here, not what will happen on the
lab's corpus.

## What to carry over

- **Two measures, kept apart.** A retrieval measure (recall at 5 and MRR, counted by chunk: a hit is a
  chunk that holds the answer text of the row) and an answer measure (class, correct, unsupported, per
  kind of question and per condition). The retrieval measure is local and free, so it can run on every
  change; the answer measure is billed and ran once.
- **Rules that keep a test set able to fail.** Both sets were written before any score was seen, and a
  loader refuses a set that breaks its rules (`src/ragpipe/testsets.py`):
  - a recall row whose answer text is in no chunk under either strategy is refused;
  - a set under its minimum size, or with too few rows of one kind, is refused;
  - a near-miss row must name, in the question, a value that its neighbouring advisory does not hold,
    while the wrong answer is in that advisory;
  - the measure scripts exit 2 with one line on a bad set and write no result.
  After the scores were seen, no set, prompt or setting was changed.
- **Four kinds of question in the answer set**: answerable, not answerable (a product the corpus does not
  cover), memory tempting (a widely known advisory that is not in the corpus) and near miss (a neighbour of
  something that is). The last three are where a model answers without a source.
- **The citation check, done by program.** Chunks go to the model as delimited blocks, each with an id of
  the form `[<doc_id>#<pos>-<8hex>]`. The reply's class is computed from the ids that were sent:
  `supported`, `invalid_citation`, `uncited`, `declined`, `refused`. A decline is the fixed word
  `NOT_IN_CONTEXT`. The model's own word for how sure it is plays no part.
- **The injection tests.** Three hostile records and a scripted model that obeys them; each test fails
  when a defence is switched off (`tests/ragpipe/test_rag_injection.py`).
- **The pipeline loads no code from data and opens no connection** outside the model call
  (`tests/ragpipe/test_rag_no_code_loading.py`), and the parser opens nothing outside the corpus root.
- **The corpus search as a read-only tool** for an agent loop (`src/ragpipe/tool.py`), with a size limit
  on what it returns.
- **Breaking the code on purpose after its tests pass.** Each module was changed one line at a time and
  the tests were run against each change. This found tests that passed for the wrong reason in nearly
  every task.

## Settings that worked

| Setting | Value | What was measured with it |
|---|---|---|
| Embedding model | `BAAI/bge-base-en-v1.5` (768 dimensions, local, fastembed 0.10.0) | about 3 chunks per second on this machine's CPU; 818.6 s for 2,434 chunks |
| Index | one SQLite file per strategy, sqlite-vec 0.1.9, exact search | same five ids as a plain cosine ranking for 20 of 20 chunks; 11.9 MB |
| Chunk size and overlap | 800 and 100 characters | 1,666 chunks (`fixed`), 2,434 (`section`) |
| Search | 20 candidates, 5 kept | recall at 5 from 0.8864 to 0.9773 over six configurations |
| Reranker | `Xenova/ms-marco-MiniLM-L-6-v2` over the 20 candidates | ranked first from 24 to 30 (`fixed`) and 23 to 30 (`section`) of 44; about 1.4 to 1.6 s per question |
| Answer model | `claude-opus-5-6`, effort low | 30 of 32 correct with context, 8 of 8 answerable; about 1,750 input tokens and 61 output tokens a call with context |
| Incremental build | chunks matched by id | second build: 0 added, 2,434 kept, 1.6 s |

- **`fixed` chunks scored at or over `section` chunks** in every retrieval configuration (for example
  0.9545 against 0.9091 reranked). The answer measure ran on the `section` index.
- **Keyword search (BM25) had the best recall and rank** in both strategies: 0.9773 and 0.9545, at about
  90 ms a question. It is a baseline in this repo, not part of the pipeline.
- **Retrieved context is what changed the answers.** With no context: 9 of 32 correct, 18 unsupported
  answers. With context: 30 of 32 correct, 2 unsupported, under either prompt.

## What did not work

- **The two prompts were not told apart.** The baseline prompt also holds the decline rule and the
  citation rule, so both context conditions gave the same counts. No figure here shows what the strict
  wording adds.
- **The score floor of 0.60 stopped nothing.** The lowest best score in the retrieval measure was 0.7079,
  and in the answer measure every question reached the model, the eight about uncovered products included.
  The corpus is all on one subject, so an off-corpus security question still finds a near chunk.
- **`supported` does not mean correct.** q27 and q28 (a version next to an affected range) were answered
  from the neighbouring advisory with real citations. The result file keeps no reply text, so what they
  said cannot be judged afterwards.
- **Cutting at headings did not help retrieval**, and it makes very short chunks (151 under 100
  characters).
- **Vector search missed exact identifiers.** r12 names a CVE id; keyword search found it at rank 1 and
  no vector configuration found it at all.
- **The reranker lost one question that the search had** (r17) and did not recover r03 or r12.
- **The model revision is not pinned.** fastembed 0.10.0 takes the head of the model repository on a first
  fetch (AV-09, not met); the two revisions used are recorded in `specs/003-rag-pipeline/verification.md`.
- **The first build took 13 min 42 s**, not the ten minutes estimated, because the corpus was larger than
  the spike's (AV-06, not met).
- **The recall set is easy for keyword search**: each question reuses rare words of the passage that
  answers it.

## Open points for the lab

Each is a decision for the lab's own spec, on its own corpus and stack.

1. **Corpus and test sets.** The two sets here are about these 318 advisories. The lab needs its own rows;
   the rules and the loader carry over, the rows do not.
2. **Hybrid retrieval.** Keyword search won here and found what vectors missed. Whether to merge the two
   (and how) was left out of this spec as a design change.
3. **What the floor is for.** Either add off-subject questions that it should stop, pick it from measured
   scores, or drop it.
4. **Keep the reply text in the result rows**, within what the lab may store, so that a `supported` answer
   can be judged.
5. **A baseline that is one.** To measure what the grounded prompt adds, the baseline prompt must lack the
   decline rule.
6. **Near-miss questions by version.** Decide for each whether a partial answer ("the advisory covers up
   to 3.3.0 and does not name 3.4.7") counts as correct.
7. **Pin the model revisions**, for example by a fetched copy and `local_files_only`, if a result must be
   repeatable.
8. **The vector store.** sqlite-vec was exact and enough at 2,434 chunks; it takes no second sort key, has
   no distance for a zero vector, and needs a Python build with loadable SQLite extensions. Nothing here
   says how it does at the lab's size.
9. **Threads.** A SQLite connection is bound to the thread that opened it. The search tool opens the index
   inside each call because the agent loop runs a handler in its own thread; a service will need the same
   care or a pool.
10. **Build time and cost.** About 3 chunks per second on CPU for the embedding; about USD 0.008 for one
    question with five chunks of context at the prices of 2026-12-21. Both scale with the lab's corpus and
    traffic and should be measured there.
11. **Repeated runs.** Each measure ran once. A difference of one or two questions between configurations
    is inside what a second run could move.
