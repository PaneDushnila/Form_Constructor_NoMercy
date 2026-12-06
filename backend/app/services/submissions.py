from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import delete, func, select, text, update
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session, selectinload

from app.db import (
    Answer,
    AnswerOption,
    Form,
    FormVersion,
    Question,
    Submission,
    SubmissionIdempotency,
    utc_now,
)
from app.schemas.flow import FormFlow
from app.schemas.public import SubmissionAnswerInput, SubmissionCreateRequest
from app.services.flow import load_flow, next_question_id
from app.services.respondents import has_submitted, token_hash

IDEMPOTENCY_TTL_HOURS = 24


def _request_hash(payload: SubmissionCreateRequest) -> str:
    canonical = json.dumps(
        payload.model_dump(mode="json", exclude_none=True),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _invalid_answers(problems: list[dict[str, str]]) -> HTTPException:
    return HTTPException(
        status_code=422,
        detail={
            "code": "invalid_answers",
            "message": "Проверьте ответы",
            "details": problems,
        },
    )


def _published_form(
    db: Session, slug: str
) -> tuple[Form, FormVersion | None, list[Question]]:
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
        raise HTTPException(
            status_code=404,
            detail={"code": "form_not_found", "message": "Форма не найдена"},
        )
    if form.collection_status != "open":
        raise HTTPException(
            status_code=409,
            detail={
                "code": "collection_closed",
                "message": "Сбор ответов по этой форме закрыт",
            },
        )
    versions = [version for version in form.versions if version.state == "published"]
    version = max(versions, key=lambda item: item.version_number, default=None)
    if version is not None:
        return form, version, list(version.questions)
    return (
        form,
        None,
        [question for question in form.questions if question.version_id is None],
    )


def _validate_answers(
    questions: list[Question], payload: SubmissionCreateRequest, flow: FormFlow
) -> dict[str, SubmissionAnswerInput]:
    questions = sorted(questions, key=lambda question: question.position)
    questions_by_id = {question.id: question for question in questions}
    answers_by_question: dict[str, SubmissionAnswerInput] = {}
    problems: list[dict[str, str]] = []
    for index, answer in enumerate(payload.answers):
        question_id = str(answer.question_id)
        path = f"answers.{index}"
        if question_id in answers_by_question:
            problems.append(
                {"path": f"{path}.question_id", "code": "duplicate_question"}
            )
            continue
        question = questions_by_id.get(question_id)
        if question is None:
            problems.append({"path": f"{path}.question_id", "code": "unknown_question"})
            continue
        answers_by_question[question_id] = answer

        if question.type == "text" and answer.text_value is None:
            problems.append({"path": path, "code": "expected_text"})
        elif question.type in {"single_choice", "multiple_choice"}:
            if answer.option_ids is None:
                problems.append({"path": path, "code": "expected_options"})
                continue
            if question.type == "single_choice" and len(answer.option_ids) != 1:
                problems.append(
                    {"path": f"{path}.option_ids", "code": "select_exactly_one"}
                )
            valid_option_ids = {option.id for option in question.options}
            if any(
                str(option_id) not in valid_option_ids
                for option_id in answer.option_ids
            ):
                problems.append(
                    {"path": f"{path}.option_ids", "code": "unknown_option"}
                )
        elif question.type == "rating":
            if answer.rating_value is None:
                problems.append({"path": path, "code": "expected_rating"})
            elif not (
                question.rating_min is not None
                and question.rating_max is not None
                and question.rating_min <= answer.rating_value <= question.rating_max
            ):
                problems.append(
                    {"path": f"{path}.rating_value", "code": "out_of_range"}
                )

    visited: set[str] = set()
    current_id = questions[0].id if questions else None
    while current_id is not None and current_id not in visited:
        visited.add(current_id)
        answer = answers_by_question.get(current_id)
        current_id = next_question_id(
            flow,
            questions,
            current_id,
            {str(option_id) for option_id in answer.option_ids}
            if answer and answer.option_ids
            else None,
            answer.rating_value if answer else None,
        )
    for question in questions:
        if (
            question.id in visited
            and question.required
            and question.id not in answers_by_question
        ):
            problems.append(
                {"path": "answers", "code": f"required_question:{question.id}"}
            )
    for answer in payload.answers:
        if (
            str(answer.question_id) in questions_by_id
            and str(answer.question_id) not in visited
        ):
            problems.append({"path": "answers", "code": "unreachable_question"})
    if problems:
        raise _invalid_answers(problems)
    return answers_by_question


def _begin_write_transaction(db: Session) -> None:
    """Acquire SQLite's writer lock before reading idempotency state."""
    if db.in_transaction():
        db.rollback()
    if db.get_bind().dialect.name == "sqlite":
        db.execute(text("BEGIN IMMEDIATE"))


def _storage_key(version_id: str | None, idempotency_key: str) -> str:
    """Keep the old table schema while making keys independent per version."""
    scope = version_id or "legacy"
    return f"{scope}:{hashlib.sha256(idempotency_key.encode()).hexdigest()}"


def _replay_submission(
    db: Session,
    existing: SubmissionIdempotency,
    request_hash: str,
) -> tuple[dict[str, Any], bool]:
    if existing.request_hash != request_hash:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "idempotency_key_reused",
                "message": "Ключ уже использован с другим запросом",
            },
        )
    if existing.submission_id is None:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "submission_in_progress",
                "message": "Запрос с этим ключом ещё обрабатывается",
            },
        )
    submission = db.get(Submission, existing.submission_id)
    if submission is None:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "idempotency_state_invalid",
                "message": "Состояние повторной доставки повреждено",
            },
        )
    return {"id": submission.id, "submitted_at": submission.submitted_at}, True


def create_submission(
    db: Session,
    slug: str,
    idempotency_key: str,
    payload: SubmissionCreateRequest,
    respondent_token: str,
) -> tuple[dict[str, Any], bool, bool]:
    form, version, questions = _published_form(db, slug)
    flow = load_flow(version.flow_json if version else form.flow_json)
    _validate_answers(questions, payload, flow)
    request_hash = _request_hash(payload)

    _begin_write_transaction(db)
    form, version, questions = _published_form(db, slug)
    flow = load_flow(version.flow_json if version else form.flow_json)
    answers_by_question = _validate_answers(questions, payload, flow)
    storage_key = _storage_key(version.id if version else None, idempotency_key)
    one_response_per_browser = (
        version.one_response_per_browser if version else form.one_response_per_browser
    )
    respondent_hash = (
        token_hash(respondent_token, form.id) if one_response_per_browser else None
    )

    cutoff = (datetime.now(UTC) - timedelta(hours=IDEMPOTENCY_TTL_HOURS)).strftime(
        "%Y-%m-%dT%H:%M:%S.%fZ"
    )
    existing = db.get(SubmissionIdempotency, (form.id, storage_key))
    if existing is not None and existing.created_at < cutoff:
        db.execute(
            delete(SubmissionIdempotency).where(
                SubmissionIdempotency.form_id == form.id,
                SubmissionIdempotency.idempotency_key == storage_key,
            )
        )
        existing = None

    if existing is not None:
        return (
            *_replay_submission(db, existing, request_hash),
            one_response_per_browser,
        )

    if respondent_hash is not None and has_submitted(db, form.id, respondent_hash):
        raise HTTPException(
            status_code=409,
            detail={
                "code": "already_submitted",
                "message": "Вы уже ответили на эту форму",
            },
        )

    inserted = db.execute(
        sqlite_insert(SubmissionIdempotency)
        .values(
            form_id=form.id,
            idempotency_key=storage_key,
            request_hash=request_hash,
            submission_id=None,
            response_status=201,
            created_at=utc_now(),
        )
        .on_conflict_do_nothing(
            index_elements=[
                SubmissionIdempotency.form_id,
                SubmissionIdempotency.idempotency_key,
            ]
        )
    )
    if getattr(inserted, "rowcount", 0) != 1:
        existing = db.get(SubmissionIdempotency, (form.id, storage_key))
        if existing is None:
            raise HTTPException(
                status_code=503,
                detail={
                    "code": "idempotency_unavailable",
                    "message": "Не удалось зарезервировать ключ повторной доставки",
                },
            )
        return (
            *_replay_submission(db, existing, request_hash),
            one_response_per_browser,
        )

    submission = Submission(
        form_id=form.id,
        form_version_id=version.id if version else None,
        respondent_name=payload.respondent_name,
        respondent_token_hash=respondent_hash,
    )
    db.add(submission)
    db.flush()
    for question_id, answer_payload in answers_by_question.items():
        answer = Answer(
            id=str(uuid4()),
            submission_id=submission.id,
            form_id=form.id,
            form_version_id=version.id if version else None,
            question_id=question_id,
            text_value=answer_payload.text_value,
            rating_value=answer_payload.rating_value,
        )
        db.add(answer)
        db.flush()
        if answer_payload.option_ids is not None:
            db.add_all(
                AnswerOption(
                    answer_id=answer.id,
                    question_id=question_id,
                    option_id=str(option_id),
                )
                for option_id in answer_payload.option_ids
            )

    db.execute(
        update(SubmissionIdempotency)
        .where(
            SubmissionIdempotency.form_id == form.id,
            SubmissionIdempotency.idempotency_key == storage_key,
        )
        .values(submission_id=submission.id)
    )
    db.flush()
    return (
        {"id": submission.id, "submitted_at": submission.submitted_at},
        False,
        one_response_per_browser,
    )


def list_submissions(
    db: Session,
    form_id: str,
    limit: int,
    offset: int,
    version_id: str | None = None,
) -> dict[str, Any]:
    where = [Submission.form_id == form_id]
    if version_id is not None:
        where.append(Submission.form_version_id == version_id)
    total = db.scalar(select(func.count()).select_from(Submission).where(*where))
    submissions = db.scalars(
        select(Submission)
        .where(*where)
        .order_by(Submission.submitted_at.desc(), Submission.id.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    submission_ids = [submission.id for submission in submissions]
    text_preview_by_submission: dict[str, str] = {}
    if submission_ids:
        text_answers = db.execute(
            select(Answer.submission_id, Answer.text_value)
            .where(
                Answer.submission_id.in_(submission_ids),
                Answer.text_value.is_not(None),
            )
            .order_by(Answer.id)
        ).all()
        for submission_id, text_value in text_answers:
            if submission_id in text_preview_by_submission or text_value is None:
                continue
            normalized = " ".join(text_value.split())
            text_preview_by_submission[submission_id] = (
                normalized[:180] + "…" if len(normalized) > 180 else normalized
            )
    return {
        "items": [
            {
                "id": submission.id,
                "submitted_at": submission.submitted_at,
                "respondent_name": submission.respondent_name,
                "text_preview": text_preview_by_submission.get(submission.id),
            }
            for submission in submissions
        ],
        "total": total or 0,
        "limit": limit,
        "offset": offset,
    }


def _version_questions(
    db: Session, form_id: str, version_id: str | None
) -> list[Question]:
    if version_id is None:
        return list(
            db.scalars(
                select(Question)
                .where(Question.form_id == form_id, Question.version_id.is_(None))
                .options(selectinload(Question.options))
            ).all()
        )
    return list(
        db.scalars(
            select(Question)
            .where(Question.form_id == form_id, Question.version_id == version_id)
            .options(selectinload(Question.options))
        ).all()
    )


def get_submission(
    db: Session,
    form_id: str,
    submission_id: str,
) -> dict[str, Any]:
    submission = db.scalar(
        select(Submission).where(
            Submission.id == submission_id,
            Submission.form_id == form_id,
        )
    )
    if submission is None:
        raise HTTPException(
            status_code=404,
            detail={"code": "submission_not_found", "message": "Анкета не найдена"},
        )

    questions = _version_questions(db, form_id, submission.form_version_id)
    question_by_id = {question.id: question for question in questions}
    answers = db.scalars(
        select(Answer).where(Answer.submission_id == submission.id)
    ).all()
    option_ids_by_answer: dict[str, list[str]] = {}
    for answer_id, option_id in db.execute(
        select(AnswerOption.answer_id, AnswerOption.option_id)
        .join(Answer, Answer.id == AnswerOption.answer_id)
        .where(Answer.submission_id == submission.id)
    ):
        option_ids_by_answer.setdefault(answer_id, []).append(option_id)

    answer_data = []
    for answer in answers:
        question = question_by_id.get(answer.question_id)
        if question is None:
            continue
        selected_ids = set(option_ids_by_answer.get(answer.id, []))
        answer_data.append(
            {
                "question_id": question.id,
                "question_title": question.title,
                "question_type": question.type,
                "text_value": answer.text_value,
                "rating_value": answer.rating_value,
                "options": [
                    {"id": option.id, "label": option.label}
                    for option in sorted(
                        question.options, key=lambda item: item.position
                    )
                    if option.id in selected_ids
                ],
                "position": question.position,
            }
        )
    answer_data.sort(key=lambda item: item["position"])
    for item in answer_data:
        item.pop("position", None)
    return {
        "id": submission.id,
        "submitted_at": submission.submitted_at,
        "respondent_name": submission.respondent_name,
        "answers": answer_data,
    }
