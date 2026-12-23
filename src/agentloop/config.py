"""Agent settings, read from the process environment only, and the limits of one run.

There is no `env_file` on purpose, as in spec 001: the gitignored `.env` is loaded by the
command that starts the process (`uv run --env-file .env ...`), so a `.env` on the machine can
never reach a test. Defaults are the working figures of specs/002-agent-loop/research.md R-11.
"""

from dataclasses import dataclass, fields
from pathlib import Path

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


@dataclass(frozen=True)
class RunLimits:
    """What ends a run or bounds one call. Fixed before the run starts; every value is above 0."""

    max_steps: int = 10
    max_consecutive_errors: int = 3
    model_attempts: int = 3
    tool_attempts: int = 2
    tool_timeout_seconds: float = 10.0
    # Input plus output tokens, summed over the run.
    token_budget: int = 60_000
    time_limit_seconds: float = 120.0
    max_result_chars: int = 8_000

    def __post_init__(self) -> None:
        for field in fields(self):
            if not getattr(self, field.name) > 0:
                raise ValueError(f"{field.name} must be greater than 0")


class AgentSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="AGENT_", env_file=None, extra="ignore")

    # The one credential. It has no prefix because the SDK and the docs use this name.
    anthropic_api_key: SecretStr | None = Field(default=None, validation_alias="ANTHROPIC_API_KEY")

    model: str = "claude-opus-5-6"
    effort: str = "low"
    # A ceiling on thinking plus the reply of one model call, not a cost control.
    max_tokens: int = Field(default=16_000, gt=0)
    model_timeout_seconds: float = Field(default=60.0, gt=0)

    max_steps: int = Field(default=10, gt=0)
    max_consecutive_errors: int = Field(default=3, gt=0)
    model_attempts: int = Field(default=3, gt=0)
    tool_attempts: int = Field(default=2, gt=0)
    tool_timeout_seconds: float = Field(default=10.0, gt=0)
    token_budget: int = Field(default=60_000, gt=0)
    time_limit_seconds: float = Field(default=120.0, gt=0)
    max_result_chars: int = Field(default=8_000, gt=0)

    # Used only by the scenario script: it stops the set when the running cost reaches this.
    scenario_cost_ceiling_usd: float = Field(default=1.00, gt=0)

    # Read root of the sample tools, and the two places a run writes to (both gitignored).
    advisory_root: Path = Path("data/advisories")
    notes_root: Path = Path(".agent/triage")
    trace_dir: Path = Path(".agent/traces")

    @field_validator("anthropic_api_key", mode="before")
    @classmethod
    def _empty_key_is_no_key(cls, value: object) -> object:
        """`ANTHROPIC_API_KEY=` (as in .env.example) means no credential, not an empty one."""
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @property
    def configured(self) -> bool:
        """True when a model credential is present."""
        return self.anthropic_api_key is not None

    def limits(self) -> RunLimits:
        """The run limits of these settings, as a frozen value the loop cannot change."""
        return RunLimits(**{field.name: getattr(self, field.name) for field in fields(RunLimits)})
