.PHONY: setup gitleaks install test lint run live agent agent-scenarios rag-build rag-ask rag-recall rag-answers

# Loads .env into the process when the file exists. The code never reads .env itself,
# so the service also starts with no file and no credential.
ENV_FILE := $(if $(wildcard .env),--env-file .env,)

setup: ## install the secret-scanning git hook
	git config core.hooksPath .githooks

gitleaks: ## full-history secret scan (docker)
	docker run --rm -v "$(CURDIR):/repo" -w /repo zricethezav/gitleaks:v8.30.1 git --redact --no-banner --config .gitleaks.toml

install: ## install the locked dependencies (runtime and dev)
	uv sync --locked

test: ## offline test suite; needs no credential and no network
	uv run pytest

# --no-cache: a stale .ruff_cache once hid an import-order error that CI then caught.
lint: ## lint and format check, with no cache so the result matches CI
	uv run ruff check --no-cache .
	uv run ruff format --check --no-cache .

run: ## start the service on 127.0.0.1:8000
	uv run $(ENV_FILE) uvicorn foundations.app:create_app --factory --host 127.0.0.1 --port 8000

# Needs ANTHROPIC_API_KEY in .env, except the embedding exercise.
# live_extract posts to the service, so `make run` must be running in another terminal.
live: ## run the live exercises, then the live check of the service
	uv run --env-file .env python -m exercises.tokens
	uv run --env-file .env python -m exercises.context_window
	uv run --group exercises python -m exercises.embeddings
	uv run --env-file .env python -m exercises.hallucination
	uv run --env-file .env python -m exercises.prompt_compare
	uv run --env-file .env python -m exercises.live_extract

# Spec 002. One task with the sample advisory tools. Billed when ANTHROPIC_API_KEY is set in .env.
# Example: make agent TASK="Which version fixes GHSA-479r-gv45-rqj9?" ARGS="--approve write_triage_note"
agent: ## run one agent task: TASK="..." [ARGS="--approve TOOL --max-steps N --no-trace"]
	uv run $(ENV_FILE) python -m agentloop $(ARGS) "$(TASK)"

# Needs ANTHROPIC_API_KEY in .env. Billed; stops at AGENT_SCENARIO_COST_CEILING_USD.
agent-scenarios: ## run the eight fixed scenarios live and write results/agent_scenarios.json
	uv run --env-file .env python -m exercises.agent_scenarios

# Spec 003. All four targets read the same RAG_ settings from .env when the file exists, so an
# index is built with the settings it is later asked with. Build and recall need no credential.
# The embedding model (about 219 MB) and the reranking model (about 80 MB) download on first use.
rag-build: ## build or update the index: [ARGS="--strategy fixed|section --rebuild --allow-skipped"]
	uv run --group exercises $(ENV_FILE) python -m ragpipe build $(ARGS)

# Needs ANTHROPIC_API_KEY in .env and a built index. Billed: one model call.
rag-ask: ## answer one question with cited chunks: Q="..."
	uv run --group exercises --env-file .env python -m ragpipe ask "$(Q)"

rag-recall: ## run the retrieval measure and write results/rag_recall.json (local, not billed)
	uv run --group exercises $(ENV_FILE) python -m exercises.rag_recall

# Needs ANTHROPIC_API_KEY in .env and a built index. Billed; stops at RAG_ANSWER_COST_CEILING_USD.
rag-answers: ## run the answer measure live and write results/rag_answers.json
	uv run --group exercises --env-file .env python -m exercises.rag_answers
