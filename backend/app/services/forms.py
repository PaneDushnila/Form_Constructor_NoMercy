from __future__ import annotations

import hashlib
import secrets
from typing import Any

from fastapi import HTTPException
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session, selectinload

from app.db import (
    Answer,
    AnswerOption,
    Author,
    Form,
    FormVersion,
    Question,
    QuestionOption,
    Submission,
    SubmissionIdempotency,
    new_uuid,
    utc_now,
)
from app.db.dependencies import new_session_expiration
from app.schemas.forms import FormCreateRequest, FormUpdateRequest, QuestionInput
from app.services.flow import flow_problems, load_flow, remap_flow, sequential_flow

PUBLIC_PATH_PREFIX = "/f/"


def _not_found(
    code: str = "form_not_found", message: str = "Форма не найдена"
) -> HTTPException:
    return HTTPException(status_code=404, detail={"code": code, "message": message})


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


def _questions_data(questions: list[Question]) -> list[dict[str, Any]]:
    return [
        _question_data(question)
        for question in sorted(questions, key=lambda item: item.position)
    ]


def _published_version(form: Form) -> FormVersion | None:
    versions = [version for version in form.versions if version.state == "published"]
    return max(versions, key=lambda version: version.version_number, default=None)


def _draft_version(form: Form) -> FormVersion | None:
    drafts = [version for version in form.versions if version.state == "draft"]
    return max(drafts, key=lambda version: version.version_number, default=None)


def _content_source(form: Form) -> tuple[str, str, list[Question], FormVersion | None]:
    draft = _draft_version(form)
    if draft is not None:
        return draft.title, draft.description, list(draft.questions), draft
    published = _published_version(form)
    if published is not None:
        return (
            published.title,
            published.description,
            list(published.questions),
            published,
        )
    legacy_questions = [
        question for question in form.questions if question.version_id is None
    ]
    return form.title, form.description, legacy_questions, None


def form_data(form: Form) -> dict[str, Any]:
    title, description, questions, editing_version = _content_source(form)
    published = _published_version(form)
    return {
        "id": form.id,
        "title": title,
        "description": description,
        "status": "archived" if form.archived_at else form.status,
        "collection_status": form.collection_status,
        "one_response_per_browser": editing_version.one_response_per_browser
        if editing_version
        else form.one_response_per_browser,
        "revision": form.revision,
        "slug": form.slug,
        "public_path": f"{PUBLIC_PATH_PREFIX}{form.slug}" if form.slug else None,
        "created_at": form.created_at,
        "updated_at": form.updated_at,
        "published_at": form.published_at,
        "archived_at": form.archived_at,
        "published_version": published.version_number if published else None,
        "draft_version": editing_version.version_number
        if editing_version is not None and editing_version.state == "draft"
        else None,
        "editing_version_id": editing_version.id
        if editing_version is not None and editing_version.state == "draft"
        else None,
        "questions": _questions_data(questions),
        "flow": load_flow(
            editing_version.flow_json if editing_version else form.flow_json
        ),
    }


def _form_with_content(db: Session, form_id: str) -> Form | None:
    return db.scalar(
        select(Form)
        .where(Form.id == form_id)
        .execution_options(populate_existing=True)
        .options(
            selectinload(Form.questions).selectinload(Question.options),
            selectinload(Form.versions)
            .selectinload(FormVersion.questions)
            .selectinload(Question.options),
        )
    )


def _owned_form_with_content(db: Session, form_id: str, author_id: str) -> Form:
    form = db.scalar(
        select(Form)
        .where(Form.id == form_id, Form.owner_id == author_id)
        .execution_options(populate_existing=True)
        .options(
            selectinload(Form.questions).selectinload(Question.options),
            selectinload(Form.versions)
            .selectinload(FormVersion.questions)
            .selectinload(Question.options),
        )
    )
    if form is None:
        raise _not_found()
    return form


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
        one_response_per_browser=payload.one_response_per_browser,
    )
    db.add(form)
    db.flush()
    return form_data(form), session_token


def _list_item(form: Form) -> dict[str, Any]:
    published = _published_version(form)
    draft = _draft_version(form)
    return {
        "id": form.id,
        "title": draft.title if draft else form.title,
        "status": "archived" if form.archived_at else form.status,
        "collection_status": form.collection_status,
        "one_response_per_browser": draft.one_response_per_browser
        if draft
        else form.one_response_per_browser,
        "revision": form.revision,
        "created_at": form.created_at,
        "updated_at": form.updated_at,
        "published_at": form.published_at,
        "archived_at": form.archived_at,
        "published_version": published.version_number if published else None,
        "draft_version": draft.version_number if draft else None,
        "public_path": f"{PUBLIC_PATH_PREFIX}{form.slug}" if form.slug else None,
    }


def list_forms(
    db: Session,
    author_id: str,
    limit: int,
    offset: int,
    archived: bool | None = None,
) -> dict[str, Any]:
    filters = [Form.owner_id == author_id]
    if archived is not None:
        filters.append(
            Form.archived_at.is_not(None) if archived else Form.archived_at.is_(None)
        )
    total = db.scalar(select(func.count()).select_from(Form).where(*filters))
    forms = db.scalars(
        select(Form)
        .where(*filters)
        .options(selectinload(Form.versions))
        .order_by(Form.updated_at.desc(), Form.id.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    return {
        "items": [_list_item(form) for form in forms],
        "total": total or 0,
        "limit": limit,
        "offset": offset,
    }


def get_form(db: Session, form_id: str, author_id: str) -> dict[str, Any]:
    return form_data(_owned_form_with_content(db, form_id, author_id))


def _check_entity_ids(
    db: Session,
    form_id: str,
    questions: list[QuestionInput],
    version_id: str | None = None,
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
    current_questions = select(Question.id).where(Question.form_id == form_id)
    current_options = (
        select(QuestionOption.id)
        .join(Question, Question.id == QuestionOption.question_id)
        .where(Question.form_id == form_id)
    )
    if version_id is None:
        current_questions = current_questions.where(Question.version_id.is_(None))
        current_options = current_options.where(Question.version_id.is_(None))
    else:
        current_questions = current_questions.where(Question.version_id == version_id)
        current_options = current_options.where(Question.version_id == version_id)
    current_question_ids = set(db.scalars(current_questions).all())
    current_option_ids = set(db.scalars(current_options).all())
    if existing_question_ids - current_question_ids:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "invalid_question_id",
                "message": "ID вопроса уже используется другой формой или версией",
            },
        )
    if existing_option_ids - current_option_ids:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "invalid_option_id",
                "message": "ID варианта уже используется другой формой или версией",
            },
        )


def _insert_questions(
    db: Session,
    form_id: str,
    questions: list[QuestionInput],
    version_id: str | None,
) -> None:
    for position, question_data in enumerate(questions):
        question = Question(
            id=str(question_data.id),
            form_id=form_id,
            version_id=version_id,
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


def _replace_questions(
    db: Session,
    form_id: str,
    questions: list[QuestionInput],
    version_id: str | None,
) -> None:
    question_filter = Question.form_id == form_id
    if version_id is None:
        question_filter = question_filter & Question.version_id.is_(None)
    else:
        question_filter = question_filter & (Question.version_id == version_id)
    db.execute(delete(Question).where(question_filter))
    _insert_questions(db, form_id, questions, version_id)
    db.flush()


def replace_form(
    db: Session,
    form_id: str,
    author_id: str,
    payload: FormUpdateRequest,
) -> dict[str, Any]:
    form = _owned_form_with_content(db, form_id, author_id)
    if form.archived_at:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "form_archived",
                "message": "Архивную форму нельзя изменить",
            },
        )
    if form.status != "draft":
        raise HTTPException(
            status_code=409,
            detail={
                "code": "form_already_published",
                "message": "Опубликованную форму нельзя изменить напрямую; создайте новую версию",
            },
        )
    if form.revision != payload.revision:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "revision_conflict",
                "message": "Форма была изменена в другом запросе",
            },
        )

    draft = _draft_version(form)
    version_id = draft.id if draft else None
    _check_entity_ids(db, form_id, payload.questions, version_id)
    flow = (
        payload.flow
        if "flow" in payload.model_fields_set
        else sequential_flow(payload.questions)
    )
    flow_errors = flow_problems(flow, payload.questions)
    if flow_errors:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "invalid_flow",
                "message": "Проверьте переходы между вопросами",
                "details": flow_errors,
            },
        )
    changed_at = utc_now()
    if draft is None:
        form.title = payload.title
        form.description = payload.description
        form.flow_json = flow.model_dump_json()
        if payload.one_response_per_browser is not None:
            form.one_response_per_browser = payload.one_response_per_browser
    else:
        draft.title = payload.title
        draft.description = payload.description
        draft.flow_json = flow.model_dump_json()
        if payload.one_response_per_browser is not None:
            draft.one_response_per_browser = payload.one_response_per_browser
    form.revision += 1
    form.updated_at = changed_at
    _replace_questions(db, form_id, payload.questions, version_id)
    db.flush()
    fresh = _form_with_content(db, form_id)
    assert fresh is not None
    return form_data(fresh)


def _publication_problems(
    title: str, questions: list[Question]
) -> list[dict[str, str]]:
    problems: list[dict[str, str]] = []
    if not title.strip():
        problems.append({"path": "title", "code": "required"})
    if not questions:
        problems.append({"path": "questions", "code": "at_least_one_required"})
    for question in questions:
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


def _version_response(version: FormVersion) -> dict[str, Any]:
    return {
        "id": version.id,
        "form_id": version.form_id,
        "version_number": version.version_number,
        "state": version.state,
        "title": version.title,
        "description": version.description,
        "one_response_per_browser": version.one_response_per_browser,
        "created_at": version.created_at,
        "published_at": version.published_at,
        "questions": _questions_data(list(version.questions)),
        "flow": load_flow(version.flow_json),
    }


def _publish_result(form: Form, version: FormVersion) -> dict[str, Any]:
    return {
        "id": form.id,
        "status": "published",
        "collection_status": form.collection_status,
        "one_response_per_browser": form.one_response_per_browser,
        "revision": form.revision,
        "version_number": version.version_number,
        "slug": form.slug,
        "public_path": f"{PUBLIC_PATH_PREFIX}{form.slug}",
        "published_at": version.published_at or form.published_at,
    }


def _ensure_legacy_published_version(db: Session, form: Form) -> FormVersion:
    existing = _published_version(form)
    if existing is not None:
        return existing
    source_questions = [
        question for question in form.questions if question.version_id is None
    ]
    version = FormVersion(
        form_id=form.id,
        version_number=1,
        state="published",
        title=form.title,
        description=form.description,
        created_at=form.created_at,
        published_at=form.published_at or utc_now(),
        flow_json=form.flow_json,
        one_response_per_browser=form.one_response_per_browser,
    )
    db.add(version)
    db.flush()
    for question in source_questions:
        question.version_id = version.id
    version.questions = source_questions
    db.flush()
    return version


def publish_form(
    db: Session,
    form_id: str,
    author_id: str,
    revision: int,
) -> dict[str, Any]:
    form = _owned_form_with_content(db, form_id, author_id)
    if form.archived_at:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "form_archived",
                "message": "Архивную форму нельзя опубликовать",
            },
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

    draft = _draft_version(form)
    if draft is None:
        title, description, questions, _ = _content_source(form)
        problems = _publication_problems(title, questions)
        flow = load_flow(form.flow_json)
    else:
        title, description, questions = (
            draft.title,
            draft.description,
            list(draft.questions),
        )
        problems = _publication_problems(title, questions)
        flow = load_flow(draft.flow_json)
    problems.extend(
        flow_problems(
            flow,
            sorted(questions, key=lambda question: question.position),
            require_reachable=True,
        )
    )
    if problems:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "form_not_publishable",
                "message": "Заполните обязательные поля формы",
                "details": problems,
            },
        )

    published_at = utc_now()
    if draft is None:
        version = FormVersion(
            form_id=form.id,
            version_number=1,
            state="published",
            title=title,
            description=description,
            created_at=published_at,
            published_at=published_at,
            flow_json=flow.model_dump_json(),
            one_response_per_browser=form.one_response_per_browser,
        )
        db.add(version)
        db.flush()
        for question in questions:
            question.version_id = version.id
    else:
        version = draft
        version.state = "published"
        version.published_at = published_at

    form.status = "published"
    form.title = title
    form.description = description
    form.flow_json = flow.model_dump_json()
    form.one_response_per_browser = version.one_response_per_browser
    form.revision += 1
    form.slug = form.slug or secrets.token_urlsafe(12)
    form.published_at = form.published_at or published_at
    form.updated_at = published_at
    db.flush()
    return _publish_result(form, version)


def list_versions(db: Session, form_id: str, author_id: str) -> dict[str, Any]:
    _owned_form_with_content(db, form_id, author_id)
    versions = db.scalars(
        select(FormVersion)
        .where(FormVersion.form_id == form_id)
        .options(selectinload(FormVersion.questions).selectinload(Question.options))
        .order_by(FormVersion.version_number.desc())
    ).all()
    return {"items": [_version_response(version) for version in versions]}


def create_version_draft(db: Session, form_id: str, author_id: str) -> dict[str, Any]:
    form = _owned_form_with_content(db, form_id, author_id)
    if form.archived_at:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "form_archived",
                "message": "Архивную форму нельзя редактировать",
            },
        )
    if form.status != "published":
        raise HTTPException(
            status_code=409,
            detail={
                "code": "form_not_published",
                "message": "Новая версия доступна после публикации",
            },
        )
    existing = _draft_version(form)
    if existing is not None:
        return form_data(form)

    published = _published_version(form)
    if published is None:
        published = _ensure_legacy_published_version(db, form)
        db.flush()
    max_version = max(
        (version.version_number for version in form.versions),
        default=published.version_number,
    )
    draft = FormVersion(
        form_id=form.id,
        version_number=max_version + 1,
        state="draft",
        title=published.title,
        description=published.description,
        created_at=utc_now(),
        flow_json=published.flow_json,
        one_response_per_browser=published.one_response_per_browser,
    )
    db.add(draft)
    db.flush()
    question_ids = {source.id: new_uuid() for source in published.questions}
    option_ids = {
        option.id: new_uuid()
        for source in published.questions
        for option in source.options
    }
    draft.flow_json = remap_flow(
        load_flow(published.flow_json), question_ids, option_ids
    ).model_dump_json()
    for source in sorted(published.questions, key=lambda item: item.position):
        question = Question(
            id=question_ids[source.id],
            form_id=form.id,
            version_id=draft.id,
            type=source.type,
            title=source.title,
            required=source.required,
            position=source.position,
            rating_min=source.rating_min,
            rating_max=source.rating_max,
        )
        db.add(question)
        for option in sorted(source.options, key=lambda item: item.position):
            db.add(
                QuestionOption(
                    id=option_ids[option.id],
                    question_id=question.id,
                    label=option.label,
                    position=option.position,
                )
            )
    form.revision += 1
    form.updated_at = utc_now()
    db.flush()
    fresh = _form_with_content(db, form.id)
    assert fresh is not None
    return form_data(fresh)


def update_version(
    db: Session,
    form_id: str,
    version_id: str,
    author_id: str,
    payload: FormUpdateRequest,
) -> dict[str, Any]:
    form = _owned_form_with_content(db, form_id, author_id)
    draft = next(
        (version for version in form.versions if version.id == version_id), None
    )
    if draft is None:
        raise HTTPException(
            status_code=404,
            detail={"code": "version_not_found", "message": "Версия формы не найдена"},
        )
    if draft.state != "draft":
        raise HTTPException(
            status_code=409,
            detail={
                "code": "version_already_published",
                "message": "Опубликованную версию нельзя изменить",
            },
        )
    if form.archived_at:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "form_archived",
                "message": "Архивную форму нельзя изменить",
            },
        )
    if form.revision != payload.revision:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "revision_conflict",
                "message": "Форма была изменена в другом запросе",
            },
        )

    _check_entity_ids(db, form_id, payload.questions, version_id)
    flow = (
        payload.flow
        if "flow" in payload.model_fields_set
        else sequential_flow(payload.questions)
    )
    flow_errors = flow_problems(flow, payload.questions)
    if flow_errors:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "invalid_flow",
                "message": "Проверьте переходы между вопросами",
                "details": flow_errors,
            },
        )
    draft.title = payload.title
    draft.description = payload.description
    draft.flow_json = flow.model_dump_json()
    if payload.one_response_per_browser is not None:
        draft.one_response_per_browser = payload.one_response_per_browser
    form.revision += 1
    form.updated_at = utc_now()
    _replace_questions(db, form_id, payload.questions, version_id)
    db.flush()
    fresh = _form_with_content(db, form_id)
    assert fresh is not None
    return form_data(fresh)


def publish_version(
    db: Session,
    form_id: str,
    version_id: str,
    author_id: str,
    revision: int,
) -> dict[str, Any]:
    form = _owned_form_with_content(db, form_id, author_id)
    draft = next(
        (version for version in form.versions if version.id == version_id), None
    )
    if draft is None:
        raise HTTPException(
            status_code=404,
            detail={"code": "version_not_found", "message": "Версия формы не найдена"},
        )
    if draft.state != "draft":
        raise HTTPException(
            status_code=409,
            detail={
                "code": "version_already_published",
                "message": "Версия уже опубликована",
            },
        )
    if form.archived_at:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "form_archived",
                "message": "Архивную форму нельзя опубликовать",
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
    problems = _publication_problems(draft.title, list(draft.questions))
    problems.extend(
        flow_problems(
            load_flow(draft.flow_json),
            sorted(draft.questions, key=lambda question: question.position),
            require_reachable=True,
        )
    )
    if problems:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "form_not_publishable",
                "message": "Заполните обязательные поля формы",
                "details": problems,
            },
        )

    published_at = utc_now()
    draft.state = "published"
    draft.published_at = published_at
    form.title = draft.title
    form.description = draft.description
    form.flow_json = draft.flow_json
    form.one_response_per_browser = draft.one_response_per_browser
    form.revision += 1
    form.updated_at = published_at
    form.published_at = form.published_at or published_at
    db.flush()
    return _publish_result(form, draft)


def change_collection(
    db: Session,
    form_id: str,
    author_id: str,
    collection_status: str,
) -> dict[str, Any]:
    form = _owned_form_with_content(db, form_id, author_id)
    if form.archived_at:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "form_archived",
                "message": "Архивную форму нельзя открыть или закрыть",
            },
        )
    if form.status != "published":
        raise HTTPException(
            status_code=409,
            detail={
                "code": "form_not_published",
                "message": "Сбор доступен только для опубликованной формы",
            },
        )
    if form.collection_status != collection_status:
        form.collection_status = collection_status
        form.revision += 1
        form.updated_at = utc_now()
    return form_data(form)


def archive_form(db: Session, form_id: str, author_id: str) -> dict[str, Any]:
    form = _owned_form_with_content(db, form_id, author_id)
    if form.archived_at is None:
        form.archived_at = utc_now()
        form.collection_status = "closed"
        form.updated_at = utc_now()
        form.revision += 1
    return form_data(form)


def restore_form(db: Session, form_id: str, author_id: str) -> dict[str, Any]:
    form = _owned_form_with_content(db, form_id, author_id)
    if form.archived_at is not None:
        form.archived_at = None
        form.collection_status = "closed"
        form.updated_at = utc_now()
        form.revision += 1
    return form_data(form)


def delete_form(db: Session, form_id: str, author_id: str) -> None:
    form = db.scalar(select(Form).where(Form.id == form_id, Form.owner_id == author_id))
    if form is None:
        raise _not_found()

    submission_ids = select(Submission.id).where(Submission.form_id == form_id)
    answer_ids = select(Answer.id).where(Answer.form_id == form_id)
    question_ids = select(Question.id).where(Question.form_id == form_id)
    db.execute(delete(AnswerOption).where(AnswerOption.answer_id.in_(answer_ids)))
    db.execute(delete(Answer).where(Answer.form_id == form_id))
    db.execute(
        delete(SubmissionIdempotency).where(SubmissionIdempotency.form_id == form_id)
    )
    db.execute(delete(Submission).where(Submission.id.in_(submission_ids)))
    db.execute(
        delete(QuestionOption).where(QuestionOption.question_id.in_(question_ids))
    )
    db.execute(delete(Question).where(Question.form_id == form_id))
    db.execute(delete(FormVersion).where(FormVersion.form_id == form_id))
    db.execute(delete(Form).where(Form.id == form_id, Form.owner_id == author_id))


def get_public_form(db: Session, slug: str) -> dict[str, Any]:
    form = db.scalar(
        select(Form)
        .where(
            Form.slug == slug,
            Form.status == "published",
            Form.archived_at.is_(None),
        )
        .options(
            selectinload(Form.questions).selectinload(Question.options),
            selectinload(Form.versions)
            .selectinload(FormVersion.questions)
            .selectinload(Question.options),
        )
    )
    if form is None:
        raise _not_found()
    title, description, questions, _ = _content_source(form)
    published = _published_version(form)
    if published is not None:
        title, description, questions = (
            published.title,
            published.description,
            list(published.questions),
        )
    return {
        "id": form.id,
        "title": title,
        "description": description,
        "one_response_per_browser": published.one_response_per_browser
        if published
        else form.one_response_per_browser,
        "collection_status": form.collection_status
        if form.collection_status == "closed"
        else None,
        "questions": _questions_data(questions),
        "flow": load_flow(published.flow_json if published else form.flow_json),
    }
