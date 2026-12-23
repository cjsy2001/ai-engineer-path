# Prompt comparison note

> spec 001 · tasks T032 and T033 · written 2026-12-22 by T034

What the prompt comparison showed. Figures are from
`uv run --env-file .env python -m exercises.prompt_compare` on 2026-12-22 with `claude-opus-5-6` at effort
`low`; the full numbers are in `results/prompt_compare.json`.

## Result

**The two variants scored the same: every reply was schema-valid, and field accuracy was 97.5% for both.**
On this set, schema enforcement made no measurable difference.

| Variant | How the format is asked for | Schema-valid | Refused | Field accuracy |
|---|---|---|---|---|
| `v1` | JSON described in the prompt text, reply parsed as it is | 24 of 24 | 0 | 97.5% (117 of 120) |
| `v2` | Structured output with the schema enforced (the service's path) | 24 of 24 | 0 | 97.5% (117 of 120) |

| Field | `v1` | `v2` |
|---|---|---|
| `product` | 95.8% | 95.8% |
| `affected_versions` | 91.7% | 91.7% |
| `severity` | 100% | 100% |
| `cve_ids` | 100% | 100% |
| `fix_version` | 100% | 100% |

- **The set:** 24 advisories in `data/labelled.jsonl`, labelled from the OSV records and checked against the
  text. Both prompts define the five fields in the same words, so only the way of asking for the format
  differs.
- **Scoring:** the first reply of each variant, with no repair. A field is correct on exact match after
  normalising case and whitespace; list fields are compared as sets.
- **Cost:** 48 calls, 65,766 input and 3,754 output tokens, USD 0.338144.

## What went wrong

1. **All six mismatches are about what the right answer is, not about format.** Each was flagged as an
   ambiguity when the labels were written.

   | Advisory | Field | Variant | Expected | Model gave |
   |---|---|---|---|---|
   | GHSA-g38r-8gmr-ghrf | `affected_versions` | both | `all versions` | `>=0` |
   | GHSA-x24x-6cph-g679 | `affected_versions` | both | the header range only | the header range plus the 3.8.x ranges named in the prose |
   | GHSA-pjj3-3jg9-6632 | `product` | `v1` | `org.apache.struts:struts2-core` | `Apache Struts` |
   | GHSA-gx55-p8g7-p3fh | `product` | `v2` | `org.jenkins-ci.plugins:active-directory` | `Jenkins Active Directory Plugin` |

   - **`>=0` follows the prompt better than the label does.** The prompt asks for operator form, and "all
     versions" has none. The label copies the text.
   - **The orjson answer reads the advisory more fully than the label.** The prose does name those ranges.
   - **The product misses come from two names in one document.** The label uses the `Package:` line; the
     prompt says only "as the document writes it", and the title uses another name. About 12 advisories have
     two names, and each variant picked the title name once.
2. **The comparison cannot rank the variants.** The one field where they differ is one document each way.
   That is within what a second run could change; the run was made once.
3. **`v1` was not put under stress.** The model returned a bare, valid object 24 times. No reply came in a
   code fence, with extra text, or with a wrong type, so the cases enforcement exists for did not occur.

## How it was found

- The script prints one line per document and variant, and for every field that differs on a valid reply,
  the expected value beside the value the model gave. The table above is read from those lines.
- The labels were checked before the run: each one was printed beside the header lines of its advisory, and
  the CVE ids of each label were compared with the ids found anywhere in the text.

## What the fix changed

- **Nothing was changed after the run.** The labels and both prompts are as they were, so the numbers are
  not tuned. Counting the two shared `affected_versions` answers as correct would give 119 of 120 for each
  variant; that figure is a reading, not a result.
- **What the result supports:** with this model, at low effort, on short and well-formed advisories, a clear
  prompt was enough to get valid JSON every time. It does not show that enforcement is unnecessary: the
  service keeps `v2` because a validated reply is a guarantee, and 24 clean documents do not test the
  failures it guards against.
- **What a sharper test would need:** a prompt line saying which name is the product ("the name on the
  Package line"), a rule for "all versions", documents that are long, malformed or hostile, and several runs
  of each variant. None of these was done.
