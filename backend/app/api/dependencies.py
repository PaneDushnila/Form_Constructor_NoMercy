from __future__ import annotations

import os
import threading
import time
from collections import defaultdict, deque
from collections.abc import Callable

from fastapi import HTTPException, Request, status

_RATE_WINDOW_SECONDS = 60.0
_rate_lock = threading.Lock()
_rate_events: dict[tuple[str, str], deque[float]] = defaultdict(deque)


def verify_origin(request: Request) -> None:
    origin = request.headers.get("origin")
    allowed_origins = {
        value.strip().rstrip("/")
        for value in os.getenv(
            "APP_ORIGINS",
            "http://localhost:5173,http://127.0.0.1:5173",
        ).split(",")
        if value.strip()
    }
    if origin is None or origin.rstrip("/") not in allowed_origins:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"code": "origin_forbidden", "message": "Origin не разрешён"},
        )


def _public_rate_limit(limit: int, operation: str) -> Callable[[Request], None]:
    def enforce(request: Request) -> None:
        now = time.monotonic()
        client = request.client.host if request.client is not None else "unknown"
        key = (operation, client)
        with _rate_lock:
            events = _rate_events[key]
            while events and now - events[0] >= _RATE_WINDOW_SECONDS:
                events.popleft()
            if len(events) >= limit:
                retry_after = max(1, int(_RATE_WINDOW_SECONDS - (now - events[0])))
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail={
                        "code": "rate_limited",
                        "message": "Слишком много запросов",
                    },
                    headers={"Retry-After": str(retry_after)},
                )
            events.append(now)
            if len(_rate_events) > 10_000:
                expired = [
                    item
                    for item, timestamps in _rate_events.items()
                    if not timestamps or now - timestamps[-1] >= _RATE_WINDOW_SECONDS
                ]
                for item in expired:
                    _rate_events.pop(item, None)

    return enforce


limit_public_get = _public_rate_limit(120, "public_get")
limit_public_post = _public_rate_limit(20, "public_post")
limit_client_error = _public_rate_limit(20, "client_error")
limit_author_create = _public_rate_limit(30, "author_create")
