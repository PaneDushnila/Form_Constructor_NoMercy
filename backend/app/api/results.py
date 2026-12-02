from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import Form, FormVersion, Submission
from app.db.dependencies import get_current_author, get_db
from app.db.models.authors import Author
from app.schemas.public import SubmissionDetailResponse, SubmissionListResponse
from app.schemas.results import FormSummaryResponse
from app.services.results import export_results_csv, get_owned_form, get_summary
from app.services.submissions import get_submission, list_submissions

router = APIRouter(prefix="/forms", tags=["Results"])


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


def _validate_version(db: Session, form_id: str, version_id: UUID) -> str:
    version = db.scalar(
        select(FormVersion).where(
            FormVersion.id == str(version_id), FormVersion.form_id == form_id
        )
    )
    if version is None:
        raise HTTPException(
            status_code=404,
            detail={"code": "version_not_found", "message": "Версия формы не найдена"},
        )
    if version.state != "published":
        raise HTTPException(
            status_code=409,
            detail={
                "code": "version_not_published",
                "message": "Результаты доступны только опубликованных версий",
            },
        )
    return version.id


@router.get("/{form_id}/results/summary", response_model=FormSummaryResponse)
def get_form_summary(
    form_id: UUID,
    db: Annotated[Session, Depends(get_db)],
    author: Annotated[Author, Depends(get_current_author)],
    version_id: Annotated[UUID | None, Query()] = None,
):
    form = _published_form(db, form_id, author.id)
    selected_version = (
        _validate_version(db, form.id, version_id) if version_id is not None else None
    )
    return get_summary(db=db, form_id=form.id, version_id=selected_version)


@router.get("/{form_id}/results/export.csv", response_class=Response)
@router.get(
    "/{form_id}/versions/{version_id}/results/export.csv", response_class=Response
)
def export_form_results(
    form_id: UUID,
    db: Annotated[Session, Depends(get_db)],
    author: Annotated[Author, Depends(get_current_author)],
    version_id: UUID | None = None,
) -> Response:
    form = _published_form(db, form_id, author.id)
    selected_version = (
        _validate_version(db, form.id, version_id) if version_id is not None else None
    )
    content = export_results_csv(db=db, form_id=form.id, version_id=selected_version)
    filename = f"form-{form.id}-version-{selected_version or 'latest'}-results.csv"
    return Response(
        content=content,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
        },
    )


@router.get("/{form_id}/submissions", response_model=SubmissionListResponse)
def get_form_submissions(
    form_id: UUID,
    db: Annotated[Session, Depends(get_db)],
    author: Annotated[Author, Depends(get_current_author)],
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
    version_id: Annotated[UUID | None, Query()] = None,
):
    form = _published_form(db, form_id, author.id)
    selected_version = (
        _validate_version(db, form.id, version_id) if version_id is not None else None
    )
    return list_submissions(
        db=db,
        form_id=form.id,
        limit=limit,
        offset=offset,
        version_id=selected_version,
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
    form = _published_form(db, form_id, author.id)
    return get_submission(db=db, form_id=form.id, submission_id=str(submission_id))


@router.get(
    "/{form_id}/versions/{version_id}/results/summary",
    response_model=FormSummaryResponse,
)
def get_version_summary(
    form_id: UUID,
    version_id: UUID,
    db: Annotated[Session, Depends(get_db)],
    author: Annotated[Author, Depends(get_current_author)],
):
    form = _published_form(db, form_id, author.id)
    selected_version = _validate_version(db, form.id, version_id)
    return get_summary(db=db, form_id=form.id, version_id=selected_version)


@router.get(
    "/{form_id}/versions/{version_id}/submissions",
    response_model=SubmissionListResponse,
)
def get_version_submissions(
    form_id: UUID,
    version_id: UUID,
    db: Annotated[Session, Depends(get_db)],
    author: Annotated[Author, Depends(get_current_author)],
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    form = _published_form(db, form_id, author.id)
    selected_version = _validate_version(db, form.id, version_id)
    return list_submissions(
        db=db,
        form_id=form.id,
        limit=limit,
        offset=offset,
        version_id=selected_version,
    )


@router.get(
    "/{form_id}/versions/{version_id}/submissions/{submission_id}",
    response_model=SubmissionDetailResponse,
)
def get_version_submission(
    form_id: UUID,
    version_id: UUID,
    submission_id: UUID,
    db: Annotated[Session, Depends(get_db)],
    author: Annotated[Author, Depends(get_current_author)],
):
    form = _published_form(db, form_id, author.id)
    selected_version = _validate_version(db, form.id, version_id)
    submission = get_submission(
        db=db, form_id=form.id, submission_id=str(submission_id)
    )
    # A submission ID is globally unique, but this explicit version check prevents
    # accidentally showing a historical submission through another version URL.
    stored_version = db.scalar(
        select(Submission.form_version_id).where(Submission.id == str(submission_id))
    )
    if stored_version != selected_version:
        raise HTTPException(
            status_code=404,
            detail={"code": "submission_not_found", "message": "Анкета не найдена"},
        )
    return submission
