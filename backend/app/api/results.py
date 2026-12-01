from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.db import Form
from app.db.dependencies import get_current_author, get_db
from app.db.models.authors import Author
from app.schemas.public import (
    SubmissionDetailResponse,
    SubmissionListResponse,
)
from app.schemas.results import FormSummaryResponse
from app.services.results import get_owned_form, get_summary
from app.services.submissions import get_submission, list_submissions

router = APIRouter(
    prefix="/forms",
    tags=["Results"],
)


def _published_form(db: Session, form_id: UUID, author_id: str) -> Form:
    form = get_owned_form(db, str(form_id), author_id)
    if form.status != "published":
        raise HTTPException(
            status_code=409,
            detail={
                "code": "form_not_published",
                "message": "Результаты доступны после публикации",
            },
        )
    return form


@router.get(
    "/{form_id}/results/summary",
    response_model=FormSummaryResponse,
)
def get_form_summary(
    form_id: UUID,
    db: Annotated[Session, Depends(get_db)],
    author: Annotated[Author, Depends(get_current_author)],
):
    """Return aggregate submission counts for every question."""
    form = _published_form(db, form_id, author.id)
    return get_summary(db=db, form_id=form.id)


@router.get(
    "/{form_id}/submissions",
    response_model=SubmissionListResponse,
)
def get_form_submissions(
    form_id: UUID,
    db: Annotated[Session, Depends(get_db)],
    author: Annotated[Author, Depends(get_current_author)],
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    """List submission identifiers and timestamps for an owned form."""
    form = _published_form(db, form_id, author.id)
    return list_submissions(
        db=db,
        form_id=form.id,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/{form_id}/submissions/{submission_id}",
    response_model=SubmissionDetailResponse,
)
def get_form_submission(
    form_id: UUID,
    submission_id: UUID,
    db: Annotated[Session, Depends(get_db)],
    author: Annotated[Author, Depends(get_current_author)],
):
    """Return one submission scoped to an owned form."""
    form = _published_form(db, form_id, author.id)
    return get_submission(
        db=db,
        form_id=form.id,
        submission_id=str(submission_id),
    )
