"""ModelClient and its fake: the one interface, usable with no network (FR-007)."""

import pytest

from foundations.errors import UpstreamTimeout
from foundations.llm.base import ModelClient, ModelReply, Usage
from foundations.llm.fake import FakeClient
from foundations.schemas import AdvisoryExtraction

PARSED = {
    "product": "example-lib",
    "affected_versions": ["<1.2.3"],
    "severity": "high",
    "cve_ids": ["CVE-2024-12345"],
    "fix_version": "1.2.3",
}


def structured(parsed=PARSED, stop_reason="end_turn", tokens=(100, 20)):
    return ModelReply(
        parsed=parsed,
        text=None,
        stop_reason=stop_reason,
        usage=Usage(input_tokens=tokens[0], output_tokens=tokens[1], model="fake-model"),
    )


def plain(text, tokens=(50, 5)):
    return ModelReply(
        parsed=None,
        text=text,
        stop_reason="end_turn",
        usage=Usage(input_tokens=tokens[0], output_tokens=tokens[1], model="fake-model"),
    )


def test_fake_client_satisfies_the_protocol():
    assert isinstance(FakeClient([]), ModelClient)


def test_model_reply_and_usage_defaults():
    reply = ModelReply(stop_reason="end_turn")

    assert reply.parsed is None
    assert reply.text is None
    assert reply.usage == Usage(input_tokens=0, output_tokens=0, model="")


def test_extract_returns_scripted_replies_in_order():
    first, second = structured(tokens=(100, 20)), structured(parsed=None, stop_reason="max_tokens")
    client = FakeClient([first, second])

    assert client.extract("system", "document", AdvisoryExtraction) is first
    assert client.extract("system", "document", AdvisoryExtraction) is second
    assert client.call_count == 2


def test_complete_returns_scripted_replies_in_order():
    first, second = plain("NOT_IN_CONTEXT"), plain("4.2.1")
    client = FakeClient([first, second])

    assert client.complete("system", "question one") is first
    assert client.complete("system", "question two") is second
    assert client.call_count == 2


def test_extract_and_complete_share_one_script():
    client = FakeClient([structured(), plain("text")])

    assert client.extract("s", "d", AdvisoryExtraction).parsed == PARSED
    assert client.complete("s", "u").text == "text"


def test_a_scripted_error_is_raised_and_counted():
    client = FakeClient([UpstreamTimeout(), structured()])

    with pytest.raises(UpstreamTimeout):
        client.extract("system", "document", AdvisoryExtraction)

    assert client.call_count == 1
    assert client.extract("system", "document", AdvisoryExtraction).parsed == PARSED
    assert client.call_count == 2


def test_an_unexpected_exception_can_be_scripted():
    client = FakeClient([RuntimeError("boom")])

    with pytest.raises(RuntimeError):
        client.complete("system", "user")

    assert client.call_count == 1


def test_no_call_means_a_count_of_zero():
    client = FakeClient([structured()])

    assert client.call_count == 0
    assert client.calls == []


def test_the_arguments_of_every_call_are_recorded():
    client = FakeClient([structured(), plain("text")])

    client.extract("system one", "wrapped document", AdvisoryExtraction)
    client.complete("system two", "user text")

    first, second = client.calls
    assert (first.method, first.system, first.content) == (
        "extract",
        "system one",
        "wrapped document",
    )
    assert first.schema is AdvisoryExtraction
    assert (second.method, second.system, second.content) == ("complete", "system two", "user text")
    assert second.schema is None


def test_a_call_beyond_the_script_fails_loudly():
    client = FakeClient([])

    with pytest.raises(AssertionError, match="script is exhausted"):
        client.extract("system", "document", AdvisoryExtraction)

    assert client.call_count == 1
