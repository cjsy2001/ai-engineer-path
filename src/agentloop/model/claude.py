"""The Claude implementation of `AgentModel`, on the Messages API through the official SDK.

One attempt per call: the SDK's retry is off (`max_retries=0`) because the loop owns the retry,
so its attempts are bounded once, visible in the trace and testable with the fake (research.md
R-05). The call shapes were confirmed live by the spike (verification.md, AV-01 to AV-04, AV-08).
"""

import anthropic

from agentloop.config import AgentSettings
from agentloop.errors import NotConfigured, PermanentModelError, TransientModelError
from agentloop.model.base import ModelTurn, ToolCall, TurnUsage


class ClaudeAgentModel:
    """Calls the Claude API. Build one per process: it holds one SDK client."""

    def __init__(self, settings: AgentSettings) -> None:
        if settings.anthropic_api_key is None:
            # Without this the SDK would look for a credential of its own.
            raise NotConfigured("ANTHROPIC_API_KEY is not set")
        self._settings = settings
        # What the run record of a trace names as the model.
        self.name = settings.model
        self._sdk = anthropic.Anthropic(
            api_key=settings.anthropic_api_key.get_secret_value(),
            timeout=settings.model_timeout_seconds,
            max_retries=0,
        )

    def respond(self, system: str, messages: list[dict], tools: list[dict]) -> ModelTurn:
        """Send one request and translate the reply. It decides nothing about the run.

        No `tool_choice` (the forced forms are rejected on this model), no `thinking` and no
        sampling parameter are sent; `output_config.effort` is the only control (R-02, R-04).
        """
        try:
            message = self._sdk.messages.create(
                model=self._settings.model,
                max_tokens=self._settings.max_tokens,
                system=system,
                messages=messages,
                tools=tools,
                output_config={"effort": self._settings.effort},
            )
        except anthropic.APIError as error:
            raise _model_error(error) from error

        blocks = message.content
        usage = message.usage
        return ModelTurn(
            stop_reason=message.stop_reason,
            # The content object itself: the loop appends it unchanged, thinking blocks included.
            content=blocks,
            tool_calls=tuple(
                ToolCall(id=block.id, name=block.name, input=block.input)
                for block in blocks
                if block.type == "tool_use"
            ),
            text="".join(block.text for block in blocks if block.type == "text"),
            usage=TurnUsage(
                input_tokens=usage.input_tokens
                + (usage.cache_creation_input_tokens or 0)
                + (usage.cache_read_input_tokens or 0),
                output_tokens=usage.output_tokens,
            ),
        )


def _model_error(error: anthropic.APIError) -> TransientModelError | PermanentModelError:
    """Map an SDK error to the loop's two kinds, keeping the class name and the status only.

    The SDK's own message is left out: it can quote the request. Transient (A-006): a timeout,
    a connection error, a rate limit and every status of 500 or above. Every other status is
    permanent, and so is an API error with no status, such as a response that fails to parse.
    """
    name = type(error).__name__
    if isinstance(error, anthropic.APIStatusError):
        detail = f"{name} ({error.status_code})"
        if isinstance(error, anthropic.RateLimitError | anthropic.InternalServerError):
            return TransientModelError(detail)
        return PermanentModelError(detail)
    if isinstance(error, anthropic.APIConnectionError):  # includes APITimeoutError
        return TransientModelError(name)
    return PermanentModelError(name)
