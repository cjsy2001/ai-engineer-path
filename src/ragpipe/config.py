"""Pipeline settings, read from the process environment only (research.md R-12).

There is no `env_file` on purpose, as in specs 001 and 002: the gitignored `.env` is loaded by
the command that starts the process (`uv run --env-file .env ...`), so a `.env` on the machine
can never reach a test. Every default is a working figure of research.md R-12.
"""

from pathlib import Path
from typing import Literal, Self

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from foundations.config import Settings


class RagSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="RAG_", env_file=None, extra="ignore")

    # The one credential. It has no prefix because the SDK and the docs use this name.
    anthropic_api_key: SecretStr | None = Field(default=None, validation_alias="ANTHROPIC_API_KEY")

    # The corpus is read from the first; the index is written under the second (gitignored).
    corpus_root: Path = Path("data/corpus/osv")
    index_dir: Path = Path(".rag/index")
    max_file_bytes: int = Field(default=1_000_000, gt=0)

    # Local models, loaded through fastembed on first use.
    embedding_model: str = Field(default="BAAI/bge-base-en-v1.5", min_length=1)
    reranker_model: str = Field(default="Xenova/ms-marco-MiniLM-L-6-v2", min_length=1)
    rerank: Literal["on", "off"] = "on"

    # Sizes are in characters.
    chunk_strategy: Literal["fixed", "section"] = "section"
    chunk_size: int = Field(default=800, gt=0)
    chunk_overlap: int = Field(default=100, ge=0)

    # Search returns `search_k` candidates and reranking keeps `rerank_n`.
    search_k: int = Field(default=20, ge=1)
    rerank_n: int = Field(default=5, ge=1)

    # Cosine similarity under which the answer step declines with no model call (FR-021).
    score_floor: float = Field(default=0.60, ge=0, le=1)
    context_max_chars: int = Field(default=6_000, gt=0)
    max_question_chars: int = Field(default=1_000, gt=0)

    model: str = Field(default="claude-opus-5-6", min_length=1)
    effort: str = Field(default="low", min_length=1)
    # A ceiling on thinking plus the reply of one model call, not a cost control.
    max_tokens: int = Field(default=16_000, gt=0)
    timeout_seconds: float = Field(default=60.0, gt=0)
    max_retries: int = Field(default=2, ge=0)

    # Used only by the answer measure: it stops when the running cost reaches this.
    answer_cost_ceiling_usd: float = Field(default=1.00, gt=0)

    @field_validator("anthropic_api_key", mode="before")
    @classmethod
    def _empty_key_is_no_key(cls, value: object) -> object:
        """`ANTHROPIC_API_KEY=` (as in .env.example) means no credential, not an empty one."""
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @model_validator(mode="after")
    def _sizes_fit_each_other(self) -> Self:
        if not self.chunk_size > self.chunk_overlap:
            raise ValueError("chunk_size must be greater than chunk_overlap")
        if not self.search_k >= self.rerank_n:
            raise ValueError("search_k must be at least rerank_n")
        return self

    @property
    def configured(self) -> bool:
        """True when a model credential is present."""
        return self.anthropic_api_key is not None

    def model_settings(self) -> Settings:
        """The settings of spec 001's model client, built from the RAG values and the key."""
        return Settings(
            ANTHROPIC_API_KEY=self.anthropic_api_key,
            model=self.model,
            effort=self.effort,
            max_tokens=self.max_tokens,
            timeout_seconds=self.timeout_seconds,
            max_retries=self.max_retries,
        )
