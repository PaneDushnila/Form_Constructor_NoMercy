from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException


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
    @app.exception_handler(StarletteHTTPException)
    async def handle_http_error(
        _: Request, exc: StarletteHTTPException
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
        return JSONResponse(
            status_code=exc.status_code,
            content=_error_content(code, message, details),
            headers=exc.headers,
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        _: Request, exc: RequestValidationError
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
        return JSONResponse(
            status_code=422,
            content=_error_content("validation_error", "Проверьте запрос", details),
        )
