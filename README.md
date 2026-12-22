# ai-engineer-path

A learning path to AI engineering: model foundations, a hand-written agent loop, RAG, agent systems with memory, MCP and skills, evals and delivery, and LLM security. Every task closes with running code and a short note.

**Status:** spec 001 (Foundations) is implemented; see [Spec 001: run it](#spec-001-run-it) and [`specs/001-ai-engineer-path/`](specs/001-ai-engineer-path/). Specs 002 to 007 are chartered and not yet specified.

## The path

Work the specs in order. 006 is optional and deferred; 007 can start any time after 002.

| Spec | Stage | What gets built |
|---|---|---|
| 001 `ai-engineer-path` (Foundations) | Python for services, model concepts, prompting | A FastAPI service that calls a model and returns validated structured output; notes on tokens, embeddings, the context window and hallucination |
| 002 `agent-loop` | Tool use and the harness | A hand-written agent loop: tool registry, step limit, retries, handling for a missing parameter and an unknown tool, a permission check |
| 003 `rag-pipeline` | Retrieval | Parse, chunk, embed, vector search, rerank, answers with cited sources; a recall test set |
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

## Local setup

```
make setup      # enable the gitleaks pre-commit hook
make gitleaks   # full-history secret scan (docker)
```
