"""The published schema: the model must stay equal to the committed contract (FR-003)."""

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from foundations.schemas import AdvisoryExtraction, ErrorBody, ExtractRequest

CONTRACT = (
    Path(__file__).resolve().parents[1]
    / "specs/001-ai-engineer-path/contracts/advisory-extraction.schema.json"
)
DOC_KEYS = {"$schema", "$comment", "title", "description"}

VALID = {
    "product": "example-lib",
    "affected_versions": [">=1.0.0, <1.2.3"],
    "severity": "high",
    "cve_ids": ["CVE-2024-12345"],
    "fix_version": "1.2.3",
}


def strip_docs(node):
    """Drop the documentation keys at every level; keep everything that constrains a value."""
    if isinstance(node, dict):
        return {k: strip_docs(v) for k, v in node.items() if k not in DOC_KEYS}
    if isinstance(node, list):
        return [strip_docs(v) for v in node]
    return node


def test_generated_schema_equals_the_committed_contract():
    committed = strip_docs(json.loads(CONTRACT.read_text()))
    generated = strip_docs(AdvisoryExtraction.model_json_schema())

    assert sorted(generated.pop("required")) == sorted(committed.pop("required"))
    assert generated == committed


def test_contract_has_the_five_fields_and_rejects_extra_keys():
    committed = json.loads(CONTRACT.read_text())

    assert set(committed["properties"]) == set(AdvisoryExtraction.model_fields)
    assert committed["additionalProperties"] is False


def test_a_valid_object_is_accepted():
    result = AdvisoryExtraction.model_validate(VALID)

    assert result.model_dump() == VALID


def test_empty_lists_and_a_null_fix_version_are_accepted():
    result = AdvisoryExtraction.model_validate(
        VALID | {"affected_versions": [], "cve_ids": [], "fix_version": None}
    )

    assert result.fix_version is None


@pytest.mark.parametrize("field", sorted(VALID))
def test_every_field_is_required(field):
    payload = {k: v for k, v in VALID.items() if k != field}

    with pytest.raises(ValidationError):
        AdvisoryExtraction.model_validate(payload)


@pytest.mark.parametrize(
    "cve",
    [
        "cve-2024-12345",
        "CVE-2024-123",
        "CVE-24-12345",
        "CVE-2024-12345 ",
        "GHSA-xxxx-yyyy-zzzz",
        "",
    ],
)
def test_a_lower_case_or_malformed_cve_id_is_rejected(cve):
    with pytest.raises(ValidationError):
        AdvisoryExtraction.model_validate(VALID | {"cve_ids": [cve]})


def test_a_long_cve_sequence_number_is_accepted():
    result = AdvisoryExtraction.model_validate(VALID | {"cve_ids": ["CVE-2024-1234567"]})

    assert result.cve_ids == ["CVE-2024-1234567"]


@pytest.mark.parametrize("product", ["", "   ", "\n\t"])
def test_an_empty_product_is_rejected(product):
    with pytest.raises(ValidationError):
        AdvisoryExtraction.model_validate(VALID | {"product": product})


@pytest.mark.parametrize("severity", ["low", "medium", "high", "critical", "unknown"])
def test_the_five_severity_values_are_accepted(severity):
    assert AdvisoryExtraction.model_validate(VALID | {"severity": severity}).severity == severity


@pytest.mark.parametrize("severity", ["moderate", "HIGH", "none", ""])
def test_a_severity_outside_the_enum_is_rejected(severity):
    with pytest.raises(ValidationError):
        AdvisoryExtraction.model_validate(VALID | {"severity": severity})


def test_extra_keys_are_rejected():
    with pytest.raises(ValidationError):
        AdvisoryExtraction.model_validate(VALID | {"cvss": 9.8})


def test_extract_request_limits():
    assert ExtractRequest.model_validate({"document": "x"}).document == "x"
    assert len(ExtractRequest.model_validate({"document": "x" * 60_000}).document) == 60_000
    for bad in ({}, {"document": ""}, {"document": "x" * 60_001}, {"document": "x", "extra": 1}):
        with pytest.raises(ValidationError):
            ExtractRequest.model_validate(bad)


def test_error_body_shape_and_codes():
    body = ErrorBody.model_validate(
        {"error": {"code": "not_configured", "message": "fixed text", "request_id": "rid-1"}}
    )

    assert body.model_dump() == {
        "error": {"code": "not_configured", "message": "fixed text", "request_id": "rid-1"}
    }
    with pytest.raises(ValidationError):
        ErrorBody.model_validate({"error": {"code": "nope", "message": "m", "request_id": "r"}})
    with pytest.raises(ValidationError):
        ErrorBody.model_validate(
            {"error": {"code": "internal_error", "message": "m", "request_id": "r", "trace": "x"}}
        )


def test_error_codes_match_the_openapi_contract():
    import yaml

    from foundations.schemas import ERROR_CODES

    spec = yaml.safe_load((CONTRACT.parent / "openapi.yaml").read_text())
    codes = spec["components"]["schemas"]["ErrorBody"]["properties"]["error"]["properties"]["code"]

    assert sorted(ERROR_CODES) == sorted(codes["enum"])
