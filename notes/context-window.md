# Context window note

> spec 001 · task T025 · written 2026-12-22 by T026

What happened when an input larger than the context window was sent, and what the way around it showed.
Figures are from two runs of `uv run --env-file .env python -m exercises.context_window` on 2026-12-22 with
`claude-opus-5-6`; the second run's numbers are in `results/context_window.json`.

## Result

- **The window is 1,000,000 input tokens.** The exercise reads it from the Models API and does not hard-code
  it.
- **An input above the window is rejected with HTTP 400, `invalid_request_error`.** It was sent twice, once
  per run and with no retry: 1,000,954 tokens at 20:09:10Z and 1,000,581 tokens at 20:22:14Z. Each rejection
  took under 3 seconds for an upload of about 3.3 MB.
- **`count_tokens` answers for an input above the window** (AV-10). The over-limit input is therefore sized by
  counting it, in two or three free calls, and the fallback with a margin of 1% was not needed.
- **The way around it works: send a chunk that fits.** One chunk of 2,016 tokens of the same text got a normal
  reply (`end_turn`) for USD 0.008144.
- **Whether a rejected request is billed is still not known** (AV-03). The response has an error body and no
  usage. If it is billed, each rejected request costs about USD 4. The two send times and request ids are in
  `specs/001-ai-engineer-path/verification.md` so the Console usage page can be checked.

## What went wrong

1. **The first run failed on the step that was meant to succeed.** The over-limit request was rejected as
   expected, but the 2,000-token chunk came back with stop reason `refusal` and no text. The script exited 1.
2. **Fixing it needed a second over-limit request,** which the plan had not budgeted. The plan allows one in
   this task and one in the full run (T037).
3. **The result file undercounts the session.** It holds only the successful chunk. The refused first chunk
   and seven small probe calls, about 21,000 input tokens or USD 0.09, are not in it.

## How it was found

- The script prints the stop reason of the chunk and exits non-zero for anything but a normal reply, so the
  refusal was visible at once.
- The reason came from `stop_details` on the refused reply: category `cryptanalysis`. Three probe calls
  narrowed it down. The filler was random words in no order, and the model's classifier read a long run of
  them as text to be deciphered. It refused the filler with the instruction first and with the instruction
  last, and answered when a system prompt explained what the words were.
- Four more probe calls sent filler built as ordinary sentences from the same vocabulary. All four got a
  normal reply.
- This is a false positive on harmless text. The explanation in `stop_details` says the classifiers sometimes
  over-flag allowed work.

## What the fix changed

- **`generate_text()` now builds ordinary sentences** ("The quiet teacher opened the letter near the harbour
  in the morning.") in place of random words. It is still deterministic, and a smaller text is still the start
  of a larger one, so the existing tests pass unchanged. The words-per-token ratio changed, so the second
  run's over-limit input has more words and fewer characters than the first.
- **The second run passed:** HTTP 400 for the over-limit input, `end_turn` for the chunk, exit 0. The user
  agreed to the second over-limit request before it was sent.
- **Nothing was changed to get around the classifier.** The filler was made to look like what it is,
  meaningless prose, and a refusal of the chunk still makes the script exit 1.
- **Carried forward to T037:** the full run sends the over-limit request a third time. The Console usage page
  should be checked first, because three billed requests would cost about USD 12.
