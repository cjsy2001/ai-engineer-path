"""The shared fixtures of the pipeline tests: one small corpus under tmp_path, and the fakes."""

import json
from pathlib import Path

from ragpipe.config import RagSettings
from ragpipe.embed import Embedder, FakeEmbedder

IDS = [
    "GHSA-aaaa-1111-0001",
    "GHSA-bbbb-2222-0002",
    "GHSA-cccc-3333-0003",
    "GHSA-dddd-4444-0004",
    "GHSA-eeee-5555-0005",
    "GHSA-ffff-6666-0006",
]


def records(corpus_dir: Path) -> dict[str, dict]:
    return {
        path.stem: json.loads(path.read_text(encoding="utf-8"))
        for path in sorted(corpus_dir.glob("*.json"))
    }


def test_the_corpus_is_six_files_that_parse_and_hold_their_ids(corpus_dir: Path, fixture_ids):
    found = records(corpus_dir)

    assert fixture_ids == IDS
    assert sorted(path.name for path in corpus_dir.iterdir()) == [f"{i}.json" for i in IDS]
    assert list(found) == IDS
    for ghsa_id, record in found.items():
        assert record["id"] == ghsa_id
        assert record["summary"].strip()
        assert record["details"].strip()


def test_the_corpus_is_written_under_tmp_path_and_not_in_the_repo(corpus_dir: Path, tmp_path):
    assert corpus_dir.is_relative_to(tmp_path)
    assert corpus_dir.name == "osv"


def test_the_corpus_has_two_ecosystems_and_three_severities(corpus_dir: Path):
    found = records(corpus_dir).values()

    ecosystems = {record["affected"][0]["package"]["ecosystem"] for record in found}
    severities = {record["database_specific"]["severity"] for record in found}
    assert ecosystems == {"PyPI", "npm"}
    assert severities == {"HIGH", "MODERATE", "CRITICAL"}


def test_one_record_has_three_headings_and_a_fence_that_holds_a_hash_line(corpus_dir: Path):
    details = records(corpus_dir)["GHSA-aaaa-1111-0001"]["details"]
    lines = details.splitlines()

    fence = [number for number, line in enumerate(lines) if line.startswith("```")]
    assert len(fence) == 2
    inside = lines[fence[0] + 1 : fence[1]]
    outside = lines[: fence[0]] + lines[fence[1] + 1 :]
    assert [line for line in inside if line.startswith("# ")] == ["# not a heading: a comment"]
    assert [line for line in outside if line.startswith("#")] == [
        "### Impact",
        "### Patches",
        "### Workarounds",
    ]


def test_one_record_has_details_over_2000_characters_and_no_heading(corpus_dir: Path):
    details = records(corpus_dir)["GHSA-bbbb-2222-0002"]["details"]

    assert len(details) > 2000
    assert not any(line.startswith("#") for line in details.splitlines())


def test_a_record_has_the_shape_of_a_fetched_one(corpus_dir: Path):
    fixture = records(corpus_dir)["GHSA-eeee-5555-0005"]
    real = json.loads(
        (
            Path(__file__).resolve().parents[2] / "data/advisories/osv/GHSA-479r-gv45-rqj9.json"
        ).read_text(encoding="utf-8")
    )

    assert set(fixture) == set(real)
    assert set(fixture["affected"][0]) >= {"package", "ranges"}
    assert [a["package"]["name"] for a in fixture["affected"]] == ["epsilon-core", "epsilon-cli"]
    assert fixture["aliases"] == ["CVE-2099-0005", "CVE-2099-0055"]


def test_osv_record_builds_one_record_and_takes_other_fields(osv_record):
    record = osv_record("GHSA-zzzz-9999-0009", "A summary", "Some details.", aliases=["CVE-1-2"])

    assert record["id"] == "GHSA-zzzz-9999-0009"
    assert record["summary"] == "A summary"
    assert record["details"] == "Some details."
    assert record["aliases"] == ["CVE-1-2"]
    assert record["database_specific"]["severity"] == "MODERATE"
    assert record["affected"][0]["package"] == {"ecosystem": "PyPI", "name": "sample-package"}
    assert json.loads(json.dumps(record)) == record


def test_the_fake_embedder_fixture(fake_embedder):
    assert isinstance(fake_embedder, FakeEmbedder)
    assert isinstance(fake_embedder, Embedder)
    assert fake_embedder.dimension == 64


def test_the_settings_point_under_tmp_path_and_keep_the_defaults(
    rag_settings, corpus_dir: Path, tmp_path
):
    assert isinstance(rag_settings, RagSettings)
    assert rag_settings.corpus_root == corpus_dir
    assert rag_settings.index_dir == tmp_path / "index"
    assert not rag_settings.index_dir.exists()
    assert rag_settings.anthropic_api_key is None
    assert (rag_settings.chunk_size, rag_settings.chunk_overlap) == (800, 100)
    assert rag_settings.chunk_strategy == "section"


def test_the_settings_ignore_rag_variables_of_the_shell(monkeypatch, request):
    monkeypatch.setenv("RAG_CHUNK_SIZE", "123")

    settings = request.getfixturevalue("rag_settings")

    assert settings.chunk_size == 800
