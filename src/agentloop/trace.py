"""The trace of one run: structured records in memory and, optionally, a JSON Lines file.

The trace mints the `run_id` when it is created, so the command can name the file before the
run starts (research.md R-13). The loop writes one `model_call` record per model call, one
`tool_call` record per tool call and exactly one `run` record, last. A record holds the
arguments of a call and the permission decision, never the text of a result; the credential
never reaches the loop, so it cannot reach a record (FR-022).
"""

import json
import uuid
from pathlib import Path
from typing import Any


class Trace:
    """The records of one run. Every record has `run_id`, `seq` (from 1) and `type`."""

    def __init__(self, path: Path | None = None) -> None:
        self.run_id = uuid.uuid4().hex
        self.path = path
        self.records: list[dict[str, Any]] = []

    @classmethod
    def in_dir(cls, directory: Path) -> "Trace":
        """A trace whose file is `<directory>/<run_id>.jsonl`.

        The directory and the empty file are created here, so a place that cannot be written
        raises `OSError` before the run starts and not in the middle of it.
        """
        directory = Path(directory)
        directory.mkdir(parents=True, exist_ok=True)
        trace = cls()
        trace.path = directory / f"{trace.run_id}.jsonl"
        # Arguments written by the model can hold anything; the file is the owner's only.
        trace.path.touch(mode=0o600)
        return trace

    def write(self, type: str, **fields: Any) -> dict[str, Any]:  # noqa: A002 - the field name
        """Add one record, and append it to the file as one line when there is a file."""
        record = {"run_id": self.run_id, "seq": len(self.records) + 1, "type": type, **fields}
        self.records.append(record)
        if self.path is not None:
            with self.path.open("a", encoding="utf-8") as file:
                file.write(json.dumps(record, ensure_ascii=True) + "\n")
        return record
