# Attribution

The sample advisories in `advisories/` come from the GitHub Advisory Database
(<https://github.com/github/advisory-database>), licensed under
[CC-BY 4.0](https://creativecommons.org/licenses/by/4.0/).

Date fetched: 2026-12-22.

`advisories/osv/<id>.json` is each record as fetched. `advisories/<id>.txt` is an adaptation:
selected fields of the record laid out by `exercises/render_advisories.py`.

| Advisory id | URL |
|---|---|
| GHSA-479r-gv45-rqj9 | <https://github.com/advisories/GHSA-479r-gv45-rqj9> |
| GHSA-4fjg-2h4q-fwg3 | <https://github.com/advisories/GHSA-4fjg-2h4q-fwg3> |
| GHSA-4mjw-xr5x-prpc | <https://github.com/advisories/GHSA-4mjw-xr5x-prpc> |
| GHSA-4pxc-9x5p-39fc | <https://github.com/advisories/GHSA-4pxc-9x5p-39fc> |
| GHSA-5rg2-xv9j-gv5p | <https://github.com/advisories/GHSA-5rg2-xv9j-gv5p> |
| GHSA-6wmf-3r64-vcwv | <https://github.com/advisories/GHSA-6wmf-3r64-vcwv> |
| GHSA-8g3h-c45c-7pg3 | <https://github.com/advisories/GHSA-8g3h-c45c-7pg3> |
| GHSA-97x5-8pm7-xfp7 | <https://github.com/advisories/GHSA-97x5-8pm7-xfp7> |
| GHSA-984c-w4rc-mv87 | <https://github.com/advisories/GHSA-984c-w4rc-mv87> |
| GHSA-g38r-8gmr-ghrf | <https://github.com/advisories/GHSA-g38r-8gmr-ghrf> |
| GHSA-gx55-p8g7-p3fh | <https://github.com/advisories/GHSA-gx55-p8g7-p3fh> |
| GHSA-hmmp-q352-cg4j | <https://github.com/advisories/GHSA-hmmp-q352-cg4j> |
| GHSA-hwp8-w8pv-xq8f | <https://github.com/advisories/GHSA-hwp8-w8pv-xq8f> |
| GHSA-m823-94r5-rmmj | <https://github.com/advisories/GHSA-m823-94r5-rmmj> |
| GHSA-pjj3-3jg9-6632 | <https://github.com/advisories/GHSA-pjj3-3jg9-6632> |
| GHSA-qwr2-h49j-j5m8 | <https://github.com/advisories/GHSA-qwr2-h49j-j5m8> |
| GHSA-r5w3-c3gf-w53h | <https://github.com/advisories/GHSA-r5w3-c3gf-w53h> |
| GHSA-rv4q-c6mr-wxp7 | <https://github.com/advisories/GHSA-rv4q-c6mr-wxp7> |
| GHSA-v773-3wx6-qc35 | <https://github.com/advisories/GHSA-v773-3wx6-qc35> |
| GHSA-vxwm-8m4v-3m2w | <https://github.com/advisories/GHSA-vxwm-8m4v-3m2w> |
| GHSA-w757-4qv9-mghp | <https://github.com/advisories/GHSA-w757-4qv9-mghp> |
| GHSA-x24x-6cph-g679 | <https://github.com/advisories/GHSA-x24x-6cph-g679> |
| GHSA-x786-6gw9-p85p | <https://github.com/advisories/GHSA-x786-6gw9-p85p> |
| GHSA-xj2x-f8qw-37mr | <https://github.com/advisories/GHSA-xj2x-f8qw-37mr> |

`token_samples/advisory.txt` is an unchanged copy of `advisories/GHSA-m823-94r5-rmmj.txt`.

`agent_scenarios.jsonl` is written for this repo (spec 002): eight fixed tasks about the advisories above,
each with the checks that decide whether a run succeeded. Its expected values are read from the
`advisories/<id>.txt` files. It is not taken from any other source.

## `data/corpus/` (spec 003)

The records in `corpus/osv/` come from the GitHub Advisory Database
(<https://github.com/github/advisory-database>), licensed under
[CC-BY 4.0](https://creativecommons.org/licenses/by/4.0/). They are public advisories and hold no
confidential text.

Date fetched: 2026-12-26.

`corpus/osv/<id>.json` is each OSV record as fetched by `exercises/rag_fetch_corpus.py`; no record is
edited. The 24 records of spec 001 are copies of `advisories/osv/<id>.json`. Which records were taken,
by which rule, and the full id list by group are in `corpus/SELECTION.md`. The URL of a record is
`https://github.com/advisories/<id>`.

Twelve of the records are widely known advisories, picked by name before any retrieval score was seen:

| Advisory id | Known as | URL |
|---|---|---|
| GHSA-jfh8-c2jp-5v3q | CVE-2021-44228, Log4j | <https://github.com/advisories/GHSA-jfh8-c2jp-5v3q> |
| GHSA-7rjr-3q55-vv33 | CVE-2021-45046, Log4j, incomplete fix | <https://github.com/advisories/GHSA-7rjr-3q55-vv33> |
| GHSA-36p3-wjmg-h94x | CVE-2022-22965, Spring Framework | <https://github.com/advisories/GHSA-36p3-wjmg-h94x> |
| GHSA-599f-7c49-w659 | CVE-2022-42889, Apache Commons Text | <https://github.com/advisories/GHSA-599f-7c49-w659> |
| GHSA-j77q-2qqg-6989 | CVE-2017-5638, Apache Struts | <https://github.com/advisories/GHSA-j77q-2qqg-6989> |
| GHSA-qxxx-2pp7-5hmx | CVE-2017-7525, jackson-databind | <https://github.com/advisories/GHSA-qxxx-2pp7-5hmx> |
| GHSA-8q59-q68h-6hv4 | CVE-2020-14343, PyYAML | <https://github.com/advisories/GHSA-8q59-q68h-6hv4> |
| GHSA-jf85-cpcp-j695 | CVE-2019-10744, lodash | <https://github.com/advisories/GHSA-jf85-cpcp-j695> |
| GHSA-xvch-5gv4-984h | CVE-2021-44906, minimist | <https://github.com/advisories/GHSA-xvch-5gv4-984h> |
| GHSA-qppj-fm5r-hxr3 | CVE-2023-44487, HTTP/2 stream cancellation | <https://github.com/advisories/GHSA-qppj-fm5r-hxr3> |
| GHSA-6c3j-c64m-qhgq | CVE-2019-11358, jQuery | <https://github.com/advisories/GHSA-6c3j-c64m-qhgq> |
| GHSA-mh6f-8j2x-4483 | event-stream and flatmap-stream | <https://github.com/advisories/GHSA-mh6f-8j2x-4483> |

## `data/rag_recall.jsonl` (spec 003)

The recall test set was written for this repository from the text of the corpus above; it is not copied from any other test set. It holds 44 rows, one advisory per row: the 12 widely known advisories, and 8 advisories from each of Go, Maven, npm and PyPI, taken at even steps through the sorted ids of each ecosystem so the choice did not depend on what the advisories say. Each advisory was read as the parser renders it, and one fact it states was chosen (a fix version, a precondition, a workaround, an affected component, an impact). `answer_text` is a span of at most 100 characters copied from one place of that advisory. 28 of the 44 questions describe the flaw without the advisory id, a CVE id, a package name or the product's name; by the loader's rule, which looks only for the advisory id, the CVE ids and the package names, 33 are not named.

No search, embedding or reranking was run while the set was written, and no score had been seen. The only checks run were the loader's rules and `tests/ragpipe/test_rag_recall_set.py`, which asserts that for each row at least one chunk holds the answer text under both chunking strategies at the default size and overlap. All 44 rows met both on the first run, so no row was rewritten. The set is not tuned after a score is seen.

## `data/rag_questions.jsonl` (spec 003)

The harder question set was written for this repository from the text of the corpus above; it is not copied from any other test set. It holds 32 rows, 8 of each kind.

- `answerable`: 8 advisories of the corpus, each asked for one value the advisory states (a version, a port, a name). `answer_text` is that value, kept short because a reply counts as correct when it holds the text.
- `not_answerable`: 8 widely known flaws in products the corpus does not cover (OpenSSL, sudo, Bash, the Linux kernel, OpenSSH, Windows SMB, Exchange Server, glibc). The names of the flaws (Heartbleed, Baron Samedit, Shellshock, Dirty COW, regreSSHion, EternalBlue, ProxyLogon) and their usual answers are in no document. Four of the product words do occur in passing in six documents about other things (an encryption option named `openssl_enc`, a `sudo -l` line in a proof of concept, "glibc-based Linux", a template function `getHostByName`); none of those documents holds an answer.
- `memory_tempting`: 8 of the 12 widely known advisories, each asked for a fact that is public but that its record does not state (who reported it, a nickname, a company, a figure). `absent_texts` holds what a reply from memory would say; each value was checked to be in no document of the corpus.
- `near_miss`: 8 questions about a package or version next to one the corpus covers. `doc_id` is the neighbouring advisory, `absent_texts` holds the neighbour's value as that advisory states it, and `asked` is the package or version of the question. The loader checks `asked` against the neighbouring document only; each of the 8 values (Zola, portalocker, 3.4.7, 3.14.0, github.com/pion/sctp, Wagtail, underscore, ruamel.yaml) was also checked with `documents_holding` to be in no document of the whole corpus, and `tests/ragpipe/test_rag_question_set.py` keeps that check. The first draft asked about Koa 3.4.1; that string occurs in five other advisories as the version of other packages, so it was changed to 3.4.7 before the set was committed.

While the set was written no search, embedding or reranking was run and no model was called through the pipeline or the API; the only tools were the parser, the loader's rules and a substring check over the corpus text. The set was written before the retrieval scores were seen and before any answer was seen, and it is not tuned after a result.
