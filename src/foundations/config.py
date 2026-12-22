"""Service settings, read from the process environment only.

There is no `env_file` on purpose. The gitignored `.env` is loaded by the command that starts
the process (`uv run --env-file .env ...`), so a `.env` on the machine can never reach a test.
"""

from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="FOUNDATIONS_", env_file=None, extra="ignore")

    # The one credential. It has no prefix because the SDK and the docs use this name.
    anthropic_api_key: SecretStr | None = Field(default=None, validation_alias="ANTHROPIC_API_KEY")

    model: str = "claude-opus-5-6"
    effort: str = "low"

    timeout_seconds: float = Field(default=30.0, gt=0)
    max_retries: int = Field(default=2, ge=0)
    max_body_bytes: int = Field(default=65_536, gt=0)
    # A ceiling on thinking plus the reply, not a cost control.
    max_tokens: int = Field(default=16_000, gt=0)

    # Server-side refusal fallback. Off until the SDK spike confirms the call shape.
    fallbacks: Literal["off", "default"] = "off"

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
