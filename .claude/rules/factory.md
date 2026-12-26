---
paths: [".stf/**", "specs/**"]
---
# Factory (stf plane) rules

- `.stf/export/` is written only by the stf server/CLI. Never hand-edit it. A hand edit to a handoff is
  detected as tampering; an edit elsewhere is simply a lie in git history.
- Identity is `seq` (spec) + `localId` (task). IDs like D-/OQ-/ALT-/EV-/MEM-/H- are minted by the server.
- The tasks.md grammar is strict (see the `stf:spec-lifecycle` skill). If the parser rejects a line, fix the line.
- Plugin bugs are fixed in the factory repo (cjsy2001/secops-task-factory), not worked around here.

## Lessons from spec 001 (retro, 2026-12-23)

- **Measured thresholds need a measurement.** In the plan phase, every success criterion with a number has
  either a spike result cited in research.md, or an entry as an **Assumption** marked "confirm at first run"
  with the task that confirms it. Do not advance plan while a numeric criterion has neither. (SC-009 and
  SC-010 were set unmeasured; they cost D-012, D-013 and a lifecycle reopen after implementation.)
- **An amended criterion is searched for everywhere.** When a decision changes a requirement or criterion,
  grep the code, tests, notes and results for its id and its old wording in the same change, and list the
  files touched in the decision. (D-013 did not reach `exercises/hallucination.py`, its test or its note
  until the fourth analysis.)
- **Self-check the plan before `stf_advance_phase`.** Read plan.md, research.md and data-model.md against
  the finding types that failed analyze on spec 001: error paths that skip the middleware or the log line,
  import paths the test runner cannot resolve, and tasks that would regenerate a hashed file. Analyze stays
  the independent gate; this check only keeps the cheap findings out of it.

## Lessons from spec 002 (retro, 2026-12-26)

- **A task's check command must be able to fail.** Before `stf_import_tasks`, read each `testsCommand` and
  ask what makes it exit non-zero while the task is not done. A setup task does not create the headings or
  files a later check greps for; a check of a live task reads the result that only the live run writes; and
  an exit-code test is grouped, `( cmd; test $? = 2 )`, so a collection error cannot pass it. (The first
  analysis found M4 and L5: T007 and T036 would have passed with nothing recorded.)
- **A clarify decision is written into the spec text in the same phase.** After each `D-NNN` in clarify or
  plan, grep spec.md for every requirement and assumption the decision touches and reword them before
  `stf_advance_phase`. This is the lifecycle form of "an amended criterion is searched for everywhere".
  (D-015 and D-017 left FR-016, FR-017 and A-008 saying the opposite; that failed the first analysis and
  cost D-018, D-019 and a reopen at clarify.)
- **Commit a captured file before another task edits it.** `stf_capture_task_outcome` hashes the working
  file. If the next task changes that file before any commit, the hashed content never reaches git and
  `stf_verify` reports the first task `absent`. For a test-first pair on one file, commit after the first
  capture; the same holds for any file two tasks write, such as verification.md. (T010, T024, T027, T030 and
  T033 had to be reopened and captured again.)
- **Add to the plan self-check:** a task that changes a shared test fixture names the earlier tests whose
  premise it changes (M3); a callback on a security path (an approver, a policy hook) has its behaviour
  stated for an exception and for a value that is not a boolean (the plan was silent; the build chose
  fail-closed); and a branch review compares against `origin/main` after a fetch, not the local `main`.
