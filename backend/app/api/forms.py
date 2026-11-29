import os
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response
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
from app.schemas.forms import (
    FormCreateRequest,
    FormListResponse,
    FormResponse,
    FormUpdateRequest,
    PublishRequest,
    PublishResponse,
)
from app.services.forms import (
    create_form,
    get_form,
    list_forms,
    publish_form,
    replace_form,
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
    response: Response,
    db: Annotated[Session, Depends(get_db)],
    author: Annotated[Author | None, Depends(get_optional_author)],
):
    """
    Создать черновик формы.

    Если у автора нет действующей сессии, сервис создаёт автора
    и новую сессию, возвращая сырой токен для установки cookie.

    Результат create_form содержит сериализованную форму и session_token.

    session_token равен None, если действующая сессия уже была.
    """
    form, session_token = create_form(
        db=db,
        payload=payload,
        author=author,
    )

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


@router.get(
    "",
    response_model=FormListResponse,
)
def get_forms(
    db: Annotated[Session, Depends(get_db)],
    author: Annotated[Author | None, Depends(get_optional_author)],
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    """
    Получить список форм текущего автора.

    Без действующей сессии возвращается пустой список.
    """
    if author is None:
        return FormListResponse(
            items=[],
            total=0,
            limit=limit,
            offset=offset,
        )

    return list_forms(
        db=db,
        author_id=author.id,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/{form_id}",
    response_model=FormResponse,
)
def get_form_by_id(
    form_id: UUID,
    db: Annotated[Session, Depends(get_db)],
    author: Annotated[Author, Depends(get_current_author)],
):
    """
    Получить полную авторскую схему формы.

    Сервис должен искать форму только среди форм данного автора.
    Если форма чужая или не существует, возвращается 404.
    """
    return get_form(
        db=db,
        form_id=str(form_id),
        author_id=author.id,
    )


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
    """
    Полностью заменить редактируемые поля черновика.

    Сервис обязан в одной транзакции:
    - проверить владельца формы;
    - проверить статус draft;
    - проверить revision;
    - заменить вопросы и варианты;
    - увеличить revision на 1.

    При конфликте ревизии или опубликованном статусе — 409.
    """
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
    """Publish a complete draft using optimistic revision checking."""
    return publish_form(
        db=db,
        form_id=str(form_id),
        author_id=author.id,
        revision=payload.revision,
    )
