import json
import logging
import os
from datetime import UTC, datetime
from time import perf_counter
from uuid import UUID, uuid4

from fastapi import FastAPI, Request, Response
from starlette.middleware.base import RequestResponseEndpoint
from starlette.routing import Match

from app.api.errors import register_error_handlers
from app.api.middleware import DEFAULT_MAX_BODY_BYTES, BodySizeLimitMiddleware
from app.api.router import api_router
from app.observability import mark_error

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

_AUDIT_ACTIONS = {
    ("POST", "/api/v1/auth/register"): "account.register",
    ("POST", "/api/v1/auth/login"): "account.login",
    ("POST", "/api/v1/auth/logout"): "account.logout",
    ("PATCH", "/api/v1/auth/profile"): "account.profile_update",
    ("POST", "/api/v1/auth/password"): "account.password_change",
    ("DELETE", "/api/v1/auth/sessions/{session_id}"): "account.session_revoke",
    ("POST", "/api/v1/auth/sessions/revoke-all"): "account.sessions_revoke_all",
    ("POST", "/api/v1/forms"): "form.create",
    ("PUT", "/api/v1/forms/{form_id}"): "form.update",
    ("POST", "/api/v1/forms/{form_id}/publish"): "form.publish",
    ("POST", "/api/v1/forms/{form_id}/versions/draft"): "form.version_create",
    ("PUT", "/api/v1/forms/{form_id}/versions/{version_id}"): "form.version_update",
    (
        "POST",
        "/api/v1/forms/{form_id}/versions/{version_id}/publish",
    ): "form.version_publish",
    ("PATCH", "/api/v1/forms/{form_id}/collection"): "form.collection_change",
    ("POST", "/api/v1/forms/{form_id}/close"): "form.collection_close",
    ("POST", "/api/v1/forms/{form_id}/reopen"): "form.collection_reopen",
    ("POST", "/api/v1/forms/{form_id}/archive"): "form.archive",
    ("POST", "/api/v1/forms/{form_id}/restore"): "form.restore",
    ("DELETE", "/api/v1/forms/{form_id}"): "form.delete",
    ("POST", "/api/v1/public/forms/{slug}/submissions"): "submission.create",
    ("GET", "/api/v1/forms/{form_id}/results/export.csv"): "results.export",
    (
        "GET",
        "/api/v1/forms/{form_id}/versions/{version_id}/results/export.csv",
    ): "results.export",
    ("POST", "/api/v1/telemetry/client-errors"): "client.error",
}


def _route_template(request: Request) -> str:
    route = request.scope.get("route")
    if route is None:
        for candidate in app.router.routes:
            match, _ = candidate.matches(request.scope)
            if match == Match.FULL:
                route = candidate
                break
    if route is None:
        # A body-limit middleware can reject a request before Starlette attaches
        # a route. Match the path template directly; newer Starlette versions
        # may interpret root_path differently for this pre-routing scope.
        path = request.scope.get("path", "")
        for candidate in app.router.routes:
            path_regex = getattr(candidate, "path_regex", None)
            methods = getattr(candidate, "methods", None)
            if (
                path_regex is not None
                and path_regex.fullmatch(path)
                and (methods is None or request.method in methods)
            ):
                route = candidate
                break
    path = getattr(route, "path", None)
    if path is None:
        return "unmatched"
    prefix = api_router.prefix
    request_path = request.scope.get("path", "")
    if request_path.startswith(f"{prefix}/") and not path.startswith(f"{prefix}/"):
        return f"{prefix}{path}"
    return path


def _safe_path_id(request: Request, key: str) -> str | None:
    value = request.path_params.get(key)
    try:
        return str(UUID(str(value))) if value is not None else None
    except ValueError:
        return None


def _log_request(
    request: Request,
    status_code: int,
    started_at: float,
) -> None:
    route = _route_template(request)
    entry: dict[str, object] = {
        "event": "http_request",
        "timestamp": datetime.now(UTC).isoformat(),
        "request_id": request.state.request_id,
        "process_id": os.getpid(),
        "method": request.method,
        "route": route,
        "status_code": status_code,
        "duration_ms": round((perf_counter() - started_at) * 1_000, 2),
    }
    if route == "unmatched":
        entry["route_group"] = (
            "api"
            if request.scope.get("path", "").startswith(f"{api_router.prefix}/")
            else "other"
        )
    action = _AUDIT_ACTIONS.get((request.method, route))
    if action:
        entry["action"] = action
        actor_id = getattr(request.state, "actor_id", None)
        if actor_id:
            entry["actor_id"] = actor_id
        for key in ("form_id", "version_id", "session_id"):
            value = _safe_path_id(request, key)
            if value:
                entry[key] = value
        for key in ("created_form_id", "submission_id", "replayed"):
            value = getattr(request.state, key, None)
            if value is not None:
                entry[key] = value
        if action == "client.error":
            for key in ("client_error_kind", "client_error_area", "client_error_name"):
                value = getattr(request.state, key, None)
                if value is not None:
                    entry[key] = value
    error_code = getattr(request.state, "error_code", None)
    if error_code is None:
        error_code = {
            404: "not_found",
            413: "payload_too_large",
            500: "internal_error",
        }.get(status_code)
    if error_code:
        entry["error_code"] = error_code
    for key in ("exception_type", "exception_frames"):
        value = getattr(request.state, key, None)
        if value:
            entry[key] = value
    logger.info(
        json.dumps(
            entry,
            separators=(",", ":"),
        )
    )


@app.middleware("http")
async def structured_request_log(
    request: Request,
    call_next: RequestResponseEndpoint,
) -> Response:
    started_at = perf_counter()
    request.state.request_id = str(uuid4())
    try:
        response = await call_next(request)
    except Exception as exc:
        mark_error(request, "internal_error", exc)
        _log_request(request, 500, started_at)
        raise
    response.headers["X-Request-ID"] = request.state.request_id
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
