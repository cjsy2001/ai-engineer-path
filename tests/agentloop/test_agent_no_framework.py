"""SC-018: the loop is written here, so no agent framework may be a dependency (FR-027).

CI runs this on every pull request (FR-029). It reads pyproject.toml and uv.lock only.
"""

import re
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]

FRAMEWORKS = (
    "langchain",
    "langchain-core",
    "langgraph",
    "llama-index",
    "crewai",
    "autogen",
    "pyautogen",
    "pydantic-ai",
    "openai-agents",
    "smolagents",
    "haystack-ai",
    "semantic-kernel",
    "claude-agent-sdk",
)


def normalise(name: str) -> str:
    """The package name as PyPI compares it: lower case, runs of `-`, `_` and `.` as one `-`."""
    return re.sub(r"[-_.]+", "-", name).lower()


def requirement_name(requirement: str) -> str:
    """The name part of a requirement such as `anthropic[bedrock]>=1.0; python_version > '3'`."""
    return normalise(re.match(r"[A-Za-z0-9][A-Za-z0-9._-]*", requirement.strip()).group(0))


def declared_names() -> set[str]:
    """Every dependency named in pyproject.toml: runtime, optional and dependency groups."""
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    requirements = list(project["project"].get("dependencies", []))
    for extra in project["project"].get("optional-dependencies", {}).values():
        requirements += extra
    for group in project.get("dependency-groups", {}).values():
        requirements += [item for item in group if isinstance(item, str)]
    return {requirement_name(item) for item in requirements}


def locked_names() -> set[str]:
    """Every package in uv.lock, direct or transitive."""
    lock = tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))
    return {normalise(package["name"]) for package in lock["package"]}


def test_requirement_name_drops_extras_versions_and_spelling():
    assert requirement_name("LangChain_Core[all]>=0.3; python_version > '3.11'") == "langchain-core"
    assert requirement_name("anthropic") == "anthropic"


@pytest.mark.parametrize("framework", FRAMEWORKS)
def test_no_agent_framework_is_declared_or_locked(framework):
    assert framework not in declared_names()
    assert framework not in locked_names()


def test_the_model_sdk_is_the_only_model_dependency_needed():
    assert "anthropic" in declared_names()
    assert "anthropic" in locked_names()
