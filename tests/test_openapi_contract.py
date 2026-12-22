"""The generated OpenAPI document must match contracts/openapi.yaml (FR-003).

Compared: paths, methods, status codes, response header names and the ErrorBody `code` list.
When they differ the code is fixed, never the contract.
"""

from pathlib import Path

import pytest
import yaml

from foundations.app import create_app

CONTRACT = Path(__file__).resolve().parents[1] / "specs/001-ai-engineer-path/contracts/openapi.yaml"
METHODS = {"get", "put", "post", "delete", "options", "head", "patch", "trace"}


@pytest.fixture(scope="module")
def contract():
    return yaml.safe_load(CONTRACT.read_text())


@pytest.fixture
def generated():
    return create_app().openapi()


def operations(document):
    return {
        (path, method): operation
        for path, item in document["paths"].items()
        for method, operation in item.items()
        if method in METHODS
    }


def status_codes(document):
    return {key: sorted(op["responses"]) for key, op in operations(document).items()}


def header_names(document):
    return {
        (*key, status): sorted(response.get("headers", {}))
        for key, op in operations(document).items()
        for status, response in op["responses"].items()
    }


def resolve(document, node):
    """Follow local `$ref` pointers."""
    while "$ref" in node:
        target = document
        for part in node["$ref"].removeprefix("#/").split("/"):
            target = target[part]
        node = target
    return node


def error_codes(document):
    body = resolve(document, document["components"]["schemas"]["ErrorBody"])
    error = resolve(document, body["properties"]["error"])
    return sorted(resolve(document, error["properties"]["code"])["enum"])


def test_the_paths_and_methods_are_equal(contract, generated):
    assert sorted(generated["paths"]) == sorted(contract["paths"])
    assert sorted(operations(generated)) == sorted(operations(contract))


def test_the_status_codes_are_equal_per_operation(contract, generated):
    assert status_codes(generated) == status_codes(contract)


def test_the_response_header_names_are_equal_per_status_code(contract, generated):
    assert header_names(generated) == header_names(contract)


def test_the_error_code_list_is_equal(contract, generated):
    assert "ErrorBody" in generated.get("components", {}).get("schemas", {})
    assert error_codes(generated) == error_codes(contract)
