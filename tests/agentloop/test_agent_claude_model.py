"""ClaudeAgentModel: the request it sends, the turn it returns and the SDK error mapping.

(FR-011, FR-023, research.md R-02 to R-05.) The SDK's `messages.create` is patched on its
resource class, so no request is made. The replies are real SDK objects.
"""

import anthropic
import httpx2
import pytest
from anthropic.resources.beta.messages import Messages as BetaMessages
from anthropic.resources.messages import Messages
from anthropic.types import Message, TextBlock, ThinkingBlock, ToolUseBlock
from anthropic.types import Usage as SdkUsage

from agentloop.config import AgentSettings
from agentloop.errors import NotConfigured, PermanentModelError, TransientModelError
from agentloop.model import claude
from agentloop.model.base import AgentModel, ModelTurn, ToolCall, TurnUsage

PLACEHOLDER_KEY = "placeholder-key-not-a-real-credential"
MODEL = "claude-opus-5-6"
SYSTEM = "You triage advisories."
TOOLS = [
    {
        "name": "read_file",
        "description": "Read one advisory file.",
        "input_schema": {
            "type": "object",
            "properties": {"path": {"type": "string"}},
            "required": ["path"],
            "additionalProperties": False,
        },
    }
]
SDK_DETAIL = "sdk-message-that-must-not-be-copied"

TRANSIENT = [
    (anthropic.RateLimitError, 429),
    (anthropic.InternalServerError, 500),
    (anthropic.ServiceUnavailableError, 503),
    (anthropic.DeadlineExceededError, 504),
    (anthropic.OverloadedError, 529),
]
PERMANENT = [
    (anthropic.BadRequestError, 400),
    (anthropic.AuthenticationError, 401),
    (anthropic.PermissionDeniedError, 403),
    (anthropic.NotFoundError, 404),
    (anthropic.ConflictError, 409),
    (anthropic.UnprocessableEntityError, 422),
]


def text_block(text):
    return TextBlock(type="text", text=text)


def thinking_block():
    return ThinkingBlock(type="thinking", thinking="", signature="test-signature")


def tool_use_block(call_id, name, arguments):
    return ToolUseBlock(type="tool_use", id=call_id, name=name, input=arguments)


def sdk_message(content, stop_reason="end_turn", usage=None):
    return Message(
        id="msg_test",
        type="message",
        role="assistant",
        model=MODEL,
        content=content,
        stop_reason=stop_reason,
        stop_sequence=None,
        usage=usage or SdkUsage(input_tokens=111, output_tokens=22),
    )


class FakeSdk:
    """Stands in for the SDK's `messages.create`.

    `reply` is the message the next call returns, `error` an exception it raises instead.
    """

    def __init__(self):
        self.reply = sdk_message([text_block("done")])
        self.error = None
        self.calls = []  # keyword arguments of each call
        self.built = []  # (client instance, constructor keyword arguments)

    def create(self, **kwargs):
        self.calls.append(kwargs)
        if self.error is not None:
            raise self.error
        return self.reply


@pytest.fixture
def sdk(monkeypatch):
    fake = FakeSdk()
    real_init = anthropic.Anthropic.__init__

    def recording_init(client, **kwargs):
        fake.built.append((client, kwargs))
        real_init(client, **kwargs)

    def not_allowed(resource, **kwargs):
        raise AssertionError("the loop uses messages.create only")

    monkeypatch.setattr(anthropic.Anthropic, "__init__", recording_init)
    monkeypatch.setattr(Messages, "create", lambda resource, **kwargs: fake.create(**kwargs))
    monkeypatch.setattr(Messages, "parse", not_allowed)
    monkeypatch.setattr(BetaMessages, "create", not_allowed)
    monkeypatch.setattr(BetaMessages, "parse", not_allowed)
    return fake


def make_settings(monkeypatch, **environment):
    """Settings with a placeholder key, which is then removed from the environment again.

    The SDK therefore cannot find a key by itself: it has to be passed to the constructor.
    """
    monkeypatch.setenv("ANTHROPIC_API_KEY", PLACEHOLDER_KEY)
    for name, value in environment.items():
        monkeypatch.setenv(name, value)
    settings = AgentSettings()
    monkeypatch.delenv("ANTHROPIC_API_KEY")
    return settings


@pytest.fixture
def model(sdk, monkeypatch):
    return claude.ClaudeAgentModel(make_settings(monkeypatch))


def conversation():
    return [{"role": "user", "content": "Which version fixes GHSA-479r-gv45-rqj9?"}]


def request():
    return httpx2.Request("POST", "https://api.anthropic.com/v1/messages")


def status_error(error_class, status):
    response = httpx2.Response(status, request=request())
    return error_class(SDK_DETAIL, response=response, body=None)


# --- construction ---


def test_it_satisfies_the_model_interface(model):
    assert isinstance(model, AgentModel)


def test_it_is_named_after_the_configured_model(model, monkeypatch):
    assert model.name == make_settings(monkeypatch).model


def test_no_key_raises_not_configured_and_builds_no_sdk_client(sdk):
    with pytest.raises(NotConfigured):
        claude.ClaudeAgentModel(AgentSettings())

    assert sdk.built == []


def test_the_sdk_client_gets_the_key_the_timeout_and_no_retry(sdk, monkeypatch):
    settings = make_settings(monkeypatch, AGENT_MODEL_TIMEOUT_SECONDS="12.5")

    claude.ClaudeAgentModel(settings)

    assert len(sdk.built) == 1
    sdk_client, kwargs = sdk.built[0]
    assert kwargs["max_retries"] == 0
    assert kwargs["timeout"] == 12.5
    assert sdk_client.api_key == PLACEHOLDER_KEY
    assert sdk_client.max_retries == 0
    assert sdk_client.timeout == 12.5


def test_one_sdk_client_serves_every_call(sdk, model):
    model.respond(SYSTEM, conversation(), TOOLS)
    model.respond(SYSTEM, conversation(), TOOLS)

    assert len(sdk.built) == 1
    assert len(sdk.calls) == 2


def test_the_key_is_not_in_the_repr_of_the_model(model):
    assert PLACEHOLDER_KEY not in repr(model)
    assert PLACEHOLDER_KEY not in repr(vars(model).get("_settings"))


# --- the request ---


def test_the_request_holds_exactly_the_planned_arguments(sdk, monkeypatch):
    settings = make_settings(
        monkeypatch,
        AGENT_MODEL="claude-haiku-5-5",
        AGENT_MAX_TOKENS="2000",
        AGENT_EFFORT="medium",
    )
    messages = conversation()

    claude.ClaudeAgentModel(settings).respond(SYSTEM, messages, TOOLS)

    assert sdk.calls == [
        {
            "model": "claude-haiku-5-5",
            "max_tokens": 2000,
            "system": SYSTEM,
            "messages": messages,
            "tools": TOOLS,
            "output_config": {"effort": "medium"},
        }
    ]


@pytest.mark.parametrize(
    "argument",
    ["tool_choice", "thinking", "temperature", "top_p", "top_k", "stream", "betas", "fallbacks"],
)
def test_the_request_never_sends(sdk, model, argument):
    # tool_choice: the forced forms are a 400 on this model (R-02). thinking and sampling
    # parameters: a 400 (R-04). No server-side fallback (R-03).
    model.respond(SYSTEM, conversation(), TOOLS)

    assert argument not in sdk.calls[0]


def test_tools_are_not_marked_strict(sdk, model):
    # The loop validates every call itself, so a live run exercises that validation (R-02).
    model.respond(SYSTEM, conversation(), TOOLS)

    assert all("strict" not in tool for tool in sdk.calls[0]["tools"])


def test_the_conversation_is_sent_as_given_and_not_changed(sdk, model):
    messages = conversation()
    before = [dict(message) for message in messages]

    model.respond(SYSTEM, messages, TOOLS)

    assert sdk.calls[0]["messages"] == before
    assert messages == before


# --- the turn ---


def test_an_answer_becomes_a_turn_with_text_and_no_calls(sdk, model):
    sdk.reply = sdk_message([thinking_block(), text_block("The fix is 2.4.1.")])

    turn = model.respond(SYSTEM, conversation(), TOOLS)

    assert isinstance(turn, ModelTurn)
    assert turn.stop_reason == "end_turn"
    assert turn.text == "The fix is 2.4.1."
    assert turn.tool_calls == ()
    assert turn.usage == TurnUsage(input_tokens=111, output_tokens=22)


def test_text_blocks_are_joined_in_order(sdk, model):
    sdk.reply = sdk_message([text_block("The fix "), thinking_block(), text_block("is 2.4.1.")])

    assert model.respond(SYSTEM, conversation(), TOOLS).text == "The fix is 2.4.1."


def test_a_reply_with_no_text_block_has_empty_text(sdk, model):
    sdk.reply = sdk_message([thinking_block()])

    assert model.respond(SYSTEM, conversation(), TOOLS).text == ""


def test_tool_use_blocks_become_tool_calls_in_order(sdk, model):
    sdk.reply = sdk_message(
        [
            thinking_block(),
            text_block("Looking it up."),
            tool_use_block("toolu_1", "read_file", {"path": "GHSA-479r-gv45-rqj9.txt"}),
            tool_use_block("toolu_2", "compare_versions", {"a": "2.4.0", "b": "2.4.1"}),
        ],
        stop_reason="tool_use",
    )

    turn = model.respond(SYSTEM, conversation(), TOOLS)

    assert turn.stop_reason == "tool_use"
    assert turn.tool_calls == (
        ToolCall("toolu_1", "read_file", {"path": "GHSA-479r-gv45-rqj9.txt"}),
        ToolCall("toolu_2", "compare_versions", {"a": "2.4.0", "b": "2.4.1"}),
    )
    assert turn.text == "Looking it up."


def test_content_is_the_reply_content_object_itself(sdk, model):
    # The loop appends it unchanged, thinking blocks included (R-04). A copy or a filtered
    # list would be a changed prefix on the next request.
    sdk.reply = sdk_message(
        [thinking_block(), tool_use_block("toolu_1", "read_file", {"path": "x.txt"})],
        stop_reason="tool_use",
    )

    turn = model.respond(SYSTEM, conversation(), TOOLS)

    assert turn.content is sdk.reply.content
    assert [block.type for block in turn.content] == ["thinking", "tool_use"]


@pytest.mark.parametrize(
    "stop_reason",
    ["refusal", "max_tokens", "pause_turn", "stop_sequence", "model_context_window_exceeded"],
)
def test_every_other_stop_reason_is_passed_on_unchanged_and_raises_nothing(sdk, model, stop_reason):
    # Which of them ends the run, and how, is the loop's decision (R-03).
    sdk.reply = sdk_message([], stop_reason=stop_reason)

    turn = model.respond(SYSTEM, conversation(), TOOLS)

    assert turn.stop_reason == stop_reason
    assert turn.text == ""
    assert turn.tool_calls == ()


def test_usage_sums_the_cache_fields_into_input_tokens(sdk, model):
    sdk.reply = sdk_message(
        [text_block("done")],
        usage=SdkUsage(
            input_tokens=100,
            output_tokens=20,
            cache_creation_input_tokens=30,
            cache_read_input_tokens=50,
        ),
    )

    assert model.respond(SYSTEM, conversation(), TOOLS).usage == TurnUsage(180, 20)


def test_usage_treats_absent_cache_fields_as_zero(sdk, model):
    sdk.reply = sdk_message(
        [text_block("done")],
        usage=SdkUsage(
            input_tokens=100,
            output_tokens=20,
            cache_creation_input_tokens=None,
            cache_read_input_tokens=None,
        ),
    )

    assert model.respond(SYSTEM, conversation(), TOOLS).usage == TurnUsage(100, 20)


# --- errors (research.md R-05) ---


@pytest.mark.parametrize(("error_class", "status"), TRANSIENT)
def test_a_retryable_status_is_a_transient_model_error(sdk, model, error_class, status):
    sdk.error = status_error(error_class, status)

    with pytest.raises(TransientModelError) as raised:
        model.respond(SYSTEM, conversation(), TOOLS)

    assert str(raised.value) == f"{error_class.__name__} ({status})"


def test_a_timeout_is_a_transient_model_error(sdk, model):
    sdk.error = anthropic.APITimeoutError(request=request())

    with pytest.raises(TransientModelError) as raised:
        model.respond(SYSTEM, conversation(), TOOLS)

    # A subclass of APIConnectionError: the name of the more specific class is kept.
    assert str(raised.value) == "APITimeoutError"


def test_a_connection_error_is_a_transient_model_error(sdk, model):
    sdk.error = anthropic.APIConnectionError(message=SDK_DETAIL, request=request())

    with pytest.raises(TransientModelError) as raised:
        model.respond(SYSTEM, conversation(), TOOLS)

    assert str(raised.value) == "APIConnectionError"


@pytest.mark.parametrize(("error_class", "status"), PERMANENT)
def test_a_rejected_request_is_a_permanent_model_error(sdk, model, error_class, status):
    sdk.error = status_error(error_class, status)

    with pytest.raises(PermanentModelError) as raised:
        model.respond(SYSTEM, conversation(), TOOLS)

    assert str(raised.value) == f"{error_class.__name__} ({status})"


def test_a_status_with_no_class_of_its_own_is_permanent(sdk, model):
    sdk.error = status_error(anthropic.APIStatusError, 418)

    with pytest.raises(PermanentModelError) as raised:
        model.respond(SYSTEM, conversation(), TOOLS)

    assert str(raised.value) == "APIStatusError (418)"


@pytest.mark.parametrize(
    "error",
    [
        status_error(anthropic.RateLimitError, 429),
        status_error(anthropic.BadRequestError, 400),
        anthropic.APIConnectionError(message=SDK_DETAIL, request=request()),
    ],
)
def test_a_model_error_carries_the_class_name_and_status_only(sdk, model, error):
    sdk.error = error

    with pytest.raises((TransientModelError, PermanentModelError)) as raised:
        model.respond(SYSTEM, conversation(), TOOLS)

    assert SDK_DETAIL not in str(raised.value)
    assert PLACEHOLDER_KEY not in str(raised.value)
    assert raised.value.args == (str(raised.value),)


def test_the_model_makes_one_attempt_and_leaves_the_retry_to_the_loop(sdk, model):
    sdk.error = status_error(anthropic.OverloadedError, 529)

    with pytest.raises(TransientModelError):
        model.respond(SYSTEM, conversation(), TOOLS)

    assert len(sdk.calls) == 1


def test_an_error_that_is_not_from_the_api_passes_through(sdk, model):
    # A bug is not a model failure: it must reach the caller as it is.
    sdk.error = KeyError("bug")

    with pytest.raises(KeyError):
        model.respond(SYSTEM, conversation(), TOOLS)
