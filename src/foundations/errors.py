"""Typed service errors and their HTTP mapping.

Every failure the service reports is one of these. Each has a fixed code, status and message,
so no SDK message, stack trace or part of the request can reach a caller. The constructors take
numbers only, never text.
"""

from typing import ClassVar

from foundations.schemas import ERROR_CODES, ErrorBody, ErrorDetail

# Fixed text per code. Nothing is interpolated into these.
MESSAGES: dict[str, str] = {
    "payload_too_large": "The request body is larger than the configured limit.",
    "invalid_request": "The request body is not a valid extraction request.",
    "model_refused": "The model declined to process this document.",
    "not_configured": "No model credential is configured on this service.",
    "schema_validation_failed": (
        "The model reply did not match the schema, and the one repair attempt also failed."
    ),
    "upstream_error": "The model provider failed to answer the request.",
    "upstream_rejected": "The model provider rejected the request.",
    "upstream_timeout": "The model provider did not answer in time.",
    "internal_error": "The service failed to process the request.",
}

_STATUS: dict[str, int] = {
    "payload_too_large": 413,
    "invalid_request": 422,
    "model_refused": 422,
    "not_configured": 503,
    "schema_validation_failed": 502,
    "upstream_error": 502,
    "upstream_rejected": 502,
    "upstream_timeout": 504,
    "internal_error": 500,
}

assert set(MESSAGES) == set(_STATUS) == set(ERROR_CODES)


def status_for(code: str) -> int:
    """HTTP status of an error code."""
    return _STATUS[code]


def error_body(code: str, request_id: str) -> ErrorBody:
    """The response body for an error code. Raises KeyError for a code that is not published."""
    return ErrorBody(error=ErrorDetail(code=code, message=MESSAGES[code], request_id=request_id))


class ServiceError(Exception):
    """Base of the typed errors.

    An error raised after a model call carries the token counts and the number of model calls
    made so far, so the log line of a failed request still counts them.
    """

    code: ClassVar[str]

    def __init__(self, *, input_tokens: int = 0, output_tokens: int = 0, attempts: int = 0) -> None:
        super().__init__(MESSAGES[self.code])
        self.input_tokens = input_tokens
        self.output_tokens = output_tokens
        self.attempts = attempts

    @property
    def status(self) -> int:
        return _STATUS[self.code]

    @property
    def message(self) -> str:
        return MESSAGES[self.code]


class PayloadTooLarge(ServiceError):
    code = "payload_too_large"


class InvalidRequest(ServiceError):
    code = "invalid_request"


class ModelRefused(ServiceError):
    """The model declined the request (`stop_reason` is `refusal`)."""

    code = "model_refused"


class NotConfigured(ServiceError):
    code = "not_configured"


class SchemaValidationFailed(ServiceError):
    """The reply failed validation and the one repair attempt also failed."""

    code = "schema_validation_failed"


class UpstreamError(ServiceError):
    """Provider error, rate limit or network failure after the SDK's retries."""

    code = "upstream_error"


class UpstreamRejected(ServiceError):
    """The provider rejected the credential, the model name or the request."""

    code = "upstream_rejected"


class UpstreamTimeout(ServiceError):
    code = "upstream_timeout"


class InternalError(ServiceError):
    code = "internal_error"
