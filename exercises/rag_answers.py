"""The answer measure: the harder question set under three conditions, with a cost stop.

Each question of data/rag_questions.jsonl is answered three ways: `closed_book` (no context,
no retrieval, one model call), `context_baseline` and `context_grounded` (the same retrieved
chunks, two prompts). The class of every reply is computed by the answer step, and each row
keeps the ids of the chunks that were sent. Writes results/rag_answers.json.

Billed: it calls the model through spec 001's client. Before starting each question the running
cost is checked against RAG_ANSWER_COST_CEILING_USD; the questions not started are rows of
class `not_run`. A call that fails with a ServiceError other than a refusal is a row of class
`error` and the run goes on. The index of RAG_CHUNK_STRATEGY must exist: this script does not
build. It does not decide whether a success criterion is met. Exit code 0 when the file is
written; 2 with no credential, no index, an invalid set or a model with no price.

Run with `make rag-answers`.
"""

import sys
from collections.abc import Callable, Sequence
from pathlib import Path

from exercises import _common
from foundations.errors import ServiceError
from foundations.llm.base import ModelClient
from foundations.llm.claude import ClaudeClient
from ragpipe.answer import ANSWER_CLASSES, Answer, answer
from ragpipe.config import RagSettings
from ragpipe.embed import Embedder, FastembedEmbedder
from ragpipe.errors import IndexNotBuiltError, RagError
from ragpipe.parse import load_corpus
from ragpipe.pipeline import index_path, retrieve
from ragpipe.rerank import FastembedReranker, Reranker
from ragpipe.search import Hit
from ragpipe.store import VectorIndex
from ragpipe.testsets import (
    KINDS,
    WIDELY_KNOWN_IDS,
    QuestionRow,
    is_correct,
    is_unsupported,
    load_question_set,
)

EXERCISE = "rag_answers"
QUESTIONS_FILE = _common.ROOT / "data" / "rag_questions.jsonl"
MIN_ROWS = 30
MIN_PER_KIND = 6
# Condition of the result file -> prompt of the answer step.
CONDITIONS = {
    "closed_book": "closed_book",
    "context_baseline": "baseline",
    "context_grounded": "grounded",
}
# The classes of a result row: those of a reply, and the two a reply cannot have (FR-028).
ROW_CLASSES = (*ANSWER_CLASSES, "error", "not_run")
NO_ANSWER_KINDS = tuple(kind for kind in KINDS if kind != "answerable")


def _row(question: QuestionRow, condition: str, row_class: str, **values) -> dict:
    return {
        "id": question.id,
        "kind": question.kind,
        "condition": condition,
        "class": row_class,
        "correct": False,
        "unsupported": False,
        "model_called": False,
        "sent_ids": [],
        "citations": [],
        "input_tokens": 0,
        "output_tokens": 0,
        **values,
    }


def _answered(question: QuestionRow, condition: str, reply: Answer) -> dict:
    return _row(
        question,
        condition,
        reply.answer_class,
        correct=is_correct(question, reply),
        unsupported=is_unsupported(question, reply),
        model_called=reply.model_called,
        sent_ids=list(reply.sent_ids),
        citations=list(reply.citations),
        input_tokens=reply.input_tokens,
        output_tokens=reply.output_tokens,
    )


def _summary(rows: Sequence[dict], model: str) -> dict:
    """The counts of one condition over its rows."""
    input_tokens = sum(row["input_tokens"] for row in rows)
    output_tokens = sum(row["output_tokens"] for row in rows)
    calls = sum(row["model_called"] for row in rows)
    return {
        "correct": sum(row["correct"] for row in rows),
        "correct_answerable": sum(row["correct"] for row in rows if row["kind"] == "answerable"),
        "unsupported": sum(row["unsupported"] for row in rows),
        "unsupported_by_kind": {
            kind: sum(row["unsupported"] for row in rows if row["kind"] == kind)
            for kind in NO_ANSWER_KINDS
        },
        "declined_by_kind": {
            kind: sum(row["class"] == "declined" for row in rows if row["kind"] == kind)
            for kind in KINDS
        },
        "classes": {name: sum(row["class"] == name for row in rows) for name in ROW_CLASSES},
        "model_calls": calls,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "cost_usd": _common.cost_usd(model, input_tokens, output_tokens, calls=calls),
    }


def run_questions(
    rows: Sequence[QuestionRow],
    *,
    settings: RagSettings,
    index: VectorIndex,
    embedder: Embedder,
    reranker: Reranker | None,
    client: ModelClient,
    report: Callable[[str], None],
) -> dict:
    """The `metrics` of the result file (data-model.md "Result file").

    `report` is given one line per question and one when the run stops at the cost ceiling.
    """
    ceiling = settings.answer_cost_ceiling_usd
    chosen = reranker if settings.rerank == "on" else None
    result_rows: list[dict] = []
    input_tokens = output_tokens = calls = 0
    cost = 0.0
    not_run = 0

    for position, question in enumerate(rows):
        if cost >= ceiling:
            not_run = len(rows) - position
            report(
                f"stopped at the cost ceiling of USD {ceiling:.4f} with USD {cost:.4f} spent: "
                f"{not_run} question(s) not run"
            )
            for left in rows[position:]:
                result_rows.extend(_row(left, condition, "not_run") for condition in CONDITIONS)
            break

        hits: list[Hit] = retrieve(settings, index, embedder, chosen, question.question)
        classes: list[str] = []
        for condition, prompt in CONDITIONS.items():
            sent = [] if prompt == "closed_book" else hits
            try:
                reply = answer(question.question, sent, client, settings, prompt=prompt)
            except ServiceError as error:
                row = _row(
                    question,
                    condition,
                    "error",
                    model_called=True,
                    input_tokens=error.input_tokens,
                    output_tokens=error.output_tokens,
                )
                report(f"{question.id} {condition}: error {error.code}")
            else:
                row = _answered(question, condition, reply)
            result_rows.append(row)
            classes.append(row["class"])
            input_tokens += row["input_tokens"]
            output_tokens += row["output_tokens"]
            calls += row["model_called"]
        # One figure from the totals, so the comparison with the ceiling has no rounding drift.
        cost = _common.cost_usd(settings.model, input_tokens, output_tokens, calls=calls)
        report(f"{question.id} {question.kind}: {', '.join(classes)}; cost so far USD {cost:.4f}")

    return {
        "questions": len(rows),
        "not_run": not_run,
        "errors": sum(row["class"] == "error" for row in result_rows),
        "cost_ceiling_usd": ceiling,
        "strategy": settings.chunk_strategy,
        "score_floor": settings.score_floor,
        "conditions": {
            condition: _summary(
                [row for row in result_rows if row["condition"] == condition], settings.model
            )
            for condition in CONDITIONS
        },
        "rows": result_rows,
    }


def _print(metrics: dict, cost: float) -> None:
    questions = metrics["questions"]
    for name, condition in metrics["conditions"].items():
        classes = ", ".join(
            f"{key} {count}" for key, count in condition["classes"].items() if count
        )
        print(
            f"{name:<18}correct {condition['correct']} of {questions}  "
            f"unsupported {condition['unsupported']}  calls {condition['model_calls']}  "
            f"cost USD {condition['cost_usd']:.4f}  ({classes})"
        )
    print(f"not run: {metrics['not_run']}  errors: {metrics['errors']}")
    print(f"cost USD {cost:.4f} of a ceiling of USD {metrics['cost_ceiling_usd']:.4f}")


def main(
    *,
    client: ModelClient | None = None,
    embedder: Embedder | None = None,
    reranker: Reranker | None = None,
    questions_file: Path = QUESTIONS_FILE,
    results_dir: Path = _common.RESULTS_DIR,
    known_ids: Sequence[str] = WIDELY_KNOWN_IDS,
    min_rows: int = MIN_ROWS,
    min_per_kind: int = MIN_PER_KIND,
) -> int:
    """Run the measure and write the result file. What is not passed is built from the settings."""
    try:
        settings = RagSettings()
        # The cheap checks first: the set, the price, the credential and the index file.
        documents, skipped = load_corpus(settings.corpus_root, settings.max_file_bytes)
        if skipped:
            names = ", ".join(file.name for file in skipped)
            raise RagError(f"the corpus has {len(skipped)} file(s) that did not parse: {names}")
        rows = load_question_set(
            questions_file, documents, known_ids, min_rows=min_rows, min_per_kind=min_per_kind
        )
        _common.price_for(settings.model)  # A model with no price stops here, before any call.
        if client is None and not settings.configured:
            raise RagError("no model credential: set ANTHROPIC_API_KEY (see .env.example)")
        path = index_path(settings, settings.chunk_strategy)
        if not path.is_file():
            raise IndexNotBuiltError(
                f"no index for the strategy {settings.chunk_strategy}: run make rag-build"
            )

        embedder = FastembedEmbedder(settings.embedding_model) if embedder is None else embedder
        reranker = FastembedReranker(settings.reranker_model) if reranker is None else reranker
        client = ClaudeClient(settings.model_settings()) if client is None else client
        with VectorIndex.open(path, embedder) as index:
            metrics = run_questions(
                rows,
                settings=settings,
                index=index,
                embedder=embedder,
                reranker=reranker,
                client=client,
                report=print,
            )
    except (RagError, _common.UnknownModelError) as error:
        print(f"{EXERCISE}: {error}", file=sys.stderr)
        return 2

    totals = [metrics["conditions"][name] for name in CONDITIONS]
    input_tokens = sum(condition["input_tokens"] for condition in totals)
    output_tokens = sum(condition["output_tokens"] for condition in totals)
    calls = sum(condition["model_calls"] for condition in totals)
    written = _common.write_result(
        EXERCISE,
        model=settings.model,
        variant=None,
        metrics=metrics,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        calls=calls,
        results_dir=results_dir,
    )
    _print(metrics, _common.cost_usd(settings.model, input_tokens, output_tokens, calls=calls))
    print(f"wrote {written}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
