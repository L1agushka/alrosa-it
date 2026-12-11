"""Shared error contract for migrated API modules."""

from pydantic import BaseModel, Field, JsonValue


class ErrorIssue(BaseModel):
    loc: list[str | int]
    msg: str
    type: str


class ErrorInfo(BaseModel):
    code: str
    message: str
    request_id: str
    issues: list[ErrorIssue] = Field(default_factory=list)


class ErrorEnvelope(BaseModel):
    # v1 clients still consume detail; new clients consume error.code/issues.
    detail: JsonValue
    error: ErrorInfo
