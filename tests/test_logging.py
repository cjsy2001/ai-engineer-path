"""`log_request()` writes one JSON line with named fields only (FR-009).

This file tests the function alone and does not import the app.
"""

import json

import pytest

# isort: split
from foundations.logging import log_request

FIELDS = {
    "request_id": "req-123",
    "model": "fake-model",
    "input_tokens": 100,
    "output_tokens": 10,
    "latency_ms": 42,
    "outcome": "ok",
    "attempts": 1,
}


def test_log_request_writes_one_json_line_with_exactly_the_planned_keys(capsys):
    log_request(**FIELDS)

    out = capsys.readouterr().out
    assert out.endswith("\n")
    assert len(out.splitlines()) == 1
    assert json.loads(out) == FIELDS


def test_log_request_writes_a_failed_request_the_same_way(capsys):
    fields = FIELDS | {
        "outcome": "upstream_timeout",
        "input_tokens": 0,
        "output_tokens": 0,
    }

    log_request(**fields)

    out = capsys.readouterr().out
    assert len(out.splitlines()) == 1
    assert json.loads(out) == fields


@pytest.mark.parametrize("name", ["document", "prompt", "reply", "settings"])
def test_log_request_accepts_no_other_argument(capsys, name):
    with pytest.raises(TypeError):
        log_request(**FIELDS, **{name: "MARKER"})

    assert capsys.readouterr().out == ""
