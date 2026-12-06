import os
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy.orm import Session

from app.api.dependencies import limit_author_create, verify_origin
from app.db.dependencies import (
    SESSION_COOKIE,
    SESSION_TTL_DAYS,
    get_current_author,
    get_db,
    get_optional_author,
)
from app.db.models.authors import Author
from app.db.models.forms import Form
from app.schemas.forms import (
    CollectionStatusRequest,
    FormCreateRequest,
    FormListResponse,
    FormResponse,
    FormUpdateRequest,
    FormVersionListResponse,
    PublishRequest,
    PublishResponse,
)
from app.services.forms import (
    archive_form,
    change_collection,
    create_form,
    create_version_draft,
    delete_form,
    get_form,
    list_forms,
    list_versions,
    publish_form,
    publish_version,
    replace_form,
    restore_form,
    update_version,
)

router = APIRouter(prefix="/forms", tags=["Forms"])


@router.post(
    "",
    response_model=FormResponse,
    status_code=201,
    dependencies=[Depends(verify_origin), Depends(limit_author_create)],
)
def create_form_endpoint(
    payload: FormCreateRequest,
    request: Request,
    response: Response,
    db: Annotated[Session, Depends(get_db)],
    author: Annotated[Author | None, Depends(get_optional_author)],
):
    """Создать черновик формы."""
    form, session_token = create_form(db=db, payload=payload, author=author)
    request.state.created_form_id = str(form["id"])
    created_form = db.get(Form, str(form["id"]))
    if created_form is not None:
        request.state.actor_id = created_form.owner_id
    if session_token is not None:
        response.set_cookie(
            key=SESSION_COOKIE,
            value=session_token,
            httponly=True,
            secure=os.getenv("COOKIE_SECURE", "").lower() in {"1", "true", "yes"}
            or os.getenv("APP_ENV", "").lower() == "production",
            samesite="lax",
            path="/api/v1",
            max_age=60 * 60 * 24 * SESSION_TTL_DAYS,
        )
    response.headers["Location"] = f"/api/v1/forms/{form['id']}"
    return form


@router.get("", response_model=FormListResponse)
def get_forms(
    db: Annotated[Session, Depends(get_db)],
    author: Annotated[Author | None, Depends(get_optional_author)],
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
    archived: Annotated[bool | None, Query()] = None,
):
    if author is None:
        return FormListResponse(items=[], total=0, limit=limit, offset=offset)
    return list_forms(
        db=db, author_id=author.id, limit=limit, offset=offset, archived=archived
    )


@router.get("/{form_id}", response_model=FormResponse)
def get_form_by_id(
    form_id: UUID,
    db: Annotated[Session, Depends(get_db)],
    author: Annotated[Author, Depends(get_current_author)],
):
    return get_form(db=db, form_id=str(form_id), author_id=author.id)


@router.put(
    "/{form_id}",
    response_model=FormResponse,
    dependencies=[Depends(verify_origin)],
)
def update_form(
    form_id: UUID,
    payload: FormUpdateRequest,
    db: Annotated[Session, Depends(get_db)],
    author: Annotated[Author, Depends(get_current_author)],
):
    """Заменить содержимое черновика первой публикации."""
    return replace_form(
        db=db,
        form_id=str(form_id),
        author_id=author.id,
        payload=payload,
    )


@router.post(
    "/{form_id}/publish",
    response_model=PublishResponse,
    dependencies=[Depends(verify_origin)],
)
def publish_form_endpoint(
    form_id: UUID,
    payload: PublishRequest,
    db: Annotated[Session, Depends(get_db)],
    author: Annotated[Author, Depends(get_current_author)],
):
    return publish_form(
        db=db,
        form_id=str(form_id),
        author_id=author.id,
        revision=payload.revision,
    )


@router.get(
    "/{form_id}/versions",
    response_model=FormVersionListResponse,
)
def get_form_versions(
    form_id: UUID,
    db: Annotated[Session, Depends(get_db)],
    author: Annotated[Author, Depends(get_current_author)],
):
    return list_versions(db=db, form_id=str(form_id), author_id=author.id)


@router.post(
    "/{form_id}/versions/draft",
    response_model=FormResponse,
    dependencies=[Depends(verify_origin)],
)
def create_form_version_draft(
    form_id: UUID,
    db: Annotated[Session, Depends(get_db)],
    author: Annotated[Author, Depends(get_current_author)],
):
    return create_version_draft(db=db, form_id=str(form_id), author_id=author.id)


@router.put(
    "/{form_id}/versions/{version_id}",
    response_model=FormResponse,
    dependencies=[Depends(verify_origin)],
)
def update_form_version(
    form_id: UUID,
    version_id: UUID,
    payload: FormUpdateRequest,
    db: Annotated[Session, Depends(get_db)],
    author: Annotated[Author, Depends(get_current_author)],
):
    return update_version(
        db=db,
        form_id=str(form_id),
        version_id=str(version_id),
        author_id=author.id,
        payload=payload,
    )


@router.post(
    "/{form_id}/versions/{version_id}/publish",
    response_model=PublishResponse,
    dependencies=[Depends(verify_origin)],
)
def publish_form_version(
    form_id: UUID,
    version_id: UUID,
    payload: PublishRequest,
    db: Annotated[Session, Depends(get_db)],
    author: Annotated[Author, Depends(get_current_author)],
):
    return publish_version(
        db=db,
        form_id=str(form_id),
        version_id=str(version_id),
        author_id=author.id,
        revision=payload.revision,
    )


@router.patch(
    "/{form_id}/collection",
    response_model=FormResponse,
    dependencies=[Depends(verify_origin)],
)
def set_collection_status(
    form_id: UUID,
    payload: CollectionStatusRequest,
    db: Annotated[Session, Depends(get_db)],
    author: Annotated[Author, Depends(get_current_author)],
):
    return change_collection(
        db=db,
        form_id=str(form_id),
        author_id=author.id,
        collection_status=payload.status,
    )


@router.post(
    "/{form_id}/close",
    response_model=FormResponse,
    dependencies=[Depends(verify_origin)],
)
def close_collection(
    form_id: UUID,
    db: Annotated[Session, Depends(get_db)],
    author: Annotated[Author, Depends(get_current_author)],
):
    return change_collection(db, str(form_id), author.id, "closed")


@router.post(
    "/{form_id}/reopen",
    response_model=FormResponse,
    dependencies=[Depends(verify_origin)],
)
def reopen_collection(
    form_id: UUID,
    db: Annotated[Session, Depends(get_db)],
    author: Annotated[Author, Depends(get_current_author)],
):
    return change_collection(db, str(form_id), author.id, "open")


@router.post(
    "/{form_id}/archive",
    response_model=FormResponse,
    dependencies=[Depends(verify_origin)],
)
def archive_form_endpoint(
    form_id: UUID,
    db: Annotated[Session, Depends(get_db)],
    author: Annotated[Author, Depends(get_current_author)],
):
    return archive_form(db=db, form_id=str(form_id), author_id=author.id)


@router.post(
    "/{form_id}/restore",
    response_model=FormResponse,
    dependencies=[Depends(verify_origin)],
)
def restore_form_endpoint(
    form_id: UUID,
    db: Annotated[Session, Depends(get_db)],
    author: Annotated[Author, Depends(get_current_author)],
):
    return restore_form(db=db, form_id=str(form_id), author_id=author.id)


@router.delete(
    "/{form_id}",
    status_code=204,
    response_class=Response,
    dependencies=[Depends(verify_origin)],
)
def delete_form_endpoint(
    form_id: UUID,
    db: Annotated[Session, Depends(get_db)],
    author: Annotated[Author, Depends(get_current_author)],
):
    delete_form(db=db, form_id=str(form_id), author_id=author.id)
    return Response(status_code=204)
