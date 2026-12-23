"""The request log line and the outermost layer of the service (FR-009).

`log_request()` takes named fields only, so no credential, document, prompt or reply can reach
the log through it. `RequestContextMiddleware` shares values with the inner layers only through
the request scope's state (data-model.md, Request state).
"""

import contextlib
import json
import sys
import time
import uuid

from starlette.datastructures import MutableHeaders
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from foundations.errors import error_body, status_for


def log_request(
    *,
    request_id: str,
    model: str,
    input_tokens: int,
    output_tokens: int,
    latency_ms: int,
    outcome: str,
    attempts: int,
) -> None:
    """Write one JSON line for one extraction request to stdout."""
    line = json.dumps(
        {
            "request_id": request_id,
            "model": model,
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "latency_ms": latency_ms,
            "outcome": outcome,
            "attempts": attempts,
        }
    )
    # sys.stdout is looked up here, not at import, so a replaced stream receives the line.
    sys.stdout.write(line + "\n")
    sys.stdout.flush()


class RequestContextMiddleware:
    """Request id, `X-Request-Id`, the last-resort 500 and the log line.

    A pure ASGI middleware, added as the outermost layer. It sends the 500 itself because a
    FastAPI handler for `Exception` would run outside it (research.md R-15). `model` is the
    model id for the log line: a request rejected before the route has no other source of it.
    """

    def __init__(self, app: ASGIApp, model: str) -> None:
        self.app = app
        self.model = model

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        started_at = time.perf_counter()
        request_id = uuid.uuid4().hex
        state = scope.setdefault("state", {})
        state["request_id"] = request_id
        status: int | None = None

        async def send_with_id(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                message.setdefault("headers", [])
                MutableHeaders(scope=message)["X-Request-Id"] = request_id
            await send(message)

        try:
            await self.app(scope, receive, send_with_id)
        except Exception as exc:
            # The type name only: an exception message can quote the document or the key.
            sys.stderr.write(f"{type(exc).__name__}\n")
            if status is None:
                state["outcome"] = "internal_error"
                body = error_body("internal_error", request_id)
                response = JSONResponse(
                    body.model_dump(mode="json"), status_code=status_for("internal_error")
                )
                # A failure to send must not escape: its traceback would carry `exc` with it.
                with contextlib.suppress(Exception):
                    await response(scope, receive, send_with_id)
            else:
                # Too late for a 500. Keep an outcome an inner layer already set.
                state.setdefault("outcome", "internal_error")
        finally:
            if scope["method"] == "POST" and scope["path"] == "/v1/extract":
                succeeded = status is not None and 200 <= status < 300
                log_request(
                    request_id=request_id,
                    model=self.model,
                    input_tokens=state.get("input_tokens", 0),
                    output_tokens=state.get("output_tokens", 0),
                    latency_ms=int((time.perf_counter() - started_at) * 1000),
                    outcome=state.get("outcome", "ok" if succeeded else "internal_error"),
                    attempts=state.get("attempts", 0),
                )
