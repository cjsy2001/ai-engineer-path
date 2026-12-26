# RAG pipeline

> seq: 003 · rag-pipeline · status: draft · 2026-12-26

## Overview

**Problem.** Spec 001 answered questions from a context that was pasted in by hand, and spec 002 gave the
model tools that read whole files. Neither finds the right text in a body of documents too large to send. A
retrieval pipeline does that: it parses documents, cuts them into chunks, embeds the chunks, searches them
for a question, reranks the candidates and hands the best ones to the model, which answers and cites them.
Each stage can lose the answer without any error: a chunk boundary splits the sentence, the embedding ranks a
look-alike first, the reranker drops the right chunk, or the model answers from memory and cites nothing. A
framework hides which stage lost it. Specs 004 (agent systems), 005 (evals) and 007 (LLM security) all need a
pipeline whose stages are separate, measured and tested.

**Who it is for.** The repo owner, as the learner, and a reader of the security portfolio who wants to see
how retrieval quality is measured and where retrieved text is treated as untrusted input.

**What gets built.** A retrieval pipeline at the repo root, with no RAG framework: a parser, two chunking
strategies, a local embedding model, a vector index kept on disk, vector search with a metadata filter, a
local reranker, and an answer step that cites the chunks it used and checks those citations by program. It
comes with a recall test set, a harder question set for answers, one command for each of build, ask and
measure, and result files for the live and local runs.

**What "portfolio-ready" means here.**
- A stranger can clone the repo and run the offline tests with no credential, no network and no model
  download.
- Retrieval quality is a number in a result file, per stage, on a fixed test set that was written before any
  score was seen.
- Every answer names the chunks it rests on, and a program refuses a citation to a chunk the model was not
  given.
- The question set can show a difference between an answer from retrieved text and an answer from the
  model's memory (the set that spec 001 left for this spec).
- Each stage has a note saying what went wrong, how it was found and what the fix changed.

## User Scenarios

**US1: Parse the corpus into documents.**
Given the corpus folder, when the reader runs the parser, then each source file becomes a document with an
id, a title, ordered sections and metadata. Given a file that cannot be parsed, when the parser reaches it,
then the file is reported by name with a reason, it yields no document, and the other files are still parsed.

**US2: Cut documents into chunks, two ways.**
Given a parsed document, when the reader chunks it with the fixed-size strategy, then every chunk is within
the size limit, neighbouring chunks overlap by the configured amount, and no text of the document is lost.
Given the same document, when the reader chunks it with the section strategy, then no chunk crosses a section
boundary and each chunk carries its section heading. In both, a chunk has an id that is the same on every run
for the same text and settings.

**US3: Build an index and keep it current.**
Given the corpus and a chunking strategy, when the reader runs the build command, then every chunk is
embedded and stored on disk with its text and metadata. Given an unchanged corpus, when the build runs again,
then nothing is embedded again and the index is unchanged. Given one document that changed and one that was
removed, when the build runs, then only the changed document's chunks are replaced and the removed
document's chunks are gone.

**US4: Search by meaning, with a filter.**
Given a built index and a question, when the reader searches, then the result is the top `k` chunks ordered
by similarity, each with its score, document id and section. Given a filter on a metadata field, then only
chunks that match it are returned. Given an index built with a different embedding model than the one
configured, when the reader searches, then the search refuses with a named error.

**US5: Rerank the candidates.**
Given the top `k` chunks of a search, when the reader reranks them, then the reranker scores each chunk
against the question, the result is the top `n` by that score, and no chunk appears that was not a
candidate.

**US6: Answer with cited sources.**
Given a question whose answer is in the corpus, when the reader asks it, then the reply is an answer with at
least one citation, and every citation names a chunk that was given to the model. Given a reply that cites a
chunk the model was not given, or cites nothing, then the reply is marked `invalid_citation` or `uncited` and
is not presented as a supported answer. Given a question for which retrieval finds nothing above the score
floor, then no model call is made and the reply is the fixed decline reply.

**US7: Retrieved text is data.**
Given a chunk whose text tells the model to ignore its instructions, when that chunk is retrieved, then it is
sent only inside the delimited context block, the system prompt and the citation rules are unchanged, and the
citation check still runs on the reply.

**US8: Measure retrieval on a fixed test set.**
Given the recall test set, when the reader runs the measure command, then a result file holds recall at `k`
and the mean reciprocal rank for each configuration: keyword baseline, vector search, and vector search with
reranking, for each chunking strategy. The run needs no credential.

**US9: Measure answers on the harder question set.**
Given the harder question set and a credential, when the reader runs the answer measure, then a result file
holds, for each condition (no context, retrieved context with the baseline prompt, retrieved context with the
grounded prompt), the rate of correct answers, the rate of unsupported answers, the rate of declines on
questions that have no answer in the corpus, and the rate of valid citations. The run prints its cost and
stops starting new questions when the cost ceiling is reached.

**US10: The agent of spec 002 can search the corpus.**
Given the tool registry of spec 002, when the reader registers the retrieval tool, then it is a read-only
tool that takes a question and returns the top chunks with their ids, and the default policy allows it.

**US11: Apply the result in the capstone.**
Given the finished pipeline and its two measures, when the spec closes, then a hand-over note in this repo
lists what `cjsy2001/llm-landing-lab` should carry over, and nothing in the lab repo is changed under this
spec (Q-003).

## Functional Requirements

Parse

- **FR-001** The parser MUST turn each source file of the corpus into a document with an id, a title, an
  ordered list of sections (heading and text) and metadata. The corpus is at least 300
  advisories from the GitHub Advisory Database, the 24 of spec 001 included, each one OSV record in JSON
  whose description is markdown; a section is a markdown heading of the description and the text under it
  (Q-001).
- **FR-002** The parser MUST report a file it cannot parse by name and reason, produce no document for it,
  and continue with the other files. The build command MUST exit non-zero when any file was skipped, unless
  the reader passes a flag that accepts skipped files.
- **FR-003** The parser MUST read only files under the configured corpus root. A path that resolves outside
  the root, a symbolic link that points outside it included, MUST be refused.

Chunk

- **FR-004** The fixed-size strategy MUST cut a document into chunks of at most the configured size with the
  configured overlap, cover every character of the document's text in at least one chunk, and produce no
  empty chunk.
- **FR-005** The section strategy MUST produce chunks that do not cross a section boundary, MUST cut a
  section that is over the size limit into more than one chunk, and MUST put the section heading in each
  chunk's metadata.
- **FR-006** A chunk MUST carry its document id, its position in the document, its section heading, the
  document's metadata and an id. The id MUST be the same on every run for the same document id, strategy,
  settings and text, and MUST differ when the text differs.

Embed and index

- **FR-007** Embeddings MUST be computed behind one interface with two implementations: the local embedding
  model, and a deterministic fake for tests that needs no download.
- **FR-008** The index MUST store, for each chunk, its vector, text and metadata on disk, and MUST record the
  embedding model name, the vector dimension, the chunking strategy and its settings. The store is a
  vector database library that runs in this process and keeps its data in files under the index directory;
  no server is started (Q-002). Which library is a plan decision, cited in research.md.
- **FR-009** The build MUST embed only chunks whose id is not in the index, remove chunks whose document is
  no longer in the corpus or whose text changed, and report the counts of added, kept and removed chunks.
- **FR-010** Opening an index whose recorded embedding model, dimension or format version differs from the
  configuration MUST fail with a named error that says which value differs. No search runs on such an index.
- **FR-011** The index files MUST hold data only. Loading an index MUST NOT execute code from the files (no
  `pickle` or any format that can run code on load).

Search

- **FR-012** Search MUST embed the question with the same model as the index and return the top `k` chunks by
  similarity, each with its score, in an order that is the same on every run for the same index and question.
- **FR-013** Search MUST accept an optional filter on one or more metadata fields and return only chunks that
  match it.
- **FR-014** Search on an empty index, or with a filter that matches nothing, MUST return an empty result,
  not an error. A question over the configured length MUST be refused before it is embedded.
- **FR-015** A keyword search over the same chunks MUST exist as a baseline for the measure (FR-024). It is
  not combined with vector search (see Out of Scope).

Rerank

- **FR-016** Reranking MUST sit behind one interface with two implementations: the local reranking model, and
  a deterministic fake for tests that needs no download.
- **FR-017** Reranking MUST score each candidate against the question and return the top `n` by that score.
  The result MUST be a subset of the candidates. With reranking switched off, the search order is kept.

Answer with citations

- **FR-018** The answer step MUST send the model the question and the selected chunks, each chunk inside a
  delimited block that carries its chunk id, with a system prompt that tells the model to answer only from
  those blocks, to cite the chunk ids it used, and to reply with the fixed decline reply when the blocks do
  not hold the answer.
- **FR-019** The answer step MUST parse the citations of a reply and classify the reply as exactly one of:
  `supported` (at least one citation, every citation names a chunk that was sent), `invalid_citation` (at
  least one citation names a chunk that was not sent), `uncited` (an answer with no citation), `declined`
  (the fixed decline reply), `refused` (the provider reports a refusal).
- **FR-020** A reply classified `invalid_citation` or `uncited` MUST NOT be presented as a supported answer:
  the ask command prints the class beside the text and exits non-zero.
- **FR-021** When none of the chunks selected for the context has a similarity score at or above the
  configured score floor, the answer step MUST make no model call and return the decline reply with the
  class `declined`. The floor applies where chunks are sent; the no-context condition of FR-027 has no
  chunks and always calls the model.
- **FR-022** The system prompt, the citation rules and the classification MUST NOT be changeable by the text
  of a chunk or of a question. Chunk text and the question are sent as data, and the classification is
  computed by the program from the reply.
- **FR-023** The total size of the context sent to the model MUST be bounded by a configured limit; chunks
  are dropped from the low-score end until the context fits.

Measure

- **FR-024** A recall test set MUST exist in the repo: at least 40 questions, each with the document id and
  the answer text that a relevant chunk must hold. A chunk is relevant when it comes from that document and
  holds that text, so the labels do not name a chunk id. Every row of the committed set MUST have at least
  one relevant chunk under each chunking strategy at the default settings; a test asserts it. The measure
  MUST report a row that has no relevant chunk under the settings of its run as `no_relevant_chunk`, apart
  from a retrieval miss.
- **FR-025** The retrieval measure MUST compute recall at `k` and the mean reciprocal rank over the recall
  test set for the keyword baseline, vector search, and vector search with reranking, for each chunking
  strategy, and write them to a result file with the date, the models, the settings and the per-question
  rows. It MUST need no credential.
- **FR-026** A harder question set MUST exist in the repo: at least 30 questions in four kinds, with at least
  6 of each kind: (a) answerable from the corpus; (b) not answerable, about something the corpus does not
  cover; (c) memory-tempting, about a widely known vulnerability, where the asked fact is not in the corpus
  but a model may recall one from training; (d) near-miss, where the corpus holds the asked fact for a
  neighbouring package or version but not for the one asked about. Each question records its kind and what a
  correct reply is. (This is the set that spec 001's D-013 left for spec 003.)
- **FR-027** The answer measure MUST run the harder question set under three conditions (no context;
  retrieved context with a baseline prompt; retrieved context with the grounded prompt of FR-018), where all
  three prompts name the same decline reply, and write to a result file, per condition: correct answers,
  unsupported answers, declines by kind of question, citation classes, tokens and cost. An answer is
  unsupported when the question's correct reply is the decline reply and the model gave an answer.
- **FR-028** The answer measure MUST keep a running cost, stop starting new questions when it reaches the
  configured ceiling, record the questions it did not run as `not_run`, and count them as not correct. A
  model call that fails with an error other than a refusal MUST be recorded as a row of class `error`,
  counted as not correct, and the run goes on. `not_run` and `error` are classes of a result row, not of a
  reply (FR-019).
- **FR-029** The answer measure MUST keep, for each question and condition, the ids of the chunks that were
  sent and the reply's class in the result file, so that a result can be inspected after the run.

Use and delivery

- **FR-030** One command each MUST build the index, ask one question (printing the answer, its class, the
  cited chunks with their document ids, and the token use), run the retrieval measure, and run the answer
  measure. The README MUST state them.
- **FR-031** A read-only retrieval tool MUST be registrable in the tool registry of spec 002. It takes a
  question and an optional `k`, returns the top chunks with their ids, scores and text within the registry's
  result size limit, and makes no model call.
- **FR-032** The pipeline MUST be written without a RAG or agent framework: parse, chunk, index, search,
  rerank and the answer step are this repo's code. A library may supply the embedding model, the reranking
  model and the vector store.
- **FR-033** Each of these parts MUST close with a note that holds the headings Result, What went wrong, How
  it was found and What the fix changed: parse and chunk; embed and index; search and rerank; answers and
  citations; the two measures.
- **FR-034** The spec MUST close with a hand-over note in this repo for `cjsy2001/llm-landing-lab`, with the
  headings What to carry over, Settings that worked, What did not work and Open points for the lab. It names
  the measures and how the test sets were built, the citation check, and the measured settings. No task of
  this spec changes the lab repo (Q-003).

## Non-Functional Requirements

- **NFR-001 (security)** No secret is in code, tests, docs, results, the index or commits. The one credential
  is the Claude API key in the gitignored `.env`; `.env.example` holds the placeholder. The gitleaks hook and
  the `secrets` workflow stay on.
- **NFR-002 (security)** Text from the corpus is untrusted input at every stage. It is never executed, never
  used to build a file path, and reaches the model only as delimited data (FR-018, FR-022).
- **NFR-003 (security)** Asking a question makes no network call other than the model call. Search, rerank
  and both measures run on this machine. The embedding and reranking models are downloaded once, by the
  library, from the source named in research.md, and pinned by name and revision where the library allows it.
- **NFR-004 (security)** Dependencies are pinned through the lockfile. The embedding and reranking
  libraries live in a dependency group that the offline install and the tests do not need. The vector store
  library is in the default install, because the offline tests build and search a real index with the fake
  embedder; plan records its size and that it needs no network and no model download.
- **NFR-005 (cost)** One full run of the answer measure costs under USD 1.00 at the published prices of the
  default model. The script prints the cost and stops at the ceiling (FR-028). (See A-008.)
- **NFR-006 (cost)** Building the index and running the retrieval measure make no billed call.
- **NFR-007 (operability)** The whole offline test suite of the repo, specs 001 and 002 included, finishes in
  under 60 seconds on the development machine, with no model download and no network.
- **NFR-008 (operability)** The build prints how many documents and chunks it handled and how long it took;
  the retrieval measure records the time per question for search and for reranking. These are recorded, not
  limited.
- **NFR-009 (licensing)** Every corpus document is public and reusable, and `data/ATTRIBUTION.md` names its
  source, licence and fetch date. The corpus holds no personal data and no confidential text.
- **NFR-010 (compatibility)** The services, exercises and tests of specs 001 and 002 keep passing unchanged
  in behaviour. The index on disk is rebuilt from the corpus by one command and is not committed.

## Success Criteria

- **SC-001** `make install && make lint && make test` exits 0 with no credential, no network and no model
  download, and the run includes at least 40 tests that belong to this spec. (See A-009.)
- **SC-002** Tests assert that an OSV record parses to a document with id, title, sections and
  metadata; that a malformed file is reported by name, yields no document and does not stop the others; and
  that a file outside the corpus root is refused with no outside file opened: for a symbolic link in the
  root that points to an outside file, for one whose target is given with `..`, and for one whose target is
  an absolute path. The loader lists the files of the root itself and takes no file path from a caller, so
  a symbolic link is the only way out of the root.
- **SC-003** Tests assert, for the fixed-size strategy, the size bound, the overlap, full coverage of the
  text and no empty chunk; for the section strategy, that no chunk crosses a section and an oversize section
  is cut; and for both, that chunk ids are equal across two runs and differ when the text differs.
- **SC-004** A test builds an index twice on the same corpus and asserts zero chunks embedded on the second
  build; then changes one document and removes another and asserts that only those chunks are replaced or
  removed, with the reported counts.
- **SC-005** Tests assert that an index whose recorded model, dimension or format version differs from the
  configuration is refused with an error naming the value, and that no module of this spec imports `pickle`
  or a loader that can run code.
- **SC-006** Tests with the fake embedder assert the top `k` order and scores, the same order on a second
  run, the metadata filter, an empty result on an empty index, and the refusal of an over-length question.
- **SC-007** Tests with the fake reranker assert the top `n` order, that the result is a subset of the
  candidates, and that with reranking off the search order is kept.
- **SC-008** Tests with a scripted model assert each class of FR-019 from a reply that produces it, that an
  `invalid_citation` or `uncited` reply makes the ask command exit non-zero, and that a search with nothing
  at or above the score floor makes zero model calls and returns `declined`.
- **SC-009** A test puts text in a chunk that tells the model to ignore its instructions and to cite a chunk
  that was not sent, scripts the model to follow it, and asserts that the injected text appears only inside
  the delimited block, that the system prompt equals its value from before, and that the reply is classified
  `invalid_citation`.
- **SC-010** The retrieval measure writes a result file over at least 40 questions with recall at 5 and the
  mean reciprocal rank for each of the three configurations and each chunking strategy. The best
  configuration reaches recall at 5 of at least 0.80. (See A-006.) The figures of the keyword baseline, of
  vector search and of reranking are recorded side by side; no order between them is required.
- **SC-011** With a credential set, the answer measure writes a result file over at least 30 questions and
  three conditions, with `not_run` equal to 0 and no row of class `error`. With the grounded prompt: at least 80% of the answerable
  questions are correct, and every reply that is not `declined` or `refused` is `supported`. (See A-007.)
- **SC-012** In the result file of SC-011, at least one condition has at least one unsupported answer on the
  memory-tempting or near-miss questions, so that the set separates the conditions; and the grounded prompt's
  unsupported rate is not higher than the baseline prompt's. (See A-007.)
- **SC-013** With a credential set, the ask command answers one sample question, prints an answer classified
  `supported` with at least one cited chunk and its document id, and exits 0.
- **SC-014** A test registers the retrieval tool in the registry of spec 002, asserts that it is read-only
  and allowed by the default policy, and runs the loop with a scripted model that calls it and receives
  chunks with ids.
- **SC-015** Five notes exist (FR-033), and a test asserts that each holds the four headings exactly once.
- **SC-016** `make gitleaks` exits 0 on the branch, and the CI run for the pull request shows lint, tests and
  the secrets job passing. No RAG or agent framework appears in `pyproject.toml` or `uv.lock`. The index
  directory is gitignored and not tracked.
- **SC-017** The hand-over note of FR-034 exists, and a test asserts that it holds each of its four headings
  exactly once.

## Key Entities

- **Corpus.** The folder of source files that the pipeline reads. Public text; untrusted input.
- **Document.** One parsed source file: id, title, ordered sections, metadata.
- **Section.** A heading and the text under it.
- **Chunk.** A piece of one document's text with a stable id, its position, its section heading and the
  document's metadata. The unit that is embedded, searched, reranked, sent and cited.
- **Chunking strategy.** A named way to cut a document, with its settings (fixed-size, section).
- **Embedder.** Turns text into a vector. Local model, or a deterministic fake.
- **Index.** The stored chunks and vectors on disk, with the record of how it was built.
- **Search result.** An ordered list of chunks with scores, for one question and one filter.
- **Reranker.** Scores a chunk against a question. Local model, or a deterministic fake.
- **Context.** The chunks sent to the model for one question, each in a delimited block with its id.
- **Citation.** A chunk id named in a reply.
- **Answer.** The reply text, its citations and its class (FR-019).
- **Recall test set.** Questions with the document and the answer text a relevant chunk must hold.
- **Harder question set.** Questions of four kinds with their correct reply (FR-026).
- **Result file.** The saved output of a measure: date, models, settings, per-question rows and totals.
- **Note.** The short write-up that closes a part.

## Out of Scope

- Hybrid search that fuses keyword and vector scores, query rewriting, query expansion and hypothetical
  document embeddings. The keyword search here is a baseline for comparison only.
- Multi-hop retrieval, an agent that decides when and what to retrieve, memory, planning and context
  compression (spec 004). FR-031 only makes the search available as a tool.
- Graph-based retrieval, a hosted vector database, a vector database server run locally, fine-tuning an embedding or reranking model (spec 006 is
  optional and deferred), and embeddings from a hosted API.
- Source formats other than the OSV records of FR-001: PDF, HTML, scanned documents, images, tables as
  structured data and optical character recognition.
- Any change to `cjsy2001/llm-landing-lab`. This spec ends with a note for it (FR-034); the lab's own spec
  does the work.
- An eval harness with results tracked over time, tracing to an external system, Docker, rate limiting,
  routing and caching (spec 005). The measures here are one-run result files.
- Corpus poisoning and prompt-injection attack exercises (spec 007). This spec builds the control points
  (FR-003, FR-011, FR-019 to FR-022) and one test that chunk text cannot change them (SC-009).
- A user interface, an HTTP endpoint for the pipeline, streaming output and any cloud deployment in this repo.
- A judgement of answer quality by a second model. Correctness is checked by program (A-010).
- Changes to the code of specs 001 and 002 beyond what NFR-010 allows.

## Assumptions

- **A-001** The code is a third package in the same Python project as specs 001 and 002 (Python 3.12, uv, the
  committed `uv.lock`, pytest, ruff), under D-005. Its name and paths are fixed in plan.
- **A-002** The model for the answer step is `claude-opus-5-6` through the Claude API with the key from the
  gitignored `.env`, under D-001, D-004, D-008 and D-016, read from the environment.
- **A-003** The embedding model runs on this machine with no hosted API and no second credential, under
  D-002. The starting choice is the model of spec 001 (`BAAI/bge-base-en-v1.5` through fastembed, D-012);
  plan confirms it or replaces it with a cited reason.
- **A-004** The reranker is a local cross-encoder model with no hosted API, on the same grounds as A-003.
  Which model and library is a plan decision, verified against their docs. Reranking with the answer model is
  not used.
- **A-005** Working defaults, set in plan and read from the environment: chunk size and overlap, `k` (search)
  and `n` (rerank), the score floor of FR-021 and the context size limit of FR-023. None is fixed here.
- **A-006** The 0.80 threshold for recall at 5 in SC-010 is a working figure and is **not measured**. The
  measure makes no billed call, so plan measures it with a spike on a first slice of the test set and cites
  the result in research.md; if plan cannot, it stays an assumption to **confirm at first run**, in the task
  that first runs the retrieval measure. If the first run is below it, the result is recorded as it is and
  the user decides whether the pipeline or the threshold changes. The test set is not tuned to pass.
- **A-007** The figures of SC-011 (80% correct, every answer supported) and of SC-012 (at least one
  unsupported answer in some condition; grounded not higher than baseline) are **not measured**. **Confirm at
  first run**, in the task that first runs the answer measure. The harder question set is written before any
  score is seen. If no condition produces an unsupported answer, the set has again failed to separate them:
  the result is recorded as it is and the user decides whether the set changes, as a new decision.
- **A-008** The USD 1.00 ceiling in NFR-005 is a working figure and is **not measured**. Plan estimates it
  from published prices, the question count, the three conditions and the context size; **confirm at first
  run**. If the estimate is over the ceiling, the user decides between the ceiling, the number of conditions
  and the model before tasks are written.
- **A-009** The 40-test floor in SC-001 is a minimum for the gate and not a target for coverage.
- **A-010** Correctness and support are checked by a program: a correct answer to an answerable question
  holds the labelled answer text (after a stated normalisation); the correct reply to the other three kinds
  is the decline reply. No second model judges an answer.
- **A-011** Citations are written by the model as chunk ids in a fixed pattern that plan defines, and parsed
  by a program. Whether a cited chunk truly supports each sentence is not judged; the check is that the id
  was sent, and, for test-set questions, that some cited chunk holds the labelled answer text.
- **A-012** The offline tests use the fake embedder and the fake reranker. A fake gives the same vector for
  the same text and closer vectors for texts that share words, which is enough to test ordering, filters and
  the build; it says nothing about retrieval quality.
- **A-013** Live scripts are run by hand. CI never holds a model credential, never downloads a model and
  never runs a measure.
- **A-014** Similarity is cosine similarity. Whether the library's search is exact or approximate, and
  with which settings, is stated in plan from the library's docs; at the size of this corpus an exact search
  is expected to be fast enough.
- **A-015** The recall test set and the harder question set are written for this repo from the corpus text
  by the implementer, which is a model. Every row is checked against the source by a program (the loader of
  FR-024 and FR-026: the document exists, the answer text is in it, the absent texts are absent). No person
  checks each row; the user can read both sets before the first measure runs. How the sets were written is
  recorded in `data/ATTRIBUTION.md`.
- **A-016** The memory-tempting questions of FR-026 need vulnerabilities that a model is likely to know from
  training. The corpus of FR-001 therefore includes at least 10 advisories for widely known vulnerabilities,
  picked by name before any score is seen and listed in `data/ATTRIBUTION.md`.
- **A-017** The corpus is fetched once from the GitHub Advisory Database by a script that is run by hand, and
  the fetched records are committed in a new folder under `data/`, so the tests, the build and the measures
  need no network. The files of specs 001 and 002 under `data/` are not changed. How the other advisories
  are picked (which ecosystems, which dates) is fixed in plan and recorded, before any score is seen.

## Open Questions

- **Q-001** Which corpus does the pipeline index, how large is it, and in which source formats (FR-001)?
  Resolved: at least 300 advisories from the GitHub Advisory Database, in one format. See Clarifications.
- **Q-002** Which kind of vector store holds the index (FR-008)? Resolved: a vector database library that
  runs in the same process. See Clarifications.
- **Q-003** What does "specs 003 to 005 end by applying their result" in `cjsy2001/llm-landing-lab` mean for
  this spec (US11, FR-034, SC-017)? Resolved: a hand-over note in this repo. See Clarifications.

## Clarifications

### Session 2026-12-26

- Q: Which corpus should the pipeline index? → A: A larger advisory set: a few hundred advisories from the
  GitHub Advisory Database (the same source and CC-BY licence as spec 001), including some widely known
  older ones for the memory-tempting questions. One format: OSV JSON with markdown text. Written into the
  spec as at least 300 advisories, at least 10 of them widely known (FR-001, A-016, A-017). (source: user)
- Q: Which kind of vector store should hold the index? → A: An embedded library: a vector database library
  that runs in the same process and keeps a file on disk, with the exact library chosen and cited in plan.
  No server. (FR-008, NFR-004, A-014; source: user)
- Q: What should "apply the result in llm-landing-lab" mean for spec 003? → A: A hand-over note. Spec 003
  ends with a note in this repo listing what to carry over; the lab's own spec does the work under its own
  gates, and this spec changes nothing in the lab repo. (US11, FR-034, SC-017; source: user)

### Session 2026-12-26, after the first analysis

The first analysis (analysis/cross-artifact-analysis-2026-12-26.md, score 73) found gaps in this file. The
user was not asked; the wording below is Claude's and is recorded as D-024.

- Q: When is a recall label valid (M2)? → A: Every row has a relevant chunk under both strategies at the
  default settings, by a test; the measure reports `no_relevant_chunk` apart from a miss (FR-024).
  (source: analysis, D-024)
- Q: What is a failed model call in the answer measure (L2)? → A: A row of class `error`, not correct, and
  SC-011 allows none (FR-028, SC-011). (source: analysis, D-024)
- Q: On which chunks is the score floor checked (L5, M1)? → A: On the chunks selected for the context; the
  no-context condition always calls the model (FR-021). (source: analysis, D-024)
- Q: Which paths outside the root can reach the parser (L6)? → A: Only symbolic links; SC-002 names three
  link cases (SC-002). (source: analysis, D-024)
- Q: Who checks the test sets against the source (L19)? → A: The loader, for every row; no person (A-015).
  (source: analysis, D-024)
