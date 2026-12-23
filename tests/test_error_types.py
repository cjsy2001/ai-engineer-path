"""Typed service errors: one fixed code, status and message per failure (FR-004, FR-006, FR-008)."""

import pytest

from foundations import errors
from foundations.schemas import ERROR_CODES, ErrorBody

EXPECTED = [
    (errors.NotConfigured, "not_configured", 503),
    (errors.SchemaValidationFailed, "schema_validation_failed", 502),
    (errors.ModelRefused, "model_refused", 422),
    (errors.UpstreamError, "upstream_error", 502),
    (errors.UpstreamRejected, "upstream_rejected", 502),
    (errors.UpstreamTimeout, "upstream_timeout", 504),
    (errors.PayloadTooLarge, "payload_too_large", 413),
    (errors.InvalidRequest, "invalid_request", 422),
    (errors.InternalError, "internal_error", 500),
]


@pytest.mark.parametrize(("cls", "code", "status"), EXPECTED)
def test_each_error_has_its_code_and_status(cls, code, status):
    error = cls()

    assert isinstance(error, errors.ServiceError)
    assert error.code == code
    assert error.status == status
    assert errors.status_for(code) == status


def test_every_published_code_has_exactly_one_error_class():
    assert sorted(code for _, code, _ in EXPECTED) == sorted(ERROR_CODES)
    assert len({cls for cls, _, _ in EXPECTED}) == len(ERROR_CODES)
    assert sorted(errors.MESSAGES) == sorted(ERROR_CODES)


def test_upstream_rejected_is_its_own_class():
    assert not issubclass(errors.UpstreamRejected, errors.UpstreamError)
    assert not issubclass(errors.UpstreamError, errors.UpstreamRejected)


@pytest.mark.parametrize(("cls", "code", "status"), EXPECTED)
def test_each_error_carries_usage_and_attempts_with_default_zero(cls, code, status):
    plain = cls()
    assert (plain.input_tokens, plain.output_tokens, plain.attempts) == (0, 0, 0)

    loaded = cls(input_tokens=120, output_tokens=45, attempts=2)
    assert (loaded.input_tokens, loaded.output_tokens, loaded.attempts) == (120, 45, 2)


@pytest.mark.parametrize(("cls", "code", "status"), EXPECTED)
def test_the_message_is_fixed_and_takes_no_caller_text(cls, code, status):
    error = cls()

    assert str(error) == errors.MESSAGES[code]
    assert error.message == errors.MESSAGES[code]
    with pytest.raises(TypeError):
        cls("text from an SDK exception")


@pytest.mark.parametrize("code", ERROR_CODES)
def test_error_body_is_built_from_a_code_and_a_request_id(code):
    body = errors.error_body(code, "rid-123")

    assert isinstance(body, ErrorBody)
    assert body.model_dump() == {
        "error": {"code": code, "message": errors.MESSAGES[code], "request_id": "rid-123"}
    }


def test_error_body_refuses_an_unknown_code():
    with pytest.raises(KeyError):
        errors.error_body("made_up", "rid-123")
