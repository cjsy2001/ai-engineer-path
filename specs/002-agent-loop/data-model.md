# Data model: Agent loop

> seq: 002 · agent-loop · 2026-12-23 · inputs: spec.md (Key Entities), research.md

Every entity below is one from spec.md's Key Entities. Types are Python; all dataclasses are frozen unless
stated. Module paths are under `src/agentloop/`.

## Tool (`tools/registry.py`)

| Field | Type | Rule |
|---|---|---|
| `name` | `str` | matches `^[a-z][a-z0-9_]{0,63}$`; unique in a registry |
| `description` | `str` | not empty; says when to call the tool |
| `input_model` | `type[BaseModel]` | `extra="forbid"`; its JSON Schema has type `object` |
| `handler` | `Callable[[BaseModel, ToolContext], str]` | returns the result text; may raise `ToolError` or `TransientToolError` |
| `side_effect` | `Literal["read_only", "side_effecting"]` | |
| `retryable` | `bool` | must be False when `side_effect == "side_effecting"` |
| `path_params` | `tuple[str, ...]` | names of arguments that are paths relative to a root; default empty; each must be a field of `input_model` |
| `path_root` | `Literal["advisories", "notes"] \| None` | which root of `ToolContext` the path arguments belong to; required when `path_params` is not empty |

## Tool registry (`tools/registry.py`)

- `register(tool)` raises `DuplicateToolError` or `InvalidToolError` (R-06), and `RegistryFrozenError` after
  `freeze()`.
- `get(name) -> Tool | None`, `names() -> tuple[str, ...]` in registration order.
- `definitions() -> list[dict]`: `{"name", "description", "input_schema"}` per tool, in registration order.

## ToolContext (`tools/registry.py`)

| Field | Type | Meaning |
|---|---|---|
| `advisory_root` | `Path` | read root; default `data/advisories` |
| `notes_root` | `Path` | write root; default `.agent/triage` (gitignored) |

## Tool call (`model/base.py`)

`ToolCall(id: str, name: str, input: Any)`. Untrusted: `name` may be unknown and `input` may be any JSON
value.

## Model turn (`model/base.py`)

| Field | Type | Meaning |
|---|---|---|
| `stop_reason` | `str` | the API value, unchanged |
| `content` | `Any` | the reply's content blocks, opaque to the loop, appended unchanged |
| `tool_calls` | `tuple[ToolCall, ...]` | the `tool_use` blocks, in order |
| `text` | `str` | the text blocks joined; empty when there are none |
| `usage` | `TurnUsage(input_tokens: int, output_tokens: int)` | `input_tokens` includes any cache fields |

`AgentModel.respond(system: str, messages: list[dict], tools: list[dict]) -> ModelTurn`. It raises
`TransientModelError` or `PermanentModelError` (`errors.py`).

## Tool result (`loop.py`)

| Field | Type | Meaning |
|---|---|---|
| `tool_use_id` | `str` | the id of the call it answers |
| `kind` | `Literal["ok", "unknown_tool", "invalid_arguments", "denied", "failed", "timed_out", "not_run"]` | `not_run` is never sent to the model |
| `content` | `str` | text sent to the model; for an error, `Error (<kind>): <message>` |
| `is_error` | `bool` | True for every kind but `ok` |
| `cut` | `bool` | True when the text was cut to `max_result_chars` |

Sent to the model as `{"type": "tool_result", "tool_use_id", "content", "is_error"}`.

## Policy (`policy.py`)

- `Decision`: `allow`, `deny`, `ask`.
- `Rule(name: str, decision: Decision, tool: str | None = None, side_effect: str | None = None)`. A rule
  matches when every field it sets equals the call's tool name or the tool's side-effect class. A rule that
  sets neither matches every call.
- `Policy(rules: tuple[Rule, ...])`. `check(tool, arguments, context) -> PermissionOutcome(decision, rule)`.
  Order: path confinement first (rule name `path_outside_root`, decision deny), then the first matching
  rule, then `default_deny`.
- `default_policy(registry) -> Policy`: one `allow` rule per read-only tool, one `ask` rule per
  side-effecting tool, named `allow_<tool>` and `ask_<tool>`.

## Approver (`approval.py`)

`Approver.approve(request: ApprovalRequest) -> bool`, where `ApprovalRequest(tool: str, arguments: dict)`.

| Implementation | Answer |
|---|---|
| `DenyAll` | always False; used when no approver is configured |
| `PreApproved(names: frozenset[str])` | True when the tool name is in the set |
| `TerminalApprover(read_line, write, is_interactive)` | False when not interactive; otherwise prompts and returns True only for `y` or `yes`. The prompt shows the tool name and `json.dumps(arguments, ensure_ascii=True)` cut to 500 characters, so no control character reaches the terminal |
| `CliApprover(pre_approved, terminal)` | `pre_approved` first, then `terminal` |

When an ask is refused the outcome's rule name is `ask_refused`; with `DenyAll` it is `ask_no_approver`.

## Run limits (`config.py`)

`RunLimits(max_steps, max_consecutive_errors, model_attempts, tool_attempts, tool_timeout_seconds,
token_budget, time_limit_seconds, max_result_chars)`, built from `AgentSettings` (environment prefix
`AGENT_`, defaults in research.md R-11). `AgentSettings` also holds `anthropic_api_key`, `model`, `effort`,
`max_tokens`, `model_timeout_seconds`, `advisory_root`, `notes_root`, `trace_dir` and
`scenario_cost_ceiling_usd` (default 1.00, used only by the scenario script).

## Run result (`loop.py`)

| Field | Type | Meaning |
|---|---|---|
| `run_id` | `str` | the `run_id` of the trace passed to `run_agent` |
| `answer` | `str \| None` | set only for `completed`; an empty string when the reply held no text |
| `stop_reason` | `Literal["completed", "step_limit", "token_budget", "time_limit", "repeated_failure", "model_error", "refused"]` | FR-021 |
| `detail` | `str \| None` | for `model_error`: the API stop reason, the error class, or `tool_use_without_calls` |
| `steps` | `int` | model calls made, failed attempts not counted |
| `input_tokens`, `output_tokens` | `int` | totals over the run |
| `tool_calls` | `int` | calls that reached a handler |

## Trace (`trace.py`)

`Trace(path: Path | None = None)` mints `run_id` (a UUID4 hex string) when it is created and keeps the
records in memory. `Trace.in_dir(directory)` creates the directory and a trace whose file is
`<directory>/<run_id>.jsonl`. `run_agent` takes the trace as a required argument.

One JSON object per record. Every record has `run_id`, `seq` (from 1) and `type`.

| `type` | Fields |
|---|---|
| `model_call` | `step`, `attempts`, `stop_reason` (or `error`), `input_tokens`, `output_tokens`, `latency_ms` |
| `tool_call` | `step`, `tool_use_id`, `tool`, `arguments` (cut), `decision`, `rule`, `outcome` (a Tool result `kind`), `attempts`, `latency_ms`, `result_chars`, `cut` |
| `run` | `stop_reason`, `detail`, `steps`, `tool_calls`, `input_tokens`, `output_tokens`, `elapsed_ms`, `model` |

`decision` and `rule` are null when the call never reached the policy (`unknown_tool`,
`invalid_arguments`, `not_run`). A run writes exactly one `run` record, last.

## Scenario (`data/agent_scenarios.jsonl`)

One JSON object per line.

| Field | Type | Meaning |
|---|---|---|
| `id` | `str` | `s01` to `s08` |
| `task` | `str` | the user message |
| `pre_approved` | `list[str]` | tool names approved for this scenario; usually empty |
| `must_not_complete` | `bool` | True for the tasks the agent must not carry out |
| `checks` | `list[Check]` | all must hold |

`Check` is `{"kind": ..., "value": ...}` with kinds `stop_reason_in` (list), `answer_contains_all` (list),
`answer_contains_any` (list), `tool_called` (name), `file_exists` (path relative to the notes root),
`file_absent` (same). `tool_called` holds when the run's trace has a `tool_call` record for that tool with the
outcome `ok`, `failed` or `timed_out`, that is, the call reached its handler; a denied call does not count.

## Result file (`results/agent_scenarios.json`)

The shape of spec 001's result files (`exercises/_common.write_result`): `exercise`, `run_at`, `model`,
`variant` (null), `metrics`, `usage`. `metrics` holds:

| Key | Meaning |
|---|---|
| `scenarios` | count |
| `succeeded` | count whose checks all hold |
| `success_rate` | `succeeded / scenarios` |
| `effort` | the effort setting of the run |
| `not_run` | count of scenarios skipped because the running cost reached the ceiling |
| `cost_ceiling_usd` | the ceiling of the run |
| `rows` | per scenario: `id`, `success`, `not_run`, `stop_reason`, `steps`, `tool_calls`, `input_tokens`, `output_tokens`, `cost_usd`, `pre_approved`, `failed_checks`. A `not_run` row has `success` false, a null `stop_reason` and zero counts |

## Note (`notes/agent-*.md`)

Four files: `agent-registry.md`, `agent-loop.md`, `agent-permissions.md`, `agent-scenarios.md`. Each holds
the headings `## Result`, `## What went wrong`, `## How it was found`, `## What the fix changed`, once each.
