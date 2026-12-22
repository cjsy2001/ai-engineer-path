# Service note

> spec 001 · tasks T004 to T023 · written 2026-12-22 by T023

What was observed while building the extraction service. Figures come from command output of 2026-12-22 and
from the recorded task outcomes.

## Result

- **SC-003 holds: 5 of 5 live extractions were valid.** `exercises/live_extract.py` posted the first five
  advisories by id to the running service, and every reply validated against `AdvisoryExtraction`. Each took
  one model call; no repair call was needed.
- **Cost of that run:** 9,050 input tokens and 389 output tokens over 5 calls, USD 0.043980 at USD 4 and USD 20
  per million tokens (`results/live_extract.json`). That is about 1,800 input tokens per advisory, above the
  1,200 that research.md R-12 assumed, and about 78 output tokens, below the 250 to 350 it assumed.
- **Refusals seen: none,** in the five extraction calls and in the SDK spike.
- **The request log matched the headers.** The service wrote one line per request with outcome `ok`,
  `attempts` 1 and the same token counts as the response headers. Latency was 1.5 to 1.8 seconds.
- **The SDK spike (T004) confirmed the three assumptions the client depends on.** `messages.parse` accepts
  effort `low` with `output_format`; the beta `parse` accepts `fallbacks="default"`; `max_tokens` caps thinking
  plus the reply. The results are in `specs/001-ai-engineer-path/verification.md` under AV-01, AV-02 and AV-09.
- **Offline suite:** 295 tests pass with no credential and no network, and lint is clean.
- **Server-side fallback is implemented for the extraction call and is off by default.** No refusal has
  triggered it, so a fallback model has never actually answered.

## What went wrong

Nothing failed in the live run. These are the faults and gaps met while building.

1. **FastAPI answered an unparseable body with its own 400.** A JSON body that is not valid UTF-8, or JSON
   nested too deeply, got `{"detail": ...}`. That is not an `ErrorBody`, and 400 is not in the published error
   table.
2. **The name of an unknown key could reach the repair prompt.** Pydantic puts the key name in the error
   location. The key is model output, which the untrusted document can steer, so the planned repair feedback
   ("field path and error type") would have carried it back to the model.
3. **The log line had no source for the model id (H-02).** A request rejected with 413 never reaches the
   route, so the route cannot supply it.
4. **The plan did not say what `attempts` counts or where a refusal's tokens go (H-03).** A refusal is a billed
   HTTP 200, and the cost of a refused item would have been lost.
5. **The SDK would look for a credential of its own** if `ClaudeClient` were built with no key.
6. **Two test files gave the model reply in different forms:** a plain dict in one, an `AdvisoryExtraction`
   instance in the other. Pydantic returns an instance unchecked by default.

Known gaps that are **not fixed**:

- **A reply lost to cut-off JSON is logged with zero tokens (plan risk R7).** When `parse()` raises, the SDK
  does not return the response, so its usage is lost. The log line and the usage headers undercount that
  request.
- **The same loss is wider than R7 says.** `parse()` also runs the schema's own validators, so a reply with a
  lower-case CVE id or an empty product comes back as `invalid_output` with zero usage, and the repair prompt
  gets the stop reason and no field paths.
- **A refusal with partial non-JSON text is reported as `invalid_output`.** `parse()` raises before the stop
  reason can be read, so the service makes its one repair call and does not return `model_refused`. The same
  may apply to a fallback reply. This comes from reading and exercising the SDK parser offline; no live
  refusal has shown it.
- **An unexpected exception during the model call is logged with zero attempts and zero tokens.** Only typed
  errors carry the counts. If it happens on the repair call, the billed first call is missing from the log.
- **`live_extract` undercounts a failed request.** An error response has no usage headers, so the tokens of a
  refused or failed request are in the service log and not in the script's total.
- **The framework's own 404 and 405 are not `ErrorBody` (H-05).** They keep FastAPI's default body. They carry
  `X-Request-Id` and leak nothing.
- **Building the real client once per process has no test.** It was checked by hand only.

## How it was found

- **Items 1 and 3 to 6** were found by the test-first tasks. T012 to T015 wrote the tests from the plan before
  any code existed, and each author listed the interface decisions the plan left open. The 400 was found when
  the T018 author exercised the middleware in a scratch app.
- **Item 2** was found by the T012 author while writing the test that no rejected value reaches the second
  call.
- **The SDK limits** were found by reading the installed SDK's parser and running it offline, in T015 and
  T019.
- **The lost counts of an unexpected exception** were found in T020: `tests/test_errors.py` produces that case
  but does not check its log line.
- **The cross-artifact analysis** of 2026-12-22 had already named H-02, H-03 and H-05 as open points, with a
  suggested handling for each.

## What the fix changed

1. **Unparseable bodies:** an `HTTPException` handler in `app.py` turns the 400 into 422 `invalid_request` as
   an `ErrorBody`, and passes every other status to FastAPI's default handler. Two tests were added: the
   non-UTF-8 body, and a chunked body over the limit with no `Content-Length`, which gets 413.
2. **Repair feedback:** `extraction.py` prints a path part only when it is a list index or a schema field
   name. Anything else is written `(unknown key)`. A test pins it.
3. **Model id (H-02):** `RequestContextMiddleware` takes the model id as a constructor argument.
   `create_app()` reads the settings once and passes the model id and the body limit to the two middlewares.
   Overriding `get_settings` afterwards changes neither.
4. **Attempts and refusals (H-03):** the failing call counts as an attempt. `ClaudeClient` raises
   `ModelRefused` with the usage of the refused reply, and `extract()` adds an error's own tokens to the totals
   of the earlier calls. Tests pin both.
5. **No key, no client:** the `ClaudeClient` constructor raises `NotConfigured`, and `get_model_client`
   builds the client only when the service is configured.
6. **Reply form:** `validate_reply()` accepts a dict or an instance and re-validates an instance from its
   fields.

The gaps listed as not fixed changed nothing in the code. Closing the two SDK limits means calling `create`
and parsing the reply in the service, which departs from the plan, so they are left for a decision.
