from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError, OperationalError, SQLAlchemyError
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.observability import mark_error


def _error_content(
    code: str,
    message: str,
    details: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    error: dict[str, Any] = {"code": code, "message": message}
    if details:
        error["details"] = details
    return {"error": error}


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, _: Exception) -> JSONResponse:
        request_id = getattr(request.state, "request_id", None)
        return JSONResponse(
            status_code=500,
            content=_error_content("internal_error", "Внутренняя ошибка сервера"),
            headers={"X-Request-ID": request_id} if request_id else None,
        )

    @app.exception_handler(OperationalError)
    async def handle_database_unavailable(
        request: Request, exc: OperationalError
    ) -> JSONResponse:
        original_message = str(exc.orig).lower()
        if "locked" not in original_message and "busy" not in original_message:
            mark_error(request, "internal_error", exc)
            return JSONResponse(
                status_code=500,
                content=_error_content("internal_error", "Внутренняя ошибка сервера"),
            )
        mark_error(request, "database_unavailable", exc)
        return JSONResponse(
            status_code=503,
            content=_error_content(
                "database_unavailable", "База данных временно занята"
            ),
            headers={"Retry-After": "1"},
        )

    @app.exception_handler(IntegrityError)
    async def handle_integrity_error(
        request: Request, _: IntegrityError
    ) -> JSONResponse:
        mark_error(request, "database_conflict")
        return JSONResponse(
            status_code=409,
            content=_error_content(
                "database_conflict",
                "Операция конфликтует с текущим состоянием данных",
            ),
        )

    @app.exception_handler(SQLAlchemyError)
    async def handle_database_error(
        request: Request, exc: SQLAlchemyError
    ) -> JSONResponse:
        mark_error(request, "internal_error", exc)
        return JSONResponse(
            status_code=500,
            content=_error_content("internal_error", "Внутренняя ошибка сервера"),
        )

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_error(
        request: Request, exc: StarletteHTTPException
    ) -> JSONResponse:
        detail = exc.detail
        if isinstance(detail, Mapping):
            code = str(detail.get("code", "request_error"))
            message = str(detail.get("message", "Запрос не выполнен"))
            details = detail.get("details")
        else:
            code = {
                401: "unauthorized",
                403: "forbidden",
                404: "not_found",
                409: "conflict",
                413: "payload_too_large",
                422: "validation_error",
                429: "rate_limited",
            }.get(exc.status_code, "request_error")
            message = str(detail)
            details = None
        mark_error(request, code)
        return JSONResponse(
            status_code=exc.status_code,
            content=_error_content(code, message, details),
            headers=exc.headers,
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        details = [
            {
                "path": ".".join(
                    str(part)
                    for part in error["loc"]
                    if part not in {"body", "query", "path", "header"}
                ),
                "code": str(error["type"]),
            }
            for error in exc.errors()
        ]
        mark_error(request, "validation_error")
        return JSONResponse(
            status_code=422,
            content=_error_content("validation_error", "Проверьте запрос", details),
        )
