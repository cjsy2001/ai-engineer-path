"""The exercises' shared result writer and price table, and the live check. All offline."""

import json
from datetime import UTC, datetime

import pytest

from exercises import _common, live_extract, tokens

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
