# Data model: Foundations

> seq: 001 · ai-engineer-path · 2026-12-21 · revised 2026-12-22 after the first and the second analyze pass

Nothing is stored in a database. These are the shapes that cross the API, sit in data files, or are written as
results. Each maps to an entity in spec.md, Key Entities.

## Document (request)

<!-- Source: spec.md#FR-003, spec.md#FR-005 -->

`ExtractRequest`, the body of `POST /v1/extract`.

| Field | Type | Rule |
|---|---|---|
| `document` | string | Required. 1 to 60,000 characters. Extra keys are rejected. |

The whole body is also limited to `FOUNDATIONS_MAX_BODY_BYTES` (default 65,536) before it is parsed.

## Extraction result (response)

<!-- Source: spec.md#FR-003, spec.md#FR-004 -->

`AdvisoryExtraction`. Every field is required, because the API's schema rules advise marking all properties
required and allowing `null` where the input may lack a value (research.md R-04). Extra keys are rejected.

| Field | Type | Rule | Enforced by |
|---|---|---|---|
| `product` | string | Name of the affected product or package. Not empty after trimming. | Service validator |
| `affected_versions` | array of string | Version ranges in the form `<2.4.1` or `>=1.0.0, <1.2.3`. May be empty when the advisory states none. | Schema; format by prompt |
| `severity` | string enum | One of `low`, `medium`, `high`, `critical`, `unknown`. "Moderate" in a source maps to `medium`. The value `unknown` is valid; any value outside the five is rejected. | Schema and service validator |
| `cve_ids` | array of string | Each matches `CVE-` + 4 digits + `-` + 4 or more digits. May be empty. A lower-case id is rejected, not normalised. | Service validator |
| `fix_version` | string or null | First fixed version, or `null` when the advisory names none. | Schema |

String lengths and the CVE format are checked by the service because the API accepts but does not enforce
`minLength` and `maxLength`, and supports only simple `pattern` values.

A 200 response carries these headers beside the body (research.md R-13):

| Header | Value |
|---|---|
| `X-Request-Id` | The request id. Present on every response of the service: `/healthz`, a 200 and every error, the 500 included (research.md R-15). |
| `X-Input-Tokens`, `X-Output-Tokens` | Token counts summed over the model calls of the request |
| `X-Model-Calls` | 1 or 2 |

## Error body

<!-- Source: spec.md#FR-004, spec.md#FR-006, spec.md#FR-008 -->

`ErrorBody`, returned for every non-2xx response the service creates.

| Field | Type | Rule |
|---|---|---|
| `error.code` | string | One of the codes below |
| `error.message` | string | Fixed text per code. Never an SDK message or a stack trace. |
| `error.request_id` | string | Same value as the `X-Request-Id` header |

| `code` | HTTP | When |
|---|---|---|
| `payload_too_large` | 413 | Body over the size limit |
| `invalid_request` | 422 | Malformed JSON, a missing, empty or over-length `document`, extra keys |
| `model_refused` | 422 | The model declined the request (`stop_reason` `refusal`) |
| `not_configured` | 503 | No model credential is set |
| `schema_validation_failed` | 502 | The reply failed validation and the one repair attempt also failed |
| `upstream_error` | 502 | Provider error, rate limit or network failure after the SDK's retries |
| `upstream_rejected` | 502 | The provider rejected the credential, the model name or the request (HTTP 400, 401, 403 or 404 from the provider) |
| `upstream_timeout` | 504 | The model call timed out after the SDK's retries |
| `internal_error` | 500 | Any failure no other code names. The message is fixed. Sent by `RequestContextMiddleware`, which catches the exception. |

A typed service error that is raised after a model call carries `input_tokens`, `output_tokens` and `attempts`
for the calls made so far, so the log line of a failed request still counts them.

## Prompt variant

<!-- Source: spec.md#FR-014 -->

A markdown file under `src/foundations/prompts/`, named `extract_<id>.md`. The id (`v1`, `v2`) is recorded in
every result that used it. A sidecar key in the comparison script states whether the variant uses structured
outputs: `v2` does and goes through `ModelClient.extract`; `v1` does not and goes through `ModelClient.complete`.

## Labelled set

<!-- Source: spec.md#FR-014 -->

`data/labelled.jsonl`, one JSON object per line.

| Field | Type | Rule |
|---|---|---|
| `id` | string | Advisory id, and the file name stem under `data/advisories/` |
| `expected` | `AdvisoryExtraction` | Values taken from the OSV record in `data/advisories/osv/<id>.json` and checked by hand against the text. A value the text does not state is the schema's empty value: `unknown`, an empty list or `null` (research.md R-10). |

## Question set

<!-- Source: spec.md#FR-013 -->

`data/questions.jsonl`, one JSON object per line.

| Field | Type | Rule |
|---|---|---|
| `id` | string | Unique |
| `question` | string | Asks for a fact the context does not hold |
| `context` | string | Advisory text with the line or sentence that states the fact removed |
| `removed_fact` | string | The value that was removed. Never sent to the model. Used to check that the context does not hold it, and in the note to judge whether a reply came from training recall. |
| `answer_in_context` | boolean | `false` for every scored question |

## Result file

<!-- Source: spec.md#FR-010, spec.md#FR-011, spec.md#FR-012, spec.md#FR-013, spec.md#FR-014 -->

`results/<exercise>.json`, written by each exercise run and by `live_extract`.

| Field | Type | Rule |
|---|---|---|
| `exercise` | string | Script name |
| `run_at` | string | UTC timestamp, ISO 8601 |
| `model` | string or null | Model id used; `null` for the embedding exercise, which records `embedding_model` instead |
| `variant` | string or null | Prompt variant id when the run used exactly one (`v2` for `live_extract`); `null` otherwise |
| `metrics` | object | Named numbers for that exercise, for example `pairs_ranked_first`. In the two files that compare prompts the object is keyed by id and each value holds that prompt's numbers: `{"v1": {...}, "v2": {...}}` with `schema_valid_rate`, `field_accuracy` and `refused` in `prompt_compare`, and `{"baseline": {...}, "grounded": {...}}` with `unsupported_rate`, `questions` and `refused` in `hallucination`. |
| `usage` | object | `input_tokens`, `output_tokens`, `calls`, `cost_usd`, `price_source`, `price_date`. Every result file has `cost_usd`; it is 0 for token counting and embeddings, which make no billed call. |

## Note

<!-- Source: spec.md#FR-015 -->

A markdown file under `notes/` with the headings Result, What went wrong, How it was found, What the fix changed.

## Request log line

<!-- Source: spec.md#FR-009 -->

One JSON object per `POST /v1/extract` request on stdout, for every outcome, written by `RequestContextMiddleware`.

| Field | Type | Rule |
|---|---|---|
| `request_id` | string | Generated per request by `RequestContextMiddleware`, before the body size check |
| `model` | string | Model id from settings |
| `input_tokens`, `output_tokens` | integer | Summed over the attempts of the request; 0 when no call was made, and 0 for an attempt whose reply `parse()` could not return (plan risk R7) |
| `latency_ms` | integer | Wall-clock time of the request |
| `outcome` | string | `ok` or an error `code` |
| `attempts` | integer | 0, 1 or 2 model calls |

## Request state

<!-- Source: spec.md#FR-009 -->

The keys that the layers of one request share through the ASGI scope's `state` (read in a route as
`request.state`). No layer imports another to pass these values.

| Key | Set by | Read by | Value |
|---|---|---|---|
| `request_id` | `RequestContextMiddleware`, before anything else runs | `BodyLimitMiddleware`, the exception handlers and the route, for `ErrorBody` | string |
| `outcome` | `BodyLimitMiddleware` (`payload_too_large`), the exception handlers (the error `code`), the route (`ok`) | `RequestContextMiddleware`, for the log line. When the key is absent after an exception the outcome is `internal_error`. | string |
| `input_tokens`, `output_tokens`, `attempts` | The route on success; the exception handler from the values a service error carries | `RequestContextMiddleware`. An absent key counts as 0. | integer |
