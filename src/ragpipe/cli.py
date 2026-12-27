"""The command (FR-030).

`python -m ragpipe build [--strategy fixed|section] [--rebuild] [--allow-skipped]`

Exit code 0 when the command did its work, 1 when a corpus file was skipped and `--allow-skipped`
was not given (nothing is built), and 2 for a usage error, invalid settings or any error of the
pipeline. A code 2 is always one line on standard error that starts with `ragpipe: `.
"""

import argparse
import sys
from collections.abc import Sequence

from pydantic import ValidationError

from ragpipe.chunk import STRATEGIES
from ragpipe.config import RagSettings
from ragpipe.embed import Embedder, FastembedEmbedder
from ragpipe.errors import IndexMismatchError, RagError
from ragpipe.parse import load_corpus
from ragpipe.pipeline import build_index, index_path

EXIT_OK = 0
EXIT_NOT_DONE = 1
EXIT_ERROR = 2


class _Usage(Exception):
    """A problem found before the work starts. Its text is the one line the command prints."""


class _Parser(argparse.ArgumentParser):
    def error(self, message: str):
        # argparse would print the usage block and exit; the command prints one line itself.
        raise _Usage(message)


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

    if embedder is None:
        try:
            embedder = FastembedEmbedder(settings.embedding_model)
        except ImportError:
            raise _Usage(
                "the embedding library is not installed: it is in the dependency group "
                "`exercises` (use `make rag-build`)"
            ) from None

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
    reranker: object | None = None,
    client: object | None = None,
) -> int:
    """Run one command. The fakes of the tests are passed in; a real run passes nothing."""
    try:
        arguments = _parser().parse_args(argv)
        return _build(arguments, embedder)
    except SystemExit as stop:  # `--help` prints and stops
        return stop.code if isinstance(stop.code, int) else EXIT_ERROR
    except _Usage as error:
        line = str(error)
    except IndexMismatchError as error:
        line = f"{error}; `build --rebuild` replaces the index of this strategy"
    except RagError as error:
        line = str(error)
    except Exception as error:  # noqa: BLE001 - the last line of defence of a command
        # The type only: the message of a foreign error is not ours to vouch for.
        line = f"the command stopped on an error of type {type(error).__name__}"
    print(f"ragpipe: {_printable(line)}", file=sys.stderr)
    return EXIT_ERROR
