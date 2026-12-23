"""AgentSettings and RunLimits: environment only, defaults of research.md R-11 (FR-006, FR-007)."""

import dataclasses
from pathlib import Path

import pytest
from pydantic import SecretStr, ValidationError

from agentloop.config import AgentSettings, RunLimits

MARKER_KEY = "marker-key-not-a-real-credential"

# (environment name, value, attribute, expected)
OVERRIDES = [
    ("AGENT_MODEL", "claude-haiku-5-5", "model", "claude-haiku-5-5"),
    ("AGENT_EFFORT", "medium", "effort", "medium"),
    ("AGENT_MAX_TOKENS", "2000", "max_tokens", 2000),
    ("AGENT_MAX_STEPS", "4", "max_steps", 4),
    ("AGENT_MAX_CONSECUTIVE_ERRORS", "2", "max_consecutive_errors", 2),
    ("AGENT_MODEL_ATTEMPTS", "5", "model_attempts", 5),
    ("AGENT_TOOL_ATTEMPTS", "1", "tool_attempts", 1),
    ("AGENT_TOOL_TIMEOUT_SECONDS", "0.5", "tool_timeout_seconds", 0.5),
    ("AGENT_TOKEN_BUDGET", "9000", "token_budget", 9000),
    ("AGENT_TIME_LIMIT_SECONDS", "30", "time_limit_seconds", 30.0),
    ("AGENT_MAX_RESULT_CHARS", "500", "max_result_chars", 500),
    ("AGENT_MODEL_TIMEOUT_SECONDS", "15", "model_timeout_seconds", 15.0),
    ("AGENT_SCENARIO_COST_CEILING_USD", "0.25", "scenario_cost_ceiling_usd", 0.25),
    ("AGENT_ADVISORY_ROOT", "/srv/advisories", "advisory_root", Path("/srv/advisories")),
    ("AGENT_NOTES_ROOT", "out/notes", "notes_root", Path("out/notes")),
    ("AGENT_TRACE_DIR", "out/traces", "trace_dir", Path("out/traces")),
]

NUMERIC = [
    "AGENT_MAX_TOKENS",
    "AGENT_MAX_STEPS",
    "AGENT_MAX_CONSECUTIVE_ERRORS",
    "AGENT_MODEL_ATTEMPTS",
    "AGENT_TOOL_ATTEMPTS",
    "AGENT_TOOL_TIMEOUT_SECONDS",
    "AGENT_TOKEN_BUDGET",
    "AGENT_TIME_LIMIT_SECONDS",
    "AGENT_MAX_RESULT_CHARS",
    "AGENT_MODEL_TIMEOUT_SECONDS",
    "AGENT_SCENARIO_COST_CEILING_USD",
]


@pytest.fixture(autouse=True)
def no_agent_environment(monkeypatch):
    """A developer's shell may export AGENT_ values; the defaults are tested without them."""
    for name, *_ in OVERRIDES:
        monkeypatch.delenv(name, raising=False)


def test_defaults_load_with_no_key():
    settings = AgentSettings()

    assert settings.anthropic_api_key is None
    assert settings.configured is False
    assert settings.model == "claude-opus-5-6"
    assert settings.effort == "low"
    assert settings.max_tokens == 16_000
    assert settings.max_steps == 10
    assert settings.max_consecutive_errors == 3
    assert settings.model_attempts == 3
    assert settings.tool_attempts == 2
    assert settings.tool_timeout_seconds == 10.0
    assert settings.token_budget == 60_000
    assert settings.time_limit_seconds == 120.0
    assert settings.max_result_chars == 8_000
    assert settings.model_timeout_seconds == 60.0
    assert settings.scenario_cost_ceiling_usd == 1.00
    assert settings.advisory_root == Path("data/advisories")
    assert settings.notes_root == Path(".agent/triage")
    assert settings.trace_dir == Path(".agent/traces")


def test_the_defaults_match_env_example():
    # .env.example documents the defaults; the two must not drift apart.
    example = Path(__file__).resolve().parents[2] / ".env.example"
    documented = dict(
        line.split("=", 1)
        for line in example.read_text(encoding="utf-8").splitlines()
        if line.startswith("AGENT_")
    )
    settings = AgentSettings()

    assert set(documented) == {name for name, *_ in OVERRIDES}
    for name, _, attribute, _ in OVERRIDES:
        default = getattr(settings, attribute)
        assert type(default)(documented[name]) == default, name


@pytest.mark.parametrize(("name", "value", "attribute", "expected"), OVERRIDES)
def test_every_setting_is_read_from_the_environment(monkeypatch, name, value, attribute, expected):
    monkeypatch.setenv(name, value)

    assert getattr(AgentSettings(), attribute) == expected


@pytest.mark.parametrize("name", NUMERIC)
@pytest.mark.parametrize("value", ["0", "-1"])
def test_a_numeric_setting_must_be_greater_than_zero(monkeypatch, name, value):
    monkeypatch.setenv(name, value)

    with pytest.raises(ValidationError):
        AgentSettings()


def test_key_is_a_secret_whose_repr_hides_the_value(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", MARKER_KEY)

    settings = AgentSettings()

    assert isinstance(settings.anthropic_api_key, SecretStr)
    assert settings.configured is True
    assert settings.anthropic_api_key.get_secret_value() == MARKER_KEY
    assert MARKER_KEY not in repr(settings)
    assert MARKER_KEY not in str(settings)
    assert MARKER_KEY not in repr(settings.limits())


@pytest.mark.parametrize("value", ["", "   "])
def test_an_empty_key_counts_as_no_credential(monkeypatch, value):
    monkeypatch.setenv("ANTHROPIC_API_KEY", value)

    settings = AgentSettings()

    assert settings.anthropic_api_key is None
    assert settings.configured is False


def test_the_key_is_not_read_with_the_agent_prefix(monkeypatch):
    monkeypatch.setenv("AGENT_ANTHROPIC_API_KEY", MARKER_KEY)

    assert AgentSettings().anthropic_api_key is None


def test_a_dotenv_file_in_the_working_directory_is_not_read(monkeypatch, tmp_path):
    (tmp_path / ".env").write_text(
        f"ANTHROPIC_API_KEY={MARKER_KEY}\nAGENT_MAX_STEPS=99\n", encoding="utf-8"
    )
    monkeypatch.chdir(tmp_path)

    settings = AgentSettings()

    assert settings.anthropic_api_key is None
    assert settings.max_steps == 10


def test_an_unknown_agent_variable_is_ignored(monkeypatch):
    monkeypatch.setenv("AGENT_NO_SUCH_SETTING", "1")

    assert AgentSettings().max_steps == 10


def test_limits_carries_the_eight_run_limits(monkeypatch):
    monkeypatch.setenv("AGENT_MAX_STEPS", "4")
    monkeypatch.setenv("AGENT_TOOL_TIMEOUT_SECONDS", "0.5")

    limits = AgentSettings().limits()

    assert limits == RunLimits(
        max_steps=4,
        max_consecutive_errors=3,
        model_attempts=3,
        tool_attempts=2,
        tool_timeout_seconds=0.5,
        token_budget=60_000,
        time_limit_seconds=120.0,
        max_result_chars=8_000,
    )


def test_run_limits_default_to_the_settings_defaults():
    assert RunLimits() == AgentSettings().limits()


def test_run_limits_are_frozen():
    limits = RunLimits()

    with pytest.raises(dataclasses.FrozenInstanceError):
        limits.max_steps = 100


@pytest.mark.parametrize("field", [field.name for field in dataclasses.fields(RunLimits)])
@pytest.mark.parametrize("value", [0, -1])
def test_run_limits_built_directly_reject_a_value_that_is_not_positive(field, value):
    with pytest.raises(ValueError, match=field):
        RunLimits(**{field: value})
