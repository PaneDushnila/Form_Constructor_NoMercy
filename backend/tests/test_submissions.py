import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from datetime import datetime, timedelta
from datetime import UTC
from uuid import uuid4

from app.db import (
    Base,
    Form,
    Question,
    Submission,
    Answer,
    AnswerOption,
    SubmissionIdempotency,
    utc_now,
)
from app.services.submissions import (
    create_submission,
    _validate_answers,
    _published_form,
)
from app.schemas.public import SubmissionCreateRequest
from fastapi import HTTPException

# Настройка тестовой базы данных в памяти
engine = create_engine(
    "sqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
SessionLocal = sessionmaker(bind=engine)

@pytest.fixture
def db_session():
    Base.metadata.create_all(bind=engine)
    session = SessionLocal()
    yield session
    session.close()
    Base.metadata.drop_all(bind=engine)

def test_validate_answers_success(db_session):
    # Подготовка данных
    form = Form(
        id=str(uuid4()),
        slug="test-form",
        title="Test Form",
        description="Description",
        status="published",
        questions=[
            Question(
                id=str(uuid4()),
                type="text",
                title="Name",
                required=True,
                position=1
            ),
            Question(
                id=str(uuid4()),
                type="single_choice",
                title="Choice",
                required=False,
                position=2,
                options=[
                    AnswerOption(id=str(uuid4()), label="Option 1", position=1),
                    AnswerOption(id=str(uuid4()), label="Option 2", position=2)
                ]
            )
        ]
    )
    db_session.add(form)
    db_session.commit()

    payload = SubmissionCreateRequest(
        answers=[
            {"question_id": form.questions[0].id, "text_value": "John Doe"},
            {"question_id": form.questions[1].id, "option_ids": [form.questions[1].options[0].id]}
        ]
    )

    # Вызов функции валидации
    result = _validate_answers(form, payload)
    
    assert len(result) == 2
    assert result[str(form.questions[0].id)]["text_value"] == "John Doe"