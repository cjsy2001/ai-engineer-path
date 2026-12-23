"""BodyLimitMiddleware on a minimal ASGI app: an oversize body gets 413 (FR-005, SC-005).

The middleware is driven through raw ASGI, so a test can send a missing or a false
Content-Length and can count how much of the body was read. It does not import app.py.
"""

import asyncio
import json

import pytest

from foundations import limits
from foundations.errors import MESSAGES
from foundations.schemas import ErrorBody

LIMIT = 100


class InnerApp:
    """Records each call and the whole body it received, then answers 200."""

    def __init__(self):
        self.calls = 0
        self.body = b""

    async def __call__(self, scope, receive, send):
        self.calls += 1
        if scope["type"] != "http":
            return
        more_body = True
        while more_body:
            message = await receive()
            self.body += message.get("body", b"")
            more_body = message.get("more_body", False)
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"ok"})


class Exchange:
    """One request: hands out the body in chunks and collects what is sent back."""

    def __init__(self, chunks):
        self._messages = [
            {"type": "http.request", "body": chunk, "more_body": index < len(chunks) - 1}
            for index, chunk in enumerate(chunks)
        ]
        self.receive_count = 0
        self.sent = []

    async def receive(self):
        self.receive_count += 1
        if self._messages:
            return self._messages.pop(0)
        return {"type": "http.disconnect"}

    async def send(self, message):
        self.sent.append(message)

    @property
    def status(self):
        return next(m["status"] for m in self.sent if m["type"] == "http.response.start")

    @property
    def body(self):
        return b"".join(m.get("body", b"") for m in self.sent if m["type"] == "http.response.body")

    @property
    def headers(self):
        start = next(m for m in self.sent if m["type"] == "http.response.start")
        return {name.decode().lower(): value.decode() for name, value in start["headers"]}


def http_scope(content_length=None, state=None):
    headers = [(b"content-type", b"application/json")]
    if content_length is not None:
        headers.append((b"content-length", str(content_length).encode()))
    scope = {
        "type": "http",
        "method": "POST",
        "path": "/v1/extract",
        "query_string": b"",
        "headers": headers,
    }
    if state is not None:
        scope["state"] = state
    return scope


def run(chunks, content_length=None, state=None):
    inner = InnerApp()
    exchange = Exchange(chunks)
    app = limits.BodyLimitMiddleware(inner, max_body_bytes=LIMIT)
    asyncio.run(app(http_scope(content_length, state), exchange.receive, exchange.send))
    return inner, exchange


def assert_too_large(inner, exchange, request_id=None):
    assert inner.calls == 0
    assert exchange.status == 413
    assert exchange.headers["content-type"].startswith("application/json")
    body = ErrorBody.model_validate(json.loads(exchange.body))
    assert body.error.code == "payload_too_large"
    assert body.error.message == MESSAGES["payload_too_large"]
    assert body.error.request_id
    if request_id is not None:
        assert body.error.request_id == request_id


OVERSIZE = [b"x" * 40] * 10


@pytest.mark.parametrize(
    "content_length",
    [400, None, 10],
    ids=["true-content-length", "missing-content-length", "false-content-length"],
)
def test_an_over_limit_body_gives_413_and_the_inner_app_is_not_called(content_length):
    inner, exchange = run(OVERSIZE, content_length)

    assert_too_large(inner, exchange)


def test_a_body_one_byte_over_the_limit_gives_413():
    inner, exchange = run([b"x" * (LIMIT + 1)])

    assert_too_large(inner, exchange)


def test_a_declared_length_above_the_limit_is_rejected_whatever_is_sent():
    inner, exchange = run([b"x"], content_length=LIMIT + 1)

    assert_too_large(inner, exchange)


@pytest.mark.parametrize("content_length", [None, 10], ids=["missing", "false"])
def test_reading_stops_once_the_body_passes_the_limit(content_length):
    _, exchange = run(OVERSIZE, content_length)

    # 40 + 40 + 40 passes 100 bytes at the third chunk of ten.
    assert exchange.receive_count == 3


@pytest.mark.parametrize("content_length", [LIMIT, None], ids=["declared", "undeclared"])
def test_a_body_at_the_limit_reaches_the_inner_app_whole(content_length):
    chunks = [b"a" * 60, b"b" * 40]

    inner, exchange = run(chunks, content_length)

    assert inner.calls == 1
    assert inner.body == b"".join(chunks)
    assert exchange.status == 200


def test_the_request_id_and_outcome_go_through_the_scope_state():
    state = {"request_id": "rid-from-state"}

    inner, exchange = run(OVERSIZE, state=state)

    assert_too_large(inner, exchange, request_id="rid-from-state")
    assert state["outcome"] == "payload_too_large"


def test_an_accepted_body_sets_no_outcome():
    state = {"request_id": "rid-from-state"}

    run([b"small"], state=state)

    assert "outcome" not in state


def test_alone_the_request_id_is_a_fixed_fallback():
    first = json.loads(run(OVERSIZE)[1].body)["error"]["request_id"]
    second = json.loads(run(OVERSIZE)[1].body)["error"]["request_id"]

    assert first and first == second


def test_a_non_http_scope_passes_through():
    inner = InnerApp()
    exchange = Exchange([])
    app = limits.BodyLimitMiddleware(inner, max_body_bytes=LIMIT)

    asyncio.run(app({"type": "lifespan"}, exchange.receive, exchange.send))

    assert inner.calls == 1
