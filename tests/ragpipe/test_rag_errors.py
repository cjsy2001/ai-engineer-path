"""The named errors of the pipeline (data-model.md "Errors"; FR-003, FR-010, FR-014)."""

import pytest

from ragpipe import errors
from ragpipe.errors import IndexMismatchError, RagError

SUBCLASSES = (
    "CorpusPathError",
    "InvalidVectorError",
    "IndexNotBuiltError",
    "IndexMismatchError",
    "IndexCorruptError",
    "InvalidFilterError",
    "InvalidQuestionError",
    "RerankError",
    "TestSetError",
)


def test_the_base_is_an_exception_of_its_own():
    assert issubclass(RagError, Exception)
    assert not issubclass(RagError, (ValueError, OSError, LookupError))


@pytest.mark.parametrize("name", SUBCLASSES)
def test_each_named_error_is_a_direct_subclass_of_the_base(name: str):
    error = getattr(errors, name)

    assert error.__bases__ == (RagError,)


def test_the_module_names_exactly_these_errors():
    found = {
        name
        for name, value in vars(errors).items()
        if isinstance(value, type) and issubclass(value, RagError) and value is not RagError
    }

    assert found == set(SUBCLASSES)


def test_no_two_errors_catch_each_other():
    classes = [getattr(errors, name) for name in SUBCLASSES]

    for one in classes:
        for other in classes:
            assert one is other or not issubclass(one, other)


def test_a_mismatch_keeps_the_three_values_and_names_them_in_its_message():
    error = IndexMismatchError("embedding_model", "BAAI/bge-small-en-v1.5", "BAAI/bge-base-en-v1.5")

    assert error.key == "embedding_model"
    assert error.stored == "BAAI/bge-small-en-v1.5"
    assert error.configured == "BAAI/bge-base-en-v1.5"
    message = str(error)
    assert "embedding_model" in message
    assert "BAAI/bge-small-en-v1.5" in message
    assert "BAAI/bge-base-en-v1.5" in message


def test_a_mismatch_says_which_value_is_the_stored_one():
    message = str(IndexMismatchError("dimension", "64", "768"))

    assert message.index("64") < message.index("768")
    assert "index" in message and "configured" in message


def test_the_test_set_error_is_not_collected_as_a_test_class():
    # Its name starts with `Test`; pytest must not try to collect it from a module that imports it.
    assert errors.TestSetError.__test__ is False
