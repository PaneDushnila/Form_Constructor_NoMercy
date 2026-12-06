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
from app.services.respondents import (
    has_submitted,
    respondent_token,
    set_respondent_cookie,
    token_hash,
)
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
    request: Request,
    response: Response,
):
    """Return a published form's public schema without author or result data."""
    form = get_public_form(db=db, slug=slug)
    token = respondent_token(request)
    form["already_submitted"] = form["one_response_per_browser"] and has_submitted(
        db, form["id"], token_hash(token, form["id"])
    )
    if form["one_response_per_browser"]:
        set_respondent_cookie(response, token)
    response.headers["Cache-Control"] = "no-store"
    return form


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
    token = respondent_token(request)
    result, replayed, one_response_per_browser = create_submission(
        db=db,
        slug=slug,
        idempotency_key=idempotency_key,
        payload=payload,
        respondent_token=token,
    )
    request.state.submission_id = str(result["id"])
    request.state.replayed = replayed
    if replayed:
        response.status_code = 200
    if one_response_per_browser:
        set_respondent_cookie(response, token)
    return result
