from __future__ import annotations

import hashlib
import os
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import Depends, HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import Author, AuthorSession, SessionLocal

SESSION_COOKIE = "author_session"
SESSION_TTL_DAYS = int(os.getenv("SESSION_TTL_DAYS", "30"))


@dataclass(frozen=True)
class AuthContext:
    """The author resolved from either an account or anonymous browser cookie."""

    author: Author
    account_session: AuthorSession | None
    token: str

    @property
    def is_account(self) -> bool:
        return self.account_session is not None and self.author.username is not None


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


def _parse_timestamp(value: str) -> datetime | None:
    try:
        return datetime.strptime(value, "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=UTC)
    except ValueError:
        return None


def _is_active(expires_at: str, revoked_at: str | None) -> bool:
    if revoked_at is not None:
        return False
    parsed = _parse_timestamp(expires_at)
    return parsed is not None and parsed > datetime.now(UTC)


def get_optional_auth_context(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
) -> AuthContext | None:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        return None

    token_hash = _token_hash(token)
    account_row = db.execute(
        select(AuthorSession, Author)
        .join(Author, Author.id == AuthorSession.author_id)
        .where(AuthorSession.token_hash == token_hash)
    ).first()
    if account_row is not None:
        session, author = account_row
        if _is_active(session.expires_at, session.revoked_at):
            request.state.actor_id = author.id
            return AuthContext(author=author, account_session=session, token=token)
        return None

    author = db.scalar(select(Author).where(Author.session_token_hash == token_hash))
    if author is None or author.username is not None:
        return None
    if not _is_active(author.session_expires_at, author.session_revoked_at):
        return None
    request.state.actor_id = author.id
    return AuthContext(author=author, account_session=None, token=token)


def get_optional_author(
    context: Annotated[AuthContext | None, Depends(get_optional_auth_context)],
) -> Author | None:
    return context.author if context is not None else None


def get_current_auth_context(
    context: Annotated[AuthContext | None, Depends(get_optional_auth_context)],
) -> AuthContext:
    if context is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "unauthorized", "message": "Требуется сессия автора"},
        )
    return context


def get_current_author(
    context: Annotated[AuthContext, Depends(get_current_auth_context)],
) -> Author:
    return context.author


def new_session_expiration() -> str:
    return (datetime.now(UTC) + timedelta(days=SESSION_TTL_DAYS)).strftime(
        "%Y-%m-%dT%H:%M:%S.%fZ"
    )


def set_session_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        key=SESSION_COOKIE,
        value=token,
        httponly=True,
        secure=os.getenv("COOKIE_SECURE", "").lower() in {"1", "true", "yes"}
        or os.getenv("APP_ENV", "").lower() == "production",
        samesite="lax",
        path="/api/v1",
        max_age=60 * 60 * 24 * SESSION_TTL_DAYS,
    )


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(key=SESSION_COOKIE, path="/api/v1")
