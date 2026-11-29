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
    Question,
    Submission,
    SubmissionIdempotency,
    utc_now,
)
from app.schemas.public import SubmissionAnswerInput, SubmissionCreateRequest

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


def _published_form(db: Session, slug: str) -> Form:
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
    return form


def _validate_answers(
    form: Form, payload: SubmissionCreateRequest
) -> dict[str, SubmissionAnswerInput]:
    questions = {question.id: question for question in form.questions}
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
        question = questions.get(question_id)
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

    for question in form.questions:
        if question.required and question.id not in answers_by_question:
            problems.append(
                {
                    "path": "answers",
                    "code": f"required_question:{question.id}",
                }
            )
    if problems:
        raise _invalid_answers(problems)
    return answers_by_question


def _begin_write_transaction(db: Session) -> None:
    """Acquire SQLite's writer lock before reading idempotency state."""
    if db.in_transaction():
        db.rollback()
    if db.get_bind().dialect.name == "sqlite":
        db.execute(text("BEGIN IMMEDIATE"))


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
) -> tuple[dict[str, Any], bool]:
    # Validate before taking the writer lock, then repeat the read after locking.
    # Published forms are immutable through the API, but the second read keeps the
    # idempotency decision tied to the transaction that writes the submission.
    form = _published_form(db, slug)
    _validate_answers(form, payload)
    request_hash = _request_hash(payload)

    _begin_write_transaction(db)
    form = _published_form(db, slug)
    answers_by_question = _validate_answers(form, payload)

    cutoff = (datetime.now(UTC) - timedelta(hours=IDEMPOTENCY_TTL_HOURS)).strftime(
        "%Y-%m-%dT%H:%M:%S.%fZ"
    )
    existing = db.get(SubmissionIdempotency, (form.id, idempotency_key))
    if existing is not None and existing.created_at < cutoff:
        db.execute(
            delete(SubmissionIdempotency).where(
                SubmissionIdempotency.form_id == form.id,
                SubmissionIdempotency.idempotency_key == idempotency_key,
            )
        )
        existing = None

    if existing is not None:
        return _replay_submission(db, existing, request_hash)

    inserted = db.execute(
        sqlite_insert(SubmissionIdempotency)
        .values(
            form_id=form.id,
            idempotency_key=idempotency_key,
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
    if inserted.rowcount != 1:
        existing = db.get(SubmissionIdempotency, (form.id, idempotency_key))
        if existing is None:
            raise HTTPException(
                status_code=503,
                detail={
                    "code": "idempotency_unavailable",
                    "message": "Не удалось зарезервировать ключ повторной доставки",
                },
            )
        return _replay_submission(db, existing, request_hash)

    submission = Submission(form_id=form.id)
    db.add(submission)
    db.flush()
    for question_id, answer_payload in answers_by_question.items():
        answer = Answer(
            id=str(uuid4()),
            submission_id=submission.id,
            form_id=form.id,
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
            SubmissionIdempotency.idempotency_key == idempotency_key,
        )
        .values(submission_id=submission.id)
    )
    db.flush()
    return {"id": submission.id, "submitted_at": submission.submitted_at}, False


def list_submissions(
    db: Session,
    form_id: str,
    limit: int,
    offset: int,
) -> dict[str, Any]:
    total = db.scalar(
        select(func.count())
        .select_from(Submission)
        .where(Submission.form_id == form_id)
    )
    submissions = db.scalars(
        select(Submission)
        .where(Submission.form_id == form_id)
        .order_by(Submission.submitted_at.desc(), Submission.id.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    return {
        "items": [
            {"id": submission.id, "submitted_at": submission.submitted_at}
            for submission in submissions
        ],
        "total": total or 0,
        "limit": limit,
        "offset": offset,
    }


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

    questions = db.scalars(
        select(Question)
        .where(Question.form_id == form_id)
        .options(selectinload(Question.options))
    ).all()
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
        question = question_by_id[answer.question_id]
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
            }
        )
    answer_data.sort(key=lambda item: question_by_id[item["question_id"]].position)
    return {
        "id": submission.id,
        "submitted_at": submission.submitted_at,
        "answers": answer_data,
    }
