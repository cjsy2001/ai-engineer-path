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
