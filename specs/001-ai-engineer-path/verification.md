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

Partly settled on 2026-12-22 by T025. The status code is confirmed; whether the request is billed is not.

`uv run --env-file .env python -m exercises.context_window` sent an input above the 1,000,000-token window of
`claude-opus-5-6` twice, each time once and with no retry:

| Sent at (UTC) | Input, counted | Result | Time | Request id |
|---|---|---|---|---|
| 2026-12-22T20:09:10Z | 1,000,954 tokens | HTTP 400, `invalid_request_error` | 2.7 s | `req_011CiHNRFLugtVeUA9YESxjZ` |
| 2026-12-22T20:22:14Z | 1,000,581 tokens | HTTP 400, `invalid_request_error` | 2.6 s | `req_011CiHPQzhDeBrEhUFhNPtpc` |

- The failed call returns an error body and no `usage`, so whether it was billed cannot be read from the
  response. The Console usage page for those two times is the only place to see it. If such a request is
  billed, each one costs about USD 4.
- The second send was not in the plan. The first run exited 1 because the follow-up chunk was refused (see
  `notes/context-window.md`), and the user agreed to send the request again.
- The result file counts only what a response reported: the one successful chunk.
- Checked by the user on 2026-12-22: the Console usage view available to them shows one total for the day
  across all models and keys, so the two requests cannot be told apart in it. The billing question stays
  open.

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

Measured on 2026-12-22 by T037: **USD 0.513784 for one full live set, under the USD 1.00 ceiling of NFR-004.**
The estimate in R-12 (USD 0.86 to USD 1.02) was too high, because it assumed 250 to 350 output tokens per
call and the calls used 18 to 78.

| Exercise | Run at (UTC) | Billed calls | Input tokens | Output tokens | Cost (USD) |
|---|---|---|---|---|---|
| `tokens` | 2026-12-22T20:04:06Z | 0 | 0 | 0 | 0 |
| `context_window` | 2026-12-22T20:22:18Z | 1 | 2,016 | 4 | 0.008144 |
| `embeddings` | 2026-12-22T22:29:36Z | 0 | 0 | 0 | 0 |
| `hallucination` | 2026-12-22T20:40:25Z | 48 | 26,524 | 871 | 0.123516 |
| `prompt_compare` | 2026-12-22T20:46:57Z | 48 | 65,766 | 3,754 | 0.338144 |
| `live_extract` | 2026-12-22T19:59:51Z | 5 | 9,050 | 389 | 0.043980 |
| Total | | 102 | 103,356 | 5,018 | 0.513784 |

Per call, against the 1,200 input and 250 to 350 output tokens assumed in R-12:

| Call | Input tokens | Output tokens |
|---|---|---|
| Extraction through the service (`live_extract`) | 1,810 | 78 |
| Prompt comparison, both variants together | 1,370 | 78 |
| Hallucination question | 553 | 18 |

- The call count is 102 against the 87 estimated: both sets have 24 documents, where R-12 assumed 20.
- **How it was measured, and how that departs from the task plan.** The plan asks for one `make live` from a
  clean state. That was not done, by the user's decision of 2026-12-22. The figures are the sum of
  `usage.cost_usd` over the six files in `results/`, each written by one live run of the same command that
  `make live` uses, all on 2026-12-22. Two reasons: `make live` stops at the embedding exercise, which exits 1
  at 7 of 10 pairs (SC-009, at the time; decision D-012 later changed the model and it now exits 0); and a
  fresh run sends the over-limit request of the context-window exercise a
  third time.
- **What the total leaves out.**
  - The two over-limit requests (AV-03). They returned HTTP 400 with no `usage`. Whether they were billed is
    not verified; if they were, each costs about USD 4, which alone is above the ceiling.
  - Calls made while building and probing that wrote no result file: the SDK spike (T004, run three times),
    and the context-window probes and refused chunk (about 21,000 input tokens, about USD 0.09).
  - A `v2` reply that the SDK cannot parse is recorded with zero usage (plan.md risk R7). None occurred.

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

Confirmed on 2026-12-22 by T025. `client.messages.count_tokens` answered for inputs above the window of
`claude-opus-5-6` (`max_input_tokens` 1,000,000) with a count and no error: 1,000,954 tokens for 3,539,906
characters in the first run and 1,000,581 tokens for 3,333,002 characters in the second. The exercise
therefore sizes the over-limit input by counting it, and the fallback (a sample below the limit and a margin
of 1%) was not used. The fallback is covered by a unit test only.

# Final review (T038)

Run on 2026-12-22 in run `implement-001-20261222-4`, on branch `feat/001-foundations-spec` at commit `ac8dcf0`
plus the uncommitted changes listed below. No live call was made: the live criteria are checked against the
committed result files.

## Changes made by the review

The fourth analysis (`analysis/cross-artifact-analysis-2026-12-22-4.md`) found that decision D-013 had not
reached three delivered files. They were brought in line before SC-010 was recorded as met:

- `exercises/hallucination.py`: the script printed "SC-010 is not met" when the two rates were equal. It now
  prints that warning only when the grounded rate is higher, and says so plainly when the rates are equal
  (finding I-01).
- `tests/test_exercises.py`: the test of the old line was replaced by one for equal rates and one for a
  higher grounded rate. Both were seen failing on their own assertions before the script was changed
  (3 failed), and pass after it.
- `notes/hallucination.md`: the Result now says SC-010 is met as amended, and "What the fix changed" names
  D-013 (finding I-02).
- `exercises/embeddings.py`: one docstring sentence that pointed at research.md R-09 the wrong way round
  (finding I-05).

Left as they are, because the files are hashed lifecycle artefacts: the "or both are equal" clause of T030
in tasks.md (I-01) and the headers of research.md and tasks.md (I-03).

## Gates

`.ruff_cache` was removed first. `make install && make lint && make test && make gitleaks`:

| Gate | Result |
|---|---|
| `make install` | exit 0 |
| `make lint` | `All checks passed!`, 63 files already formatted. The first run failed on one line over the length limit in the new message; it was shortened and the gates were run again |
| `make test` | 449 passed in 3.94 s (NFR-006: under 60 s) |
| `make gitleaks` | 24 commits scanned, no leaks found |

## Success criteria

| Id | Result | Evidence |
|---|---|---|
| SC-001 | Met | A copy of the tracked files in an empty directory, with no `.env` and no credential in the environment: `make install` then `make test`, 449 passed (the floor is 15) |
| SC-002 | Met | Service started with uvicorn on 127.0.0.1; `curl /healthz` returned HTTP 200 and `{"status":"ok","version":"0.1.0"}` |
| SC-003 | Met | `results/live_extract.json`: 5 valid of 5 attempted, 0 refused (live run of 2026-12-22, not repeated) |
| SC-004 | Met | `tests/test_extraction.py`, in the 449 |
| SC-005 | Met | `tests/test_limits.py` and `tests/test_extract_api.py`, in the 449 |
| SC-006 | Met | `tests/test_request_log.py`, in the 449 |
| SC-007 | Met | `results/tokens.json` holds counts for 5 texts |
| SC-008 | Met | `results/context_window.json`: over-limit status 400 `invalid_request_error`, then a 2,016-token chunk with stop reason `end_turn` |
| SC-009 | Met | `results/embeddings.json`: 9 of 10 pairs ranked first with `BAAI/bge-base-en-v1.5` (D-012) |
| SC-010 | Met, as amended by D-013 | `results/hallucination.json`: baseline 0.0 and grounded 0.0 over 24 questions each. Checked by command: grounded rate `<=` baseline rate and at least 20 questions (I-04) |
| SC-011 | Met | `results/prompt_compare.json`: `v1` and `v2`, each with schema-valid rate 1.0 and field accuracy 0.975, over the 24 lines of `data/labelled.jsonl` |
| SC-012 | Met | `tests/test_notes.py`, in the 449; six files under `notes/` |
| SC-013 | Met for the pushed commit; open for the commits after it | `make gitleaks` exits 0. `gh pr checks 1`: `lint-and-test` pass and `gitleaks` pass on pull request 1 at `c185cb8`. Commit `ac8dcf0` and the changes of this review are not pushed, so CI has not run on them; pushing is the user's call |

NFR-004: the six result files sum to USD 0.513784, under the USD 1.00 ceiling (AV-08).

## Review of `git diff main`

- No `continue-on-error` under `.github/`.
- `actions/checkout@v4` in both workflows; `astral-sh/setup-uv` pinned to a 40-character commit SHA.
- `.env` is ignored and not tracked; `uv.lock` is committed; the gitleaks image is pinned by tag.
- Every assumption AV-01 to AV-10 has a recorded result above.

## Still open

- **AV-03.** Whether the two over-limit requests were billed is not verified. The usage view available to
  the user shows one total for the day across all models.
- **CI on the final commits** (SC-013), once the user asks for a push.
- **The pull request is a draft.** Marking it ready and merging are the user's calls.
- **Spec 003.** The harder question set that D-013 left for it is not yet recorded there (I-06).
