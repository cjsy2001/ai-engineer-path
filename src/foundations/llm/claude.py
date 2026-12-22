"""The Claude implementation of `ModelClient`, through the official SDK.

The SDK's `max_retries` is the only retry. A repair after an unusable reply belongs to the
extraction service, not to this module.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import anthropic
from pydantic import BaseModel, ValidationError

from foundations.config import Settings
from foundations.errors import (
    ModelRefused,
    NotConfigured,
    UpstreamError,
    UpstreamRejected,
    UpstreamTimeout,
)
from foundations.llm.base import ModelReply, Usage

FALLBACK_BETA = "server-side-fallback-2026-07-01"


class ClaudeClient:
    """Calls the Claude API. Build one per process: it holds one SDK client."""

    def __init__(self, settings: Settings) -> None:
        if settings.anthropic_api_key is None:
            # Without this the SDK would look for a credential of its own.
            raise NotConfigured()
        self._settings = settings
        self._sdk = anthropic.Anthropic(
            api_key=settings.anthropic_api_key.get_secret_value(),
            timeout=settings.timeout_seconds,
            max_retries=settings.max_retries,
        )

    def extract(self, system: str, document: str, schema: type[BaseModel]) -> ModelReply:
        """Structured call. An unparseable reply comes back as `invalid_output`, not as an error."""
        arguments = self._arguments(system, document)
        try:
            with _service_errors():
                if self._settings.fallbacks == "default":
                    message = self._sdk.beta.messages.parse(
                        **arguments,
                        output_format=schema,
                        betas=[FALLBACK_BETA],
                        fallbacks="default",
                    )
                else:
                    message = self._sdk.messages.parse(**arguments, output_format=schema)
        except ValidationError:
            # The SDK raises this in place of the response, so the usage of the call is lost.
            return ModelReply(stop_reason="invalid_output")
        usage = _checked_usage(message)
        return ModelReply(
            stop_reason=message.stop_reason, parsed=message.parsed_output, usage=usage
        )

    def complete(self, system: str, user: str) -> ModelReply:
        """Plain-text call. It never uses the server-side fallback."""
        with _service_errors():
            message = self._sdk.messages.create(**self._arguments(system, user))
        usage = _checked_usage(message)
        text = "".join(block.text for block in message.content if block.type == "text")
        return ModelReply(stop_reason=message.stop_reason, text=text or None, usage=usage)

    def _arguments(self, system: str, content: str) -> dict[str, Any]:
        """The arguments every call shares."""
        return {
            "model": self._settings.model,
            "max_tokens": self._settings.max_tokens,
            "system": system,
            "messages": [{"role": "user", "content": content}],
            "output_config": {"effort": self._settings.effort},
        }


def _checked_usage(message: Any) -> Usage:
    """The usage of a reply. Raises `ModelRefused` for a refusal, before any content is read."""
    usage = Usage(
        input_tokens=message.usage.input_tokens,
        output_tokens=message.usage.output_tokens,
        model=message.model,
    )
    if message.stop_reason == "refusal":
        raise ModelRefused(
            input_tokens=usage.input_tokens, output_tokens=usage.output_tokens, attempts=1
        )
    return usage


@contextmanager
def _service_errors() -> Iterator[None]:
    """Translate the SDK's API errors, most specific first. Anything else passes through."""
    try:
        yield
    except anthropic.APITimeoutError as error:  # a subclass of APIConnectionError
        raise UpstreamTimeout(attempts=1) from error
    except (
        anthropic.AuthenticationError,
        anthropic.PermissionDeniedError,
        anthropic.NotFoundError,
        anthropic.BadRequestError,
    ) as error:
        raise UpstreamRejected(attempts=1) from error
    except (anthropic.APIConnectionError, anthropic.APIStatusError) as error:
        # APIStatusError covers the rate limit, 5xx and every status not named above.
        raise UpstreamError(attempts=1) from error
