"""Path confinement: the one function that keeps a file access inside a configured root.

It is called by the permission check for every argument a tool declares as a path, and again by
the handler before it opens the file (research.md R-08). It opens nothing itself.

Known limit: the check and the open are two steps, so a link swapped in between them is not
caught. That is accepted on a single-user development machine and stated in the note.
"""

from pathlib import Path

from agentloop.errors import PathOutsideRoot


def confine(root: Path, relative: str | Path) -> Path:
    """Return the resolved path of `relative` under `root`, or raise `PathOutsideRoot`.

    Links are followed, so the answer is where the path ends up and not how it is written:
    `..`, an absolute path and a link that points outside are refused, and a file that does
    not exist yet is accepted when it would be inside. A path that cannot be resolved at all
    (a NUL byte, a link loop) is refused as well.
    """
    try:
        resolved_root = Path(root).resolve()
        candidate = (resolved_root / relative).resolve()
    except (OSError, RuntimeError, ValueError, TypeError) as error:
        raise PathOutsideRoot("the path cannot be resolved inside the root") from error
    if not candidate.is_relative_to(resolved_root):
        # The message names no path: it may be shown to the model.
        raise PathOutsideRoot("the path is outside the root")
    return candidate
