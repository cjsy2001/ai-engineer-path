"""T024: how the model reads text as tokens, and what a text costs to send.

    uv run --env-file .env python -m exercises.tokens

It counts each file of data/token_samples/ with `count_tokens` for the settings model, in
ascending order of file name. The name without its suffix is the kind of the text. The cost is
an estimate of sending that many tokens once as input, at the table price. A count includes the
few tokens the API adds around a message, so short texts look a little denser than they are.

Token counting is free (research.md R-08): the run makes no billed call. It prints names and
numbers only, never the key. Writes results/tokens.json.

Exit codes: 0 on success, 1 when there is no key or no sample. An API error is not caught.
"""

import sys
from pathlib import Path

import anthropic

from exercises import _common
from foundations.config import Settings

SAMPLES = _common.ROOT / "data" / "token_samples"


def input_cost_usd(model: str, input_tokens: int) -> float:
    """Estimated USD for sending `input_tokens` once as input, at the table price."""
    return _common.cost_usd(model, input_tokens, 0, calls=1)


def main(*, samples: Path = SAMPLES, results_dir: Path = _common.RESULTS_DIR) -> int:
    settings = Settings()
    model = settings.model
    _common.price_for(model)  # An unpriced model stops here, before any request.
    if settings.anthropic_api_key is None:
        print("No ANTHROPIC_API_KEY. Put it in .env and run with `uv run --env-file .env`.")
        return 1
    paths = sorted((path for path in samples.glob("*") if path.is_file()), key=lambda p: p.name)
    if not paths:
        print(f"No sample files in {samples}.")
        return 1

    client = anthropic.Anthropic(
        api_key=settings.anthropic_api_key.get_secret_value(),
        timeout=settings.timeout_seconds,
        max_retries=settings.max_retries,
    )

    texts = {}
    print(f"model {model}")
    print(f"{'file':<18}{'kind':<13}{'chars':>6}{'tokens':>8}{'chars/token':>13}{'USD':>10}")
    for path in paths:
        text = path.read_text(encoding="utf-8")
        tokens = client.messages.count_tokens(
            model=model, messages=[{"role": "user", "content": text}]
        ).input_tokens
        row = {
            "kind": path.stem,
            "characters": len(text),
            "tokens": tokens,
            "characters_per_token": round(len(text) / tokens, 2),
            "input_cost_usd": input_cost_usd(model, tokens),
        }
        texts[path.name] = row
        print(
            f"{path.name:<18}{row['kind']:<13}{row['characters']:>6}{tokens:>8}"
            f"{row['characters_per_token']:>13.2f}{row['input_cost_usd']:>10.6f}"
        )

    characters = sum(row["characters"] for row in texts.values())
    tokens = sum(row["tokens"] for row in texts.values())
    total = {
        "characters": characters,
        "tokens": tokens,
        "characters_per_token": round(characters / tokens, 2),
        "input_cost_usd": input_cost_usd(model, tokens),
    }
    print(
        f"{'total':<31}{characters:>6}{tokens:>8}"
        f"{total['characters_per_token']:>13.2f}{total['input_cost_usd']:>10.6f}"
    )

    path = _common.write_result(
        "tokens",
        model=model,
        variant=None,
        metrics={"texts": texts, "total": total},
        results_dir=results_dir,
    )
    print(f"wrote {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
