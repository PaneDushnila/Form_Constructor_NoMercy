from typing import Annotated

from fastapi import APIRouter, Depends, Header, Path, Request, Response
from sqlalchemy.orm import Session

from app.api.dependencies import limit_public_get, limit_public_post
from app.db.dependencies import get_db
from app.schemas.public import (
    PublicFormResponse,
    SubmissionCreateRequest,
    SubmissionCreateResponse,
)
from app.services.forms import get_public_form
from app.services.submissions import create_submission

router = APIRouter(
    prefix="/public",
    tags=["Public Forms"],
)


@router.get(
    "/forms/{slug}",
    response_model=PublicFormResponse,
    response_model_exclude_none=True,
    dependencies=[Depends(limit_public_get)],
)
def get_public_form_endpoint(
    slug: Annotated[
        str,
        Path(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9_-]+$"),
    ],
    db: Annotated[Session, Depends(get_db)],
):
    """Return a published form's public schema without author or result data."""
    return get_public_form(db=db, slug=slug)


@router.post(
    "/forms/{slug}/submissions",
    response_model=SubmissionCreateResponse,
    status_code=201,
    dependencies=[Depends(limit_public_post)],
)
def create_submission_endpoint(
    slug: Annotated[
        str,
        Path(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9_-]+$"),
    ],
    payload: SubmissionCreateRequest,
    request: Request,
    response: Response,
    idempotency_key: Annotated[
        str,
        Header(
            alias="Idempotency-Key",
            min_length=16,
            max_length=128,
            pattern=r"^[\x20-\x7e]+$",
        ),
    ],
    db: Annotated[Session, Depends(get_db)],
):
    """Validate and atomically save a public response."""
    result, replayed = create_submission(
        db=db,
        slug=slug,
        idempotency_key=idempotency_key,
        payload=payload,
    )
    request.state.submission_id = str(result["id"])
    request.state.replayed = replayed
    if replayed:
        response.status_code = 200
    return result
