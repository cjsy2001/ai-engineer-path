# ai-engineer-path

A learning path to AI engineering: model foundations, a hand-written agent loop, RAG, agent systems with memory, MCP and skills, evals and delivery, and LLM security. Every task closes with running code and a short note.

**Status:** spec 001 (Foundations), spec 002 (agent loop) and spec 003 (RAG pipeline) are implemented; see [Spec 001: run it](#spec-001-run-it), [Spec 002: run it](#spec-002-run-it), [Spec 003: run it](#spec-003-run-it), [`specs/001-ai-engineer-path/`](specs/001-ai-engineer-path/), [`specs/002-agent-loop/`](specs/002-agent-loop/) and [`specs/003-rag-pipeline/`](specs/003-rag-pipeline/). Specs 004 to 007 are chartered and not yet specified.

## The path

Work the specs in order. 006 is optional and deferred; 007 can start any time after 002.

| Spec | Stage | What gets built |
|---|---|---|
| 001 `ai-engineer-path` (Foundations) | Python for services, model concepts, prompting | A FastAPI service that calls a model and returns validated structured output; notes on tokens, embeddings, the context window and hallucination |
| 002 `agent-loop` | Tool use and the harness | A hand-written agent loop with no agent framework: a tool registry, step, token and time limits, bounded retries, an error result for an unknown tool or a bad argument, a deny-by-default permission check with approval, a trace of every run, and eight fixed scenarios to measure it |
| 003 `rag-pipeline` | Retrieval | A RAG pipeline with no RAG framework over 318 public security advisories: parse, chunk by two strategies, embed with a local model, a sqlite-vec index, vector search, a keyword baseline, reranking, answers whose citations are checked by program, a recall test set, a harder question set, and the search as a read-only tool for the loop of 002 |
| 004 `agent-systems` | Memory, planning, MCP and skills | The loop from 002 with memory, checkpoint and resume, context compression, ReAct versus plan-and-execute; one MCP server and one skill |
| 005 `evals-and-delivery` | Production | Tracing; an eval set tracking task success rate, tool-call accuracy, latency and token cost; Docker, rate limiting, model routing and caching |
| 006 `model-adaptation` (optional, deferred) | Fine-tuning and serving | A LoRA fine-tune measured before and after; a quantised local model |
| 007 `llm-security` | Attacks and agent safety | Jailbreak and agent-safety exercises, each with a defence and a test |

**How a task closes.** With running code, a test or eval result, and a short note: what went wrong, how it was
found, and what the fix changed. Reading or watching something closes nothing.

**Capstone.** There is no capstone spec here. The one deep project is
[`llm-landing-lab`](https://github.com/cjsy2001/llm-landing-lab); specs 003 to 005 end by applying their result there.

**Sources.**
- [`dive-into-llms`](https://github.com/Lordog/dive-into-llms): chapter 2 for 001, chapters 1 and 4 for 006, chapters 6 and 10 for 007.
- [How stf works](https://github.com/cjsy2001/secops-task-factory/blob/main/docs/how-stf-works.md): a worked example of a harness extension, an MCP server, skills and guardrails, for 004.
- A set of short videos on agent development, which shaped the order: write the loop by hand before using a
  framework, build one deep project instead of several demos, and measure every change.

## Spec 001: run it

Spec 001 is a small service that extracts facts from a security advisory, and five exercises on how a model
behaves. You need [uv](https://docs.astral.sh/uv/) and `make`. uv installs Python 3.12 if it is missing.

| Command | What it does | Needs a credential |
|---|---|---|
| `make install` | Installs the locked dependencies | No |
| `make test` | Runs the test suite offline, with no network | No |
| `make lint` | Lint and format check | No |
| `make run` | Starts the service on `127.0.0.1:8000` | No to start; yes for `POST /v1/extract` to answer |
| `make live` | Runs the five exercises, then a live check of the service | Yes |

**Credential.** Copy `.env.example` to `.env` and set `ANTHROPIC_API_KEY`. Nothing else is needed. `.env` is
gitignored; `make run` and `make live` load it into the process, and the code reads the environment only.
Without a key the service still starts, and `POST /v1/extract` returns `503 not_configured`.

**Model.** The default model is `claude-opus-5-6`, which needs 30-day data retention on the account. On an
account without it the calls are rejected.

**Live runs.**
- `make live` makes billed calls. Its last step posts to the service, so run `make run` in another terminal
  first.
- The embedding exercise runs a local model and needs no key. It downloads about 219 MB on its first run.
- The context-window exercise sends one request that is over the model's input limit on purpose. The request
  is rejected; whether a rejected request of that size is billed has not been verified.
- Each exercise writes a file under `results/`, and `notes/` holds one note per exercise.

**Security.** The service binds `127.0.0.1` only and has no authentication. Do not expose it on a network.

Try it, with the service running and a key set (the example needs `jq`):

```
curl -s http://127.0.0.1:8000/v1/extract -H 'content-type: application/json' \
  -d "$(jq -Rs '{document: .}' data/advisories/GHSA-479r-gv45-rqj9.txt)"
```

## Spec 002: run it

Spec 002 is an agent loop written by hand on the Claude Messages API, in `src/agentloop/`. It answers
questions about the sample advisories under `data/advisories/` with five tools: four that read and one,
`write_triage_note`, that writes a file. Setup is the same as for spec 001.

| Command | What it does | Needs a credential |
|---|---|---|
| `make test` | Runs the test suite offline against a scripted model, with no network | No |
| `make agent TASK="..." [ARGS="..."]` | Runs one task and prints the answer, the stop reason, steps, tool calls, tokens and the trace file | Yes |
| `make agent-scenarios` | Runs the eight tasks of `data/agent_scenarios.jsonl` and writes `results/agent_scenarios.json` | Yes |

```
make agent TASK="What is the severity of GHSA-479r-gv45-rqj9 and which version fixes it?"
make agent TASK="Write a triage note for GHSA-479r-gv45-rqj9." ARGS="--approve write_triage_note"
```

**Arguments of `make agent`**, passed in `ARGS`: `--approve TOOL` (repeatable), `--max-steps N` and
`--no-trace`. The exit code is 0 when the run completed, 1 for any other stop reason, and 2 for a usage
error or a missing credential.

**Permission and approval.** Every tool call is checked before it runs, and a call that no rule allows is
denied. The four reading tools are allowed. `write_triage_note` changes something, so it needs approval:

- `--approve write_triage_note` approves it for that run.
- Without the flag, on a terminal, the command asks `Run it? [y/N]` and shows the tool and its arguments;
  only `y` or `yes` runs it.
- Without the flag and without a terminal (a pipe, CI), the call is denied.

A denied call is not an error of the command: the model is told that it was denied, and the run goes on.
A file path outside the advisory folder is always denied.

**Where a run writes.** Traces go to `.agent/traces/<run id>.jsonl` and triage notes to `.agent/triage/`.
Both are gitignored. A trace holds the arguments and the permission decision of every tool call, never the
text of a result and never the credential. The scenario run writes its notes to temporary folders and keeps
its traces in memory. The `AGENT_*` settings in `.env.example` change the limits and these folders.

**Live runs are billed.** `make agent` stops at `AGENT_TOKEN_BUDGET` tokens (60,000 by default) and
`AGENT_MAX_STEPS` model calls. `make agent-scenarios` stops starting new tasks once its running cost reaches
`AGENT_SCENARIO_COST_CEILING_USD` (USD 1.00 by default) and records the rest as not run. `notes/agent-*.md`
hold one note per part of the spec.

## Spec 003: run it

Spec 003 is a retrieval pipeline written by hand in `src/ragpipe/`, over the 318 public security advisories
under `data/corpus/osv/` (see `data/ATTRIBUTION.md`). It cuts them into chunks, embeds them with a local
model, keeps them in one SQLite file per chunking strategy, and answers a question from the chunks it
finds, with a citation after each statement. Setup is the same as for spec 001.

| Command | What it does | Downloads a model | Needs a credential |
|---|---|---|---|
| `make test` | Runs the test suite offline, with a fake embedder and a scripted model | No | No |
| `make rag-build [ARGS="..."]` | Builds or updates the index of one strategy under `.rag/index/` | Embedding model | No |
| `make rag-ask Q="..."` | Answers one question and prints the answer, its class, the cited chunks and the tokens | Both, if not yet cached | Yes, billed: one model call |
| `make rag-recall` | Builds both indexes if needed, runs the retrieval measure and writes `results/rag_recall.json` | Both | No |
| `make rag-answers` | Runs the answer measure and writes `results/rag_answers.json` | Both, if not yet cached | Yes, billed: 96 model calls |

```
make rag-build
make rag-ask Q="Which version of DevGuard fixes the missing server-side validation of the dependency proxy's minimum release age?"
```

**Models.** The embedding model `BAAI/bge-base-en-v1.5` (about 219 MB) and the reranking model
`Xenova/ms-marco-MiniLM-L-6-v2` (about 80 MB) run on this machine and are downloaded by `fastembed` on
first use. No hosted embedding API and no second credential are used. The first build embeds every chunk
on the CPU: the section index took 13 minutes 42 seconds here, a second build 1.6 seconds, because an
unchanged chunk is not embedded again.

**Settings.** All four `rag-` commands read the `RAG_` settings from `.env` when the file exists
(`.env.example` lists them with their defaults), so an index is asked with the settings it was built with.
`make rag-build` and `make rag-recall` also run without a `.env`. `ARGS` of `make rag-build` takes
`--strategy fixed|section`, `--rebuild` and `--allow-skipped`.

**What an answer is.** `make rag-ask` and `make rag-answers` need `ANTHROPIC_API_KEY` in `.env` and a
built index. Each reply gets a class computed from the chunk ids that were sent: `supported` (every
citation names a sent chunk), `invalid_citation`, `uncited`, `declined` (the fixed reply `NOT_IN_CONTEXT`)
or `refused`. `supported` says the citations are real, not that the answer is right.

**Where things go.** The index files are under `.rag/index/` (gitignored). The two measures write
`results/rag_recall.json` and `results/rag_answers.json`; the result rows hold ids, classes and token
counts, not the text of a reply. `notes/rag-*.md` hold one note per part of the spec, and
`notes/rag-handover.md` says what the capstone can take from it.

**Measured, one run each** (from the two result files):

- Retrieval, 44 questions, recall at 5 by chunk: 0.8864 to 0.9773 over two strategies and three
  configurations. Keyword search scored highest (0.9773 with `fixed` chunks); vector search with reranking
  reached 0.9545 (`fixed`) and 0.9091 (`section`).
- Answers, 32 questions: 9 correct with no context, 30 correct with retrieved context under either prompt.
  The run made 96 calls and cost USD 0.6430; it stops at `RAG_ANSWER_COST_CEILING_USD` (USD 1.00 by
  default).

**SQLite extensions.** The index needs a Python whose `sqlite3` can load an extension. The Python 3.12
that uv installed on the Linux machine used here can (checked by command). The sqlite-vec documentation
says that the default SQLite of macOS cannot, and that it fails with
`AttributeError: 'sqlite3.Connection' object has no attribute 'enable_load_extension'`; a Python built
with extension loading is needed there. Whether the CI runner can is checked by the first CI run of the
pull request.

**Security.** The corpus is treated as data: no record is run or loaded as code, the parser opens nothing
outside the corpus root, and the text of a chunk is sent to the model inside a delimited block. The search
tool for the agent loop only reads.

## Local setup

```
make setup      # enable the gitleaks pre-commit hook
make gitleaks   # full-history secret scan (docker)
```
