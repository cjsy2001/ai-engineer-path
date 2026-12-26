# Cross-artifact analysis: RAG pipeline

> seq: 003 · rag-pipeline · 2026-12-26 · run analyze-003-20261226-1 · fresh session (handoff H-018)
> inputs: spec.md, research.md, plan.md, data-model.md, tasks.md as committed in 32f73d8. Their sha256
> values match the plane (`stf_verify`: no drift). Read-only pass: no artefact was edited.

## Verdict

**Does not pass the gate.** Health score **73** (the gate is 80). Critical 0, High 0, Medium 2, Low 19.

`100 − (2 × 4) − (19 × 1) = 73`

Nothing here is a design fault. The design holds together: every FR has a task, every task names an FR, no
two tasks of one phase write the same file, the numeric criteria each have an assumption with a confirming
task (AV-03 to AV-08), and decisions D-020 to D-022 are written into the spec text. The score fails on the
number of small gaps, and on two that would give a wrong result if a task were built as written (M1, M2).
Three findings sit in spec.md (M2, L2, L6), so the earliest phase at fault is **clarify**.

Repo facts checked for this report: `GHSA-479r-gv45-rqj9` is one of spec 001's 24 records;
`AGENT_MAX_RESULT_CHARS` is 8,000; `exercises/_common.write_result` takes `metrics`, `model`,
`embedding_model` and no settings argument; `FakeClient` raises a scripted exception; `ModelRefused` is a
`ServiceError`; pytest has no `filterwarnings` setting; the spike output matches the figures quoted in
research.md.

## Findings

| Id | Sev | Pass | Where | Finding | Fix in |
|---|---|---|---|---|---|
| M1 | Medium | inconsistency | data-model.md Answer (class table); plan.md The measures; tasks.md T020, T030 | The class table makes a reply `declined` with no model call when "no hit has `score >= RAG_SCORE_FLOOR`". The `closed_book` condition sends no hits, so by the table every closed-book row is a decline with zero model calls. plan.md says closed book "sends no context and skips retrieval" and expects a model call. Nothing says the floor applies to the two context prompts only. T030's tests ("`closed_book` making no search") pass on the wrong build, and SC-012 leans on the closed-book condition (AV-05). | plan: data-model.md states that the floor check runs only for the context prompts; tasks: T020 and T030 assert one model call per closed-book question |
| M2 | Medium | underspecification | spec.md FR-024; data-model.md Recall test set; research.md R-10; tasks.md T024 to T027 | FR-024 says the labels "stay valid when the chunking changes". The loader checks only that `answer_text` is in the document. A text that crosses a window boundary (longer than overlap + 1 = 101 characters in `fixed`, or inside a cut section) has no relevant chunk in that strategy, so the question can never be found and counts as a retrieval miss. Such a row cannot be told from a real miss in `rows`, and it bears on SC-010's 0.80. | clarify: FR-024 names the rule; plan: the loader or the measure checks that each row has at least one relevant chunk in each strategy, or the result file counts rows with none; tasks: T024, T026 |
| L1 | Low | inconsistency | plan.md Test strategy; tasks.md T004, T006, T009, T025, T029 | tasks.md adds `test_rag_errors.py`, `test_rag_fixtures.py`, `test_rag_fetch_corpus.py`, `test_rag_recall_set.py` and `test_rag_question_set.py`; the plan's table lists none. The plan says only `test_rag_testsets.py` reads the committed corpus; in tasks.md it uses the fixture corpus and the two new set tests read the real one. T009's objective ("no test reads the real corpus") is then not true. | plan: the table and the last paragraph of Test strategy |
| L2 | Low | underspecification | spec.md FR-019, FR-027, FR-028, SC-011; data-model.md Result file; tasks.md T031, T039 | The row class `error` (a model call that fails) exists in data-model.md and plan.md and not in spec.md. SC-011 asks for `not_run` equal to 0 and is silent on `error` rows: a run with errors on questions that are not answerable still meets it. T039 judges such rows "not correct", which is not the same as requiring none. | clarify: FR-028 or FR-029 names the class; SC-011 states the number of `error` rows it allows |
| L3 | Low | inconsistency | research.md R-11, R-12; tasks.md T002; Makefile | `.env.example` gains the `RAG_` settings, and `rag-ask` and `rag-answers` load `.env`. `rag-build` and `rag-recall` do not. A value changed in `.env` (strategy, embedding model, chunk size) reaches the ask and not the build. Most cases end in a named error; the cause is not obvious. The Makefile already has `ENV_FILE` for this. | plan: R-11 says which targets load `.env` and why; tasks: T002, T038 |
| L4 | Low | inconsistency | tasks.md T007, T026; plan.md The measures | T007 puts the key in `RagSettings`. T026 says the recall script "never reads `ANTHROPIC_API_KEY`" and tests that "its imports hold no reference to the key". The script takes `settings`, so it imports `ragpipe.config`. The test cannot be written as stated. | tasks: T026 states what is checked (the script builds no model client and runs with the key unset) |
| L5 | Low | ambiguity | spec.md FR-021; research.md R-12; data-model.md Answer; plan.md The measures (AV-03) | R-12 defines the floor on "the best hit of the vector search, before reranking". data-model.md checks the hits passed to `answer`, which are the 5 kept by the reranker out of 20. The two differ when the reranker drops the best search hit. AV-03 is measured on the first. | plan: one definition in data-model.md; tasks: T020, T026 |
| L6 | Low | underspecification | spec.md SC-002; plan.md Parse; tasks.md T010 | SC-002 asks for a refusal of `..` and of an absolute path. `load_corpus(root)` lists the files itself, so the only way out of the root is a symbolic link; `parse_record(path, max_bytes)` has no root to check against. T010 turns all three cases into symbolic links. | clarify or plan: say through which call a `..` or absolute path can arrive, or reword SC-002 to the cases that exist |
| L7 | Low | inconsistency | tasks.md T003, T018 | Both carry `[P]` and both have a dependency. T003 asserts that `sqlite-vec` is a dependency (T001 adds it). T018 returns `Hit`, which T017 defines in `search.py`. | tasks: drop `[P]`, or say what each waits for |
| L8 | Low | inconsistency | tasks.md header, T022, T027 | The header lists T005, T015 and T027 as the tasks that use the network. `make rag-ask` in T022 runs with reranking on, so the reranker model (about 80 MB) is first downloaded there, not in T027. | tasks: header, T022, T027 |
| L9 | Low | underspecification | spec.md FR-031; research.md R-13; tasks.md T034 | The tool returns one JSON line per hit and `k` goes to 10. Ten chunks of 800 characters with title and keys are over the 8,000-character limit, and the loop cuts the text in the middle of a line. FR-031 says the result is "within the registry's result size limit". No test covers `k = 10`. | plan: R-13 says the handler drops whole hits to fit; tasks: T034 |
| L10 | Low | invariants | data-model.md Context; tasks.md T020, T023 | Only `<chunk` and `</chunk` are rewritten. The section heading comes from corpus text and is written into the attribute `section="..."` as it is, so a heading with `"` or `>` can add an attribute or end the tag early. The citation check is unaffected (it uses the ids that were sent), so FR-022 holds; the block is still malformed. | plan: escape `"`, `<` and `>` in attribute values; tasks: T023 adds the case |
| L11 | Low | invariants | research.md R-01; tasks.md T005; `.claude/rules/security.md` | About 310 fetched advisories are committed. An advisory that quotes a sample key or token can stop the commit at the gitleaks hook, which must not be bypassed. T005 says "do not edit a fetched record" and the selection rule is fixed, so the task has no stated way out. | tasks: T005 scans `data/corpus/` before recording and asks the user on a hit; plan: R-01 says a blocked record is left out and listed in SELECTION.md |
| L12 | Low | underspecification | spec.md NFR-003, A-014; plan.md Security controls; research.md R-03, Assumptions to verify | Two things the spec asks the plan to settle are left open and are not in the AV table: whether `fastembed` pins a model revision (NFR-003), and whether `vec0` search is exact (A-014; a test stands in for the docs). The project rule is that an unknown is an Assumption. | plan: two AV rows with their tasks (T015, T013) |
| L13 | Low | coverage | plan.md Embed and index ("each with a test"), Security controls; tasks.md T013, T014 | Two stated controls have no test in a task: the build command's exit 2 when the embedder raises, and `trusted_schema` off with extension loading switched off after `vec0`. | tasks: T013, T014 |
| L14 | Low | ambiguity | data-model.md Harder question set; tasks.md T024, T029 | For `near_miss`, `absent_texts` is checked against "the text of `doc_id` … when the corpus has it". With `doc_id` null nothing is checked, so the rule cannot fail for such a row. It is also not said whether `doc_id` is the neighbour or the item asked about. | plan: data-model.md fixes `doc_id` for `near_miss` and what the loader checks when it is null |
| L15 | Low | underspecification | research.md R-01; tasks.md T004 | The raw path needs the year and month of `published_at`. The 12 widely known advisories are not in the four listings, and R-01 counts "4 list requests and one raw-file request per record": the lookup of their dates is not described. The date part of the path is also not validated (the id is). | plan: R-01; tasks: T004 |
| L16 | Low | inconsistency | spec.md FR-025; data-model.md Result file | FR-025 asks for "the settings" in the recall result file. The `metrics` of `rag_recall.json` hold `k`, `candidates` and `reranker`, and not the chunk size, the overlap or the score floor; `write_result` has no other place for them. | plan: data-model.md adds them to `metrics` |
| L17 | Low | coverage | spec.md NFR-007, SC-001, SC-016; research.md AV-02; tasks.md T039 | T039's command does not fail when the suite takes over 60 seconds, when fewer than 40 tests belong to this spec, or when `## AV-02` is absent. The three are read by the reviewer only. NFR-007 has no measured figure and no assumption. | tasks: T039's command counts the tests and checks the time; AV-02 gets its own check after the push |
| L18 | Low | inconsistency | data-model.md Index (Build); plan.md Embed and index; tasks.md T013 | data-model.md says `sync` works "in one transaction on both tables". plan.md and T013 commit each batch of 32 in its own transaction so that an interrupted build keeps whole batches. | plan: data-model.md wording |
| L19 | Low | inconsistency | spec.md A-015; research.md R-10; tasks.md T025, T029 | A-015 says the sets are "checked by hand against the source". R-10 and the tasks have the implementer write them and the loader check them; no step is a check by a person. T029's "no model call is made while writing" also reads oddly for a task done by a model. | clarify: A-015 says what the check is; tasks: T025, T029 wording |

## The six passes

1. **Duplication.** None that matters. The class rules are in FR-019 and data-model.md; the second adds the
   order and the full stop and does not contradict the first.
2. **Ambiguity.** L5, L14. No `[NEEDS CLARIFICATION]`, TODO or TBD marker in any file.
3. **Underspecification.** M2, L2, L6, L9, L12, L15.
4. **Invariants and constraints.** L10, L11. Checked and found in order: no secret in any artefact; the key
   is a `SecretStr`; no `pickle`; SQL values are bound parameters; no workflow change; dependencies pinned by
   the lockfile; no `continue-on-error`; billed tasks (T022, T031) wait for the user.
5. **Coverage.** Every FR-001 to FR-034 has at least one task and every task T001 to T039 names an FR. Gaps
   are at the level of single tests and checks: L13, L17.
6. **Inconsistency.** M1, L1, L3, L4, L7, L8, L16, L18, L19. Counts agree: 39 tasks, 14 phases, 12 widely
   known advisories ("at least 10" in the spec), five notes and one hand-over note.

## Lessons of specs 001 and 002, applied

- **Numeric criteria.** SC-010, SC-011, SC-012 and NFR-005 each have an assumption and a confirming task.
  NFR-007 (60 seconds) has neither (L17).
- **Decisions in the spec text.** D-020, D-021 and D-022 are in FR-001, FR-008, FR-034, NFR-004, A-016, A-017
  and Out of Scope. D-023 added the `error` class without a line in the spec (L2).
- **Check commands can fail.** Each `tests:` line was read for what makes it fail while the task is not
  done. The exit-code test of T014 is grouped. The live checks read files that only the live run writes
  (T015, T022, T027, T031). The weak ones are T039 (L17) and the note checks, which pass on four empty
  headings, as in specs 001 and 002.
- **One file, one task per phase.** Holds for all 14 phases. Files written in more than one phase
  (`cli.py`, `pipeline.py`, `test_rag_cli.py`, `verification.md`, `data/ATTRIBUTION.md`) are named in the
  header with the commit rule.

## Not scored

- `TestSetError` starts with `Test`. A test module that imports it gets a pytest collection warning. It is
  harmless here because pytest has no `filterwarnings = error`.
- spec.md still says `status: draft`.

## Next step

Reopen at **clarify** (M2, L2, L6 and L19 change spec.md), carry the fixes through plan and tasks in one
session, then run analyze again in a fresh session.
