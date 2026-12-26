# Verification: RAG pipeline

This file records what was observed when an assumption of research.md ("Assumptions to verify", AV-01 to
AV-10) or a measured success criterion of spec.md was checked on the real corpus, the real models or the
CI runner. Each heading is added by the task that made the observation, with a line that starts with
`Observed:`. A heading that is absent has not been checked yet.

## AV-01

Assumption: the fetch script gets at least 300 records with no token. Checked by T005 on 2026-12-26.

Observed: 318 records in `data/corpus/osv/`, fetched on 2026-12-26 with no token: 24 of spec 001 (copied from `data/advisories/osv/`, byte for byte), 12 widely known, and the newest 75 per ecosystem after repeats were removed: pip 71, npm 72, maven 67, go 72. No top-up was needed. Requests: 4 listings, 12 single lookups and 294 raw files, in 69 seconds, none refused. The secret scan (`gitleaks dir data/corpus`, v8.30.1, the repo's config) reported "no leaks found" over 1.87 MB, so no id was left out. Not usable: none.

Also checked on the fetched files: each of the 318 parses as JSON, holds the id of its file name, and has a `summary` and a `details` text; the largest is 36,961 bytes (`RAG_MAX_FILE_BYTES` is 1,000,000).
