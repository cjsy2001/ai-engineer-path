# Cross-artifact analysis: RAG pipeline (second pass)

> seq: 003 · rag-pipeline · 2026-12-26 · run analyze-003-20261226-2 · fresh session (handoff H-019)
> inputs: spec.md, research.md, plan.md, data-model.md, tasks.md as committed in 454e3e5. Their sha256
> values match the plane (`stf_verify`: no drift). Read-only pass: no artefact was edited.
> First pass: analysis/cross-artifact-analysis-2026-12-26.md (score 73, reopened at clarify; D-024, D-025).

## Verdict

**Passes the gate.** Health score **86** (the gate is 80). Critical 0, High 0, Medium 1, Low 10.

`100 − (1 × 4) − (10 × 1) = 86`

All 21 findings of the first pass are fixed, and each fix reads the same in every file that carries it.
The rework left one new gap that bears on a measured criterion (M1) and ten small ones, most of them old
wording that the rework did not reach. None blocks a task as written. Where plan.md and tasks.md differ in
a detail (L5 to L9), tasks.md is the later and more exact text.

Repo facts checked for this report: the Makefile has `ENV_FILE` as R-11 describes it, and `make live`
uses a fixed `--env-file .env`; `make gitleaks` and the pre-commit hook use `zricethezav/gitleaks:v8.30.1`
with `.gitleaks.toml`, the image and config of T005's check; docker is installed; `.gitleaks.toml` has no
path allowlist that would skip `data/`; `tests/conftest.py` removes `ANTHROPIC_API_KEY` and blocks
sockets for every test, `tests/ragpipe/` included; `tests/test_notes.py` and
`tests/agentloop/test_agent_notes.py` name their notes one by one, so the new notes do not touch them;
`exercises/_common.py` has `price_for` (the "price check" of T030) and `write_result` takes `metrics` as
given; `make lint` passes.

## The first pass, finding by finding

| Id | Fixed | Where the fix is, and whether the files agree |
|---|---|---|
| M1 | yes | spec.md FR-021; data-model.md Answer (class table and the paragraph under it); plan.md Answer and The measures; research.md R-12; T020, T030. All say: floor on the hits passed in, context prompts only; `closed_book` takes no hits and always calls |
| M2 | yes | spec.md FR-024; data-model.md "A label that no chunk can meet" and Result file; research.md R-10; plan.md The measures and Test strategy; T024 to T027 |
| L1 | yes | plan.md Test strategy lists the five files and names the two tests that read the committed corpus; T009's objective and the tasks header agree. One row kept old wording (L5 below) |
| L2 | yes | spec.md FR-028, SC-011; data-model.md Result file (`errors`, class `error`); plan.md The measures; T030, T031, T039 |
| L3 | yes | research.md R-11 (all four targets, `$(ENV_FILE)` for build and recall); T002, T038. T002's check does not look at `ENV_FILE` (see Not scored) |
| L4 | yes | T026: builds no model client, does not import `foundations.llm.claude`, same metrics with the key unset and set |
| L5 | yes | data-model.md Answer and Result file (`lowest_best_score`); research.md R-12, AV-03; plan.md Answer; T020, T026, T027 |
| L6 | yes | spec.md SC-002; plan.md Parse; data-model.md Corpus; T010 |
| L7 | yes | T003 and T018 carry no `[P]`; T018 names the class it takes from T017 |
| L8 | yes | tasks header, T022, T027; plan.md Test strategy |
| L9 | yes | research.md R-13; T034; plan.md Test strategy (`test_rag_tool.py`) |
| L10 | yes | data-model.md Context; plan.md Security controls and Test strategy; T020, T023 |
| L11 | yes | research.md R-01 Secret scan; plan.md Security controls and R7; T004 (`--exclude`), T005 |
| L12 | yes | research.md AV-09, AV-10; plan.md Security controls; T015, T027. Two lists were not updated (L6, L7 below) |
| L13 | yes | T013 (`trusted_schema`, `load_extension` refused), T014 (an embedder that raises: exit 2) |
| L14 | yes | data-model.md Harder question set; research.md R-10; T024, T029. See M1 and L1 below |
| L15 | yes | research.md R-01 "Dates of the fixed records" and "What reaches a URL or a path"; T004. One old sentence stayed (L4 below) |
| L16 | yes | data-model.md Result file; T026 |
| L17 | yes | T039: `timeout 60`, the count of this spec's tests, `## AV-02`; plan.md Test strategy has the measured 10 seconds for NFR-007 |
| L18 | yes | data-model.md Index (Build); plan.md Embed and index; T013 |
| L19 | yes | spec.md A-015; research.md R-10 Authoring; T025, T029 |

## Findings

| Id | Sev | Pass | Where | Finding | Fix in |
|---|---|---|---|---|---|
| M1 | Medium | underspecification | spec.md FR-026 (d), A-015; data-model.md Harder question set; research.md R-10; tasks.md T024, T029 | A `near_miss` row is correct only when the corpus does not hold the asked fact for the package or version asked about. The loader checks `asked` against the neighbouring document alone. A second advisory for the same package, or one for the asked version, can be in the corpus (step 3 of R-01 takes the 75 newest per ecosystem, picked by date). The row then has an answer in the corpus, a grounded reply that gives it with a valid citation is counted `unsupported`, and SC-012 ("at least one unsupported answer") can be met by a wrong label. No program check sees it, and A-015 says a program checks every row. | plan: data-model.md adds a corpus-wide rule (for a package: `asked` is in no document's `packages`; for a version: stated per row), or says that this property rests on the author and T029 records the search it did; tasks: T024, T029 |
| L1 | Low | inconsistency | spec.md A-015; data-model.md Harder question set | A-015 sums the loader up as "the absent texts are absent". For `near_miss` the rule of D-025 is the opposite: every `absent_texts` value must be found in the neighbouring document. D-025 changed the rule in plan and did not reword A-015 (the lesson of spec 002). | clarify: A-015 |
| L2 | Low | inconsistency | data-model.md Harder question set; tasks.md T004, T024 | data-model.md says a `memory_tempting` row's `doc_id` is "one of the widely known advisories of `data/corpus/SELECTION.md`". T024 checks against a constant `WIDELY_KNOWN_IDS` in `testsets.py`, which data-model.md does not name. The 12 ids then live in the fetch script, in the constant and in SELECTION.md, and no test says they agree. | plan: data-model.md names the one source; tasks: T024 or T029 asserts the constant equals the group in SELECTION.md |
| L3 | Low | ambiguity | spec.md FR-021, FR-023; data-model.md Context, Answer; plan.md Answer | FR-021 puts the floor on "the chunks selected for the context". data-model.md checks it on the hits passed to `answer`, before the context limit of FR-023 drops hits from the end. After reranking the hits are in rerank order, so the one hit at or above the floor can be the one dropped, and the model is then called with chunks that are all under the floor. It cannot happen at the defaults (five chunks fit in 6,000 characters); it can with a smaller `RAG_CONTEXT_MAX_CHARS`. | plan: data-model.md states the order (drop first, then the floor on what is left), or says the floor is on the hits before the limit; tasks: T020 adds the case |
| L4 | Low | inconsistency | research.md R-01 | The last bullet still says "the script makes 4 list requests and one raw-file request per record". Three bullets above, the same section now counts 4 list requests, 12 single lookups and about 310 raw-file requests. | plan: R-01 |
| L5 | Low | inconsistency | plan.md Test strategy (`test_rag_parse.py`) | The row still reads "`..`, absolute path and outward symlink refused", the three cases as they were before D-024. SC-002, plan.md Parse and T010 have three symbolic links. | plan: the row |
| L6 | Low | inconsistency | tasks.md header; plan.md Test strategy | The header says results of assumption checks "(AV-01 to AV-08)" go to verification.md; there are ten. The plan's list of runs recorded by hand names AV-01 to AV-08 and leaves out AV-09 (T027) and AV-10 (T015). | plan: the list; tasks: header |
| L7 | Low | inconsistency | plan.md Security controls; research.md AV-09; tasks.md T022, T027 | plan.md gives AV-09 to "the task that first has both models on disk". That task is T022, the sample question, which downloads the reranker. research.md and tasks.md give it to the first retrieval measure, T027. | plan: the sentence |
| L8 | Low | inconsistency | plan.md The measures; tasks.md T030 | plan.md says `rag_answers.py` "takes `model=` and `embedder=` arguments". T030 has `main(*, client=None, embedder=None, reranker=None, ...)`. | plan: the sentence |
| L9 | Low | coverage | plan.md Security controls; tasks.md T037 | The control "no `pickle` … in `src/ragpipe/` or the three scripts" is tested for two scripts. T037 checks `exercises/rag_fetch_corpus.py` only for being the one file that imports `urllib`. | tasks: T037 runs the import check on the fetch script too |
| L10 | Low | underspecification | data-model.md Index (Search); research.md R-03, AV-10; tasks.md T013, T015 | The exactness comparison asks for "the same ids in the same order" as a plain cosine ranking. `nearest` has no rule for equal distances (R-03: rows of equal distance come back in an order that is not by id; `search` sorts them later). The fake embedder gives equal vectors for equal texts, and on the real index a float32 distance can tie where the Python ranking does not. A tie would read as a failed AV-10. | plan: data-model.md says how the comparison treats ties (sort both by distance, then id; or compare sets within a tie); tasks: T013, T015 |

## The points the handoff named

- **`asked` and the near-miss rules.** The same in data-model.md, R-10, T024 and T029. Gaps: M1, L1.
- **`WIDELY_KNOWN_IDS`.** L2.
- **The floor on the kept hits against the spike.** R-12 says plainly that the spike figures are of the best
  search hit and that the best of the kept five can only be equal or lower, and AV-03 is now judged on
  `lowest_best_score` of the reranked configuration, which T026 writes and T027 records. A lower kept score
  moves a question toward a decline with no model call, never toward an answer. No finding.
- **`$(ENV_FILE)` against T002's check.** The Makefile variable exists and expands to nothing with no
  `.env`, so `make -n rag-build` matches T002's grep in both cases. The check fails while the targets are
  absent. It does not show that build and recall use `ENV_FILE`. Not scored.
- **T005 needs docker.** So do `make gitleaks` (T039) and the hook's fallback. Docker 29.10.2 is installed.
  `gitleaks dir` exits non-zero on a hit, so the check can fail. No finding.
- **T039 stays open until the push.** Its check greps `## AV-02`, which only the CI result fills. The spec
  cannot close before the user agrees to a push and a pull request. That is what SC-016 asks. No finding.
- **AV-09 by T027, AV-10 by T015.** Both tasks add the heading and their checks grep it. L6, L7, L10.
- **D-023's sentence on the floor.** The decision is still `accepted` with its first wording; D-025
  `corrects` it and quotes the new reading. plan.md names both as in force. A record in the plane, not an
  artefact: not scored.

## The six passes

1. **Duplication.** `test_rag_no_framework.py` is in two rows of the plan's test table; harmless.
2. **Ambiguity.** L3. No `[NEEDS CLARIFICATION]`, TODO or TBD marker in any file.
3. **Underspecification.** M1, L10.
4. **Invariants and constraints.** No new finding. No secret in any artefact; the scan image is pinned by
   tag; no allowlist entry is added without the user; the hook is never bypassed; SQL values are bound;
   the `section` attribute is escaped; billed tasks (T022, T031) wait for the user. With L3 of the first
   pass fixed, `make rag-build` and `make rag-recall` now have the key in their environment when `.env`
   exists; R-11 says so, and T026 tests that the recall script builds no client.
5. **Coverage.** Every FR-001 to FR-034 has a task and every task names an FR. L9.
6. **Inconsistency.** L1, L2, L4 to L8. Counts agree: 39 tasks, 14 phases, 12 widely known ids (the same
   12 in R-01 and in T005's check), five notes and one hand-over note, ten assumptions.

## Lessons of specs 001 and 002, applied

- **Numeric criteria.** SC-010, SC-011, SC-012, NFR-005 and the floor have AV-03 to AV-08 with a task
  each. NFR-007 now has a measured figure (1,089 tests in 10 seconds) and `timeout 60` in T039.
- **Decisions in the spec text.** D-024 is in FR-021, FR-024, FR-028, SC-002, SC-011 and A-015. D-025
  changed the near-miss rule after A-015 was reworded and left it behind (L1).
- **Old wording searched for.** Not everywhere: L4, L5, L6.
- **Check commands can fail.** Read again for T002, T005, T015, T022, T027, T031 and T039: each fails while
  its task is not done. The note checks still pass on four empty headings, as in specs 001 and 002.
- **One file, one task per phase.** Holds for all 14 phases.

## Not scored

- T002's check does not look at `ENV_FILE` (above).
- The tasks header says both "commit at every phase boundary" and "no task commits unless the user asks".
  The implementation session needs the user's standing agreement to commit at phase boundaries, or it
  asks 13 times.
- AV-02 (the CI runner loads `vec0`) is confirmed only at the end, in T039. The first test that loads the
  extension is T013's. A push after Phase 5 would show it early; that is the user's choice.
- D-024 reworded SC-011, SC-002 and A-015 without asking the user. The wording is consistent across the
  files; whether the user accepts it is still open.
- spec.md still says `status: draft`. `TestSetError` starts with `Test` (a pytest collection warning).

## Next step

The gate passes, so the phase advances to done and implementation may start with T001. The eleven findings
stay open in the artefacts. M1 is the one to act on before T029 writes the set: either reopen at plan for
the corpus-wide rule (and take L2 to L10 with it; L1 needs clarify), or let T029's author search the whole
corpus for each `asked` value and record that in `data/ATTRIBUTION.md`, which T029 allows as written.
