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
