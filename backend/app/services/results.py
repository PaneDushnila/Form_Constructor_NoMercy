from __future__ import annotations

from typing import Any

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.db import (
    Answer,
    AnswerOption,
    Form,
    Question,
    Submission,
)


def get_owned_form(db: Session, form_id: str, author_id: str) -> Form:
    form = db.scalar(select(Form).where(Form.id == form_id, Form.owner_id == author_id))
    if form is None:
        raise HTTPException(
            status_code=404,
            detail={"code": "form_not_found", "message": "Форма не найдена"},
        )
    return form


def get_summary(db: Session, form_id: str) -> dict[str, Any]:
    form = db.scalar(
        select(Form)
        .where(Form.id == form_id)
        .options(selectinload(Form.questions).selectinload(Question.options))
    )
    if form is None:
        raise HTTPException(
            status_code=404,
            detail={"code": "form_not_found", "message": "Форма не найдена"},
        )
    total = (
        db.scalar(
            select(func.count())
            .select_from(Submission)
            .where(Submission.form_id == form_id)
        )
        or 0
    )
    answer_counts = dict(
        db.execute(
            select(Answer.question_id, func.count(Answer.id))
            .where(Answer.form_id == form_id)
            .group_by(Answer.question_id)
        ).all()
    )
    option_counts = dict(
        db.execute(
            select(AnswerOption.option_id, func.count(AnswerOption.answer_id))
            .join(Answer, Answer.id == AnswerOption.answer_id)
            .where(Answer.form_id == form_id)
            .group_by(AnswerOption.option_id)
        ).all()
    )
    rating_rows = db.execute(
        select(Answer.question_id, Answer.rating_value, func.count(Answer.id))
        .where(Answer.form_id == form_id, Answer.rating_value.is_not(None))
        .group_by(Answer.question_id, Answer.rating_value)
    ).all()
    rating_counts: dict[str, dict[int, int]] = {}
    for question_id, value, count in rating_rows:
        rating_counts.setdefault(question_id, {})[value] = count
    rating_averages = dict(
        db.execute(
            select(Answer.question_id, func.avg(Answer.rating_value))
            .where(Answer.form_id == form_id, Answer.rating_value.is_not(None))
            .group_by(Answer.question_id)
        ).all()
    )

    questions: list[dict[str, Any]] = []
    for question in sorted(form.questions, key=lambda item: item.position):
        answered = answer_counts.get(question.id, 0)
        item: dict[str, Any] = {
            "question_id": question.id,
            "type": question.type,
            "title": question.title,
            "answered_count": answered,
            "skipped_count": total - answered,
        }
        if question.type in {"single_choice", "multiple_choice"}:
            item["options"] = [
                {
                    "option_id": option.id,
                    "label": option.label,
                    "count": option_counts.get(option.id, 0),
                }
                for option in sorted(
                    question.options, key=lambda option: option.position
                )
            ]
        elif question.type == "rating":
            counts = rating_counts.get(question.id, {})
            minimum = question.rating_min
            maximum = question.rating_max
            assert minimum is not None and maximum is not None
            item["average"] = rating_averages.get(question.id)
            item["distribution"] = [
                {"value": value, "count": counts.get(value, 0)}
                for value in range(minimum, maximum + 1)
            ]
        questions.append(item)
    return {"total_submissions": total, "questions": questions}
