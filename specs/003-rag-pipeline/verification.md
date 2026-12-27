# Verification: RAG pipeline

This file records what was observed when an assumption of research.md ("Assumptions to verify", AV-01 to
AV-10) or a measured success criterion of spec.md was checked on the real corpus, the real models or the
CI runner. Each heading is added by the task that made the observation, with a line that starts with
`Observed:`. A heading that is absent has not been checked yet.

## AV-01

Assumption: the fetch script gets at least 300 records with no token. Checked by T005 on 2026-12-26.

Observed: 318 records in `data/corpus/osv/`, fetched on 2026-12-26 with no token: 24 of spec 001 (copied from `data/advisories/osv/`, byte for byte), 12 widely known, and the newest 75 per ecosystem after repeats were removed: pip 71, npm 72, maven 67, go 72. No top-up was needed. Requests: 4 listings, 12 single lookups and 294 raw files, in 69 seconds, none refused. The secret scan (`gitleaks dir data/corpus`, v8.30.1, the repo's config) reported "no leaks found" over 1.87 MB, so no id was left out. Not usable: none.

Also checked on the fetched files: each of the 318 parses as JSON, holds the id of its file name, and has a `summary` and a `details` text; the largest is 36,961 bytes (`RAG_MAX_FILE_BYTES` is 1,000,000).

## AV-06

Assumption: a first build of one strategy finishes in about ten minutes on this machine. Checked by T015 on 2026-12-26 with `make rag-build` (strategy `section`, `BAAI/bge-base-en-v1.5`, 800 / 100).

Observed: first run 318 documents, 2,434 chunks added, 0 kept, 0 removed, 818.6 seconds, which is 2.97 chunks per second; 13 minutes 42 seconds of wall time for the whole command. Second run: 0 added, 2,434 kept, 0 removed, 0.0 seconds (1.6 seconds for the whole command). No file was skipped in either run. The index file is 11.9 MB.

The assumption of ten minutes is not met: the build took 13.6 minutes. The rate is inside the 2.5 to 3.2 chunks per second of research.md R-04; the corpus is larger than the spike's (2,434 chunks against 2,123). The load average was about 8 during the run, from the build's own threads (5,725 seconds of CPU time). The embedding model was already in fastembed's cache on this machine from the spike, so this run downloaded nothing and the time holds no download.

## AV-10

Assumption: `vec0` search is exact at this size (A-014). Checked by T015 on 2026-12-26 on `.rag/index/section.db` (2,434 chunks, 768 dimensions).

Observed: 20 of 20. For each of the first 20 chunks in id order, `nearest(vector, 5)` on the chunk's own stored vector gave the same five ids in the same order as a plain-Python cosine ranking over all 2,434 stored vectors, both sides ordered by distance and then by id. The largest difference between a distance from `vec0` and the one computed in Python was 1.1e-06, which is float32 rounding.
