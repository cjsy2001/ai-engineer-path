"""US1, SC-002: an OSV record becomes a document; a bad file is skipped by name; nothing
outside the corpus root is read (FR-001, FR-002, FR-003)."""

import dataclasses
import json
import os
import sys
from pathlib import Path

import pytest

from ragpipe.errors import CorpusPathError
from ragpipe.parse import Document, Section, SkippedFile, load_corpus, parse_record

MAX_BYTES = 1_000_000
ALPHA = "GHSA-aaaa-1111-0001"
OUTSIDE_ID = "GHSA-9999-9999-9999"

# Every file the process opens while `_watching` is set. An audit hook cannot be removed, so it
# is installed once and switched on only around the call under test.
_opened: list[str] = []
_watching = False


def _audit(event: str, args: tuple) -> None:
    if _watching and event == "open" and isinstance(args[0], (str, bytes, os.PathLike)):
        _opened.append(os.fsdecode(args[0]))


sys.addaudithook(_audit)


@pytest.fixture
def opened():
    """The paths opened between entering and leaving the `with` block of `watch()`."""

    class Watch:
        paths = _opened

        def __enter__(self):
            global _watching
            _opened.clear()
            _watching = True
            return self

        def __exit__(self, *exc):
            global _watching
            _watching = False

    return Watch()


def write(folder: Path, record: dict, name: str | None = None) -> Path:
    path = folder / (name or f"{record['id']}.json")
    path.write_text(json.dumps(record), encoding="utf-8")
    return path


def by_id(documents: list[Document]) -> dict[str, Document]:
    return {document.id: document for document in documents}


# --- a record becomes a document ---


def test_a_record_parses_to_a_document_with_id_title_sections_and_metadata(corpus_dir: Path):
    documents, skipped = load_corpus(corpus_dir, MAX_BYTES)

    assert skipped == []
    alpha = by_id(documents)[ALPHA]
    assert alpha.id == ALPHA
    assert alpha.title == "Arbitrary code execution in alpha-yaml through load_all"
    assert alpha.severity == "high"
    assert alpha.ecosystem == "pypi"
    assert alpha.packages == ("alpha-yaml",)
    assert alpha.cve_ids == ("CVE-2099-0001",)
    assert alpha.published == "2026-12-01T09:30:00Z"
    assert [section.heading for section in alpha.sections] == [
        "Overview",
        "Details",
        "Impact",
        "Patches",
        "Workarounds",
    ]
    assert all(isinstance(section, Section) for section in alpha.sections)


def test_documents_and_sections_are_frozen(corpus_dir: Path):
    document = load_corpus(corpus_dir, MAX_BYTES)[0][0]

    with pytest.raises(dataclasses.FrozenInstanceError):
        document.title = "changed"
    with pytest.raises(dataclasses.FrozenInstanceError):
        document.sections[0].text = "changed"
    assert isinstance(document.sections, tuple)


def test_the_documents_are_sorted_by_id(corpus_dir: Path, fixture_ids):
    documents, _ = load_corpus(corpus_dir, MAX_BYTES)

    assert [document.id for document in documents] == sorted(fixture_ids)


def test_the_overview_is_built_from_the_structured_fields_with_one_template(corpus_dir: Path):
    overview = by_id(load_corpus(corpus_dir, MAX_BYTES)[0])[ALPHA].sections[0]

    assert overview == Section(
        "Overview",
        "Arbitrary code execution in alpha-yaml through load_all\n"
        "Severity: high\n"
        "Package: alpha-yaml (PyPI)\n"
        "Affected versions: < 2.4.1\n"
        "First patched version: 2.4.1\n"
        "CVE ids: CVE-2099-0001",
    )


def test_the_overview_names_each_package_when_there_is_more_than_one(corpus_dir: Path):
    documents = by_id(load_corpus(corpus_dir, MAX_BYTES)[0])
    epsilon = documents["GHSA-eeee-5555-0005"]

    assert epsilon.packages == ("epsilon-core", "epsilon-cli")
    assert epsilon.cve_ids == ("CVE-2099-0005", "CVE-2099-0055")
    assert epsilon.sections[0].text == (
        "Predictable session signing key in epsilon-core\n"
        "Severity: moderate\n"
        "Package: epsilon-core (PyPI), epsilon-cli (PyPI)\n"
        "Affected versions: epsilon-core: < 0.9.3; epsilon-cli: < 0.9.3\n"
        "First patched version: epsilon-core: 0.9.3; epsilon-cli: 0.9.3\n"
        "CVE ids: CVE-2099-0005, CVE-2099-0055"
    )


def test_two_ranges_of_one_package_are_listed_once_under_its_name(corpus_dir: Path):
    beta = by_id(load_corpus(corpus_dir, MAX_BYTES)[0])["GHSA-bbbb-2222-0002"]

    assert beta.packages == ("beta-http",)
    lines = beta.sections[0].text.splitlines()
    assert "Package: beta-http (PyPI)" in lines
    assert "Affected versions: >= 1.6.0, < 1.8.7, >= 1.9.0rc1, < 1.9.0" in lines
    assert "First patched version: 1.8.7, 1.9.0" in lines


def test_a_line_whose_value_is_absent_is_left_out(corpus_dir: Path):
    zeta = by_id(load_corpus(corpus_dir, MAX_BYTES)[0])["GHSA-ffff-6666-0006"]

    assert zeta.cve_ids == ()
    assert zeta.sections[0].text == (
        "Host header forwarding in zeta-proxy reaches internal services\n"
        "Severity: critical\n"
        "Package: zeta-proxy (npm)\n"
        "Affected versions: <= 2.2.0"
    )


def test_missing_metadata_gives_unknown_and_empty_values(tmp_path: Path):
    record = {"id": ALPHA, "summary": "  A title  ", "details": "Only details."}
    write(tmp_path, record)

    (document,), skipped = load_corpus(tmp_path, MAX_BYTES)

    assert skipped == []
    assert document.title == "A title"
    assert (document.severity, document.ecosystem) == ("unknown", "unknown")
    assert (document.packages, document.cve_ids, document.published) == ((), (), "")
    assert document.sections == (
        Section("Overview", "A title"),
        Section("Details", "Only details."),
    )


def test_fields_of_the_wrong_type_do_not_stop_the_parse(tmp_path: Path, osv_record):
    record = osv_record(
        ALPHA,
        "A title",
        "Text.",
        aliases="CVE-2099-0001",
        affected=[{"package": "not-an-object"}, "x", {"ranges": [{"events": "none"}]}],
        database_specific=["HIGH"],
        published=20261201,
    )
    write(tmp_path, record)

    (document,), skipped = load_corpus(tmp_path, MAX_BYTES)

    assert skipped == []
    assert (document.severity, document.ecosystem, document.published) == ("unknown", "unknown", "")
    assert (document.packages, document.cve_ids) == ((), ())
    assert document.sections[0].text == "A title"


def test_all_versions_and_last_affected_ranges_are_readable(tmp_path: Path, osv_record):
    affected = [
        {
            "package": {"ecosystem": "npm", "name": "one"},
            "ranges": [{"type": "ECOSYSTEM", "events": [{"introduced": "0"}]}],
        },
        {
            "package": {"ecosystem": "npm", "name": "two"},
            "ranges": [
                {"type": "ECOSYSTEM", "events": [{"introduced": "2.0"}, {"last_affected": "2.9"}]},
                {"type": "GIT", "events": [{"introduced": "abc"}, {"fixed": "def"}]},
            ],
        },
    ]
    write(tmp_path, osv_record(ALPHA, "T", "D.", affected=affected))

    (document,), _ = load_corpus(tmp_path, MAX_BYTES)

    lines = document.sections[0].text.splitlines()
    assert "Affected versions: one: all versions; two: >= 2.0, <= 2.9" in lines
    assert not any(line.startswith("First patched version") for line in lines)


# --- sections of the description ---


def test_the_text_before_the_first_heading_is_the_details_section(corpus_dir: Path):
    alpha = by_id(load_corpus(corpus_dir, MAX_BYTES)[0])[ALPHA]

    assert alpha.sections[1] == Section(
        "Details",
        "alpha-yaml parses untrusted documents with a loader that can build any object.",
    )


def test_there_is_one_section_per_heading_with_the_text_up_to_the_next(corpus_dir: Path):
    alpha = by_id(load_corpus(corpus_dir, MAX_BYTES)[0])[ALPHA]
    sections = {section.heading: section.text for section in alpha.sections}

    assert sections["Patches"] == (
        "The unsafe constructor was removed from the default loader in version 2.4.1."
    )
    assert sections["Workarounds"].startswith("Call `safe_load` in place of `load_all`")
    assert sections["Workarounds"].endswith("hold a `!!python` tag.")


def test_a_hash_line_inside_a_fence_is_not_a_heading(corpus_dir: Path):
    alpha = by_id(load_corpus(corpus_dir, MAX_BYTES)[0])[ALPHA]
    impact = next(section for section in alpha.sections if section.heading == "Impact")

    assert "# not a heading: a comment" in impact.text
    assert "```python" in impact.text
    assert impact.text.endswith("```")
    assert "not a heading: a comment" not in [section.heading for section in alpha.sections]


def test_a_tilde_fence_and_an_unclosed_fence_hide_their_hash_lines(tmp_path: Path, osv_record):
    details = "## One\n~~~\n# in tildes\n~~~\ntext\n## Two\n```\n# never closed\n## still code"
    write(tmp_path, osv_record(ALPHA, "T", details))

    (document,), _ = load_corpus(tmp_path, MAX_BYTES)

    assert [section.heading for section in document.sections] == ["Overview", "One", "Two"]
    assert document.sections[2].text == "```\n# never closed\n## still code"


def test_a_details_text_with_no_heading_is_one_details_section(corpus_dir: Path):
    documents = by_id(load_corpus(corpus_dir, MAX_BYTES)[0])
    beta = documents["GHSA-bbbb-2222-0002"]

    assert [section.heading for section in beta.sections] == ["Overview", "Details"]
    assert len(beta.sections[1].text) > 2000


def test_a_details_text_that_starts_with_a_heading_has_no_details_section(corpus_dir: Path):
    gamma = by_id(load_corpus(corpus_dir, MAX_BYTES)[0])["GHSA-cccc-3333-0003"]

    assert [section.heading for section in gamma.sections] == ["Overview", "Summary", "Details"]


def test_a_heading_with_no_text_under_it_gives_no_section(tmp_path: Path, osv_record):
    details = "Intro.\n\n## Empty\n\n   \n## Full\nBody.\n\n### Last and empty\n"
    write(tmp_path, osv_record(ALPHA, "T", details))

    (document,), _ = load_corpus(tmp_path, MAX_BYTES)

    assert [(section.heading, section.text) for section in document.sections[1:]] == [
        ("Details", "Intro."),
        ("Full", "Body."),
    ]


@pytest.mark.parametrize(
    ("line", "heading"),
    [
        ("# One mark", "One mark"),
        ("###### Six marks", "Six marks"),
        ("##   Spaces  around   ", "Spaces  around"),
        ("## Closed ##", "Closed"),
    ],
)
def test_a_heading_is_one_to_six_marks_and_a_space(tmp_path, osv_record, line, heading):
    write(tmp_path, osv_record(ALPHA, "T", f"{line}\nBody."))

    (document,), _ = load_corpus(tmp_path, MAX_BYTES)

    assert document.sections[1] == Section(heading, "Body.")


@pytest.mark.parametrize("line", ["#No space", "####### Seven marks", " # Indented", "#", "## "])
def test_a_line_that_is_not_a_heading_stays_text(tmp_path, osv_record, line):
    write(tmp_path, osv_record(ALPHA, "T", f"Intro.\n{line}\nBody."))

    (document,), _ = load_corpus(tmp_path, MAX_BYTES)

    assert [section.heading for section in document.sections] == ["Overview", "Details"]
    assert line.rstrip() in document.sections[1].text


def test_line_endings_are_normalised_and_trailing_whitespace_is_removed(tmp_path, osv_record):
    details = "First line.\r\nSecond line.\r\n\r\n## Head\r\nBody one.\rBody two.  \n\n\n"
    write(tmp_path, osv_record(ALPHA, "T", details))

    (document,), _ = load_corpus(tmp_path, MAX_BYTES)

    assert document.sections[1] == Section("Details", "First line.\nSecond line.")
    assert document.sections[2] == Section("Head", "Body one.\nBody two.")
    assert all("\r" not in section.text for section in document.sections)


# --- a file that cannot be parsed ---


def bad_files(osv_record) -> dict[str, tuple[bytes, str]]:
    """File name -> (content, expected reason). One file per reason of data-model.md."""
    good = osv_record("GHSA-0000-0000-0001", "T", "D.")

    def encoded(**changes) -> bytes:
        record = {**good, **changes}
        return json.dumps({k: v for k, v in record.items() if v is not ...}).encode()

    return {
        "GHSA-0000-0000-0001.json": (b"x" * 2_500, "too_large"),
        "GHSA-0000-0000-0002.json": (b'{"id": "\xff\xfe"}', "not_utf8"),
        "GHSA-0000-0000-0003.json": (b"{not json", "not_json"),
        "GHSA-0000-0000-0004.json": (b'["a", "list"]', "not_an_object"),
        "GHSA-0000-0000-0005.json": (encoded(id=...), "missing_id"),
        "GHSA-0000-0000-0006.json": (encoded(id=7), "missing_id"),
        "GHSA-0000-0000-0007.json": (encoded(id="CVE-2099-0001"), "bad_id"),
        "GHSA-0000-0000-0008.json": (encoded(id="GHSA-0000-0000-0001"), "id_mismatch"),
        "GHSA-0000-0000-0009.json": (
            encoded(id="GHSA-0000-0000-0009", summary=...),
            "missing_summary",
        ),
        "GHSA-0000-0000-0010.json": (
            encoded(id="GHSA-0000-0000-0010", summary="  "),
            "missing_summary",
        ),
        "GHSA-0000-0000-0011.json": (
            encoded(id="GHSA-0000-0000-0011", details=...),
            "missing_details",
        ),
        "GHSA-0000-0000-0012.json": (
            encoded(id="GHSA-0000-0000-0012", details=["x"]),
            "missing_details",
        ),
        "GHSA-0000-0000-0013.json": (
            encoded(id="GHSA-0000-0000-0013", details=" \n "),
            "missing_details",
        ),
    }


def test_each_bad_file_is_reported_by_name_and_reason_and_the_others_still_parse(
    corpus_dir: Path, osv_record, fixture_ids
):
    expected = {}
    for name, (content, reason) in bad_files(osv_record).items():
        (corpus_dir / name).write_bytes(content)
        expected[name] = reason

    documents, skipped = load_corpus(corpus_dir, max_bytes=2_000)

    # Under a limit of 2,000 bytes the longest fixture record is skipped as well.
    reasons = {item.name: item.reason for item in skipped}
    assert {name: reasons[name] for name in expected} == expected
    assert all(isinstance(item, SkippedFile) for item in skipped)
    assert [item.name for item in skipped] == sorted(item.name for item in skipped)
    assert not {document.id for document in documents} & {name[:-5] for name in expected}


def test_one_bad_file_yields_no_document_and_does_not_stop_the_others(
    corpus_dir: Path, fixture_ids
):
    (corpus_dir / "GHSA-0000-0000-0003.json").write_bytes(b"{not json")

    documents, skipped = load_corpus(corpus_dir, MAX_BYTES)

    assert skipped == [SkippedFile("GHSA-0000-0000-0003.json", "not_json")]
    assert [document.id for document in documents] == sorted(fixture_ids)


def test_a_file_over_the_limit_is_skipped_before_it_is_read(corpus_dir: Path, opened):
    big = corpus_dir / "GHSA-0000-0000-0001.json"
    big.write_bytes(b" " * 2_000)

    with opened:
        _, skipped = load_corpus(corpus_dir, max_bytes=1_500)

    assert SkippedFile("GHSA-0000-0000-0001.json", "too_large") in skipped
    assert str(big) not in opened.paths


def test_a_file_at_the_limit_is_read(tmp_path: Path, osv_record):
    path = write(tmp_path, osv_record(ALPHA, "T", "D."))

    documents, skipped = load_corpus(tmp_path, max_bytes=path.stat().st_size)

    assert [document.id for document in documents] == [ALPHA]
    assert skipped == []


def test_the_name_of_a_skipped_file_is_the_file_name_only(corpus_dir: Path):
    (corpus_dir / "broken.json").write_bytes(b"{")

    _, skipped = load_corpus(corpus_dir, MAX_BYTES)

    assert skipped == [SkippedFile("broken.json", "not_json")]


def test_only_json_files_directly_under_the_root_are_read(
    corpus_dir: Path, osv_record, fixture_ids
):
    nested = corpus_dir / "nested"
    nested.mkdir()
    write(nested, osv_record("GHSA-0000-0000-0001", "T", "D."))
    (corpus_dir / "README.md").write_text("# not a record", encoding="utf-8")
    (corpus_dir / "folder.json").mkdir()

    documents, skipped = load_corpus(corpus_dir, MAX_BYTES)

    assert [document.id for document in documents] == sorted(fixture_ids)
    assert skipped == [SkippedFile("folder.json", "not_a_file")]


def test_parse_record_gives_a_document_or_a_skipped_file(corpus_dir: Path):
    good = parse_record(corpus_dir / f"{ALPHA}.json", MAX_BYTES)
    (corpus_dir / "bad.json").write_bytes(b"[]")
    bad = parse_record(corpus_dir / "bad.json", MAX_BYTES)

    assert isinstance(good, Document) and good.id == ALPHA
    assert bad == SkippedFile("bad.json", "not_an_object")


def test_an_empty_root_gives_nothing(tmp_path: Path):
    assert load_corpus(tmp_path, MAX_BYTES) == ([], [])


def test_a_root_that_is_not_a_directory_is_refused(tmp_path: Path):
    with pytest.raises(CorpusPathError, match="corpus root"):
        load_corpus(tmp_path / "absent", MAX_BYTES)


# --- nothing outside the root is read (FR-003) ---


@pytest.fixture
def outside(tmp_path: Path, osv_record) -> Path:
    """A valid record in a folder beside the corpus root."""
    folder = tmp_path / "outside"
    folder.mkdir()
    return write(folder, osv_record(OUTSIDE_ID, "Outside", "Must never be read."))


def link_cases(corpus_dir: Path, outside: Path) -> dict[str, str]:
    relative = os.path.relpath(outside, corpus_dir)
    assert relative.startswith("..")
    return {
        "to an outside file": str(outside),
        "with a relative target that holds ..": relative,
        "with an absolute target": str(outside.resolve()),
    }


@pytest.mark.parametrize(
    "case",
    ["to an outside file", "with a relative target that holds ..", "with an absolute target"],
)
def test_a_symbolic_link_out_of_the_root_is_refused_and_the_outside_file_is_not_opened(
    corpus_dir: Path, outside: Path, opened, case: str
):
    target = link_cases(corpus_dir, outside)[case]
    link = corpus_dir / f"{OUTSIDE_ID}.json"
    link.symlink_to(target)
    assert link.resolve() == outside.resolve()

    with opened, pytest.raises(CorpusPathError) as caught:
        load_corpus(corpus_dir, MAX_BYTES)

    assert str(outside) not in opened.paths
    assert str(link) not in opened.paths
    assert f"{OUTSIDE_ID}.json" in str(caught.value)
    assert "Must never be read" not in str(caught.value)


def test_a_link_out_of_the_root_stops_the_load_whatever_its_place_in_the_order(
    corpus_dir: Path, outside: Path
):
    # Sorted last: the load still fails as a whole, it does not return the files before it.
    (corpus_dir / "zzzz.json").symlink_to(outside)

    with pytest.raises(CorpusPathError):
        load_corpus(corpus_dir, MAX_BYTES)


def test_a_link_through_an_outside_folder_is_refused(tmp_path: Path, outside: Path, osv_record):
    root = tmp_path / "linked-root"
    root.mkdir()
    (root / "sub").symlink_to(outside.parent, target_is_directory=True)
    (root / f"{OUTSIDE_ID}.json").symlink_to(Path("sub") / outside.name)

    with pytest.raises(CorpusPathError):
        load_corpus(root, MAX_BYTES)


def test_a_link_that_stays_inside_the_root_is_read(corpus_dir: Path, fixture_ids, opened):
    (corpus_dir / "alias.json").symlink_to(f"{ALPHA}.json")

    with opened:
        documents, skipped = load_corpus(corpus_dir, MAX_BYTES)

    # The file that is opened is the one that was checked: the resolved path, not the link.
    assert str(corpus_dir / "alias.json") not in opened.paths
    assert opened.paths.count(str((corpus_dir / f"{ALPHA}.json").resolve())) == 2
    assert [document.id for document in documents] == sorted(fixture_ids)
    assert skipped == [SkippedFile("alias.json", "id_mismatch")]


def test_a_root_given_through_a_link_is_resolved_first(
    tmp_path: Path, corpus_dir: Path, fixture_ids
):
    alias = tmp_path / "alias-root"
    alias.symlink_to(corpus_dir, target_is_directory=True)

    documents, skipped = load_corpus(alias, MAX_BYTES)

    assert [document.id for document in documents] == sorted(fixture_ids)
    assert skipped == []


def test_the_audit_hook_sees_a_file_that_is_opened(corpus_dir: Path, opened):
    # The watch itself must be able to fail: a normal load opens every record.
    with opened:
        load_corpus(corpus_dir, MAX_BYTES)

    assert str((corpus_dir / f"{ALPHA}.json").resolve()) in opened.paths
