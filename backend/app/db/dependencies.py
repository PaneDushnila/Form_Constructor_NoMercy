from __future__ import annotations

import hashlib
import os
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import Author, SessionLocal

SESSION_COOKIE = "author_session"
SESSION_TTL_DAYS = int(os.getenv("SESSION_TTL_DAYS", "30"))


def get_db() -> Iterator[Session]:
    with SessionLocal() as db:
        try:
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def get_optional_author(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
) -> Author | None:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        return None

    author = db.scalar(
        select(Author).where(Author.session_token_hash == _token_hash(token))
    )
    if author is None:
        return None

    try:
        expires_at = datetime.strptime(
            author.session_expires_at, "%Y-%m-%dT%H:%M:%S.%fZ"
        ).replace(tzinfo=UTC)
    except ValueError:
        # A malformed persisted timestamp must not turn an anonymous request
        # into a 500; it is treated as an expired session.
        return None
    if expires_at <= datetime.now(UTC):
        return None
    return author


def get_current_author(
    author: Annotated[Author | None, Depends(get_optional_author)],
) -> Author:
    if author is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "unauthorized", "message": "Требуется сессия автора"},
        )
    return author


def new_session_expiration() -> str:
    return (datetime.now(UTC) + timedelta(days=SESSION_TTL_DAYS)).strftime(
        "%Y-%m-%dT%H:%M:%S.%fZ"
    )
