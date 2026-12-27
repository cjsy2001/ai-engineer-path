"""RagSettings: environment only, with the defaults of research.md R-12 (FR-023, FR-030)."""

from pathlib import Path

import pytest
from pydantic import SecretStr, ValidationError

from foundations.config import Settings
from ragpipe.config import RagSettings

MARKER_KEY = "marker-key-not-a-real-credential"

DEFAULTS = {
    "corpus_root": Path("data/corpus/osv"),
    "index_dir": Path(".rag/index"),
    "max_file_bytes": 1_000_000,
    "embedding_model": "BAAI/bge-base-en-v1.5",
    "reranker_model": "Xenova/ms-marco-MiniLM-L-6-v2",
    "rerank": "on",
    "chunk_strategy": "section",
    "chunk_size": 800,
    "chunk_overlap": 100,
    "search_k": 20,
    "rerank_n": 5,
    "score_floor": 0.60,
    "context_max_chars": 6_000,
    "max_question_chars": 1_000,
    "model": "claude-opus-5-6",
    "effort": "low",
    "max_tokens": 16_000,
    "timeout_seconds": 60.0,
    "max_retries": 2,
    "answer_cost_ceiling_usd": 1.00,
}

# (environment name, value, attribute, expected)
OVERRIDES = [
    ("RAG_CORPUS_ROOT", "/srv/corpus", "corpus_root", Path("/srv/corpus")),
    ("RAG_INDEX_DIR", "out/index", "index_dir", Path("out/index")),
    ("RAG_MAX_FILE_BYTES", "2048", "max_file_bytes", 2048),
    ("RAG_EMBEDDING_MODEL", "BAAI/bge-small-en-v1.5", "embedding_model", "BAAI/bge-small-en-v1.5"),
    ("RAG_RERANKER_MODEL", "BAAI/bge-reranker-base", "reranker_model", "BAAI/bge-reranker-base"),
    ("RAG_RERANK", "off", "rerank", "off"),
    ("RAG_CHUNK_STRATEGY", "fixed", "chunk_strategy", "fixed"),
    ("RAG_CHUNK_SIZE", "400", "chunk_size", 400),
    ("RAG_CHUNK_OVERLAP", "0", "chunk_overlap", 0),
    ("RAG_SEARCH_K", "50", "search_k", 50),
    ("RAG_RERANK_N", "3", "rerank_n", 3),
    ("RAG_SCORE_FLOOR", "0.45", "score_floor", 0.45),
    ("RAG_CONTEXT_MAX_CHARS", "3000", "context_max_chars", 3000),
    ("RAG_MAX_QUESTION_CHARS", "200", "max_question_chars", 200),
    ("RAG_MODEL", "claude-haiku-5-5", "model", "claude-haiku-5-5"),
    ("RAG_EFFORT", "medium", "effort", "medium"),
    ("RAG_MAX_TOKENS", "2000", "max_tokens", 2000),
    ("RAG_TIMEOUT_SECONDS", "15", "timeout_seconds", 15.0),
    ("RAG_MAX_RETRIES", "0", "max_retries", 0),
    ("RAG_ANSWER_COST_CEILING_USD", "0.25", "answer_cost_ceiling_usd", 0.25),
]

# (environment name, a value that must be refused)
REJECTED = [
    ("RAG_MAX_FILE_BYTES", "0"),
    ("RAG_EMBEDDING_MODEL", ""),
    ("RAG_RERANKER_MODEL", ""),
    ("RAG_RERANK", "yes"),
    ("RAG_CHUNK_STRATEGY", "sentence"),
    ("RAG_CHUNK_SIZE", "0"),
    ("RAG_CHUNK_SIZE", "100"),  # not greater than the default overlap of 100
    ("RAG_CHUNK_OVERLAP", "-1"),
    ("RAG_CHUNK_OVERLAP", "800"),  # not smaller than the default size of 800
    ("RAG_SEARCH_K", "4"),  # under the default rerank_n of 5
    ("RAG_SEARCH_K", "0"),
    ("RAG_RERANK_N", "0"),
    ("RAG_RERANK_N", "21"),  # over the default search_k of 20
    ("RAG_SCORE_FLOOR", "-0.1"),
    ("RAG_SCORE_FLOOR", "1.1"),
    ("RAG_CONTEXT_MAX_CHARS", "0"),
    ("RAG_MAX_QUESTION_CHARS", "0"),
    ("RAG_MODEL", ""),
    ("RAG_MAX_TOKENS", "0"),
    ("RAG_TIMEOUT_SECONDS", "0"),
    ("RAG_MAX_RETRIES", "-1"),
    ("RAG_ANSWER_COST_CEILING_USD", "0"),
    ("RAG_CHUNK_SIZE", "many"),
]


@pytest.fixture(autouse=True)
def no_rag_environment(monkeypatch):
    """A developer's shell may export RAG_ values; the defaults are tested without them."""
    import os

    for name in list(os.environ):
        if name.startswith(("RAG_", "FOUNDATIONS_")):
            monkeypatch.delenv(name)


def test_the_defaults_are_those_of_the_research():
    settings = RagSettings()

    assert settings.model_dump(exclude={"anthropic_api_key"}) == DEFAULTS
    assert settings.anthropic_api_key is None
    assert settings.configured is False


def test_the_overrides_table_covers_every_setting():
    assert {attribute for _, _, attribute, _ in OVERRIDES} == set(DEFAULTS)


@pytest.mark.parametrize(("name", "value", "attribute", "expected"), OVERRIDES)
def test_each_setting_is_read_from_the_environment(monkeypatch, name, value, attribute, expected):
    monkeypatch.setenv(name, value)

    assert getattr(RagSettings(), attribute) == expected


@pytest.mark.parametrize(("name", "value"), REJECTED)
def test_a_value_outside_its_range_is_refused(monkeypatch, name, value):
    monkeypatch.setenv(name, value)

    with pytest.raises(ValidationError):
        RagSettings()


def test_the_bounds_that_are_allowed(monkeypatch):
    monkeypatch.setenv("RAG_SCORE_FLOOR", "0")
    monkeypatch.setenv("RAG_SEARCH_K", "5")
    monkeypatch.setenv("RAG_RERANK_N", "5")
    monkeypatch.setenv("RAG_CHUNK_SIZE", "101")

    settings = RagSettings()

    assert (settings.score_floor, settings.search_k, settings.chunk_size) == (0.0, 5, 101)
    monkeypatch.setenv("RAG_SCORE_FLOOR", "1")
    assert RagSettings().score_floor == 1.0


def test_the_key_is_read_without_a_prefix_and_is_secret(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", MARKER_KEY)

    settings = RagSettings()

    assert isinstance(settings.anthropic_api_key, SecretStr)
    assert settings.anthropic_api_key.get_secret_value() == MARKER_KEY
    assert settings.configured is True
    assert MARKER_KEY not in repr(settings)
    assert MARKER_KEY not in str(settings)
    assert MARKER_KEY not in settings.model_dump_json()


@pytest.mark.parametrize("value", ["", "   "])
def test_an_empty_key_means_no_key(monkeypatch, value):
    monkeypatch.setenv("ANTHROPIC_API_KEY", value)

    settings = RagSettings()

    assert settings.anthropic_api_key is None
    assert settings.configured is False


def test_a_dot_env_file_in_the_working_directory_is_not_read(monkeypatch, tmp_path):
    (tmp_path / ".env").write_text(
        f"ANTHROPIC_API_KEY={MARKER_KEY}\nRAG_CHUNK_SIZE=123\nRAG_MODEL=from-the-file\n",
        encoding="utf-8",
    )
    monkeypatch.chdir(tmp_path)

    settings = RagSettings()

    assert settings.anthropic_api_key is None
    assert settings.chunk_size == 800
    assert settings.model == "claude-opus-5-6"


def test_other_variables_are_ignored(monkeypatch):
    monkeypatch.setenv("RAG_NOT_A_SETTING", "x")
    monkeypatch.setenv("AGENT_MODEL", "another-model")

    assert RagSettings().model == "claude-opus-5-6"


def test_model_settings_carries_the_rag_values_and_the_key_to_the_client_of_spec_001(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", MARKER_KEY)
    monkeypatch.setenv("RAG_MODEL", "claude-haiku-5-5")
    monkeypatch.setenv("RAG_EFFORT", "medium")
    monkeypatch.setenv("RAG_MAX_TOKENS", "2000")
    monkeypatch.setenv("RAG_TIMEOUT_SECONDS", "15")
    monkeypatch.setenv("RAG_MAX_RETRIES", "0")
    # The service's own variables must not win over the pipeline's.
    monkeypatch.setenv("FOUNDATIONS_MODEL", "the-service-model")
    monkeypatch.setenv("FOUNDATIONS_MAX_TOKENS", "7")

    model_settings = RagSettings().model_settings()

    assert isinstance(model_settings, Settings)
    assert model_settings.anthropic_api_key.get_secret_value() == MARKER_KEY
    assert model_settings.model == "claude-haiku-5-5"
    assert model_settings.effort == "medium"
    assert model_settings.max_tokens == 2000
    assert model_settings.timeout_seconds == 15.0
    assert model_settings.max_retries == 0
    assert MARKER_KEY not in repr(model_settings)


def test_model_settings_without_a_key_is_not_configured():
    model_settings = RagSettings().model_settings()

    assert model_settings.anthropic_api_key is None
    assert model_settings.configured is False
