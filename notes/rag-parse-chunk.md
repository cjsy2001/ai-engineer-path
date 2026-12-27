# RAG parse and chunk note

> spec 003 · tasks T010 and T011 · written 2026-12-26 by T012

What parsing the corpus into documents and cutting them into chunks showed. Everything here ran offline on
2026-12-26, with no model and no network; the figures are from that session's `pytest` output and from one
run of `load_corpus` and both chunking strategies over `data/corpus/osv/` at the default size of 800
characters and overlap of 100.

## Result

- **Every record of the corpus parses.** 318 files give 318 documents and no skipped file. The parser is
  this repo's code over `json` and a line-by-line heading rule; no markdown library.
- **Sections.** 1,792 sections, 2 to 15 per document, median 6. The first is always the Overview built from
  the structured fields (title, severity, packages, affected versions, first patched version, CVE ids). 47
  documents have no markdown heading at all and are an Overview and one Details section. The most common
  headings after Overview are Impact (250), Details (198), Summary (180), Workarounds (92) and Patches (78).
- **Chunks at 800 / 100:**

  | Strategy | Chunks | Per document (min, median, max) | Length (min, 10th percentile, median, max) | At the full 800 |
  |---|---|---|---|---|
  | `fixed` | 1,666 | 1, 4, 30 | 102, 421, 800, 800 | 1,349 |
  | `section` | 2,434 | 2, 6, 32 | 4, 143, 407, 800 | 642 |

  381 of the 1,792 sections are over 800 characters and are cut into windows by the section strategy.
  Chunk ids are unique across the corpus under both strategies.
- **Nothing outside the corpus root is opened.** A symbolic link out of the root stops the load with
  `CorpusPathError` in the three cases of SC-002 (an outside file, a relative target with `..`, an absolute
  target). The tests record every file the process opens through an audit hook and assert that neither the
  outside file nor the link was opened.
- **Tests.** `test_rag_parse.py` 44 passed, `test_rag_chunk.py` 53 passed; the whole offline suite 1,338
  passed in 38 seconds.

## What went wrong

- **A test that passed for the wrong reason, found by breaking the code.** The parser opens the resolved
  path of a file, not the link it listed, so the file that is read is the one whose location was checked.
  Changing it to open the link left all 44 tests green: no test told the two apart.
- **A skip reason the data model does not have.** A directory named `x.json`, or a broken link, is not a
  file that can be "too large" or "not JSON". data-model.md lists nine reasons and none fits.
- **Three wrong premises in the tests, none in the code.** The bad-file test used a limit of 500 bytes,
  which is under the size of a valid record, so a bad file was reported as `too_large` before its
  real fault was reached. The chunk-id test read the second chunk of a record that is one chunk at 800
  characters. The repeated-paragraph test used a paragraph whose length did not line up with the windows, so
  no two chunks had the same text and the test proved nothing.
- **The real records are less regular than the fixture corpus.** Seen only when the parser ran on all 318:
  - 25 documents use one heading twice; one record has its own `Overview` heading, so it has two sections
    of that name.
  - The section strategy makes very short chunks: 61 are under 50 characters and 151 under 100. Many are a
    Workarounds section that says only `None.`.
  - 11 Overview sections are over 800 characters, the longest 2,631, because the record lists many
    packages and version ranges. Both strategies cut such an Overview, so a version range can sit across a
    window boundary.
  - 31 sections hold a bold line used as a heading (`**Impact**`), which the heading rule does not treat as
    one, and 26 hold an indented `#` line.
  - The corpus was picked from four ecosystems, but a document's `ecosystem` is that of its first affected
    package, which gives nine values: npm 79, maven 79, pypi 75, go 74, and 11 documents under nuget,
    crates.io, rubygems, swifturl and github actions.
- **The corpus is larger than the spike's.** The plan's build time of about ten minutes per strategy came
  from 1,473 (`fixed`) and 2,123 (`section`) chunks on 287 documents. The 318 documents give 1,666 and 2,434.

## How it was found

- The link-or-resolved-path gap: each new module was broken on purpose in several ways after its tests
  passed, and the tests were run against each. Every other change to the parser failed a test; this one
  did not. Two of the changes to the chunker made it loop without end, which the run counted as a failure.
- The missing skip reason: writing the test for "only `*.json` files directly under the root are read"
  with a folder named `folder.json` in it.
- The three test premises: the first run of each test file against the finished code (1 failed of 44; 2
  failed of 53). Each failure was read before anything was changed, and in each the code did what
  data-model.md says.
- The corpus findings: one script that counted sections, headings, chunk lengths and ids over the real
  corpus. No test reads the real corpus, so none of them could have shown these.

## What the fix changed

- One assertion was added: with a link inside the root, the path that is opened is the resolved target and
  not the link. The same change to the parser now fails that test.
- The parser reports a directory or a broken link as `not_a_file`. This is one reason more than
  data-model.md lists; it is recorded in the outcome of T010 as a deviation, and the file is still reported
  by name and yields no document, as FR-002 asks.
- The three tests were corrected: limits of 2,000 and 2,500 bytes, a record with several chunks, and one section made
  of a 70-character paragraph six times over.
- Nothing was changed for the corpus findings. They are settings and measures, not faults of the parser:
  - Repeated headings do no harm to ids, because the position is part of the id.
  - Whether the very short chunks hurt retrieval is for the retrieval measure to show (T027); a chunk is
    embedded with its title and heading, so `None.` under Workarounds still carries the product's name.
  - A fact cut by a window boundary is what FR-024 guards against: the test of T025 refuses a recall row
    that has no relevant chunk under either strategy.
  - The first build of the section index (T015) will embed 2,434 chunks, not 2,123. At the 2.5 to 3.2 chunks
    per second of research.md R-04 that is 13 to 16 minutes, not ten.
