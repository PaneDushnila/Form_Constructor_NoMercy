from __future__ import annotations

import hashlib
import secrets
from typing import Any

from fastapi import HTTPException
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session, selectinload

from app.db import Author, Form, Question, QuestionOption, utc_now
from app.db.dependencies import new_session_expiration
from app.schemas.forms import FormCreateRequest, FormUpdateRequest, QuestionInput

PUBLIC_PATH_PREFIX = "/f/"


def _question_data(question: Question) -> dict[str, Any]:
    return {
        "id": question.id,
        "type": question.type,
        "title": question.title,
        "required": bool(question.required),
        "position": question.position,
        "options": [
            {"id": option.id, "label": option.label}
            for option in sorted(question.options, key=lambda item: item.position)
        ],
        "rating_min": question.rating_min,
        "rating_max": question.rating_max,
    }


def form_data(form: Form) -> dict[str, Any]:
    return {
        "id": form.id,
        "title": form.title,
        "description": form.description,
        "status": form.status,
        "revision": form.revision,
        "slug": form.slug,
        "public_path": f"{PUBLIC_PATH_PREFIX}{form.slug}" if form.slug else None,
        "created_at": form.created_at,
        "updated_at": form.updated_at,
        "published_at": form.published_at,
        "questions": [
            _question_data(question)
            for question in sorted(form.questions, key=lambda item: item.position)
        ],
    }


def _form_with_questions(db: Session, form_id: str) -> Form | None:
    return db.scalar(
        select(Form)
        .where(Form.id == form_id)
        .options(selectinload(Form.questions).selectinload(Question.options))
    )


def create_form(
    db: Session,
    payload: FormCreateRequest,
    author: Author | None,
) -> tuple[dict[str, Any], str | None]:
    session_token: str | None = None
    if author is None:
        session_token = secrets.token_urlsafe(32)
        author = Author(
            session_token_hash=hashlib.sha256(
                session_token.encode("utf-8")
            ).hexdigest(),
            session_expires_at=new_session_expiration(),
        )
        db.add(author)
        db.flush()

    form = Form(
        owner_id=author.id,
        title=payload.title,
        description=payload.description,
    )
    db.add(form)
    db.flush()
    return form_data(form), session_token


def list_forms(
    db: Session,
    author_id: str,
    limit: int,
    offset: int,
) -> dict[str, Any]:
    total = db.scalar(
        select(func.count()).select_from(Form).where(Form.owner_id == author_id)
    )
    forms = db.scalars(
        select(Form)
        .where(Form.owner_id == author_id)
        .order_by(Form.updated_at.desc(), Form.id.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    return {
        "items": [
            {
                "id": form.id,
                "title": form.title,
                "status": form.status,
                "revision": form.revision,
                "created_at": form.created_at,
                "updated_at": form.updated_at,
                "published_at": form.published_at,
                "public_path": f"{PUBLIC_PATH_PREFIX}{form.slug}"
                if form.slug
                else None,
            }
            for form in forms
        ],
        "total": total or 0,
        "limit": limit,
        "offset": offset,
    }


def get_form(db: Session, form_id: str, author_id: str) -> dict[str, Any]:
    form = db.scalar(
        select(Form)
        .where(Form.id == form_id, Form.owner_id == author_id)
        .options(selectinload(Form.questions).selectinload(Question.options))
    )
    if form is None:
        raise HTTPException(
            status_code=404,
            detail={"code": "form_not_found", "message": "Форма не найдена"},
        )
    return form_data(form)


def _check_entity_ids(
    db: Session,
    form_id: str,
    questions: list[QuestionInput],
) -> None:
    question_ids = [str(question.id) for question in questions]
    option_ids = [
        str(option.id) for question in questions for option in question.options
    ]
    if len(question_ids) != len(set(question_ids)):
        raise HTTPException(
            status_code=422,
            detail={
                "code": "duplicate_question_id",
                "message": "ID вопросов должны быть уникальны",
            },
        )
    if len(option_ids) != len(set(option_ids)):
        raise HTTPException(
            status_code=422,
            detail={
                "code": "duplicate_option_id",
                "message": "ID вариантов должны быть уникальны во всей форме",
            },
        )

    existing_question_ids = (
        set(db.scalars(select(Question.id).where(Question.id.in_(question_ids))).all())
        if question_ids
        else set()
    )
    existing_option_ids = (
        set(
            db.scalars(
                select(QuestionOption.id).where(QuestionOption.id.in_(option_ids))
            ).all()
        )
        if option_ids
        else set()
    )

    current_question_ids = set(
        db.scalars(select(Question.id).where(Question.form_id == form_id)).all()
    )
    current_option_ids = set(
        db.scalars(
            select(QuestionOption.id)
            .join(Question, Question.id == QuestionOption.question_id)
            .where(Question.form_id == form_id)
        ).all()
    )
    if existing_question_ids - current_question_ids:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "invalid_question_id",
                "message": "ID вопроса уже используется другой формой",
            },
        )
    if existing_option_ids - current_option_ids:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "invalid_option_id",
                "message": "ID варианта уже используется другой формой",
            },
        )


def replace_form(
    db: Session,
    form_id: str,
    author_id: str,
    payload: FormUpdateRequest,
) -> dict[str, Any]:
    changed_at = utc_now()
    result = db.execute(
        update(Form)
        .where(
            Form.id == form_id,
            Form.owner_id == author_id,
            Form.status == "draft",
            Form.revision == payload.revision,
        )
        .values(
            title=payload.title,
            description=payload.description,
            revision=Form.revision + 1,
            updated_at=changed_at,
        )
    )
    if result.rowcount != 1:
        current = db.scalar(
            select(Form).where(Form.id == form_id, Form.owner_id == author_id)
        )
        if current is None:
            raise HTTPException(
                status_code=404,
                detail={"code": "form_not_found", "message": "Форма не найдена"},
            )
        code = (
            "form_already_published"
            if current.status == "published"
            else "revision_conflict"
        )
        message = (
            "Опубликованную форму нельзя изменить"
            if current.status == "published"
            else "Форма была изменена в другом запросе"
        )
        raise HTTPException(status_code=409, detail={"code": code, "message": message})

    _check_entity_ids(db, form_id, payload.questions)
    db.execute(delete(Question).where(Question.form_id == form_id))
    for position, question_data in enumerate(payload.questions):
        question = Question(
            id=str(question_data.id),
            form_id=form_id,
            type=question_data.type,
            title=question_data.title,
            required=int(question_data.required),
            position=position,
            rating_min=question_data.rating_min,
            rating_max=question_data.rating_max,
        )
        db.add(question)
        for option_position, option_data in enumerate(question_data.options):
            db.add(
                QuestionOption(
                    id=str(option_data.id),
                    question_id=str(question_data.id),
                    label=option_data.label,
                    position=option_position,
                )
            )
    db.flush()
    form = _form_with_questions(db, form_id)
    assert form is not None
    return form_data(form)


def _publication_problems(form: Form) -> list[dict[str, str]]:
    problems: list[dict[str, str]] = []
    if not form.title.strip():
        problems.append({"path": "title", "code": "required"})
    if not form.questions:
        problems.append({"path": "questions", "code": "at_least_one_required"})
    for question in form.questions:
        prefix = f"questions.{question.position}"
        if not question.title.strip():
            problems.append({"path": f"{prefix}.title", "code": "required"})
        if question.type in {"single_choice", "multiple_choice"}:
            labels = [option.label.strip() for option in question.options]
            if len(labels) < 2:
                problems.append(
                    {"path": f"{prefix}.options", "code": "at_least_two_required"}
                )
            if any(not label for label in labels):
                problems.append({"path": f"{prefix}.options", "code": "blank_option"})
            if len(labels) != len(set(labels)):
                problems.append(
                    {"path": f"{prefix}.options", "code": "duplicate_options"}
                )
        if question.type == "rating" and not (
            question.rating_min is not None
            and question.rating_max is not None
            and 0 <= question.rating_min < question.rating_max <= 10
        ):
            problems.append({"path": f"{prefix}.rating_min", "code": "invalid_range"})
    return problems


def publish_form(
    db: Session,
    form_id: str,
    author_id: str,
    revision: int,
) -> dict[str, Any]:
    form = db.scalar(
        select(Form)
        .where(Form.id == form_id, Form.owner_id == author_id)
        .options(selectinload(Form.questions).selectinload(Question.options))
    )
    if form is None:
        raise HTTPException(
            status_code=404,
            detail={"code": "form_not_found", "message": "Форма не найдена"},
        )
    if form.status == "published":
        raise HTTPException(
            status_code=409,
            detail={
                "code": "form_already_published",
                "message": "Форма уже опубликована",
            },
        )
    if form.revision != revision:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "revision_conflict",
                "message": "Форма была изменена в другом запросе",
            },
        )

    problems = _publication_problems(form)
    if problems:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "form_not_publishable",
                "message": "Заполните обязательные поля формы",
                "details": problems,
            },
        )

    slug = secrets.token_urlsafe(12)
    published_at = utc_now()
    result = db.execute(
        update(Form)
        .where(
            Form.id == form_id,
            Form.owner_id == author_id,
            Form.status == "draft",
            Form.revision == revision,
        )
        .values(
            status="published",
            revision=Form.revision + 1,
            slug=slug,
            published_at=published_at,
            updated_at=published_at,
        )
    )
    if result.rowcount != 1:
        current = db.scalar(
            select(Form).where(Form.id == form_id, Form.owner_id == author_id)
        )
        if current is None:
            raise HTTPException(
                status_code=404,
                detail={"code": "form_not_found", "message": "Форма не найдена"},
            )
        code = (
            "form_already_published"
            if current.status == "published"
            else "revision_conflict"
        )
        message = (
            "Форма уже опубликована"
            if current.status == "published"
            else "Форма была изменена в другом запросе"
        )
        raise HTTPException(status_code=409, detail={"code": code, "message": message})

    return {
        "id": form.id,
        "status": "published",
        "revision": revision + 1,
        "slug": slug,
        "public_path": f"{PUBLIC_PATH_PREFIX}{slug}",
        "published_at": published_at,
    }


def get_public_form(db: Session, slug: str) -> dict[str, Any]:
    form = db.scalar(
        select(Form)
        .where(Form.slug == slug, Form.status == "published")
        .options(selectinload(Form.questions).selectinload(Question.options))
    )
    if form is None:
        raise HTTPException(
            status_code=404,
            detail={"code": "form_not_found", "message": "Форма не найдена"},
        )
    return {
        "id": form.id,
        "title": form.title,
        "description": form.description,
        "questions": [
            _question_data(question)
            for question in sorted(form.questions, key=lambda item: item.position)
        ],
    }
