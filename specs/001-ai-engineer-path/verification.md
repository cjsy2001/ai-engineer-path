# Verification: Foundations

> seq: 001 · ai-engineer-path · created 2026-12-22 by T001

The result of each assumption check listed in research.md, "Assumptions to verify". Each heading is filled in
by the task named under it. research.md is not edited after the plan phase closed, so the results live here.

The verdict lines of the live spike (T004) start with `held` or `did not hold`. No other entry starts a line
with those words.

## AV-01

`client.messages.parse()` accepts `output_config={"effort": "low"}` together with `output_format=Model`.

Pending: checked by T004.

## AV-02

`client.beta.messages.parse()` exists and accepts `betas` and `fallbacks="default"` with `output_format`.

Pending: checked by T004.

## AV-03

A request above the context window is not billed.

Pending: T025 records the status code and what the response shows.

## AV-04

`count_tokens` is free of charge.

Settled on 2026-12-22, before implementation. Source: research.md R-08, which quotes the token-counting page
of the Claude docs ("Token counting is free to use but subject to requests per minute rate limits").

## AV-05

FastAPI's `TestClient` needs `httpx2`.

Settled on 2026-12-22, before implementation. Source: research.md R-15: `starlette/testclient.py` imports
`httpx2` first and falls back to `httpx` with a deprecation warning. The `dev` group holds `httpx2`.

## AV-06

OSV advisory files carry `aliases`, `summary`, `details` and `affected[].ranges[].events`.

Pending: checked by T021 from the fetched records.

## AV-07

`uv sync` installs the `dev` dependency group by default.

Confirmed on 2026-12-22 by T001. `uv sync` (uv 0.13.7, no `--group` flag) on the new project printed
`Installed 31 packages`, and the list held the four `dev` packages: `httpx2==2.18.1`, `pytest==9.2.0`,
`pyyaml==6.0.5` and `ruff==0.17.8`. `fastembed` (the `exercises` group) was not in the list, so that group is
not installed by default.

## AV-08

The per-call token figures in research.md R-12.

Pending: replaced by measured figures in T037.

## AV-09

On Claude Opus 5.6, `max_tokens` caps thinking plus response text.

Pending: checked by T004.

## AV-10

`client.messages.count_tokens` returns a count for an input above the model's context window.

Pending: checked by T025.
