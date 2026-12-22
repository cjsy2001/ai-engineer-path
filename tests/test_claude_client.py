"""ClaudeClient: the call shape, stop reasons and the SDK error mapping (FR-007, FR-008).

The SDK's `parse` and `create` are patched on their resource classes, so no request is made.
The replies are real SDK objects, and `parse` runs the SDK's own parser on them, so cut-off
JSON raises the same `pydantic.ValidationError` as in a live call.
"""

import anthropic
import httpx2
import pytest
from anthropic.lib._parse._response import parse_beta_response, parse_response
from anthropic.resources.beta.messages import Messages as BetaMessages
from anthropic.resources.messages import Messages
from anthropic.types import Message, TextBlock, ThinkingBlock
from anthropic.types import Usage as SdkUsage
from anthropic.types.beta import BetaMessage

from foundations.config import Settings
from foundations.errors import (
    ModelRefused,
    NotConfigured,
    UpstreamError,
    UpstreamRejected,
    UpstreamTimeout,
)
from foundations.llm import claude
from foundations.llm.base import ModelClient, Usage
from foundations.schemas import AdvisoryExtraction

PLACEHOLDER_KEY = "placeholder-key-not-a-real-credential"
MODEL = "claude-opus-5-6"
SYSTEM = "system prompt"
DOCUMENT = "<document>\nan advisory\n</document>"
USER = "a question"
SAMPLING_PARAMETERS = {"temperature", "top_p", "top_k"}
METHODS = ["extract", "complete"]

PARSED = AdvisoryExtraction(
    product="example-lib",
    affected_versions=["<1.2.3"],
    severity="high",
    cve_ids=["CVE-2024-12345"],
    fix_version="1.2.3",
)


def text_block(text):
    return TextBlock(type="text", text=text)


def thinking_block():
    return ThinkingBlock(type="thinking", thinking="", signature="test-signature")


def sdk_message(content, stop_reason="end_turn", tokens=(111, 22), model=MODEL):
    return Message(
        id="msg_test",
        type="message",
        role="assistant",
        model=model,
        content=content,
        stop_reason=stop_reason,
        stop_sequence=None,
        usage=SdkUsage(input_tokens=tokens[0], output_tokens=tokens[1]),
    )


class FakeSdk:
    """Stands in for the SDK's `messages.parse` and `messages.create`.

    `reply` is the message the next call returns, `error` an exception it raises instead.
    """

    def __init__(self):
        self.reply = sdk_message([text_block(PARSED.model_dump_json())])
        self.error = None
        self.calls = []  # (method name, keyword arguments)
        self.built = []  # (client instance, constructor keyword arguments)

    def parse(self, **kwargs):
        self._record("parse", kwargs)
        return parse_response(response=self.reply, output_format=kwargs["output_format"])

    def create(self, **kwargs):
        self._record("create", kwargs)
        return self.reply

    def _record(self, method, kwargs):
        self.calls.append((method, kwargs))
        if self.error is not None:
            raise self.error


@pytest.fixture
def sdk(monkeypatch):
    fake = FakeSdk()
    real_init = anthropic.Anthropic.__init__

    def recording_init(client, **kwargs):
        fake.built.append((client, kwargs))
        real_init(client, **kwargs)

    def beta_call(resource, **kwargs):
        raise AssertionError("the beta API must not be called while fallbacks are off")

    monkeypatch.setattr(anthropic.Anthropic, "__init__", recording_init)
    monkeypatch.setattr(Messages, "parse", lambda resource, **kwargs: fake.parse(**kwargs))
    monkeypatch.setattr(Messages, "create", lambda resource, **kwargs: fake.create(**kwargs))
    monkeypatch.setattr(BetaMessages, "parse", beta_call)
    monkeypatch.setattr(BetaMessages, "create", beta_call)
    return fake


def make_settings(monkeypatch, **environment):
    """Settings with a placeholder key, which is then removed from the environment again.

    The SDK therefore cannot find a key by itself: it has to be passed to the constructor.
    """
    monkeypatch.setenv("ANTHROPIC_API_KEY", PLACEHOLDER_KEY)
    for name, value in environment.items():
        monkeypatch.setenv(name, value)
    settings = Settings()
    monkeypatch.delenv("ANTHROPIC_API_KEY")
    return settings


@pytest.fixture
def client(sdk, monkeypatch):
    return claude.ClaudeClient(make_settings(monkeypatch))


def call(client, method):
    if method == "extract":
        return client.extract(SYSTEM, DOCUMENT, AdvisoryExtraction)
    return client.complete(SYSTEM, USER)


def request():
    return httpx2.Request("POST", "https://api.anthropic.com/v1/messages")


def status_error(error_class, status):
    response = httpx2.Response(status, request=request())
    return error_class("sdk message text", response=response, body=None)


def test_claude_client_satisfies_the_protocol(client):
    assert isinstance(client, ModelClient)


def test_one_sdk_client_is_built_from_the_settings_with_the_key_passed_explicitly(sdk, monkeypatch):
    settings = make_settings(
        monkeypatch, FOUNDATIONS_TIMEOUT_SECONDS="12.5", FOUNDATIONS_MAX_RETRIES="4"
    )

    client = claude.ClaudeClient(settings)
    call(client, "extract")
    sdk.reply = sdk_message([text_block("an answer")])
    call(client, "complete")

    assert len(sdk.built) == 1
    sdk_client, kwargs = sdk.built[0]
    assert kwargs["api_key"] == PLACEHOLDER_KEY
    assert kwargs["timeout"] == 12.5
    assert kwargs["max_retries"] == 4
    assert sdk_client.api_key == PLACEHOLDER_KEY
    assert sdk_client.timeout == 12.5
    assert sdk_client.max_retries == 4


def test_extract_calls_parse_with_the_planned_arguments(sdk, client):
    call(client, "extract")

    [(method, kwargs)] = sdk.calls
    assert method == "parse"
    assert kwargs["model"] == MODEL
    assert kwargs["max_tokens"] == 16_000
    assert kwargs["system"] == SYSTEM
    assert kwargs["messages"] == [{"role": "user", "content": DOCUMENT}]
    assert kwargs["output_format"] is AdvisoryExtraction
    assert kwargs["output_config"] == {"effort": "low"}


def test_complete_calls_create_with_no_output_format(sdk, client):
    sdk.reply = sdk_message([text_block("an answer")])

    call(client, "complete")

    [(method, kwargs)] = sdk.calls
    assert method == "create"
    assert kwargs["model"] == MODEL
    assert kwargs["max_tokens"] == 16_000
    assert kwargs["system"] == SYSTEM
    assert kwargs["messages"] == [{"role": "user", "content": USER}]
    assert kwargs["output_config"] == {"effort": "low"}
    assert "output_format" not in kwargs


@pytest.mark.parametrize("method", METHODS)
def test_model_max_tokens_and_effort_come_from_the_settings(sdk, monkeypatch, method):
    settings = make_settings(
        monkeypatch,
        FOUNDATIONS_MODEL="claude-haiku-5-5",
        FOUNDATIONS_MAX_TOKENS="4000",
        FOUNDATIONS_EFFORT="medium",
    )

    call(claude.ClaudeClient(settings), method)

    [(_, kwargs)] = sdk.calls
    assert kwargs["model"] == "claude-haiku-5-5"
    assert kwargs["max_tokens"] == 4000
    assert kwargs["output_config"] == {"effort": "medium"}


@pytest.mark.parametrize("method", METHODS)
def test_no_sampling_parameter_and_no_fallback_option_is_sent(sdk, client, method):
    call(client, method)

    [(_, kwargs)] = sdk.calls
    sent = set(kwargs) | set(kwargs.get("extra_body") or {})
    assert not sent & SAMPLING_PARAMETERS
    assert not sent & {"betas", "fallbacks"}


def test_extract_returns_the_parsed_object_and_the_usage(client):
    reply = call(client, "extract")

    assert reply.parsed == PARSED
    assert reply.stop_reason == "end_turn"
    assert reply.usage == Usage(input_tokens=111, output_tokens=22, model=MODEL)


def test_complete_returns_the_text_and_the_usage(sdk, client):
    sdk.reply = sdk_message([thinking_block(), text_block("NOT_IN_CONTEXT")])

    reply = call(client, "complete")

    assert reply.text == "NOT_IN_CONTEXT"
    assert reply.parsed is None
    assert reply.stop_reason == "end_turn"
    assert reply.usage == Usage(input_tokens=111, output_tokens=22, model=MODEL)


@pytest.mark.parametrize("method", METHODS)
@pytest.mark.parametrize("stop_reason", ["max_tokens", "schema_enforcement_failed"])
def test_a_reply_with_no_text_keeps_its_stop_reason_and_usage(sdk, client, method, stop_reason):
    sdk.reply = sdk_message([thinking_block()], stop_reason=stop_reason, tokens=(71, 256))

    reply = call(client, method)

    assert reply.stop_reason == stop_reason
    assert reply.parsed is None
    assert not reply.text
    assert reply.usage == Usage(input_tokens=71, output_tokens=256, model=MODEL)


@pytest.mark.parametrize("method", METHODS)
@pytest.mark.parametrize(
    "content",
    [[], [text_block(PARSED.model_dump_json())]],
    ids=["no-content", "with-content"],
)
def test_a_refusal_raises_model_refused_with_the_usage_of_the_reply(sdk, client, method, content):
    # A refusal is a billed HTTP 200. The stop reason is checked before the content is read.
    sdk.reply = sdk_message(content, stop_reason="refusal", tokens=(321, 7))

    with pytest.raises(ModelRefused) as excinfo:
        call(client, method)

    error = excinfo.value
    assert (error.input_tokens, error.output_tokens, error.attempts) == (321, 7, 1)
    assert len(sdk.calls) == 1


@pytest.mark.parametrize(
    "text",
    [
        '{"product": "example-lib", "affected_ver',
        PARSED.model_dump_json().replace("CVE-2024-12345", "cve-2024-12345"),
    ],
    ids=["cut-off-json", "rejected-by-a-validator"],
)
def test_a_validation_error_from_parse_gives_an_invalid_output_reply(sdk, client, text):
    sdk.reply = sdk_message([text_block(text)], stop_reason="max_tokens")

    reply = call(client, "extract")

    assert reply.parsed is None
    assert reply.stop_reason == "invalid_output"
    assert (reply.usage.input_tokens, reply.usage.output_tokens) == (0, 0)
    assert len(sdk.calls) == 1


@pytest.mark.parametrize("method", METHODS)
@pytest.mark.parametrize("exception_class", [ValueError, TypeError, KeyError, RuntimeError])
def test_no_other_exception_is_swallowed_or_translated(sdk, client, method, exception_class):
    # pydantic.ValidationError is a ValueError, so catching the wider type would show up here.
    sdk.error = exception_class("unexpected")

    with pytest.raises(exception_class) as excinfo:
        call(client, method)

    assert excinfo.value is sdk.error


SDK_ERRORS = [
    pytest.param(
        lambda: anthropic.APITimeoutError(request=request()), UpstreamTimeout, id="timeout"
    ),
    pytest.param(
        lambda: status_error(anthropic.AuthenticationError, 401), UpstreamRejected, id="401"
    ),
    pytest.param(
        lambda: status_error(anthropic.PermissionDeniedError, 403), UpstreamRejected, id="403"
    ),
    pytest.param(lambda: status_error(anthropic.NotFoundError, 404), UpstreamRejected, id="404"),
    pytest.param(lambda: status_error(anthropic.BadRequestError, 400), UpstreamRejected, id="400"),
    pytest.param(lambda: status_error(anthropic.RateLimitError, 429), UpstreamError, id="429"),
    pytest.param(lambda: status_error(anthropic.InternalServerError, 500), UpstreamError, id="500"),
    pytest.param(lambda: status_error(anthropic.OverloadedError, 529), UpstreamError, id="529"),
    pytest.param(
        lambda: anthropic.APIConnectionError(request=request()), UpstreamError, id="connection"
    ),
    pytest.param(lambda: status_error(anthropic.ConflictError, 409), UpstreamError, id="409"),
    pytest.param(lambda: status_error(anthropic.APIStatusError, 418), UpstreamError, id="other"),
]


@pytest.mark.parametrize("method", METHODS)
@pytest.mark.parametrize(("make_sdk_error", "service_error"), SDK_ERRORS)
def test_an_sdk_error_maps_to_one_service_error(sdk, client, method, make_sdk_error, service_error):
    sdk.error = make_sdk_error()

    with pytest.raises(service_error) as excinfo:
        call(client, method)

    error = excinfo.value
    assert type(error) is service_error
    # The failing call counts as an attempt. No reply came back, so no tokens are known.
    assert (error.input_tokens, error.output_tokens, error.attempts) == (0, 0, 1)
    assert "sdk message text" not in str(error)
    # Retries belong to the SDK: the service makes one call.
    assert len(sdk.calls) == 1


@pytest.fixture
def beta_calls(sdk, monkeypatch):
    """Lets the beta `parse` answer with `sdk.reply`, and records its keyword arguments."""
    calls = []

    def beta_parse(resource, **kwargs):
        calls.append(kwargs)
        reply = BetaMessage.model_validate(sdk.reply.to_dict())
        return parse_beta_response(response=reply, output_format=kwargs["output_format"])

    monkeypatch.setattr(BetaMessages, "parse", beta_parse)
    return calls


def test_extract_makes_the_fallback_call_when_the_setting_is_on(sdk, beta_calls, monkeypatch):
    client = claude.ClaudeClient(make_settings(monkeypatch, FOUNDATIONS_FALLBACKS="default"))

    reply = call(client, "extract")

    assert beta_calls == [
        {
            "model": MODEL,
            "max_tokens": 16_000,
            "system": SYSTEM,
            "messages": [{"role": "user", "content": DOCUMENT}],
            "output_config": {"effort": "low"},
            "output_format": AdvisoryExtraction,
            "betas": ["server-side-fallback-2026-07-01"],
            "fallbacks": "default",
        }
    ]
    assert sdk.calls == []
    assert reply.parsed == PARSED
    assert reply.usage == Usage(input_tokens=111, output_tokens=22, model=MODEL)


def test_extract_makes_no_fallback_call_when_the_setting_is_off(sdk, beta_calls, monkeypatch):
    client = claude.ClaudeClient(make_settings(monkeypatch, FOUNDATIONS_FALLBACKS="off"))

    call(client, "extract")

    assert beta_calls == []
    assert [method for method, _ in sdk.calls] == ["parse"]


def test_complete_makes_no_fallback_call_when_the_setting_is_on(sdk, beta_calls, monkeypatch):
    client = claude.ClaudeClient(make_settings(monkeypatch, FOUNDATIONS_FALLBACKS="default"))

    call(client, "complete")

    assert beta_calls == []
    [(method, kwargs)] = sdk.calls
    assert method == "create"
    assert not set(kwargs) & {"betas", "fallbacks"}


def test_a_refusal_of_the_fallback_call_raises_model_refused(sdk, beta_calls, monkeypatch):
    client = claude.ClaudeClient(make_settings(monkeypatch, FOUNDATIONS_FALLBACKS="default"))
    sdk.reply = sdk_message([], stop_reason="refusal", tokens=(321, 7))

    with pytest.raises(ModelRefused) as excinfo:
        call(client, "extract")

    error = excinfo.value
    assert (error.input_tokens, error.output_tokens, error.attempts) == (321, 7, 1)
    assert len(beta_calls) == 1


def test_no_sdk_client_is_built_without_a_key(sdk, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")

    with pytest.raises(NotConfigured):
        claude.ClaudeClient(Settings())

    assert sdk.built == []
