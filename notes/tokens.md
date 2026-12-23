# Tokens note

> spec 001 · task T024 · written 2026-12-22 by T026

What the token exercise showed. Figures are from `uv run --env-file .env python -m exercises.tokens` on
2026-12-22 with `claude-opus-5-6`; the full numbers are in `results/tokens.json`.

## Result

Five short texts were counted with `client.messages.count_tokens`, which is free of charge.

| Sample | Characters | Tokens | Characters per token | Input cost |
|---|---|---|---|---|
| English prose | 548 | 172 | 3.19 | USD 0.000688 |
| Python code | 485 | 158 | 3.07 | USD 0.000632 |
| Advisory | 1,028 | 384 | 2.68 | USD 0.001536 |
| JSON | 472 | 236 | 2.00 | USD 0.000944 |
| Chinese text | 180 | 205 | 0.88 | USD 0.000820 |
| Total | 2,713 | 1,155 | 2.35 | USD 0.004620 |

- **The cost of a text depends on its kind, not only its length.** The same number of characters costs about
  3.6 times as much in Chinese as in English prose.
- **JSON is denser than code.** It takes a token for every 2 characters, against 3 for the Python sample.
- **The advisory is denser than plain prose.** A 1,028-character advisory is 384 tokens.
- **The cost column is an estimate of sending each text as input** at USD 4 per million tokens. The run itself
  cost nothing: the result file records 0 billed calls and `cost_usd` 0.

## What went wrong

Nothing failed in the run. Two things limit what the table can be used for.

1. **Each count includes the wrapping of the message.** The text is sent as one user message, and the count
   covers that message, not the bare text. The overhead was not measured, so the short samples look slightly
   denser than they are. The 180-character Chinese sample is affected most.
2. **The reasons for the differences are not isolated.** That punctuation, quotes and digits make JSON dense,
   and that version numbers, ids and a URL make the advisory dense, are inferences. The run compares five
   texts of different length and content, one of each kind.

## How it was found

Both limits were noticed when reading the first output, in which the shortest sample had the most extreme
ratio. The subagent that wrote the script flagged the wrapping in its report, and the script's docstring
states it.

## What the fix changed

Nothing in the code. The limits are stated here and in the script's docstring so that the figures are read
as a comparison between kinds of text and not as exact rates. A sharper measurement would count an empty
message once and subtract it, and use samples of equal length; neither was done.

One figure from elsewhere confirms the direction: the live extraction check sent five advisories of about 1,250
to 1,850 characters and used about 1,800 input tokens each, prompt and schema included, where research.md R-12
had assumed 1,200.
