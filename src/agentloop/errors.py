"""Every failure the loop tells apart, as a type.

Later modules raise and catch these classes, never strings. None of them carries a credential,
a request or a stack trace; `ToolError` is the only one whose text is sent to the model.
"""


class AgentError(Exception):
    """Base of every error raised by this package."""


class NotConfigured(AgentError):
    """No model credential is set, so the real model cannot be built."""


class TransientModelError(AgentError):
    """A model call failed in a way worth retrying: rate limit, overload, timeout, connection."""


class PermanentModelError(AgentError):
    """A model call failed in a way a retry cannot fix, such as a rejected request."""


class ToolError(AgentError):
    """A tool could not do what was asked.

    The message is written by the tool author for the model and is sent to it unchanged, so it
    must hold no host path outside the tool's root, no stack trace and no secret.
    """

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class TransientToolError(ToolError):
    """A tool failed in a way worth retrying. Retried only for a read-only, retryable tool."""


class DuplicateToolError(AgentError):
    """A tool with this name is already registered."""


class InvalidToolError(AgentError):
    """A tool failed one of the registration checks."""


class RegistryFrozenError(AgentError):
    """A tool was registered after the registry was frozen for a run."""


class PathOutsideRoot(AgentError):
    """A path argument resolves outside its configured root."""
