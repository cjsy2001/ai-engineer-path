# ai-engineer-path

A learning path to AI engineering: model foundations, a hand-written agent loop, RAG, agent systems with memory, MCP and skills, evals and delivery, and LLM security. Every task closes with running code and a short note.

**Status:** specification. Every spec is chartered and none is specified yet. Start with [`specs/001-ai-engineer-path/`](specs/001-ai-engineer-path/).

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

## Local setup

```
make setup      # enable the gitleaks pre-commit hook
make gitleaks   # full-history secret scan (docker)
```
