"""SC-005, NFR-003: the pipeline loads no code from data and uses no network of its own (FR-011).

The sources are read with `ast`, not imported. A file that the plan lists and that is missing
fails the test, so the check cannot pass by looking at nothing.
"""

import ast
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PACKAGE = ROOT / "src" / "ragpipe"

# plan.md "Components".
PACKAGE_FILES = (
    "__init__.py",
    "__main__.py",
    "answer.py",
    "chunk.py",
    "cli.py",
    "config.py",
    "embed.py",
    "errors.py",
    "keyword.py",
    "parse.py",
    "pipeline.py",
    "rerank.py",
    "search.py",
    "store.py",
    "testsets.py",
    "tool.py",
)
MEASURES = ("rag_recall.py", "rag_answers.py")
FETCH = "rag_fetch_corpus.py"

# Modules that turn stored bytes into objects or code.
CODE_LOADING = ("pickle", "marshal", "shelve", "dill")
NETWORK = ("urllib", "requests", "httpx", "socket", "subprocess")
CALLS = ("eval", "exec")


def imported_modules(source: str) -> set[str]:
    """The top-level name of every module the source imports, wherever the import stands."""
    found: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            found |= {alias.name.split(".")[0] for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            found.add(node.module.split(".")[0])
    return found


def called_names(source: str) -> set[str]:
    """The names called as plain functions, such as `eval(...)`."""
    return {
        node.func.id
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
    }


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


# --- the two helpers find what they are for ---------------------------------------------------


def test_the_import_check_sees_every_form_of_import():
    source = (
        "import os\n"
        "import pickle as p\n"
        "from urllib.request import urlopen\n"
        "import xml.etree, socket\n"
        "def late():\n"
        "    import marshal\n"
        "    from subprocess import run\n"
        "from . import sibling\n"
        "from .shelve import thing\n"
    )
    assert imported_modules(source) == {
        "os",
        "pickle",
        "urllib",
        "xml",
        "socket",
        "marshal",
        "subprocess",
    }


def test_the_call_check_sees_eval_and_exec():
    source = "x = eval('1')\ndef f():\n    exec('pass')\nobj.eval('not a builtin call')\n"
    assert called_names(source) == {"eval", "exec"}
    assert called_names("evaluate = 1\nexecute()\n") == {"execute"}


# --- the sources ------------------------------------------------------------------------------


def test_every_file_of_the_plan_exists_and_no_other_module_is_in_the_package():
    on_disk = sorted(path.name for path in PACKAGE.glob("*.py"))
    assert on_disk == sorted(PACKAGE_FILES)
    assert [path for path in PACKAGE.rglob("*.py") if path.parent != PACKAGE] == []
    for name in (*MEASURES, FETCH):
        assert (ROOT / "exercises" / name).is_file()


@pytest.mark.parametrize("name", PACKAGE_FILES)
def test_a_package_file_loads_no_code_and_opens_no_connection(name):
    source = read(PACKAGE / name)
    assert imported_modules(source) & set(CODE_LOADING + NETWORK) == set()
    assert called_names(source) & set(CALLS) == set()


@pytest.mark.parametrize("name", MEASURES)
def test_a_measure_script_loads_no_code(name):
    source = read(ROOT / "exercises" / name)
    assert imported_modules(source) & set(CODE_LOADING) == set()
    assert called_names(source) & set(CALLS) == set()


def test_the_fetch_script_is_the_only_file_of_this_spec_that_imports_urllib():
    files = [PACKAGE / name for name in PACKAGE_FILES]
    files += [ROOT / "exercises" / name for name in (*MEASURES, FETCH)]
    with_urllib = [path.name for path in files if "urllib" in imported_modules(read(path))]
    assert with_urllib == [FETCH]
    fetch = read(ROOT / "exercises" / FETCH)
    assert imported_modules(fetch) & set(CODE_LOADING) == set()
    assert called_names(fetch) & set(CALLS) == set()
