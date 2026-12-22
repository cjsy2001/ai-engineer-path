"""POST /v1/extract through the app: the contract and the order of checks (FR-003, FR-005, FR-006).

Every rejection happens before any model call, and no error body echoes the input.
"""

import json
from typing import Annotated

import pytest
from fastapi import Depends
from fastapi.testclient import TestClient

from foundations.app import create_app, get_model_client, get_settings
from foundations.config import Settings
from foundations.errors import MESSAGES
from foundations.llm.base import ModelReply, Usage
from foundations.llm.fake import FakeClient
from foundations.schemas import AdvisoryExtraction, ErrorBody

FAKE_KEY = "test-key-not-real"
MARKER = "marker-must-not-be-echoed"
DOCUMENT = "example-lib before 1.2.3 is affected by CVE-2024-12345. Severity: high."

VALID = {
    "product": "example-lib",
    "affected_versions": ["<1.2.3"],
    "severity": "high",
    "cve_ids": ["CVE-2024-12345"],
    "fix_version": "1.2.3",
}


def reply(parsed=VALID, input_tokens=100, output_tokens=20):
    return ModelReply(
        stop_reason="end_turn",
        parsed=parsed,
        usage=Usage(input_tokens=input_tokens, output_tokens=output_tokens, model="fake-model"),
    )


def make_client(fake, key=FAKE_KEY):
    settings = Settings(ANTHROPIC_API_KEY=key)

    # Like the real hook, hand out no client when there is no credential.
    def model_client(current: Annotated[Settings, Depends(get_settings)]):
        return fake if current.configured else None

    app = create_app()
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_model_client] = model_client
    return TestClient(app)


@pytest.fixture
def fake():
    return FakeClient([reply()])


@pytest.fixture
def client(fake):
    with make_client(fake) as test_client:
        yield test_client


def post_raw(client, content):
    return client.post("/v1/extract", content=content, headers={"content-type": "application/json"})


def assert_error(response, status, code):
    assert response.status_code == status
    body = ErrorBody.model_validate(response.json())
    assert body.error.code == code
    assert body.error.message == MESSAGES[code]
    assert body.error.request_id == response.headers["X-Request-Id"]


def test_a_valid_request_returns_the_extraction_as_the_whole_body(client, fake):
    response = client.post("/v1/extract", json={"document": DOCUMENT})

    assert response.status_code == 200
    assert response.json() == VALID
    AdvisoryExtraction.model_validate(response.json())
    assert fake.call_count == 1


def test_a_200_carries_the_request_id_and_the_usage_headers(client):
    response = client.post("/v1/extract", json={"document": DOCUMENT})

    assert response.headers["X-Request-Id"]
    assert response.headers["X-Input-Tokens"] == "100"
    assert response.headers["X-Output-Tokens"] == "20"
    assert response.headers["X-Model-Calls"] == "1"


def test_the_usage_headers_sum_the_repair_call():
    fake = FakeClient([reply(parsed=None), reply(input_tokens=130, output_tokens=25)])

    with make_client(fake) as client:
        response = client.post("/v1/extract", json={"document": DOCUMENT})

    assert response.status_code == 200
    assert response.headers["X-Input-Tokens"] == "230"
    assert response.headers["X-Output-Tokens"] == "45"
    assert response.headers["X-Model-Calls"] == "2"


def test_healthz_carries_a_request_id_that_differs_per_request(client):
    first = client.get("/healthz").headers["X-Request-Id"]
    second = client.get("/healthz").headers["X-Request-Id"]

    assert first and second and first != second


def test_no_key_gives_503_and_no_model_call():
    fake = FakeClient([])

    with make_client(fake, key=None) as client:
        response = client.post("/v1/extract", json={"document": DOCUMENT})

    assert_error(response, 503, "not_configured")
    assert fake.call_count == 0


def test_no_key_gives_503_with_the_real_dependency_hook():
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: Settings(ANTHROPIC_API_KEY=None)

    with TestClient(app) as client:
        response = client.post("/v1/extract", json={"document": DOCUMENT})

    assert_error(response, 503, "not_configured")


def test_a_malformed_body_is_answered_before_the_missing_key():
    with make_client(FakeClient([]), key=None) as client:
        response = client.post("/v1/extract", json={})

    assert_error(response, 422, "invalid_request")


@pytest.mark.parametrize("key", [FAKE_KEY, None], ids=["configured", "no-key"])
def test_an_over_limit_body_gives_413_and_no_model_call(key):
    fake = FakeClient([])

    with make_client(fake, key=key) as client:
        response = client.post("/v1/extract", json={"document": MARKER + "x" * 70_000})

    assert_error(response, 413, "payload_too_large")
    assert MARKER not in response.text
    assert fake.call_count == 0


def test_the_body_limit_is_read_from_the_environment(monkeypatch):
    monkeypatch.setenv("FOUNDATIONS_MAX_BODY_BYTES", "100")
    fake = FakeClient([])

    with make_client(fake) as client:
        response = client.post("/v1/extract", json={"document": "x" * 200})

    assert_error(response, 413, "payload_too_large")
    assert fake.call_count == 0


@pytest.mark.parametrize(
    "content",
    [
        pytest.param('{"document": "' + MARKER, id="malformed-json"),
        pytest.param(json.dumps({"text": MARKER}), id="missing-document"),
        pytest.param(json.dumps({"document": ""}), id="empty-document"),
        pytest.param(
            json.dumps({"document": MARKER + "x" * (60_001 - len(MARKER))}),
            id="60001-characters",
        ),
        pytest.param(json.dumps({"document": MARKER, "extra": MARKER}), id="extra-keys"),
    ],
)
def test_an_invalid_body_gives_422_with_no_echo_and_no_model_call(client, fake, content):
    response = post_raw(client, content)

    assert_error(response, 422, "invalid_request")
    assert MARKER not in response.text
    assert fake.call_count == 0


def test_a_body_that_is_not_utf8_gives_422_as_an_error_body(client, fake):
    response = post_raw(client, b'{"document": "' + MARKER.encode() + b'\xff"}')

    assert_error(response, 422, "invalid_request")
    assert MARKER not in response.text
    assert fake.call_count == 0


def test_a_chunked_body_over_the_limit_gives_413_as_an_error_body(client, fake):
    def chunks():
        yield b'{"document": "' + MARKER.encode()
        for _ in range(70):
            yield b"x" * 1_000
        yield b'"}'

    response = post_raw(client, chunks())

    assert "content-length" not in response.request.headers
    assert_error(response, 413, "payload_too_large")
    assert MARKER not in response.text
    assert fake.call_count == 0
