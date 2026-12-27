# RAG index note

> spec 003 · tasks T008 and T013 to T015 · written 2026-12-26 by T016

What embedding the chunks and keeping them in a sqlite-vec index showed. The tests ran offline with the
fake embedder; the one real build ran on 2026-12-26 with `BAAI/bge-base-en-v1.5` on this machine's CPU,
with no model call and nothing billed. Figures are from that session's command output and from
`specs/003-rag-pipeline/verification.md` (AV-06, AV-10).

## Result

- **The index is one SQLite file per strategy.** `meta`, `chunks` and the `vec0` table `vectors`, written
  by this repo's code over `sqlite3` and `sqlite-vec` 0.1.9. The section index of the real corpus holds
  2,434 chunks of 768 dimensions in 11.9 MB.
- **The first build took 818.6 seconds, not ten minutes.** 318 documents, 2,434 chunks added, 2.97 chunks
  per second, 13 minutes 42 seconds for the whole command. research.md R-04 estimated about ten minutes
  from the spike; the rate it measured (2.5 to 3.2 chunks per second) held, the number of chunks did not.
- **The second build added nothing.** 0 added, 2,434 kept, 0 removed, in 0.0 seconds; the whole command
  took 1.6 seconds. Chunks are matched by id, and an id holds a hash of the
  settings and the text, so an unchanged chunk is never embedded twice.
- **Search is exact at this size.** For the first 20 chunks in id order, `nearest` on the chunk's own
  vector gave the same five ids in the same order as a plain-Python cosine ranking over all 2,434 stored
  vectors: 20 of 20. The largest difference in a distance was 1.1e-06.
- **What the store refuses**, each with its own error and before anything is written or searched:
  - a vector of the wrong length, with a value that is not finite, or of all zeros (`InvalidVectorError`);
  - an index built with another `format_version`, `embedding_model` or `dimension`
    (`IndexMismatchError`, which names the key and both values);
  - a missing file (`IndexNotBuiltError`), and a text file, an empty file, a database with other tables,
    one with a meta key missing, or one whose chunk and vector counts differ (`IndexCorruptError`);
  - a filter field other than `severity`, `ecosystem` and `doc_id`, and a filter value that is not text
    (`InvalidFilterError`).
- **The connection can do less than SQLite allows.** After `open` and after `create`,
  `PRAGMA trusted_schema` reads 0 and `select load_extension('x')` fails with "not authorized".
- **Tests.** `test_rag_embed.py` 16 passed, `test_rag_store.py` 121 passed, `test_rag_cli.py` 48 passed;
  the whole offline suite 1,507 passed.

## What went wrong

- **The build time estimate was for a smaller corpus.** The spike's section index had 2,123 chunks on 287
  documents; the fetched corpus has 318 documents and 2,434 chunks. AV-06 is recorded as not met.
- **The data model gave `sync` no way to do one of its own rules.** It says a build with another strategy,
  size or overlap rewrites those meta keys, but its signature is `sync(chunks, embedder)`: the build's
  settings never reach the store.
- **Equal on paper is not equal in float32.** The fake embedder makes vectors of small whole-number counts,
  so two different chunks can have exactly the same cosine to a question. The distances `vec0` returned
  for them differed in the last bits, so "by distance, then by chunk id" put them in the order of that
  noise and not of their ids. A test that rounded distances to five places before checking the order
  failed on it.
- **Two more wrong premises in tests, none in the code.** A test renamed the fake embedder through a class
  attribute, which the constructor overwrites, so the "other" embedder was the same one and no mismatch was
  raised. A hand-made set of texts meant to have ten different distances had two equal ones.
- **Two checks that no test could tell from their absence.** With the check for missing tables removed,
  `open` still raised `IndexCorruptError`, through the SQL error of the next statement. With the strategy
  check of `index_path` removed, the build still stopped, in the chunker.
- **sqlite-vec as research.md R-03 found it, now in code:**
  - a KNN query takes no second sort key, so ordering by id cannot be asked of it;
  - a zero vector has no cosine distance and would come back first;
  - the pages read do not say whether the search is exact.
- **The embedding model was not downloaded in this run.** It was in fastembed's cache from the spike, so
  the 219 MB download of the plan did not happen and the measured time holds none. A machine without the
  cache will take longer by the download.

## How it was found

- The build time: the `seconds` line of the first `make rag-build`, against R-04.
- The missing arguments of `sync`: writing the test "a changed strategy or size replaces every chunk and
  rewrites `meta`" before the code, and finding nothing to pass.
- The float32 order and the two premises: the first run of `test_rag_store.py` against the finished code,
  5 failed of 121. Each failure was read before anything was changed.
- The two checks without a test: each module was changed on purpose, one change at a time, after its
  tests passed, and the tests were run against each change: 28 changes to `store.py` and 22 to `cli.py`
  and `pipeline.py`. One of each set left every test green. One of the 22 was not a valid program and was
  done again by hand.
- Exactness: the comparison of AV-10 on the real index, and the same comparison on fake vectors in
  `test_rag_store.py` for six questions and three values of `k`.

## What the fix changed

- Nothing was changed for the build time. It is recorded as measured; the second strategy's build (T027)
  should be planned at about 1,666 chunks at 3 per second, near ten minutes.
- `sync` takes the build's `strategy`, `size` and `overlap` as keyword arguments and rewrites a key that
  differs in the same transaction as the removal. This is an addition to data-model.md, recorded in the
  outcome of T013.
- The order rule stayed as it is, and the test now checks it on the distances as returned. The tie-break
  by chunk id holds for distances that are equal bit for bit, which is the case for identical vectors
  (two chunks with the same title, heading and text). For vectors that differ, the last float32 bit
  decides, and no rounding is applied: rounding would only move the same problem to the rounding edge.
- The two tests were corrected (the name is set on the instance; texts whose cosine rises with a count).
- One assertion on the message of `IndexCorruptError` and one test of `index_path` were added; the two
  changes that had passed now fail 2 and 5 tests.
- The three sqlite-vec findings are each a rule with a test: `nearest` sorts the returned rows in Python,
  a zero vector is refused for a chunk and for a query, and exactness is a test on fake vectors and a
  recorded check on the real index.
- Beyond the plan, the build command stops before loading the model when a file was skipped or the corpus
  is empty, and prints only the type of an error that is not the pipeline's own.
