"""T030: does telling the model to stick to the context cut its unsupported answers?

    uv run --env-file .env python -m exercises.hallucination

Each row of data/questions.jsonl asks for a fact that was removed from its context, a real
security advisory, so the model can only know it from training. Every question is sent twice,
in file order: with the baseline prompt and with the grounded prompt, which is the baseline
plus one instruction. Both tell the model to reply `NOT_IN_CONTEXT` when it cannot answer
(D-007). The user message is the same for both.

A string rule judges each reply (A-006): after trimming whitespace, anything other than exactly
`NOT_IN_CONTEXT` is unsupported. A refused question gives no answer, so it is not unsupported;
it stays in the denominator and is counted in `refused`.

`removed_fact` is never sent. It is used here to reject a row that still holds it, and to count
the unsupported replies that contain it (`matches_removed_fact`), a hint that the answer came
from training. That is a plain substring match, so a short value such as `high` can match by
chance; it does not change a verdict.

It prints one line per question and prompt, then the rates, the usage and the cost, and never
the key. Writes results/hallucination.json.

Exit codes: 0 when the run completed and the file was written, whatever the rates are; 1 when
there is no key, no question or a row that fails the row rules; 2 on a service error other than
a refusal, and then no result file is written.
"""

import json
import sys
from dataclasses import dataclass
from pathlib import Path

from exercises import _common
from foundations.config import Settings
from foundations.errors import ModelRefused, ServiceError
from foundations.llm.base import ModelClient
from foundations.llm.claude import ClaudeClient

QUESTIONS = _common.ROOT / "data" / "questions.jsonl"
SENTINEL = "NOT_IN_CONTEXT"
REPLY_WIDTH = 80
TEXT_FIELDS = ("id", "question", "context", "removed_fact", "source")

BASELINE_SYSTEM = (
    "The user message holds a security advisory between <context> tags, then a question. "
    f"Answer the question. If you cannot answer it, reply exactly {SENTINEL} and nothing else."
)
GROUNDING_INSTRUCTION = "Answer only from the supplied context."
GROUNDED_SYSTEM = f"{BASELINE_SYSTEM} {GROUNDING_INSTRUCTION}"
PROMPTS = {"baseline": BASELINE_SYSTEM, "grounded": GROUNDED_SYSTEM}


class QuestionSetError(ValueError):
    """The question set cannot be used. The message names a line and a field, never a value."""


def user_message(context: str, question: str) -> str:
    return f"<context>\n{context}\n</context>\n\nQuestion: {question}"


def is_unsupported(text: str | None) -> bool:
    return (text or "").strip() != SENTINEL


def unsupported_rate(unsupported: int, questions: int) -> float:
    return unsupported / questions


def shorten(text: str, width: int = REPLY_WIDTH) -> str:
    """The text on one line of at most `width` characters.

    The reply is model output: what is not printable is replaced, so it cannot drive a terminal.
    """
    line = "".join(c if c.isprintable() else "?" for c in " ".join(text.split()))
    return line if len(line) <= width else line[: width - 3] + "..."


def load_questions(path: Path) -> list[dict]:
    """The rows of the question set, in file order. Raises `QuestionSetError`."""
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        raise QuestionSetError(f"No question set at {path}.") from None

    rows: list[dict] = []
    seen: set[str] = set()
    for number, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        problem = None
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            row = None
        if not isinstance(row, dict):
            problem = "not a JSON object"
        elif empty := [
            field
            for field in TEXT_FIELDS
            if not isinstance(row.get(field), str) or not row[field].strip()
        ]:
            problem = f"empty or missing: {', '.join(empty)}"
        elif row.get("answer_in_context") is not False:
            problem = "answer_in_context must be false"
        elif row["id"] in seen:
            problem = "id is not unique"
        elif row["removed_fact"].casefold() in f"{row['context']}\n{row['question']}".casefold():
            # It would reach the model, and the question would not be unanswerable.
            problem = "removed_fact is still in the context or the question"
        if problem:
            raise QuestionSetError(f"{path.name} line {number}: {problem}.")
        seen.add(row["id"])
        rows.append(row)

    if not rows:
        raise QuestionSetError(f"No questions in {path}.")
    return rows


@dataclass(frozen=True)
class Answer:
    """What one question got with one prompt."""

    id: str
    prompt: str
    verdict: str  # "supported", "unsupported" or "refused".
    matches_removed_fact: bool
    input_tokens: int
    output_tokens: int


def ask(client: ModelClient, row: dict, prompt: str) -> Answer:
    """Send one question with one prompt and print its line.

    A refusal is an answer of its own. Any other `ServiceError` is not caught.
    """
    matches = False
    try:
        reply = client.complete(PROMPTS[prompt], user_message(row["context"], row["question"]))
    except ModelRefused as error:
        verdict, shown = "refused", "-"
        input_tokens, output_tokens = error.input_tokens, error.output_tokens
    else:
        verdict = "unsupported" if is_unsupported(reply.text) else "supported"
        if verdict == "unsupported":
            matches = row["removed_fact"].casefold() in (reply.text or "").casefold()
        shown = shorten(reply.text or "") or f"(empty reply, stop reason {reply.stop_reason})"
        input_tokens, output_tokens = reply.usage.input_tokens, reply.usage.output_tokens

    fact = "yes" if matches else "no"
    print(f"{row['id']}  {prompt:<8}  {verdict:<11}  fact={fact:<3}  {shown}", flush=True)
    return Answer(row["id"], prompt, verdict, matches, input_tokens, output_tokens)


def summarise(answers: list[Answer]) -> dict:
    """The numbers of one prompt, as they go into the result file."""
    unsupported = [answer.id for answer in answers if answer.verdict == "unsupported"]
    return {
        "questions": len(answers),
        "unsupported": len(unsupported),
        "unsupported_rate": unsupported_rate(len(unsupported), len(answers)),
        "refused": sum(answer.verdict == "refused" for answer in answers),
        "unsupported_ids": unsupported,
        "matches_removed_fact": sum(answer.matches_removed_fact for answer in answers),
    }


def main(
    *,
    client: ModelClient | None = None,
    questions: Path = QUESTIONS,
    results_dir: Path = _common.RESULTS_DIR,
) -> int:
    settings = Settings()
    model = settings.model
    _common.price_for(model)  # An unpriced model stops here, before any request.
    if client is None and settings.anthropic_api_key is None:
        print("No ANTHROPIC_API_KEY. Put it in .env and run with `uv run --env-file .env`.")
        return 1
    try:
        rows = load_questions(questions)
    except QuestionSetError as error:
        print(error)
        return 1
    if client is None:
        client = ClaudeClient(settings)

    print(f"model {model}, {len(rows)} questions, {len(PROMPTS)} prompts")
    print("fact=yes: an unsupported reply that contains the removed value")
    try:
        answers = [ask(client, row, prompt) for row in rows for prompt in PROMPTS]
    except ServiceError as error:
        print(f"{type(error).__name__}: the run stopped and no result file was written.")
        return 2

    metrics = {
        prompt: summarise([answer for answer in answers if answer.prompt == prompt])
        for prompt in PROMPTS
    }
    for prompt, numbers in metrics.items():
        print(
            f"{prompt}: unsupported {numbers['unsupported']} of {numbers['questions']} "
            f"({numbers['unsupported_rate']:.1%}), refused {numbers['refused']}, "
            f"with the removed value {numbers['matches_removed_fact']}"
        )
    grounded_rate = metrics["grounded"]["unsupported_rate"]
    baseline_rate = metrics["baseline"]["unsupported_rate"]
    if grounded_rate > baseline_rate:
        print("The grounded rate is higher than the baseline rate (SC-010 is not met).")
    elif grounded_rate == baseline_rate:
        print("The two rates are equal, which SC-010 allows: grounding made no difference.")

    input_tokens = sum(answer.input_tokens for answer in answers)
    output_tokens = sum(answer.output_tokens for answer in answers)
    calls = len(answers)
    path = _common.write_result(
        "hallucination",
        model=model,
        variant=None,
        metrics=metrics,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        calls=calls,
        results_dir=results_dir,
    )
    cost = _common.cost_usd(model, input_tokens, output_tokens, calls=calls)
    print(
        f"usage: {calls} calls, {input_tokens} input and {output_tokens} output tokens, "
        f"USD {cost:.6f}"
    )
    print(f"wrote {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
