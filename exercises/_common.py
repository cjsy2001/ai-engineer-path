"""What every exercise shares: the price table, the cost of a run and the result file.

The result file is `results/<exercise>.json`, shaped as in the "Result file" section of
specs/001-ai-engineer-path/data-model.md. Calls no model and no network.
"""

import json
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RESULTS_DIR = ROOT / "results"

TOKENS_PER_PRICE_UNIT = 1_000_000


@dataclass(frozen=True)
class Price:
    """USD per million tokens of one model, with where and when the figures were read."""

    input_per_mtok: float
    output_per_mtok: float
    source: str
    date: str


# Figures from specs/001-ai-engineer-path/research.md R-03. A model is added only with a source.
PRICES: dict[str, Price] = {
    "claude-opus-5-6": Price(
        input_per_mtok=4.0,
        output_per_mtok=20.0,
        source="https://platform.claude.com/docs/en/about-claude/pricing",
        date="2026-12-21",
    ),
}


class UnknownModelError(LookupError):
    """The price table has no entry for the model, so a cost cannot be stated."""


def price_for(model: str | None) -> Price:
    try:
        return PRICES[model]
    except KeyError:
        raise UnknownModelError(f"no price for model {model!r}; add it to PRICES") from None


def cost_usd(model: str | None, input_tokens: int, output_tokens: int, *, calls: int) -> float:
    """USD for the billed calls of a run, rounded to six decimals.

    `calls` counts billed calls only: with none the cost is 0, whatever was counted (token
    counting, embeddings). A model id missing from the table raises, even with no call.
    `model` may be None only when there is no billed call.
    """
    if model is None and calls == 0:
        return 0
    price = price_for(model)
    if calls == 0:
        return 0
    total = input_tokens * price.input_per_mtok + output_tokens * price.output_per_mtok
    return round(total / TOKENS_PER_PRICE_UNIT, 6)


def write_result(
    exercise: str,
    *,
    model: str | None,
    variant: str | None,
    metrics: dict,
    input_tokens: int = 0,
    output_tokens: int = 0,
    calls: int = 0,
    embedding_model: str | None = None,
    results_dir: Path = RESULTS_DIR,
    run_at: datetime | None = None,
) -> Path:
    """Write `<results_dir>/<exercise>.json` and return its path.

    `metrics` is written as given, in its own key order. `embedding_model` adds the field of
    that name, for the run that has no `model`. `run_at` defaults to now and must carry a
    time zone.
    """
    cost = cost_usd(model, input_tokens, output_tokens, calls=calls)
    price = None if model is None else price_for(model)
    moment = datetime.now(UTC) if run_at is None else run_at
    if moment.tzinfo is None:
        raise ValueError("run_at must carry a time zone")

    result = {
        "exercise": exercise,
        "run_at": moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "model": model,
    }
    if embedding_model is not None:
        result["embedding_model"] = embedding_model
    result |= {
        "variant": variant,
        "metrics": metrics,
        "usage": {
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "calls": calls,
            "cost_usd": cost,
            "price_source": price.source if price else None,
            "price_date": price.date if price else None,
        },
    }

    text = json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    results_dir.mkdir(parents=True, exist_ok=True)
    path = results_dir / f"{exercise}.json"
    path.write_text(text, encoding="utf-8", newline="\n")
    return path
