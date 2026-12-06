import json
import logging
import os
from datetime import UTC, datetime
from time import perf_counter

from fastapi import FastAPI, Request, Response
from starlette.middleware.base import RequestResponseEndpoint

from app.api.errors import register_error_handlers
from app.api.middleware import DEFAULT_MAX_BODY_BYTES, BodySizeLimitMiddleware
from app.api.router import api_router

app = FastAPI(
    title="Survey Builder API",
    description="API конструктора опросов и форм",
    version="1.0.0",
)

app.include_router(api_router)
register_error_handlers(app)


def _max_body_bytes() -> int:
    value = os.getenv("MAX_REQUEST_BODY_BYTES", str(DEFAULT_MAX_BODY_BYTES))
    try:
        limit = int(value)
    except ValueError as exc:
        raise RuntimeError("MAX_REQUEST_BODY_BYTES must be an integer") from exc
    if limit < 1:
        raise RuntimeError("MAX_REQUEST_BODY_BYTES must be positive")
    return limit


# Install this before the decorator-based middleware so rejected bodies are logged too.
app.add_middleware(BodySizeLimitMiddleware, max_body_bytes=_max_body_bytes())
logger = logging.getLogger("app.http")


def _route_template(request: Request) -> str:
    route = request.scope.get("route")
    path = getattr(route, "path", None)
    if path is None:
        return "unmatched"
    prefix = api_router.prefix
    request_path = request.scope.get("path", "")
    if request_path.startswith(f"{prefix}/") and not path.startswith(f"{prefix}/"):
        return f"{prefix}{path}"
    return path


def _log_request(
    request: Request,
    status_code: int,
    started_at: float,
) -> None:
    logger.info(
        json.dumps(
            {
                "event": "http_request",
                "timestamp": datetime.now(UTC).isoformat(),
                "method": request.method,
                "route": _route_template(request),
                "status_code": status_code,
                "duration_ms": round((perf_counter() - started_at) * 1_000, 2),
            },
            separators=(",", ":"),
        )
    )


@app.middleware("http")
async def structured_request_log(
    request: Request,
    call_next: RequestResponseEndpoint,
) -> Response:
    started_at = perf_counter()
    try:
        response = await call_next(request)
    except Exception:
        _log_request(request, 500, started_at)
        raise
    _log_request(request, response.status_code, started_at)
    return response


@app.middleware("http")
async def security_headers(
    request: Request,
    call_next: RequestResponseEndpoint,
) -> Response:
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    if request.url.path in {"/docs", "/redoc"}:
        content_security_policy = (
            "default-src 'self'; "
            "script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net https://unpkg.com; "
            "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net https://unpkg.com; "
            "img-src 'self' data:; frame-ancestors 'none'; "
            "object-src 'none'; base-uri 'none'"
        )
    else:
        content_security_policy = (
            "default-src 'none'; frame-ancestors 'none'; "
            "object-src 'none'; base-uri 'none'"
        )
    response.headers.setdefault("Content-Security-Policy", content_security_policy)

    if (
        os.getenv("APP_ENV", "").lower() == "production"
        and request.url.scheme == "https"
    ):
        response.headers.setdefault(
            "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
        )
    return response


@app.get("/healthz", tags=["Health"])
def health_check():
    return {"status": "ok"}
