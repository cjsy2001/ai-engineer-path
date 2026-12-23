"""T025: what happens to an input above the context window, and one way around it.

    uv run --env-file .env python -m exercises.context_window

It reads the window of the settings model (`max_input_tokens`), generates filler sentences from
a fixed vocabulary and sizes them with `count_tokens` to be just above the window. That input is
sent once, with no retry, and HTTP 400 is expected. Then one chunk of about 2,000 tokens of the same
text is sent, which fits. Writes results/context_window.json. It never prints the key or the
generated text.

COST: whether the rejected request is billed is not known (research.md R-08, AV-03). If it is,
one run can cost over USD 4. Token counting is free.

If `count_tokens` does not answer for an input above the window (AV-10), the over-limit size is
estimated from the largest sample below it, with a margin of 1%.

Environment variables read here, besides those of `Settings`:

- `CONTEXT_WINDOW_DRY_RUN=1`: size the over-limit input, print the figures and stop. Only free
  calls are made and no result file is written.
- `CONTEXT_WINDOW_TARGET_TOKENS`: the size of the over-limit input, in tokens. It must be above
  the window. The default is the window plus 500, a small cushion because a count is an
  estimate and an input that turns out to fit would be billed in full.

Exit codes: 0 when the over-limit request was rejected with HTTP 400 and the chunk got a reply
(or the dry run finished), 1 otherwise. An API error while reading the window or sizing the
input is not caught.
"""

import math
import os
import random
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import anthropic

from exercises import _common
from foundations.config import Settings

DRY_RUN_VARIABLE = "CONTEXT_WINDOW_DRY_RUN"
TARGET_VARIABLE = "CONTEXT_WINDOW_TARGET_TOKENS"

# A request of several megabytes is slow; the 30 s of the service would cut it off.
TIMEOUT_SECONDS = 600.0
OVER_LIMIT_MAX_TOKENS = 64
CHUNK_TARGET_TOKENS = 2_000
# A ceiling on thinking plus the reply.
CHUNK_MAX_TOKENS = 1_024

SAMPLE_WORDS = 20_000
CUSHION_TOKENS = 500
# A counted size from the target up to this much above it is accepted.
TOLERANCE_TOKENS = 1_000
# The sample included. Each call uploads up to several megabytes.
MAX_SIZING_CALLS = 7

SEED = 25
INSTRUCTION = "Reply with the single word OK. Everything after this line is filler text.\n"
# Filler is made of ordinary sentences. Random words in no order were refused by the model as
# cryptanalysis (a classifier false positive), so the chunk that should fit got no reply.
_ADJECTIVES = "quiet bright heavy narrow gentle distant familiar ordinary curious patient".split()
_PEOPLE = "teacher farmer driver doctor painter builder sailor student neighbour visitor".split()
_VERBS = "carried opened closed painted repaired counted borrowed returned found measured".split()
_THINGS = "letter ticket basket ladder bicycle blanket lantern compass notebook kettle".split()
_PLACES = "river mountain garden window kitchen station library harbour market village".split()
_SEASONS = "morning evening winter summer autumn spring".split()
WORDS_PER_SENTENCE = 12


def _sentence(rng: random.Random) -> str:
    return (
        f"The {rng.choice(_ADJECTIVES)} {rng.choice(_PEOPLE)} {rng.choice(_VERBS)} the "
        f"{rng.choice(_THINGS)} near the {rng.choice(_PLACES)} in the {rng.choice(_SEASONS)}."
    )


def generate_text(words: int) -> str:
    """The instruction line and `words` words of filler sentences.

    The same size gives the same text, and a smaller text is the start of a larger one.
    """
    rng = random.Random(SEED)
    sentences = [_sentence(rng) for _ in range(math.ceil(words / WORDS_PER_SENTENCE))]
    return INSTRUCTION + " ".join(" ".join(sentences).split()[:words])


def count_input_tokens(client, model: str, text: str) -> int:
    return client.messages.count_tokens(
        model=model, messages=[{"role": "user", "content": text}]
    ).input_tokens


@dataclass(frozen=True)
class Size:
    """The size of the over-limit input and how it was found."""

    words: int
    tokens: int
    counted: bool  # False: estimated, with the margin.
    answered_above_window: bool | None  # None: no size above the window was tried.
    calls: int
    tokens_per_word: float
    refusal_status: int | None = None
    refusal_type: str | None = None


def error_type_of(error: Exception) -> str | None:
    """`error.type` of the response body; the message is not read."""
    body = getattr(error, "body", None)
    detail = body.get("error") if isinstance(body, dict) else None
    return detail.get("type") if isinstance(detail, dict) else None


def margin_words(sample_words: int, sample_tokens: int, target: int) -> int:
    """Words for `target` tokens plus 1%, at the tokens per word of the sample. Rounded up."""
    return -(-target * 101 * sample_words // (100 * sample_tokens))


def size_above(count: Callable[[int], int], *, limit: int, target: int) -> Size:
    """The smallest input of at least `target` tokens that a few counts find.

    `count` takes a number of words and returns the tokens of that text. A rejected count of a
    large input ends the search, and the size is then estimated.
    """
    words = SAMPLE_WORDS
    tokens = count(words)
    calls = 1
    below = (0, 0)  # The largest (words, tokens) counted under the target.
    above = None  # The smallest (words, tokens) counted at or over it.
    answered = None
    refusal = None
    aim = target + TOLERANCE_TOKENS // 2
    while True:
        print(f"count {calls}: {words} words, {tokens} tokens", flush=True)
        if tokens > limit:
            answered = True
        if tokens < target:
            below = max(below, (words, tokens))
        elif above is None or words < above[0]:
            above = (words, tokens)
        if (above and above[1] <= target + TOLERANCE_TOKENS) or calls == MAX_SIZING_CALLS:
            break

        if above and below[0]:
            # Between the two, at their tokens per word.
            if above[0] - below[0] <= 1:
                break
            step = (aim - below[1]) * (above[0] - below[0]) / (above[1] - below[1])
            words = min(max(below[0] + round(step), below[0] + 1), above[0] - 1)
        else:
            words = max(words + round((aim - tokens) * words / tokens), 1)
        calls += 1
        try:
            tokens = count(words)
        except (anthropic.BadRequestError, anthropic.RequestTooLargeError) as error:
            print(f"count {calls}: {words} words, rejected", flush=True)
            answered = False
            refusal = error
            break

    best_words, best_tokens = below if below[0] else above
    rate = best_tokens / best_words
    if above:
        chosen_words, chosen_tokens = above
    else:
        chosen_words = margin_words(best_words, best_tokens, target)
        chosen_tokens = round(chosen_words * rate)
    return Size(
        words=chosen_words,
        tokens=chosen_tokens,
        counted=above is not None,
        answered_above_window=answered,
        calls=calls,
        tokens_per_word=rate,
        refusal_status=getattr(refusal, "status_code", None),
        refusal_type=error_type_of(refusal),
    )


@dataclass(frozen=True)
class OverLimit:
    """What came back for the over-limit request."""

    sent_at: str
    seconds: float
    status: int | None
    error_type: str | None
    unexpected: str | None  # None for the expected HTTP 400.
    request_id: str | None = None
    # Billed use as the response reports it. An error response reports none.
    input_tokens: int = 0
    output_tokens: int = 0
    calls: int = 0


def send_over_limit(client, model: str, effort: str, text: str) -> OverLimit:
    """Send the input once. `max_retries=0`: a request this large is never sent twice."""
    once = client.with_options(max_retries=0)
    sent_at = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    print(f"sending the over-limit request at {sent_at}", flush=True)
    started = time.monotonic()
    fields = {}
    try:
        message = once.messages.create(
            model=model,
            max_tokens=OVER_LIMIT_MAX_TOKENS,
            output_config={"effort": effort},
            messages=[{"role": "user", "content": text}],
        )
    except anthropic.APIError as error:
        # A connection error or a timeout has no status and no body.
        fields = {
            "status": getattr(error, "status_code", None),
            "error_type": error_type_of(error),
            "unexpected": None
            if isinstance(error, anthropic.BadRequestError)
            else type(error).__name__,
            "request_id": getattr(error, "request_id", None),
        }
    else:
        fields = {
            "status": 200,
            "error_type": None,
            "unexpected": "success",
            "input_tokens": message.usage.input_tokens,
            "output_tokens": message.usage.output_tokens,
            "calls": 1,
        }
    return OverLimit(sent_at=sent_at, seconds=round(time.monotonic() - started, 3), **fields)


def send_chunk(client, model: str, effort: str, text: str):
    return client.messages.create(
        model=model,
        max_tokens=CHUNK_MAX_TOKENS,
        output_config={"effort": effort},
        messages=[{"role": "user", "content": text}],
    )


def read_target(limit: int) -> int | None:
    """The target size, or None when the override is not a number above the window."""
    value = os.environ.get(TARGET_VARIABLE, "").strip()
    if not value:
        return limit + CUSHION_TOKENS
    try:
        target = int(value)
    except ValueError:
        return None
    return target if target > limit else None


def main(*, client=None, results_dir: Path = _common.RESULTS_DIR) -> int:
    settings = Settings()
    model = settings.model
    _common.price_for(model)  # An unpriced model stops here, before any request.
    if client is None:
        if settings.anthropic_api_key is None:
            print("No ANTHROPIC_API_KEY. Put it in .env and run with `uv run --env-file .env`.")
            return 1
        client = anthropic.Anthropic(
            api_key=settings.anthropic_api_key.get_secret_value(),
            timeout=TIMEOUT_SECONDS,
            max_retries=settings.max_retries,
        )

    limit = client.models.retrieve(model).max_input_tokens
    print(f"model {model}")
    print(f"max_input_tokens {limit}")
    if not limit:
        print("The model reports no context window, so no input can be sized.")
        return 1
    target = read_target(limit)
    if target is None:
        print(f"{TARGET_VARIABLE} must be a whole number above {limit}. Nothing was sent.")
        return 1

    def count(words: int) -> int:
        return count_input_tokens(client, model, generate_text(words))

    size = size_above(count, limit=limit, target=target)
    text = generate_text(size.words)
    method = "counted" if size.counted else "estimated"
    print(
        f"over-limit input: {size.tokens} tokens ({method}), {len(text)} characters, "
        f"{size.words} words, {size.calls} count calls"
    )
    answered = {True: "yes", False: "no", None: "not tried"}[size.answered_above_window]
    if size.answered_above_window is False:
        answered += f" (HTTP {size.refusal_status}, {size.refusal_type})"
    print(f"count_tokens answered above the window: {answered}")

    if os.environ.get(DRY_RUN_VARIABLE) == "1":
        print("dry run: nothing was sent and no result file was written")
        return 0

    # Sized before the expensive request, so that less can go wrong after it.
    chunk_text = generate_text(round(CHUNK_TARGET_TOKENS / size.tokens_per_word))
    print(f"chunk: {count_input_tokens(client, model, chunk_text)} tokens counted")

    # AV-03: the error response carries no usage, so whether the rejected request was billed
    # cannot be read from it. `usage` below holds only what responses report as billed.
    over = send_over_limit(client, model, settings.effort, text)
    print(
        f"over-limit request: status {over.status}, error type {over.error_type}, "
        f"{over.seconds} s, request id {over.request_id}"
    )
    if over.unexpected:
        print(f"UNEXPECTED outcome of the over-limit request: {over.unexpected}", flush=True)

    input_tokens, output_tokens, calls = over.input_tokens, over.output_tokens, over.calls
    chunk_input_tokens = chunk_stop_reason = None
    try:
        chunk = send_chunk(client, model, settings.effort, chunk_text)
    except anthropic.APIError as error:
        print(
            f"UNEXPECTED failure of the chunk: {type(error).__name__}, "
            f"status {getattr(error, 'status_code', None)}, error type {error_type_of(error)}"
        )
    else:
        chunk_input_tokens, chunk_stop_reason = chunk.usage.input_tokens, chunk.stop_reason
        input_tokens += chunk.usage.input_tokens
        output_tokens += chunk.usage.output_tokens
        calls += 1
        print(
            f"chunk: stop reason {chunk_stop_reason}, input {chunk.usage.input_tokens} tokens, "
            f"output {chunk.usage.output_tokens} tokens"
        )

    cost = _common.cost_usd(model, input_tokens, output_tokens, calls=calls)
    print(
        f"billed as reported: {calls} calls, {input_tokens} input and {output_tokens} output "
        f"tokens, USD {cost:.6f}"
    )
    if over.calls == 0:
        rejected = math.ceil(_common.cost_usd(model, size.tokens, 0, calls=1) * 100) / 100
        print(f"not in that figure: the rejected request, up to about USD {rejected:.2f} if billed")

    path = _common.write_result(
        "context_window",
        model=model,
        variant=None,
        metrics={
            "max_input_tokens": limit,
            "over_limit_input_tokens": size.tokens,
            "over_limit_input_tokens_method": method,
            "over_limit_status": over.status,
            "over_limit_error_type": over.error_type,
            "over_limit_sent_at": over.sent_at,
            "over_limit_seconds": over.seconds,
            "count_tokens_answered_above_window": size.answered_above_window,
            "chunk_input_tokens": chunk_input_tokens,
            "chunk_stop_reason": chunk_stop_reason,
        },
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        calls=calls,
        results_dir=results_dir,
    )
    print(f"wrote {path}")
    succeeded = chunk_stop_reason is not None and chunk_stop_reason != "refusal"
    return 0 if succeeded and not over.unexpected else 1


if __name__ == "__main__":
    sys.exit(main())
