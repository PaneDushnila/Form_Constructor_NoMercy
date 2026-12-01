from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
from typing import Any

from fastapi import HTTPException, Request
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.db import Author, AuthorSession, utc_now
from app.db.dependencies import AuthContext, new_session_expiration
from app.schemas.auth import (
    LoginRequest,
    PasswordChangeRequest,
    ProfileUpdateRequest,
    RegisterRequest,
)

PASSWORD_ITERATIONS = 310_000
PASSWORD_SALT_BYTES = 16


def _auth_error(code: str, message: str, status_code: int = 409) -> HTTPException:
    return HTTPException(
        status_code=status_code, detail={"code": code, "message": message}
    )


def normalize_username(username: str) -> str:
    return username.strip().lower()


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(PASSWORD_SALT_BYTES)
    derived = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt,
        PASSWORD_ITERATIONS,
    )
    return "pbkdf2_sha256${}${}${}".format(
        PASSWORD_ITERATIONS,
        base64.urlsafe_b64encode(salt).decode("ascii").rstrip("="),
        derived.hex(),
    )


def verify_password(password: str, encoded: str | None) -> bool:
    if not encoded:
        return False
    try:
        algorithm, iterations_text, salt_text, expected_hex = encoded.split("$", 3)
        if algorithm != "pbkdf2_sha256":
            return False
        iterations = int(iterations_text)
        salt = base64.urlsafe_b64decode(salt_text + "=" * (-len(salt_text) % 4))
        actual = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), salt, iterations
        ).hex()
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(actual, expected_hex)


def _new_legacy_hash() -> str:
    return hashlib.sha256(secrets.token_bytes(32)).hexdigest()


def _new_account_session(
    db: Session,
    author: Author,
    request: Request | None = None,
) -> tuple[str, AuthorSession]:
    token = secrets.token_urlsafe(32)
    user_agent = request.headers.get("user-agent") if request is not None else None
    session = AuthorSession(
        author_id=author.id,
        token_hash=hashlib.sha256(token.encode("utf-8")).hexdigest(),
        expires_at=new_session_expiration(),
        user_agent=user_agent[:255] if user_agent else None,
    )
    db.add(session)
    db.flush()
    return token, session


def _profile_data(
    context: AuthContext | None,
    active_sessions: int = 0,
) -> dict[str, Any]:
    if context is None:
        return {
            "author_id": None,
            "authenticated": False,
            "mode": "anonymous",
            "username": None,
            "display_name": None,
            "created_at": None,
            "active_sessions": 0,
        }
    author = context.author
    return {
        "author_id": author.id,
        "authenticated": context.is_account,
        "mode": "account" if context.is_account else "anonymous",
        "username": author.username,
        "display_name": author.display_name,
        "created_at": author.created_at,
        "active_sessions": active_sessions,
    }


def get_profile(db: Session, context: AuthContext | None) -> dict[str, Any]:
    if context is None or not context.is_account:
        return _profile_data(context)
    count = (
        db.scalar(
            select(func.count())
            .select_from(AuthorSession)
            .where(
                AuthorSession.author_id == context.author.id,
                AuthorSession.revoked_at.is_(None),
                AuthorSession.expires_at > utc_now(),
            )
        )
        or 0
    )
    return _profile_data(context, count)


def register(
    db: Session,
    payload: RegisterRequest,
    anonymous_author: Author | None,
    request: Request,
) -> tuple[dict[str, Any], str]:
    username = normalize_username(payload.username)
    if db.scalar(select(Author.id).where(Author.username == username)) is not None:
        raise _auth_error("username_taken", "Это имя пользователя уже занято")
    if anonymous_author is not None and anonymous_author.username is not None:
        raise _auth_error(
            "already_authenticated", "Сначала выйдите из текущего аккаунта"
        )

    author = anonymous_author
    if author is None:
        author = Author(
            session_token_hash=_new_legacy_hash(),
            session_expires_at=new_session_expiration(),
        )
        db.add(author)
        db.flush()

    author.username = username
    author.password_hash = hash_password(payload.password.get_secret_value())
    author.display_name = payload.display_name or username
    # The old anonymous token must stop authenticating after account upgrade.
    author.session_revoked_at = utc_now()
    token, session = _new_account_session(db, author, request)
    return get_profile(
        db,
        AuthContext(author=author, account_session=session, token=token),
    ), token


def login(
    db: Session, payload: LoginRequest, request: Request
) -> tuple[dict[str, Any], str]:
    username = normalize_username(payload.username)
    author = db.scalar(select(Author).where(Author.username == username))
    if author is None or not verify_password(
        payload.password.get_secret_value(), author.password_hash
    ):
        raise _auth_error(
            "invalid_credentials", "Неверное имя пользователя или пароль", 401
        )
    token, session = _new_account_session(db, author, request)
    return get_profile(
        db, AuthContext(author=author, account_session=session, token=token)
    ), token


def logout(db: Session, context: AuthContext | None) -> None:
    if context is None:
        return
    now = utc_now()
    if context.account_session is not None:
        context.account_session.revoked_at = now
    else:
        context.author.session_revoked_at = now


def update_profile(
    db: Session,
    context: AuthContext,
    payload: ProfileUpdateRequest,
) -> dict[str, Any]:
    if not context.is_account:
        raise _auth_error(
            "account_required",
            "Зарегистрируйте аккаунт, чтобы управлять профилем",
            403,
        )
    author = context.author
    if payload.username is not None:
        username = normalize_username(payload.username)
        duplicate = db.scalar(
            select(Author.id).where(
                Author.username == username,
                Author.id != author.id,
            )
        )
        if duplicate is not None:
            raise _auth_error("username_taken", "Это имя пользователя уже занято")
        author.username = username
    if payload.display_name is not None:
        author.display_name = payload.display_name
    db.flush()
    return get_profile(db, context)


def change_password(
    db: Session,
    context: AuthContext,
    payload: PasswordChangeRequest,
) -> None:
    account_session = context.account_session
    if not context.is_account or account_session is None:
        raise _auth_error(
            "account_required",
            "Зарегистрируйте аккаунт, чтобы изменить пароль",
            403,
        )
    if not verify_password(
        payload.current_password.get_secret_value(), context.author.password_hash
    ):
        raise _auth_error("invalid_password", "Текущий пароль указан неверно", 422)
    context.author.password_hash = hash_password(
        payload.new_password.get_secret_value()
    )
    now = utc_now()
    db.execute(
        update(AuthorSession)
        .where(
            AuthorSession.author_id == context.author.id,
            AuthorSession.id != account_session.id,
            AuthorSession.revoked_at.is_(None),
        )
        .values(revoked_at=now)
    )


def list_sessions(db: Session, context: AuthContext) -> list[dict[str, Any]]:
    account_session = context.account_session
    if not context.is_account or account_session is None:
        raise _auth_error(
            "account_required",
            "Зарегистрируйте аккаунт, чтобы управлять сессиями",
            403,
        )
    sessions = db.scalars(
        select(AuthorSession)
        .where(
            AuthorSession.author_id == context.author.id,
            AuthorSession.revoked_at.is_(None),
            AuthorSession.expires_at > utc_now(),
        )
        .order_by(AuthorSession.created_at.desc(), AuthorSession.id.desc())
    ).all()
    return [
        {
            "id": session.id,
            "created_at": session.created_at,
            "expires_at": session.expires_at,
            "user_agent": session.user_agent,
            "current": session.id == account_session.id,
        }
        for session in sessions
    ]


def revoke_session(db: Session, context: AuthContext, session_id: str) -> bool:
    account_session = context.account_session
    if not context.is_account or account_session is None:
        raise _auth_error(
            "account_required",
            "Зарегистрируйте аккаунт, чтобы управлять сессиями",
            403,
        )
    session = db.scalar(
        select(AuthorSession).where(
            AuthorSession.id == session_id,
            AuthorSession.author_id == context.author.id,
            AuthorSession.revoked_at.is_(None),
        )
    )
    if session is None:
        raise HTTPException(
            status_code=404,
            detail={"code": "session_not_found", "message": "Сессия не найдена"},
        )
    session.revoked_at = utc_now()
    return session.id == account_session.id


def revoke_all_sessions(db: Session, context: AuthContext) -> None:
    if not context.is_account:
        raise _auth_error(
            "account_required",
            "Зарегистрируйте аккаунт, чтобы управлять сессиями",
            403,
        )
    db.execute(
        update(AuthorSession)
        .where(
            AuthorSession.author_id == context.author.id,
            AuthorSession.revoked_at.is_(None),
        )
        .values(revoked_at=utc_now())
    )
