"""T004: a live spike of the SDK call shapes that ClaudeClient depends on.

Run by hand, with the key loaded by the command and never read from a file here:

    uv run --env-file .env python -m exercises.spike_sdk

It makes three small calls and prints what it saw. The output is recorded in
specs/001-ai-engineer-path/verification.md under AV-01, AV-02 and AV-09.

- AV-01: `client.messages.parse()` accepts effort `low` together with `output_format`.
- AV-02: `client.beta.messages.parse()` accepts `betas` and `fallbacks="default"` with
  `output_format`.
- AV-09: `max_tokens` caps thinking plus the reply. Read from the usage of the AV-01 call, and
  from one call with a small `max_tokens` on a question that needs thought.

It prints stop reasons, usage and exception types. It never prints the key. Not part of `make live`.
"""

import os
import sys

import anthropic
from pydantic import BaseModel

MODEL = "claude-opus-5-6"
MAX_TOKENS = 16_000
SMALL_MAX_TOKENS = 256
FALLBACK_BETA = "server-side-fallback-2026-07-01"

DOCUMENT = (
    "Advisory: a path traversal flaw in ExampleServer before 2.4.1 lets a remote attacker "
    "read files outside the web root. Fixed in 2.4.1."
)
PROMPT = f"Extract the product name and the fixed version from this advisory.\n\n{DOCUMENT}"
HARD_PROMPT = (
    "Think it through step by step before you answer: how many of the integers from 1 to 5000 "
    "are divisible by none of 2, 3, 5, 7, 11 and 13? Then explain each step of the count."
)


class Spike(BaseModel):
    product: str
    fixed_version: str


def show_reply(label: str, message: object) -> None:
    """Print the facts of one reply: stop reason, block types, usage and the parsed object."""
    blocks = [block.type for block in message.content]
    text_chars = sum(len(block.text) for block in message.content if block.type == "text")
    print(f"{label}: ok")
    print(f"  model: {message.model}")
    print(f"  stop_reason: {message.stop_reason}")
    print(f"  content blocks: {blocks}")
    print(f"  visible text characters: {text_chars}")
    print(f"  usage: {message.usage.model_dump(exclude_none=True)}")
    parsed = getattr(message, "parsed_output", None)
    if parsed is not None:
        print(f"  parsed_output: {parsed!r}")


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


def main() -> int:
    if not os.environ.get("ANTHROPIC_API_KEY", "").strip():
        print("ANTHROPIC_API_KEY is not set. Run with: uv run --env-file .env python -m ...")
        return 2

    client = anthropic.Anthropic(timeout=120.0, max_retries=1)
    print(f"anthropic SDK {anthropic.__version__}, model {MODEL}")

    # AV-01: parse() with effort low and output_format.
    try:
        message = client.messages.parse(
            model=MODEL,
            max_tokens=MAX_TOKENS,
            output_config={"effort": "low"},
            output_format=Spike,
            messages=[{"role": "user", "content": PROMPT}],
        )
        show_reply("AV-01 messages.parse, effort low, output_format", message)
    except Exception as error:  # noqa: BLE001 - the spike reports every failure type
        status = show_error("AV-01 messages.parse, effort low, output_format", error)
        if status in (400, 401, 403):
            # D-008 says the key and 30-day retention are in place: stop for the user.
            print("STOP: the first live call was rejected. Nothing else was tried.")
            return 1

    # AV-02: beta parse() with server-side fallback.
    try:
        message = client.beta.messages.parse(
            model=MODEL,
            max_tokens=MAX_TOKENS,
            betas=[FALLBACK_BETA],
            fallbacks="default",
            output_config={"effort": "low"},
            output_format=Spike,
            messages=[{"role": "user", "content": PROMPT}],
        )
        show_reply("AV-02 beta.messages.parse, betas, fallbacks=default, output_format", message)
    except Exception as error:  # noqa: BLE001
        show_error("AV-02 beta.messages.parse, betas, fallbacks=default, output_format", error)

    # AV-09: a small max_tokens on a question that needs thought.
    try:
        message = client.messages.create(
            model=MODEL,
            max_tokens=SMALL_MAX_TOKENS,
            output_config={"effort": "high"},
            messages=[{"role": "user", "content": HARD_PROMPT}],
        )
        show_reply(f"AV-09 messages.create, effort high, max_tokens={SMALL_MAX_TOKENS}", message)
    except Exception as error:  # noqa: BLE001
        show_error(f"AV-09 messages.create, effort high, max_tokens={SMALL_MAX_TOKENS}", error)

    return 0


if __name__ == "__main__":
    sys.exit(main())
