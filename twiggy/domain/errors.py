"""Refusals the user or the calling model should understand. Anything else is a bug."""

from typing import Any


class DomainError(Exception):
    """A rule said no. `code` is stable for programs, `message` is written for people."""

    def __init__(self, code: str, message: str, *, status: int = 409, **details: Any) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status
        self.details = details

    def as_dict(self) -> dict[str, Any]:
        return {"error": {"code": self.code, "message": self.message, **self.details}}
