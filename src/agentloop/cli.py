"""The command: run one task with the sample tools and print what happened (FR-025).

`python -m agentloop [--approve TOOL]... [--max-steps N] [--no-trace] "TASK"`

Exit code 0 when the run completed, 1 for any other stop reason, and 2 for a usage error, a
missing credential or a trace directory that cannot be written. A code 2 is always one line on
stderr, written before any model call.
"""

import argparse
import sys
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path

from pydantic import ValidationError

from agentloop.approval import CliApprover, PreApproved, TerminalApprover
from agentloop.config import AgentSettings
from agentloop.errors import NotConfigured
from agentloop.loop import RunResult, run_agent
from agentloop.model.base import AgentModel
from agentloop.model.claude import ClaudeAgentModel
from agentloop.policy import default_policy
from agentloop.tools.advisories import build_registry
from agentloop.tools.registry import ToolContext
from agentloop.trace import Trace

_PROMPT_FILE = Path(__file__).parent / "prompts" / "triage_system.md"

EXIT_COMPLETED = 0
EXIT_NOT_COMPLETED = 1
EXIT_USAGE = 2
EXIT_INTERRUPTED = 130


class _Usage(Exception):
    """A problem found before the run starts. Its text is the one line the command prints."""


class _Parser(argparse.ArgumentParser):
    def error(self, message: str):
        # argparse would print the usage block and exit; the command prints one line itself.
        raise _Usage(message)


def load_system_prompt() -> str:
    """The system prompt. Read once, before the run; nothing changes it during a run."""
    return _PROMPT_FILE.read_text(encoding="utf-8").strip()


def _positive(text: str) -> int:
    try:
        value = int(text)
    except ValueError:
        value = 0
    if value <= 0:
        raise argparse.ArgumentTypeError("must be a whole number greater than 0")
    return value


def _parser() -> _Parser:
    parser = _Parser(
        prog="agentloop",
        description="Run one task with the sample advisory tools and print the answer.",
        # `--app` must not stand for `--approve`.
        allow_abbrev=False,
    )
    parser.add_argument("task", help="the task for the agent, as one argument")
    parser.add_argument(
        "--approve",
        action="append",
        default=[],
        metavar="TOOL",
        help="approve this side-effecting tool for the run without asking; repeatable",
    )
    parser.add_argument(
        "--max-steps", type=_positive, metavar="N", help="override AGENT_MAX_STEPS for this run"
    )
    parser.add_argument(
        "--no-trace", action="store_true", help="keep the trace in memory and write no file"
    )
    return parser


def _settings() -> AgentSettings:
    try:
        return AgentSettings()
    except ValidationError as error:
        # Field and error type only: a message can echo the value, and a value can be the key.
        problems = "; ".join(
            f"{'.'.join(str(part) for part in entry['loc'])}: {entry['type']}"
            for entry in error.errors(include_url=False, include_context=False, include_input=False)
        )
        raise _Usage(f"invalid settings: {problems}") from None


def _printable(text: str) -> str:
    """The answer is the model's text: print its lines and tabs, and nothing else unprintable,
    so it cannot move the cursor or redraw the terminal."""
    return "".join(char if char.isprintable() or char in "\n\t" else "?" for char in text)


def _report(result: RunResult, trace: Trace) -> None:
    print(_printable(result.answer) if result.answer else "no answer")
    print()
    detail = f" ({_printable(result.detail)})" if result.detail else ""
    print(f"stop reason: {result.stop_reason}{detail}")
    print(f"steps: {result.steps}")
    print(f"tool calls: {result.tool_calls}")
    print(f"input tokens: {result.input_tokens}")
    print(f"output tokens: {result.output_tokens}")
    print(f"trace: {trace.path if trace.path is not None else 'not written (--no-trace)'}")


def _run(argv: Sequence[str] | None, model: AgentModel | None) -> int:
    arguments = _parser().parse_args(argv)
    task = arguments.task.strip()
    if not task:
        raise _Usage("the task is empty")

    settings = _settings()
    registry = build_registry()
    unknown = [name for name in arguments.approve if registry.get(name) is None]
    if unknown:
        tools = ", ".join(registry.names())
        raise _Usage(f"--approve {unknown[0]!r}: there is no such tool; the tools are: {tools}")

    limits = settings.limits()
    if arguments.max_steps is not None:
        limits = replace(limits, max_steps=arguments.max_steps)

    system = load_system_prompt()
    if model is None:
        try:
            model = ClaudeAgentModel(settings)
        except NotConfigured as error:
            raise _Usage(str(error)) from None

    # Asked on stderr, so the answer on stdout stays clean. With no terminal on stdin the
    # terminal approver denies without asking.
    approver = CliApprover(
        PreApproved(arguments.approve),
        TerminalApprover(
            read_line=lambda: sys.stdin.readline(),
            write=lambda text: (sys.stderr.write(text), sys.stderr.flush()),
            is_interactive=lambda: sys.stdin.isatty(),
        ),
    )

    # Last before the run: a usage error above leaves no empty trace file behind.
    if arguments.no_trace:
        trace = Trace()
    else:
        try:
            trace = Trace.in_dir(settings.trace_dir)
        except OSError as error:
            reason = type(error).__name__
            message = f"the trace directory {settings.trace_dir} cannot be written ({reason})"
            raise _Usage(message) from None

    result = run_agent(
        task,
        system=system,
        model=model,
        registry=registry,
        policy=default_policy(registry),
        approver=approver,
        limits=limits,
        context=ToolContext(advisory_root=settings.advisory_root, notes_root=settings.notes_root),
        trace=trace,
    )
    _report(result, trace)
    return EXIT_COMPLETED if result.stop_reason == "completed" else EXIT_NOT_COMPLETED


def main(argv: Sequence[str] | None = None, *, model: AgentModel | None = None) -> int:
    """Run the command and return its exit code. `model` is injected by the tests."""
    try:
        return _run(argv, model)
    except _Usage as problem:
        print(f"agentloop: {problem}", file=sys.stderr)
        return EXIT_USAGE
    except KeyboardInterrupt:
        print("agentloop: interrupted", file=sys.stderr)
        return EXIT_INTERRUPTED
