"""One log line per extraction request, for every outcome, with no key and no document (SC-006)."""

import json

import pytest
from fastapi.testclient import TestClient

from foundations.app import create_app, get_model_client, get_settings
from foundations.config import Settings
from foundations.errors import ModelRefused, UpstreamError, UpstreamTimeout
from foundations.llm.base import ModelReply, Usage
from foundations.llm.fake import FakeClient
from foundations.schemas import AdvisoryExtraction

FAKE_KEY = "fake-fake-fake-marker"
MODEL = "fake-model-for-log-test"
MARKER_DOCUMENT = "MARKER-DOCUMENT advisory text"
KEYS = {
    "request_id",
    "model",
    "input_tokens",
    "output_tokens",
    "latency_ms",
    "outcome",
    "attempts",
}

EXTRACTION = AdvisoryExtraction(
    product="example-package",
    affected_versions=["<2.4.1"],
    severity="high",
    cve_ids=["CVE-2024-12345"],
    fix_version="2.4.1",
)


def valid_reply(input_tokens, output_tokens):
    return ModelReply(
        stop_reason="end_turn",
        parsed=EXTRACTION,
        usage=Usage(input_tokens, output_tokens, MODEL),
    )


def invalid_reply(input_tokens, output_tokens):
    return ModelReply(
        stop_reason="end_turn",
        parsed=None,
        usage=Usage(input_tokens, output_tokens, MODEL),
    )


@pytest.fixture(autouse=True)
def environment(monkeypatch):
    # The middlewares are built with the app, so the model id is also set in the environment.
    monkeypatch.setenv("FOUNDATIONS_MODEL", MODEL)
    monkeypatch.delenv("FOUNDATIONS_MAX_BODY_BYTES", raising=False)


def make_app(client_dependency, *, configured=True):
    settings = Settings(ANTHROPIC_API_KEY=FAKE_KEY) if configured else Settings()
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_model_client] = client_dependency
    return app


def logged(capsys, app, body=None):
    """Post one request and return the response and the one line it wrote to stdout."""
    with TestClient(app) as client:
        capsys.readouterr()
        response = client.post("/v1/extract", json=body or {"document": MARKER_DOCUMENT})
        captured = capsys.readouterr()

    for marker in ("MARKER-DOCUMENT", FAKE_KEY):
        assert marker not in captured.out
        assert marker not in captured.err

    lines = captured.out.splitlines()
    assert len(lines) == 1
    line = json.loads(lines[0])
    assert set(line) == KEYS
    assert line["request_id"] == response.headers["X-Request-Id"]
    assert line["model"] == MODEL
    assert type(line["latency_ms"]) is int and line["latency_ms"] >= 0
    return response, line


def counts(line):
    return line["outcome"], line["input_tokens"], line["output_tokens"], line["attempts"]


def scripted(capsys, script, body=None):
    fake = FakeClient(script)
    return logged(capsys, make_app(lambda: fake), body)


def test_a_200_logs_ok_with_the_tokens_of_the_call(capsys):
    response, line = scripted(capsys, [valid_reply(100, 10)])

    assert response.status_code == 200
    assert counts(line) == ("ok", 100, 10, 1)


def test_a_repaired_200_logs_the_summed_tokens_of_both_calls(capsys):
    response, line = scripted(capsys, [invalid_reply(100, 10), valid_reply(120, 20)])

    assert response.status_code == 200
    assert counts(line) == ("ok", 220, 30, 2)


def test_a_502_after_two_billed_calls_logs_their_summed_tokens(capsys):
    response, line = scripted(capsys, [invalid_reply(100, 10), invalid_reply(120, 20)])

    assert response.status_code == 502
    assert counts(line) == ("schema_validation_failed", 220, 30, 2)


def test_a_failing_repair_call_counts_as_an_attempt(capsys):
    response, line = scripted(capsys, [invalid_reply(100, 10), UpstreamError()])

    assert response.status_code == 502
    assert counts(line) == ("upstream_error", 100, 10, 2)


def test_a_timeout_on_the_first_call_logs_one_attempt_and_no_tokens(capsys):
    response, line = scripted(capsys, [UpstreamTimeout()])

    assert response.status_code == 504
    assert counts(line) == ("upstream_timeout", 0, 0, 1)


def test_a_refusal_logs_the_usage_of_the_refused_reply(capsys):
    response, line = scripted(capsys, [ModelRefused(input_tokens=30, output_tokens=2)])

    assert response.status_code == 422
    assert counts(line) == ("model_refused", 30, 2, 1)


def test_a_413_logs_no_attempt(capsys):
    response, line = scripted(capsys, [], body={"document": MARKER_DOCUMENT + "a" * 70_000})

    assert response.status_code == 413
    assert counts(line) == ("payload_too_large", 0, 0, 0)


def test_a_422_for_an_invalid_body_logs_no_attempt(capsys):
    response, line = scripted(capsys, [], body={"document": MARKER_DOCUMENT, "extra": 1})

    assert response.status_code == 422
    assert counts(line) == ("invalid_request", 0, 0, 0)


def test_a_503_logs_no_attempt(capsys):
    response, line = logged(capsys, make_app(lambda: None, configured=False))

    assert response.status_code == 503
    assert counts(line) == ("not_configured", 0, 0, 0)


def test_a_500_before_any_model_call_logs_internal_error(capsys):
    def broken_client():
        raise RuntimeError(f"{MARKER_DOCUMENT} {FAKE_KEY}")

    response, line = logged(capsys, make_app(broken_client))

    assert response.status_code == 500
    assert counts(line) == ("internal_error", 0, 0, 0)


def test_healthz_writes_no_log_line(capsys):
    with TestClient(make_app(lambda: None)) as client:
        capsys.readouterr()
        client.get("/healthz")

    assert capsys.readouterr().out == ""
