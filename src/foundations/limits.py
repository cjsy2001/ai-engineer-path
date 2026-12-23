"""The request body size limit, applied before the route or the model runs.

A pure ASGI middleware, so it can stop reading a body part way. It shares the request id and
the outcome with the other layers through the scope's `state` only.
"""

from starlette.responses import Response
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from foundations.errors import error_body, status_for

_CODE = "payload_too_large"

# Used only when no outer layer has put a request id in the scope's state.
FALLBACK_REQUEST_ID = "unassigned"


class BodyLimitMiddleware:
    """Answers 413 to an HTTP request whose body is larger than `max_body_bytes`.

    The whole body is read before the inner app is called, so an oversize body never reaches it,
    whatever its Content-Length says. At most the limit plus one chunk is held in memory.
    """

    def __init__(self, app: ASGIApp, max_body_bytes: int) -> None:
        self.app = app
        self.max_body_bytes = max_body_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        if _declared_length(scope) > self.max_body_bytes:
            await _reject(scope, receive, send)
            return

        body = bytearray()
        replay: list[Message] = []
        more_body = True
        while more_body:
            message = await receive()
            if message["type"] == "http.disconnect":
                # The client left part way. more_body stays True on the replayed part, so the
                # inner app sees the disconnect and not a short body that looks complete.
                replay.append(message)
                break
            body += message.get("body", b"")
            if len(body) > self.max_body_bytes:
                await _reject(scope, receive, send)
                return
            more_body = message.get("more_body", False)
        replay.insert(0, {"type": "http.request", "body": bytes(body), "more_body": more_body})

        async def replay_receive() -> Message:
            # Once the buffer is handed over, the server's own receive reports the disconnect.
            return replay.pop(0) if replay else await receive()

        await self.app(scope, replay_receive, send)


def _declared_length(scope: Scope) -> int:
    """The Content-Length, or 0 when it is missing or not a number: reading then decides."""
    for name, value in scope["headers"]:
        if name.lower() == b"content-length":
            try:
                return int(value)
            except ValueError:
                return 0
    return 0


async def _reject(scope: Scope, receive: Receive, send: Send) -> None:
    state = scope.setdefault("state", {})
    state["outcome"] = _CODE
    body = error_body(_CODE, state.get("request_id", FALLBACK_REQUEST_ID))
    response = Response(
        body.model_dump_json(), status_code=status_for(_CODE), media_type="application/json"
    )
    await response(scope, receive, send)
