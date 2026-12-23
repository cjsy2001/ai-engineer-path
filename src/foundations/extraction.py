"""Extraction of one advisory: wrap the document, call the model, validate, repair at most once.

The document is untrusted, and so is every reply, because a reply can quote the document. Only an
object that passed `validate_reply` leaves this module, and nothing taken from a rejected reply is
sent back to the model.
"""

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from foundations.errors import SchemaValidationFailed, ServiceError
from foundations.llm.base import ModelClient, ModelReply
from foundations.schemas import AdvisoryExtraction

_PROMPT_FILE = Path(__file__).parent / "prompts" / "extract_v2.md"
SYSTEM_PROMPT = _PROMPT_FILE.read_text(encoding="utf-8").strip()

REPAIR_SENTENCE = (
    "Your previous reply was rejected; extract the document again and correct these problems:"
)

# Stop reasons that make a reply unusable, whatever its parsed object looks like.
_FAILED_STOP_REASONS = frozenset({"schema_enforcement_failed", "max_tokens", "invalid_output"})

# The slash of a closing tag, in any case and with any spacing a model might still read as the tag.
_CLOSING_TAG_SLASH = re.compile(r"(<\s*)/(?=\s*document\s*>)", re.IGNORECASE)


@dataclass(frozen=True)
class ExtractionResult:
    """A validated object, with the token totals and the number of model calls behind it."""

    advisory: AdvisoryExtraction
    input_tokens: int
    output_tokens: int
    attempts: int


def wrap_document(text: str) -> str:
    """Put the text between delimiter lines that the text itself cannot close."""
    escaped = _CLOSING_TAG_SLASH.sub(r"\1\\/", text)
    return f"<document>\n{escaped}\n</document>"


def validate_reply(parsed: Any) -> AdvisoryExtraction:
    """Validate a parsed reply. Raises `pydantic.ValidationError` when it does not conform."""
    if isinstance(parsed, AdvisoryExtraction):
        # Pydantic returns an instance unchecked by default, so validate its fields instead.
        parsed = dict(parsed)
    return AdvisoryExtraction.model_validate(parsed)


def extract(document: str, client: ModelClient, repair: bool = True) -> ExtractionResult:
    """Extract one advisory with one model call, or two when the first reply is unusable.

    Raises `SchemaValidationFailed` when no reply is usable. That error, and any typed error from
    the client, carries the token totals and the number of calls made.
    """
    content = wrap_document(document)
    system = SYSTEM_PROMPT
    max_calls = 2 if repair else 1
    input_tokens = output_tokens = 0

    for attempts in range(1, max_calls + 1):
        try:
            reply = client.extract(system, content, AdvisoryExtraction)
        except ServiceError as error:
            # The error may already hold the usage of its own call, as a refusal does.
            error.input_tokens += input_tokens
            error.output_tokens += output_tokens
            error.attempts = attempts
            raise
        input_tokens += reply.usage.input_tokens
        output_tokens += reply.usage.output_tokens

        checked = _check(reply)
        if isinstance(checked, AdvisoryExtraction):
            return ExtractionResult(checked, input_tokens, output_tokens, attempts)
        system = "\n".join([SYSTEM_PROMPT, "", REPAIR_SENTENCE, *checked])

    raise SchemaValidationFailed(
        input_tokens=input_tokens, output_tokens=output_tokens, attempts=max_calls
    )


def _check(reply: ModelReply) -> AdvisoryExtraction | list[str]:
    """The validated object, or one feedback line per problem."""
    if reply.stop_reason in _FAILED_STOP_REASONS:
        return [f"- stop reason: {reply.stop_reason}"]
    try:
        return validate_reply(reply.parsed)
    except ValidationError as error:
        problems = error.errors(include_url=False, include_context=False, include_input=False)
        return [f"- {_field_path(problem['loc'])}: {problem['type']}" for problem in problems]


def _field_path(loc: tuple[int | str, ...]) -> str:
    """The path of a problem, with any key that is not a schema field left unnamed.

    An unknown key is model output, so its name could carry text from the document.
    """
    known = AdvisoryExtraction.model_fields
    parts = [str(p) if isinstance(p, int) or p in known else "(unknown key)" for p in loc]
    return ".".join(parts) or "(whole reply)"
