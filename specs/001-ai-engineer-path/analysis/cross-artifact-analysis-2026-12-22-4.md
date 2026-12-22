# Cross-artifact analysis: Foundations (fourth pass, after the amendment)

> seq: 001 · ai-engineer-path · 2026-12-22 · run analyze-001-20261222-4 · fresh session (picked up from H-009)

Inputs read in full: spec.md, plan.md, research.md, tasks.md and the third report. Read in part, to check
what the amendment touches: data-model.md, verification.md, `exercises/hallucination.py`,
`exercises/embeddings.py`, `tests/test_exercises.py`, `notes/hallucination.md`, `notes/embeddings.md`,
README.md, the Makefile, and both result files. The four artefacts were not changed. `stf_verify` reported no
lifecycle drift, no absent evidence and no marker mismatch before the pass.

Scope: the spec was reopened at specify after implementation for D-012 (embedding model) and D-013 (SC-010).
This pass checks the amended text against the rest of the artefacts and against what was delivered. The 12
Low findings of the third pass (H-01 to H-12) were for implementers to settle in task outcomes; they were not
re-examined here, except H-01, which D-011 closed by leaving the spec wording as written.

## Verdict

**Pass.** Health score **88** (the gate needs 80 or more). High findings: **0**. Critical findings: **0**.

| Severity | Count | Points each | Total |
|---|---|---|---|
| Critical | 0 | −15 | 0 |
| High | 0 | −8 | 0 |
| Medium | 2 | −4 | −8 |
| Low | 4 | −1 | −4 |
| **Score** | | | **88** |

The embedding half of the amendment (D-012) is clean. The SC-010 half (D-013) reached spec.md, plan.md and
research.md, but not everything that depends on it: one clause of T030 and three delivered files still
treat equal rates as a failure of SC-010. Both Medium findings are that one gap, seen from tasks.md and from
the note. Neither blocks the gate, and both must be closed before T038 can record SC-010 as met.

## Findings

| Id | Pass | Severity | Where | Finding | Suggested handling |
|---|---|---|---|---|---|
| I-01 | Inconsistency | Medium | tasks.md T030 plan; spec.md SC-010; `exercises/hallucination.py` lines 206 to 207; `tests/test_exercises.py` lines 882 and 929 to 936 | T030 still says "if the grounded rate is higher than the baseline's, **or both are equal** (risk R2), record it and stop for the user's decision on SC-010". Under the amended SC-010 equal rates meet the criterion, so there is nothing to stop for. The code that T030 produced follows the old rule: when grounded is greater than or equal to baseline it prints "The grounded rate is not lower than the baseline rate (SC-010 is not met).", and a test asserts that line. So the next `make live` prints that SC-010 is not met for a result the spec now accepts. The exit code is 0 either way, so no gate fails. | In the T038 session: change the condition to "higher than", reword the printed line, and update the test. T030's evidence then shows as superseded, which is correct. The T030 clause in tasks.md is corrected only if tasks is reopened; the D-013 note already on that line makes the history readable. |
| I-02 | Coverage | Medium | tasks.md T031; spec.md FR-015, SC-010, SC-012; `notes/hallucination.md` lines 11 to 12 and 45 | No task carries D-013 into the note. T031's plan line was not amended, and the note's Result still reads, in bold, "SC-010 is not met. The bar is an open decision for the final review." FR-015 asks the note to record the observed result; the observation (0 of 24 against 0 of 24) is right, but the verdict on the criterion now contradicts the spec, in a public repo. The spec's own amendment says "the note says so" about the run provoking nothing, which the note does; it does not say the criterion was amended. | In the T038 session: reword the Result and add a line under "What the fix changed" naming D-013. T031's evidence then shows as superseded. |
| I-03 | Inconsistency | Low | research.md header and "Assumptions to verify"; tasks.md header | Neither header records the amendment (plan.md's does). research.md still says the file "stays as it was when the plan phase closed (F-08)", and it was edited on 2026-12-22 for D-012 and D-013. The edits are dated in place (R-09, R-14), so nothing is hidden. | Correct the wording if plan or tasks is reopened again. |
| I-04 | Underspecification | Low | tasks.md T030 tests; plan.md Test strategy | SC-010 has two halves: both rates over at least 20 questions, and grounded not higher than baseline. T030's test command checks the first half only, and no other command compares the two rates. | T038 compares the two rates in `results/hallucination.json` with a one-line command and quotes it in its record. |
| I-05 | Inconsistency | Low | `exercises/embeddings.py` docstring, line 18; research.md R-09 | The docstring says D-012 "replaced the smaller bge-small-en-v1.5 of research.md R-09". R-09 now names bge-base as the decision and bge-small as the first choice, so the pointer reads backwards. | Reword the docstring in the T038 session, or leave it; no behaviour depends on it. |
| I-06 | Underspecification | Low | spec.md Clarifications, session 2026-12-22 | "the harder set is left for spec 003" is a commitment about another spec. Spec 003 is at phase specify with no spec.md, so nothing there records it. | Carry it into spec 003 when it is specified (a memory or a line in its Assumptions). |

Carried and not scored: H-01 of the third pass (`status: draft` in the spec header, SC-009 listed among the
checks that need a key, the US5 wording). D-011 records the user's decision to leave them as written, and the
amendment adds a line that US5 keeps its title.

## What the handoff asked to check

- **Text that still says SC-010 needs a lower rate.** In the four artefacts: none states it as the current
  rule. spec.md quotes the old wording as history (line 135); plan.md R2 says "needed" and is marked closed;
  research.md R-14 has the amendment line. The remaining piece is T030's "or both are equal" clause (I-01).
  Outside the four: `exercises/hallucination.py`, its test, and `notes/hallucination.md` (I-01, I-02).
- **Text that still says the embedding model is bge-small.** None as the current choice. Every mention
  (spec.md Clarifications, research.md R-09, T027, `notes/embeddings.md`) names it as the first model that
  was replaced. `exercises/embeddings.py` sets `BAAI/bge-base-en-v1.5`; `results/embeddings.json` records that
  model and 9 of 10; README.md gives the 219 MB download, which matches the 218,540,167 bytes in research.md.
  data-model.md, the contracts, the Makefile and `.env.example` name no embedding model.
- **The handoff's claim that "the code already implements both decisions".** True for D-012. For D-013 the
  result file is as claimed (0 of 24 for both prompts), but the script's message and the note still state
  the old criterion (I-01, I-02).

## The six passes

1. **Duplication.** No finding. The amendment restates SC-010 in three places (spec.md, plan.md R2,
   research.md R-14) with the same wording, "not higher".
2. **Ambiguity.** No new finding. No TODO, placeholder or `[NEEDS CLARIFICATION]` marker in the four files.
3. **Underspecification.** I-04, I-06.
4. **Invariants and constraints.** No finding. The amendment adds no secret, dependency, action or cloud
   resource. bge-base is MIT-licensed and comes through the same pinned `fastembed`; the lockfile is
   unaffected because the model is downloaded at run time. D-012 states that the model was changed after the
   small model's scores were seen and the data was not, and D-013 that the criterion was changed and not the
   exercise; both are recorded where a reader of the result will find them. Every task still has a
   `{tier/effort}` suffix.
5. **Coverage.** I-02. Otherwise unchanged from the third pass: FR-001 to FR-016 each have a task, each of
   the 38 tasks names an FR, and no id was added, removed or renumbered by the amendment.
6. **Inconsistency.** I-01, I-03, I-05.

## For T038

- Close I-01 and I-02 before recording SC-010 as met, then re-run the gates, because both touch files under
  test (`tests/test_exercises.py`, `tests/test_notes.py`).
- Compare the two rates by command (I-04).
- The handoff's other points stand: remove `.ruff_cache` or run ruff with `--no-cache`; do not run
  `make live` or the context-window exercise without the user's agreement; AV-03 stays open.
