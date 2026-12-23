# Agent registry note

> spec 002 · tasks T010 to T014 · written 2026-12-23 by T015

What the tool registry, path confinement and the five sample tools showed. Everything here ran offline on
2026-12-23; the figures are from that session's `pytest` and `make lint` output.

## Result

- **The registry is the only source of the tool list.** `ToolRegistry.definitions()` returns `name`,
  `description` and `input_schema` per tool, in registration order, and nothing else. How a tool is handled
  (`side_effect`, `retryable`, `path_params`, `path_root`) is never sent to the model.
- **The tool list sent to the model**, from `build_registry().definitions()`, 3,097 characters of JSON:

  | Tool | Arguments (required in bold) | Class | Retryable |
  |---|---|---|---|
  | `list_advisories` | `severity` | read-only | yes |
  | `read_file` | **`path`** | read-only | yes |
  | `search_advisories` | **`query`**, `max_results` | read-only | yes |
  | `compare_versions` | **`a`**, **`b`** | read-only | no |
  | `write_triage_note` | **`advisory_id`**, **`text`** | side-effecting | no |

- **A tool is checked once, at registration, and then cannot change.** `Tool` is a frozen dataclass, and
  `register` raises `RegistryFrozenError` after `freeze()`. A duplicate name raises `DuplicateToolError`. Each
  of the eight invalid cases of research.md R-06 raises `InvalidToolError` (17 inputs tested).
- **Strict validation is needed to refuse a wrongly typed argument.** The probe of research.md R-06 was run
  again: with a field `n: int`, `model_validate({"n": "12"})` returns `12`, and
  `model_validate({"n": "12"}, strict=True)` fails with error type `int_type` at `('n',)`. The sample-tool
  tests call every handler through strict validation, as the loop will.
- **`confine` keeps a path inside its root without opening anything.** It accepts a plain file, `sub/../file`
  and a new file in a missing folder; it refuses `..`, an absolute path, a sibling folder whose name starts
  with the root's name, a link or linked folder that points outside, and a NUL byte. With `builtins.open`,
  `io.open`, `os.open` and `Path.open` patched to fail, no open was attempted for any case.
- **Tests:** 41 for the registry, 37 for paths, 67 for the sample tools; the whole suite was 760 passed in
  5.36 s after T014.

## What went wrong

1. **Lint failed on a correct test file, twice, because the module under test did not exist yet.** T010 and
   T013 write the tests before T011 and T014 write the module. `ruff` reported I001 (import order) on
   `from agentloop.tools.registry import ...` and later on `from agentloop.tools.advisories import ...`.
2. **The first time, the automatic fix was applied, and it made the file wrong.** `ruff check --fix` moved the
   `agentloop` import up among the third-party imports. Lint passed until T011 created the module, and then
   reported I001 again for the opposite reason.
3. **The record of T010 described the fix wrongly.** Its outcome says ruff "removed one unused import". It was
   an import sort.
4. **A file whose hash was recorded changed afterwards.** The test file of T010 was re-sorted during T011, so
   the hash captured by T010 no longer matches the file.
5. **Still open, by design:** the path check and the open are two steps, so a link swapped in between is not
   caught (research.md R-08). `confine` treats the root itself (`""`, `.`) as inside; a tool that then reads a
   folder as a file reports its own error.

## How it was found

- Items 1 and 2: `make lint` after each test file was written, and again after each module. The second I001
  on the same file, right after the module appeared, showed that ruff decides whether `agentloop.x` is
  first-party by looking for the module on disk.
- Item 3: reading the diff that the fix had made, when the error came back.
- Item 4: the file was edited after `stf_capture_task_outcome` had hashed it.
- Item 5: the probe in research.md R-08 and the `confine` tests for `""` and `.`.

## What the fix changed

- **In T011 the import order was restored** with `ruff check --fix` once the module existed, and the test file
  was listed again as an artefact of T011, so its current hash is on record with a correction of the T010
  text.
- **In T013 the I001 was left alone.** The outcome records it as expected until T014; after T014 `make lint`
  passed with the test file unchanged.
- **Working rule for the remaining test-first tasks:** when lint reports only I001 on an import of a module
  that the next task creates, do not apply the fix; run lint again after that task.
- Nothing was changed for item 5. The limit is stated here and in the permissions note, and is a subject for
  spec 007.
