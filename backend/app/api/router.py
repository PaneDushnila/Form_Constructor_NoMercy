import json
import logging
import os
from collections import Counter
from logging.handlers import RotatingFileHandler
from pathlib import Path
from threading import Lock

from fastapi import APIRouter

from app.api.auth import router as auth_router
from app.api.forms import router as forms_router
from app.api.public import router as public_router
from app.api.results import router as results_router
from app.api.telemetry import router as telemetry_router


class RequestMetricsFilter(logging.Filter):
    def __init__(self) -> None:
        super().__init__()
        self._count = 0
        self._route_counts: Counter[str] = Counter()
        self._status_counts: Counter[int] = Counter()
        self._error_count = 0
        self._client_error_count = 0
        self._server_error_count = 0
        self._client_runtime_error_count = 0
        self._route_duration_totals: dict[str, tuple[int, float]] = {}
        self._route_max_durations: dict[str, float] = {}
        self._lock = Lock()

    def filter(self, record: logging.LogRecord) -> bool:
        entry = json.loads(record.getMessage())
        route = str(entry["route"])
        status_code = int(entry["status_code"])
        duration_ms = float(entry["duration_ms"])

        with self._lock:
            self._count += 1
            self._route_counts[route] += 1
            self._status_counts[status_code] += 1
            if status_code >= 400:
                self._error_count += 1
            if 400 <= status_code < 500:
                self._client_error_count += 1
            if status_code >= 500:
                self._server_error_count += 1
            if entry.get("action") == "client.error" and status_code < 400:
                self._client_runtime_error_count += 1

            route_count, route_duration = self._route_duration_totals.get(
                route, (0, 0.0)
            )
            route_count += 1
            route_duration += duration_ms
            self._route_duration_totals[route] = (route_count, route_duration)
            route_max_duration = max(
                self._route_max_durations.get(route, 0.0), duration_ms
            )
            self._route_max_durations[route] = route_max_duration

            entry["request_count"] = self._count
            entry["route_request_count"] = self._route_counts[route]
            entry["status_request_count"] = self._status_counts[status_code]
            entry["error_count"] = self._error_count
            entry["client_error_count"] = self._client_error_count
            entry["server_error_count"] = self._server_error_count
            entry["client_runtime_error_count"] = self._client_runtime_error_count
            entry["route_avg_duration_ms"] = round(route_duration / route_count, 2)
            entry["route_max_duration_ms"] = round(route_max_duration, 2)
        record.msg = json.dumps(entry, separators=(",", ":"))
        record.args = ()
        return True


request_logger = logging.getLogger("app.http")
request_logger.setLevel(logging.INFO)
if not any(
    isinstance(log_filter, RequestMetricsFilter)
    for log_filter in request_logger.filters
):
    request_logger.addFilter(RequestMetricsFilter())

log_path = (
    Path(os.getenv("APP_LOG_PATH") or Path(__file__).with_name("user_actions.log"))
    .expanduser()
    .resolve()
)
if not any(
    isinstance(handler, logging.FileHandler) and handler.baseFilename == str(log_path)
    for handler in request_logger.handlers
):
    try:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        file_handler = RotatingFileHandler(
            log_path,
            maxBytes=5 * 1024 * 1024,
            backupCount=3,
            encoding="utf-8",
        )
    except OSError:
        # A read-only installation must keep serving requests and writing stderr.
        file_handler = logging.StreamHandler()
    file_handler.setFormatter(logging.Formatter("%(message)s"))
    request_logger.addHandler(file_handler)

api_router = APIRouter(prefix="/api/v1")

api_router.include_router(auth_router)
api_router.include_router(forms_router)
api_router.include_router(public_router)
api_router.include_router(results_router)
api_router.include_router(telemetry_router)
