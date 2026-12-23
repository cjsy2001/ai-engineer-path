"""Settings: read from the process environment only, and usable with no credential (FR-006)."""

import pytest
from pydantic import SecretStr, ValidationError

from foundations.config import Settings

MARKER_KEY = "marker-key-not-a-real-credential"


def test_defaults_load_with_no_key():
    settings = Settings()

    assert settings.anthropic_api_key is None
    assert settings.configured is False
    assert settings.model == "claude-opus-5-6"
    assert settings.effort == "low"
    assert settings.timeout_seconds == 30.0
    assert settings.max_retries == 2
    assert settings.max_body_bytes == 65_536
    assert settings.max_tokens == 16_000
    assert settings.fallbacks == "off"


def test_key_is_a_secret_whose_repr_hides_the_value(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", MARKER_KEY)

    settings = Settings()

    assert isinstance(settings.anthropic_api_key, SecretStr)
    assert settings.configured is True
    assert settings.anthropic_api_key.get_secret_value() == MARKER_KEY
    assert MARKER_KEY not in repr(settings)
    assert MARKER_KEY not in str(settings)
    assert MARKER_KEY not in repr(settings.anthropic_api_key)


@pytest.mark.parametrize("value", ["", "   "])
def test_an_empty_key_counts_as_no_credential(monkeypatch, value):
    # `.env.example` ships `ANTHROPIC_API_KEY=`; copying it unchanged must not look configured.
    monkeypatch.setenv("ANTHROPIC_API_KEY", value)

    settings = Settings()

    assert settings.anthropic_api_key is None
    assert settings.configured is False


def test_every_setting_is_read_from_the_environment(monkeypatch):
    monkeypatch.setenv("FOUNDATIONS_MODEL", "claude-haiku-5-5")
    monkeypatch.setenv("FOUNDATIONS_EFFORT", "medium")
    monkeypatch.setenv("FOUNDATIONS_TIMEOUT_SECONDS", "12.5")
    monkeypatch.setenv("FOUNDATIONS_MAX_RETRIES", "0")
    monkeypatch.setenv("FOUNDATIONS_MAX_BODY_BYTES", "1024")
    monkeypatch.setenv("FOUNDATIONS_MAX_TOKENS", "4000")
    monkeypatch.setenv("FOUNDATIONS_FALLBACKS", "default")

    settings = Settings()

    assert settings.model == "claude-haiku-5-5"
    assert settings.effort == "medium"
    assert settings.timeout_seconds == 12.5
    assert settings.max_retries == 0
    assert settings.max_body_bytes == 1024
    assert settings.max_tokens == 4000
    assert settings.fallbacks == "default"


def test_a_dotenv_file_in_the_working_directory_is_ignored(monkeypatch, tmp_path):
    (tmp_path / ".env").write_text(
        f"ANTHROPIC_API_KEY={MARKER_KEY}\nFOUNDATIONS_MODEL=from-dotenv\nFOUNDATIONS_MAX_TOKENS=1\n"
    )
    monkeypatch.chdir(tmp_path)

    settings = Settings()

    assert settings.anthropic_api_key is None
    assert settings.model == "claude-opus-5-6"
    assert settings.max_tokens == 16_000


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("FOUNDATIONS_MAX_BODY_BYTES", "0"),
        ("FOUNDATIONS_MAX_TOKENS", "-1"),
        ("FOUNDATIONS_TIMEOUT_SECONDS", "0"),
        ("FOUNDATIONS_MAX_RETRIES", "-1"),
        ("FOUNDATIONS_FALLBACKS", "sometimes"),
    ],
)
def test_a_nonsense_limit_is_rejected(monkeypatch, name, value):
    monkeypatch.setenv(name, value)

    with pytest.raises(ValidationError):
        Settings()


def test_a_validation_error_does_not_show_the_key(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", MARKER_KEY)
    monkeypatch.setenv("FOUNDATIONS_MAX_TOKENS", "not-a-number")

    with pytest.raises(ValidationError) as excinfo:
        Settings()

    assert MARKER_KEY not in str(excinfo.value)
