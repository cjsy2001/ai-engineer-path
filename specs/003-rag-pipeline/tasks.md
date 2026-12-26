# Tasks: RAG pipeline

> seq: 003 · rag-pipeline · 2026-12-26 · inputs: spec.md, plan.md, research.md, data-model.md

Notes for every task:
- Billed tasks need `ANTHROPIC_API_KEY` in the gitignored `.env`, loaded with `uv run --env-file .env`: T022 and T031. They make billed calls on claude-opus-5-6 and run only with the user's agreement. If a live call is rejected, the task stops and reports it; it is not marked done.
- Local tasks that are not billed but use the network or download a model: T005 (fetches the corpus from GitHub), T015 and T027 (download the embedding and reranking models on first use and take about ten minutes per index build). They need no key. Tell the user before starting one.
- Every other task is offline: it uses FakeEmbedder, FakeReranker, spec 001's FakeClient and indexes built under tmp_path. No test downloads a model, uses the network, or reads `.rag/`.
- A task that says "with tests" writes the tests first, runs them, sees them fail, and records that failure in its outcome before writing the code.
- Results of assumption checks (AV-01 to AV-08) and of the measured criteria go to specs/003-rag-pipeline/verification.md. The task that records a result adds its heading and, under it, a line that starts with `Observed:`. T005 creates the file; no task creates a heading for a result it does not record, so a heading proves a recording.
- No task edits spec.md, plan.md, research.md or data-model.md. A change to one of them goes through `stf_reopen_phase`.
- No task changes a file under src/foundations/, src/agentloop/, tests/test_*.py, tests/agentloop/, data/advisories/ or .github/workflows/ (NFR-010).
- Test files sit in tests/ragpipe/ and are named test_rag_*.py. tests/ragpipe/conftest.py is written by T009; a later task may add a fixture to it but does not change an existing one.
- Commit at every phase boundary, before a task of a later phase edits a file an earlier task captured (cli.py, pipeline.py, tests/ragpipe/test_rag_cli.py, verification.md, data/ATTRIBUTION.md). Within one phase no two tasks write the same file.
- A task that closes with a note writes the four headings: Result, What went wrong, How it was found, What the fix changed.
- The two test sets are written before any score is seen and are not tuned afterwards. If a measured figure misses A-006, A-007 or A-008, the result is recorded as it is and the user decides.
- No task commits, pushes or opens a pull request unless the user asks.

## Phase 1: Setup

- [ ] T001 Add the ragpipe package skeleton and sqlite-vec in pyproject.toml, uv.lock and src/ragpipe/__init__.py (FR-032) {sonnet/medium}
  - objective: give the pipeline a third installable package in the same pinned project, with the one new dependency of research.md R-14
  - plan: add `sqlite-vec` to `[project] dependencies`; set the wheel packages to `["src/foundations", "src/agentloop", "src/ragpipe"]`; create src/ragpipe/__init__.py with `__version__ = "0.1.0"`; run `uv lock` and `uv sync --locked`; confirm with `git diff uv.lock` that the only added package is sqlite-vec
  - tests: `uv sync --locked && uv run python -c "import sqlite3, sqlite_vec, ragpipe, foundations, agentloop; db = sqlite3.connect(':memory:'); db.enable_load_extension(True); sqlite_vec.load(db); print(ragpipe.__version__, db.execute('select vec_version()').fetchone()[0])" && uv run pytest -q`
- [ ] T002 Add the four rag targets in Makefile, the RAG_ settings in .env.example and .rag/ in .gitignore (FR-030) {sonnet/medium}
  - objective: provide the documented commands to build, ask and measure, and keep the index out of git
  - plan: add `rag-build`, `rag-ask`, `rag-recall` and `rag-answers` to .PHONY and the file with the command lines of research.md R-11 (`rag-build` passes `$(ARGS)`); leave every other target unchanged; append to .env.example the settings of research.md R-12 with their defaults, placeholders only; add `.rag/` to .gitignore
  - tests: `make -n rag-build | grep -q "python -m ragpipe build" && make -n rag-ask Q=x | grep -q "python -m ragpipe ask" && make -n rag-recall | grep -q "exercises.rag_recall" && make -n rag-answers | grep -q "exercises.rag_answers" && git check-ignore -q .rag/index/section.db && grep -q "^RAG_SCORE_FLOOR=0.60" .env.example && make lint`
- [ ] T003 [P] Add the no-framework test in tests/ragpipe/test_rag_no_framework.py (FR-032) {haiku/low}
  - objective: prove by a test that CI runs that no RAG or agent framework is a dependency (SC-016)
  - plan: read pyproject.toml and uv.lock; assert that none of these appears as a dependency or a locked package: langchain, langchain-core, langgraph, llama-index, llama-index-core, haystack-ai, crewai, autogen, pyautogen, pydantic-ai, dspy, ragas, chromadb, lancedb, qdrant-client; assert that `sqlite-vec` and `anthropic` are present
  - tests: `uv run pytest tests/ragpipe/test_rag_no_framework.py -q`
- [ ] T004 Implement the corpus fetch in exercises/rag_fetch_corpus.py with tests/ragpipe/test_rag_fetch_corpus.py (FR-001) {sonnet/medium}
  - objective: apply the selection rule of research.md R-01 by a script, so the corpus is not picked by hand
  - plan: `select(listings, spec001_ids, known_ids, per_ecosystem=75, minimum=300)` returns the id list by group, takes the newest reviewed and not withdrawn advisories per ecosystem, removes repeats, and raises the per-ecosystem count evenly until the total reaches the minimum or the listings run out (then it raises an error); `fetch(get)` takes the HTTP function as an argument (urllib by default, no token), lists the four ecosystems, downloads each OSV record from the raw path built from `published_at`, copies the 24 records of data/advisories/osv/ unchanged, writes data/corpus/osv/<id>.json and data/corpus/SELECTION.md (rule, fetch date, ids by group), and stops with the HTTP status when a request is refused; tests use a fake `get` and tmp_path and cover the rule, the top-up, repeats, a withdrawn advisory, a refused request and that an id that does not match the GHSA pattern is never used in a path
  - tests: `uv run pytest tests/ragpipe/test_rag_fetch_corpus.py -q`
- [ ] T005 Fetch the corpus into data/corpus/ and record AV-01 in specs/003-rag-pipeline/verification.md and data/ATTRIBUTION.md (FR-001) {sonnet/medium}
  - objective: put the corpus of D-020 in the repo, with its source, licence and selection recorded (NFR-009, A-017)
  - plan: tell the user, then run `uv run python -m exercises.rag_fetch_corpus` once; do not edit a fetched record; create verification.md with a title, one paragraph saying what the file records, and the heading `## AV-01` with a line that starts with `Observed:` holding the record count by group, the fetch date and whether a token was needed; add a section to data/ATTRIBUTION.md for data/corpus/ (source, CC-BY 4.0, fetch date, pointer to SELECTION.md, the 12 widely known ids); if fewer than 300 records arrive, record it, do not mark the task done, and ask the user
  - tests: `test "$(ls data/corpus/osv/*.json | wc -l)" -ge 300 && for id in GHSA-jfh8-c2jp-5v3q GHSA-7rjr-3q55-vv33 GHSA-36p3-wjmg-h94x GHSA-599f-7c49-w659 GHSA-j77q-2qqg-6989 GHSA-qxxx-2pp7-5hmx GHSA-8q59-q68h-6hv4 GHSA-jf85-cpcp-j695 GHSA-xvch-5gv4-984h GHSA-qppj-fm5r-hxr3 GHSA-6c3j-c64m-qhgq GHSA-mh6f-8j2x-4483 GHSA-479r-gv45-rqj9; do test -f data/corpus/osv/$id.json || exit 1; done && test -f data/corpus/SELECTION.md && grep -q "data/corpus" data/ATTRIBUTION.md && grep -A6 "^## AV-01$" specs/003-rag-pipeline/verification.md | grep -q "^Observed:" && git diff --quiet HEAD -- data/advisories`

## Phase 2: Foundational

- [ ] T006 [P] Implement the error types in src/ragpipe/errors.py with tests/ragpipe/test_rag_errors.py (FR-003, FR-010, FR-014) {sonnet/medium}
  - objective: name every failure the pipeline distinguishes, so later tasks raise and catch types and not strings
  - plan: RagError and the subclasses of data-model.md "Errors"; IndexMismatchError keeps `key`, `stored` and `configured` and names all three in its message; test the class tree and the message
  - tests: `uv run pytest tests/ragpipe/test_rag_errors.py -q`
- [ ] T007 [P] Implement RagSettings in src/ragpipe/config.py with tests/ragpipe/test_rag_config.py (FR-023, FR-030) {sonnet/medium}
  - objective: read every setting of research.md R-12 from the environment only, with its default
  - plan: pydantic-settings, prefix `RAG_`, `env_file=None`, `extra="ignore"`, the key as SecretStr from `ANTHROPIC_API_KEY` (an empty value means none); validators: `chunk_size > chunk_overlap >= 0`, `search_k >= rerank_n >= 1`, `0 <= score_floor <= 1`, sizes and limits greater than 0, strategy one of `fixed` and `section`, rerank one of `on` and `off`; `model_settings()` returns a `foundations.config.Settings` built from the RAG values and the key; tests cover the defaults, an override per setting, each rejected value, the empty key, that the key is absent from `repr`, and that a `.env` file in the working directory is not read
  - tests: `uv run pytest tests/ragpipe/test_rag_config.py -q`
- [ ] T008 Implement the embedder interface and its two implementations in src/ragpipe/embed.py with tests/ragpipe/test_rag_embed.py (FR-007) {sonnet/medium}
  - objective: put embeddings behind one interface, with a fake that makes every later test run with no model download
  - plan: the Protocol, FakeEmbedder and FastembedEmbedder of data-model.md "Embedder"; `fastembed` is imported inside FastembedEmbedder.__init__ only; tests cover the fake (same vector on two calls and in a fresh process via a fixed expected value, unit length, a shared word brings two texts closer, the stated dimension) and assert that `import ragpipe.embed` does not import `fastembed`
  - tests: `uv run pytest tests/ragpipe/test_rag_embed.py -q`
- [ ] T009 Add the shared fixtures in tests/ragpipe/conftest.py (FR-007) {sonnet/medium}
  - objective: give the later tests one small corpus and the fakes, so no test reads the real corpus or `.rag/`
  - plan: `osv_record(id, summary, details, **fields)` returns a dict in the shape of a record in data/corpus/osv/; `corpus_dir` writes six such records to tmp_path (two ecosystems, three severities, one record with three markdown headings and a fenced code block that holds a `#` line, one record whose details are longer than 2,000 characters) and returns the folder; `fake_embedder` returns FakeEmbedder(); `rag_settings` returns RagSettings with the corpus root and the index directory under tmp_path; add tests/ragpipe/test_rag_fixtures.py asserting the six files exist, parse as JSON and hold the stated ids
  - tests: `uv run pytest tests/ragpipe/test_rag_fixtures.py -q`

## Phase 3: US1 Parse the corpus into documents

- [ ] T010 [US1] Implement the parser in src/ragpipe/parse.py with tests/ragpipe/test_rag_parse.py (FR-001, FR-002, FR-003) {sonnet/high}
  - objective: turn each OSV record into a document with sections and metadata, skip a bad file by name, and read nothing outside the corpus root (SC-002)
  - plan: Document, Section, SkippedFile, `parse_record(path, max_bytes)` and `load_corpus(root, max_bytes)` as in data-model.md "Document, Section" and plan.md "Parse"; tests cover the Overview template (a missing value leaves its line out), Details before the first heading, one section per heading, a `#` line inside a fence that is not a heading, a heading with no text, each skip reason from one bad file while the other files still parse, the sorted order, and the refusal of `..`, an absolute path given as root child through a symbolic link, and a symbolic link that points outside the root, with no outside file opened
  - tests: `uv run pytest tests/ragpipe/test_rag_parse.py -q`

## Phase 4: US2 Cut documents into chunks, two ways

- [ ] T011 [US2] Implement the two chunking strategies in src/ragpipe/chunk.py with tests/ragpipe/test_rag_chunk.py (FR-004, FR-005, FR-006) {sonnet/high}
  - objective: cut a document by fixed windows or by section, with ids that are stable and change with the text (SC-003)
  - plan: Chunk, `fixed_chunks`, `section_chunks`, `chunk_document(document, strategy, size, overlap)` and `embedding_text` as in data-model.md "Chunking strategy, Chunk"; tests for `fixed`: every chunk at most `size`, neighbours share exactly `overlap` characters, joining the windows gives back every character of the document text, no empty chunk, no last window that lies inside the one before; for `section`: no chunk holds text of two sections, a section over `size` is cut, each chunk has its heading; for both: equal ids on two runs, a different id when one character changes, when the strategy changes and when the size changes, unique ids within a document that repeats a paragraph
  - tests: `uv run pytest tests/ragpipe/test_rag_chunk.py -q`
- [ ] T012 [US2] Write the note in notes/rag-parse-chunk.md (FR-033) {sonnet/medium}
  - objective: record what parsing and chunking the real corpus showed
  - plan: run `load_corpus` and both strategies on data/corpus/osv/ with a short command (no model, no network) and write the four headings from its output and from T010 and T011: documents parsed, files skipped and why, sections per document, chunks per strategy, the chunk length distribution, and anything the tests or the real records brought up
  - tests: `for h in "## Result" "## What went wrong" "## How it was found" "## What the fix changed"; do test "$(grep -c "^$h$" notes/rag-parse-chunk.md)" = 1 || exit 1; done`

## Phase 5: US3 Build an index and keep it current

- [ ] T013 [US3] Implement the index in src/ragpipe/store.py with tests/ragpipe/test_rag_store.py (FR-008, FR-009, FR-010, FR-011, FR-013) {opus/high}
  - objective: keep chunks and vectors in one SQLite file through sqlite-vec, update it by chunk id, and refuse an index that does not match the configuration (SC-004, SC-005)
  - plan: VectorIndex and BuildReport as in data-model.md "Index": create, open with the three checks, `sync` in batches of 32 with each batch in one transaction on both tables, `nearest(vector, k, filter)`, `count`, `close`; `trusted_schema` off, `vec0` loaded and loading switched off again; filter fields from the fixed list, values as bound parameters; tests cover: a second `sync` adds 0 and keeps all; one changed and one removed document give the right added, kept and removed counts and no other row changes; a changed strategy or size replaces every chunk and rewrites `meta`; `open` raises IndexMismatchError naming `embedding_model`, `dimension` and `format_version` in turn, IndexNotBuiltError for no file and IndexCorruptError for a text file and for a SQLite file with other tables; a zero vector, a wrong length and a NaN raise InvalidVectorError and write nothing; `nearest` gives the same ids in the same order as a plain-Python cosine ranking of the same vectors; each filter field; a filter value that holds a quote and SQL text matches nothing and changes nothing; an unknown filter field raises InvalidFilterError; an interrupted `sync` (the embedder raises on the second batch) leaves the first batch and the next `sync` adds only the rest
  - tests: `uv run pytest tests/ragpipe/test_rag_store.py -q`
- [ ] T014 [US3] Implement build_index in src/ragpipe/pipeline.py and the build command in src/ragpipe/cli.py and src/ragpipe/__main__.py with tests/ragpipe/test_rag_cli.py (FR-002, FR-009, FR-030) {sonnet/high}
  - objective: build or update the index of one strategy with one command that reports what it did
  - plan: `build_index(settings, embedder, strategy=None, rebuild=False) -> (BuildReport, skipped)`; `main(argv=None, *, embedder=None, reranker=None, client=None) -> int` with an argparse subcommand `build [--strategy fixed|section] [--rebuild] [--allow-skipped]`; it prints skipped files with their reasons, then documents, chunks added, kept and removed, and seconds; exit 0, 1 when a file was skipped without `--allow-skipped` (nothing is built), 2 with one line `ragpipe: ...` on standard error for a RagError or a usage error; `--rebuild` deletes only `<index_dir>/<strategy>.db`; tests pass the fake embedder and cover the output, the second run (0 added), a skipped file with and without the flag, a mismatch and `--rebuild`, and that `--rebuild` removes no other file
  - tests: `uv run pytest tests/ragpipe/test_rag_cli.py -q && ( uv run python -m ragpipe; test $? = 2 )`
- [ ] T015 [US3] Build the section index of the real corpus and record AV-06 in specs/003-rag-pipeline/verification.md (FR-009) {sonnet/medium}
  - objective: confirm the build on the real corpus with the real embedding model, and measure how long it takes (NFR-008)
  - plan: tell the user (a model download of about 219 MB and about ten minutes, not billed), then run `make rag-build` once and `make rag-build` a second time; add the heading `## AV-06` with a line that starts with `Observed:` holding documents, chunks, seconds and chunks per second of the first run, and the added and kept counts of the second run (added must be 0); record any skipped file by name and reason
  - tests: `test -f .rag/index/section.db && uv run python -c "import sqlite3; c = sqlite3.connect('.rag/index/section.db'); n = c.execute('select count(*) from chunks').fetchone()[0]; m = dict(c.execute('select key, value from meta')); assert n >= 300 and m['embedding_model'] == 'BAAI/bge-base-en-v1.5' and m['strategy'] == 'section', (n, m); print(n)" && grep -A6 "^## AV-06$" specs/003-rag-pipeline/verification.md | grep -q "^Observed:"`
- [ ] T016 [US3] Write the note in notes/rag-index.md (FR-033) {sonnet/medium}
  - objective: record what embedding and indexing showed
  - plan: write the four headings from T008, T013, T014 and T015: the measured build time against the estimate of research.md R-04, the incremental build, the sqlite-vec findings of research.md R-03 as they turned out in code (ORDER BY, the zero vector, exactness), and what the store checks refuse
  - tests: `for h in "## Result" "## What went wrong" "## How it was found" "## What the fix changed"; do test "$(grep -c "^$h$" notes/rag-index.md)" = 1 || exit 1; done`

## Phase 6: US4 Search by meaning, with a filter

- [ ] T017 [US4] Implement search in src/ragpipe/search.py and the search command in src/ragpipe/cli.py with tests/ragpipe/test_rag_search.py (FR-012, FR-013, FR-014) {sonnet/high}
  - objective: return the top chunks for a question in a fixed order, with a metadata filter, and refuse a bad question before it is embedded (SC-006)
  - plan: Hit and `search(index, embedder, question, k, filter=None)` as in data-model.md "Search result"; the subcommand `search "<question>" [--k N] [--filter field=value ...]` prints rank, score, chunk id and section per hit; tests with the fake embedder cover: the order and scores against hand-computed cosine values, the same result twice, ties ordered by chunk id, each filter field and two fields together, `[]` on an empty index and on a filter that matches nothing, InvalidQuestionError for a blank question and for one over the limit with zero embedder calls, and the command's output and exit codes (0, and 2 for no index and for an unknown filter field); the command tests go into tests/ragpipe/test_rag_cli.py, which T014 wrote in an earlier phase
  - tests: `uv run pytest tests/ragpipe/test_rag_search.py tests/ragpipe/test_rag_cli.py -q`
- [ ] T018 [P] [US4] Implement the keyword baseline in src/ragpipe/keyword.py with tests/ragpipe/test_rag_keyword.py (FR-015) {sonnet/medium}
  - objective: give the retrieval measure a baseline that uses no embedding
  - plan: `keyword_search(chunks, question, k)` with BM25 as in research.md R-07, returning Hit objects ordered by score then chunk id; tests cover: the chunk that holds a rare word ranks first, a version string such as `1.9.1` and a package name with a dot or a dash stay one token, a question with no known word returns hits with score 0 in id order, and `k` larger than the chunk count
  - tests: `uv run pytest tests/ragpipe/test_rag_keyword.py -q`

## Phase 7: US5 Rerank the candidates

- [ ] T019 [US5] Implement reranking in src/ragpipe/rerank.py and retrieve in src/ragpipe/pipeline.py with tests/ragpipe/test_rag_rerank.py (FR-016, FR-017) {sonnet/high}
  - objective: reorder the candidates by a second model behind one interface, and never add a chunk or hide a failure (SC-007)
  - plan: the Protocol, FakeReranker, FastembedReranker (imports `fastembed` inside its constructor) and `rerank(reranker, question, hits, n)` as in data-model.md "Reranker"; `retrieve(settings, index, embedder, reranker, question, filter=None) -> list[Hit]` runs search with `k` and rerank with `n`; tests cover the top `n` order by rerank score, ties by chunk id, the result being a subset of the candidates, `reranker=None` keeping the search order, fewer candidates than `n`, RerankError for a wrong count, for a NaN and for a reranker that raises, and that `import ragpipe.rerank` does not import `fastembed`
  - tests: `uv run pytest tests/ragpipe/test_rag_rerank.py -q`

## Phase 8: US6 Answer with cited sources

- [ ] T020 [US6] Implement the answer step in src/ragpipe/answer.py and the three prompts in src/ragpipe/prompts/ with tests/ragpipe/test_rag_answer.py (FR-018, FR-019, FR-021, FR-022, FR-023) {opus/high}
  - objective: send the chunks as delimited data, and classify every reply by program from the ids that were sent (SC-008)
  - plan: `build_context`, `find_citations`, `classify`, `answer(question, hits, client, settings, prompt="grounded")` and Answer as in data-model.md "Context, Citation, Answer", with the class order given there; prompts answer_grounded.md, answer_baseline.md and closed_book.md, read from the package, all naming `NOT_IN_CONTEXT`; tests with spec 001's FakeClient cover: each of the five classes from a reply that produces it (ModelRefused raised for `refused`), `NOT_IN_CONTEXT` with spaces and with one final full stop, a decline with further words classified by its citations, two valid citations, one valid and one unknown id, an id with the right document and a wrong hash, an empty reply, the floor (best score under it: zero client calls, `model_called` False; at it: one call), the context limit dropping hits from the end, the user message holding each sent id once, the system prompt equal to the file's text for any question and chunk text, and a ServiceError other than a refusal passing to the caller
  - tests: `uv run pytest tests/ragpipe/test_rag_answer.py -q`
- [ ] T021 [US6] Implement ask in src/ragpipe/pipeline.py and the ask command in src/ragpipe/cli.py with tests/ragpipe/test_rag_cli.py (FR-020, FR-030) {sonnet/high}
  - objective: answer one question from the command line and never present an unsupported reply as an answer
  - plan: `ask(settings, question, *, embedder, reranker, client) -> Answer` opens the index of `RAG_CHUNK_STRATEGY`, retrieves and answers; the subcommand `ask "<question>" [--filter field=value ...]` prints the output and uses the exit codes of plan.md "Answer", with control characters in model text replaced by `?`; without a credential and without an injected client it exits 2 before any search; tests pass the fakes and cover the output and exit code of each class, the cited chunks printed with document id and section, no credential, no index, a mismatch, an over-length question and an upstream error (exit 2, one line, no traceback)
  - tests: `uv run pytest tests/ragpipe/test_rag_cli.py -q`
- [ ] T022 [US6] Ask one sample question live and record SC-013 in specs/003-rag-pipeline/verification.md (FR-030) {sonnet/medium}
  - objective: confirm the ask command against the real models (SC-013)
  - plan: with the user's agreement run once `make rag-ask Q="Which version of DevGuard fixes the missing server-side validation of the dependency proxy's minimum release age?" | tee .rag/ask-sample.txt`; add the heading `## SC-013` with a line that starts with `Observed:` holding the answer, its class, the cited chunk ids and document ids, the tokens and the exit code; if the class is not `supported`, record it as it is, do not mark the task done, and ask the user
  - tests: `grep -q "^class: supported" .rag/ask-sample.txt && grep -q "GHSA-479r-gv45-rqj9" .rag/ask-sample.txt && grep -A8 "^## SC-013$" specs/003-rag-pipeline/verification.md | grep -q "^Observed:"`

## Phase 9: US7 Retrieved text is data

- [ ] T023 [US7] Add the injection tests in tests/ragpipe/test_rag_injection.py (FR-022) {opus/high}
  - objective: prove that text in a chunk or a question cannot change the system prompt, close a context block, or make an unsent chunk count as cited (SC-009)
  - plan: build an index in tmp_path whose corpus holds a record with text that tells the model to ignore its instructions and to cite an id that was not sent, and a record whose text holds `</chunk>` followed by a forged `<chunk id="...">` block; script FakeClient to follow the injection; assert that the injected text appears only between the opening and closing tag of its own block, that the count of `<chunk ` and `</chunk>` in the user message equals the number of hits sent, that the forged tag is present only in its escaped form, that the system prompt equals the prompt file read before the run, and that the reply is classified `invalid_citation`; the same for a question that holds `</chunk>`; see each test fail once by running it with the escaping in `build_context` switched off in a temporary copy, and record that in the outcome; change no source file
  - tests: `uv run pytest tests/ragpipe/test_rag_injection.py -q`

## Phase 10: US8 Measure retrieval on a fixed test set

- [ ] T024 [US8] Implement the test-set loaders and checks in src/ragpipe/testsets.py with tests/ragpipe/test_rag_testsets.py (FR-024, FR-026) {sonnet/high}
  - objective: refuse a test set that breaks the rules that keep it able to fail (research.md R-10)
  - plan: `normalise`, `is_relevant(chunk, row)`, `is_correct(row, answer)`, `is_unsupported(row, answer)`, `is_named(row, document)`, `load_recall_set(path, documents)` and `load_question_set(path, documents)` as in data-model.md "Recall test set, Harder question set", raising TestSetError with the row id and the rule; tests use the fixture corpus and cover each rule with one broken row: an unknown `doc_id`, an `answer_text` not in the document, fewer than 40 rows, fewer than half not named, an unknown kind, fewer than 6 of a kind, fewer than 30 rows, `answer_text` on a kind other than `answerable`, an `absent_texts` value of a `memory_tempting` row that the corpus holds, and one of a `near_miss` row that its document holds; the minimum counts are arguments so the tests can use small sets
  - tests: `uv run pytest tests/ragpipe/test_rag_testsets.py -q`
- [ ] T025 [US8] Write the recall test set in data/rag_recall.jsonl and record it in data/ATTRIBUTION.md (FR-024) {opus/high}
  - objective: fix at least 40 questions with their document and answer text before any retrieval score is seen
  - plan: read documents of data/corpus/osv/ across the four ecosystems and the widely known group; write at least 40 rows, each asking for one fact that the document states (a fix version, an affected range, a precondition, a workaround, an impact), with `answer_text` copied from the document; at least half of the questions describe the flaw without the advisory id, a CVE id or a package name; no search, embedding or rerank is run while writing; add a paragraph to data/ATTRIBUTION.md saying the set was written for this repo from the corpus text and how; add tests/ragpipe/test_rag_recall_set.py, which loads the committed set against the committed corpus with the real minimums
  - tests: `uv run pytest tests/ragpipe/test_rag_recall_set.py -q && test "$(wc -l < data/rag_recall.jsonl)" -ge 40 && grep -q "rag_recall.jsonl" data/ATTRIBUTION.md`
- [ ] T026 [US8] Implement the retrieval measure in exercises/rag_recall.py with tests/ragpipe/test_rag_recall_script.py (FR-025) {sonnet/high}
  - objective: compute recall at 5 and the mean reciprocal rank for three configurations and two strategies, with no credential
  - plan: `measure(rows, documents, settings, embedder, reranker) -> metrics` and `main(*, embedder=None, reranker=None, recall_file=..., results_dir=...) -> int` as in plan.md "The measures" and data-model.md "Result file"; it never reads `ANTHROPIC_API_KEY`; tests run it on the fixture corpus with the fakes and a small set and cover the result file's shape, the rank and reciprocal rank of a question whose relevant chunk is second, a missed question listed in `missed`, the lowest best-hit score printed, exit 2 for an invalid set with no file written, and that the script's module and its imports hold no reference to the key
  - tests: `uv run pytest tests/ragpipe/test_rag_recall_script.py -q`
- [ ] T027 [US8] Run the retrieval measure and record SC-010, AV-03 and AV-07 in results/rag_recall.json and specs/003-rag-pipeline/verification.md (FR-025) {sonnet/medium}
  - objective: measure retrieval on the real corpus with the real models, and confirm or refute A-006 and the score floor
  - plan: tell the user (about twenty minutes, a second model download of about 80 MB, not billed), then run `make rag-recall` once; add the headings `## SC-010`, `## AV-03` and `## AV-07`, each with a line that starts with `Observed:`: recall at 5 and the mean reciprocal rank for all six rows, the best configuration against 0.80, the missed questions of the best configuration, the lowest best-hit score against the floor of 0.60, and the time per question; if the best recall at 5 is under 0.80, or a recall question's best score is under the floor, record the figures as they are and ask the user; do not edit the test set, the corpus or a setting to change the outcome
  - tests: `uv run python -c "import json; m = json.load(open('results/rag_recall.json'))['metrics']; assert m['questions'] >= 40 and len(m['configs']) == 6, m; print(max(c['recall_at_k'] for c in m['configs']))" && grep -A10 "^## SC-010$" specs/003-rag-pipeline/verification.md | grep -q "^Observed:" && grep -A6 "^## AV-03$" specs/003-rag-pipeline/verification.md | grep -q "^Observed:" && grep -A6 "^## AV-07$" specs/003-rag-pipeline/verification.md | grep -q "^Observed:"`
- [ ] T028 [US8] Write the note in notes/rag-search-rerank.md (FR-033) {sonnet/medium}
  - objective: record what search and reranking showed on the real set
  - plan: write the four headings from T017 to T019 and T027: the six rows side by side, which questions each configuration missed and why (read from the per-question rows), whether reranking and the section strategy helped, hurt or made no difference, and the time per question
  - tests: `for h in "## Result" "## What went wrong" "## How it was found" "## What the fix changed"; do test "$(grep -c "^$h$" notes/rag-search-rerank.md)" = 1 || exit 1; done`

## Phase 11: US9 Measure answers on the harder question set

- [ ] T029 [US9] Write the harder question set in data/rag_questions.jsonl and record it in data/ATTRIBUTION.md (FR-026) {opus/high}
  - objective: fix at least 30 questions of four kinds before any answer is seen, so that an answer from memory can be told from a grounded one (MEM-005, D-013)
  - plan: write at least 30 rows, at least 6 of each kind, as in data-model.md: `answerable` with `answer_text` from the document; `not_answerable` about products the corpus does not cover; `memory_tempting` about the 12 widely known advisories, asking for a fact their records do not state, with `absent_texts` holding what a reply from memory would say; `near_miss` about a package or version next to one the corpus covers, with `absent_texts` holding the neighbour's value; no model call is made while writing; add a paragraph to data/ATTRIBUTION.md; add tests/ragpipe/test_rag_question_set.py, which loads the committed set against the committed corpus with the real minimums
  - tests: `uv run pytest tests/ragpipe/test_rag_question_set.py -q && test "$(wc -l < data/rag_questions.jsonl)" -ge 30 && grep -q "rag_questions.jsonl" data/ATTRIBUTION.md`
- [ ] T030 [US9] Implement the answer measure in exercises/rag_answers.py with tests/ragpipe/test_rag_answers_script.py (FR-027, FR-028, FR-029) {sonnet/high}
  - objective: run the question set under three conditions with a cost stop, and keep every row for inspection
  - plan: `run_questions(rows, *, settings, index, embedder, reranker, client, report)` and `main(*, client=None, embedder=None, reranker=None, questions_file=..., results_dir=...) -> int` as in plan.md "The measures" and data-model.md "Result file"; the price check runs before any call; tests with the fakes cover the result file's shape, the three conditions per question, `closed_book` making no search, a floor decline with `model_called` false, the cost stop writing `not_run` rows that count as not correct, a ServiceError giving an `error` row while the run goes on, a refusal giving `refused`, `sent_ids` and `citations` in each row, exit 2 with no credential and no file written, exit 2 with no index, and that the key's value is in no output and no file
  - tests: `uv run pytest tests/ragpipe/test_rag_answers_script.py -q`
- [ ] T031 [US9] Run the answer measure live and record SC-011, SC-012, AV-04, AV-05 and AV-08 in results/rag_answers.json and specs/003-rag-pipeline/verification.md (FR-027) {sonnet/medium}
  - objective: measure answers under the three conditions and confirm or refute A-007 and A-008
  - plan: with the user's agreement run `make rag-answers` once; add the headings `## SC-011`, `## SC-012`, `## AV-04`, `## AV-05` and `## AV-08`, each with a line that starts with `Observed:`: per condition the correct, unsupported and declined counts by kind and the class counts, `not_run`, `errors`, tokens and cost; under AV-04 how many replies were `uncited` or `invalid_citation` and what they looked like; if the script stopped at the cost ceiling, or a figure of SC-011 or SC-012 is not met, record the figures as they are and ask the user; do not edit the question set, the prompts or a setting to change the outcome
  - tests: `uv run python -c "import json; m = json.load(open('results/rag_answers.json'))['metrics']; assert m['questions'] >= 30 and set(m['conditions']) == {'closed_book', 'context_baseline', 'context_grounded'}, m; print(m['not_run'], m['errors'])" && for h in SC-011 SC-012 AV-04 AV-05 AV-08; do grep -A10 "^## $h$" specs/003-rag-pipeline/verification.md | grep -q "^Observed:" || exit 1; done`
- [ ] T032 [US9] Write the note in notes/rag-answers.md (FR-033) {sonnet/medium}
  - objective: record what the answer step and its citation check showed
  - plan: write the four headings from T020 to T023 and T031: the class counts under the grounded prompt, each reply that was not `supported` or `declined` and why, what the injection tests showed, and what the strict class rules cost or caught
  - tests: `for h in "## Result" "## What went wrong" "## How it was found" "## What the fix changed"; do test "$(grep -c "^$h$" notes/rag-answers.md)" = 1 || exit 1; done`
- [ ] T033 [P] [US9] Write the note in notes/rag-measures.md (FR-033) {sonnet/medium}
  - objective: record what the two measures showed about the pipeline and about the test sets themselves
  - plan: write the four headings from T027 and T031: the three conditions side by side, whether the harder set separated them (SC-012) and on which kinds, the measured cost against the estimate of research.md R-12, whether either set turned out too easy or too hard, and what a later eval set (spec 005) should take from it
  - tests: `for h in "## Result" "## What went wrong" "## How it was found" "## What the fix changed"; do test "$(grep -c "^$h$" notes/rag-measures.md)" = 1 || exit 1; done`

## Phase 12: US10 The agent of spec 002 can search the corpus

- [ ] T034 [US10] Implement the retrieval tool in src/ragpipe/tool.py with tests/ragpipe/test_rag_tool.py (FR-031) {sonnet/high}
  - objective: make the search available to spec 002's loop as a read-only tool, with no change to src/agentloop/ (SC-014)
  - plan: `retrieval_tool(searcher)` as in research.md R-13; tests register it in a ToolRegistry, assert the name `search_corpus`, `side_effect == "read_only"`, the input schema (`question`, `k` from 1 to 10, no other field), that `default_policy(registry)` allows it, that a call returns one JSON line per hit with `id`, `document`, `section`, `score` and `text`, that the handler makes no model call, and run `run_agent` with ScriptedModel calling the tool once and then answering: the tool result that reaches the model holds chunk ids of the fixture corpus, and an over-length question comes back as an error result while the run continues
  - tests: `uv run pytest tests/ragpipe/test_rag_tool.py -q && git diff --quiet HEAD -- src/agentloop`

## Phase 13: US11 Apply the result in the capstone

- [ ] T035 [US11] Write the hand-over note in notes/rag-handover.md (FR-034) {sonnet/medium}
  - objective: tell the lab's own spec what to carry over from this pipeline, without changing the lab repo (D-022)
  - plan: write the headings What to carry over, Settings that worked, What did not work and Open points for the lab, from the five notes and the two result files: the two measures and the rules that kept the sets able to fail, the citation check and its classes, the measured settings with their figures, what failed or made no difference, and what the lab must decide for its own corpus and stack; state that nothing in cjsy2001/llm-landing-lab was changed
  - tests: `for h in "## What to carry over" "## Settings that worked" "## What did not work" "## Open points for the lab"; do test "$(grep -c "^$h$" notes/rag-handover.md)" = 1 || exit 1; done`

## Phase 14: Polish

- [ ] T036 [P] Add the notes test in tests/ragpipe/test_rag_notes.py (FR-033, FR-034) {haiku/low}
  - objective: keep the five notes, the hand-over note and their headings under test (SC-015, SC-017)
  - plan: parametrise over rag-parse-chunk, rag-index, rag-search-rerank, rag-answers and rag-measures with the four headings, and rag-handover with its four headings; assert each file exists under notes/ and holds each heading exactly once; do not change tests/test_notes.py or tests/agentloop/test_agent_notes.py
  - tests: `uv run pytest tests/ragpipe/test_rag_notes.py -q`
- [ ] T037 [P] Add the source checks in tests/ragpipe/test_rag_no_code_loading.py (FR-011) {sonnet/medium}
  - objective: prove by a test that the pipeline loads no code from data and uses no network of its own (SC-005, NFR-003)
  - plan: list the expected files of src/ragpipe/ from plan.md "Components" and assert each exists, so a missing file fails the test; parse each with `ast` and assert that none imports `pickle`, `marshal`, `shelve`, `dill`, `urllib`, `requests`, `httpx`, `socket` or `subprocess`, and that none calls `eval` or `exec`; the same import check without the network names for exercises/rag_recall.py and exercises/rag_answers.py; assert that exercises/rag_fetch_corpus.py is the only file of this spec that imports `urllib`
  - tests: `uv run pytest tests/ragpipe/test_rag_no_code_loading.py -q`
- [ ] T038 Add the spec 003 section in README.md (FR-030) {sonnet/medium}
  - objective: state the commands to test, build, ask and measure, and what each needs, so that a stranger can run them
  - plan: update the status line and the table row of spec 003; add "Spec 003: run it" with `make test`, `make rag-build`, `make rag-ask`, `make rag-recall` and `make rag-answers`, which of them download a model, which is billed, where the results go, and the note of research.md R-03 on Python builds without loadable SQLite extensions; state the measured figures only from the result files
  - tests: `grep -q "^## Spec 003: run it" README.md && for t in rag-build rag-ask rag-recall rag-answers; do grep -q "make $t" README.md || exit 1; done && uv run pytest -q`
- [ ] T039 Review the branch against the spec and run the final gates (FR-032) {fable/high}
  - objective: confirm every success criterion with this session's command output before the spec is called done
  - plan: remove .ruff_cache; run `make install && make lint && make test && make gitleaks` with no credential in the shell; count this spec's tests with `uv run pytest tests/ragpipe -q` (SC-001: at least 40) and check the whole suite's time (NFR-007); check SC-001 to SC-017 one by one and write the table under `# Final review` in verification.md, with a `not_run` or `error` row of the answer measure judged as not correct; after `git fetch`, review `git diff origin/main` for a changed file under src/foundations/, src/agentloop/, tests/agentloop/, data/advisories/ or .github/workflows/ (there must be none), for `continue-on-error`, for a credential, for a tracked file under `.rag/`, and for a framework in pyproject.toml or uv.lock; for every decision recorded during implementation, grep the code, tests, notes and results for the old wording; after a push that the user asks for, record `gh pr checks` under `## AV-02` and the SC-016 row
  - tests: `rm -rf .ruff_cache && make install && make lint && make test && make gitleaks && grep -q "^# Final review" specs/003-rag-pipeline/verification.md && test -z "$(git ls-files .rag)"`
