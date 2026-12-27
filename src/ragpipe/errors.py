"""The failures the pipeline tells apart (data-model.md "Errors").

A message holds names, keys and counts, never the text of a chunk or of a question. The command
line turns each of these into one line on standard error and exit code 2.
"""


class RagError(Exception):
    """Base of every error the pipeline raises on purpose."""


class CorpusPathError(RagError):
    """A corpus file resolves outside the corpus root (FR-003)."""


class InvalidVectorError(RagError):
    """A vector has the wrong length, a value that is not finite, or is all zeros."""


class IndexNotBuiltError(RagError):
    """The index file does not exist; `make rag-build` creates it."""


class IndexMismatchError(RagError):
    """The index was built with another value than the one configured (FR-010)."""

    def __init__(self, key: str, stored: str, configured: str) -> None:
        self.key = key
        self.stored = stored
        self.configured = configured
        super().__init__(
            f"{key} differs: the index holds {stored!r}, the configured value is {configured!r}"
        )


class IndexCorruptError(RagError):
    """The index file is not a database of this layout."""


class InvalidFilterError(RagError):
    """A search filter names a field that cannot be filtered on."""


class InvalidQuestionError(RagError):
    """A question is blank or over the configured length (FR-014)."""


class RerankError(RagError):
    """The reranker raised, or returned a wrong count or a score that is not finite."""


class TestSetError(RagError):
    """A row of a test set breaks a rule of its loader (FR-024, FR-026)."""

    # The name starts with `Test`: keep pytest from collecting it where a test imports it.
    __test__ = False
