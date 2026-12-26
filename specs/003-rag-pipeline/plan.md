# Plan: RAG pipeline

> seq: 003 · rag-pipeline · 2026-12-26 · inputs: spec.md (clarified 2026-12-26, amended by D-024), research.md, data-model.md
> Revised after analysis/cross-artifact-analysis-2026-12-26.md (score 73).

## Summary

A third package, `src/ragpipe/`, beside the service of spec 001 and the loop of spec 002. It parses about
300 OSV advisories, cuts them into chunks two ways, embeds them with a local model, keeps them in a SQLite
file through `sqlite-vec`, searches, reranks with a local cross-encoder, and answers with citations that a
program checks. Two scripts measure it: retrieval on a recall test set (local, not billed) and answers on a
harder question set (live, billed). Everything except the corpus fetch, the first builds, the two measures
and one sample question is tested offline with a fake embedder, a fake reranker and spec 001's `FakeClient`.
One new dependency (`sqlite-vec`, 1 MB), no cloud resource, no change to `src/foundations/` or
`src/agentloop/`.

Decisions in force: D-001, D-002, D-004, D-005, D-008, D-012, D-016 (provider, local models, model, stack,
key), D-020 (corpus), D-021 (vector store kind), D-022 (hand-over note), D-023 (this design), D-024 (the spec
amendments after the first analysis) and D-025 (the plan revisions that follow them). Sources are in research.md R-01 to R-14.

## Architecture

<!-- Source: spec.md#FR-001, spec.md#FR-008, spec.md#FR-012, spec.md#FR-017, spec.md#FR-018, spec.md#FR-019 -->

```mermaid
flowchart TD
    FETCH["exercises/rag_fetch_corpus.py (network, by hand)"] --> CORPUS[("data/corpus/osv/*.json")]
    CORPUS --> PARSE["parse.py: load_corpus -> Document, SkippedFile"]
    PARSE --> CHUNK["chunk.py: fixed | section -> Chunk"]
    CHUNK --> SYNC["store.py: VectorIndex.sync (add, keep, remove)"]
    EMB{{"Embedder: Fastembed | Fake"}} --> SYNC
    SYNC --> DB[(".rag/index/<strategy>.db: meta, chunks, vectors (vec0)")]
    Q["question"] --> SEARCH["search.py: check length, embed, nearest, sort"]
    EMB --> SEARCH
    DB --> SEARCH
    SEARCH --> RR["rerank.py: top n by reranker score"]
    RER{{"Reranker: Fastembed | Fake | off"}} --> RR
    RR --> FLOOR{"best score >= floor?"}
    FLOOR -- no --> DECL["declined, no model call"]
    FLOOR -- yes --> CTX["answer.py: context blocks, escaped"]
    CTX --> MODEL{{"ModelClient.complete: ClaudeClient | FakeClient"}}
    MODEL --> CLS["parse citations, classify"]
    CLS --> OUT["Answer: text, class, citations"]
    CLI["python -m ragpipe build | search | ask"] --> SYNC
    CLI --> SEARCH
    RECALL["exercises/rag_recall.py"] --> SEARCH
    RECALL --> KW["keyword.py: BM25 baseline"]
    ANS["exercises/rag_answers.py"] --> CTX
    TOOL["tool.py: search_corpus (agentloop Tool)"] --> SEARCH
```

## Components

<!-- Source: spec.md#FR-001 to spec.md#FR-034 -->

| Path | Holds | Requirements |
|---|---|---|
| `src/ragpipe/__init__.py` | version string | A-001 |
| `src/ragpipe/errors.py` | `RagError` and the named errors of data-model.md | FR-003, FR-010, FR-014 |
| `src/ragpipe/config.py` | `RagSettings` (prefix `RAG_`, environment only), validators for `size > overlap`, `k >= n` | A-005, R-12 |
| `src/ragpipe/parse.py` | `Document`, `Section`, `SkippedFile`, `parse_record`, `load_corpus` | FR-001, FR-002, FR-003 |
| `src/ragpipe/chunk.py` | `Chunk`, `fixed_chunks`, `section_chunks`, `chunk_document`, `embedding_text` | FR-004, FR-005, FR-006 |
| `src/ragpipe/embed.py` | `Embedder`, `FastembedEmbedder`, `FakeEmbedder` | FR-007 |
| `src/ragpipe/store.py` | `VectorIndex`, `BuildReport` | FR-008 to FR-011, FR-013 |
| `src/ragpipe/search.py` | `Hit`, `search` | FR-012, FR-013, FR-014 |
| `src/ragpipe/keyword.py` | `keyword_search` (BM25) | FR-015 |
| `src/ragpipe/rerank.py` | `Reranker`, `FastembedReranker`, `FakeReranker`, `rerank` | FR-016, FR-017 |
| `src/ragpipe/answer.py` | `build_context`, `find_citations`, `classify`, `answer`, `Answer` | FR-018 to FR-023 |
| `src/ragpipe/prompts/*.md` | `answer_grounded.md`, `answer_baseline.md`, `closed_book.md` | FR-018, FR-027 |
| `src/ragpipe/pipeline.py` | `build_index(settings, embedder, strategy)`, `retrieve(...)`, `ask(...)`: the stages in order | FR-009, FR-030 |
| `src/ragpipe/cli.py`, `__main__.py` | `python -m ragpipe build | search | ask` | FR-002, FR-020, FR-030 |
| `src/ragpipe/tool.py` | `retrieval_tool(searcher)` for spec 002's registry | FR-031 |
| `src/ragpipe/testsets.py` | loaders and checks of the two sets; `is_relevant`, `is_correct`, `normalise` | FR-024, FR-026, A-010 |
| `exercises/rag_fetch_corpus.py` | the corpus fetch (R-01) | FR-001, A-017 |
| `exercises/rag_recall.py` | the retrieval measure | FR-025 |
| `exercises/rag_answers.py` | the answer measure with the cost stop | FR-027, FR-028, FR-029 |
| `data/corpus/osv/`, `data/corpus/SELECTION.md` | the corpus and how it was picked | FR-001, NFR-009 |
| `data/rag_recall.jsonl`, `data/rag_questions.jsonl` | the two sets | FR-024, FR-026 |
| `results/rag_recall.json`, `results/rag_answers.json` | results of the measures | FR-025, FR-027 |
| `notes/rag-*.md` | five notes and the hand-over note | FR-033, FR-034 |
| `tests/ragpipe/` | offline tests, `conftest.py` with the fakes and a small corpus written to `tmp_path` | SC-001 to SC-009, SC-014, SC-015, SC-017 |
| `pyproject.toml`, `uv.lock`, `Makefile`, `.env.example`, `.gitignore`, `README.md`, `data/ATTRIBUTION.md` | `sqlite-vec`, the package path, four make targets, the `RAG_` settings, `.rag/`, the commands, the attribution | FR-030, NFR-001, NFR-004, NFR-009 |

No file under `src/foundations/`, `src/agentloop/`, `tests/test_*.py`, `tests/agentloop/`, `data/advisories/`
or `.github/workflows/` is changed.

## The stages

### Parse

<!-- Source: spec.md#FR-001, spec.md#FR-002, spec.md#FR-003 -->

`load_corpus(root)` resolves the root, lists `*.json` directly under it in sorted order, and for each path
checks that its resolved form is inside the resolved root before opening it; a path that is not raises
`CorpusPathError` and stops the load, because it means the root itself is not what it claims. A file that
fails for its content becomes a `SkippedFile` and the load goes on. `python -m ragpipe build` prints every
skipped file with its reason and exits 1 when there is one, unless `--allow-skipped` is given; with the flag
it builds from the documents that parsed and still prints them.

The loader takes a root and lists it; no caller hands it a file path, so `..` and an absolute path can
reach a file only as the target of a symbolic link inside the root. The tests of SC-002 therefore make
three links: to an outside file, with a relative target that holds `..`, and with an absolute target. Each
gives `CorpusPathError` and the outside file is not opened. `parse_record` is called by `load_corpus` only,
after that check.

### Chunk

<!-- Source: spec.md#FR-004, spec.md#FR-005, spec.md#FR-006 -->

`chunk_document(document, strategy, size, overlap) -> list[Chunk]`, pure functions over the parsed document.
Ids come from a hash of the settings and the text, so the same input gives the same ids on any machine, and
a change of one character changes that chunk's id.

### Embed and index

<!-- Source: spec.md#FR-007, spec.md#FR-008, spec.md#FR-009, spec.md#FR-010, spec.md#FR-011 -->

`build_index` parses, chunks, opens or creates `<index_dir>/<strategy>.db` and calls `sync`. Embedding runs
in batches of 32 chunks; each batch is checked (length, finite, not zero) and written in the same
transaction as its rows in `chunks`, so an interrupted build leaves whole batches and the next build
continues from the ids that are missing. The build prints documents, chunks added, kept and removed, and
seconds (NFR-008).

Failure paths, each with a test:

| Case | Result |
|---|---|
| index file absent at `search` or `ask` | `IndexNotBuiltError`, exit 2, the message names `make rag-build` |
| `embedding_model`, `dimension` or `format_version` differs | `IndexMismatchError(key, stored, configured)`, exit 2; `build --rebuild` deletes that one file inside the index directory and builds again |
| the file is not a database of this layout | `IndexCorruptError`, exit 2 |
| the embedder returns a wrong length, a value that is not finite, or a zero vector | `InvalidVectorError`; the batch is not written |
| the embedder raises | the error passes up; earlier batches stay; exit 2 with the error type's name |

### Search and rerank

<!-- Source: spec.md#FR-012, spec.md#FR-013, spec.md#FR-014, spec.md#FR-015, spec.md#FR-016, spec.md#FR-017 -->

`search` validates the question, embeds it, asks the index for `k` rows with the filter, and sorts by score
and id. `rerank` scores `embedding_text` of each hit and keeps `n`. A reranker that raises, or returns a
wrong count or a value that is not finite, gives `RerankError`: the pipeline does not fall back to the search
order without saying so, it stops, and `RAG_RERANK=off` is the stated way to run without one.

### Answer

<!-- Source: spec.md#FR-018, spec.md#FR-019, spec.md#FR-020, spec.md#FR-021, spec.md#FR-022, spec.md#FR-023 -->

`answer(question, hits, client, prompt="grounded") -> Answer`: floor check on the best `score` of the hits
it is given (the ones kept after reranking), context with escaping and the size limit, one `complete` call,
citations, class. With `prompt="closed_book"` there are no hits and no floor check, and the model is always
called (data-model.md "Answer"). The order of the class rules and
the escaping are in data-model.md. `python -m ragpipe ask`:

| Class | Printed | Exit code |
|---|---|---|
| `supported` | the answer, `class: supported`, each cited chunk with its document id and section, tokens | 0 |
| `declined` | `NOT_IN_CONTEXT`, `class: declined`, whether the model was called | 0 |
| `invalid_citation`, `uncited`, `refused` | the text, the class, and "not a supported answer" | 1 |
| no credential, no index, a mismatch, an invalid question, a `ServiceError` | one line `ragpipe: ...` on standard error | 2 |

Text from the model is printed with control characters replaced by `?`, as spec 002's command does.

### The retrieval tool

<!-- Source: spec.md#FR-031 -->

research.md R-13. The tool is built by a function and registered by the caller; nothing registers it by
default.

## The measures

<!-- Source: spec.md#FR-024, spec.md#FR-025, spec.md#FR-026, spec.md#FR-027, spec.md#FR-028, spec.md#FR-029 -->

- **`exercises/rag_recall.py`.** Loads and checks the recall test set; for each strategy builds or updates
  its index; for each question runs keyword search (top 5), vector search (top 5) and vector search of 20
  with reranking to 5; records the rank of the first relevant chunk. Writes `results/rag_recall.json`. It
  builds no model client and makes no billed call; it runs the same with `ANTHROPIC_API_KEY` unset. For
  each strategy it lists the rows that have no relevant chunk at the run's settings (`no_relevant_chunk`),
  and it writes and prints `lowest_best_score` for the two vector configurations (AV-03). Exit code 0 when
  the file is written, whatever the figures; 2 when the set or the corpus is invalid.
- **`exercises/rag_answers.py`.** Loads and checks the harder question set; opens the index of
  `RAG_CHUNK_STRATEGY` (it does not build); for each question and each condition calls the answer step
  (`closed_book` sends no context, skips retrieval and the floor, and makes one model call for every
  question), adds the cost, and before starting each question
  checks the running cost against `RAG_ANSWER_COST_CEILING_USD`. Rows not started are `not_run`. A
  `ServiceError` other than a refusal gives a row of class `error` and the run goes on. Writes
  `results/rag_answers.json` with the rows, the sent chunk ids and the citations. Exit code 0 when the file
  is written; 2 with no credential, no index, or an invalid set. It takes `model=` and `embedder=`
  arguments so the offline tests run it with the fakes.

Neither script decides whether a success criterion is met; the task that runs it records the figures in
verification.md and the note.

## Security controls

<!-- Source: spec.md#NFR-001, spec.md#NFR-002, spec.md#NFR-003, spec.md#NFR-004, spec.md#FR-003, spec.md#FR-011, spec.md#FR-022 -->

| Control | Where | Test |
|---|---|---|
| Corpus files are read only inside the resolved root; outward symlinks refused | `parse.load_corpus` | `test_rag_parse.py` |
| Corpus text is never executed, never part of a path, never part of SQL (bound parameters, fixed filter fields) | `store.py`, `search.py` | `test_rag_store.py`, `test_rag_search.py` |
| The index is SQL data; `trusted_schema` off; only `vec0` is loaded, then loading is switched off | `store.py` | `test_rag_store.py` |
| No `pickle`, `marshal`, `shelve`, `dill`, `eval(` or `exec(` in `src/ragpipe/` or the three scripts | all | `test_rag_no_code_loading.py` (reads the source files) |
| Chunk text and the question reach the model only inside escaped, delimited blocks; the `section` attribute is escaped; the system prompt is a file constant | `answer.py` | `test_rag_injection.py` |
| A citation counts only when its id was sent in that call | `answer.classify` | `test_rag_answer.py` |
| A zero or malformed vector is refused; a failing reranker stops the pipeline | `store.py`, `rerank.py` | `test_rag_store.py`, `test_rag_rerank.py` |
| The key is a `SecretStr` and never printed; result files hold counts, ids and prices | `config.py`, scripts | `test_rag_config.py`, `test_rag_answers_script.py` |
| No network at question time besides the model call | all of `src/ragpipe/` | `test_rag_no_code_loading.py` also refuses `urllib`, `requests`, `httpx`, `socket` and `subprocess` in `src/ragpipe/` |
| No RAG or agent framework in `pyproject.toml` or `uv.lock` | | `test_rag_no_framework.py` |
| The fetched corpus passes the secret scan before it is recorded; a flagged record is left out, not edited (research.md R-01) | `exercises/rag_fetch_corpus.py`, the fetch task | `gitleaks dir data/corpus` in the fetch task's check |

The two models are named in settings and downloaded by `fastembed` on first use; this plan does not verify
whether `fastembed` pins a model revision, so NFR-003's "pinned by revision where the library allows it" is
met by name and by the locked `fastembed` version only. It is assumption AV-09: the task that first has both
models on disk records the revision each was fetched at.

## Test strategy

<!-- Source: spec.md#SC-001 to spec.md#SC-017 -->

Offline (`make test`), no credential, no network, no model download:

| File | Covers |
|---|---|
| `test_rag_no_framework.py` | no framework among the dependencies (also in the security table) |
| `test_rag_fetch_corpus.py` | the selection rule, the top-up, repeats, withdrawn and left-out ids, a refused request, ids and dates checked before they reach a URL or a path; a fake `get`, no network |
| `test_rag_errors.py` | the class tree and the message of `IndexMismatchError` |
| `test_rag_fixtures.py` | the six fixture records exist and parse |
| `test_rag_config.py` | defaults, validators, the key is secret, `.env` is not read |
| `test_rag_parse.py` | SC-002: a record to a document; each skip reason; the others still parse; `..`, absolute path and outward symlink refused; a `#` inside a code fence is not a heading |
| `test_rag_chunk.py` | SC-003: size, overlap, coverage, no empty chunk; no section crossing; an oversize section is cut; ids equal across runs and different for different text |
| `test_rag_embed.py` | the fake is deterministic, unit length, closer for shared words |
| `test_rag_store.py` | SC-004, SC-005: second build adds zero; change and removal counts; mismatch errors name the key; not built; corrupt; zero vector refused; `nearest` equals a plain cosine ranking; the filter; an unknown filter field refused; `trusted_schema` is off and extension loading is off after open; an interrupted build keeps whole batches |
| `test_rag_search.py` | SC-006: order and scores, same order twice, filter, empty index, blank and over-length question |
| `test_rag_keyword.py` | BM25 ranks the chunk that holds the rare word first; version strings stay one token |
| `test_rag_rerank.py` | SC-007: top `n`, subset, off keeps order, bad reranker output raises |
| `test_rag_answer.py` | SC-008: each class from a scripted reply; the floor makes zero calls; `closed_book` makes one call with no hits; the context limit drops from the end; an empty reply is `uncited` |
| `test_rag_injection.py` | SC-009: the injected chunk, a `</chunk>` break-out attempt, a heading with `"` and `>`, the system prompt unchanged, the class `invalid_citation` |
| `test_rag_cli.py` | exit codes and output of `build`, `search`, `ask`, with the fakes passed in; an embedder that raises gives exit 2 |
| `test_rag_testsets.py` | on the fixture corpus: the loaders refuse each broken rule; relevance and correctness; the named count; rows with no relevant chunk |
| `test_rag_recall_set.py`, `test_rag_question_set.py` | the two committed sets load against the committed corpus with the real minimums; every recall row has a relevant chunk under both strategies at the default settings |
| `test_rag_recall_script.py`, `test_rag_answers_script.py` | the two scripts on a small corpus with the fakes: the result file shape, the cost stop, `not_run`, `error` rows |
| `test_rag_tool.py` | SC-014: registered in spec 002's registry, read-only, allowed by the default policy, a scripted loop run receives chunk ids; `k = 10` returns whole JSON lines within the size limit |
| `test_rag_no_code_loading.py`, `test_rag_no_framework.py` | the source and dependency checks above |
| `test_rag_notes.py` | SC-015, SC-017 |

Local and live, run by hand and recorded in verification.md: the corpus fetch (AV-01), the first build
(AV-06), the retrieval measure (SC-010, AV-03, AV-07), one sample question (SC-013), the answer measure
(SC-011, SC-012, AV-04, AV-05, AV-08), and the CI run (SC-016, AV-02). The sample question and the answer
measure are billed and need the user's agreement; the fetch, the build, the sample question and the
retrieval measure use the network or download a model (the sample question is the first run that loads the
reranker), and the user is told first.

A test that needs an index builds it in `tmp_path` with the fake embedder; no test reads `.rag/`. Two tests
read the committed corpus: `test_rag_recall_set.py` and `test_rag_question_set.py` (no model, no network).
Every other test uses the fixture corpus of `conftest.py`.

NFR-007: the offline suite of specs 001 and 002 is 1,089 tests in 10 seconds on this machine
(`uv run pytest -q`, 2026-12-26). The final review runs the whole suite under `timeout 60`.

## Risks

| # | Risk | Handling |
|---|---|---|
| R1 | The recall threshold, the answer thresholds, the floor and the cost are unmeasured (A-006, A-007, A-008; AV-03 to AV-08) | Each has a confirming task; a figure that fails is recorded as it is and the user decides. The sets are not tuned after a score is seen |
| R2 | The test sets cannot fail, as in specs 001 and 002 | The loader rules of R-10: chunk-level relevance, half the recall questions not named, `absent_texts` checked against the corpus |
| R3 | `sqlite-vec` is before version 1 | Pinned in `uv.lock`; all use is in `store.py`; the exactness test would catch a changed search |
| R4 | The embedding speed makes a build slow | Incremental build; batches committed as they finish; the note records the measured time |
| R5 | The model miscopies an id or declines with extra words | The class rules are strict on purpose; the result file keeps every row, so the note can count how many replies failed for each reason (AV-04) |
| R6 | Python without loadable SQLite extensions (stock macOS) | The README names it; this machine and CI use uv's Python |
| R7 | A fetched advisory quotes a sample key and the gitleaks hook stops the commit | The fetch task scans `data/corpus/` first; a flagged record of the newest-per-ecosystem group is left out, listed in SELECTION.md and replaced by the top-up; a flagged record of the 36 fixed ones goes to the user. The hook is never bypassed and no allowlist entry is added without the user |

## Phases

1. **Setup:** the package, `sqlite-vec`, the make targets, settings in `.env.example`, `.rag/` ignored; the
   corpus fetch and its record.
2. **Foundational:** errors, settings, the two fakes and the test fixtures.
3. **US1 Parse.** 4. **US2 Chunk.** 5. **US3 Index and build.** 6. **US4 Search** (with the keyword
   baseline). 7. **US5 Rerank.** 8. **US6 Answer** (with the `ask` command). 9. **US7 Retrieved text is
   data.** 10. **US8 Retrieval measure** (the set, the script, the local run). 11. **US9 Answer measure**
   (the set, the script, the live run). 12. **US10 Retrieval tool.** 13. **US11 Hand-over note.**
14. **Polish:** the notes test, the README, the final review against `origin/main`.

Each story phase writes its tests first and closes with its note where FR-033 names one.
