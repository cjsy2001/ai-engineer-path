# Research: RAG pipeline

> seq: 003 · rag-pipeline · 2026-12-26 · inputs: spec.md (clarified 2026-12-26, amended by D-024)
> Revised after analysis/cross-artifact-analysis-2026-12-26.md: R-01, R-10 to R-13 and the AV table.

Each section is one technical choice: Decision, Rationale, Alternatives, Facts and sources. A fact is cited
to a page (with the date it was read) or to a command run on 2026-12-26. Anything not verified is listed
under "Assumptions to verify" with the task that verifies it.

The spike of this phase is kept in `specs/003-rag-pipeline/spike/`: `spike.py.txt` (the script),
`spike-output.txt` (its output), `fetch.py.txt` (how its corpus was fetched) and `probe-sqlite-vec.py.txt`.
It ran on this machine, with no billed call and no credential. It is evidence for this file only; no task
runs it again.

## R-01 Corpus: source, selection and fetch

- **Decision.** The corpus is OSV records from the GitHub Advisory Database, stored as
  `data/corpus/osv/<id>.json`. The selection rule is fixed here, before any score exists:
  1. the 24 records of spec 001, copied unchanged from `data/advisories/osv/`;
  2. the 12 widely known advisories named below;
  3. for each of the ecosystems `pip`, `npm`, `maven` and `go`: the 75 most recently published advisories
     that are GitHub-reviewed and not withdrawn at fetch time.
  If the total after removing repeats is under 300, step 3 takes more per ecosystem, the same number for
  each, until it is at least 300. `exercises/rag_fetch_corpus.py` applies the rule and writes
  `data/corpus/SELECTION.md` with the rule, the fetch date and the id list by group. It is run once by hand
  and is the only code of this spec that uses the network besides the model call.
- **Rationale.** D-020. Recent advisories are after the model's training, so their facts cannot come from
  memory; the widely known ones are the opposite, which the memory-tempting questions need (A-016). Four
  ecosystems give the `ecosystem` filter something to select. "Most recent at fetch time" needs no judgement
  about content, so the choice cannot be tuned to a score.
- **Alternatives.** Hand-picking advisories by topic: rejected, it invites tuning. The whole database:
  far over what the embedding speed of this machine allows (R-04).
- **Widely known advisories** (each looked up by CVE id with `gh api /advisories?cve_id=...` on 2026-12-26;
  all are `reviewed` and not withdrawn):

  | Id | CVE | Summary in the database |
  |---|---|---|
  | GHSA-jfh8-c2jp-5v3q | CVE-2021-44228 | Remote code injection in Log4j |
  | GHSA-7rjr-3q55-vv33 | CVE-2021-45046 | Incomplete fix for Apache Log4j vulnerability |
  | GHSA-36p3-wjmg-h94x | CVE-2022-22965 | Remote Code Execution in Spring Framework |
  | GHSA-599f-7c49-w659 | CVE-2022-42889 | Arbitrary code execution in Apache Commons Text |
  | GHSA-j77q-2qqg-6989 | CVE-2017-5638 | Apache Struts vulnerable to remote arbitrary command execution |
  | GHSA-qxxx-2pp7-5hmx | CVE-2017-7525 | jackson-databind is vulnerable to a deserialization flaw |
  | GHSA-8q59-q68h-6hv4 | CVE-2020-14343 | Improper Input Validation in PyYAML |
  | GHSA-jf85-cpcp-j695 | CVE-2019-10744 | Prototype Pollution in lodash |
  | GHSA-xvch-5gv4-984h | CVE-2021-44906 | Prototype Pollution in minimist |
  | GHSA-qppj-fm5r-hxr3 | CVE-2023-44487 | HTTP/2 Stream Cancellation Attack |
  | GHSA-6c3j-c64m-qhgq | CVE-2019-11358 | XSS in jQuery as used in Drupal, Backdrop CMS, and other products |
  | GHSA-mh6f-8j2x-4483 | (none) | Critical severity vulnerability that affects event-stream and flatmap-stream |

- **Facts and sources.**
  - `GET /advisories` with `type=reviewed`, `ecosystem`, `sort=published`, `direction=desc`, `per_page=100`
    returned 100 advisories per ecosystem, each with `ghsa_id`, `published_at`, `withdrawn_at`, `summary`,
    `description` and `vulnerabilities` (run for the four ecosystems on 2026-12-26; `fetch.py.txt`).
    70 per ecosystem gave 273 distinct ids, so 75 per ecosystem with the 36 others is expected to pass 300;
    the top-up rule covers the case that it does not.
  - The OSV record of an advisory is served at
    `https://raw.githubusercontent.com/github/advisory-database/main/advisories/github-reviewed/<YYYY>/<MM>/<id>/<id>.json`,
    with year and month of `published_at`: the URL for GHSA-jfh8-c2jp-5v3q returned HTTP 200 (`curl`,
    2026-12-26). The records already in `data/advisories/osv/` have `schema_version`, `id`, `aliases`,
    `summary`, `details` (markdown), `affected` and `database_specific.severity`.
  - Licence CC-BY 4.0, as recorded in `data/ATTRIBUTION.md` (spec 001 research R-10).
  - Sizes in the spike corpus (273 from the API and the 24 local, 287 distinct): 928,849 characters of
    description text; per advisory minimum 230, median 2,038, maximum 20,335; 243 of 273 hold a markdown
    heading.
  - **Dates of the fixed records.** The 12 widely known advisories are in no listing, so the script asks
    `GET /advisories/<ghsa_id>` for each: for GHSA-mh6f-8j2x-4483 it returned `published_at`
    `2018-11-26T23:58:21Z`, `type` `reviewed`, `withdrawn_at` null (`gh api`, 2026-12-26). The 24 records of
    spec 001 are copied from disk and need no request. One run is 4 list requests, 12 single lookups and
    about 310 raw-file requests.
  - **What reaches a URL or a path.** An id is used only when it matches
    `GHSA-[0-9a-z]{4}-[0-9a-z]{4}-[0-9a-z]{4}`, and a `published_at` only when it starts with
    `\d{4}-\d{2}-`; a record that fails either check is not fetched and is reported.
  - **Secret scan.** The corpus is committed, and the gitleaks hook reads it. Before anything is recorded,
    the fetch task runs `gitleaks dir data/corpus` with the repo's config (the image of `make gitleaks`;
    `gitleaks dir --help` printed "scan directories or files for secrets", v8.30.1, 2026-12-26). A flagged
    record of step 3 is left out by id (`--exclude <id>`, listed in SELECTION.md under "Left out" with the
    rule that fired), and the top-up fills the count. This rule is fixed here, before any score exists, and
    depends on no retrieval result. A flagged record of steps 1 or 2 is reported to the user. No record is
    edited.
  - The script uses `urllib` from the standard library and no token. The unauthenticated REST limit is not
    verified here; the script makes 4 list requests and one raw-file request per record, and stops with the
    HTTP status when a request is refused. (Assumption AV-01.)

## R-02 Parsing

- **Decision.** A parser written in this repo over `json` and line-by-line markdown heading detection
  (data-model.md "Document, Section"). No markdown library. A heading is a line that starts with one to six
  `#` and a space, outside a fenced code block (a line starting with three backticks or three tildes toggles
  the fence).
- **Rationale.** FR-001 needs only headings and the text under them; the text itself is kept as written,
  because it is what the model reads and what relevance is judged on. A markdown library would add a
  dependency to drop formatting that should stay.
- **The Overview section** is built from the structured fields because a fix version is often only there:
  in the spike corpus the API lists `first_patched_version` per package, apart from the description.
- **Alternatives.** Use the rendered `data/advisories/<id>.txt` files of spec 001: they exist for 24 records
  only, and their renderer belongs to spec 001's exercises.

## R-03 Vector store: sqlite-vec

- **Decision.** `sqlite-vec` (the `vec0` virtual table) inside a SQLite file, through Python's `sqlite3`.
  It is added to the project's default dependencies. Layout and rules are in data-model.md "Index".
- **Rationale.** D-021 asks for a library in the same process with files on disk. `sqlite-vec` is the only
  candidate that is small enough for the default install, so the offline tests can build and search a real
  index (NFR-004), and whose file is plain SQL data (FR-011).
- **Alternatives, measured in a scratch project on 2026-12-26** (`du -sm` of the installed packages):

  | Library | Version | Installed size | Why not |
  |---|---|---|---|
  | sqlite-vec | 0.1.9 | 1 MB, no dependencies | chosen |
  | LanceDB | 0.42.1 | 215 MB, plus pyarrow 186 MB | too large for the default install and the CI run |
  | Qdrant client, local mode | 1.21.0 | 4 MB, plus grpcio 18 MB and numpy 30 MB | `qdrant_client/local/persistence.py` imports `pickle` and stores points with it; FR-011 forbids that format |
  | Chroma | 1.5.9 | 57 MB of Rust bindings plus its dependencies | large, and it brings an embedding and server layer this spec does not use |

- **Facts and sources.**
  - Licence "Apache-2.0, MIT"; the README says "`sqlite-vec` is a pre-v1, so expect breaking changes!"
    (<https://github.com/asg017/sqlite-vec>, read 2026-12-26). The version is pinned by `uv.lock`.
  - Loading: `db.enable_load_extension(True); sqlite_vec.load(db); db.enable_load_extension(False)`. The
    default SQLite of macOS does not support extensions and gives
    `AttributeError: 'sqlite3.Connection' object has no attribute 'enable_load_extension'`
    (<https://alexgarcia.xyz/sqlite-vec/python.html>, read 2026-12-26). On this machine the project's Python
    3.12.12 (installed by uv) has SQLite 3.50.4 and `enable_load_extension` (command, 2026-12-26). CI
    installs Python with uv as well (`.github/workflows/ci.yml`). (Assumption AV-02 for the CI runner.)
  - A column declared `embedding float[768] distance_metric=cosine` uses cosine distance "instead of the
    default L2 distance"; a KNN query is `where embedding match :query and k = 10`
    (<https://alexgarcia.xyz/sqlite-vec/features/knn.html>, read 2026-12-26).
  - Metadata columns hold text, integer, float or boolean, "can be included in the WHERE clause of a KNN
    query" with `=`, `!=`, `>`, `>=`, `<`, `<=`, and at most 16 are allowed
    (<https://alexgarcia.xyz/sqlite-vec/features/vec0.html>, read 2026-12-26). The index uses three, with
    `=` only.
  - Probes with 0.1.9 on 2026-12-26 (`probe-sqlite-vec.py.txt`): a KNN query with `severity = 'high'` returns
    only matching rows, and a value that matches nothing returns no row; a plain `select ... where doc_id =`
    and `delete` work on the table; inserting a vector of the wrong length fails with "Dimension mismatch
    for inserted vector"; opening the file without the extension fails with "no such module: vec0"; the
    queries work with `PRAGMA trusted_schema = OFF`.
  - **A KNN query allows only `ORDER BY distance`:** `order by distance, chunk_id` fails with "Only a single
    'ORDER BY distance' clause is allowed on vec0 KNN queries". Rows of equal distance came back in an order
    that is not by id. So `search` sorts the returned rows by score and chunk id in Python (FR-012).
  - **A zero vector has distance `None` and is returned first.** The index therefore refuses a zero vector
    (data-model.md "Embedder").
  - Whether `vec0` search is exact is **not stated** on the pages read. A test compares `nearest` with a
    plain-Python cosine ranking over the same vectors and must find the same order (A-014; plan.md
    "Test strategy").
  - A SQLite file can hold triggers and views, which run SQL and not program code. `trusted_schema = OFF`
    and loading no extension but `vec0` keep an index file from doing more than return wrong rows; an index
    is rebuilt from the corpus by one command and is never fetched from anywhere.

## R-04 Embedding model

- **Decision.** `BAAI/bge-base-en-v1.5` through `fastembed` 0.10.0, as in spec 001 (D-012). Questions and
  chunks are embedded the same way with `embed`; no query instruction. `fastembed` stays in the `exercises`
  dependency group and is imported inside the constructor of the embedder.
- **Rationale.** A-003. The model and library are already locked and measured in spec 001. In the spike,
  `query_embed` gave the same recall and reciprocal rank as `embed` in all three index variants, so the
  simpler call is kept.
- **Facts.** 768 dimensions, 0.21 GB, MIT (spec 001 research R-09). `TextEmbedding` offers `embed`,
  `query_embed` and `passage_embed` (`dir(TextEmbedding)`, fastembed 0.10.0, 2026-12-26).
- **Speed, measured in the spike:** 2.5 to 3.2 chunks per second while embedding (1,473 chunks in 584 s;
  2,123 chunks in 663 s), on this machine's CPU with other work running (load average over 7). A first build
  of one strategy is therefore about ten minutes, and the retrieval measure, which builds both, about twenty.
  The incremental build (FR-009) makes this a one-time cost. One question took 92 to 98 ms including its
  embedding. The speed on an idle machine is not measured (AV-06).
- **Alternative.** `bge-small-en-v1.5` is smaller and faster but ranked 7 of 10 in spec 001 against 9 of 10.

## R-05 Chunking

- **Decision.** Two strategies, `fixed` and `section` (data-model.md), with `size` 800 characters and
  `overlap` 100 as working defaults. What is embedded for a chunk is the title, the section heading and the
  text (`embedding_text`). The default strategy for `ask` is `section`.
- **Rationale.** FR-004, FR-005. 800 characters is well inside the model's input and gave 1,473 chunks
  (`fixed`) and 2,123 chunks (`section`) on the 287 spike documents. The title is embedded with each chunk
  because a piece from the middle of an advisory often does not name the product.
- **What the spike showed, and did not.** On 24 questions, with and without the title, every configuration
  found the right document in the top 5 (`spike-output.txt`). The spike cannot rank the strategies or the
  title choice: the slice is too easy (R-10). The retrieval measure does that, for both strategies.
- **Not measured:** the best size and overlap. They are settings; the note of the measure records what was
  tried. No success criterion depends on a particular value.

## R-06 Reranker

- **Decision.** `Xenova/ms-marco-MiniLM-L-6-v2` through `fastembed.rerank.cross_encoder.TextCrossEncoder`.
  Search returns `k = 20` candidates and reranking keeps `n = 5`.
- **Rationale.** A-004. The library is already locked, so reranking adds no dependency. The model is the
  smallest listed, which matters on a CPU.
- **Facts.** `TextCrossEncoder.list_supported_models()` of fastembed 0.10.0 (2026-12-26) lists it at 0.08 GB,
  licence apache-2.0; also `Xenova/ms-marco-MiniLM-L-12-v2` (0.12 GB), `BAAI/bge-reranker-base` (1.04 GB,
  MIT) and `jinaai/jina-reranker-v1-turbo-en` (0.15 GB). The same list is on
  <https://qdrant.github.io/fastembed/examples/Supported_Models/> (read 2026-12-26).
  `rerank(query, documents, batch_size=64)` returns one float per document (`inspect.signature`).
- **Speed, measured in the spike:** 37 to 47 s for 24 questions of 20 candidates each, so 1.6 to 1.9 s per
  question, under the same load as R-04.
- **Not shown by the spike:** that reranking helps. Reciprocal rank went from 0.979 to 1.000 in two variants
  and from 1.000 to 0.958 in the third, on 24 easy questions. SC-010 records the figures side by side and
  requires no order between them.
- **Alternatives.** `BAAI/bge-reranker-base`: 13 times the size; a candidate if the measure shows the small
  model hurts. Reranking with the answer model: rejected by A-004.

## R-07 Keyword baseline

- **Decision.** BM25 (k1 = 1.2, b = 0.75) in plain Python over `embedding_text`, with tokens matched by
  `[a-z0-9][a-z0-9._-]*` on lower-cased text, so that a version such as `1.9.1` and a package name stay one
  token. It lives in `src/ragpipe/keyword.py` and is used only by the retrieval measure (FR-015).
- **Rationale.** A baseline shows what the embedding adds. At about 2,000 chunks a plain scan is fast
  enough; no library.
- **Fact.** In the spike BM25 found the right document for 24 of 24 questions (reciprocal rank 1.000 with
  the title, 0.890 without). On questions that name the product, keyword search is as good as vector
  search: this is why the recall test set must hold questions that do not (R-10).

## R-08 The answer step and the model client

- **Decision.** The answer step calls `complete(system, user)` of spec 001's `ModelClient`
  (`src/foundations/llm/`): `ClaudeClient` for live runs and `FakeClient` in tests. `ragpipe` builds
  `foundations.config.Settings` from its own `RAG_` settings and the shared key, and changes nothing in
  `src/foundations/`. The model is `claude-opus-5-6` at effort `low` (A-002).
- **Rationale.** One plain-text call with a system prompt is exactly `complete`. The client already maps
  the SDK's errors to typed errors and raises `ModelRefused` for a refusal, which is the `refused` class of
  FR-019. The loop of spec 002 is not used: the answer step has no tool and one call.
- **Facts.** `Settings(ANTHROPIC_API_KEY=..., model=..., effort=..., timeout_seconds=..., max_retries=...,
  max_tokens=...)` builds with the given values (command, 2026-12-26). `ClaudeClient.complete` returns
  `ModelReply(stop_reason, text, usage)` and retries through the SDK's `max_retries`
  (`src/foundations/llm/claude.py`). Prices: USD 4 and USD 20 per million input and output tokens
  (`exercises/_common.py`, from spec 001 research R-03, read 2026-12-21).
- **The decline reply** is `NOT_IN_CONTEXT`, the string of spec 001 (D-007), named in all three prompts.
- **Alternative.** A new client in `ragpipe`: it would repeat `ClaudeClient` line for line.

## R-09 Citations and classification

- **Decision.** The model cites a chunk by writing its id in square brackets. The id is
  `<doc_id>#<position>-<8 hex>` (data-model.md "Chunk"), found in a reply by one regular expression. The
  class of a reply is computed by the program in a fixed order (data-model.md "Answer").
- **Rationale.** FR-019, FR-022. An id that carries the document id lets a reader see the source without a
  lookup, and the hash part makes a guessed id fail: a model that invents `GHSA-...#3` without the hash
  cites nothing valid. The check is membership in the set of ids that were sent, so no text from the corpus
  or the question can change its outcome.
- **Delimiters.** Each chunk is sent inside `<chunk ...>` and `</chunk>`. In corpus text and in the question,
  `<chunk` and `</chunk` in any case are rewritten to `&lt;chunk` and `&lt;/chunk`, so a chunk cannot end
  its own block or start a second one with an id of its choosing (SC-009).
- **What is not checked** (A-011): that the cited chunk supports each sentence. For questions of the test
  sets, correctness is a string check (A-010).
- **Not measured:** how often the model copies an id wrongly or declines with extra words, both of which
  would count against SC-011 (AV-04).

## R-10 The two test sets, and how they stay able to fail

- **Decision.** The rules are in data-model.md "Recall test set, Harder question set". Both sets are written
  by reading the corpus, before the first run of either measure, and each row is checked by the loader
  against the corpus.
- **Why the rules exist.** The spike used the 24 questions of spec 001 (`data/questions.jsonl`). Every
  configuration, keyword search included, found the right document in the top 5 for all 24, because each
  question names its product. A set like that cannot show a difference between chunking strategies, or
  between search with and without reranking. It is the failure of spec 001's question set (D-013) and of
  spec 002's scenario set (MEM-008) again. So:
  - **Recall test set:** relevance is judged per chunk, not per document: the chunk must come from the
    document and hold the answer text. At least half of the questions are not named: they hold neither the
    advisory id, nor a CVE id, nor a package name of their document. The loader counts this.
  - **Recall test set, labels:** an answer text that crosses a chunk boundary has no relevant chunk, and
    the question would count as a miss whatever the search does. With windows of 800 and an overlap of 100
    any text of up to 101 characters lies whole in some `fixed` window, but a section cut by the `section`
    strategy has no such bound across the cut. So a test asserts that every committed row has a relevant
    chunk under both strategies at the default settings, and the measure lists `no_relevant_chunk` for the
    settings of its run (FR-024, D-024).
  - **Harder question set:** `memory_tempting` rows are about the 12 widely known advisories and ask for a
    fact that the corpus does not hold; `absent_texts` lists what a reply from memory would say, and the
    loader refuses the row when the corpus holds it. `near_miss` rows ask about a package or version next
    to one the corpus covers; `doc_id` is that neighbouring document, `absent_texts` holds the neighbour's
    value and must be in it, and `asked` names the package or version of the question, which must be
    in the question and not in the neighbour's text. Each of these can fail in the loader.
- **Not measured:** whether the model does answer the memory-tempting questions from memory in some
  condition (SC-012). The no-context condition is the one most likely to (AV-05).
- **Authoring** (A-015): the rows are written by the implementer, a model, from the corpus text and
  recorded in `data/ATTRIBUTION.md`. The loader is the check against the source. While writing, the
  implementer runs no search, embedding or rerank and calls no model through the pipeline or the API.

## R-11 Package, commands and reuse

- **Decision.** A third package `src/ragpipe/`, added to the wheel packages in `pyproject.toml`. Tests in
  `tests/ragpipe/`, named `test_rag_*.py`. Scripts in `exercises/`. Commands:

  | Command | Runs | Needs |
  |---|---|---|
  | `make rag-build` | `uv run --group exercises $(ENV_FILE) python -m ragpipe build $(ARGS)` | the embedding model (downloaded on first use) |
  | `make rag-ask Q="..."` | `uv run --group exercises --env-file .env python -m ragpipe ask "$(Q)"` | a built index, both models, the credential |
  | `make rag-recall` | `uv run --group exercises $(ENV_FILE) python -m exercises.rag_recall` | both models; no credential |
  | `make rag-answers` | `uv run --group exercises --env-file .env python -m exercises.rag_answers` | a built index, both models, the credential |

  `ENV_FILE` is the Makefile's existing variable: `--env-file .env` when the file exists, nothing
  otherwise. All four targets therefore read the same `RAG_` settings, so an index is built with the
  settings it is later asked with. `rag-build` and `rag-recall` still need no `.env` and no credential: the
  key may be in their environment and no code path of theirs builds a model client. `rag-ask` and
  `rag-answers` fail at once without `.env`, as `make live` does.

- **Rationale.** FR-030. The layout follows specs 001 and 002, so `pytest` finds the tests through the
  existing `pythonpath = ["."]` and `testpaths = ["tests"]`, and the package is importable after
  `uv sync --locked` because it is in the wheel.
- **Reuse, without changing either package:** `foundations.llm` and `foundations.config` (R-08);
  `exercises/_common.py` for prices and result files; `agentloop.tools.registry.Tool` for the retrieval tool
  (R-13).
- **Fact.** `ragpipe` imports `sqlite_vec` at module level in `store.py` only; `fastembed` only inside two
  constructors. So `import ragpipe` and every offline test work after `uv sync --locked` with no group.

## R-12 Settings and working defaults

All are read from the process environment with the prefix `RAG_` (`src/ragpipe/config.py`, no `env_file`),
and listed in `.env.example`. The key `ANTHROPIC_API_KEY` is shared.

| Setting | Default | Basis |
|---|---|---|
| `RAG_CORPUS_ROOT` | `data/corpus/osv` | R-01 |
| `RAG_INDEX_DIR` | `.rag/index` | gitignored (NFR-010) |
| `RAG_MAX_FILE_BYTES` | 1,000,000 | far over the largest spike record (20,335 characters of description) |
| `RAG_EMBEDDING_MODEL` | `BAAI/bge-base-en-v1.5` | R-04 |
| `RAG_RERANKER_MODEL` | `Xenova/ms-marco-MiniLM-L-6-v2` | R-06 |
| `RAG_RERANK` | `on` | R-06; `off` keeps search order |
| `RAG_CHUNK_STRATEGY` | `section` | R-05 |
| `RAG_CHUNK_SIZE` / `RAG_CHUNK_OVERLAP` | 800 / 100 | R-05; `size > overlap >= 0` |
| `RAG_SEARCH_K` / `RAG_RERANK_N` | 20 / 5 | R-06; `k >= n >= 1` |
| `RAG_SCORE_FLOOR` | 0.60 | see below |
| `RAG_CONTEXT_MAX_CHARS` | 6,000 | five chunks of 800 characters with titles and tags fit |
| `RAG_MAX_QUESTION_CHARS` | 1,000 | a question, not a document |
| `RAG_MODEL` / `RAG_EFFORT` / `RAG_MAX_TOKENS` | `claude-opus-5-6` / `low` / 16,000 | A-002; as specs 001 and 002 |
| `RAG_TIMEOUT_SECONDS` / `RAG_MAX_RETRIES` | 60 / 2 | as spec 001's client |
| `RAG_ANSWER_COST_CEILING_USD` | 1.00 | NFR-005 |

- **Score floor (FR-021).** The score is the cosine similarity that the vector search gave a hit. The floor
  is checked on the best such score among the hits given to the answer step, which are the 5 kept after
  reranking (data-model.md "Answer"). The spike figures below are of the best hit of the search itself; the
  best of the kept 5 can only be equal or lower, so the retrieval measure records `lowest_best_score` over
  the kept hits and AV-03 is judged on that. In the spike, with the title embedded, the best hit of the 24 corpus questions scored 0.787 to
  0.926, and of eight questions the corpus cannot answer: five on other subjects 0.372 to 0.515, three about
  security products the corpus does not hold 0.650 to 0.732. A floor of 0.60 stops the first five with no
  model call and lets the three through to the model, which must then decline; those are the near-miss case
  that the harder question set measures. 0.60 is a working figure from 32 questions (AV-03).
- **Cost estimate for one answer measure (A-008), not measured.** 32 questions, three conditions. A context
  of five chunks is at most 6,000 characters, taken as 1,500 tokens, plus about 300 for the system prompt and
  the question: 1,800 input tokens for each context condition and 300 for the no-context condition. Output
  taken as 150 tokens per call (spec 002 measured 112 per call). Input: 32 × (1,800 + 1,800 + 300) = 124,800
  tokens = USD 0.50. Output: 96 × 150 = 14,400 tokens = USD 0.29. Total about USD 0.79, under the USD 1.00
  ceiling; the cost stop of FR-028 holds if the estimate is wrong.

## R-13 The retrieval tool for spec 002's registry

- **Decision.** `ragpipe.tool.retrieval_tool(searcher) -> agentloop.tools.registry.Tool`, named
  `search_corpus`, `side_effect="read_only"`, `retryable=False`, no path parameters. Its input model has
  `question: str` and `k: int = 5` (1 to 10) with `extra="forbid"`. The handler is a closure over a
  `searcher` (index, embedder, optional reranker); it returns one JSON line per hit with `id`, `document`,
  `section`, `score` and `text`, and makes no model call. `retrieval_tool(searcher, max_chars=8_000)`: the
  handler drops hits from the end until the lines together are at most `max_chars`, so the result is whole
  JSON lines and the loop's cut at `AGENT_MAX_RESULT_CHARS` (default 8,000,
  `src/agentloop/config.py`) never lands inside a line; ten chunks of 800 characters would otherwise be
  over it. An `InvalidQuestionError` becomes the tool's ordinary failure, which the loop of spec 002 turns
  into an error result.
- **Rationale.** FR-031. `Tool.handler` is `Callable[[BaseModel, ToolContext], str]`, so a closure needs no
  change in `src/agentloop/`; `default_policy(registry)` allows read-only tools; the loop cuts the result to
  `AGENT_MAX_RESULT_CHARS` (`src/agentloop/tools/registry.py`, `notes/agent-permissions.md`).
- **Not built:** adding the tool to the `python -m agentloop` command. That would change spec 002's command;
  the tool is registered by a test (SC-014).

## R-14 Dependencies and the offline path

| Package | Where | New | Size | Used by |
|---|---|---|---|---|
| sqlite-vec | project dependencies | yes | 1 MB | `ragpipe.store`, offline tests included |
| fastembed 0.10.0 | group `exercises` | no | (onnxruntime 73 MB, numpy 30 MB) | the two real models, live commands only |

No RAG or agent framework (FR-032). `uv.lock` changes by the `sqlite-vec` entry. CI needs nothing new: it
runs `uv sync --locked` and `uv run pytest`, and the tests use the fakes.

## Assumptions to verify

Each is recorded in `specs/003-rag-pipeline/verification.md` under its own heading, by the task named, with
a line that starts with `Observed:`. No setup task creates these headings.

| Id | Assumption | Verified by |
|---|---|---|
| AV-01 | The fetch script gets at least 300 records with no token | the task that fetches the corpus |
| AV-02 | Python on the CI runner can load the `vec0` extension | the first CI run of the pull request |
| AV-03 | The score floor of 0.60 lies under `lowest_best_score` of the reranked configuration, for both strategies | the first retrieval measure |
| AV-04 | The model copies chunk ids exactly and declines with the exact reply (SC-011) | the first answer measure |
| AV-05 | Some condition gives an unsupported answer on the memory-tempting or near-miss questions (SC-012) | the first answer measure |
| AV-06 | A first build of one strategy finishes in about ten minutes on this machine | the first build |
| AV-07 | Recall at 5 of the best configuration is at least 0.80 by chunk (SC-010, A-006) | the first retrieval measure |
| AV-08 | One answer measure costs under USD 1.00 (A-008) | the first answer measure |
| AV-09 | `fastembed` fetches each model at a fixed revision (NFR-003). Not verified from its docs; the cache directory names the revision that was fetched | the first retrieval measure, when both models are on disk |
| AV-10 | `vec0` search is exact at this size (A-014). Not stated on the pages read; the store test compares `nearest` with a plain cosine ranking on fake vectors | the first build, which repeats the comparison on 20 chunks of the real index |

**On A-006 and SC-010.** The spike measured recall at 5 **by document** on a slice of 24 questions: 1.000 for
keyword, vector and reranked search, in three index variants. That shows the pipeline is not far from the
threshold; it does not measure SC-010, which is by chunk on a set where half the questions are not named. So
the 0.80 figure stays an assumption, AV-07, confirmed at the first run of the retrieval measure. If it is
not met, the result is recorded as it is and the user decides.
