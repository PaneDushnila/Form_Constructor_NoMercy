
from uuid import UUID

from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from app.api.dependencies import verify_origin
from app.db.dependencies import (
    get_current_author,
    get_db,
    get_optional_author,
)
from app.schemas.forms import (
    FormCreateRequest,
    FormListResponse,
    FormResponse,
    FormUpdateRequest,
)
from app.services.forms import (
    create_form,
    get_form,
    list_forms,
    replace_form,
)

router = APIRouter(prefix="/forms", tags=["Forms"])


@router.post(
    "",
    response_model=FormResponse,
    status_code=201,
    dependencies=[Depends(verify_origin)],
)
def create_form_endpoint(
    payload: FormCreateRequest,
    response: Response,
    db: Session = Depends(get_db),
    author=Depends(get_optional_author),
):
    """
    Создать черновик формы.

    Если у автора нет действующей сессии, сервис создаёт автора
    и новую сессию, возвращая сырой токен для установки cookie.

    Ожидаемый результат create_form:
        (form, session_token)

    session_token равен None, если действующая сессия уже была.
    """
    form, session_token = create_form(
        db=db,
        payload=payload,
        author=author,
    )

    if session_token is not None:
        response.set_cookie(
            key="author_session",
            value=session_token,
            httponly=True,
            secure=True,  # В настройках проекта должно отключаться для HTTP-разработки.
            samesite="lax",
            path="/api/v1",
            max_age=60 * 60 * 24 * 30,
        )

    response.headers["Location"] = f"/api/v1/forms/{form.id}"

    return form


@router.get(
    "",
    response_model=FormListResponse,
)
def get_forms(
    limit: int = 20,
    offset: int = 0,
    db: Session = Depends(get_db),
    author=Depends(get_optional_author),
):
    """
    Получить список форм текущего автора.

    Без действующей сессии возвращается пустой список.
    """
    if not 1 <= limit <= 100:
        from fastapi import HTTPException

        raise HTTPException(
            status_code=422,
            detail="limit должен быть от 1 до 100",
        )

    if offset < 0:
        from fastapi import HTTPException

        raise HTTPException(
            status_code=422,
            detail="offset не может быть отрицательным",
        )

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
    db: Session = Depends(get_db),
    author=Depends(get_current_author),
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
    db: Session = Depends(get_db),
    author=Depends(get_current_author),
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
