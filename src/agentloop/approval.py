"""Approvers: who answers when the policy says ask (FR-016, D-015).

An ask is answered by a pre-approved set of tool names, then by a prompt on the terminal whose
default answer is no. When neither can answer, the call is denied.

The prompt shows arguments that the model wrote, so they are untrusted text on the approver's
terminal. They are printed as JSON with every control character and everything above ASCII
escaped, cut to 500 characters, so an argument cannot move the cursor, add a line or redraw the
question the approver reads (research.md R-09).
"""

import json
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Any, Protocol, runtime_checkable

MAX_PROMPT_ARGUMENT_CHARS = 500
YES = ("y", "yes")


@dataclass(frozen=True)
class ApprovalRequest:
    """One call the policy asked about: the registered tool name and the validated arguments."""

    tool: str
    arguments: dict[str, Any]


@runtime_checkable
class Approver(Protocol):
    def approve(self, request: ApprovalRequest) -> bool:
        """True only when the call may run."""
        ...


@dataclass(frozen=True)
class DenyAll:
    """Refuses every request. Used when no approver is configured."""

    def approve(self, request: ApprovalRequest) -> bool:
        return False


@dataclass(frozen=True)
class PreApproved:
    """Approves the tools named before the run started, and nothing else."""

    names: frozenset[str]

    def __init__(self, names: Iterable[str] = ()) -> None:
        # A frozen copy: the caller's collection cannot widen the set afterwards.
        object.__setattr__(self, "names", frozenset(names))

    def approve(self, request: ApprovalRequest) -> bool:
        return request.tool in self.names


def shown_arguments(arguments: dict[str, Any]) -> str:
    """The arguments as one line of escaped JSON, cut to size, safe to print on a terminal."""
    text = json.dumps(arguments, ensure_ascii=True, default=str)
    if len(text) <= MAX_PROMPT_ARGUMENT_CHARS:
        return text
    return f"{text[:MAX_PROMPT_ARGUMENT_CHARS]} ... (cut, {len(text)} characters)"


class TerminalApprover:
    """Asks on the terminal. Only `y` or `yes` approves; anything else, and no terminal, denies.

    `read_line`, `write` and `is_interactive` are arguments so that a test needs no terminal.
    """

    def __init__(
        self,
        read_line: Callable[[], str],
        write: Callable[[str], object],
        is_interactive: Callable[[], bool],
    ) -> None:
        self._read_line = read_line
        self._write = write
        self._is_interactive = is_interactive

    def approve(self, request: ApprovalRequest) -> bool:
        if not self._is_interactive():
            return False
        self._write(
            "The agent asks to run a tool that changes something.\n"
            f"  tool: {request.tool}\n"
            f"  arguments: {shown_arguments(request.arguments)}\n"
            "Run it? [y/N] "
        )
        try:
            answer = self._read_line()
        except EOFError:
            return False
        return answer.strip().lower() in YES


@dataclass(frozen=True)
class CliApprover:
    """The approver of the command: the pre-approved set first, then the terminal."""

    pre_approved: PreApproved
    terminal: TerminalApprover

    def approve(self, request: ApprovalRequest) -> bool:
        return self.pre_approved.approve(request) or self.terminal.approve(request)
