"""Standard success response envelope."""

from typing import Any, Generic, TypeVar

from fastapi import Request
from pydantic import BaseModel

T = TypeVar("T")


class SuccessResponse(BaseModel, Generic[T]):
    success: bool = True
    data: T
    message: str = "Operation completed successfully"
    request_id: str | None = None


class ErrorDetail(BaseModel):
    field: str | None = None
    issue: str


class ErrorBody(BaseModel):
    code: str
    message: str
    details: list[ErrorDetail] = []


class ErrorResponse(BaseModel):
    success: bool = False
    error: ErrorBody
    request_id: str | None = None


def ok(request: Request, data: Any, message: str = "Operation completed successfully") -> dict[str, Any]:
    return {"success": True, "data": data, "message": message,
            "request_id": getattr(request.state, "request_id", None)}


ERROR_RESPONSES: dict[int | str, dict[str, Any]] = {
    401: {"model": ErrorResponse, "description": "Missing or invalid credentials"},
    403: {"model": ErrorResponse, "description": "Authenticated but not permitted"},
    422: {"model": ErrorResponse, "description": "Validation error"},
    429: {"model": ErrorResponse, "description": "Rate limit exceeded"},
}
