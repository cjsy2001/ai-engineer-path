"""The command (FR-030).

`python -m ragpipe build [--strategy fixed|section] [--rebuild] [--allow-skipped]`
`python -m ragpipe search "QUESTION" [--k N] [--filter FIELD=VALUE]...`
`python -m ragpipe ask "QUESTION" [--filter FIELD=VALUE]...`

Exit code 0 when the command did its work; for `ask` that is a supported answer or a decline.
Exit code 1 when a corpus file was skipped and `--allow-skipped` was not given (nothing is
built), and when `ask` got a reply that is not a supported answer. Exit code 2 for a usage error,
invalid settings, a missing credential or any error of the pipeline or of the model provider. A
code 2 is always one line on standard error that starts with `ragpipe: `.
"""

import argparse
import sys
from collections.abc import Sequence

from pydantic import ValidationError

from foundations.errors import ServiceError
from foundations.llm.base import ModelClient
from foundations.llm.claude import ClaudeClient
from ragpipe.answer import DECLINE, Answer
from ragpipe.chunk import STRATEGIES
from ragpipe.config import RagSettings
from ragpipe.embed import Embedder, FastembedEmbedder
from ragpipe.errors import (
    IndexMismatchError,
    IndexNotBuiltError,
    InvalidFilterError,
    RagError,
)
from ragpipe.parse import load_corpus
from ragpipe.pipeline import ask_with_hits, build_index, index_path
from ragpipe.rerank import FastembedReranker, Reranker
from ragpipe.search import Hit, check_question, search
from ragpipe.store import FILTER_FIELDS, MAX_K, VectorIndex

EXIT_OK = 0
EXIT_NOT_DONE = 1
EXIT_ERROR = 2


class _Usage(Exception):
    """A problem found before the work starts. Its text is the one line the command prints."""


class _Parser(argparse.ArgumentParser):
    def error(self, message: str):
        # argparse would print the usage block and exit; the command prints one line itself.
        raise _Usage(message)


def _count(text: str) -> int:
    try:
        value = int(text)
    except ValueError:
        value = 0
    if not 1 <= value <= MAX_K:
        raise argparse.ArgumentTypeError(f"must be a whole number from 1 to {MAX_K}")
    return value


def _parser() -> _Parser:
    parser = _Parser(
        prog="ragpipe",
        description="Build and query the retrieval index of the advisory corpus.",
        allow_abbrev=False,
    )
    commands = parser.add_subparsers(dest="command", required=True, metavar="COMMAND")
    build = commands.add_parser(
        "build",
        help="build or update the index of one chunking strategy",
        description="Parse the corpus, cut it into chunks, embed the new ones, update the index.",
        allow_abbrev=False,
    )
    build.add_argument(
        "--strategy", choices=STRATEGIES, help="the chunking strategy (default: RAG_CHUNK_STRATEGY)"
    )
    build.add_argument(
        "--rebuild", action="store_true", help="delete this strategy's index file and build it anew"
    )
    build.add_argument(
        "--allow-skipped",
        action="store_true",
        help="build from the records that parsed when some file was skipped",
    )

    find = commands.add_parser(
        "search",
        help="print the chunks nearest to a question",
        description="Embed the question and print rank, score, chunk id and section of each hit.",
        allow_abbrev=False,
    )
    find.add_argument("question", help="the question, as one argument")
    find.add_argument("--k", type=_count, metavar="N", help="how many hits (default: RAG_SEARCH_K)")
    find.add_argument(
        "--filter",
        action="append",
        default=[],
        metavar="FIELD=VALUE",
        help=f"keep only chunks with this value; the fields are {', '.join(FILTER_FIELDS)}",
    )

    question = commands.add_parser(
        "ask",
        help="answer a question from the corpus, with cited sources",
        description="Retrieve the nearest chunks, ask the model, and check the citations.",
        allow_abbrev=False,
    )
    question.add_argument("question", help="the question, as one argument")
    question.add_argument(
        "--filter",
        action="append",
        default=[],
        metavar="FIELD=VALUE",
        help=f"search only chunks with this value; the fields are {', '.join(FILTER_FIELDS)}",
    )
    return parser


def _settings() -> RagSettings:
    try:
        return RagSettings()
    except ValidationError as error:
        # Field and error type only: a message can echo the value, and a value can be the key.
        problems = "; ".join(
            f"{'.'.join(str(part) for part in entry['loc']) or 'settings'}: {entry['type']}"
            for entry in error.errors(include_url=False, include_context=False, include_input=False)
        )
        raise _Usage(f"invalid settings: {problems}") from None


def _printable(text: str) -> str:
    """Text from a file name or a record, with anything that could drive a terminal replaced."""
    return "".join(char if char.isprintable() else "?" for char in text)


def _model_text(text: str) -> str:
    """The model's text: its lines and tabs are kept, anything else unprintable becomes `?`."""
    return "".join(char if char.isprintable() or char in "\n\t" else "?" for char in text)


def _embedder(settings: RagSettings, embedder: Embedder | None) -> Embedder:
    """The embedder that was passed in, or the real one, made only when it is needed."""
    if embedder is not None:
        return embedder
    try:
        return FastembedEmbedder(settings.embedding_model)
    except ImportError:
        raise _Usage(
            "the embedding library is not installed: it is in the dependency group "
            "`exercises` (use the `make rag-*` commands)"
        ) from None


def _filter(pairs: Sequence[str]) -> dict[str, str]:
    """`FIELD=VALUE` options as a filter. Severity and ecosystem are stored in lower case."""
    chosen: dict[str, str] = {}
    for pair in pairs:
        field, mark, value = pair.partition("=")
        if not mark:
            raise _Usage("--filter takes FIELD=VALUE")
        if field not in FILTER_FIELDS:
            raise InvalidFilterError(
                f"unknown filter field: expected one of {', '.join(FILTER_FIELDS)}"
            )
        if field in chosen:
            raise _Usage(f"--filter names the field {field} twice")
        chosen[field] = value if field == "doc_id" else value.lower()
    return chosen


def _search(arguments: argparse.Namespace, embedder: Embedder | None) -> int:
    settings = _settings()
    # Checked before the embedding model is loaded.
    question = check_question(arguments.question, settings.max_question_chars)
    chosen = _filter(arguments.filter)
    k = arguments.k if arguments.k is not None else settings.search_k
    path = index_path(settings, settings.chunk_strategy)
    if not path.is_file():  # said before the model is loaded
        raise IndexNotBuiltError(f"no index file {path.name}: build it with `make rag-build`")

    embedder = _embedder(settings, embedder)
    with VectorIndex.open(path, embedder) as index:
        hits = search(
            index, embedder, question, k, chosen, max_question_chars=settings.max_question_chars
        )
    for rank, hit in enumerate(hits, start=1):
        section = _printable(hit.chunk.section)
        print(f"{rank}\t{hit.score:.4f}\t{_printable(hit.chunk.id)}\t{section}")
    print(f"hits: {len(hits)}")
    return EXIT_OK


def _report(result: Answer, hits: Sequence[Hit]) -> int:
    """Print one answer. Only a supported answer is printed as an answer."""
    if result.answer_class == "declined":
        print(DECLINE)  # the reply itself may carry spaces or a full stop
    else:
        print(_model_text(result.text) if result.text else "(no text)")
    print()
    print(f"class: {result.answer_class}")
    if result.answer_class == "supported":
        by_id = {hit.chunk.id: hit.chunk for hit in hits}
        for citation in result.citations:
            chunk = by_id[citation]
            section = _printable(chunk.section)
            print(f"cited: {citation}\tdocument: {chunk.doc_id}\tsection: {section}")
    elif result.answer_class == "declined":
        print(f"model called: {'yes' if result.model_called else 'no'}")
    else:
        sent = set(result.sent_ids)
        for citation in result.citations:
            if citation not in sent:
                print(f"not sent: {citation}")
        print("not a supported answer")
    print(f"input tokens: {result.input_tokens}")
    print(f"output tokens: {result.output_tokens}")
    return EXIT_OK if result.answer_class in ("supported", "declined") else EXIT_NOT_DONE


def _ask(
    arguments: argparse.Namespace,
    embedder: Embedder | None,
    reranker: Reranker | None,
    client: ModelClient | None,
) -> int:
    settings = _settings()
    # Everything that can be refused cheaply is refused before a model is loaded or called.
    question = check_question(arguments.question, settings.max_question_chars)
    chosen = _filter(arguments.filter)
    if client is None:
        if not settings.configured:
            raise _Usage("no model credential: set ANTHROPIC_API_KEY (see .env.example)")
        client = ClaudeClient(settings.model_settings())
    path = index_path(settings, settings.chunk_strategy)
    if not path.is_file():
        raise IndexNotBuiltError(f"no index file {path.name}: build it with `make rag-build`")

    embedder = _embedder(settings, embedder)
    if settings.rerank == "off":
        reranker = None
    elif reranker is None:
        try:
            reranker = FastembedReranker(settings.reranker_model)
        except ImportError:
            raise _Usage(
                "the reranking library is not installed: it is in the dependency group "
                "`exercises` (use the `make rag-*` commands)"
            ) from None
    result, hits = ask_with_hits(
        settings, question, embedder=embedder, reranker=reranker, client=client, filter=chosen
    )
    return _report(result, hits)


def _build(arguments: argparse.Namespace, embedder: Embedder | None) -> int:
    settings = _settings()
    strategy = arguments.strategy or settings.chunk_strategy

    # Looked at before the embedding model is loaded and before any file is deleted.
    documents, skipped = load_corpus(settings.corpus_root, settings.max_file_bytes)
    for item in skipped:
        print(f"skipped: {_printable(item.name)}: {item.reason}")
    if skipped and not arguments.allow_skipped:
        print(
            f"ragpipe: {len(skipped)} file(s) skipped and nothing was built; "
            "pass --allow-skipped to build without them",
            file=sys.stderr,
        )
        return EXIT_NOT_DONE
    if not documents:
        raise _Usage("no record was parsed under the corpus root (RAG_CORPUS_ROOT)")

    embedder = _embedder(settings, embedder)
    report, skipped = build_index(settings, embedder, strategy, rebuild=arguments.rebuild)
    print(f"strategy: {strategy}")
    print(f"documents: {report.documents}")
    print(f"chunks added: {report.added}")
    print(f"chunks kept: {report.kept}")
    print(f"chunks removed: {report.removed}")
    print(f"seconds: {report.seconds:.1f}")
    print(f"skipped files: {len(skipped)}")
    print(f"index: {index_path(settings, strategy)}")
    return EXIT_OK


def main(
    argv: Sequence[str] | None = None,
    *,
    embedder: Embedder | None = None,
    reranker: Reranker | None = None,
    client: ModelClient | None = None,
) -> int:
    """Run one command. The fakes of the tests are passed in; a real run passes nothing."""
    try:
        arguments = _parser().parse_args(argv)
        if arguments.command == "search":
            return _search(arguments, embedder)
        if arguments.command == "ask":
            return _ask(arguments, embedder, reranker, client)
        return _build(arguments, embedder)
    except SystemExit as stop:  # `--help` prints and stops
        return stop.code if isinstance(stop.code, int) else EXIT_ERROR
    except _Usage as error:
        line = str(error)
    except IndexMismatchError as error:
        line = f"{error}; `build --rebuild` replaces the index of this strategy"
    except RagError as error:
        line = str(error)
    except ServiceError as error:
        line = error.message  # fixed text per error code: nothing of the request is in it
    except Exception as error:  # noqa: BLE001 - the last line of defence of a command
        # The type only: the message of a foreign error is not ours to vouch for.
        line = f"the command stopped on an error of type {type(error).__name__}"
    print(f"ragpipe: {_printable(line)}", file=sys.stderr)
    return EXIT_ERROR
