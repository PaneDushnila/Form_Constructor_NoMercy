"""Private browser identity for limiting public form responses."""

import hashlib
import os
import secrets

from fastapi import Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import Submission

COOKIE_NAME = "form_respondent"
COOKIE_PATH = "/api/v1/public"
COOKIE_MAX_AGE = 60 * 60 * 24 * 365


def respondent_token(request: Request) -> str:
    token = request.cookies.get(COOKIE_NAME, "")
    if len(token) == 64 and all(char in "0123456789abcdef" for char in token):
        return token
    return secrets.token_hex(32)


def token_hash(token: str, form_id: str) -> str:
    # Scope the stored value to a form so separate surveys cannot be joined
    # through a shared browser identifier.
    return hashlib.sha256(f"{form_id}:{token}".encode("ascii")).hexdigest()


def set_respondent_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        key=COOKIE_NAME,
        value=token,
        httponly=True,
        secure=os.getenv("COOKIE_SECURE", "").lower() in {"1", "true", "yes"}
        or os.getenv("APP_ENV", "").lower() == "production",
        samesite="lax",
        path=COOKIE_PATH,
        max_age=COOKIE_MAX_AGE,
    )


def has_submitted(db: Session, form_id: str, respondent_hash: str) -> bool:
    return (
        db.scalar(
            select(Submission.id).where(
                Submission.form_id == form_id,
                Submission.respondent_token_hash == respondent_hash,
            )
        )
        is not None
    )
