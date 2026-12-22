"""T022: the live check of the running service (SC-003, NFR-004).

Start the service with `make run`, then in another terminal:

    uv run --env-file .env python -m exercises.live_extract

The service is at http://127.0.0.1:8000; set LIVE_EXTRACT_BASE_URL to use another address.
The script calls no model API itself. The service makes the model calls and reports their
tokens in response headers.

The advisories are data/advisories/*.txt in ascending order of file name (the GHSA id), and
the first 5 are posted. A sample the model refuses (422 `model_refused`) is recorded and the
next id takes its place (plan risk R3). Any other failure keeps its place and is not retried.

An error response carries no usage headers, so the tokens of a refused or failed request are
not in the totals or the cost. The service's log line has them.

It prints ids, statuses and counts only: never the key, a document or a response body.
Writes results/live_extract.json.

Exit codes: 0 when 5 of 5 are valid, 1 when fewer are, 2 when the service cannot be reached.
"""

import http.client
import json
import os
import sys
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path

from pydantic import ValidationError

from exercises import _common
from foundations.config import Settings
from foundations.schemas import ERROR_CODES, AdvisoryExtraction

ADVISORIES = _common.ROOT / "data" / "advisories"
BASE_URL_VARIABLE = "LIVE_EXTRACT_BASE_URL"
DEFAULT_BASE_URL = "http://127.0.0.1:8000"
SAMPLES = 5
TIMEOUT_SECONDS = 120.0

# (status, headers, body) of one request.
Response = tuple[int, Mapping[str, str], bytes]
Post = Callable[[str, str], Response]


@dataclass(frozen=True)
class Reply:
    """What is kept of one response. `error` is None only for a valid extraction."""

    status: int | None
    error: str | None
    input_tokens: int = 0
    output_tokens: int = 0
    calls: int = 0

    @property
    def valid(self) -> bool:
        return self.error is None


def _error_code(status: int, body: bytes) -> str:
    """The service's error code, or `http_<status>`: nothing else of a body is passed on."""
    try:
        code = json.loads(body)["error"]["code"]
    except (ValueError, KeyError, TypeError):
        code = None
    return code if code in ERROR_CODES else f"http_{status}"


def read_response(status: int, headers: Mapping[str, str], body: bytes) -> Reply:
    """Validate one response body and read its usage headers."""
    if status != 200:
        return Reply(status, _error_code(status, body))

    named = {name.lower(): value for name, value in headers.items()}
    try:
        usage = [int(named[f"x-{name}"]) for name in ("input-tokens", "output-tokens")]
        usage.append(int(named["x-model-calls"]))
    except (KeyError, ValueError):
        # Without them the cost would silently be too low.
        return Reply(status, "missing_usage_headers")

    try:
        AdvisoryExtraction.model_validate_json(body, strict=True)
    except ValidationError:
        return Reply(status, "invalid_body", *usage)
    return Reply(status, None, *usage)


def post_document(url: str, document: str) -> Response:
    """POST one document. An HTTP error status is returned, not raised."""
    request = urllib.request.Request(
        url,
        data=json.dumps({"document": document}).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    # No proxy: the service is local, and the environment may name one.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(request, timeout=TIMEOUT_SECONDS) as response:
            return response.status, response.headers, response.read()
    except urllib.error.HTTPError as error:
        with error:
            return error.code, error.headers, error.read()
    except urllib.error.URLError as error:
        if isinstance(error.reason, OSError):
            raise error.reason from None
        raise


def run(url: str, paths: list[Path], post: Post) -> list[tuple[str, Reply]]:
    """Post advisories in the given order until 5 that were not refused have been sent."""
    replies: list[tuple[str, Reply]] = []
    kept = 0
    for path in paths:
        if kept == SAMPLES:
            break
        document = path.read_text(encoding="utf-8")
        try:
            reply = read_response(*post(url, document))
        except TimeoutError:
            reply = Reply(None, "client_timeout")
        replies.append((path.stem, reply))
        if reply.error != "model_refused":
            kept += 1
        print(
            f"{path.stem}  status {reply.status or '-'}  {reply.error or 'valid'}  "
            f"input {reply.input_tokens}  output {reply.output_tokens}  calls {reply.calls}",
            flush=True,
        )
    return replies


def main(
    *,
    post: Post = post_document,
    advisories: Path = ADVISORIES,
    results_dir: Path = _common.RESULTS_DIR,
) -> int:
    model = Settings().model
    _common.price_for(model)  # An unpriced model stops here, before anything is spent.
    base_url = os.environ.get(BASE_URL_VARIABLE, "").strip() or DEFAULT_BASE_URL
    paths = sorted(advisories.glob("*.txt"), key=lambda path: path.name)

    try:
        replies = run(f"{base_url.rstrip('/')}/v1/extract", paths, post)
    except ConnectionRefusedError:
        print(f"Cannot connect to {base_url}. Start the service with `make run`.")
        return 2
    except (OSError, http.client.HTTPException) as error:
        print(f"The request to {base_url} failed ({type(error).__name__}). Is `make run` up?")
        return 2

    valid = sum(reply.valid for _, reply in replies)
    refused = [name for name, reply in replies if reply.error == "model_refused"]
    input_tokens = sum(reply.input_tokens for _, reply in replies)
    output_tokens = sum(reply.output_tokens for _, reply in replies)
    calls = sum(reply.calls for _, reply in replies)

    path = _common.write_result(
        "live_extract",
        model=model,
        variant="v2",
        metrics={
            "valid": valid,
            "attempted": len(replies),
            "refused": len(refused),
            "refused_ids": refused,
        },
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        calls=calls,
        results_dir=results_dir,
    )
    cost = _common.cost_usd(model, input_tokens, output_tokens, calls=calls)
    print(
        f"{valid} of {SAMPLES} valid; input {input_tokens} tokens, output {output_tokens} tokens, "
        f"{calls} model calls, cost USD {cost:.6f}"
    )
    print(f"wrote {path}")
    return 0 if valid == SAMPLES else 1


if __name__ == "__main__":
    sys.exit(main())
