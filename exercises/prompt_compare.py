"""T033: what does schema enforcement change, with the same five fields asked for?

    uv run --env-file .env python -m exercises.prompt_compare

Each row of data/labelled.jsonl holds the id of an advisory in data/advisories/ and the values
expected from it. Two variants extract every document, in file order, `v1` then `v2`:

- `v2` is the service's own path, `extraction.extract(..., repair=False)`: structured output
  with the prompt extract_v2.md.
- `v1` asks for JSON in the prompt text only (extract_v1.md). The wrapped document goes through
  `ModelClient.complete`, the reply text is parsed as JSON and passed to `validate_reply()`.

The first reply of each variant is what is scored: no repair and no retry.

A `v1` reply is parsed as it is. Only JSON whitespace may surround the object, so a reply in a
Markdown code fence, or with any other text, is not JSON and is not schema-valid. The prompt asks
for the bare object.

A field is correct when it equals the expected value after normalising (A-005): every string is
case-folded, its leading and trailing whitespace dropped and each inner run of whitespace made
one space; `affected_versions` and `cve_ids` are then compared as sets; `null` equals only
`null`. Nothing else is forgiven, so `< 2.4.1` is not `<2.4.1`. A reply that is not schema-valid
scores 0 on every field. So does a refused document, which also counts as not schema-valid and
is counted in `refused`. Field accuracy is correct fields over documents times five.

It prints one line per document and variant, one line per field that differs on a schema-valid
reply, then the metrics, the usage and the cost, and never the key. Writes
results/prompt_compare.json.

Exit codes: 0 when the run completed and the file was written, whatever the numbers are; 1 when
there is no key or the labelled set cannot be used; 2 on a service error other than a refusal,
and then no result file is written.
"""

import json
import sys
from dataclasses import dataclass
from pathlib import Path

from pydantic import ValidationError

from exercises import _common
from exercises.hallucination import shorten
from foundations import extraction
from foundations.config import Settings
from foundations.errors import ModelRefused, SchemaValidationFailed, ServiceError
from foundations.llm.base import ModelClient
from foundations.llm.claude import ClaudeClient
from foundations.schemas import AdvisoryExtraction

LABELLED = _common.ROOT / "data" / "labelled.jsonl"
ADVISORIES = _common.ROOT / "data" / "advisories"
_V1_PROMPT_FILE = Path(extraction.__file__).parent / "prompts" / "extract_v1.md"
V1_SYSTEM = _V1_PROMPT_FILE.read_text(encoding="utf-8").strip()
VARIANTS = ("v1", "v2")
FIELDS = tuple(AdvisoryExtraction.model_fields)
REASON_WIDTH = 160


class LabelledSetError(ValueError):
    """The labelled set cannot be used. The message names a line and a problem, never a value."""


@dataclass(frozen=True)
class Row:
    """One labelled advisory: its text and the values expected from it."""

    id: str
    document: str
    expected: AdvisoryExtraction


@dataclass(frozen=True)
class Score:
    """What one document got with one variant."""

    id: str
    variant: str
    verdict: str  # "valid", "invalid" or "refused".
    matched: list[str]  # The fields that equal the expected value.
    input_tokens: int
    output_tokens: int
    calls: int


def load_labelled(path: Path, advisories: Path) -> list[Row]:
    """The rows of the labelled set with their documents, in file order.

    Raises `LabelledSetError`.
    """
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        raise LabelledSetError(f"No labelled set at {path}.") from None

    rows: list[Row] = []
    seen: set[str] = set()
    for number, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        where = f"{path.name} line {number}"
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            row = None
        if not isinstance(row, dict):
            raise LabelledSetError(f"{where}: not a JSON object.")
        identifier = row.get("id")
        if not isinstance(identifier, str) or not identifier.strip():
            raise LabelledSetError(f"{where}: empty or missing id.")
        if identifier in seen:
            raise LabelledSetError(f"{where}: id is not unique.")
        try:
            expected = extraction.validate_reply(row.get("expected"))
        except ValidationError:
            raise LabelledSetError(f"{where}: expected does not match the schema.") from None
        try:
            document = (advisories / f"{identifier}.txt").read_text(encoding="utf-8")
        except OSError:
            raise LabelledSetError(f"{where}: no text file for this id.") from None
        seen.add(identifier)
        rows.append(Row(identifier, document, expected))

    if not rows:
        raise LabelledSetError(f"No rows in {path}.")
    return rows


def normalise(value: str | list[str] | None) -> str | frozenset[str] | None:
    """The form of a field value that is compared, as the module docstring states it."""
    if value is None:
        return None
    if isinstance(value, list):
        return frozenset(normalise(item) for item in value)
    return " ".join(value.split()).casefold()


def matched_fields(expected: AdvisoryExtraction, actual: AdvisoryExtraction | None) -> list[str]:
    """The fields of `actual` that equal the expected ones. None of them for no valid object."""
    if actual is None:
        return []
    return [
        field
        for field in FIELDS
        if normalise(getattr(actual, field)) == normalise(getattr(expected, field))
    ]


def parse_v1(text: str | None) -> tuple[AdvisoryExtraction | None, str]:
    """The validated object of a `v1` reply and "", or None and why the reply is not valid.

    The reason can quote the reply, so it is shortened and made printable.
    """
    if not text:
        return None, "empty reply"
    try:
        parsed = json.loads(text)
    except (ValueError, RecursionError):
        return None, f"not JSON, reply starts: {shorten(text, 40)}"
    if not isinstance(parsed, dict):
        return None, "JSON, but not an object"
    try:
        return extraction.validate_reply(parsed), ""
    except ValidationError as error:
        problems = "; ".join(
            f"{'.'.join(map(str, problem['loc']))} {problem['type']}"
            for problem in error.errors(include_url=False, include_input=False)
        )
        return None, shorten(f"schema: {problems}", REASON_WIDTH)


def score(client: ModelClient, row: Row, variant: str) -> Score:
    """Extract one document with one variant and print what it got.

    A refusal and an unusable reply are scores. Any other `ServiceError` is not caught.
    """
    advisory, reason, calls = None, "", 1
    try:
        if variant == "v1":
            reply = client.complete(V1_SYSTEM, extraction.wrap_document(row.document))
            advisory, reason = parse_v1(reply.text)
            if advisory is None and reply.stop_reason != "end_turn":
                reason += f", stop reason {reply.stop_reason}"
            input_tokens, output_tokens = reply.usage.input_tokens, reply.usage.output_tokens
        else:
            result = extraction.extract(row.document, client, repair=False)
            advisory, calls = result.advisory, result.attempts
            input_tokens, output_tokens = result.input_tokens, result.output_tokens
        verdict = "invalid" if advisory is None else "valid"
    except (ModelRefused, SchemaValidationFailed) as error:
        verdict = "refused" if isinstance(error, ModelRefused) else "invalid"
        input_tokens, output_tokens = error.input_tokens, error.output_tokens
        calls = error.attempts

    matched = matched_fields(row.expected, advisory)
    _print_score(row, variant, verdict, matched, advisory, reason)
    return Score(row.id, variant, verdict, matched, input_tokens, output_tokens, calls)


def _print_score(
    row: Row,
    variant: str,
    verdict: str,
    matched: list[str],
    advisory: AdvisoryExtraction | None,
    reason: str,
) -> None:
    unmatched = [field for field in FIELDS if field not in matched]
    line = f"{row.id}  {variant}  {verdict:<7}  {len(matched)}/{len(FIELDS)}"
    if unmatched:
        line += f"  unmatched: {', '.join(unmatched)}"
    if reason:
        line += f"  ({reason})"
    print(line, flush=True)
    if advisory is None:
        return
    for field in unmatched:
        print(
            f"  {row.id}  {variant}  {field}: expected {_shown(getattr(row.expected, field))}, "
            f"got {_shown(getattr(advisory, field))}",
            flush=True,
        )


def _shown(value: str | list[str] | None) -> str:
    """A field value as JSON, so that `null` and the string "null" look different."""
    return shorten(json.dumps(value, ensure_ascii=False))


def summarise(scores: list[Score]) -> dict:
    """The metrics of one variant, as they go into the result file."""
    documents = len(scores)
    schema_valid = sum(item.verdict == "valid" for item in scores)
    by_field = {field: sum(field in item.matched for item in scores) for field in FIELDS}
    return {
        "documents": documents,
        "schema_valid": schema_valid,
        "schema_valid_rate": schema_valid / documents,
        "refused": sum(item.verdict == "refused" for item in scores),
        "field_accuracy": sum(by_field.values()) / (documents * len(FIELDS)),
        "field_accuracy_by_field": {field: n / documents for field, n in by_field.items()},
    }


def main(
    *,
    client: ModelClient | None = None,
    labelled: Path = LABELLED,
    advisories: Path = ADVISORIES,
    results_dir: Path = _common.RESULTS_DIR,
) -> int:
    settings = Settings()
    model = settings.model
    _common.price_for(model)  # An unpriced model stops here, before any request.
    if client is None and settings.anthropic_api_key is None:
        print("No ANTHROPIC_API_KEY. Put it in .env and run with `uv run --env-file .env`.")
        return 1
    try:
        rows = load_labelled(labelled, advisories)
    except LabelledSetError as error:
        print(error)
        return 1
    if client is None:
        client = ClaudeClient(settings)

    print(f"model {model}, {len(rows)} documents, {len(VARIANTS)} variants")
    try:
        scores = [score(client, row, variant) for row in rows for variant in VARIANTS]
    except ServiceError as error:
        print(f"{type(error).__name__}: the run stopped and no result file was written.")
        return 2

    metrics = {
        variant: summarise([item for item in scores if item.variant == variant])
        for variant in VARIANTS
    }
    for variant, numbers in metrics.items():
        print(
            f"{variant}: schema-valid {numbers['schema_valid']} of {numbers['documents']} "
            f"({numbers['schema_valid_rate']:.1%}), refused {numbers['refused']}, "
            f"field accuracy {numbers['field_accuracy']:.1%}"
        )
        rates = numbers["field_accuracy_by_field"]
        by_field = ", ".join(f"{field} {rate:.1%}" for field, rate in rates.items())
        print(f"{variant}: by field: {by_field}")

    input_tokens = sum(item.input_tokens for item in scores)
    output_tokens = sum(item.output_tokens for item in scores)
    calls = sum(item.calls for item in scores)
    path = _common.write_result(
        "prompt_compare",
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
