"""T007: a live spike of the tool-use call shapes that ClaudeAgentModel depends on.

Run by hand, with the key loaded by the command and never read from a file here:

    uv run --env-file .env python -m exercises.spike_tools

It makes four small billed calls in two rounds and prints what it saw. The output is recorded
in specs/002-agent-loop/verification.md under AV-01 to AV-05 and AV-08.

- Round 1: a request with a system prompt, one tool and effort `low` (AV-01, AV-04); then the
  reply's content appended unchanged with a `tool_result` (AV-02).
- Round 2: the same first request; then a `tool_result` with `is_error: true` (AV-03).
- Every call prints its seconds and usage fields (AV-05, AV-08).

It prints stop reasons, block types, usage and exception types. It never prints the key, writes
no file and retries nothing (`max_retries=0`, as the loop will). Not part of `make live`.
"""

import os
import re
import sys
import time

import anthropic

from exercises._common import cost_usd

MODEL = "claude-opus-5-6"
MAX_TOKENS = 16_000
EFFORT = "low"
TOOL_NAME_PATTERN = r"^[a-z][a-z0-9_]{0,63}$"

SYSTEM = (
    "You answer questions about security advisories. Use the tool to look an advisory up and "
    "answer only from what it returns. If the tool fails, say so in one sentence."
)
TOOL = {
    "name": "lookup_advisory_v2",
    "description": "Return the severity and the fixed version of one advisory, given its id.",
    "input_schema": {
        "type": "object",
        "properties": {"advisory_id": {"type": "string", "description": "A GHSA id."}},
        "required": ["advisory_id"],
        "additionalProperties": False,
    },
}
QUESTION = "Which version fixes GHSA-479r-gv45-rqj9, and how severe is it?"
OK_RESULT = "GHSA-479r-gv45-rqj9: severity high; fixed in 2.4.1."
ERROR_RESULT = "Error (failed): the advisory store did not answer."


class Totals:
    """Tokens, seconds and calls summed over the spike."""

    def __init__(self) -> None:
        self.input_tokens = 0
        self.output_tokens = 0
        self.seconds = 0.0
        self.calls = 0


def send(client: anthropic.Anthropic, label: str, messages: list, totals: Totals):
    """Send one request, print the facts of the reply and return it. Raises what the SDK raises."""
    started = time.monotonic()
    message = client.messages.create(
        model=MODEL,
        max_tokens=MAX_TOKENS,
        system=SYSTEM,
        messages=messages,
        tools=[TOOL],
        output_config={"effort": EFFORT},
    )
    seconds = time.monotonic() - started
    usage = message.usage.model_dump(exclude_none=True)
    totals.input_tokens += message.usage.input_tokens
    totals.output_tokens += message.usage.output_tokens
    totals.seconds += seconds
    totals.calls += 1

    print(f"{label}: ok")
    print(f"  model: {message.model}")
    print(f"  stop_reason: {message.stop_reason}")
    print(f"  content blocks: {[block.type for block in message.content]}")
    for block in message.content:
        if block.type == "tool_use":
            print(
                f"  tool_use: id starts {block.id[:6]!r}, name {block.name!r}, "
                f"input type {type(block.input).__name__}, input {block.input!r}"
            )
        elif block.type == "text":
            print(f"  text: {block.text[:200]!r}")
    print(f"  usage: {usage}")
    print(f"  input_tokens + output_tokens: {usage['input_tokens'] + usage['output_tokens']}")
    print(f"  seconds: {seconds:.2f}")
    return message


def show_error(label: str, error: Exception) -> int | None:
    """Print the type of a failure and, for an API error, its status and error type."""
    status = getattr(error, "status_code", None)
    print(f"{label}: failed")
    print(f"  exception: {type(error).__name__}")
    if status is not None:
        print(f"  status: {status}")
    body = getattr(error, "body", None)
    if isinstance(body, dict) and isinstance(body.get("error"), dict):
        print(f"  error type: {body['error'].get('type')}")
        print(f"  error message: {body['error'].get('message')}")
    elif not isinstance(error, anthropic.APIError):
        print(f"  detail: {str(error)[:300]}")
    return status


def tool_round(client: anthropic.Anthropic, name: str, result: str, is_error: bool, totals: Totals):
    """One request that should ask for the tool, then the result sent back. True when both ran."""
    messages = [{"role": "user", "content": QUESTION}]
    first = send(client, f"{name}, call 1 (tools, effort {EFFORT})", messages, totals)
    calls = [block for block in first.content if block.type == "tool_use"]
    if first.stop_reason != "tool_use" or not calls:
        print(f"{name}: the model did not ask for the tool, so no result could be sent back")
        return False

    # The whole content goes back unchanged, thinking blocks included, then one result per call.
    messages.append({"role": "assistant", "content": first.content})
    messages.append(
        {
            "role": "user",
            "content": [
                {
                    "type": "tool_result",
                    "tool_use_id": call.id,
                    "content": result,
                    "is_error": is_error,
                }
                for call in calls
            ],
        }
    )
    send(client, f"{name}, call 2 (content passed back, is_error={is_error})", messages, totals)
    return True


def main() -> int:
    if not os.environ.get("ANTHROPIC_API_KEY", "").strip():
        print("ANTHROPIC_API_KEY is not set. Run with: uv run --env-file .env python -m ...")
        return 2

    client = anthropic.Anthropic(timeout=120.0, max_retries=0)
    print(f"anthropic SDK {anthropic.__version__}, model {MODEL}, effort {EFFORT}")
    print(
        f"tool name {TOOL['name']!r} matches {TOOL_NAME_PATTERN}: "
        f"{re.fullmatch(TOOL_NAME_PATTERN, TOOL['name']) is not None}"
    )

    totals = Totals()
    failed = False
    rounds = [
        ("Round 1 (AV-01, AV-02, AV-04)", OK_RESULT, False),
        ("Round 2 (AV-03)", ERROR_RESULT, True),
    ]
    for name, result, is_error in rounds:
        try:
            if not tool_round(client, name, result, is_error, totals):
                failed = True
        except Exception as error:  # noqa: BLE001 - the spike reports every failure type
            failed = True
            status = show_error(name, error)
            if totals.calls == 0 and status in (400, 401, 403):
                print("STOP: the first live call was rejected. Nothing else was tried.")
                return 1

    cost = cost_usd(MODEL, totals.input_tokens, totals.output_tokens, calls=totals.calls)
    print(
        f"Total: {totals.calls} calls, {totals.input_tokens} input tokens, "
        f"{totals.output_tokens} output tokens, {totals.seconds:.2f} s, USD {cost:.6f}"
    )
    if totals.calls:
        print(
            f"Per call: {(totals.input_tokens + totals.output_tokens) / totals.calls:.0f} tokens, "
            f"{totals.seconds / totals.calls:.2f} s"
        )
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
