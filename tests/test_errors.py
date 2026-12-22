"""What a caller sees when a request fails: status, code and a fixed message (FR-008).

Every test goes through the app with a scripted model client, so no call leaves the machine.
"""

import pytest
from fastapi.testclient import TestClient

from foundations.app import create_app, get_model_client, get_settings
from foundations.config import Settings
from foundations.errors import (
    MESSAGES,
    ModelRefused,
    UpstreamError,
    UpstreamRejected,
    UpstreamTimeout,
)
from foundations.llm.base import ModelReply
from foundations.llm.fake import FakeClient

FAKE_KEY = "fake-fake-fake-marker"
MARKER_DOCUMENT = "MARKER-DOCUMENT advisory text"
# A reply with no parsed object fails validation.
INVALID_REPLY = ModelReply(stop_reason="end_turn", parsed=None)


@pytest.fixture(autouse=True)
def default_body_limit(monkeypatch):
    monkeypatch.delenv("FOUNDATIONS_MAX_BODY_BYTES", raising=False)


def post(script, *, body=None, configured=True):
    """Post one extraction request to an app whose model client follows `script`.

    The TestClient is the default one: an exception the app lets through fails the test.
    """
    fake = FakeClient(script)
    settings = Settings(ANTHROPIC_API_KEY=FAKE_KEY) if configured else Settings()
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_model_client] = lambda: fake if configured else None
    with TestClient(app) as client:
        response = client.post("/v1/extract", json=body or {"document": MARKER_DOCUMENT})
    return response, fake


def assert_error(response, status, code):
    """The body holds the code, the fixed message and the request id, and nothing else."""
    assert response.status_code == status
    request_id = response.headers["X-Request-Id"]
    assert request_id
    assert response.json() == {
        "error": {"code": code, "message": MESSAGES[code], "request_id": request_id}
    }


@pytest.mark.parametrize(
    ("error", "status", "code"),
    [
        (UpstreamTimeout, 504, "upstream_timeout"),
        (UpstreamError, 502, "upstream_error"),
        (UpstreamRejected, 502, "upstream_rejected"),
        (ModelRefused, 422, "model_refused"),
    ],
)
def test_a_client_error_maps_to_its_status_and_code(error, status, code):
    response, fake = post([error()])

    assert_error(response, status, code)
    assert fake.call_count == 1


def test_two_invalid_replies_give_502_schema_validation_failed():
    response, fake = post([INVALID_REPLY, INVALID_REPLY])

    assert_error(response, 502, "schema_validation_failed")
    assert fake.call_count == 2


def test_an_unexpected_exception_gives_500_internal_error_and_is_not_re_raised():
    response, fake = post([RuntimeError("boom")])

    assert_error(response, 500, "internal_error")
    assert fake.call_count == 1


def test_an_unexpected_exception_puts_only_its_type_name_on_stderr(capsys):
    response, _ = post([RuntimeError(f"EXCEPTION-MARKER {MARKER_DOCUMENT} {FAKE_KEY}")])

    captured = capsys.readouterr()
    assert response.status_code == 500
    assert "RuntimeError" in captured.err
    for marker in ("EXCEPTION-MARKER", "MARKER-DOCUMENT", FAKE_KEY):
        assert marker not in captured.err
        assert marker not in captured.out
        assert marker not in response.text


def test_an_oversize_body_gives_413_payload_too_large():
    response, fake = post([], body={"document": "a" * 70_000})

    assert_error(response, 413, "payload_too_large")
    assert fake.call_count == 0


def test_an_invalid_body_gives_422_and_echoes_none_of_the_input():
    response, fake = post([], body={"document": MARKER_DOCUMENT, "extra": "EXTRA-MARKER"})

    assert_error(response, 422, "invalid_request")
    assert "MARKER-DOCUMENT" not in response.text
    assert "EXTRA-MARKER" not in response.text
    assert fake.call_count == 0


def test_a_service_with_no_credential_gives_503_not_configured():
    response, _ = post([], configured=False)

    assert_error(response, 503, "not_configured")


def test_each_request_gets_its_own_request_id():
    first, _ = post([UpstreamError()])
    second, _ = post([UpstreamError()])

    assert first.headers["X-Request-Id"] != second.headers["X-Request-Id"]
