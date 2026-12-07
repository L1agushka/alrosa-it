"""One safe error envelope, retaining v1's detail field for existing clients."""

import logging
from collections.abc import Awaitable, Callable, Mapping
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import JsonValue
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from starlette.exceptions import HTTPException
from starlette.responses import Response

from ..domain.errors import AuditError
from ..schemas.errors import ErrorEnvelope, ErrorInfo, ErrorIssue

logger = logging.getLogger(__name__)


def error_response(
    request: Request,
    status: int,
    code: str,
    message: str,
    *,
    detail: JsonValue = None,
    issues: list[dict[str, JsonValue]] | None = None,
    headers: Mapping[str, str] | None = None,
) -> JSONResponse:
    request_id = getattr(request.state, "request_id", None) or uuid4().hex
    payload = ErrorEnvelope(
        detail=message if detail is None else detail,
        error=ErrorInfo(
            code=code,
            message=message,
            request_id=request_id,
            issues=[ErrorIssue.model_validate(issue) for issue in issues or []],
        ),
    )
    return JSONResponse(
        status_code=status,
        headers={**(headers or {}), "X-Request-ID": request_id},
        content=payload.model_dump(mode="json"),
    )


def install_error_handlers(app: FastAPI) -> None:
    @app.middleware("http")
    async def request_id(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        request.state.request_id = uuid4().hex
        response = await call_next(request)
        response.headers["X-Request-ID"] = request.state.request_id
        if request.url.path.startswith("/api/v1/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(AuditError)
    async def audit_error(request: Request, exc: AuditError) -> JSONResponse:
        return error_response(request, exc.status_code, exc.code, exc.message)

    @app.exception_handler(RequestValidationError)
    async def validation_error(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        # Do not echo raw request values, passwords, file contents or ctx objects.
        issues = [
            {"loc": list(e["loc"]), "msg": e["msg"], "type": e["type"]}
            for e in exc.errors()
        ]
        return error_response(
            request,
            422,
            "validation_error",
            "Проверьте поля запроса",
            detail=issues,
            issues=issues,
        )

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, exc: HTTPException) -> JSONResponse:
        message = exc.detail if isinstance(exc.detail, str) else "Запрос не выполнен"
        return error_response(
            request,
            exc.status_code,
            f"http_{exc.status_code}",
            message,
            detail=exc.detail,
            headers=exc.headers,
        )

    @app.exception_handler(IntegrityError)
    async def conflict(request: Request, exc: IntegrityError) -> JSONResponse:
        logger.warning("Database conflict request_id=%s", request.state.request_id)
        return error_response(
            request, 409, "data_conflict", "Данные изменились или уже существуют"
        )

    @app.exception_handler(SQLAlchemyError)
    async def database_error(request: Request, exc: SQLAlchemyError) -> JSONResponse:
        logger.error("Database failure request_id=%s type=%s", request.state.request_id, type(exc).__name__)
        return error_response(
            request,
            503,
            "database_unavailable",
            "Не удалось выполнить операцию с данными",
        )

    @app.exception_handler(Exception)
    async def unexpected(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unexpected failure request_id=%s", request.state.request_id)
        return error_response(
            request, 500, "internal_error", "Внутренняя ошибка сервера"
        )
