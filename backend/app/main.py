import json
import logging
from datetime import UTC, datetime
from time import perf_counter

from fastapi import FastAPI, Request, Response
from starlette.middleware.base import RequestResponseEndpoint

from app.api.errors import register_error_handlers
from app.api.router import api_router

app = FastAPI(
    title="Survey Builder API",
    description="API конструктора опросов и форм",
    version="1.0.0",
)

app.include_router(api_router)
register_error_handlers(app)
logger = logging.getLogger("app.http")


def _log_request(
    request: Request,
    status_code: int,
    started_at: float,
) -> None:
    route = request.scope.get("route")
    logger.info(
        json.dumps(
            {
                "event": "http_request",
                "timestamp": datetime.now(UTC).isoformat(),
                "method": request.method,
                "route": getattr(route, "path", "unmatched"),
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


@app.get("/healthz", tags=["Health"])
def health_check():
    return {"status": "ok"}
