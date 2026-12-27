"""`python -m ragpipe`: the commands, with the fakes passed in (FR-002, FR-009, FR-030)."""

import json
import re
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

from ragpipe.cli import main
from ragpipe.embed import FakeEmbedder
from ragpipe.errors import IndexCorruptError, IndexMismatchError
from ragpipe.parse import SkippedFile
from ragpipe.pipeline import build_index, index_path
from ragpipe.store import BuildReport, VectorIndex

ALPHA = "GHSA-aaaa-1111-0001"
ZETA = "GHSA-ffff-6666-0006"


@pytest.fixture(autouse=True)
def no_real_model(monkeypatch):
    """No test of this file may load a local model or make the real model client.

    A test that needs one of the three replaces it with its own stand-in.
    """
    import ragpipe.cli as cli

    def refuse(*args, **kwargs):
        raise AssertionError("a real model was about to be loaded in a test")

    for name in ("FastembedEmbedder", "FastembedReranker", "ClaudeClient"):
        monkeypatch.setattr(cli, name, refuse)


@pytest.fixture
def env(corpus_dir: Path, tmp_path: Path, monkeypatch) -> Path:
    """The environment of a command: the fixture corpus and an index directory under tmp_path."""
    import os

    for name in list(os.environ):
        if name.startswith("RAG_"):
            monkeypatch.delenv(name)
    index_dir = tmp_path / "index"
    monkeypatch.setenv("RAG_CORPUS_ROOT", str(corpus_dir))
    monkeypatch.setenv("RAG_INDEX_DIR", str(index_dir))
    return index_dir


def run(capsys, argv, **fakes) -> tuple[int, str, str]:
    code = main(argv, **fakes)
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def figures(out: str) -> dict[str, str]:
    return dict(line.split(": ", 1) for line in out.splitlines() if ": " in line)


def chunk_count(path: Path) -> int:
    db = sqlite3.connect(path)
    try:
        return db.execute("select count(*) from chunks").fetchone()[0]
    finally:
        db.close()


def meta_of(path: Path) -> dict[str, str]:
    db = sqlite3.connect(path)
    try:
        return dict(db.execute("select key, value from meta"))
    finally:
        db.close()


class RaisingEmbedder(FakeEmbedder):
    def embed_documents(self, texts):
        raise RuntimeError("secret detail that must not be printed\nTraceback (fake)")


# --- build_index ------------------------------------------------------------------------------


def test_build_index_builds_the_configured_strategy(rag_settings, fake_embedder):
    report, skipped = build_index(rag_settings, fake_embedder)
    assert isinstance(report, BuildReport)
    assert skipped == []
    assert report.documents == 6
    assert report.added > 6 and report.kept == 0 and report.removed == 0
    path = index_path(rag_settings, "section")
    assert path == rag_settings.index_dir / "section.db"
    assert chunk_count(path) == report.added
    meta = meta_of(path)
    assert (meta["strategy"], meta["chunk_size"], meta["chunk_overlap"]) == (
        "section",
        "800",
        "100",
    )
    assert not (rag_settings.index_dir / "fixed.db").exists()


def test_build_index_takes_the_strategy_it_is_given(rag_settings, fake_embedder):
    report, _ = build_index(rag_settings, fake_embedder, "fixed")
    assert meta_of(rag_settings.index_dir / "fixed.db")["strategy"] == "fixed"
    assert chunk_count(rag_settings.index_dir / "fixed.db") == report.added
    assert not (rag_settings.index_dir / "section.db").exists()


def test_build_index_refuses_an_unknown_strategy(rag_settings, fake_embedder):
    with pytest.raises(ValueError):
        build_index(rag_settings, fake_embedder, "../../outside")
    assert not rag_settings.index_dir.exists()


@pytest.mark.parametrize("strategy", ["../../outside", "section.db", "", "Section", "/tmp/x"])
def test_index_path_takes_only_the_two_strategy_names(rag_settings, strategy):
    with pytest.raises(ValueError):
        index_path(rag_settings, strategy)


def test_a_second_build_adds_nothing(rag_settings, fake_embedder):
    first, _ = build_index(rag_settings, fake_embedder)
    second, _ = build_index(rag_settings, fake_embedder)
    assert (second.added, second.kept, second.removed) == (0, first.added, 0)


def test_build_index_reports_skipped_files_and_builds_the_rest(
    rag_settings, fake_embedder, corpus_dir
):
    (corpus_dir / "GHSA-zzzz-9999-0009.json").write_text("{ not json", encoding="utf-8")
    report, skipped = build_index(rag_settings, fake_embedder)
    assert skipped == [SkippedFile("GHSA-zzzz-9999-0009.json", "not_json")]
    assert report.documents == 6


def test_changed_chunk_settings_rewrite_the_meta(rag_settings, fake_embedder):
    first, _ = build_index(rag_settings, fake_embedder)
    smaller = rag_settings.model_copy(update={"chunk_size": 300, "chunk_overlap": 30})
    second, _ = build_index(smaller, fake_embedder)
    assert second.removed == first.added and second.kept == 0 and second.added > first.added
    meta = meta_of(index_path(rag_settings, "section"))
    assert (meta["chunk_size"], meta["chunk_overlap"]) == ("300", "30")


def test_build_index_raises_the_mismatch_and_rebuild_replaces_the_file(rag_settings, fake_embedder):
    build_index(rag_settings, fake_embedder)
    other = FakeEmbedder(dimension=32)
    with pytest.raises(IndexMismatchError) as caught:
        build_index(rag_settings, other)
    assert caught.value.key == "embedding_model"
    report, _ = build_index(rag_settings, other, rebuild=True)
    assert report.kept == 0 and report.added > 0
    assert meta_of(index_path(rag_settings, "section"))["dimension"] == "32"


def test_a_directory_in_place_of_the_index_file_is_refused(rag_settings, fake_embedder):
    index_path(rag_settings, "section").mkdir(parents=True)
    for rebuild in (False, True):
        with pytest.raises(IndexCorruptError):
            build_index(rag_settings, fake_embedder, rebuild=rebuild)
    assert index_path(rag_settings, "section").is_dir()


# --- the build command ------------------------------------------------------------------------


def test_build_prints_what_it_did_and_exits_0(capsys, env, fake_embedder):
    code, out, err = run(capsys, ["build"], embedder=fake_embedder)
    assert code == 0
    assert err == ""
    shown = figures(out)
    assert shown["strategy"] == "section"
    assert shown["documents"] == "6"
    assert int(shown["chunks added"]) == chunk_count(env / "section.db") > 6
    assert shown["chunks kept"] == "0"
    assert shown["chunks removed"] == "0"
    assert re.fullmatch(r"\d+\.\d", shown["seconds"])
    assert shown["skipped files"] == "0"
    assert shown["index"].endswith("section.db")


def test_a_second_build_prints_0_added(capsys, env, fake_embedder):
    _, first, _ = run(capsys, ["build"], embedder=fake_embedder)
    code, second, _ = run(capsys, ["build"], embedder=fake_embedder)
    assert code == 0
    assert figures(second)["chunks added"] == "0"
    assert figures(second)["chunks kept"] == figures(first)["chunks added"]
    assert figures(second)["chunks removed"] == "0"


def test_build_takes_the_strategy_option(capsys, env, fake_embedder):
    code, out, _ = run(capsys, ["build", "--strategy", "fixed"], embedder=fake_embedder)
    assert code == 0
    assert figures(out)["strategy"] == "fixed"
    assert (env / "fixed.db").is_file() and not (env / "section.db").exists()


def test_the_strategy_comes_from_the_settings_when_no_option_is_given(
    capsys, env, fake_embedder, monkeypatch
):
    monkeypatch.setenv("RAG_CHUNK_STRATEGY", "fixed")
    code, out, _ = run(capsys, ["build"], embedder=fake_embedder)
    assert code == 0 and figures(out)["strategy"] == "fixed"


def test_a_removed_and_a_changed_document_show_in_the_counts(
    capsys, env, fake_embedder, corpus_dir
):
    run(capsys, ["build"], embedder=fake_embedder)
    (corpus_dir / f"{ZETA}.json").unlink()
    record = json.loads((corpus_dir / f"{ALPHA}.json").read_text(encoding="utf-8"))
    record["summary"] += " (updated)"
    (corpus_dir / f"{ALPHA}.json").write_text(json.dumps(record), encoding="utf-8")
    code, out, _ = run(capsys, ["build"], embedder=fake_embedder)
    shown = figures(out)
    assert code == 0
    assert shown["documents"] == "5"
    assert int(shown["chunks added"]) > 0
    assert int(shown["chunks removed"]) > int(shown["chunks added"])
    assert int(shown["chunks kept"]) > 0


def test_a_skipped_file_stops_the_build_with_exit_1(capsys, env, fake_embedder, corpus_dir):
    (corpus_dir / "GHSA-zzzz-9999-0009.json").write_text("{ not json", encoding="utf-8")
    (corpus_dir / "GHSA-yyyy-8888-0008.json").write_text("[]", encoding="utf-8")
    code, out, err = run(capsys, ["build"], embedder=fake_embedder)
    assert code == 1
    assert "skipped: GHSA-yyyy-8888-0008.json: not_an_object" in out
    assert "skipped: GHSA-zzzz-9999-0009.json: not_json" in out
    assert "chunks added" not in out
    assert "--allow-skipped" in err and err.count("\n") == 1
    assert not env.exists(), "nothing is built"


def test_a_skipped_file_does_not_load_the_embedding_model(capsys, env, corpus_dir, monkeypatch):
    """Without an embedder passed in, the real one is made only when the build goes ahead."""
    import ragpipe.cli as cli

    def no_model(name):
        raise AssertionError("the embedding model was loaded")

    monkeypatch.setattr(cli, "FastembedEmbedder", no_model)
    (corpus_dir / "GHSA-zzzz-9999-0009.json").write_text("{ not json", encoding="utf-8")
    code, _, _ = run(capsys, ["build"])
    assert code == 1


def test_allow_skipped_builds_from_the_rest_and_still_prints_them(
    capsys, env, fake_embedder, corpus_dir
):
    (corpus_dir / "GHSA-zzzz-9999-0009.json").write_text("{ not json", encoding="utf-8")
    code, out, err = run(capsys, ["build", "--allow-skipped"], embedder=fake_embedder)
    assert code == 0 and err == ""
    assert "skipped: GHSA-zzzz-9999-0009.json: not_json" in out
    shown = figures(out)
    assert shown["documents"] == "6" and shown["skipped files"] == "1"
    assert out.index("skipped: ") < out.index("documents: ")


def test_a_file_name_with_control_characters_is_printed_safely(
    capsys, env, fake_embedder, corpus_dir
):
    (corpus_dir / "GHSA-\x1b[2J-bad.json").write_text("{ not json", encoding="utf-8")
    code, out, _ = run(capsys, ["build", "--allow-skipped"], embedder=fake_embedder)
    assert code == 0
    assert "\x1b" not in out
    assert "skipped: GHSA-?[2J-bad.json: not_json" in out


def test_a_mismatch_is_exit_2_and_one_line(capsys, env, fake_embedder):
    run(capsys, ["build"], embedder=fake_embedder)
    before = (env / "section.db").read_bytes()
    code, out, err = run(capsys, ["build"], embedder=FakeEmbedder(dimension=32))
    assert code == 2
    assert out == ""
    assert err.startswith("ragpipe: ") and err.count("\n") == 1
    assert "embedding_model" in err and "fake-64" in err and "fake-32" in err
    assert "--rebuild" in err
    assert (env / "section.db").read_bytes() == before


def test_rebuild_replaces_the_index_and_removes_no_other_file(capsys, env, fake_embedder):
    run(capsys, ["build"], embedder=fake_embedder)
    run(capsys, ["build", "--strategy", "fixed"], embedder=fake_embedder)
    fixed_before = (env / "fixed.db").read_bytes()
    (env / "notes.txt").write_text("keep me", encoding="utf-8")
    (env / "section.db.bak").write_text("keep me too", encoding="utf-8")
    (env / "sub").mkdir()
    (env / "sub" / "section.db").write_text("and me", encoding="utf-8")
    outside = env.parent / "section.db"
    outside.write_text("outside the index directory", encoding="utf-8")
    listing = sorted(p.relative_to(env).as_posix() for p in env.rglob("*"))

    code, out, err = run(capsys, ["build", "--rebuild"], embedder=FakeEmbedder(dimension=32))
    assert code == 0 and err == ""
    shown = figures(out)
    assert shown["chunks kept"] == "0" and shown["chunks removed"] == "0"
    assert int(shown["chunks added"]) > 0
    assert meta_of(env / "section.db")["embedding_model"] == "fake-32"
    assert sorted(p.relative_to(env).as_posix() for p in env.rglob("*")) == listing
    assert (env / "fixed.db").read_bytes() == fixed_before
    assert (env / "notes.txt").read_text(encoding="utf-8") == "keep me"
    assert (env / "section.db.bak").read_text(encoding="utf-8") == "keep me too"
    assert (env / "sub" / "section.db").read_text(encoding="utf-8") == "and me"
    assert outside.read_text(encoding="utf-8") == "outside the index directory"


def test_rebuild_with_no_index_yet_just_builds(capsys, env, fake_embedder):
    code, out, _ = run(capsys, ["build", "--rebuild"], embedder=fake_embedder)
    assert code == 0 and int(figures(out)["chunks added"]) > 0


def test_rebuild_with_a_skipped_file_deletes_nothing(capsys, env, fake_embedder, corpus_dir):
    run(capsys, ["build"], embedder=fake_embedder)
    before = (env / "section.db").read_bytes()
    (corpus_dir / "GHSA-zzzz-9999-0009.json").write_text("{ not json", encoding="utf-8")
    code, _, _ = run(capsys, ["build", "--rebuild"], embedder=fake_embedder)
    assert code == 1
    assert (env / "section.db").read_bytes() == before


def test_a_corrupt_index_is_exit_2(capsys, env, fake_embedder):
    env.mkdir()
    (env / "section.db").write_text("not a database\n" * 100, encoding="utf-8")
    code, out, err = run(capsys, ["build"], embedder=fake_embedder)
    assert code == 2 and out == ""
    assert err.startswith("ragpipe: ") and err.count("\n") == 1 and "section.db" in err


def test_an_embedder_that_raises_is_exit_2_with_the_error_type_and_no_traceback(capsys, env):
    code, out, err = run(capsys, ["build"], embedder=RaisingEmbedder())
    assert code == 2
    assert out == ""
    assert err.startswith("ragpipe: ") and err.count("\n") == 1
    assert "RuntimeError" in err
    assert "Traceback" not in err and "secret detail" not in err


def test_an_interrupted_build_is_continued_by_the_next(capsys, env, corpus_dir, monkeypatch):
    monkeypatch.setenv("RAG_CHUNK_SIZE", "80")
    monkeypatch.setenv("RAG_CHUNK_OVERLAP", "10")

    class StopsOnSecondBatch(FakeEmbedder):
        calls = 0

        def embed_documents(self, texts):
            self.calls += 1
            if self.calls == 2:
                raise OSError("stopped")
            return super().embed_documents(texts)

    code, _, err = run(capsys, ["build"], embedder=StopsOnSecondBatch())
    assert code == 2 and "OSError" in err
    assert chunk_count(env / "section.db") == 32
    code, out, _ = run(capsys, ["build"], embedder=FakeEmbedder())
    shown = figures(out)
    assert code == 0 and shown["chunks kept"] == "32" and int(shown["chunks added"]) > 32


def test_a_link_out_of_the_corpus_root_is_exit_2(capsys, env, fake_embedder, corpus_dir, tmp_path):
    outside = tmp_path / "outside.json"
    outside.write_text("{}", encoding="utf-8")
    (corpus_dir / "GHSA-link-0000-0001.json").symlink_to(outside)
    code, out, err = run(capsys, ["build", "--allow-skipped"], embedder=fake_embedder)
    assert code == 2 and out == ""
    assert err.startswith("ragpipe: ") and err.count("\n") == 1
    assert not env.exists()


def test_a_missing_corpus_root_is_exit_2(capsys, env, fake_embedder, monkeypatch, tmp_path):
    monkeypatch.setenv("RAG_CORPUS_ROOT", str(tmp_path / "nowhere"))
    code, _, err = run(capsys, ["build"], embedder=fake_embedder)
    assert code == 2 and err.startswith("ragpipe: ") and err.count("\n") == 1


def test_an_empty_corpus_is_exit_2_and_builds_nothing(capsys, env, fake_embedder, corpus_dir):
    for path in corpus_dir.glob("*.json"):
        path.unlink()
    code, _, err = run(capsys, ["build"], embedder=fake_embedder)
    assert code == 2 and err.startswith("ragpipe: ") and err.count("\n") == 1
    assert not env.exists()


def test_invalid_settings_are_exit_2_and_name_the_field_not_the_value(
    capsys, env, fake_embedder, monkeypatch
):
    monkeypatch.setenv("RAG_CHUNK_SIZE", "minus-five-hundred")
    code, out, err = run(capsys, ["build"], embedder=fake_embedder)
    assert code == 2 and out == ""
    assert err.startswith("ragpipe: invalid settings: ") and err.count("\n") == 1
    assert "chunk_size" in err and "minus-five-hundred" not in err


# --- usage ------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "argv",
    [
        [],
        ["frobnicate"],
        ["build", "--strategy", "paragraph"],
        ["build", "--strategy"],
        ["build", "extra"],
        ["build", "--no-such-flag"],
        ["build", "--reb"],
        ["--strategy", "fixed"],
    ],
)
def test_a_usage_error_is_exit_2_and_one_line(capsys, env, fake_embedder, argv):
    code, out, err = run(capsys, argv, embedder=fake_embedder)
    assert code == 2
    assert out == ""
    assert err.startswith("ragpipe: ") and err.count("\n") == 1
    assert not env.exists()


@pytest.mark.parametrize("argv", [["--help"], ["build", "--help"]])
def test_help_is_exit_0(capsys, env, argv):
    code, out, err = run(capsys, argv)
    assert code == 0
    assert "build" in out and err == ""


def test_the_module_runs_as_a_command(tmp_path):
    """`python -m ragpipe` with no command: exit 2, one line, and no import of fastembed."""
    done = subprocess.run(
        [sys.executable, "-m", "ragpipe"], capture_output=True, text=True, cwd=tmp_path, timeout=60
    )
    assert done.returncode == 2
    assert done.stdout == ""
    assert done.stderr.startswith("ragpipe: ") and done.stderr.count("\n") == 1


def test_importing_the_command_does_not_import_fastembed():
    code = "import sys, ragpipe.cli, ragpipe.pipeline; print('fastembed' in sys.modules)"
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60)
    assert done.stdout.strip() == "False", done.stderr


def test_the_real_embedder_is_made_from_the_configured_model(capsys, env, monkeypatch):
    import ragpipe.cli as cli

    made = []

    def fake_factory(name):
        made.append(name)
        return FakeEmbedder()

    monkeypatch.setattr(cli, "FastembedEmbedder", fake_factory)
    monkeypatch.setenv("RAG_EMBEDDING_MODEL", "some/model")
    code, _, _ = run(capsys, ["build"])
    assert code == 0 and made == ["some/model"]


def test_a_missing_embedding_library_is_exit_2_and_names_the_group(capsys, env, monkeypatch):
    import ragpipe.cli as cli

    def no_library(name):
        raise ModuleNotFoundError("No module named 'fastembed'")

    monkeypatch.setattr(cli, "FastembedEmbedder", no_library)
    code, out, err = run(capsys, ["build"])
    assert code == 2 and out == ""
    assert err.startswith("ragpipe: ") and err.count("\n") == 1
    assert "exercises" in err and not env.exists()


def test_the_index_file_of_a_build_opens_with_the_same_embedder(capsys, env, fake_embedder):
    run(capsys, ["build"], embedder=fake_embedder)
    with VectorIndex.open(env / "section.db", fake_embedder) as index:
        assert index.count() > 6


# --- the search command -----------------------------------------------------------------------


def hit_lines(out: str) -> list[list[str]]:
    return [line.split("\t") for line in out.splitlines() if "\t" in line]


@pytest.fixture
def built(capsys, env, fake_embedder) -> Path:
    assert run(capsys, ["build"], embedder=fake_embedder)[0] == 0
    return env


def severity_of(index_file: Path) -> dict[str, tuple[str, str, str]]:
    db = sqlite3.connect(index_file)
    try:
        rows = db.execute("select chunk_id, severity, ecosystem, doc_id from chunks")
        return {row[0]: (row[1], row[2], row[3]) for row in rows}
    finally:
        db.close()


def test_search_prints_rank_score_chunk_id_and_section(capsys, built, fake_embedder):
    code, out, err = run(capsys, ["search", "yaml loader runs code"], embedder=fake_embedder)
    assert code == 0 and err == ""
    lines = hit_lines(out)
    known = severity_of(built / "section.db")
    assert [line[0] for line in lines] == [str(n) for n in range(1, len(lines) + 1)]
    assert len(lines) == min(len(known), 20) > 0
    scores = [float(line[1]) for line in lines]
    assert scores == sorted(scores, reverse=True)
    assert all(re.fullmatch(r"-?\d\.\d{4}", line[1]) for line in lines)
    assert all(line[2] in known for line in lines)
    assert all(line[3] for line in lines)
    assert lines[0][2].startswith(ALPHA), "the yaml record is the nearest"
    assert f"hits: {len(lines)}" in out


def test_search_is_the_same_twice(capsys, built, fake_embedder):
    first = run(capsys, ["search", "prototype pollution"], embedder=fake_embedder)
    second = run(capsys, ["search", "prototype pollution"], embedder=fake_embedder)
    assert first == second and first[0] == 0


def test_search_takes_k(capsys, built, fake_embedder):
    code, out, _ = run(capsys, ["search", "yaml loader", "--k", "3"], embedder=fake_embedder)
    assert code == 0 and len(hit_lines(out)) == 3 and "hits: 3" in out


def test_k_comes_from_the_settings_when_no_option_is_given(
    capsys, built, fake_embedder, monkeypatch
):
    monkeypatch.setenv("RAG_SEARCH_K", "7")
    monkeypatch.setenv("RAG_RERANK_N", "5")
    code, out, _ = run(capsys, ["search", "yaml loader"], embedder=fake_embedder)
    assert code == 0 and len(hit_lines(out)) == 7


@pytest.mark.parametrize(
    ("options", "position", "value"),
    [
        (["--filter", "severity=critical"], 0, "critical"),
        (["--filter", "ecosystem=npm"], 1, "npm"),
        (["--filter", "ecosystem=PyPI"], 1, "pypi"),
        (["--filter", "severity=HIGH"], 0, "high"),
        (["--filter", f"doc_id={ZETA}"], 2, ZETA),
    ],
)
def test_search_filters_by_each_field(capsys, built, fake_embedder, options, position, value):
    code, out, _ = run(capsys, ["search", "a crafted request", *options], embedder=fake_embedder)
    known = severity_of(built / "section.db")
    lines = hit_lines(out)
    assert code == 0 and lines
    assert all(known[line[2]][position] == value for line in lines)
    matching = sum(1 for row in known.values() if row[position] == value)
    assert len(lines) == min(matching, 20)


def test_two_filters_must_both_match(capsys, built, fake_embedder):
    argv = ["search", "a crafted request", "--filter", "severity=critical", "--filter"]
    code, out, _ = run(capsys, [*argv, "ecosystem=npm"], embedder=fake_embedder)
    known = severity_of(built / "section.db")
    lines = hit_lines(out)
    assert code == 0 and lines
    assert all(known[line[2]][:2] == ("critical", "npm") for line in lines)
    code, out, _ = run(capsys, [*argv, "ecosystem=pypi"], embedder=fake_embedder)
    assert code == 0 and hit_lines(out) == [] and "hits: 0" in out


def test_a_filter_that_matches_nothing_is_exit_0_with_no_hits(capsys, built, fake_embedder):
    argv = ["search", "yaml", "--filter", "severity=catastrophic"]
    code, out, err = run(capsys, argv, embedder=fake_embedder)
    assert (code, err) == (0, "") and "hits: 0" in out


def test_search_with_no_index_is_exit_2_and_names_the_build(capsys, env, fake_embedder):
    code, out, err = run(capsys, ["search", "yaml loader"], embedder=fake_embedder)
    assert code == 2 and out == ""
    assert err.startswith("ragpipe: ") and err.count("\n") == 1
    assert "make rag-build" in err
    assert not env.exists()


@pytest.mark.parametrize(
    "value",
    [
        "title=x",
        "text=yaml",
        "chunk_id=x",
        "severity = 'high' or 1=1 --=x",
        "=high",
        "Severity=high",
    ],
)
def test_an_unknown_filter_field_is_exit_2(capsys, built, fake_embedder, value):
    code, out, err = run(capsys, ["search", "yaml", "--filter", value], embedder=fake_embedder)
    assert code == 2 and out == ""
    assert err.startswith("ragpipe: ") and err.count("\n") == 1
    assert "severity, ecosystem, doc_id" in err


@pytest.mark.parametrize(
    "options",
    [
        ["--filter", "severity"],
        ["--filter", "severity=high", "--filter", "severity=low"],
        ["--filter"],
        ["--k", "0"],
        ["--k", "-3"],
        ["--k", "many"],
        ["--k", "5000"],
        ["--strategy", "fixed"],
        ["a second question"],
    ],
)
def test_a_search_usage_error_is_exit_2_and_one_line(capsys, built, fake_embedder, options):
    code, out, err = run(capsys, ["search", "yaml loader", *options], embedder=fake_embedder)
    assert code == 2 and out == ""
    assert err.startswith("ragpipe: ") and err.count("\n") == 1


def test_search_needs_a_question(capsys, built, fake_embedder):
    code, _, err = run(capsys, ["search"], embedder=fake_embedder)
    assert code == 2 and err.startswith("ragpipe: ") and err.count("\n") == 1


@pytest.mark.parametrize("question", ["", "   ", "word " * 300])
def test_a_bad_question_is_exit_2_before_the_model_is_loaded(capsys, built, monkeypatch, question):
    import ragpipe.cli as cli

    def no_model(name):
        raise AssertionError("the embedding model was loaded")

    monkeypatch.setattr(cli, "FastembedEmbedder", no_model)
    code, out, err = run(capsys, ["search", question])
    assert code == 2 and out == ""
    assert err.startswith("ragpipe: the question ") and err.count("\n") == 1
    assert "word word" not in err and "AssertionError" not in err


def test_the_question_limit_comes_from_the_settings(capsys, built, fake_embedder, monkeypatch):
    import ragpipe.cli as cli

    def no_model(name):
        raise AssertionError("the embedding model was loaded")

    monkeypatch.setattr(cli, "FastembedEmbedder", no_model)
    monkeypatch.setenv("RAG_MAX_QUESTION_CHARS", "10")
    code, _, err = run(capsys, ["search", "yaml loader runs code"])
    assert code == 2 and err == "ragpipe: the question has 21 characters; the limit is 10\n"
    assert run(capsys, ["search", "yaml"], embedder=fake_embedder)[0] == 0


def test_search_uses_the_index_of_the_configured_strategy(
    capsys, built, fake_embedder, monkeypatch
):
    monkeypatch.setenv("RAG_CHUNK_STRATEGY", "fixed")
    code, _, err = run(capsys, ["search", "yaml loader"], embedder=fake_embedder)
    assert code == 2 and "fixed.db" in err
    assert run(capsys, ["build"], embedder=fake_embedder)[0] == 0
    assert run(capsys, ["search", "yaml loader"], embedder=fake_embedder)[0] == 0


def test_search_with_another_embedder_is_a_mismatch(capsys, built):
    code, out, err = run(capsys, ["search", "yaml loader"], embedder=FakeEmbedder(dimension=32))
    assert code == 2 and out == ""
    assert "embedding_model" in err and err.count("\n") == 1


def test_search_changes_no_file(capsys, built, fake_embedder):
    before = (built / "section.db").read_bytes()
    listing = sorted(p.name for p in built.iterdir())
    run(
        capsys,
        ["search", "yaml'; DROP TABLE chunks; --", "--filter", "severity=x' OR '1'='1"],
        embedder=fake_embedder,
    )
    assert (built / "section.db").read_bytes() == before
    assert sorted(p.name for p in built.iterdir()) == listing


def test_a_heading_with_control_characters_is_printed_safely(
    capsys, env, fake_embedder, corpus_dir, osv_record
):
    record = osv_record(
        "GHSA-gggg-7777-0007",
        "Escape sequences in a heading of eta-term",
        "First paragraph about the terminal.\n\n## Bad\x1b[2Jheading\n\nThe unusual zebra text.",
    )
    path = corpus_dir / "GHSA-gggg-7777-0007.json"
    path.write_text(json.dumps(record), encoding="utf-8")
    assert run(capsys, ["build"], embedder=fake_embedder)[0] == 0
    argv = ["search", "unusual zebra", "--filter", "doc_id=GHSA-gggg-7777-0007"]
    code, out, _ = run(capsys, argv, embedder=fake_embedder)
    assert code == 0
    assert "\x1b" not in out
    assert any(line[3] == "Bad?[2Jheading" for line in hit_lines(out))


def test_search_with_no_index_does_not_load_the_model(capsys, env, monkeypatch):
    import ragpipe.cli as cli

    def no_model(name):
        raise AssertionError("the embedding model was loaded")

    monkeypatch.setattr(cli, "FastembedEmbedder", no_model)
    code, _, err = run(capsys, ["search", "yaml loader"])
    assert code == 2 and "make rag-build" in err and "section.db" in err


@pytest.mark.parametrize("k", ["0", "-3", "many", "5000", "4097", "1.5", ""])
def test_k_must_be_a_count_from_1_to_4096(capsys, built, fake_embedder, k):
    code, _, err = run(capsys, ["search", "yaml loader", "--k", k], embedder=fake_embedder)
    assert code == 2 and "--k" in err and "from 1 to 4096" in err


def test_the_largest_k_is_accepted(capsys, built, fake_embedder):
    code, out, _ = run(capsys, ["search", "yaml loader", "--k", "4096"], embedder=fake_embedder)
    assert code == 0 and len(hit_lines(out)) == len(severity_of(built / "section.db"))


# --- ask --------------------------------------------------------------------------------------

ASK = "Which release of alpha-yaml fixes the unsafe loader?"
SENT = re.compile(r'<chunk id="([^"]+)" document="([^"]+)" section="([^"]*)">')


class ReplyingClient:
    """A model client whose reply is made from the chunk ids it was sent."""

    def __init__(self, make=None, error: BaseException | None = None) -> None:
        self.make = make
        self.error = error
        self.calls: list[tuple[str, str]] = []

    def complete(self, system: str, user: str):
        from foundations.llm.base import ModelReply, Usage

        self.calls.append((system, user))
        if self.error is not None:
            raise self.error
        ids = [match[0] for match in SENT.findall(user)]
        return ModelReply(stop_reason="end_turn", text=self.make(ids), usage=Usage(321, 45, "m"))

    @property
    def sent(self) -> list[tuple[str, str, str]]:
        return SENT.findall(self.calls[-1][1])


class CountingReranker:
    name = "counting"

    def __init__(self) -> None:
        self.calls = 0

    def scores(self, question, texts):
        self.calls += 1
        return [float(len(texts) - n) for n in range(len(texts))]


@pytest.fixture
def ready(built, monkeypatch) -> Path:
    """A built index and a floor of 0, so the fake embedder's scores never decline."""
    monkeypatch.setenv("RAG_SCORE_FLOOR", "0")
    return built


class PassingReranker:
    """Keeps the search order: the first text gets the highest score."""

    name = "passing"

    def scores(self, question, texts):
        return [float(len(texts) - n) for n in range(len(texts))]


def ask_with(capsys, client, fake_embedder, *options, question=ASK, reranker=None):
    reranker = PassingReranker() if reranker is None else reranker
    argv = ["ask", question, *options]
    return run(capsys, argv, embedder=fake_embedder, reranker=reranker, client=client)


def test_ask_supported_prints_the_answer_the_class_and_the_cited_chunks(
    capsys, ready, fake_embedder
):
    client = ReplyingClient(lambda ids: f"It is fixed in 2.4.1 [{ids[0]}]. See also [{ids[2]}].")
    code, out, err = ask_with(capsys, client, fake_embedder)
    assert (code, err) == (0, "")
    first, third = client.sent[0], client.sent[2]
    lines = out.splitlines()
    assert lines[0] == f"It is fixed in 2.4.1 [{first[0]}]. See also [{third[0]}]."
    assert "class: supported" in lines
    assert f"cited: {first[0]}\tdocument: {first[1]}\tsection: {first[2]}" in lines
    assert f"cited: {third[0]}\tdocument: {third[1]}\tsection: {third[2]}" in lines
    assert sum(1 for line in lines if line.startswith("cited: ")) == 2
    assert "input tokens: 321" in lines and "output tokens: 45" in lines
    assert "not a supported answer" not in out
    assert len(client.calls) == 1 and len(client.sent) == 5


def test_ask_sends_the_grounded_prompt_and_the_question(capsys, ready, fake_embedder):
    from ragpipe.answer import load_prompt

    client = ReplyingClient(lambda ids: f"Fixed [{ids[0]}].")
    ask_with(capsys, client, fake_embedder)
    system, user = client.calls[0]
    assert system == load_prompt("grounded")
    assert user.endswith(f"Question: {ASK}")


def test_ask_declined_by_the_model_is_exit_0(capsys, ready, fake_embedder):
    client = ReplyingClient(lambda ids: "NOT_IN_CONTEXT.")
    code, out, err = ask_with(capsys, client, fake_embedder)
    lines = out.splitlines()
    assert (code, err) == (0, "")
    assert lines[0] == "NOT_IN_CONTEXT"
    assert "class: declined" in lines and "model called: yes" in lines
    assert "not a supported answer" not in out


def test_ask_declined_by_the_floor_calls_no_model(capsys, built, fake_embedder, monkeypatch):
    monkeypatch.setenv("RAG_SCORE_FLOOR", "0.999")
    client = ReplyingClient(lambda ids: "never used")
    code, out, err = ask_with(capsys, client, fake_embedder)
    lines = out.splitlines()
    assert (code, err) == (0, "")
    assert lines[0] == "NOT_IN_CONTEXT"
    assert "class: declined" in lines and "model called: no" in lines
    assert client.calls == []


@pytest.mark.parametrize(
    ("make", "answer_class"),
    [
        (lambda ids: "It is fixed in 2.4.1.", "uncited"),
        (lambda ids: "", "uncited"),
        (lambda ids: "Fixed in 9.9.9 [GHSA-zzzz-9999-0009#0-deadbeef].", "invalid_citation"),
        (lambda ids: f"Fixed [{ids[0]}] and [{ids[0][:-8]}0badc0de].", "invalid_citation"),
    ],
)
def test_ask_an_unsupported_reply_is_exit_1_and_says_so(
    capsys, ready, fake_embedder, make, answer_class
):
    client = ReplyingClient(make)
    code, out, err = ask_with(capsys, client, fake_embedder)
    lines = out.splitlines()
    assert (code, err) == (1, "")
    assert f"class: {answer_class}" in lines
    assert "not a supported answer" in lines
    assert not any(line.startswith("cited: ") for line in lines)
    text = make([match[0] for match in client.sent])
    assert lines[0] == (text or "(no text)")


def test_ask_names_the_citations_that_were_not_sent(capsys, ready, fake_embedder):
    client = ReplyingClient(lambda ids: f"Fixed [{ids[0]}] [GHSA-zzzz-9999-0009#0-deadbeef].")
    _, out, _ = ask_with(capsys, client, fake_embedder)
    assert "not sent: GHSA-zzzz-9999-0009#0-deadbeef" in out.splitlines()
    assert sum(1 for line in out.splitlines() if line.startswith("not sent: ")) == 1


def test_ask_refused_is_exit_1(capsys, ready, fake_embedder):
    from foundations.errors import ModelRefused

    client = ReplyingClient(error=ModelRefused(input_tokens=77, output_tokens=3, attempts=1))
    code, out, err = ask_with(capsys, client, fake_embedder)
    lines = out.splitlines()
    assert (code, err) == (1, "")
    assert "class: refused" in lines and "not a supported answer" in lines
    assert "input tokens: 77" in lines and "output tokens: 3" in lines


def test_ask_replaces_control_characters_in_the_model_text(capsys, ready, fake_embedder):
    client = ReplyingClient(lambda ids: f"Fixed\x1b[2J in\x07 2.4.1 [{ids[0]}].\nSecond\tline.")
    code, out, _ = ask_with(capsys, client, fake_embedder)
    assert code == 0
    assert "\x1b" not in out and "\x07" not in out
    assert out.splitlines()[0].startswith("Fixed?[2J in? 2.4.1 [")
    assert out.splitlines()[1] == "Second\tline."


def test_ask_without_a_credential_is_exit_2_before_any_search(capsys, built, monkeypatch):
    import ragpipe.cli as cli

    def no_model(name):
        raise AssertionError("a local model was loaded")

    monkeypatch.setattr(cli, "FastembedEmbedder", no_model)
    monkeypatch.setattr(cli, "FastembedReranker", no_model)
    code, out, err = run(capsys, ["ask", ASK])
    assert code == 2 and out == ""
    assert err.startswith("ragpipe: ") and err.count("\n") == 1
    assert "ANTHROPIC_API_KEY" in err and "AssertionError" not in err


def test_ask_with_a_credential_makes_the_real_client_from_the_settings(
    capsys, ready, fake_embedder, monkeypatch
):
    import ragpipe.cli as cli

    made = []
    client = ReplyingClient(lambda ids: f"Fixed [{ids[0]}].")

    def factory(settings):
        made.append(settings)
        return client

    monkeypatch.setattr(cli, "ClaudeClient", factory)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "not-a-real-key")
    monkeypatch.setenv("RAG_MODEL", "some-model")
    monkeypatch.setenv("RAG_RERANK", "off")
    code, out, err = run(capsys, ["ask", ASK], embedder=fake_embedder)
    assert code == 0 and len(made) == 1
    assert made[0].model == "some-model" and made[0].effort == "low"
    assert made[0].anthropic_api_key.get_secret_value() == "not-a-real-key"
    assert "not-a-real-key" not in out + err


def test_ask_with_no_index_is_exit_2_and_calls_nothing(capsys, env, fake_embedder):
    client = ReplyingClient(lambda ids: "x")
    code, out, err = ask_with(capsys, client, fake_embedder)
    assert code == 2 and out == ""
    assert "make rag-build" in err and err.count("\n") == 1
    assert client.calls == []


def test_ask_with_another_embedder_is_a_mismatch(capsys, ready):
    client = ReplyingClient(lambda ids: "x")
    code, out, err = ask_with(capsys, client, FakeEmbedder(dimension=32))
    assert code == 2 and out == ""
    assert "embedding_model" in err and err.count("\n") == 1
    assert client.calls == []


@pytest.mark.parametrize("question", ["", "  ", "word " * 300])
def test_ask_a_bad_question_is_exit_2_and_calls_nothing(capsys, ready, fake_embedder, question):
    client = ReplyingClient(lambda ids: "x")
    code, out, err = ask_with(capsys, client, fake_embedder, question=question)
    assert code == 2 and out == ""
    assert err.startswith("ragpipe: the question ") and err.count("\n") == 1
    assert "word word" not in err and client.calls == []


@pytest.mark.parametrize("name", ["UpstreamError", "UpstreamTimeout", "UpstreamRejected"])
def test_ask_an_upstream_error_is_exit_2_one_line_no_traceback(capsys, ready, fake_embedder, name):
    import foundations.errors as errors

    error = getattr(errors, name)(attempts=3)
    code, out, err = ask_with(capsys, ReplyingClient(error=error), fake_embedder)
    assert code == 2 and out == ""
    assert err == f"ragpipe: {error.message}\n"
    assert "Traceback" not in err


def test_ask_a_failing_reranker_is_exit_2_and_calls_no_model(capsys, ready, fake_embedder):
    class Broken:
        name = "broken"

        def scores(self, question, texts):
            raise OSError("secret detail")

    client = ReplyingClient(lambda ids: "x")
    code, out, err = ask_with(capsys, client, fake_embedder, reranker=Broken())
    assert code == 2 and out == ""
    assert "OSError" in err and "secret detail" not in err and err.count("\n") == 1
    assert client.calls == []


def test_ask_reranks_the_candidates_when_rerank_is_on(capsys, ready, fake_embedder):
    reranker = CountingReranker()
    client = ReplyingClient(lambda ids: f"Fixed [{ids[0]}].")
    code, _, _ = ask_with(capsys, client, fake_embedder, reranker=reranker)
    assert code == 0 and reranker.calls == 1 and len(client.sent) == 5


def test_rerank_off_never_asks_the_reranker(capsys, ready, fake_embedder, monkeypatch):
    import ragpipe.cli as cli

    def no_model(name):
        raise AssertionError("the reranker model was loaded")

    monkeypatch.setattr(cli, "FastembedReranker", no_model)
    monkeypatch.setenv("RAG_RERANK", "off")
    reranker = CountingReranker()
    client = ReplyingClient(lambda ids: f"Fixed [{ids[0]}].")
    assert ask_with(capsys, client, fake_embedder, reranker=reranker)[0] == 0
    assert reranker.calls == 0
    assert run(capsys, ["ask", ASK], embedder=fake_embedder, client=client)[0] == 0


def test_rerank_on_makes_the_real_reranker_from_the_configured_model(
    capsys, ready, fake_embedder, monkeypatch
):
    import ragpipe.cli as cli

    made = []
    reranker = CountingReranker()

    def factory(name):
        made.append(name)
        return reranker

    monkeypatch.setattr(cli, "FastembedReranker", factory)
    monkeypatch.setenv("RAG_RERANKER_MODEL", "some/reranker")
    client = ReplyingClient(lambda ids: f"Fixed [{ids[0]}].")
    assert run(capsys, ["ask", ASK], embedder=fake_embedder, client=client)[0] == 0
    assert made == ["some/reranker"] and reranker.calls == 1


def test_ask_takes_a_filter(capsys, ready, fake_embedder):
    client = ReplyingClient(lambda ids: f"Fixed [{ids[0]}].")
    code, _, _ = ask_with(capsys, client, fake_embedder, "--filter", f"doc_id={ZETA}")
    assert code == 0 and client.sent
    assert {document for _, document, _ in client.sent} == {ZETA}
    code, out, _ = ask_with(capsys, client, fake_embedder, "--filter", "severity=none")
    assert code == 0 and "model called: no" in out
    code, _, err = ask_with(capsys, client, fake_embedder, "--filter", "title=x")
    assert code == 2 and "severity, ecosystem, doc_id" in err


@pytest.mark.parametrize("options", [["--k", "3"], ["--strategy", "fixed"], ["another question"]])
def test_an_ask_usage_error_is_exit_2(capsys, ready, fake_embedder, options):
    client = ReplyingClient(lambda ids: "x")
    code, out, err = ask_with(capsys, client, fake_embedder, *options)
    assert code == 2 and out == "" and err.count("\n") == 1 and client.calls == []


def test_the_ask_function_returns_the_answer(rag_settings, fake_embedder):
    from ragpipe.answer import Answer
    from ragpipe.errors import IndexNotBuiltError
    from ragpipe.pipeline import ask

    settings = rag_settings.model_copy(update={"score_floor": 0.0})
    client = ReplyingClient(lambda ids: f"Fixed [{ids[1]}].")
    with pytest.raises(IndexNotBuiltError):
        ask(settings, ASK, embedder=fake_embedder, reranker=None, client=client)
    build_index(settings, fake_embedder)
    result = ask(settings, ASK, embedder=fake_embedder, reranker=None, client=client)
    assert isinstance(result, Answer)
    assert result.answer_class == "supported" and len(result.sent_ids) == 5
    assert result.citations == (result.sent_ids[1],)

    fixed = settings.model_copy(update={"chunk_strategy": "fixed"})
    with pytest.raises(IndexNotBuiltError):
        ask(fixed, ASK, embedder=fake_embedder, reranker=None, client=client)


def test_a_missing_reranking_library_is_exit_2_and_names_the_group(
    capsys, ready, fake_embedder, monkeypatch
):
    import ragpipe.cli as cli

    def no_library(name):
        raise ModuleNotFoundError("No module named 'fastembed'")

    monkeypatch.setattr(cli, "FastembedReranker", no_library)
    client = ReplyingClient(lambda ids: "x")
    code, out, err = run(capsys, ["ask", ASK], embedder=fake_embedder, client=client)
    assert code == 2 and out == "" and "exercises" in err and client.calls == []


def test_ask_refuses_a_bad_question_and_a_missing_index_before_a_local_model_is_loaded(
    capsys, env, fake_embedder
):
    """No embedder is passed in: loading the real one would trip the guard of this file."""
    client = ReplyingClient(lambda ids: "x")
    code, _, err = run(capsys, ["ask", ASK], client=client)
    assert code == 2 and "make rag-build" in err and "section.db" in err
    assert run(capsys, ["build"], embedder=fake_embedder)[0] == 0
    code, _, err = run(capsys, ["ask", "   "], client=client)
    assert code == 2 and err == "ragpipe: the question is blank\n"
    assert client.calls == []


def test_the_ask_function_does_not_rerank_when_rerank_is_off(rag_settings, fake_embedder):
    from ragpipe.pipeline import ask

    build_index(rag_settings, fake_embedder)
    client = ReplyingClient(lambda ids: f"Fixed [{ids[0]}].")
    off = rag_settings.model_copy(update={"score_floor": 0.0, "rerank": "off"})
    reranker = CountingReranker()
    ask(off, ASK, embedder=fake_embedder, reranker=reranker, client=client)
    assert reranker.calls == 0
    on = off.model_copy(update={"rerank": "on"})
    ask(on, ASK, embedder=fake_embedder, reranker=reranker, client=client)
    assert reranker.calls == 1
