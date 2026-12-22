# Verification: Foundations

> seq: 001 · ai-engineer-path · created 2026-12-22 by T001

The result of each assumption check listed in research.md, "Assumptions to verify". Each heading is filled in
by the task named under it. research.md is not edited after the plan phase closed, so the results live here.

The verdict lines of the live spike (T004) start with `held` or `did not hold`. No other entry starts a line
with those words.

## AV-01

`client.messages.parse()` accepts `output_config={"effort": "low"}` together with `output_format=Model`.

held: the call returned a parsed object with effort `low` and `output_format` together.

Checked on 2026-12-22 by T004 with `uv run --env-file .env python -m exercises.spike_sdk` (anthropic SDK 2.24.0,
model `claude-opus-5-6`, `max_tokens=16000`). Printed, with the zero cache fields left out:

```
AV-01 messages.parse, effort low, output_format: ok
  stop_reason: end_turn
  content blocks: ['text']
  usage: {'input_tokens': 356, 'output_tokens': 28, 'output_tokens_details': {'thinking_tokens': 0}}
  parsed_output: Spike(product='ExampleServer', fixed_version='2.4.1')
```

The call was accepted, so the key works and the account has the data retention the model needs (D-008).
T019 keeps the T015 assertion on effort as planned.

## AV-02

`client.beta.messages.parse()` exists and accepts `betas` and `fallbacks="default"` with `output_format`.

held: `client.beta.messages.parse()` accepted `betas`, `fallbacks="default"` and `output_format` in one call.

Checked on 2026-12-22 by T004, same command. Printed, with the zero cache fields left out:

```
AV-02 beta.messages.parse, betas, fallbacks=default, output_format: ok
  stop_reason: end_turn
  content blocks: ['text']
  usage: {'input_tokens': 356, 'output_tokens': 28, 'output_tokens_details': {'thinking_tokens': 0}, 'iterations': [{'type': 'message', 'input_tokens': 356, 'output_tokens': 28}]}
  parsed_output: Spike(product='ExampleServer', fixed_version='2.4.1')
```

What this shows and what it does not: the call shape is accepted and the reply parses. The input was not
refused, so no fallback model ran; the one entry in `usage.iterations` is the requested model. The usage of the
beta call carries an `iterations` list that the plain call does not. Per plan.md, T019 adds the test of the
fallback call. `FOUNDATIONS_FALLBACKS` still defaults to `off`; turning it on is a setting.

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

Confirmed on 2026-12-22 by T021 from 24 GitHub-reviewed records in `data/advisories/osv/`:

- `aliases` is present in 24 of 24 records and empty in 2 of them (those 2 have no CVE id).
- `summary` is present and non-empty in 24 of 24 records.
- `details` is present and non-empty in 24 of 24 records.
- `affected[].ranges[].events` is present in every range of 24 of 24 records. 2 records have no `fixed`
  event: they end with `last_affected`. 1 more has only `introduced`.

Fields the template uses (H-08), each found in 24 of 24 records:

- Severity: `database_specific.severity` (`LOW`, `MODERATE`, `HIGH`, `CRITICAL`; printed in lower case, so
  the text says `moderate` where the schema says `medium`). The top-level `severity[]` holds CVSS vectors,
  not this word, and is not used.
- Package name and ecosystem: `affected[].package.name` and `affected[].package.ecosystem`.
- Affected ranges and first patched version: `affected[].ranges[].events[]` (`introduced`, `fixed`,
  `last_affected`). CVE ids: the `aliases[]` entries that start with `CVE-`.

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

held: with `max_tokens=256` the reply stopped at `max_tokens` with 256 thinking tokens and no text.

Checked on 2026-12-22 by T004, same command, from two calls. Printed, with the zero cache fields left out:

```
AV-09 messages.create, effort high, max_tokens=256: ok
  stop_reason: max_tokens
  content blocks: ['thinking']
  visible text characters: 0
  usage: {'input_tokens': 71, 'output_tokens': 256, 'output_tokens_details': {'thinking_tokens': 256}}
```

Thinking alone used the whole cap, so `max_tokens` limits thinking plus the reply, and a cap that is too small
returns no text at all. The AV-01 call, at effort `low` on a short extraction, reported `thinking_tokens: 0`
and 28 output tokens, so the default of 16,000 is far above what an extraction call uses. The small-cap call
is a third call that the task plan did not list; it was added because the usage of the AV-01 call alone, with
no thinking in it, could not show the cap rule.

## AV-10

`client.messages.count_tokens` returns a count for an input above the model's context window.

Pending: checked by T025.
