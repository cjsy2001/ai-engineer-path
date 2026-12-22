"""Shared fixtures. Every test runs offline: no model credential and no network (NFR-005)."""

import socket

import pytest


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    """Remove the model credentials and make any socket connection fail the test."""
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)

    def blocked(self, *args, **kwargs):
        raise RuntimeError("network access is blocked in tests")

    monkeypatch.setattr(socket.socket, "connect", blocked)
    monkeypatch.setattr(socket.socket, "connect_ex", blocked)
