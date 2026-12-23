"""The offline guard itself: every test runs with no credential and no network (NFR-005)."""

import os
import socket

import pytest


def test_credentials_are_absent():
    assert "ANTHROPIC_API_KEY" not in os.environ
    assert "ANTHROPIC_AUTH_TOKEN" not in os.environ


def test_socket_connect_is_blocked():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        with pytest.raises(RuntimeError, match="network access is blocked"):
            sock.connect(("127.0.0.1", 9))


def test_a_key_set_outside_the_test_does_not_reach_it():
    # conftest.py removes the variables before each test, whatever the shell exported.
    assert os.environ.get("ANTHROPIC_API_KEY") is None
