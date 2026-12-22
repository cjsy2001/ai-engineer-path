"""The FastAPI application: `create_app()`, the routes and the dependency hooks.

The routes never call the SDK. They depend on `get_settings` and `get_model_client`, which
tests replace through `app.dependency_overrides`, so the suite runs with no network and no key.

Order of checks on `POST /v1/extract`, each before any model call: body size (limits.py), body
shape, then the credential. `RequestContextMiddleware` wraps them all. There is no handler for
`Exception`: FastAPI would run it outside that middleware, which sends the 500 itself.
"""

from threading import Lock
from typing import Annotated, Any, Literal

from fastapi import Depends, FastAPI, Request, Response
from fastapi.exception_handlers import http_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict
from starlette.exceptions import HTTPException

from foundations import __version__
from foundations.config import Settings
from foundations.errors import NotConfigured, ServiceError, error_body, status_for
from foundations.extraction import extract
from foundations.limits import BodyLimitMiddleware
from foundations.llm.base import ModelClient
from foundations.llm.claude import ClaudeClient
from foundations.logging import RequestContextMiddleware
from foundations.schemas import AdvisoryExtraction, ErrorBody, ExtractRequest


class Health(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["ok"]
    version: str


def _header(description: str, type_: str = "integer") -> dict[str, Any]:
    return {"description": description, "schema": {"type": type_}}


# The declared responses, as in specs/001-ai-engineer-path/contracts/openapi.yaml.
_REQUEST_ID_HEADER = {
    "X-Request-Id": _header("The request id. Present on every response, errors included.", "string")
}

_HEALTH_RESPONSES: dict[int | str, dict[str, Any]] = {
    200: {"description": "The service is up.", "headers": _REQUEST_ID_HEADER},
}

_ERROR_DESCRIPTIONS = {
    413: "The body is over the size limit. No model call was made.",
    422: (
        "The body is malformed (invalid_request), or the model declined the request "
        "(model_refused)."
    ),
    500: "An unexpected failure (internal_error). The message is fixed.",
    502: (
        "The model reply failed validation after one repair attempt (schema_validation_failed), "
        "or the provider failed or rejected the call (upstream_error, upstream_rejected)."
    ),
    503: "No model credential is configured (not_configured).",
    504: "The model call timed out (upstream_timeout).",
}

_EXTRACT_RESPONSES: dict[int | str, dict[str, Any]] = {
    200: {
        "description": "A validated extraction result.",
        "headers": {
            **_REQUEST_ID_HEADER,
            "X-Input-Tokens": _header("Input tokens summed over the model calls of this request."),
            "X-Output-Tokens": _header(
                "Output tokens summed over the model calls of this request."
            ),
            "X-Model-Calls": _header("Number of model calls made for this request (1 or 2)."),
        },
    },
    **{
        status: {"model": ErrorBody, "description": text, "headers": _REQUEST_ID_HEADER}
        for status, text in _ERROR_DESCRIPTIONS.items()
    },
}


def get_settings() -> Settings:
    """Settings from the process environment. Loads with no credential."""
    return Settings()


_claude_client: ClaudeClient | None = None
_claude_client_lock = Lock()


def get_model_client(
    settings: Annotated[Settings, Depends(get_settings)],
) -> ModelClient | None:
    """The model client the extraction route calls, or None when no credential is set.

    One `ClaudeClient` is built per process, on the first request that has a credential. The
    lock is there because FastAPI runs this function in a thread pool. The health route does
    not depend on this.
    """
    global _claude_client
    if not settings.configured:
        return None
    with _claude_client_lock:
        if _claude_client is None:
            _claude_client = ClaudeClient(settings)
    return _claude_client


def _error_response(
    request: Request,
    code: str,
    *,
    input_tokens: int = 0,
    output_tokens: int = 0,
    attempts: int = 0,
) -> JSONResponse:
    """The `ErrorBody` response for a code, with what the log line needs left in the state."""
    request.state.outcome = code
    request.state.input_tokens = input_tokens
    request.state.output_tokens = output_tokens
    request.state.attempts = attempts
    body = error_body(code, request.state.request_id)
    return JSONResponse(body.model_dump(mode="json"), status_code=status_for(code))


async def _on_service_error(request: Request, error: ServiceError) -> JSONResponse:
    return _error_response(
        request,
        error.code,
        input_tokens=error.input_tokens,
        output_tokens=error.output_tokens,
        attempts=error.attempts,
    )


async def _on_invalid_request(request: Request, error: RequestValidationError) -> JSONResponse:
    # Nothing from the error is used: its details quote the input.
    return _error_response(request, "invalid_request")


async def _on_http_exception(request: Request, error: HTTPException) -> Response:
    """Turn FastAPI's 400 for a body it cannot parse into `invalid_request`.

    That is a body that is not valid UTF-8, or JSON nested too deeply to decode. The service
    raises no `HTTPException` of its own, and every other one, such as the framework's 404 and
    405, keeps its default response.
    """
    if error.status_code == 400:
        return _error_response(request, "invalid_request")
    return await http_exception_handler(request, error)


def create_app() -> FastAPI:
    # The middlewares are built once, so the body limit and the model id of the log line are
    # read here and not through `get_settings`.
    settings = Settings()
    app = FastAPI(
        title="Foundations service",
        version=__version__,
        description="Local service that extracts structured fields from a security advisory.",
    )

    # The middleware added last is the outermost one.
    app.add_middleware(BodyLimitMiddleware, max_body_bytes=settings.max_body_bytes)
    app.add_middleware(RequestContextMiddleware, model=settings.model)

    app.add_exception_handler(ServiceError, _on_service_error)
    app.add_exception_handler(RequestValidationError, _on_invalid_request)
    app.add_exception_handler(HTTPException, _on_http_exception)

    @app.get("/healthz", summary="Health check. Calls no model.", responses=_HEALTH_RESPONSES)
    def healthz() -> Health:
        return Health(status="ok", version=__version__)

    @app.post(
        "/v1/extract",
        summary="Extract structured fields from one security advisory.",
        responses=_EXTRACT_RESPONSES,
    )
    def extract_advisory(
        body: ExtractRequest,
        request: Request,
        response: Response,
        client: Annotated[ModelClient | None, Depends(get_model_client)],
    ) -> AdvisoryExtraction:
        # Checked here, not in the dependency, so a malformed body is answered first.
        if client is None:
            raise NotConfigured()
        result = extract(body.document, client)

        request.state.outcome = "ok"
        request.state.input_tokens = result.input_tokens
        request.state.output_tokens = result.output_tokens
        request.state.attempts = result.attempts
        response.headers["X-Input-Tokens"] = str(result.input_tokens)
        response.headers["X-Output-Tokens"] = str(result.output_tokens)
        response.headers["X-Model-Calls"] = str(result.attempts)
        return result.advisory

    return app
