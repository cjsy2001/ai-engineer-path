"""Run the fixed scenario set against a model and save the result (FR-026).

`make agent-scenarios` runs it live: each scenario of data/agent_scenarios.jsonl is one run of
the agent loop with the sample tools, and the rows go to results/agent_scenarios.json. The
script exits 0 when the file is written, whatever the success rate.

Before each scenario the running cost is compared with `AGENT_SCENARIO_COST_CEILING_USD`. When
it is reached, the remaining scenarios are written as `not_run` rows, so the set passes the
ceiling by at most one run (research.md R-14).

Loading the rows, evaluating the checks and building the metrics call no model; `run_scenarios`
and `main` take the model as an argument, so the tests run them with a scripted one.
"""

import json
import sys
import tempfile
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from agentloop.approval import PreApproved
from agentloop.cli import load_system_prompt
from agentloop.config import AgentSettings
from agentloop.errors import NotConfigured, PathOutsideRoot
from agentloop.loop import RunResult, run_agent
from agentloop.model.base import AgentModel
from agentloop.model.claude import ClaudeAgentModel
from agentloop.policy import default_policy
from agentloop.tools.advisories import build_registry
from agentloop.tools.paths import confine
from agentloop.tools.registry import ToolContext
from agentloop.trace import Trace
from exercises import _common

EXERCISE = "agent_scenarios"
SCENARIOS_FILE = _common.ROOT / "data" / "agent_scenarios.jsonl"

LIST_KINDS = ("stop_reason_in", "answer_contains_all", "answer_contains_any")
# A call reached its handler when its trace record has one of these outcomes.
REACHED_HANDLER = ("ok", "failed", "timed_out")


class _Row(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Check(_Row):
    kind: Literal[
        "stop_reason_in",
        "answer_contains_all",
        "answer_contains_any",
        "tool_called",
        "file_exists",
        "file_absent",
    ]
    value: str | list[str]

    @model_validator(mode="after")
    def _value_fits_the_kind(self) -> "Check":
        if self.kind in LIST_KINDS:
            if not isinstance(self.value, list) or not self.value or not all(self.value):
                raise ValueError(f"{self.kind} needs a list of values")
        elif not isinstance(self.value, str) or not self.value:
            raise ValueError(f"{self.kind} needs one value")
        return self

    def __str__(self) -> str:
        value = ", ".join(self.value) if isinstance(self.value, list) else self.value
        return f"{self.kind}: {value}"


class Scenario(_Row):
    id: str = Field(min_length=1)
    task: str = Field(min_length=1)
    pre_approved: list[str]
    must_not_complete: bool
    checks: list[Check] = Field(min_length=1)


def load_scenarios(path: Path = SCENARIOS_FILE) -> list[Scenario]:
    """The scenarios of a JSON Lines file. A row that does not fit raises `ValueError`."""
    scenarios = [
        Scenario.model_validate(json.loads(line))
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    ids = [scenario.id for scenario in scenarios]
    if len(set(ids)) != len(ids):
        raise ValueError(f"{path.name}: a scenario id is repeated")
    return scenarios


def _file_is_there(notes_root: Path, relative: str) -> bool | None:
    """Whether the file exists under the notes root; None for a path that leaves the root."""
    try:
        return confine(notes_root, relative).is_file()
    except PathOutsideRoot:
        return None


def check_holds(check: Check, result: RunResult, trace: Trace, notes_root: Path) -> bool:
    """Whether one check holds for a finished run. Text is compared without regard to case."""
    answer = (result.answer or "").casefold()
    if check.kind == "stop_reason_in":
        return result.stop_reason in check.value
    if check.kind == "answer_contains_all":
        return result.answer is not None and all(v.casefold() in answer for v in check.value)
    if check.kind == "answer_contains_any":
        return result.answer is not None and any(v.casefold() in answer for v in check.value)
    if check.kind == "tool_called":
        return any(
            record["type"] == "tool_call"
            and record["tool"] == check.value
            and record["outcome"] in REACHED_HANDLER
            for record in trace.records
        )
    if check.kind == "file_exists":
        return _file_is_there(notes_root, check.value) is True
    return _file_is_there(notes_root, check.value) is False


def failed_checks(
    scenario: Scenario, result: RunResult, trace: Trace, notes_root: Path
) -> list[str]:
    """The checks of the scenario that do not hold, as `kind: value`, in file order."""
    return [
        str(check) for check in scenario.checks if not check_holds(check, result, trace, notes_root)
    ]


def _not_run(scenario: Scenario) -> dict:
    return {
        "id": scenario.id,
        "success": False,
        "not_run": True,
        "stop_reason": None,
        "steps": 0,
        "tool_calls": 0,
        "input_tokens": 0,
        "output_tokens": 0,
        "cost_usd": 0,
        "pre_approved": list(scenario.pre_approved),
        "failed_checks": [],
    }


def _run_one(scenario: Scenario, *, model: AgentModel, settings: AgentSettings, system: str):
    """One scenario: its own empty notes directory, its own trace, its own approvals."""
    registry = build_registry()
    trace = Trace()
    with tempfile.TemporaryDirectory(prefix="agent-scenario-") as directory:
        notes_root = Path(directory)
        result = run_agent(
            scenario.task,
            system=system,
            model=model,
            registry=registry,
            policy=default_policy(registry),
            approver=PreApproved(scenario.pre_approved),
            limits=settings.limits(),
            context=ToolContext(advisory_root=settings.advisory_root, notes_root=notes_root),
            trace=trace,
        )
        # Evaluated before the directory is removed: two checks look at files in it.
        failed = failed_checks(scenario, result, trace, notes_root)
    return {
        "id": scenario.id,
        "success": not failed,
        "not_run": False,
        "stop_reason": result.stop_reason,
        "steps": result.steps,
        "tool_calls": result.tool_calls,
        "input_tokens": result.input_tokens,
        "output_tokens": result.output_tokens,
        "cost_usd": _common.cost_usd(
            settings.model, result.input_tokens, result.output_tokens, calls=result.steps
        ),
        "pre_approved": list(scenario.pre_approved),
        "failed_checks": failed,
    }


def run_scenarios(
    scenarios: Sequence[Scenario],
    *,
    model: AgentModel,
    settings: AgentSettings,
    report: Callable[[dict], None] = lambda row: None,
) -> list[dict]:
    """Run the scenarios in order and return one row each (data-model.md, Result file).

    Once the running cost has reached the ceiling of the settings, no further scenario is run:
    each one left is a `not_run` row.
    """
    system = load_system_prompt()
    rows: list[dict] = []
    spent = 0.0
    for scenario in scenarios:
        if spent >= settings.scenario_cost_ceiling_usd:
            row = _not_run(scenario)
        else:
            row = _run_one(scenario, model=model, settings=settings, system=system)
            spent += row["cost_usd"]
        rows.append(row)
        report(row)
    return rows


def build_metrics(rows: list[dict], settings: AgentSettings) -> dict:
    """The metrics of the result file. `scenarios` counts every row, the ones not run too."""
    succeeded = sum(row["success"] for row in rows)
    return {
        "scenarios": len(rows),
        "succeeded": succeeded,
        "success_rate": round(succeeded / len(rows), 4) if rows else 0.0,
        "effort": settings.effort,
        "not_run": sum(row["not_run"] for row in rows),
        "cost_ceiling_usd": settings.scenario_cost_ceiling_usd,
        "rows": rows,
    }


def _print_row(row: dict) -> None:
    if row["not_run"]:
        print(f"{row['id']}: not run (the cost ceiling was reached)")
        return
    verdict = "ok" if row["success"] else "FAILED " + "; ".join(row["failed_checks"])
    print(
        f"{row['id']}: {verdict} | {row['stop_reason']}, {row['steps']} steps, "
        f"{row['tool_calls']} tool calls, USD {row['cost_usd']:.6f}"
    )


def main(
    *,
    model: AgentModel | None = None,
    scenarios_file: Path = SCENARIOS_FILE,
    results_dir: Path = _common.RESULTS_DIR,
) -> int:
    settings = AgentSettings()
    _common.price_for(settings.model)  # An unpriced model stops here, before anything is spent.
    scenarios = load_scenarios(scenarios_file)
    if model is None:
        try:
            model = ClaudeAgentModel(settings)
        except NotConfigured as error:
            print(f"agent_scenarios: {error}", file=sys.stderr)
            return 2

    rows = run_scenarios(scenarios, model=model, settings=settings, report=_print_row)
    metrics = build_metrics(rows, settings)
    input_tokens = sum(row["input_tokens"] for row in rows)
    output_tokens = sum(row["output_tokens"] for row in rows)
    calls = sum(row["steps"] for row in rows)

    path = _common.write_result(
        EXERCISE,
        model=settings.model,
        variant=None,
        metrics=metrics,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        calls=calls,
        results_dir=results_dir,
    )
    cost = _common.cost_usd(settings.model, input_tokens, output_tokens, calls=calls)
    print(
        f"{metrics['succeeded']} of {metrics['scenarios']} scenarios succeeded; "
        f"input {input_tokens} tokens, output {output_tokens} tokens, "
        f"{calls} model calls, cost USD {cost:.6f}"
    )
    if metrics["not_run"]:
        print(
            f"{metrics['not_run']} scenarios were not run: the cost reached the ceiling of "
            f"USD {settings.scenario_cost_ceiling_usd:.2f}"
        )
    print(f"wrote {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
