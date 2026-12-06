"""Safe metadata shared by HTTP access and error logging."""

from pathlib import Path
from traceback import extract_tb

from fastapi import Request


def mark_error(request: Request, code: str, exc: BaseException | None = None) -> None:
    request.state.error_code = code
    if exc is None:
        return
    request.state.exception_type = type(exc).__name__
    request.state.exception_frames = [
        f"{Path(frame.filename).name}:{frame.lineno}:{frame.name}"
        for frame in extract_tb(exc.__traceback__)[-8:]
    ]
