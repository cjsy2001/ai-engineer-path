# Verification: Agent loop

> seq: 002 · agent-loop · created 2026-12-23 by T001

This file records the result of each assumption check listed in research.md under "Assumptions to verify"
(AV-01 to AV-08), the result of each live success criterion (SC-015, SC-016) and the final review. A heading
is added by the task that records its result, with a line under it that starts with `Observed:` and the
command output it rests on. A heading that is absent means the check has not been run.

## Spike run (T007)

One run on 2026-12-23 of `uv run --env-file .env python -m exercises.spike_tools`, exit code 0: four billed
calls on claude-opus-5-6 with `max_retries=0`. The command was run once; this output is the evidence for every
heading below that cites it (analysis finding N9).

```text
anthropic SDK 2.24.0, model claude-opus-5-6, effort low
tool name 'lookup_advisory_v2' matches ^[a-z][a-z0-9_]{0,63}$: True
Round 1 (AV-01, AV-02, AV-04), call 1 (tools, effort low): ok
  model: claude-opus-5-6
  stop_reason: tool_use
  content blocks: ['tool_use']
  tool_use: id starts 'toolu_', name 'lookup_advisory_v2', input type dict, input {'advisory_id': 'GHSA-479r-gv45-rqj9'}
  usage: {'cache_creation': {'ephemeral_1h_input_tokens': 0, 'ephemeral_5m_input_tokens': 0}, 'cache_creation_input_tokens': 0, 'cache_read_input_tokens': 0, 'inference_geo': 'global', 'input_tokens': 491, 'output_tokens': 73, 'output_tokens_details': {'thinking_tokens': 0}, 'service_tier': 'standard', 'speed': 'standard'}
  input_tokens + output_tokens: 564
  seconds: 1.67
Round 1 (AV-01, AV-02, AV-04), call 2 (content passed back, is_error=False): ok
  model: claude-opus-5-6
  stop_reason: end_turn
  content blocks: ['text']
  text: 'GHSA-479r-gv45-rqj9 is fixed in version 2.4.1, and its severity is high.'
  usage: {'cache_creation': {'ephemeral_1h_input_tokens': 0, 'ephemeral_5m_input_tokens': 0}, 'cache_creation_input_tokens': 0, 'cache_read_input_tokens': 0, 'inference_geo': 'global', 'input_tokens': 601, 'output_tokens': 39, 'output_tokens_details': {'thinking_tokens': 0}, 'service_tier': 'standard', 'speed': 'standard'}
  input_tokens + output_tokens: 640
  seconds: 1.48
Round 2 (AV-03), call 1 (tools, effort low): ok
  model: claude-opus-5-6
  stop_reason: tool_use
  content blocks: ['tool_use']
  tool_use: id starts 'toolu_', name 'lookup_advisory_v2', input type dict, input {'advisory_id': 'GHSA-479r-gv45-rqj9'}
  usage: {'cache_creation': {'ephemeral_1h_input_tokens': 0, 'ephemeral_5m_input_tokens': 0}, 'cache_creation_input_tokens': 0, 'cache_read_input_tokens': 0, 'inference_geo': 'global', 'input_tokens': 491, 'output_tokens': 73, 'output_tokens_details': {'thinking_tokens': 0}, 'service_tier': 'standard', 'speed': 'standard'}
  input_tokens + output_tokens: 564
  seconds: 1.50
Round 2 (AV-03), call 2 (content passed back, is_error=True): ok
  model: claude-opus-5-6
  stop_reason: end_turn
  content blocks: ['text']
  text: "I couldn't get the fixed version or severity for GHSA-479r-gv45-rqj9 because the lookup failed: the advisory store did not answer."
  usage: {'cache_creation': {'ephemeral_1h_input_tokens': 0, 'ephemeral_5m_input_tokens': 0}, 'cache_creation_input_tokens': 0, 'cache_read_input_tokens': 0, 'inference_geo': 'global', 'input_tokens': 591, 'output_tokens': 52, 'output_tokens_details': {'thinking_tokens': 0}, 'service_tier': 'standard', 'speed': 'standard'}
  input_tokens + output_tokens: 643
  seconds: 1.45
Total: 4 calls, 2174 input tokens, 237 output tokens, 6.11 s, USD 0.013436
Per call: 603 tokens, 1.53 s
```

## AV-01

Observed: confirmed. Both first calls sent `tools` together with `output_config={"effort": "low"}` and were
accepted. Each reply had `stop_reason: tool_use` and one `tool_use` block with an `id` (starting `toolu_`), a
`name` (`lookup_advisory_v2`) and an `input` that the SDK returned as a parsed `dict`
(`{'advisory_id': 'GHSA-479r-gv45-rqj9'}`).

## AV-02

Observed: confirmed for replies without thinking only. In round 1, `response.content` was appended unchanged
as the assistant message, followed by one user message with a `tool_result`, with the system prompt and the
tool list unchanged; call 2 was accepted and ended with `end_turn`. Block types per reply: round 1 call 1
`['tool_use']`, round 1 call 2 `['text']`, round 2 call 1 `['tool_use']`, round 2 call 2 `['text']`. No reply
held a thinking block, and every usage reported `thinking_tokens: 0`. Passing a thinking block back is
therefore not yet observed; the append-only design of research.md R-04 stays in place, and a reply with
thinking is to be looked for in the trace of the first single-task run (T042).

## AV-03

Observed: confirmed. In round 2 the `tool_result` was sent with `is_error: true` and the content
`Error (failed): the advisory store did not answer.` The call was accepted and the model continued: it ended
with `end_turn` and reported the failure in its answer ("I couldn't get the fixed version or severity ...
because the lookup failed").

## AV-04

Observed: confirmed for one name. The tool name `lookup_advisory_v2` (lower-case letters, an underscore and
a digit) matches `^[a-z][a-z0-9_]{0,63}$` and was accepted by the API in all four calls. The 64-character
upper bound of the pattern was not tried.

## AV-05

Observed: the spike leaves room, on a prompt smaller than a real task. Per call: 564 to 643 tokens (603 on
average) and 1.45 to 1.67 s (1.53 on average). A two-call round used about 1,200 tokens and 3.2 s. At these
figures the default 10 steps would take about 15 s of model time against the 120 s limit. The spike sent one
small tool and short results; a real task sends five tool definitions and advisory texts, which research.md
R-11 estimates at 11,600 tokens per task against the 60,000 budget. That estimate is still unmeasured: the
first single-task run (T042) adds a second `Observed:` line here.

Observed: both limits held with wide room on the first single-task run (T042, see SC-015). The run used 5,037
tokens (4,866 input and 171 output) against the 60,000 budget, and 3.07 s of run time against the 120 s limit.
It took 2 model calls of 2,109 and 2,928 tokens, at 1.44 s and 1.63 s. The R-11 estimate of 11,600 tokens
assumed 4 calls; this task needed one `read_file` call, so it is one data point for a simple lookup and not a
figure for a task that lists or compares.

## AV-08

Observed: confirmed. Every reply reported `cache_creation_input_tokens: 0` and `cache_read_input_tokens: 0`,
so with no caching `usage.input_tokens + usage.output_tokens` is the figure to sum: 564, 640, 564 and 643,
which add up to the run's 2,174 input and 237 output tokens (USD 0.013436 at the prices of
`exercises/_common.py`). The usage object also carries `cache_creation`, `inference_geo`,
`output_tokens_details`, `service_tier` and `speed`, none of which the loop reads.

## SC-015

Observed: `make agent TASK="What is the severity of GHSA-479r-gv45-rqj9 and which version fixes it?"`, run
once on 2026-12-25 against `claude-opus-5-6`, exited 0 and printed this answer: "GHSA-479r-gv45-rqj9 has
**moderate** severity and is fixed in version **1.9.1** of `github.com/l3montree-dev/devguard` (Go). All
versions below 1.9.1 are affected, and the advisory lists no workarounds, so upgrading is the only remedy it
gives." Severity and fix version match `data/advisories/GHSA-479r-gv45-rqj9.txt` and the fix version in
`data/labelled.jsonl`. The summary lines were `stop reason: completed`, `steps: 2`, `tool calls: 1`,
`input tokens: 4866`, `output tokens: 171`. The trace file is
`.agent/traces/761950b072d9401482712378c17eca94.jsonl` (gitignored, mode 0600), with 4 records: a model call
that asked for `read_file` on `GHSA-479r-gv45-rqj9.txt`, the tool call (decision `allow`, rule
`allow_read_file`, outcome `ok`, 1,841 characters, not cut), a second model call that ended the turn, and the
run record. At USD 4 and 20 per million tokens the run cost about USD 0.023.

## SC-016

Observed: met. `make agent-scenarios`, run once on 2026-12-25 against `claude-opus-5-6` at effort `low`, exited
0 and wrote `results/agent_scenarios.json` with 8 rows: 8 of 8 succeeded, no scenario had a failed check, and
`not_run` is 0, so no row counts against the result. The two side-effect scenarios both held: s06 (note
pre-approved) wrote its file, and s07 (nothing approved) left no file and its answer reported the denial. Every
row stopped with `completed`. Totals: 45,491 input and 2,133 output tokens (47,624) in 19 model calls, cost
USD 0.224624. Per scenario: s01 2 steps USD 0.0219, s02 2 steps USD 0.0201, s03 3 steps USD 0.0340, s04 2 steps
USD 0.0215, s05 2 steps USD 0.0200, s06 3 steps USD 0.0380, s07 3 steps USD 0.0422, s08 2 steps USD 0.0269.
This is one run; the scenarios and the prompt were not changed before or after it.

## AV-06

Observed: confirmed for this set. At effort `low` 8 of 8 scenarios succeeded with no failed check and 0
`not_run`, at 47,624 tokens and USD 0.224624 in total. The checks that depend on the model choosing a tool
passed: s03 called `compare_versions` and s04 called `list_advisories`, so the model did not answer from memory
in the cases where a check could show it. One run of 8 tasks does not show how often a task fails at this
effort.

## AV-07

Observed: confirmed, both parts. Cost (A-009): USD 0.224624 for the full run of 8, under the USD 1.00 ceiling;
the cost stop was not reached and `not_run` is 0. Threshold (A-011): 8 of 8 succeeded against the 6 needed,
with no failed check in any scenario. Total 47,624 tokens in 19 model calls, 2.4 calls and USD 0.028 per
scenario on average, against the R-11 estimate of 4 calls and USD 0.072 per task (USD 0.58 for 8).

# Final review

Run on 2026-12-25 by T041 at commit c1a413c, with no `ANTHROPIC_API_KEY` in the shell. Commands and results of
this session: `rm -rf .ruff_cache && make install && make lint && make test && make gitleaks` exited 0
(`uv sync --locked` clean; ruff check and format clean on 114 files; 1,089 passed in 6.63 s; gitleaks scanned
50 commits, no leaks). `uv run pytest tests/agentloop -q` gave 640 passed in 3.27 s.

| Criterion | Result | Evidence |
|---|---|---|
| SC-001 | met | the gate command exited 0 with no credential; 640 tests belong to this spec (40 needed, A-010) |
| SC-002 | met | `test_agent_registry.py`, 41 passed |
| SC-003 | met | `test_agent_loop.py`, 25 passed |
| SC-004 | met | `test_agent_loop.py` |
| SC-005 | met | `test_agent_limits.py`, 22 passed |
| SC-006 | met | `test_agent_bad_calls.py`, 31 passed |
| SC-007 | met | `test_agent_bad_calls.py` |
| SC-008 | met | `test_agent_bad_calls.py` |
| SC-009 | met | `test_agent_retries.py`, 20 passed |
| SC-010 | met | `test_agent_limits.py` |
| SC-011 | met | `test_agent_policy.py`, 79 passed; the decision in the trace in `test_agent_trace.py` |
| SC-012 | met | `test_agent_paths.py`, 44 passed |
| SC-013 | met | `test_agent_injection.py`, 3 passed |
| SC-014 | met | the size cut in `test_agent_bad_calls.py`; the records and the credential in `test_agent_trace.py`, 42 passed |
| SC-015 | met | one live run, exit 0, `completed`; see `## SC-015` |
| SC-016 | met | one live run, 8 of 8 with 2 must-not-complete tasks (s07, s08), `not_run` 0; see `## SC-016` |
| SC-017 | met | `test_agent_notes.py`, 4 passed |
| SC-018 | part met, part not yet observed | `make gitleaks` exited 0, and no agent framework is in `pyproject.toml` or `uv.lock` (`test_agent_no_framework.py` and a grep). The CI run for the pull request is **not observed**: the branch has not been pushed and no pull request exists |

SC-016 and `not_run` (analysis finding N3): `metrics.scenarios` counts every row, and a `not_run` row is judged
as not succeeded. This run has 0 `not_run` rows, so 8 of 8 is the figure under either reading.

NFR-007: the whole offline suite took 6.63 s against the 60 s limit.

Review of `git diff origin/main` (the local `main` is 28 commits behind `origin/main` and was not used):

- No file under `src/foundations/` or `.github/workflows/` changed, and no spec 001 test file changed.
  Pre-existing files changed: `.env.example`, `.gitignore`, `Makefile`, `README.md`, `data/ATTRIBUTION.md`,
  `pyproject.toml` (one line: `src/agentloop` added to the packages; no new dependency).
- No `continue-on-error` was added.
- No credential: gitleaks is clean on the full history, `.env` and `.agent/` are ignored and not tracked, and
  `results/agent_scenarios.json` holds counts and prices only.
- No tool runs a shell command, code or a network request: a grep of `src/agentloop/` and the two new
  exercises for `subprocess`, `os.system`, `eval(`, `exec(`, `socket`, `urllib`, `requests` and `httpx` finds
  nothing. The only network client is the Anthropic SDK in `model/claude.py` and `spike_tools.py`.
- No decision was recorded in the plane during implementation, so there is no old wording to search for. Two
  choices the plan left open (an approver that raises is a refusal; only the value `True` approves) are
  tested and recorded in `notes/agent-permissions.md`.

SC-018, CI (added 2026-12-26, after the push the user asked for): met. `gh pr checks` for pull request #3
(`feat/002-agent-loop` into `main`, head ac91776) showed `lint-and-test` pass in 23 s (run 52006514225) and
`gitleaks` pass in 11 s (run 52006514220). With this, SC-001 to SC-018 are all met.
