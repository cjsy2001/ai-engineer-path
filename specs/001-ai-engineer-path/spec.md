# Foundations

> seq: 001 · ai-engineer-path · status: draft · 2026-12-21

## Overview

**Problem.** The later specs (agent loop, RAG, agent systems, evals, LLM security) all assume three things
that are not yet proven in this repo: a Python service that can be run and tested, a working mental model of
how a language model behaves (tokens, context window, embeddings, hallucination), and a reliable way to get
validated structured output from a model. Without them, every later spec has to rediscover the basics while
doing something harder.

**Who it is for.** The repo owner, as the learner, and a reader of the security portfolio who wants to see
that each concept was exercised in code and not only read about.

**What gets built.** One small HTTP service at the repo root that sends a document to a model and returns
structured output validated against a schema, plus four short concept exercises (tokens, context window,
embeddings, hallucination) and one prompt-variant comparison. Each exercise is a script with an observable
result and a short note.

**What "portfolio-ready" means here.**
- A stranger can clone the repo, run one command to install and one to test, and get a passing offline test run.
- The service can be started locally and answers a real request with schema-valid output.
- Every concept has a script, a recorded result and a note saying what went wrong, how it was found and what the fix changed.
- The repo passes its own gates: no secrets in history, pinned dependencies, lint and tests in CI.

## User Scenarios

**US1: Run and test the service skeleton.**
Given a fresh clone and the documented Python version, when the reader runs the install command and then the
test command, then the tests pass with no network access and no API key; and when they start the service and
call the health endpoint, then it returns HTTP 200 with the service version.

**US2: Get validated structured output from a model.**
Given the service is running with a model credential configured, when the reader posts a document to the
extraction endpoint, then the response body is a JSON object that validates against the published schema.
Given the model returns output that fails the schema, when the service has used its one repair attempt and the
output still fails, then the service returns a typed error and never returns unvalidated model output.
Given no credential is configured, when the extraction endpoint is called, then the service returns a typed
"not configured" error and does not crash.

**US3: See how a model reads text and where the context window ends.**
Given a set of sample texts, when the reader runs the token exercise, then it prints the token count for each
text and the cost estimate for a stated price. Given an input larger than the model's context window, when the
reader runs the context-window exercise, then it shows the failure and then shows one mitigation (truncate or
chunk) that succeeds.

**US4: See what an embedding is good for.**
Given a small fixed set of sentences with known related pairs, when the reader runs the embedding exercise,
then it prints a similarity ranking for each query sentence and reports how many known pairs rank first.

**US5: Provoke a hallucination and reduce it.**
Given a fixed set of questions whose answers are absent from the supplied context, when the reader runs the
hallucination exercise with a baseline prompt and then with a grounded prompt that permits "not in the
context", then it reports the rate of unsupported answers for both prompts side by side.

**US6: Measure a prompt change.**
Given a fixed set of labelled documents, when the reader runs the prompt comparison with at least two prompt
variants for the extraction task, then it reports schema-valid rate and field accuracy for each variant, and
the result is saved as a file in the repo.

## Functional Requirements

- **FR-001** The repo MUST contain a Python project at the root with a single documented install command and a
  single documented test command, and a lockfile that pins every dependency.
- **FR-002** The service MUST expose a health endpoint that returns HTTP 200 and the service version without
  calling a model.
- **FR-003** The service MUST expose an extraction endpoint that accepts a document and returns a JSON object
  that validates against a published schema. The extraction task takes the text of a public
  security advisory and returns the product, affected versions, severity, CVE ids and fix version (Q-003).
- **FR-004** The service MUST validate every model response against the schema before returning it, MUST make
  at most one repair attempt when validation fails, and MUST return a typed error when the repair also fails.
- **FR-005** The service MUST reject a request body that is malformed or larger than a configured size limit
  with HTTP 4xx before any model call is made.
- **FR-006** The service MUST read the model credential, model name and limits from the environment, MUST
  start without a credential, and MUST return a typed "not configured" error from the extraction endpoint when
  the credential is absent.
- **FR-007** The service MUST call the model through one client interface that has a real implementation and a
  fake implementation, so that every test runs offline. The real implementation targets the Claude API (Q-001).
- **FR-008** The service MUST apply a timeout and a bounded retry to each model call and MUST map a provider
  failure to a typed error with HTTP 502 or 504.
- **FR-009** The service MUST log one structured line per extraction request holding a request id, the model
  name, input and output token counts, latency and outcome, and MUST NOT log the credential or the document body.
- **FR-010** The repo MUST contain a token exercise that prints token counts and a cost estimate for a fixed set
  of sample texts.
- **FR-011** The repo MUST contain a context-window exercise that demonstrates an over-limit input failing and
  one mitigation succeeding.
- **FR-012** The repo MUST contain an embedding exercise that ranks a fixed sentence set by similarity and
  reports how many known related pairs rank first. The embeddings come from an open-source embedding
  model run on the local machine, with no hosted embedding API and no second credential (Q-002).
- **FR-013** The repo MUST contain a hallucination exercise that reports the unsupported-answer rate for a
  baseline prompt and a grounded prompt over a fixed question set.
- **FR-014** The repo MUST contain a prompt-comparison script that runs at least two prompt variants of the
  extraction task over a fixed labelled set and writes schema-valid rate and field accuracy per variant to a
  results file.
- **FR-015** Each exercise (FR-010 to FR-014) and the service MUST have a note in the repo that records the
  observed result, what went wrong, how it was found and what the fix changed.
- **FR-016** The repo MUST run lint and the offline test suite in CI on every pull request, alongside the
  existing secrets workflow.

## Non-Functional Requirements

- **NFR-001 (security)** No credential appears in code, tests, notes, logs, commits or the plane. A committed
  `.env.example` holds placeholders only, and the gitleaks hook and workflow stay on.
- **NFR-002 (security)** Document text is treated as untrusted input: it is passed to the model as data, the
  response is used only after schema validation, and no model output is executed or used to build a file path,
  command or URL.
- **NFR-003 (security)** Dependencies are pinned through the lockfile, GitHub Actions are pinned to a major tag
  at minimum and third-party actions to a SHA, and a security step in CI fails closed.
- **NFR-004 (cost)** The complete set of live exercises costs under USD 1.00 per full run at list prices, and
  each live script prints its token use so the cost can be checked.
- **NFR-005 (cost)** The offline test suite makes no network call and needs no credential.
- **NFR-006 (operability)** The offline test suite finishes in under 60 seconds on the development machine.
- **NFR-007 (operability)** The README states the install, test, run and live-exercise commands, and which of
  them need a credential.
- **NFR-008 (scope of infrastructure)** This spec creates no cloud resources. The service runs locally only.

## Success Criteria

- **SC-001** On a fresh clone, the documented install command followed by the documented test command exits 0
  with at least 15 tests passed and no credential set in the environment.
- **SC-002** With the service running, `curl` to the health endpoint returns HTTP 200 and a JSON body holding a version string.
- **SC-003** With a credential set, a live call to the extraction endpoint for each of 5 sample documents
  returns HTTP 200 and a body that validates against the published schema (5 of 5).
- **SC-004** A test forces the fake client to return schema-invalid output twice and asserts a typed error and
  exactly two model calls.
- **SC-005** A test sends an over-limit body and asserts HTTP 413 and zero model calls.
- **SC-006** A test asserts that the log line for an extraction request holds the request id, model, token
  counts, latency and outcome, and holds neither the credential nor the document body.
- **SC-007** The token exercise prints a token count for at least 5 sample texts and exits 0.
- **SC-008** The context-window exercise prints one failed over-limit attempt and one successful mitigated attempt and exits 0.
- **SC-009** The embedding exercise reports that at least 8 of 10 known related pairs rank first.
- **SC-010** The hallucination exercise writes a results file with both rates over at least 20 questions, and
  the grounded prompt's unsupported-answer rate is not higher than the baseline's. (Amended 2026-12-22, D-013;
  it read "is lower than the baseline's".)
- **SC-011** The prompt-comparison script writes a results file with schema-valid rate and field accuracy for
  at least 2 variants over at least 20 labelled documents.
- **SC-012** Six notes exist (service, tokens, context window, embeddings, hallucination, prompt comparison),
  and each holds the headings Result, What went wrong, How it was found and What the fix changed.
- **SC-013** `make gitleaks` exits 0 on the branch, and the CI run for the pull request shows lint, tests and
  the secrets job passing.

## Key Entities

- **Document.** The text submitted for extraction. Untrusted input with a maximum size.
- **Extraction result.** The validated structured output. Its fields are fixed by the published schema.
- **Prompt variant.** A named version of the extraction prompt, kept as a file so results can name it.
- **Labelled set.** Fixed documents with expected field values, used by the prompt comparison.
- **Question set.** Fixed questions with supplied context and a flag saying whether the context holds the answer.
- **Result file.** The saved output of an exercise run: date, model, variant, metrics and token use.
- **Note.** The short write-up that closes a task.

## Out of Scope

- Tool use, function calling and any agent loop (spec 002).
- Retrieval, chunking strategies, vector stores and reranking (spec 003). The embedding exercise holds vectors in memory.
- Tracing, an eval harness, Docker, rate limiting, model routing and caching (spec 005).
- Fine-tuning and local quantised models (spec 006).
- Jailbreak and prompt-injection exercises (spec 007). This spec only applies the input-handling rules in NFR-002.
- Authentication on the service, a user interface, streaming responses and any cloud deployment.

## Assumptions

- **A-001** The service framework is FastAPI with Pydantic for the schema, as the README states for this spec.
- **A-002** Dependencies are managed with `uv` and a committed `uv.lock`. The development machine has uv 0.13.7
  and system Python 3.10.12 (command output, 2026-12-21); the project's Python version is chosen in plan and
  installed through uv.
- **A-003** Tests run with `pytest` and lint with `ruff`. Both are confirmed in research.md during plan.
- **A-004** Live scripts are run by hand with a credential from a gitignored `.env`. CI never holds a model
  credential and never runs a live script.
- **A-005** "Field accuracy" is exact match per field against the labelled value, averaged over fields and documents.
- **A-006** An "unsupported answer" in the hallucination exercise is any answer other than the agreed
  "not in the context" reply to a question whose context lacks the answer, judged by a string rule and not by a second model.
- **A-007** Sample documents, the labelled set and the question set are written for this repo or taken from
  public sources with a compatible licence, and hold no personal data and no confidential text.
- **A-008** Chapter 2 of `dive-into-llms` is reading material for this spec. Reading it closes no task.
- **A-009** The USD 1.00 ceiling in NFR-004 is a working figure. Plan checks it against the chosen provider's
  published prices and records the result in research.md.
- **A-010** The 15-test floor in SC-001 is a minimum for the gate and not a target for coverage.

## Open Questions

- **Q-001** Which model provider does the service call? Resolved: the Claude API. See Clarifications.
- **Q-002** Where are embeddings computed for FR-012? Resolved: a local open-source embedding model. See Clarifications.
- **Q-003** Which document type and fields does the extraction task cover? Resolved: public security advisories. See Clarifications.

## Clarifications

### Session 2026-12-21

- Q: Q-001 Which model provider does the service call for its real client? → A: The Claude API, with one API
  key held in a gitignored `.env`. Azure OpenAI and a local model were rejected. (source: user)
- Q: Q-002 Where are embeddings computed for the embedding exercise (FR-012)? → A: A local open-source
  embedding model. A hosted embedding API was rejected. (source: user)
- Q: Q-003 Which extraction task does the service perform (FR-003)? → A: Field extraction from a public
  security advisory: product, affected versions, severity, CVE ids and fix version. Security alert triage and
  a neutral document were rejected. (source: user)

Effects on the rest of the spec:
- NFR-008 holds: the Claude API needs no cloud resource in this repo.
- A-007 narrows: the sample documents and the labelled set are public security advisories.
- The exact field names and types of the schema, the Claude model, and the embedding model are chosen in plan
  and cited in research.md.
- Whether a Claude API key is already available was not answered. It is needed only for the live checks
  (SC-003, SC-007 to SC-011), not for the offline tests.

### Session 2026-12-22 (amendment after implementation)

- Q: The hallucination exercise gave 0 of 24 unsupported answers with both prompts, so the grounded rate is
  not lower than the baseline's. How is SC-010 closed? → A: Record 0 against 0 as the finding and amend the
  criterion, not the exercise: the grounded rate must not be higher than the baseline's. A third prompt with
  no decline reply and a harder question set were rejected; the harder set is left for spec 003. (source:
  user, D-013)
- Q: The embedding exercise ranked 7 of 10 pairs first with `BAAI/bge-small-en-v1.5`, below SC-009. How is it
  closed? → A: Run the larger local model on the unchanged sentences. `BAAI/bge-base-en-v1.5` ranked 9 of 10
  first, so SC-009 stands as written and the model changes. Lowering the bar, a query instruction and
  rewording the pairs were rejected. (source: user, D-012)

Effects on the rest of the spec:
- SC-010 is reworded. No other requirement, scenario or criterion changes.
- US5 keeps its title, "Provoke a hallucination and reduce it". The run did not provoke one; the note says so.
