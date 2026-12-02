import csv
import io
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.db import Submission

ORIGIN = {"Origin": "http://testserver"}


@pytest.fixture
def published_form(
    api_client: TestClient,
) -> tuple[str, str, str, list[dict[str, Any]]]:
    questions = [
        {
            "id": str(uuid4()),
            "type": "text",
            "title": 'Комментарий; "подробно"\nВторая строка',
        },
        {
            "id": str(uuid4()),
            "type": "single_choice",
            "title": "Один вариант",
            "options": [
                {"id": str(uuid4()), "label": "=2+2"},
                {"id": str(uuid4()), "label": "Нет"},
            ],
        },
        {
            "id": str(uuid4()),
            "type": "multiple_choice",
            "title": "Несколько вариантов",
            "options": [
                {"id": str(uuid4()), "label": 'Первый; "вариант"'},
                {"id": str(uuid4()), "label": "Второй"},
            ],
        },
        {
            "id": str(uuid4()),
            "type": "rating",
            "title": "Оценка",
            "rating_min": 0,
            "rating_max": 5,
        },
        {"id": str(uuid4()), "type": "text", "title": "Пропущенный вопрос"},
    ]
    created = api_client.post(
        "/api/v1/forms", headers=ORIGIN, json={"title": "Экспорт CSV"}
    )
    assert created.status_code == 201, created.text
    form = created.json()
    saved = api_client.put(
        f"/api/v1/forms/{form['id']}",
        headers=ORIGIN,
        json={
            "revision": form["revision"],
            "title": form["title"],
            "questions": questions,
        },
    )
    assert saved.status_code == 200, saved.text
    published = api_client.post(
        f"/api/v1/forms/{form['id']}/publish",
        headers=ORIGIN,
        json={"revision": saved.json()["revision"]},
    )
    assert published.status_code == 200, published.text
    versions = api_client.get(f"/api/v1/forms/{form['id']}/versions").json()["items"]
    return form["id"], published.json()["slug"], versions[0]["id"], questions


def _read_csv(content: bytes) -> list[list[str]]:
    return list(csv.reader(io.StringIO(content.decode("utf-8-sig")), delimiter=";"))


def test_export_all_answers_and_csv_roundtrip(
    api_client: TestClient,
    db: Session,
    published_form: tuple[str, str, str, list[dict[str, Any]]],
) -> None:
    form_id, slug, version_id, questions = published_form
    text = 'Привет; "мир"\nПолный ответ: ' + "я" * 250
    submitted = api_client.post(
        f"/api/v1/public/forms/{slug}/submissions",
        headers={"Idempotency-Key": str(uuid4())},
        json={
            "respondent_name": 'Имя; "Фамилия"',
            "answers": [
                {"question_id": questions[0]["id"], "text_value": text},
                {
                    "question_id": questions[1]["id"],
                    "option_ids": [questions[1]["options"][0]["id"]],
                },
                {
                    "question_id": questions[2]["id"],
                    "option_ids": [option["id"] for option in questions[2]["options"]][
                        ::-1
                    ],
                },
                {"question_id": questions[3]["id"], "rating_value": 0},
            ],
        },
    )
    assert submitted.status_code == 201, submitted.text
    # More than one UI page, including submissions with every optional answer skipped.
    db.add_all(
        Submission(form_id=form_id, form_version_id=version_id) for _ in range(24)
    )
    db.commit()
    response = api_client.get(
        f"/api/v1/forms/{form_id}/versions/{version_id}/results/export.csv"
    )
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "text/csv; charset=utf-8"
    assert response.headers["content-disposition"].startswith("attachment;")
    assert response.headers["cache-control"] == "no-store"
    assert response.content.startswith(b"\xef\xbb\xbf")
    rows = _read_csv(response.content)
    assert rows[0] == ["ID ответа", "Дата отправки (UTC)", "Имя респондента"] + [
        f"{index + 1}. {question['title']}" for index, question in enumerate(questions)
    ]
    assert len(rows) == 26
    by_id = {row[0]: row for row in rows[1:]}
    assert len(by_id) == 25
    assert by_id[submitted.json()["id"]] == [
        submitted.json()["id"],
        submitted.json()["submitted_at"],
        'Имя; "Фамилия"',
        text,
        "'=2+2",
        'Первый; "вариант"; Второй',
        "0",
        "",
    ]
    assert rows[1][2:] == [""] * 6


def test_export_formula_like_text_is_literal(
    api_client: TestClient,
    published_form: tuple[str, str, str, list[dict[str, Any]]],
) -> None:
    form_id, slug, _, questions = published_form
    values = [
        "=1+1",
        "+SUM(1,2)",
        "-1+2",
        "@SUM(1,2)",
        "  =1",
        "\ttext",
        "\rtext",
        "\ntext",
    ]
    for value in values:
        response = api_client.post(
            f"/api/v1/public/forms/{slug}/submissions",
            headers={"Idempotency-Key": str(uuid4())},
            json={
                "respondent_name": "=1+1",
                "answers": [{"question_id": questions[0]["id"], "text_value": value}],
            },
        )
        assert response.status_code == 201, response.text
    exported = api_client.get(f"/api/v1/forms/{form_id}/results/export.csv")
    assert exported.status_code == 200, exported.text
    rows = _read_csv(exported.content)[1:]
    assert {row[3] for row in rows} == {"'" + value for value in values}
    assert all(row[2] == "'=1+1" for row in rows)


def test_export_version_isolation_and_empty_header(
    api_client: TestClient,
    published_form: tuple[str, str, str, list[dict[str, Any]]],
) -> None:
    form_id, slug, old_version, questions = published_form
    response = api_client.post(
        f"/api/v1/public/forms/{slug}/submissions",
        headers={"Idempotency-Key": str(uuid4())},
        json={"answers": [{"question_id": questions[0]["id"], "text_value": "Старый"}]},
    )
    assert response.status_code == 201, response.text
    draft = api_client.post(
        f"/api/v1/forms/{form_id}/versions/draft", headers=ORIGIN
    ).json()
    new_version = draft["editing_version_id"]
    rejected = api_client.get(
        f"/api/v1/forms/{form_id}/versions/{new_version}/results/export.csv"
    )
    assert rejected.status_code == 409
    assert rejected.json()["error"]["code"] == "version_not_published"
    updated = api_client.put(
        f"/api/v1/forms/{form_id}/versions/{new_version}",
        headers=ORIGIN,
        json={
            "revision": draft["revision"],
            "title": "Новая версия",
            "questions": [
                {"id": str(uuid4()), "type": "text", "title": "Новый вопрос"}
            ],
        },
    )
    assert updated.status_code == 200, updated.text
    published = api_client.post(
        f"/api/v1/forms/{form_id}/versions/{new_version}/publish",
        headers=ORIGIN,
        json={"revision": updated.json()["revision"]},
    )
    assert published.status_code == 200, published.text
    latest = api_client.get(f"/api/v1/forms/{form_id}/results/export.csv")
    explicit = api_client.get(
        f"/api/v1/forms/{form_id}/versions/{new_version}/results/export.csv"
    )
    assert latest.status_code == explicit.status_code == 200
    assert latest.content == explicit.content
    assert _read_csv(latest.content) == [
        ["ID ответа", "Дата отправки (UTC)", "Имя респондента", "1. Новый вопрос"]
    ]
    old = api_client.get(
        f"/api/v1/forms/{form_id}/results/export.csv?version_id={old_version}"
    )
    assert old.status_code == 200, old.text
    assert len(_read_csv(old.content)) == 2
    assert _read_csv(old.content)[1][3] == "Старый"


def test_export_requires_owner_and_published_form(
    api_client: TestClient,
    published_form: tuple[str, str, str, list[dict[str, Any]]],
) -> None:
    form_id, _, version_id, _ = published_form
    unknown_version = api_client.get(
        f"/api/v1/forms/{form_id}/versions/{uuid4()}/results/export.csv"
    )
    assert unknown_version.status_code == 404
    api_client.cookies.clear()
    unauthenticated = api_client.get(f"/api/v1/forms/{form_id}/results/export.csv")
    assert unauthenticated.status_code == 401
    other_form = api_client.post(
        "/api/v1/forms", headers=ORIGIN, json={"title": "Другой автор"}
    ).json()
    for path in (
        f"/api/v1/forms/{form_id}/results/export.csv",
        f"/api/v1/forms/{form_id}/versions/{version_id}/results/export.csv",
    ):
        assert api_client.get(path).status_code == 404
    unpublished = api_client.get(f"/api/v1/forms/{other_form['id']}/results/export.csv")
    assert unpublished.status_code == 409
    assert unpublished.json()["error"]["code"] == "form_not_published"
