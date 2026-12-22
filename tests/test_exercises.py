"""The exercises' shared result writer and price table, and the live check. All offline."""

import json
from datetime import UTC, datetime
from types import SimpleNamespace

import anthropic
import httpx2
import pytest

from exercises import _common, context_window, embeddings, live_extract, tokens

MODEL = "claude-opus-5-6"
USAGE_KEYS = [
    "input_tokens",
    "output_tokens",
    "calls",
    "cost_usd",
    "price_source",
    "price_date",
]
BODY = {
    "product": "ExampleServer",
    "affected_versions": ["<2.4.1"],
    "severity": "high",
    "cve_ids": ["CVE-2024-12345"],
    "fix_version": "2.4.1",
}
USAGE_HEADERS = {"X-Input-Tokens": "1000", "X-Output-Tokens": "200", "X-Model-Calls": "1"}


def ok_response():
    return 200, USAGE_HEADERS, json.dumps(BODY).encode()


def error_response(status, code):
    body = {"error": {"code": code, "message": "fixed", "request_id": "r1"}}
    return status, {"X-Request-Id": "r1"}, json.dumps(body).encode()


# Price table and cost


def test_price_table_records_figures_source_and_date():
    price = _common.PRICES[MODEL]
    assert (price.input_per_mtok, price.output_per_mtok) == (4.0, 20.0)
    assert price.source == "https://platform.claude.com/docs/en/about-claude/pricing"
    assert price.date == "2026-12-21"


def test_cost_is_tokens_times_price_per_million():
    assert _common.cost_usd(MODEL, 1_000_000, 0, calls=1) == 4.0
    assert _common.cost_usd(MODEL, 0, 1_000_000, calls=1) == 20.0
    assert _common.cost_usd(MODEL, 6000, 1500, calls=5) == 0.054


@pytest.mark.parametrize("model", [MODEL, None])
def test_cost_is_zero_when_no_billed_call_is_made(model):
    assert _common.cost_usd(model, 5000, 0, calls=0) == 0


@pytest.mark.parametrize("calls", [0, 1])
def test_unknown_model_fails_loudly(calls):
    with pytest.raises(_common.UnknownModelError, match="no-such-model"):
        _common.cost_usd("no-such-model", 10, 10, calls=calls)


def test_billed_call_without_a_model_fails():
    with pytest.raises(_common.UnknownModelError):
        _common.cost_usd(None, 10, 10, calls=1)


# Result file


def test_result_file_has_the_shape_of_the_data_model(tmp_path):
    directory = tmp_path / "not" / "there"
    path = _common.write_result(
        "live_extract",
        model=MODEL,
        variant="v2",
        metrics={"valid": 5},
        input_tokens=6000,
        output_tokens=1500,
        calls=5,
        results_dir=directory,
        run_at=datetime(2026, 12, 22, 10, 30, 5, tzinfo=UTC),
    )

    assert path == directory / "live_extract.json"
    text = path.read_text(encoding="utf-8")
    assert text.endswith("}\n")
    result = json.loads(text)
    assert list(result) == ["exercise", "run_at", "model", "variant", "metrics", "usage"]
    assert list(result["usage"]) == USAGE_KEYS
    assert result == {
        "exercise": "live_extract",
        "run_at": "2026-12-22T10:30:05Z",
        "model": MODEL,
        "variant": "v2",
        "metrics": {"valid": 5},
        "usage": {
            "input_tokens": 6000,
            "output_tokens": 1500,
            "calls": 5,
            "cost_usd": 0.054,
            "price_source": _common.PRICES[MODEL].source,
            "price_date": _common.PRICES[MODEL].date,
        },
    }


def test_run_at_defaults_to_now_in_utc(tmp_path):
    before = datetime.now(UTC).replace(microsecond=0)
    path = _common.write_result(
        "tokens", model=MODEL, variant=None, metrics={}, results_dir=tmp_path
    )

    run_at = json.loads(path.read_text(encoding="utf-8"))["run_at"]
    assert run_at.endswith("Z")
    assert before <= datetime.fromisoformat(run_at) <= datetime.now(UTC)


def test_metrics_keyed_by_variant_id_are_written_unchanged(tmp_path):
    metrics = {
        "v2": {"schema_valid_rate": 1.0, "field_accuracy": 0.9, "refused": 0},
        "v1": {"schema_valid_rate": 0.8, "field_accuracy": 0.7, "refused": 1},
    }
    path = _common.write_result(
        "prompt_compare", model=MODEL, variant=None, metrics=metrics, results_dir=tmp_path
    )

    written = json.loads(path.read_text(encoding="utf-8"))["metrics"]
    assert written == metrics
    assert list(written) == ["v2", "v1"]


def test_embedding_result_has_no_model_and_no_cost(tmp_path):
    path = _common.write_result(
        "embeddings",
        model=None,
        embedding_model="BAAI/bge-small-en-v1.5",
        variant=None,
        metrics={"pairs_ranked_first": 9},
        results_dir=tmp_path,
    )

    result = json.loads(path.read_text(encoding="utf-8"))
    assert result["model"] is None
    assert result["embedding_model"] == "BAAI/bge-small-en-v1.5"
    assert result["usage"] == {
        "input_tokens": 0,
        "output_tokens": 0,
        "calls": 0,
        "cost_usd": 0,
        "price_source": None,
        "price_date": None,
    }


def test_unknown_model_writes_no_file(tmp_path):
    with pytest.raises(_common.UnknownModelError):
        _common.write_result(
            "tokens", model="no-such-model", variant=None, metrics={}, results_dir=tmp_path
        )
    assert list(tmp_path.iterdir()) == []


def test_default_results_directory_is_at_the_repo_root():
    assert _common.RESULTS_DIR == _common.ROOT / "results"
    assert (_common.ROOT / "pyproject.toml").is_file()


# Live check: one response


def test_a_valid_body_and_its_usage_headers_are_read():
    headers = {"x-input-tokens": "1200", "x-output-tokens": "300", "x-model-calls": "2"}
    reply = live_extract.read_response(200, headers, json.dumps(BODY).encode())
    assert reply == live_extract.Reply(200, None, 1200, 300, 2)
    assert reply.valid


@pytest.mark.parametrize(
    "body",
    [
        b"not json",
        json.dumps({**BODY, "severity": "moderate"}).encode(),
        json.dumps({**BODY, "extra": 1}).encode(),
        json.dumps({key: BODY[key] for key in BODY if key != "fix_version"}).encode(),
        json.dumps({**BODY, "cve_ids": ["cve-2024-12345"]}).encode(),
    ],
)
def test_an_invalid_body_is_not_valid_but_its_tokens_count(body):
    reply = live_extract.read_response(200, USAGE_HEADERS, body)
    assert not reply.valid
    assert reply == live_extract.Reply(200, "invalid_body", 1000, 200, 1)


@pytest.mark.parametrize("headers", [{}, {**USAGE_HEADERS, "X-Model-Calls": "one"}])
def test_a_200_without_usable_usage_headers_is_not_valid(headers):
    reply = live_extract.read_response(200, headers, json.dumps(BODY).encode())
    assert reply.error == "missing_usage_headers"
    assert not reply.valid


def test_an_error_body_gives_its_code():
    reply = live_extract.read_response(*error_response(422, "model_refused"))
    assert reply == live_extract.Reply(422, "model_refused", 0, 0, 0)


@pytest.mark.parametrize(
    "body", [b"<html>secret text</html>", b'{"error": {"code": "odd"}}', b"[]"]
)
def test_an_unknown_error_body_is_not_echoed(body):
    assert live_extract.read_response(500, {}, body).error == "http_500"


# Live check: the run


@pytest.fixture
def advisories(tmp_path):
    directory = tmp_path / "advisories"
    directory.mkdir()
    for number in (7, 3, 1, 6, 2, 5, 4):
        (directory / f"GHSA-{number}.txt").write_text(f"document {number}", encoding="utf-8")
    return directory


def run_main(advisories, tmp_path, monkeypatch, responses):
    """Run main() against scripted responses; return the exit code and the documents sent."""
    monkeypatch.delenv("FOUNDATIONS_MODEL", raising=False)
    sent = []
    replies = iter(responses)

    def post(url, document):
        assert url == "http://127.0.0.1:8000/v1/extract"
        sent.append(document)
        response = next(replies)
        if isinstance(response, Exception):
            raise response
        return response

    monkeypatch.delenv(live_extract.BASE_URL_VARIABLE, raising=False)
    code = live_extract.main(post=post, advisories=advisories, results_dir=tmp_path / "out")
    return code, sent


def read_result(tmp_path):
    return json.loads((tmp_path / "out" / "live_extract.json").read_text(encoding="utf-8"))


def test_five_valid_of_the_first_five_by_id(advisories, tmp_path, monkeypatch, capsys):
    code, sent = run_main(advisories, tmp_path, monkeypatch, [ok_response()] * 5)

    assert code == 0
    assert sent == [f"document {number}" for number in (1, 2, 3, 4, 5)]
    result = read_result(tmp_path)
    assert (result["exercise"], result["model"], result["variant"]) == ("live_extract", MODEL, "v2")
    assert result["metrics"] == {"valid": 5, "attempted": 5, "refused": 0, "refused_ids": []}
    assert result["usage"]["input_tokens"] == 5000
    assert result["usage"]["output_tokens"] == 1000
    assert result["usage"]["calls"] == 5
    assert result["usage"]["cost_usd"] == 0.04
    output = capsys.readouterr().out
    assert "5 of 5 valid" in output
    assert "ExampleServer" not in output
    assert "document 1" not in output


def test_a_refused_sample_is_recorded_and_replaced(advisories, tmp_path, monkeypatch):
    responses = [ok_response(), error_response(422, "model_refused"), *[ok_response()] * 4]

    code, sent = run_main(advisories, tmp_path, monkeypatch, responses)

    assert code == 0
    assert sent[-1] == "document 6"
    assert read_result(tmp_path)["metrics"] == {
        "valid": 5,
        "attempted": 6,
        "refused": 1,
        "refused_ids": ["GHSA-2"],
    }


def test_another_failure_is_not_replaced_and_fails_the_run(advisories, tmp_path, monkeypatch):
    responses = [
        error_response(502, "upstream_error"),
        TimeoutError(),
        *[ok_response()] * 3,
    ]

    code, sent = run_main(advisories, tmp_path, monkeypatch, responses)

    assert code == 1
    assert len(sent) == 5
    assert read_result(tmp_path)["metrics"]["valid"] == 3


def test_running_out_of_files_fails_the_run(advisories, tmp_path, monkeypatch):
    refused = error_response(422, "model_refused")

    code, sent = run_main(advisories, tmp_path, monkeypatch, [refused] * 7)

    assert code == 1
    assert len(sent) == 7
    assert read_result(tmp_path)["metrics"]["refused"] == 7


def test_no_service_prints_a_hint_and_writes_nothing(advisories, tmp_path, monkeypatch, capsys):
    responses = [ConnectionRefusedError()]

    code, _ = run_main(advisories, tmp_path, monkeypatch, responses)

    assert code == 2
    assert "make run" in capsys.readouterr().out
    assert not (tmp_path / "out").exists()


def test_an_unpriced_model_stops_before_any_request(advisories, tmp_path, monkeypatch):
    monkeypatch.setenv("FOUNDATIONS_MODEL", "no-such-model")

    def post(url, document):
        raise AssertionError("no request may be made")

    with pytest.raises(_common.UnknownModelError):
        live_extract.main(post=post, advisories=advisories, results_dir=tmp_path / "out")


# Token exercise


def test_input_cost_of_a_text_is_its_tokens_at_the_input_price():
    assert tokens.input_cost_usd(MODEL, 1_000_000) == 4.0
    assert tokens.input_cost_usd(MODEL, 250) == 0.001
    assert tokens.input_cost_usd(MODEL, 0) == 0
    with pytest.raises(_common.UnknownModelError):
        tokens.input_cost_usd("no-such-model", 10)


# Context-window exercise

LIMIT = 1_000_000


def api_error(error_class, status, error_type):
    request = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    body = {"type": "error", "error": {"type": error_type, "message": "secret wording"}}
    response = httpx2.Response(status, request=request)
    return error_class("secret wording", response=response, body=body)


def fake_tokens(words):
    return words * 5 // 4


class FakeClient:
    """Counts 5 tokens for 4 words, and plays the scripted replies of `messages.create`."""

    def __init__(self, *, replies=(), count_ceiling=None, limit=LIMIT):
        self.replies = iter(replies)
        self.count_ceiling = count_ceiling
        self.limit = limit
        self.counted = []
        self.created = []
        self.options = []
        self.models = SimpleNamespace(retrieve=self.retrieve)
        self.messages = SimpleNamespace(count_tokens=self.count_tokens, create=self.create)

    def retrieve(self, model):
        return SimpleNamespace(max_input_tokens=self.limit)

    def count_tokens(self, *, model, messages):
        tokens_counted = fake_tokens(len(messages[0]["content"].split()))
        self.counted.append(tokens_counted)
        if self.count_ceiling is not None and tokens_counted > self.count_ceiling:
            raise api_error(anthropic.BadRequestError, 400, "invalid_request_error")
        return SimpleNamespace(input_tokens=tokens_counted)

    def with_options(self, **options):
        self.options.append(options)
        return self

    def create(self, **request):
        self.created.append(request)
        reply = next(self.replies)
        if isinstance(reply, Exception):
            raise reply
        return reply


def reply(input_tokens, output_tokens, stop_reason="end_turn"):
    usage = SimpleNamespace(input_tokens=input_tokens, output_tokens=output_tokens)
    return SimpleNamespace(stop_reason=stop_reason, usage=usage)


def too_long():
    return api_error(anthropic.BadRequestError, 400, "invalid_request_error")


def test_generated_text_is_the_same_for_the_same_size_and_grows_with_it():
    small, large = context_window.generate_text(500), context_window.generate_text(2000)

    assert small == context_window.generate_text(500)
    assert len(large) > len(small)
    assert large.startswith(small)
    words = small.removeprefix(context_window.INSTRUCTION).split()
    assert len(words) == 500
    assert len(set(words)) > 50


@pytest.mark.parametrize("per_word", [1.25, 0.8, 3.0])
def test_sizing_finds_an_input_just_above_the_target_in_few_counts(per_word):
    calls = []

    def count(words):
        calls.append(words)
        return int(words * per_word) + 7

    size = context_window.size_above(count, limit=LIMIT, target=LIMIT + 500)

    assert LIMIT + 500 <= size.tokens <= LIMIT + 500 + context_window.TOLERANCE_TOKENS
    assert size.tokens == int(size.words * per_word) + 7
    assert size.counted
    assert size.answered_above_window is True
    assert size.calls == len(calls) <= 4


def test_sizing_stays_above_the_target_when_counts_are_uneven():
    def count(words):
        return words * 5 // 4 + (3000 if words % 2 else -3000)

    size = context_window.size_above(count, limit=LIMIT, target=LIMIT + 500)

    assert size.tokens > LIMIT
    assert size.calls <= context_window.MAX_SIZING_CALLS


def test_margin_sizing_adds_one_percent_to_the_target():
    assert context_window.margin_words(20_000, 25_000, LIMIT) == 808_000


def test_no_count_above_the_window_falls_back_to_a_margin_of_one_percent():
    client = FakeClient(count_ceiling=LIMIT)

    def count(words):
        return context_window.count_input_tokens(client, MODEL, context_window.generate_text(words))

    size = context_window.size_above(count, limit=LIMIT, target=LIMIT + 500)

    assert not size.counted
    assert size.answered_above_window is False
    assert (size.refusal_status, size.refusal_type) == (400, "invalid_request_error")
    assert size.calls == 2
    assert LIMIT * 1.01 <= size.tokens <= LIMIT * 1.012
    assert size.words == pytest.approx((LIMIT + 500) * 1.01 / 1.25, rel=0.001)


def test_another_count_error_is_not_swallowed():
    def count(words):
        raise api_error(anthropic.AuthenticationError, 401, "authentication_error")

    with pytest.raises(anthropic.AuthenticationError):
        context_window.size_above(count, limit=LIMIT, target=LIMIT + 500)


def test_a_rejected_over_limit_call_is_read_without_the_message(capsys):
    client = FakeClient(replies=[too_long()])

    outcome = context_window.send_over_limit(client, MODEL, "low", "text")

    assert (outcome.status, outcome.error_type) == (400, "invalid_request_error")
    assert outcome.unexpected is None
    assert (outcome.input_tokens, outcome.output_tokens, outcome.calls) == (0, 0, 0)
    assert outcome.sent_at.endswith("Z")
    assert outcome.seconds >= 0
    assert client.options == [{"max_retries": 0}]
    assert client.created[0]["output_config"] == {"effort": "low"}
    assert client.created[0]["max_tokens"] == context_window.OVER_LIMIT_MAX_TOKENS
    assert "secret wording" not in capsys.readouterr().out


@pytest.mark.parametrize(
    ("failure", "status", "error_type", "name"),
    [
        (
            api_error(anthropic.RateLimitError, 429, "rate_limit_error"),
            429,
            "rate_limit_error",
            "RateLimitError",
        ),
        (
            anthropic.APIConnectionError(request=httpx2.Request("POST", "https://x.invalid")),
            None,
            None,
            "APIConnectionError",
        ),
    ],
)
def test_another_failure_of_the_over_limit_call_is_unexpected(failure, status, error_type, name):
    client = FakeClient(replies=[failure])

    outcome = context_window.send_over_limit(client, MODEL, "low", "text")

    assert (outcome.status, outcome.error_type, outcome.unexpected) == (status, error_type, name)


def test_an_accepted_over_limit_call_is_unexpected_and_its_usage_counts():
    client = FakeClient(replies=[reply(1_000_100, 12)])

    outcome = context_window.send_over_limit(client, MODEL, "low", "text")

    assert (outcome.status, outcome.error_type, outcome.unexpected) == (200, None, "success")
    assert (outcome.input_tokens, outcome.output_tokens, outcome.calls) == (1_000_100, 12, 1)


def run_context_window(tmp_path, monkeypatch, client, **environment):
    monkeypatch.delenv("FOUNDATIONS_MODEL", raising=False)
    monkeypatch.delenv("FOUNDATIONS_EFFORT", raising=False)
    monkeypatch.delenv(context_window.DRY_RUN_VARIABLE, raising=False)
    monkeypatch.delenv(context_window.TARGET_VARIABLE, raising=False)
    for name, value in environment.items():
        monkeypatch.setenv(name, value)
    return context_window.main(client=client, results_dir=tmp_path / "out")


def read_context_window(tmp_path):
    return json.loads((tmp_path / "out" / "context_window.json").read_text(encoding="utf-8"))


def test_a_full_run_records_the_failure_and_bills_only_the_chunk(tmp_path, monkeypatch, capsys):
    client = FakeClient(replies=[too_long(), reply(2003, 40)])

    code = run_context_window(tmp_path, monkeypatch, client)

    assert code == 0
    result = read_context_window(tmp_path)
    metrics = result["metrics"]
    assert metrics["max_input_tokens"] == LIMIT
    assert metrics["over_limit_input_tokens"] > LIMIT
    assert metrics["over_limit_input_tokens_method"] == "counted"
    assert metrics["over_limit_status"] == 400
    assert metrics["over_limit_error_type"] == "invalid_request_error"
    assert metrics["over_limit_sent_at"].endswith("Z")
    assert metrics["over_limit_seconds"] >= 0
    assert metrics["count_tokens_answered_above_window"] is True
    assert metrics["chunk_input_tokens"] == 2003
    assert metrics["chunk_stop_reason"] == "end_turn"
    assert result["usage"]["input_tokens"] == 2003
    assert result["usage"]["output_tokens"] == 40
    assert result["usage"]["calls"] == 1
    assert 1900 <= client.counted[-1] <= 2100
    assert len(client.created) == 2
    output = capsys.readouterr().out
    assert context_window.INSTRUCTION.strip() not in output
    assert "secret wording" not in output


def test_a_failed_chunk_still_writes_the_over_limit_evidence(tmp_path, monkeypatch):
    overloaded = api_error(anthropic.InternalServerError, 529, "overloaded_error")
    client = FakeClient(replies=[too_long(), overloaded])

    code = run_context_window(tmp_path, monkeypatch, client)

    assert code == 1
    result = read_context_window(tmp_path)
    assert result["metrics"]["over_limit_status"] == 400
    assert result["metrics"]["chunk_stop_reason"] is None
    assert result["metrics"]["chunk_input_tokens"] is None
    assert result["usage"]["calls"] == 0
    assert result["usage"]["cost_usd"] == 0


def test_an_unexpected_over_limit_outcome_exits_non_zero_after_writing(tmp_path, monkeypatch):
    client = FakeClient(replies=[reply(1_000_600, 5), reply(2003, 40)])

    code = run_context_window(tmp_path, monkeypatch, client)

    assert code == 1
    result = read_context_window(tmp_path)
    assert result["metrics"]["over_limit_status"] == 200
    assert result["usage"]["calls"] == 2
    assert result["usage"]["input_tokens"] == 1_002_603


def test_dry_run_sizes_only_and_writes_nothing(tmp_path, monkeypatch, capsys):
    client = FakeClient()

    code = run_context_window(tmp_path, monkeypatch, client, CONTEXT_WINDOW_DRY_RUN="1")

    assert code == 0
    assert client.created == []
    assert not (tmp_path / "out").exists()
    output = capsys.readouterr().out
    assert str(LIMIT) in output
    assert "dry run" in output


def test_the_target_can_be_overridden(tmp_path, monkeypatch):
    client = FakeClient(replies=[too_long(), reply(2003, 40)])

    run_context_window(tmp_path, monkeypatch, client, CONTEXT_WINDOW_TARGET_TOKENS="1100000")

    tokens_sent = read_context_window(tmp_path)["metrics"]["over_limit_input_tokens"]
    assert 1_100_000 <= tokens_sent <= 1_100_000 + context_window.TOLERANCE_TOKENS


@pytest.mark.parametrize("value", ["1000000", "5000", "many"])
def test_a_target_that_is_not_above_the_window_sends_nothing(tmp_path, monkeypatch, value):
    client = FakeClient()

    code = run_context_window(tmp_path, monkeypatch, client, CONTEXT_WINDOW_TARGET_TOKENS=value)

    assert code == 1
    assert client.created == []
    assert client.counted == []


def test_no_key_stops_before_any_request(tmp_path, capsys):
    assert context_window.main(results_dir=tmp_path) == 1
    assert "ANTHROPIC_API_KEY" in capsys.readouterr().out


# Embedding exercise: fixed vectors and a fake embedder, so no model is needed


@pytest.mark.parametrize(
    ("left", "right", "similarity"),
    [
        ([1.0, 2.0], [2.0, 4.0], 1.0),
        ([1.0, 0.0], [0.0, 3.0], 0.0),
        ([1.0, 2.0], [-1.0, -2.0], -1.0),
        ([0.0, 0.0], [1.0, 2.0], 0.0),
        ([0.0, 0.0], [0.0, 0.0], 0.0),
    ],
)
def test_cosine_similarity(left, right, similarity):
    assert embeddings.cosine_similarity(left, right) == pytest.approx(similarity)


def test_candidates_are_ranked_by_similarity_highest_first():
    candidates = [[0.0, 1.0], [1.0, 0.0], [1.0, 1.0], [-1.0, 0.0]]

    ranked = embeddings.rank([1.0, 0.0], candidates)

    assert [index for index, _ in ranked] == [1, 2, 0, 3]
    assert [score for _, score in ranked] == pytest.approx([1.0, 0.5**0.5, 0.0, -1.0])


SENTENCES = {
    "pairs": [
        {"id": "a", "query": "query a", "related": "related a"},
        {"id": "b", "query": "query b", "related": "related b"},
    ],
    "distractors": ["distractor"],
}
# "related a" is nearest to "query a"; the distractor is nearer to "query b" than "related b".
VECTORS = {
    "query a": [1.0, 0.0, 0.0],
    "related a": [0.9, 0.1, 0.0],
    "query b": [0.0, 1.0, 0.0],
    "related b": [0.0, 0.5, 0.5],
    "distractor": [0.0, 0.9, 0.1],
}


def fake_embed(texts):
    return [VECTORS[text] for text in texts]


def test_pairs_ranked_first_are_counted():
    rankings = embeddings.rank_pairs(SENTENCES, fake_embed)

    assert [(r.id, r.related_rank) for r in rankings] == [("a", 1), ("b", 2)]
    assert [sentence for sentence, _ in rankings[1].ranked[:2]] == ["distractor", "related b"]
    assert embeddings.count_ranked_first(rankings) == 1


def test_a_tie_is_not_ranked_first():
    rankings = embeddings.rank_pairs(SENTENCES, lambda texts: [[0.0, 0.0] for _ in texts])

    assert embeddings.count_ranked_first(rankings) == 0


def test_too_few_pairs_ranked_first_fails_the_run_and_still_writes(tmp_path):
    data = tmp_path / "sentences.json"
    data.write_text(json.dumps(SENTENCES), encoding="utf-8")

    code = embeddings.main(embed=fake_embed, data=data, results_dir=tmp_path / "out")

    assert code == 1
    result = json.loads((tmp_path / "out" / "embeddings.json").read_text(encoding="utf-8"))
    assert result["model"] is None
    assert result["embedding_model"] == "BAAI/bge-small-en-v1.5"
    assert result["metrics"]["pairs_ranked_first"] == 1
    assert result["metrics"]["pairs"] == 2
    assert result["metrics"]["related_rank"] == {"a": 1, "b": 2}
    assert result["usage"]["cost_usd"] == 0


def test_model_size_follows_links_into_the_shared_store_and_counts_each_file_once(tmp_path):
    blob = tmp_path / "blobs" / "weights"
    blob.parent.mkdir()
    blob.write_bytes(b"x" * 100)
    model_dir = tmp_path / "models--Qdrant--bge-small-en-v1.5-onnx-Q"
    model_dir.mkdir()
    (model_dir / "model.onnx").symlink_to(blob)
    (model_dir / "again.onnx").symlink_to(blob)
    (model_dir / "config.json").write_bytes(b"y" * 7)

    assert embeddings.model_size_bytes(tmp_path) == 107
    assert embeddings.model_size_bytes(tmp_path / "blobs") is None
