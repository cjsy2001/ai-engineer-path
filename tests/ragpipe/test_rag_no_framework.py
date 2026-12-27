"""FR-032, SC-016: the pipeline is this repo's code. No RAG or agent framework is a dependency."""

import re
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
FORBIDDEN = (
    "langchain",
    "langchain-core",
    "langgraph",
    "llama-index",
    "llama-index-core",
    "haystack-ai",
    "crewai",
    "autogen",
    "pyautogen",
    "pydantic-ai",
    "dspy",
    "ragas",
    "chromadb",
    "lancedb",
    "qdrant-client",
)
REQUIRED = ("sqlite-vec", "anthropic")


def canonical(name: str) -> str:
    """The package name as PyPI compares it: lower case, runs of `-`, `_` and `.` as one `-`."""
    return re.sub(r"[-_.]+", "-", name).lower()


def requirement_name(requirement: str) -> str:
    """`fastembed>=0.7; python_version < "3.14"` -> `fastembed`."""
    return canonical(re.split(r"[\s\[<>=!~;@]", requirement.strip(), maxsplit=1)[0])


def declared_names(pyproject_text: str) -> set[str]:
    """Every dependency named in pyproject.toml: the project's own and each group's."""
    data = tomllib.loads(pyproject_text)
    requirements = list(data.get("project", {}).get("dependencies", []))
    for group in data.get("dependency-groups", {}).values():
        requirements.extend(item for item in group if isinstance(item, str))
    return {requirement_name(item) for item in requirements}


def locked_names(lock_text: str) -> set[str]:
    """Every package in uv.lock, direct or transitive."""
    return {canonical(package["name"]) for package in tomllib.loads(lock_text).get("package", [])}


@pytest.fixture(scope="module")
def declared() -> set[str]:
    return declared_names((ROOT / "pyproject.toml").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def locked() -> set[str]:
    return locked_names((ROOT / "uv.lock").read_text(encoding="utf-8"))


@pytest.mark.parametrize("name", FORBIDDEN)
def test_no_framework_is_declared_or_locked(name: str, declared: set[str], locked: set[str]):
    assert name not in declared, f"{name} is a dependency in pyproject.toml"
    assert name not in locked, f"{name} is a locked package in uv.lock"


@pytest.mark.parametrize("name", REQUIRED)
def test_the_libraries_the_pipeline_uses_are_declared_and_locked(
    name: str, declared: set[str], locked: set[str]
):
    assert name in declared
    assert name in locked


def test_the_readers_find_a_framework_when_there_is_one():
    # The check must be able to fail: a framework in either file is seen, however it is spelled.
    pyproject = '[project]\ndependencies = ["LangChain_Core>=0.3", "anthropic"]\n'
    lock = '[[package]]\nname = "llama_index.core"\nversion = "1"\n'

    assert "langchain-core" in declared_names(pyproject)
    assert "llama-index-core" in locked_names(lock)


def test_a_dependency_group_is_read_too():
    pyproject = '[project]\ndependencies = []\n[dependency-groups]\nx = ["ragas[all]==1.0"]\n'

    assert declared_names(pyproject) == {"ragas"}
