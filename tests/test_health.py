"""Health endpoint: 200 and the version, with no credential and no model call (FR-002, SC-002)."""

import pytest
from fastapi.testclient import TestClient
from foundations.app import create_app, get_model_client

import foundations
from foundations.llm.fake import FakeClient


@pytest.fixture
def fake():
    return FakeClient([])


@pytest.fixture
def client(fake):
    app = create_app()
    app.dependency_overrides[get_model_client] = lambda: fake
    with TestClient(app) as test_client:
        yield test_client


def test_healthz_returns_200_and_the_version(client):
    response = client.get("/healthz")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "version": foundations.__version__}


def test_healthz_calls_no_model(client, fake):
    client.get("/healthz")

    assert fake.call_count == 0


def test_the_app_starts_and_answers_with_no_credential(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)

    with TestClient(create_app()) as test_client:
        response = test_client.get("/healthz")

    assert response.status_code == 200


def test_the_version_is_a_non_empty_string(client):
    version = client.get("/healthz").json()["version"]

    assert isinstance(version, str) and version


def test_healthz_is_in_the_openapi_document(client):
    paths = client.get("/openapi.json").json()["paths"]

    assert "get" in paths["/healthz"]
